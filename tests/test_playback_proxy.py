import importlib.util
from pathlib import Path
import sys
import unittest
from unittest import mock


ADDON_DIR = Path(__file__).resolve().parents[1] / 'plugin.video.corridor'


class PlaybackProxyTests(unittest.TestCase):
    def setUp(self):
        self.modules = {
            'xbmc': mock.MagicMock(),
            'xbmcgui': mock.MagicMock(),
            'xbmcplugin': mock.MagicMock(),
            'resources.lib.api': mock.MagicMock(),
            'resources.lib.kodi': mock.MagicMock(),
            'resources.lib.player': mock.MagicMock(),
            'resources.lib.license_proxy': mock.MagicMock(),
            'inputstreamhelper': mock.MagicMock(),
        }
        self.modules_patch = mock.patch.dict(sys.modules, self.modules)
        self.modules_patch.start()
        self.addCleanup(self.modules_patch.stop)
        self.path_patch = mock.patch.object(sys, 'path', [str(ADDON_DIR)] + sys.path)
        self.path_patch.start()
        self.addCleanup(self.path_patch.stop)
        with mock.patch.object(sys, 'argv', ['plugin://corridor', '1']):
            spec = importlib.util.spec_from_file_location('corridor_playback_main', ADDON_DIR / 'main.py')
            self.main = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.main)

        self.main.api.get_token.return_value = 'token'
        self.main.api.get_video_info.return_value = {
            'dashUrl': 'https://example.com/manifest.mpd',
            'widevineUrl': 'https://example.com/license',
            'uid': 'video-uid',
        }
        self.main.xbmc.getInfoLabel.return_value = ''
        self.proxy = self.modules['resources.lib.license_proxy'].LicenseProxy.return_value
        self.player = self.modules['resources.lib.player'].CorridorPlayer.return_value

    def test_proxy_stops_after_setup_or_monitor_failure(self):
        for failing_call in (
                self.proxy.start, self.proxy.license_url,
                self.main.xbmcgui.ListItem.return_value.setProperty,
                self.main.xbmcplugin.setResolvedUrl, self.player.monitor):
            with self.subTest(failing_call=failing_call):
                self.proxy.reset_mock()
                failing_call.side_effect = RuntimeError('failure')
                try:
                    with self.assertRaisesRegex(RuntimeError, 'failure'):
                        self.main.play_video('video')
                    self.proxy.stop.assert_called_once_with()
                finally:
                    failing_call.side_effect = None

    def test_proxy_stays_running_during_monitor_and_stops_afterwards(self):
        self.player.monitor.side_effect = lambda: self.proxy.stop.assert_not_called()
        self.main.play_video('video')
        self.proxy.start.assert_called_once_with()
        self.player.monitor.assert_called_once_with()
        self.proxy.stop.assert_called_once_with()
        self.main.xbmcplugin.setResolvedUrl.assert_called_once()

    def test_hls_and_unplayable_paths_do_not_start_proxy(self):
        for hls_url in ('https://example.com/manifest.m3u8', None):
            with self.subTest(hls_url=hls_url):
                self.main.xbmcplugin.reset_mock()
                self.main.api.get_video_info.return_value = {'hlsUrl': hls_url}
                self.main.play_video('video')
                self.modules['resources.lib.license_proxy'].LicenseProxy.assert_not_called()
                self.assertEqual(self.main.xbmcplugin.setResolvedUrl.call_args.args[1], bool(hls_url))


class LicenseProxyTests(unittest.TestCase):
    def test_stop_after_thread_start_failure_closes_server_without_shutdown(self):
        server = mock.MagicMock()
        thread = mock.MagicMock()
        thread.start.side_effect = RuntimeError('thread failed')
        thread.is_alive.return_value = False
        modules = {'requests': mock.MagicMock(), 'resources.lib.kodi': mock.MagicMock()}
        with mock.patch.dict(sys.modules, modules), \
                mock.patch.object(sys, 'path', [str(ADDON_DIR)] + sys.path):
            spec = importlib.util.spec_from_file_location(
                'corridor_license_proxy', ADDON_DIR / 'resources/lib/license_proxy.py')
            proxy_module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(proxy_module)
            with mock.patch.object(proxy_module, 'HTTPServer', return_value=server), \
                    mock.patch.object(proxy_module.threading, 'Thread', return_value=thread):
                proxy = proxy_module.LicenseProxy()
                with self.assertRaisesRegex(RuntimeError, 'thread failed'):
                    proxy.start()
                proxy.stop()
        server.shutdown.assert_not_called()
        server.server_close.assert_called_once_with()


if __name__ == '__main__':
    unittest.main()
