import importlib.util
from pathlib import Path
import sys
import unittest
from unittest import mock


ADDON_DIR = Path(__file__).resolve().parents[1] / 'plugin.video.corridor'


class FakePlayer:
    def isPlaying(self):
        return True

    def isPlayingVideo(self):
        return True

    def getTime(self):
        return 2

    def getTotalTime(self):
        return 10


class PlaybackTests(unittest.TestCase):
    def setUp(self):
        self.xbmc = mock.MagicMock()
        self.xbmc.Player = FakePlayer
        self.xbmc.Monitor.return_value.abortRequested.return_value = False
        self.api = mock.MagicMock()
        self.api.get_token.return_value = 'token'
        self.kodi = mock.MagicMock()
        self.plugin = mock.MagicMock()
        self.helper = mock.MagicMock()
        self.helper.Helper.return_value.check_inputstream.return_value = True
        self.proxy = mock.MagicMock()
        self.modules = {
            'xbmc': self.xbmc,
            'xbmcgui': mock.MagicMock(),
            'xbmcplugin': self.plugin,
            'resources.lib.api': self.api,
            'resources.lib.kodi': self.kodi,
            'inputstreamhelper': self.helper,
            'resources.lib.license_proxy': self.proxy,
        }
        self.patches = [
            mock.patch.dict(sys.modules, self.modules),
            mock.patch.object(sys, 'path', [str(ADDON_DIR)] + sys.path),
            mock.patch.object(sys, 'argv', ['plugin://corridor', '1']),
        ]
        for patch in self.patches:
            patch.start()
            self.addCleanup(patch.stop)
        spec = importlib.util.spec_from_file_location(
            'resources.lib.player', ADDON_DIR / 'resources/lib/player.py')
        self.player_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.player_module)
        sys.modules['resources.lib.player'] = self.player_module
        spec = importlib.util.spec_from_file_location('corridor_main', ADDON_DIR / 'main.py')
        self.main = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.main)

    def test_short_playback_is_reported_for_dash_and_hls(self):
        for stream in ('dashUrl', 'hlsUrl'):
            for ending in ('onPlayBackEnded', 'onPlayBackStopped'):
                with self.subTest(stream=stream, ending=ending):
                    self.api.reset_mock()
                    self.api.get_video_info.return_value = {
                        stream: 'stream', 'widevineUrl': 'license', 'uid': 'uid',
                        'videoId': 42,
                    }
                    players = []
                    player_class = self.player_module.CorridorPlayer

                    def create_player(**kwargs):
                        player = player_class(**kwargs)
                        players.append(player)
                        return player

                    def resolve(handle, success, item):
                        self.assertTrue(success)
                        self.assertEqual(len(players), 1)
                        players[0].onPlayBackStarted()
                        getattr(players[0], ending)()

                    self.plugin.setResolvedUrl.side_effect = resolve
                    with mock.patch.object(self.player_module, 'CorridorPlayer',
                                           side_effect=create_player), \
                            mock.patch.object(self.player_module.time, 'time', side_effect=[100, 103]):
                        self.main.play_video('42')

                    position = 10000 if ending == 'onPlayBackEnded' else 2000
                    self.api.report_progress.assert_called_once_with(
                        'token', 'uid', 42, position, 10000, 3000, retries=3)

    def test_polling_fallback_reports_and_start_is_idempotent(self):
        player = self.player_module.CorridorPlayer('token', 'uid', 42)
        self.xbmc.sleep.side_effect = lambda _: player.onPlayBackStopped()
        with mock.patch.object(self.player_module.time, 'time', side_effect=[100, 103]):
            player.monitor()
            player.onPlayBackStarted()
            player._final_report()
        self.api.report_progress.assert_called_once_with(
            'token', 'uid', 42, 2000, 10000, 3000, retries=3)

    def test_playback_error_before_start_does_not_report(self):
        player = self.player_module.CorridorPlayer('token', 'uid', 42)
        player.onPlayBackError()
        player.monitor()
        self.api.report_progress.assert_not_called()


if __name__ == '__main__':
    unittest.main()
