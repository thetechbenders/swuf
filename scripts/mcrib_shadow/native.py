"""Run the stock SWUF C motion helpers entirely in process, without a transport.

Only trap queues, kinematics, the iterative solver and compression history
are used. The stock compressor's internal message allocations are discarded;
this module neither retrieves message payloads nor links the serial queue.
"""

import ctypes as ct
from contextlib import contextmanager
import hashlib
import math
from pathlib import Path
import subprocess
import tempfile


CHANNELS = ("A", "B", "C", "E")
CASES = ("central", "peripheral", "curved", "dense", "rollover")
CLOCK_HZ = 10_000_000
CLOCK_BITS = 32
# Bound the input domain so integer ticks are precise through native double
# clock conversion and so every fixture uses an unambiguous wrap ordering.
MAX_EXACT_TICK = 1 << 48
MAX_HORIZON_TICKS = (1 << (CLOCK_BITS - 1)) - 1
MAX_RECORDS = 250_000
MAX_EVENTS = 250_000

# Retained factory S1 Pro OTA 1.0.1.10 printer.cfg, SAVE_CONFIG geometry.
# Standard SWUF 200-full-step default unless a config gives another value.
RADIUS = 183.349833
ANGLES = (209.912878, 329.277235, 90.0)
RODS = (385.0, 385.0, 385.0)
STEP_MM = {"A": 60 / 3200, "B": 60 / 3200, "C": 60 / 3200, "E": 4.5 / 3200}
GEOMETRY_SOURCE = (
    "retained vendor S1 Pro OTA 1.0.1.10 config/printer.cfg SAVE_CONFIG, "
    "SHA-256 "
    "fade8201476dc1e086940fda7d7907f9f122b1c9747c31d11b2cdc3f8bbd05ba"
)
SOURCE_FILES = (
    "stepcompress.c",
    "itersolve.c",
    "trapq.c",
    "kin_delta.c",
    "kin_extruder.c",
    "msgblock.c",
    "pyhelper.c",
)


class NativeError(ValueError):
    """Malformed trace data or a native fixture that did not fit."""


class _History(ct.Structure):
    _fields_ = [
        ("first_clock", ct.c_uint64),
        ("last_clock", ct.c_uint64),
        ("start_position", ct.c_int64),
        ("step_count", ct.c_int),
        ("interval", ct.c_int),
        ("add", ct.c_int),
    ]


def _integer(value, description, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise NativeError(f"invalid {description}: {value!r}")
    return value


def _validate_clock(clock_hz, origin_tick):
    _integer(clock_hz, "clock frequency (Hz)", 1_000_000, 100_000_000)
    _integer(origin_tick, "origin tick", 0, MAX_EXACT_TICK)


def decode_runs(runs, *, origin_tick=0, initial_count=0):
    """Decode inert history records without invoking native code.

    The recurrence uses the previous run's last actual tick as the clock base
    and verifies the independently retained first and last clocks. Signs come
    from the signed run counts in stock compression history.
    """
    if not isinstance(runs, (list, tuple)) or len(runs) > MAX_RECORDS:
        raise NativeError("invalid compression run list")
    last_tick = _integer(origin_tick, "origin tick", 0, MAX_EXACT_TICK)
    ceiling = min(origin_tick + MAX_HORIZON_TICKS, MAX_EXACT_TICK)
    position = _integer(initial_count, "initial count", -(1 << 62), 1 << 62)
    events = []
    for row in runs:
        if not isinstance(row, dict):
            raise NativeError("invalid run record")
        count = _integer(
            row.get("step_count"), "signed run count", -65535, 65535
        )
        interval = _integer(
            row.get("interval"), "run interval", 1, MAX_HORIZON_TICKS
        )
        add = _integer(row.get("add"), "run interval add", -32768, 32767)
        first = _integer(
            row.get("first_clock"), "first clock", origin_tick + 1, ceiling
        )
        last = _integer(row.get("last_clock"), "last clock", first, ceiling)
        start = _integer(
            row.get("start_position"), "start position", -(1 << 62), 1 << 62
        )
        if not count or start != position or first != last_tick + interval:
            raise NativeError("discontinuous compression history")
        sign = 1 if count > 0 else -1
        if len(events) + abs(count) > MAX_EVENTS:
            raise NativeError("decoded event count exceeds fixture limit")
        for _ in range(abs(count)):
            if not 0 < interval <= MAX_HORIZON_TICKS:
                raise NativeError(
                    "decoded interval exceeds the valid clock range"
                )
            last_tick += interval
            events.append([last_tick, sign])
            interval += add
        if last != last_tick:
            raise NativeError(
                "decoded last clock disagrees with native history"
            )
        position += count
    return events


class NativeSWUF:
    """Compile a restricted subset of the selected checkout's native helpers."""

    def __init__(self, source_root=None):
        self.source_root = Path(
            source_root or Path(__file__).resolve().parents[2]
        ).resolve()
        self._scratch = None
        self._lib = None

    def __enter__(self):
        if self._scratch is not None:
            raise NativeError("native fixture is already open")
        chelper = self.source_root / "klippy" / "chelper"
        sources = tuple(chelper / file for file in SOURCE_FILES)
        if not all(p.is_file() for p in sources):
            raise NativeError("expected SWUF C helper sources are missing")
        self._scratch = tempfile.TemporaryDirectory(prefix="mcrib-motion-")
        try:
            destination = Path(self._scratch.name) / "offline_helpers.so"
            run = subprocess.run(
                [
                    "cc",
                    "-std=gnu11",
                    "-O2",
                    "-shared",
                    "-fPIC",
                    "-pthread",
                    "-Wl,--no-undefined",
                    "-o",
                    str(destination),
                    *(str(p) for p in sources),
                    "-lm",
                ],
                cwd=chelper,
                capture_output=True,
                text=True,
                check=False,
            )
            if run.returncode:
                raise NativeError(
                    "offline C helper build failed:\n" + run.stderr
                )
            self._lib = ct.CDLL(str(destination))
            self._bind()
            for symbol in (
                "serialqueue_alloc",
                "serialqueue_send",
                "steppersync_alloc",
                "steppersync_finalize_gen_steps",
            ):
                if hasattr(self._lib, symbol):
                    raise NativeError("transport helper found in offline build")
            self.source_hashes = {
                f"klippy/chelper/{p.name}": hashlib.sha256(
                    p.read_bytes()
                ).hexdigest()
                for p in sources
            }
        except (OSError, ValueError):
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *_):
        self._lib = None
        if self._scratch is not None:
            self._scratch.cleanup()
            self._scratch = None

    def _bind(self):
        lib = self._lib
        ptr, integer, count, tick, double = (
            ct.c_void_p,
            ct.c_int,
            ct.c_int64,
            ct.c_uint64,
            ct.c_double,
        )
        declarations = (
            ("stepcompress_alloc", ptr, (ct.c_uint32, ct.c_char_p)),
            ("stepcompress_free", None, (ptr,)),
            ("stepcompress_fill", None, (ptr, ct.c_uint32, integer, integer)),
            ("stepcompress_set_time", None, (ptr, double, double)),
            ("stepcompress_reset", integer, (ptr, tick)),
            ("stepcompress_set_last_position", integer, (ptr, tick, count)),
            ("stepcompress_append", integer, (ptr, integer, double, double)),
            ("stepcompress_commit", integer, (ptr,)),
            (
                "stepcompress_extract_old",
                integer,
                (ptr, ct.POINTER(_History), integer, tick, tick),
            ),
            ("itersolve_generate_steps", integer, (ptr, ptr, double)),
            ("itersolve_set_trapq", None, (ptr, ptr, double)),
            ("itersolve_set_position", None, (ptr, double, double, double)),
            (
                "itersolve_calc_position_from_coord",
                double,
                (ptr, double, double, double),
            ),
            ("itersolve_get_commanded_pos", double, (ptr,)),
            ("trapq_alloc", ptr, ()),
            ("trapq_free", None, (ptr,)),
            ("trapq_append", None, (ptr,) + (double,) * 13),
            ("delta_stepper_alloc", ptr, (double, double, double)),
            ("extruder_stepper_alloc", ptr, ()),
            ("extruder_stepper_free", None, (ptr,)),
            (
                "extruder_set_pressure_advance",
                None,
                (ptr, double, double, double),
            ),
            ("free", None, (ptr,)),
        )
        for name, result, args in declarations:
            fn = getattr(lib, name)
            fn.restype, fn.argtypes = result, list(args)

    @staticmethod
    def _check(result, operation):
        if result:
            raise NativeError(f"native {operation} failed ({result})")

    @contextmanager
    def _compressor(
        self, clock_hz, max_error_ticks, origin_tick, initial_count
    ):
        _validate_clock(clock_hz, origin_tick)
        _integer(max_error_ticks, "compression error bound", 0, 100_000)
        _integer(initial_count, "initial count", -(1 << 62), 1 << 62)
        if self._lib is None:
            raise NativeError("use NativeSWUF as a context manager")
        lib = self._lib
        ptr = lib.stepcompress_alloc(0, b"mcrib-offline")
        if not ptr:
            raise NativeError("native compressor allocation failed")
        try:
            # These local dummy tags never leave C's discarded message list.
            lib.stepcompress_fill(ptr, max_error_ticks, 1, 2)
            lib.stepcompress_set_time(ptr, -origin_tick / clock_hz, clock_hz)
            self._check(lib.stepcompress_reset(ptr, origin_tick), "clock setup")
            if initial_count:
                self._check(
                    lib.stepcompress_set_last_position(
                        ptr, origin_tick, initial_count
                    ),
                    "position setup",
                )
            yield ptr
        finally:
            lib.stepcompress_free(ptr)

    def _finish(self, ptr, origin_tick, initial_count):
        lib = self._lib
        self._check(lib.stepcompress_reset(ptr, origin_tick), "final flush")
        limit = 256
        while True:
            batch = (_History * limit)()
            count = lib.stepcompress_extract_old(
                ptr, batch, limit, origin_tick, MAX_EXACT_TICK + 1
            )
            if 0 <= count < limit:
                break
            if count < 0 or limit == MAX_RECORDS:
                raise NativeError("native compression history is incomplete")
            limit = min(limit * 2, MAX_RECORDS)
        # Interpret the history interval's C storage as the original uint32.
        rows = [
            {
                "first_clock": r.first_clock,
                "last_clock": r.last_clock,
                "start_position": r.start_position,
                "step_count": r.step_count,
                "interval": r.interval & 0xFFFFFFFF,
                "add": r.add,
            }
            for r in reversed(batch[:count])
        ]
        return rows, decode_runs(
            rows, origin_tick=origin_tick, initial_count=initial_count
        )

    def fit(
        self,
        events,
        *,
        clock_hz=CLOCK_HZ,
        max_error_ticks=0,
        origin_tick=0,
        initial_count=0,
        freeze=True,
    ):
        """Fit inert integer events with stock compression.

        When freeze is set, every input is already finalized and is committed
        immediately. Stock commit preserves the existing rollback decision.
        Uncommitted operation is only used to demonstrate the regression.
        """
        if not isinstance(events, (list, tuple)) or len(events) > MAX_EVENTS:
            raise NativeError("invalid event list")
        if type(freeze) is not bool:
            raise NativeError("invalid rollback fixture mode")
        _validate_clock(clock_hz, origin_tick)
        requested = []
        previous = origin_tick
        ceiling = min(origin_tick + MAX_HORIZON_TICKS, MAX_EXACT_TICK)
        for event in events:
            if not isinstance(event, (list, tuple)) or len(event) != 2:
                raise NativeError("invalid signed event record")
            tick = _integer(event[0], "event tick", previous + 1, ceiling)
            sign = event[1]
            if type(sign) is not int or sign not in (-1, 1):
                raise NativeError("invalid event direction")
            requested.append([tick, sign])
            previous = tick
        lib = self._lib
        with self._compressor(
            clock_hz, max_error_ticks, origin_tick, initial_count
        ) as ptr:
            for tick, sign in requested:
                self._check(
                    lib.stepcompress_append(
                        ptr, int(sign > 0), (tick - origin_tick) / clock_hz, 0.0
                    ),
                    "step append",
                )
                if freeze:
                    self._check(lib.stepcompress_commit(ptr), "step commit")
            runs, decoded = self._finish(ptr, origin_tick, initial_count)
        return _channel(runs, decoded, initial_count, requested)

    def generate(self, case, *, clock_hz=CLOCK_HZ, max_error_ticks=None):
        """Generate native A/B/C/E schedules from deterministic trapq inputs."""
        lib = self._lib
        if lib is None:
            raise NativeError("use NativeSWUF as a context manager")
        if case not in CASES:
            raise NativeError(f"unknown native fixture {case!r}")
        _validate_clock(clock_hz, 0)
        if max_error_ticks is None:
            # Stock klippy/mcu.py default max_stepper_error (25 us).
            max_error_ticks = int(0.000025 * clock_hz + 0.5)
        pts, vitesse, accel = _case_inputs(case)
        segments = _segments(pts, vitesse, accel)
        print_end = segments[-1]["end_time_s"]
        origin_tick = (
            (1 << CLOCK_BITS) - int(0.12 * clock_hz)
            if case == "rollover"
            else 0
        )
        last_tick = origin_tick + round((print_end + 0.08) * clock_hz)
        if last_tick - origin_tick > MAX_HORIZON_TICKS:
            raise NativeError(
                "native trajectory exceeds half-clock fixture domain"
            )
        geometry = {
            "radius_mm": RADIUS,
            "angles_deg": list(ANGLES),
            "rod_lengths_mm": list(RODS),
            "step_distances_mm": dict(STEP_MM),
            "origin_xyz": list(pts[0]),
            "source": GEOMETRY_SOURCE,
            "assumed_full_steps_per_revolution": 200,
        }
        # Synthetic active PA input into the stock E helper.
        pressure_advance = 0.035
        smooth_time = 0.040
        tqs = []
        steppers = {}
        result = {}
        try:
            for extrusion in (False, True):
                tq = lib.trapq_alloc()
                if not tq:
                    raise NativeError("native trap queue allocation failed")
                tqs.append(tq)
                _fill_queue(lib, tq, segments, extrusion=extrusion)
            for axis, angle, rod in zip(CHANNELS[:3], ANGLES, RODS):
                theta = math.radians(angle)
                sk = lib.delta_stepper_alloc(
                    rod * rod,
                    RADIUS * math.cos(theta),
                    RADIUS * math.sin(theta),
                )
                if not sk:
                    raise NativeError("native delta stepper allocation failed")
                steppers[axis] = sk
            sk = lib.extruder_stepper_alloc()
            if not sk:
                raise NativeError("native extruder stepper allocation failed")
            steppers["E"] = sk
            lib.extruder_set_pressure_advance(
                sk, 0.0, pressure_advance, smooth_time
            )
            nominal = _nominal_samples(
                segments, clock_hz, origin_tick, last_tick
            )
            transformed = [
                [
                    row[0],
                    *(
                        lib.itersolve_calc_position_from_coord(
                            steppers[axis], *row[1:]
                        )
                        for axis in CHANNELS[:3]
                    ),
                ]
                for row in nominal
            ]
            for axis, sk in steppers.items():
                extrusion = axis == "E"
                lib.itersolve_set_trapq(sk, tqs[extrusion], STEP_MM[axis])
                lib.itersolve_set_position(
                    sk, *((0.0, 0.0, 0.0) if extrusion else pts[0])
                )
                initial_position = lib.itersolve_get_commanded_pos(sk)
                with self._compressor(
                    clock_hz, max_error_ticks, origin_tick, 0
                ) as ptr:
                    # Invoke the stock host solver directly and drain through
                    # the stock compression path, without a transmit queue.
                    self._check(
                        lib.itersolve_generate_steps(sk, ptr, print_end + 0.06),
                        "step generation",
                    )
                    runs, decoded = self._finish(ptr, origin_tick, 0)
                terminal = lib.itersolve_get_commanded_pos(sk)
                result[axis] = {
                    **_channel(runs, decoded, 0),
                    "origin_position_mm": initial_position,
                    "step_mm": STEP_MM[axis],
                    "solver_terminal_position_mm": terminal,
                }
            return {
                "kind": "native_swuf_fixture",
                "case": case,
                "clock_hz": clock_hz,
                "clock": {
                    "domain": "one fixture-wide unwrapped integer time base",
                    "clock_hz": clock_hz,
                    "rollover_bits": CLOCK_BITS,
                    "origin_tick": origin_tick,
                    "wire_tick_formula": "tick % 2**32",
                    "qualified_hardware": False,
                },
                "start_tick": origin_tick,
                "end_tick": last_tick,
                "channels": result,
                "geometry": geometry,
                "nominal": nominal,
                "nominal_actuators": transformed,
                "trajectory": _stamped_segments(
                    segments, clock_hz, origin_tick
                ),
                "boundaries": _boundaries(
                    segments, clock_hz, origin_tick, last_tick
                ),
                "pressure_advance": {
                    "source": "stock E helper, synthetic input",
                    "advance_seconds": pressure_advance,
                    "smooth_time_seconds": smooth_time,
                },
                "native_source_sha256": self.source_hashes,
                "max_error_ticks": max_error_ticks,
            }
        finally:
            for axis, sk in steppers.items():
                (lib.extruder_stepper_free if axis == "E" else lib.free)(sk)
            for tq in tqs:
                lib.trapq_free(tq)

    def reversal_counterexample(self):
        """Reproduce the stock filter crossing across 750 us exactly."""
        first = 1_000_000
        before = [[first, 1], [first + 7499, -1]]
        after = [[first, 1], [first + 7501, -1]]
        stock = self.fit(before, freeze=False)
        retimed_before_stock_decision = self.fit(after, freeze=False)
        finalized_then_represented = self.fit(stock["events"])
        return {
            "clock_hz": CLOCK_HZ,
            "filter_boundary_ticks": 7500,
            "stock_proposed_pair": before,
            "retimed_pending_pair": after,
            "stock_events": stock["events"],
            "unsafe_pre_finalization_events": retimed_before_stock_decision[
                "events"
            ],
            "finalize_first_events": finalized_then_represented["events"],
            "both_net_steps": sum(v[1] for v in stock["events"])
            == sum(v[1] for v in retimed_before_stock_decision["events"]),
        }


def _channel(runs, events, initial_count, requested=None):
    directions = [
        [t, sign]
        for i, (t, sign) in enumerate(events)
        if i == 0 or sign != events[i - 1][1]
    ]
    counts = {"positive": 0, "negative": 0}
    for _, sign in events:
        counts["positive" if sign > 0 else "negative"] += 1
    return {
        "events": events,
        "runs": runs,
        "direction_transitions": directions,
        "direction_counts": counts,
        "initial_count": initial_count,
        "terminal_count": initial_count
        + counts["positive"]
        - counts["negative"],
        "compressed_step_commands": len(runs),
        "direction_command_count": len(directions),
        "requested_events": requested,
    }


def _case_inputs(case):
    if case in ("central", "rollover"):
        return ((-38.0, 5.0, 15.0), (38.0, 5.0, 15.0)), 160.0, 1900.0
    if case == "peripheral":
        return (
            ((128.0, -12.0, 22.0), (143.0, 24.0, 22.0), (133.0, 37.0, 25.0)),
            150.0,
            1900.0,
        )
    if case == "dense":
        return (
            (
                (-46.0, -27.0, 20.0),
                (49.0, 37.0, 25.0),
                (22.0, -45.0, 19.0),
                (-19.0, 11.0, 29.0),
            ),
            420.0,
            6500.0,
        )
    # Chordal arc with deterministic trapezoids and low corner speeds. The C
    # pipeline is actual SWUF. These segment junction speeds are fixture inputs.
    pts = tuple(
        (42.0 * math.cos(theta), 42.0 * math.sin(theta), 20.0 + 3.0 * theta)
        for theta in (n * math.pi / 20.0 for n in range(11))
    )
    return pts, 110.0, 2200.0


def _segments(points, speed, acceleration):
    result = []
    e_pos, time = 0.0, 0.055
    for i, (p0, p1) in enumerate(zip(points, points[1:])):
        delta = tuple(b - a for a, b in zip(p0, p1))
        distance = math.sqrt(sum(x * x for x in delta))
        # Controlled nonzero junction speed exercises acceleration phases
        # without relying on a live Python toolhead or lookahead service.
        start_v = 18.0 if i else 0.0
        end_v = 18.0 if i < len(points) - 2 else 0.0
        maximum = math.sqrt(
            acceleration * distance + (start_v**2 + end_v**2) / 2.0
        )
        peak = min(speed, maximum)
        rise = (peak - start_v) / acceleration
        fall = (peak - end_v) / acceleration
        cruise = max(
            0.0,
            (
                distance
                - rise * (start_v + peak) / 2.0
                - fall * (peak + end_v) / 2.0
            )
            / peak,
        )
        next_time = time + rise + cruise + fall
        result.append(
            {
                "start_time_s": time,
                "end_time_s": next_time,
                "p0_mm": list(p0),
                "p1_mm": list(p1),
                "distance_mm": distance,
                "axis_ratio": [x / distance for x in delta],
                "start_velocity_mm_s": start_v,
                "cruise_velocity_mm_s": peak,
                "end_velocity_mm_s": end_v,
                "acceleration_mm_s2": acceleration,
                "accel_s": rise,
                "cruise_s": cruise,
                "decel_s": fall,
                "extrusion_start_mm": e_pos,
                "extrusion_per_path_mm": 0.036,
            }
        )
        e_pos += distance * 0.036
        time = next_time
    return result


def _fill_queue(lib, tq, segments, *, extrusion):
    for s in segments:
        start = s["p0_mm"]
        ratio = s["axis_ratio"]
        factor = 1.0
        if extrusion:
            start = (s["extrusion_start_mm"], 0.0, 0.0)
            ratio = (1.0, float(bool(ratio[0] or ratio[1])), 0.0)
            factor = s["extrusion_per_path_mm"]
        lib.trapq_append(
            tq,
            s["start_time_s"],
            s["accel_s"],
            s["cruise_s"],
            s["decel_s"],
            *start,
            *ratio,
            s["start_velocity_mm_s"] * factor,
            s["cruise_velocity_mm_s"] * factor,
            s["acceleration_mm_s2"] * factor,
        )


def _nominal_xyz(t, segments):
    for s in segments:
        if t < s["start_time_s"]:
            return s["p0_mm"]
        if t <= s["end_time_s"]:
            x = t - s["start_time_s"]
            tr, tc = s["accel_s"], s["cruise_s"]
            v0, v, a = (
                s["start_velocity_mm_s"],
                s["cruise_velocity_mm_s"],
                s["acceleration_mm_s2"],
            )
            if x < tr:
                distance = (v0 + 0.5 * a * x) * x
            elif x < tr + tc:
                distance = (v0 + v) * tr / 2.0 + v * (x - tr)
            else:
                decel = x - tr - tc
                distance = (
                    (v0 + v) * tr / 2.0 + v * tc + (v - 0.5 * a * decel) * decel
                )
            return [
                p + distance * r for p, r in zip(s["p0_mm"], s["axis_ratio"])
            ]
    return segments[-1]["p1_mm"]


def _stamped_segments(segments, hz, origin):
    return [
        {
            **s,
            "start_tick": origin + round(s["start_time_s"] * hz),
            "end_tick": origin + round(s["end_time_s"] * hz),
        }
        for s in segments
    ]


def _boundaries(segments, hz, origin, final):
    stamped = _stamped_segments(segments, hz, origin)
    result = [
        {"kind": "horizon_start", "tick": origin},
        {"kind": "move_start", "tick": stamped[0]["start_tick"]},
    ]
    result.extend(
        {"kind": "junction", "tick": s["start_tick"]} for s in stamped[1:]
    )
    return result + [
        {"kind": "move_end", "tick": stamped[-1]["end_tick"]},
        {"kind": "horizon_end", "tick": final},
    ]


def _nominal_samples(segments, hz, origin, final):
    # Capture every 0.5 ms and every operation boundary. This is reporting
    # data; the native solver above generates steps independently from trapq.
    samples = set(range(origin, final + 1, hz // 2000))
    samples.update(x["tick"] for x in _boundaries(segments, hz, origin, final))
    return [
        [tick, *_nominal_xyz((tick - origin) / hz, segments)]
        for tick in sorted(samples)
    ]
