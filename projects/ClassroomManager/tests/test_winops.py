"""Pure-function tests for the Windows action layer.

Destructive actions are never executed here: only command builders, coordinate
normalisation and path-safe helpers are tested.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import winops  # noqa: E402


class PowerCommandTests(unittest.TestCase):
    def test_shutdown_args(self) -> None:
        self.assertEqual(
            winops.build_power_command("shutdown", 30, "save your work"),
            ["shutdown.exe", "/s", "/t", "30", "/c", "save your work"],
        )

    def test_restart_args(self) -> None:
        self.assertEqual(
            winops.build_power_command("restart", 0, ""),
            ["shutdown.exe", "/r", "/t", "0"],
        )

    def test_invalid_mode(self) -> None:
        with self.assertRaises(ValueError):
            winops.build_power_command("format", 30)

    def test_delay_bounds(self) -> None:
        for delay in (-1, 601):
            with self.subTest(delay=delay):
                with self.assertRaises(ValueError):
                    winops.build_power_command("shutdown", delay)

    def test_message_is_truncated(self) -> None:
        args = winops.build_power_command("shutdown", 30, "x" * 500)
        self.assertLessEqual(len(args[-1]), 200)


class CoordinateTests(unittest.TestCase):
    def test_normalize_clamps(self) -> None:
        self.assertEqual(winops.normalize_point(-1, 2), (0.0, 1.0))
        self.assertEqual(winops.normalize_point(0.25, 0.75), (0.25, 0.75))

    def test_mouse_buttons_are_whitelisted(self) -> None:
        self.assertEqual(set(winops._BUTTON_FLAGS), {"left", "right", "middle"})


class SubnetTests(unittest.TestCase):
    def test_same_24(self) -> None:
        self.assertTrue(winops.same_private_subnet("192.168.1.10", "192.168.1.55"))
        self.assertTrue(winops.same_private_subnet("10.0.5.3", "10.0.5.200"))

    def test_different_subnet(self) -> None:
        self.assertFalse(winops.same_private_subnet("192.168.1.10", "192.168.2.55"))
        self.assertFalse(winops.same_private_subnet("10.0.0.1", "192.168.1.1"))

    def test_bad_input(self) -> None:
        self.assertFalse(winops.same_private_subnet("not-an-ip", "192.168.1.1"))


class NetworkGateStateTests(unittest.TestCase):
    def test_blocked_flag_follows_state_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "net_state.json")
            gate = winops.NetworkGate(path)
            self.assertFalse(gate.blocked)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{}")
            self.assertTrue(gate.blocked)


if __name__ == "__main__":
    unittest.main(verbosity=2)
