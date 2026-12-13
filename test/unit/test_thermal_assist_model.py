# Regression checks for the standard-library portion of offline policy replay.
#
# This file may be distributed under the terms of the GNU GPLv3 license.
import json
from pathlib import Path
import tempfile
import unittest

from scripts.thermal_assist_model import (
    Node, Plant, Predictive, RateAware, Threshold, lag_step, metrics, read_capture,
    simulate,
)


class ModelTests(unittest.TestCase):
    def plant(self):
        return Plant(Node(.22, .008, .001, .0003),
                     Node(.13, .004, .001, .0006), 25., 8.)

    def test_lag_retains_heat_input_after_command_off(self):
        next_input, integrated = lag_step((.8, .6), (0., 0.), 8.)
        self.assertLess(0., next_input[1])
        self.assertLess(next_input[1], integrated[1])
        self.assertLess(integrated[1], .6)
        self.assertEqual(lag_step((.8, .6), (0., 0.), 0.), ((0., 0.), (0., 0.)))

    def test_hotter_auxiliary_transfers_heat_to_primary_without_power(self):
        plant = Plant(Node(0., .01, 0., 0.), Node(0., .02, 0., 0.), 25., 0.)
        temperatures, demand = plant.step((25., 45.), (0., 0.), (0., 0.))
        self.assertAlmostEqual(temperatures[0], 25.2)
        self.assertAlmostEqual(temperatures[1], 44.6)
        # The ratio implied by the shared exchange term conserves the
        # capacity-weighted temperatures when both losses and gains are zero.
        self.assertAlmostEqual(2 * temperatures[0] + temperatures[1], 95.)
        self.assertEqual(demand, (0., 0.))

    def test_simulation_does_not_silently_bypass_assist_policies(self):
        plant = self.plant()
        start = (25., 25.5)
        ordinary = metrics(simulate(plant, start, None))
        self.assertIsNone(ordinary['handoff_s'])
        self.assertEqual(ordinary['auxiliary_demand_fraction_s'], 0.)
        compare = []
        for policy in (Threshold, RateAware, lambda: Predictive(plant)):
            replay = simulate(plant, start, policy())
            self.assertEqual(replay, simulate(plant, start, policy()))
            result = metrics(replay)
            handoff = int(result['handoff_s'])
            self.assertGreater(result['assist_s'], 0.)
            self.assertGreater(result['auxiliary_demand_fraction_s'], 0.)
            self.assertEqual(replay[handoff][5], 'HANDOFF')
            self.assertTrue(replay[handoff][6])
            self.assertFalse(any(row[4] for row in replay[handoff:]))
            self.assertGreaterEqual(result['rise_120s_after_handoff_c'], 0.)
            compare.append(result['assist_s'])
        self.assertGreater(len(set(compare)), 1)

    def test_capture_merges_deltas_drops_duplicate_instants_and_rejects_gaps(self):
        initial = {'temperature': 25., 'power': 0., 'target': 0.}
        frames = [
            dict(type='meta', heater_objects={'inner': 'p', 'outer': 'a'}),
            dict(type='sample', valid=True, printer_eventtime_s=100.,
                 status={'p': initial, 'a': initial}),
            dict(type='sample', valid=True, printer_eventtime_s=100.5,
                 status={'p': {'power': .5, 'target': 60.}}),
            dict(type='sample', valid=True, printer_eventtime_s=100.5,
                 status={'a': {'temperature': 26.}}),
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'telemetry.jsonl'
            path.write_text('\n'.join(json.dumps(frame) for frame in frames))
            result = read_capture(path, 'fixture')
            self.assertEqual(result.rows, ((0., 25., 25., 0., 0., 0., 0.),
                                           (.5, 25., 26., .5, 0., 60., 0.)))
            frames[-1]['printer_eventtime_s'] = 104.
            path.write_text('\n'.join(json.dumps(frame) for frame in frames))
            with self.assertRaisesRegex(ValueError, 'gap'):
                read_capture(path, 'fixture')
