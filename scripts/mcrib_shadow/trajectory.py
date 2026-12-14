"""Compare two finalized delta STEP schedules on one unwrapped tick horizon.

This module computes commanded geometry from signed counts. It does not
model rotor tracking, emit hardware instructions, or connect to a printer.
"""

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
import math


TOWERS = ("A", "B", "C")
CHANNELS = (*TOWERS, "E")
_PRO_SOURCE = (
    "Retained FLSUN S1 Pro OTA 1.0.1.10 config/printer.cfg SHA-256 "
    "fade8201476dc1e086940fda7d7907f9f122b1c9747c31d11b2cdc3f8bbd05ba "
    "lines 8-38 and 581-595. Count zero is a chosen offline origin."
)


def _finite(value, label):
    if type(value) not in (int, float) or not -math.inf < value < math.inf:
        raise ValueError(f"{label} must be a finite real number")
    try:
        return float(value)
    except OverflowError as error:
        raise ValueError(f"{label} must fit finite double precision") from error


def _vector(values, length, label):
    try:
        result = tuple(_finite(value, label) for value in values)
    except TypeError as error:
        raise ValueError(f"{label} must have {length} components") from error
    if len(result) != length:
        raise ValueError(f"{label} must have {length} components")
    return result


def _difference(left, right):
    return tuple(a - b for a, b in zip(left, right))


def _dot(left, right):
    return sum(a * b for a, b in zip(left, right))


def _cross(left, right):
    x1, y1, z1 = left
    x2, y2, z2 = right
    return y1 * z2 - z1 * y2, z1 * x2 - x1 * z2, x1 * y2 - y1 * x2


def _anchor_determinant(anchors):
    a, b, c = anchors
    u, v = _difference(b, a), _difference(c, a)
    determinant = u[0] * v[1] - u[1] * v[0]
    scale = math.hypot(*u) * math.hypot(*v)
    if (
        not math.isfinite(scale)
        or scale == 0
        or abs(determinant) <= 1.0e-12 * scale
    ):
        raise ValueError("delta towers must be distinct and noncollinear")
    return u, v, determinant


def _carriages(anchors, rods, position):
    x, y, z = position
    heights = []
    for (tower_x, tower_y), length in zip(anchors, rods):
        horizontal = math.hypot(x - tower_x, y - tower_y)
        if not horizontal < length:
            raise ValueError(
                "position is outside the positive-height delta branch"
            )
        vertical = math.sqrt((length - horizontal) * (length + horizontal))
        heights.append(_finite(z + vertical, "tower height"))
    return tuple(heights)


@dataclass(frozen=True)
class DeltaGeometry:
    """Tower order is A/B/C; positions, lengths and step distances use mm.

    Zero heights define the carriage coordinates at absolute count zero.
    The conditioning limit is an explicitly synthetic acceptance constraint.
    """

    anchors: tuple
    rod_lengths: tuple
    zero_heights: tuple
    step_distances: tuple
    conditioning_limit: float = 10.0
    provenance: str = "synthetic delta geometry"

    def __post_init__(self):
        try:
            anchors = tuple(
                _vector(anchor, 2, "tower anchor") for anchor in self.anchors
            )
        except TypeError as error:
            raise ValueError(
                "exactly three delta towers are required"
            ) from error
        if len(anchors) != 3:
            raise ValueError("exactly three delta towers are required")
        _anchor_determinant(anchors)
        rods = _vector(self.rod_lengths, 3, "rod lengths")
        distance = _vector(self.step_distances, 3, "step distances")
        if min(rods + distance) <= 0:
            raise ValueError("rod lengths and step distances must be positive")
        condition = _finite(self.conditioning_limit, "conditioning limit")
        if condition < 1:
            raise ValueError("conditioning limit must be at least one")
        if not isinstance(self.provenance, str) or not self.provenance.strip():
            raise ValueError("delta geometry needs a provenance label")
        object.__setattr__(self, "anchors", anchors)
        object.__setattr__(self, "rod_lengths", rods)
        object.__setattr__(
            self, "zero_heights", _vector(self.zero_heights, 3, "zero heights")
        )
        object.__setattr__(self, "step_distances", distance)
        object.__setattr__(self, "conditioning_limit", condition)

    @classmethod
    def from_delta(
        cls,
        radius,
        angles,
        rod_lengths,
        step_distances,
        origin_xyz,
        *,
        conditioning_limit=10.0,
        provenance="synthetic fixture",
    ):
        """Determine the zero-count tower heights from a Cartesian origin."""
        radius = _finite(radius, "delta radius")
        if radius <= 0:
            raise ValueError("delta radius must be positive")
        angles = _vector(angles, 3, "tower angles")
        rods = _vector(rod_lengths, 3, "rod lengths")
        origin = _vector(origin_xyz, 3, "origin coordinates")
        anchors = tuple(
            (
                radius * math.cos(math.radians(angle)),
                radius * math.sin(math.radians(angle)),
            )
            for angle in angles
        )
        return cls(
            anchors,
            rods,
            _carriages(anchors, rods, origin),
            step_distances,
            conditioning_limit,
            provenance,
        )

    @classmethod
    def from_fixture_metadata(cls, metadata, *, conditioning_limit=10.0):
        """Consume the geometry object emitted by the offline native trace."""
        try:
            step_distances = tuple(
                metadata["step_distances_mm"][a] for a in TOWERS
            )
            return cls.from_delta(
                metadata["radius_mm"],
                metadata["angles_deg"],
                metadata["rod_lengths_mm"],
                step_distances,
                metadata["origin_xyz"],
                conditioning_limit=conditioning_limit,
                provenance=metadata["source"],
            )
        except (KeyError, TypeError) as error:
            raise ValueError("delta fixture geometry is incomplete") from error

    @classmethod
    def flsun_s1_pro_fixture(cls, origin_xyz, *, conditioning_limit=10.0):
        """Construct an offline fixture from attributable factory geometry."""
        return cls.from_delta(
            183.349833,
            (209.912878, 329.277235, 90.0),
            (385.0,) * 3,
            (60.0 / (200 * 16),) * 3,
            origin_xyz,
            conditioning_limit=conditioning_limit,
            provenance=_PRO_SOURCE,
        )

    def actuator_heights(self, position):
        """Project Cartesian position onto the positive-height delta branch."""
        return _carriages(
            self.anchors,
            self.rod_lengths,
            _vector(position, 3, "Cartesian position"),
        )


def _inverse_projector(geometry):
    """Eliminate x/y and solve for the lower sphere intersection."""
    ax, ay = geometry.anchors[0]
    u, v, determinant = _anchor_determinant(geometry.anchors)
    l0, l1, l2 = geometry.rod_lengths
    c1 = (_dot(u, u) + l0 * l0 - l1 * l1) / 2
    c2 = (_dot(v, v) + l0 * l0 - l2 * l2) / 2

    def solve(x, y):
        return (
            (x * v[1] - y * u[1]) / determinant,
            (u[0] * y - v[0] * x) / determinant,
        )

    @lru_cache(maxsize=8192)
    def project(counts):
        try:
            heights = tuple(
                _finite(origin + count * step, "tower height")
                for origin, count, step in zip(
                    geometry.zero_heights, counts, geometry.step_distances
                )
            )
        except OverflowError as error:
            raise ValueError(
                "tower count is outside finite geometry"
            ) from error
        z0, z1, z2 = heights
        h1, h2 = z1 - z0, z2 - z0
        q = solve(c1 + h1 * h1 / 2, c2 + h2 * h2 / 2)
        m = solve(-h1, -h2)
        a = 1 + _dot(m, m)
        b = _dot(m, q)
        discriminant = b * b - a * (_dot(q, q) - l0 * l0)
        if not math.isfinite(discriminant) or discriminant < 0:
            raise ValueError(
                "tower counts do not yield a real delta intersection"
            )
        z_relative = (-b - math.sqrt(discriminant)) / a
        x_delta, y_delta = (
            part + speed * z_relative for part, speed in zip(q, m)
        )
        x, y, z = ax + x_delta, ay + y_delta, z0 + z_relative
        rows = []
        for (tower_x, tower_y), height in zip(geometry.anchors, heights):
            dz = height - z
            if not dz > 0:
                raise ValueError(
                    "tower counts leave the positive-height delta branch"
                )
            rows.append(((tower_x - x) / dz, (tower_y - y) / dz, 1.0))
        aa, bb, cc = rows
        # Cofactor columns divided by the determinant give the inverse Jacobian.
        columns = (_cross(bb, cc), _cross(cc, aa), _cross(aa, bb))
        det = _dot(aa, columns[0])
        if det == 0 or not math.isfinite(det):
            raise ValueError("tower counts yield a singular delta Jacobian")
        jacobian_norm = max(sum(abs(value) for value in row) for row in rows)
        inverse_norm = max(
            sum(abs(value) for value in row) for row in zip(*columns)
        ) / abs(det)
        condition = _finite(jacobian_norm * inverse_norm, "Jacobian condition")
        return _vector((x, y, z), 3, "Cartesian result"), condition

    return project


def _timeline(stock, candidate, start_tick, end_tick):
    groups = defaultdict(list)
    for tag, channels in enumerate((stock, candidate)):
        if set(channels) != set(CHANNELS):
            raise ValueError("trajectory trace requires A/B/C/E tracks")
        for lane, axis in enumerate(CHANNELS):
            previous = start_tick - 1
            for edge in channels[axis]:
                try:
                    tick, direction = edge
                except (TypeError, ValueError) as error:
                    raise ValueError(
                        "STEP edge must contain tick and sign"
                    ) from error
                if type(tick) is not int or not previous < tick <= end_tick:
                    raise ValueError(
                        f"{axis} STEP clocks must increase inside the horizon"
                    )
                if type(direction) is not int or direction not in (1, -1):
                    raise ValueError(f"{axis} STEP sign must be +1 or -1")
                groups[tick].append((tag, lane, direction))
                previous = tick
    groups[start_tick]
    groups[end_tick]
    return sorted(groups.items())


def _nominal_tangents(nominal, start_tick, end_tick):
    if not nominal:
        return lambda tick: None
    clocks, positions = [], []
    for sample in nominal:
        try:
            tick, *position = sample
        except (TypeError, ValueError) as error:
            raise ValueError(
                "nominal sample must contain tick, x, y and z"
            ) from error
        if type(tick) is not int or (clocks and tick <= clocks[-1]):
            raise ValueError("nominal timestamps must strictly increase")
        clocks.append(tick)
        positions.append(_vector(position, 3, "nominal position"))
    if len(clocks) < 2 or clocks[0] > start_tick or clocks[-1] < end_tick:
        raise ValueError("nominal trajectory must span the complete horizon")
    tangents = []
    for first, second in zip(positions, positions[1:]):
        vector = _difference(second, first)
        norm = _finite(math.hypot(*vector), "nominal displacement")
        tangents.append(tuple(c / norm for c in vector) if norm else None)

    def tangent_at(tick):
        return tangents[min(bisect_right(clocks, tick) - 1, len(tangents) - 1)]

    return tangent_at


class _Error:
    """Weighted summaries plus endpoint-inclusive peak magnitude."""

    def __init__(self):
        self.peak = 0.0
        self.square_sum = 0.0
        self.weight = 0
        self.signed_sum = 0.0
        self.minimum = None
        self.maximum = None
        self.samples = 0

    def add(self, value, weight):
        self.peak = max(self.peak, abs(value))
        self.square_sum += weight * value * value
        self.weight += weight
        self.signed_sum += weight * value
        self.minimum = (
            value if self.minimum is None else min(value, self.minimum)
        )
        self.maximum = (
            value if self.maximum is None else max(value, self.maximum)
        )
        self.samples += 1

    def stats(self):
        return {
            "peak_mm": self.peak if self.samples else None,
            "rms_mm": math.sqrt(self.square_sum / self.weight)
            if self.weight
            else None,
            "mean_mm": self.signed_sum / self.weight if self.weight else None,
            "min_mm": self.minimum,
            "max_mm": self.maximum,
            "observations": self.samples,
            "weight": self.weight,
        }


def _projection(error, tangent):
    if tangent is None:
        return None, None
    along = _dot(error, tangent)
    cross = math.hypot(*(x - along * v for x, v in zip(error, tangent)))
    return along, cross


def compare_trajectories(
    stock,
    candidate,
    *,
    geometry,
    initial_counts,
    start_tick,
    end_tick,
    tick_hz,
    nominal=(),
    extruder_step_distance=None,
    pressure_advance="not represented in the supplied evidence",
):
    """Return JSON-compatible equal-time command and extrusion metrics.

    Each schedule maps A/B/C/E to chronological (absolute tick, signed edge)
    pairs. Ticks must already be unwrapped in a common clock domain. Edges
    at the same tick are represented as atomic. Initial counts apply just
    before the start tick. Peak metrics include the closed horizon boundary
    and RMS weights use time-held post-edge states within the horizon.

    Nominal tuples (tick, X, Y, Z) in mm provide piecewise segment tangents.
    Along-path values are signed local progress differences along that
    tangent. Cross-path values are orthogonal magnitudes. Projection has
    no value at a dwell or when no nominal path was supplied. Direction
    splits refer to the latest stock tower direction.

    Keys include peak_incremental_mm, rms_incremental_mm, along_path,
    cross_path, by_stock_tower_direction, transient_tower_count_skew,
    terminal, conditioning and extrusion. E comparisons sample all stock
    extrusion timestamps and report schedule equality independently.
    """
    if (
        type(start_tick) is not int
        or type(end_tick) is not int
        or end_tick <= start_tick
    ):
        raise ValueError("trajectory horizon must span positive integer ticks")
    if type(tick_hz) is not int or tick_hz <= 0:
        raise ValueError("tick rate must be a positive integer")
    if set(initial_counts) != set(CHANNELS) or any(
        type(count) is not int for count in initial_counts.values()
    ):
        raise ValueError("initial counts must have integer A/B/C/E entries")
    if extruder_step_distance is not None:
        extruder_step_distance = _finite(
            extruder_step_distance, "extruder pitch"
        )
        if extruder_step_distance <= 0:
            raise ValueError("extruder pitch must be positive")
    if not isinstance(pressure_advance, str) or not pressure_advance.strip():
        raise ValueError("pressure-advance evidence needs a provenance label")

    if not isinstance(geometry, DeltaGeometry):
        raise ValueError(
            "trajectory comparison requires explicit delta geometry"
        )
    nominal = tuple(nominal)
    groups = _timeline(stock, candidate, start_tick, end_tick)
    tangent_at = _nominal_tangents(nominal, start_tick, end_tick)
    # Add nominal knots so tangent/dwell changes do not inherit the previous
    # segment when no tower edge occurs exactly at that time.
    if nominal:
        knots = {
            entry[0] for entry in nominal if start_tick < entry[0] < end_tick
        }
        used = {tick for tick, _ in groups}
        groups = sorted(groups + [(tick, []) for tick in knots - used])

    project = _inverse_projector(geometry)
    start_counts = [initial_counts[axis] for axis in CHANNELS]
    counts = [start_counts.copy(), start_counts.copy()]
    initial_xyz, _ = project(tuple(start_counts[:3]))
    latest_stock_direction = [0, 0, 0]
    worst_skew = [0, 0, 0]
    peak_condition = [0.0, 0.0]
    direction_names = {1: "forward", -1: "reverse", 0: "before_first_step"}
    directions = [
        {name: _Error() for name in direction_names.values()} for _ in TOWERS
    ]
    cart, along, cross = _Error(), _Error(), _Error()
    e_displacement, e_along, e_cross = _Error(), _Error(), _Error()
    e_events = e_changed = 0

    for i, (tick, group) in enumerate(groups):
        stock_e_edge = False
        for tag, index, sign in group:
            counts[tag][index] += sign
            if tag == 0:
                if index == 3:
                    stock_e_edge = True
                else:
                    latest_stock_direction[index] = sign

        stock_xyz, stock_cond = project(tuple(counts[0][:3]))
        candidate_xyz, candidate_cond = project(tuple(counts[1][:3]))
        peak_condition[0] = max(peak_condition[0], stock_cond)
        peak_condition[1] = max(peak_condition[1], candidate_cond)
        error = _difference(candidate_xyz, stock_xyz)
        norm = math.hypot(*error)
        projected, lateral = _projection(error, tangent_at(tick))
        weight = groups[i + 1][0] - tick if i + 1 < len(groups) else 0
        cart.add(norm, weight)
        if projected is not None:
            along.add(projected, weight)
            cross.add(lateral, weight)
        skew = tuple(abs(a - b) for a, b in zip(counts[0][:3], counts[1][:3]))
        for index, value in enumerate(skew):
            worst_skew[index] = max(worst_skew[index], value)
            sign = latest_stock_direction[index]
            directions[index][direction_names[sign]].add(norm, weight)

        if stock_e_edge:
            e_events += 1
            e_changed += any(skew)
            e_displacement.add(norm, 1)
            if projected is not None:
                e_along.add(projected, 1)
                e_cross.add(lateral, 1)

    terminal_net_e = counts[0][3] - start_counts[3]
    return {
        "peak_incremental_mm": cart.peak,
        "rms_incremental_mm": cart.stats()["rms_mm"],
        "along_path": along.stats(),
        "cross_path": cross.stats(),
        "by_stock_tower_direction": {
            axis: {name: stats.stats() for name, stats in splits.items()}
            for axis, splits in zip(TOWERS, directions)
        },
        "transient_tower_count_skew": dict(zip(TOWERS, worst_skew)),
        "conditioning": {
            "metric": "infinity-norm Jacobian condition number",
            "synthetic_limit": geometry.conditioning_limit,
            "peak_stock": peak_condition[0],
            "peak_candidate": peak_condition[1],
            "exceeded": max(peak_condition) > geometry.conditioning_limit,
        },
        "terminal": {
            "initial_xyz_mm": initial_xyz,
            "stock_xyz_mm": stock_xyz,
            "candidate_xyz_mm": candidate_xyz,
            "incremental_mm": norm,
            "stock_counts": dict(zip(CHANNELS, counts[0])),
            "candidate_counts": dict(zip(CHANNELS, counts[1])),
        },
        "extrusion": {
            "schedule_equal": tuple(map(tuple, stock["E"]))
            == tuple(map(tuple, candidate["E"])),
            "stock_edges": e_events,
            "changed_coincident_tower_counts": e_changed,
            "stock_signed_total_edges": terminal_net_e,
            "stock_commanded_extrusion_mm": terminal_net_e
            * extruder_step_distance
            if extruder_step_distance is not None
            else None,
            "cartesian_displacement": e_displacement.stats(),
            "along_path_progress_difference": e_along.stats(),
            "cross_path": e_cross.stats(),
            "pressure_advance_evidence": pressure_advance,
        },
        "horizon_tick_count": end_tick - start_tick,
        "clock_hz": tick_hz,
        "observation_tick_count": len(groups),
        "geometry_provenance": geometry.provenance,
    }
