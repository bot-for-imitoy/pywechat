'''
`Messages.save_media` 的 Linux 移植(`pyweixin.linux.media.save_media`)的验收测试。

覆盖:目标目录校验(NotFolderError)/默认目录/可见媒体行筛选/从最新往回、
`number` 上限/菜单无「另存为」时报错并关菜单/与 Windows 一致的参数面。
右键菜单与对话框用假件注入(mock),不碰 DISPLAY / AT-SPI。
'''
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.Errors import NotFolderError
from pyweixin.linux import media
from pyweixin.linux.menu import MenuItem
from pyweixin.linux.media import MediaStrategyError
from pyweixin.linux.runtime import Runtime, RuntimeConfig, SafetyPolicy, set_default_runtime
from pyweixin.platform.base import Rect


class FakeRow:
    def __init__(self, name, rect=None, role='list item'):
        self.role = role
        self._name = name
        self._rect = rect or Rect(481, 100, 927, 120)

    def window_text(self):
        return self._name

    def rectangle(self):
        return self._rect


class FakeRt(Runtime):
    def __init__(self, rows):
        super().__init__(driver=object(),
                         config=RuntimeConfig(policy=SafetyPolicy()))
        self._rows = rows
        self.opened = []

    def open_chat(self, friend):
        self.opened.append(friend)

    def message_elements(self):
        return list(self._rows)


SAVE_ITEM = MenuItem('另存为...', 10, 10, 80, 20)


class TestSaveMedia(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.mkdtemp()
        self.rt = FakeRt([FakeRow('图片'), FakeRow('文字'), FakeRow('图片'),
                          FakeRow('视频')])
        self.clicked = []
        self.chosen = []
        self.dismissed = 0

        def fake_open_menu(rt, row, **kw):
            return [MenuItem('复制', 0, 0, 10, 10), SAVE_ITEM]

        def fake_click(rt, item, **kw):
            self.clicked.append((item.name, kw.get('allow_dialog')))

        def fake_choose(rt, folder, **kw):
            self.chosen.append(folder)

        self.patches = [
            mock.patch.object(media.menu, 'open_message_menu', fake_open_menu),
            mock.patch.object(media.menu, 'click', fake_click),
            mock.patch.object(media.menu, 'dismiss',
                              lambda rt, **kw: setattr(self, 'dismissed',
                                                       self.dismissed + 1)),
            mock.patch.object(media.dialogs, 'choose_folder', fake_choose),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        set_default_runtime(None)
        shutil.rmtree(self.td, ignore_errors=True)

    def test_saves_newest_number_items(self):
        n = media.save_media(self.rt, '群聊(8)', 2, self.td)
        self.assertEqual(n, 2)
        # 必须带 allow_dialog=True(真机教训:否则菜单熔断会把保存框当模态框点掉)
        self.assertEqual(self.clicked, [('另存为...', True), ('另存为...', True)])
        self.assertEqual(self.chosen, [self.td, self.td])
        self.assertEqual(self.rt.opened, ['群聊(8)'])

    def test_zero_number_is_noop(self):
        self.assertEqual(media.save_media(self.rt, 'A', 0, self.td), 0)
        self.assertEqual(self.clicked, [])

    def test_no_media_rows_raises_like_windows(self):
        rt = FakeRt([FakeRow('文字')])
        with self.assertRaises(ValueError):
            media.save_media(rt, 'A', 3, self.td)

    def test_bad_target_folder_raises_notfoldererror(self):
        with self.assertRaises(NotFolderError):
            media.save_media(self.rt, 'A', 1, os.path.join(self.td, 'nope'))

    def test_default_target_folder_created(self):
        old = os.getcwd()
        os.chdir(self.td)
        try:
            media.save_media(self.rt, '好友X', 1, None)
            expected = os.path.join(self.td, 'Messages.save_media聊天图片保存',
                                    '好友X')
            self.assertTrue(os.path.isdir(expected))
            self.assertEqual(self.chosen, [expected])
        finally:
            os.chdir(old)

    def test_menu_without_save_item_raises_and_dismisses(self):
        def only_copy(rt, row, **kw):
            return [MenuItem('复制', 0, 0, 10, 10)]
        with mock.patch.object(media.menu, 'open_message_menu', only_copy):
            with self.assertRaises(MediaStrategyError):
                media.save_media(self.rt, 'A', 1, self.td)
        self.assertEqual(self.dismissed, 1)

    def test_stale_rows_outside_viewport_skipped(self):
        # 真机教训(#20 家族):滚动过的行是残影 rect,右键点空 -> no_menu
        class ContainerEl(FakeRow):
            def __init__(self):
                super().__init__('消息', Rect(481, 141, 927, 660), role='list')

        stale = FakeRow('图片', Rect(481, 19, 927, 180))     # 中心 y=109 在容器外
        inside = FakeRow('图片', Rect(481, 511, 927, 180))   # 中心 y=601 在容器内
        rt = FakeRt([stale, inside])

        def app_elements():
            return [ContainerEl()]
        rt.app_elements = app_elements
        n = media.save_media(rt, 'A', 5, self.td)
        self.assertEqual(n, 1)   # 只处理了容器内的那条
        self.assertEqual(len(self.clicked), 1)

    def test_windows_signature_accepted(self):
        # Windows 参数面: friend, number, target_folder, is_maximize,
        # close_weixin, search_pages
        n = media.save_media(self.rt, 'A', 1, self.td,
                             is_maximize=True, close_weixin=True, search_pages=5)
        self.assertEqual(n, 1)


class TestFacade(unittest.TestCase):
    def test_facade_method_exists_and_returns_count(self):
        from pyweixin.linux.auto import Messages
        self.assertTrue(callable(Messages.save_media))
        import inspect
        params = inspect.signature(Messages.save_media).parameters
        for name in ('friend', 'number', 'target_folder', 'is_maximize',
                     'close_weixin', 'search_pages'):
            self.assertIn(name, params)


if __name__ == '__main__':
    unittest.main()
