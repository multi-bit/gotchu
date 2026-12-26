"""Unit tests for Mac audio restore selection. These tests never change devices."""

from __future__ import annotations

import unittest

import audio_bridge as probe
from app.audio_route import choose_restore_route, pick_fallback_input, pick_fallback_output


NAMES = [
    "BlackHole 2ch",
    "BlackHole 16ch",
    "MacBook Air Speakers",
    "MacBook Air Microphone",
    "iPhone Microphone",
]


class RestoreSelectionTests(unittest.TestCase):
    def test_saved_devices_are_restored_when_still_present(self) -> None:
        chosen = choose_restore_route(
            {
                "output": "MacBook Air Speakers",
                "input": "MacBook Air Microphone",
                "system_output": "MacBook Air Speakers",
            },
            NAMES,
        )
        self.assertEqual(chosen["output"], "MacBook Air Speakers")
        self.assertEqual(chosen["input"], "MacBook Air Microphone")
        self.assertEqual(chosen["system_output"], "MacBook Air Speakers")

    def test_blackhole_restore_point_falls_back_to_mac_hardware(self) -> None:
        chosen = choose_restore_route(
            {
                "output": "BlackHole 2ch",
                "input": "BlackHole 16ch",
                "system_output": "BlackHole 2ch",
            },
            NAMES,
        )
        self.assertEqual(chosen["output"], "MacBook Air Speakers")
        self.assertEqual(chosen["input"], "MacBook Air Microphone")

    def test_fallback_skips_iphone_and_blackhole(self) -> None:
        self.assertEqual(pick_fallback_output(NAMES), "MacBook Air Speakers")
        self.assertEqual(pick_fallback_input(NAMES), "MacBook Air Microphone")

    def test_monitor_finds_macbook_air_speakers(self) -> None:
        catalog = [
            {
                "name": "BlackHole 16ch",
                "max_input_channels": 16,
                "max_output_channels": 16,
                "default_samplerate": 48000.0,
            },
            {
                "name": "MacBook Air Speakers",
                "max_input_channels": 0,
                "max_output_channels": 2,
                "default_samplerate": 48000.0,
            },
        ]
        speakers = probe.find_monitor_speakers(catalog)
        self.assertEqual(speakers.name, "MacBook Air Speakers")


if __name__ == "__main__":
    unittest.main()
