import importlib.util
from pathlib import Path
import sys
import unittest
from unittest import mock


ADDON_DIR = Path(__file__).resolve().parents[1] / 'plugin.video.corridor'


class RowPaginationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.modules = {
            'xbmc': mock.MagicMock(),
            'xbmcgui': mock.MagicMock(),
            'xbmcplugin': mock.MagicMock(),
            'resources.lib.api': mock.MagicMock(),
            'resources.lib.kodi': mock.MagicMock(),
        }
        with mock.patch.dict(sys.modules, cls.modules), \
                mock.patch.object(sys, 'path', [str(ADDON_DIR)] + sys.path), \
                mock.patch.object(sys, 'argv', ['plugin://corridor', '1']):
            spec = importlib.util.spec_from_file_location('corridor_main', ADDON_DIR / 'main.py')
            cls.main = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.main)

    def setUp(self):
        self.api = self.main.api
        self.kodi = self.main.kodi
        self.plugin = self.main.xbmcplugin
        self.size = mock.patch.object(self.main.constants, 'PAGE_ROW_SIZE', 2)
        self.size.start()
        self.addCleanup(self.size.stop)
        self.reset_state()

    def reset_state(self):
        self.api.reset_mock()
        self.kodi.reset_mock()
        self.plugin.reset_mock()
        self.api.get_json.side_effect = None
        self.api.get_watch_history.return_value = {}
        self.api.get_token.return_value = 'token'
        self.row = {
            'id': 'row-id', 'type': 'playlist', 'name': 'Row',
            'media': [{'id': 1, 'seasonId': 1}, {'id': 2, 'seasonId': 2}],
        }
        self.api.get_json.return_value = {'pageRows': [self.row]}

    def test_pagination_collects_pages_and_accepts_empty_page(self):
        self.api.get_json.side_effect = [
            [{'id': 3}, {'id': 4}],
            [],
        ]
        media = self.main._row_media(self.row, 'token')
        self.assertEqual([item['id'] for item in media], [1, 2, 3, 4])
        self.assertEqual(self.api.get_json.call_count, 2)

    def test_short_and_repeated_pages_terminate(self):
        for page, expected in (([{'id': 3}], [1, 2, 3]),
                               ([{'id': 1}, {'id': 2}], [1, 2])):
            with self.subTest(page=page):
                self.api.get_json.reset_mock()
                self.api.get_json.side_effect = [page]
                self.assertEqual([item['id'] for item in self.main._row_media(self.row)],
                                 expected)
                self.assertEqual(self.api.get_json.call_count, 1)

    def test_failed_or_invalid_later_page_fails_both_directory_types(self):
        for view in (self.main.list_video_row, self.main.list_show_row):
            for failure in (OSError('offline'), None, {}, [None]):
                with self.subTest(view=view.__name__, failure=failure):
                    self.reset_state()
                    self.api.get_json.side_effect = [
                        {'pageRows': [self.row]},
                        [{'id': 3, 'seasonId': 3}, {'id': 4, 'seasonId': 4}],
                        failure,
                    ]
                    view('playlist', 'Row')
                    self.plugin.addDirectoryItem.assert_not_called()
                    self.plugin.endOfDirectory.assert_called_once_with(
                        1, succeeded=False, cacheToDisc=False)
                    self.kodi.notify.assert_called_once_with('Error: Failed to load row page 3')

    def test_successful_views_render_all_items(self):
        for view in (self.main.list_video_row, self.main.list_show_row):
            with self.subTest(view=view.__name__):
                self.reset_state()
                self.api.get_json.side_effect = [
                    {'pageRows': [self.row]}, [{'id': 3, 'seasonId': 3}],
                ]
                with mock.patch.object(self.main, '_add_video_item', return_value=(None, '', False)), \
                        mock.patch.object(self.main, '_add_show_folder', return_value=(None, '', True)):
                    view('playlist', 'Row')
                self.assertEqual(self.plugin.addDirectoryItem.call_count, 3)
                self.kodi.notify.assert_not_called()
                self.assertNotEqual(self.plugin.endOfDirectory.call_args.kwargs.get('succeeded'), False)


if __name__ == '__main__':
    unittest.main()
