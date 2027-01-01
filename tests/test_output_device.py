# -*- coding: UTF-8 -*-
"""The theme sound players follow the configured output device.

The player opens its wave players once, on whatever device was configured at
that moment, and nothing re-read the setting afterwards: changing from speakers
to headphones moved the speech and left every theme sound on the old device.
The BrowserNav beeper and quickJump already re-read it; the player that carries
the role and navigation sounds did not.
"""

import os
import shutil
import unittest

import support
import nvda_runtime


class OutputDeviceCase(unittest.TestCase):
    def setUp(self):
        self.h = nvda_runtime.harness(build_plugin=False)
        self.h.__enter__()
        from globalPlugins.audiothemes import unspoken

        self.unspoken = unspoken
        self.tmp = os.path.join(support.ROOT, "tests", "_output_device_tmp")
        os.makedirs(self.tmp, exist_ok=True)
        self.h.conf["speech"]["outputDevice"] = ""
        self.h.conf["audio"]["outputDevice"] = ""

    def tearDown(self):
        self.h.__exit__(None, None, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_player(self):
        unspoken = self.unspoken
        original = unspoken.steam_audio.get_steam_audio
        unspoken.steam_audio.get_steam_audio = lambda: None
        try:
            player = unspoken.UnspokenPlayer()
        finally:
            unspoken.steam_audio.get_steam_audio = original
        player._cached_config = {"enable_audio_themes": True, "AudioCache": True}
        player.use_synth_volume = False
        player.volume = 100
        self._players = getattr(self, "_players", []) + [player]
        return player

    def every_player(self, player):
        return [player.wave_player] + list(player.typing_players) + list(player._lane_players)

    def test_the_device_in_use_is_remembered(self):
        player = self.make_player()
        self.assertEqual("", player._output_device)

    def test_a_device_change_reopens_every_player(self):
        player = self.make_player()
        old = self.every_player(player)
        self.h.conf["speech"]["outputDevice"] = "Speakers (USB Audio)"

        self.assertTrue(player.refresh_output_device())

        self.assertEqual("Speakers (USB Audio)", player.wave_player.outputDevice)
        for reopened in self.every_player(player):
            self.assertEqual("Speakers (USB Audio)", reopened.outputDevice)
        for closed in old:
            self.assertTrue(closed.closed, "an old player was left open")

    def test_nothing_happens_when_the_device_did_not_change(self):
        player = self.make_player()
        wave = player.wave_player
        self.assertFalse(player.refresh_output_device())
        self.assertIs(wave, player.wave_player)
        self.assertFalse(wave.closed)

    def test_going_back_to_the_default_device_reopens_them(self):
        player = self.make_player()
        self.h.conf["speech"]["outputDevice"] = "Speakers (USB Audio)"
        self.assertTrue(player.refresh_output_device())
        self.h.conf["speech"]["outputDevice"] = ""
        self.assertTrue(player.refresh_output_device())
        self.assertFalse(player.wave_player.outputDevice)

    def test_a_terminated_player_does_not_reopen_anything(self):
        player = self.make_player()
        player.terminate()
        self.h.conf["speech"]["outputDevice"] = "Speakers (USB Audio)"
        self.assertFalse(player.refresh_output_device())

    def test_configure_refreshes_the_theme_output_device(self):
        """handler.configure() reaches the player (the beeper's rule, applied)."""
        from globalPlugins.audiothemes import handler

        calls = []

        class RecordingPlayer:
            def refresh_output_device(self):
                calls.append(True)

        instance = handler.AudioThemesHandler.__new__(handler.AudioThemesHandler)
        instance.player = RecordingPlayer()
        instance._cached_config = {}
        instance._refresh_dependent_caches()
        self.assertEqual([True], calls)


if __name__ == "__main__":
    unittest.main()
