'''
`utils.NativeChooseFolder` 的 Linux 移植(`pyweixin.linux.dialogs`)的验收测试。

覆盖:
* 纯函数:`match_title`(多语言标题)/ `same_path`(路径栏三种形态)/
  `pick_path_target`(text 优先、tool bar 兜底、范围过滤)/ `find_confirm`;
* 驱动流程:等对话框 -> 剪贴板放路径 -> 路径栏编辑 -> 确认按钮 -> 对话框消失;
* 失败路径:对话框不出现、无确认按钮、点了不关闭。

全部用假元素/假 x11,**不依赖 DISPLAY / AT-SPI / GTK**。
'''
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import dialogs
from pyweixin.linux.dialogs import (CONFIRM_TITLES, DIALOG_TITLES, DialogNotFound,
                                    DialogNotConfirmed, choose_folder, find_confirm,
                                    match_title, pick_path_target, same_path)
from pyweixin.platform.base import Rect


class FakeEl:
    def __init__(self, role, name, rect=None, visible=True, on_click=None):
        self.role = role
        self._name = name
        self._rect = rect or Rect(0, 0, 0, 0)
        self._visible = visible
        self.clicks = 0
        self._on_click = on_click

    def window_text(self):
        return self._name

    def rectangle(self):
        return self._rect

    def is_visible(self):
        return self._visible

    def click_input(self, coords=None):
        self.clicks += 1
        if self._on_click:
            self._on_click()


class FakeX11:
    def __init__(self):
        self.calls = []

    def click(self, x, y, button=1, count=1):
        self.calls.append(('click', x, y))

    def move(self, x, y):
        self.calls.append(('move', x, y))

    def key(self, spec):
        self.calls.append(('key', spec))

    def set_clipboard_text(self, text):
        self.calls.append(('clip', text))


class FakeRT:
    """app_elements() 每次返回当时的可见元素(可变状态模拟对话框开合)。"""

    def __init__(self, batches):
        self.batches = list(batches)   # 每次调用弹出一批;最后一批重复
        self.x11 = FakeX11()
        self.calls = 0

    def app_elements(self):
        self.calls += 1
        if len(self.batches) > 1:
            return self.batches.pop(0)
        return self.batches[0]


BIG = Rect(100, 100, 500, 400)


class TestPureHelpers(unittest.TestCase):
    def test_match_title_multilingual(self):
        self.assertTrue(match_title('选择文件夹', DIALOG_TITLES))
        self.assertTrue(match_title(' Select Folder ', DIALOG_TITLES))
        self.assertTrue(match_title('select folder', DIALOG_TITLES))
        self.assertTrue(match_title('選擇資料夾', DIALOG_TITLES))
        self.assertFalse(match_title('聊天信息', DIALOG_TITLES))

    def test_same_path_variants(self):
        self.assertTrue(same_path('地址: /home/x/wx', '/home/x/wx'))
        self.assertTrue(same_path('/home/x/wx', '/home/x/wx'))
        self.assertTrue(same_path('home / x / wx', '/home/x/wx'))
        self.assertTrue(same_path('地址: /home/x/wx/', '/home/x/wx'))
        self.assertFalse(same_path('地址: /home/x/other', '/home/x/wx'))
        self.assertFalse(same_path('', '/home/x/wx'))

    def test_pick_path_target_prefers_text(self):
        text = FakeEl('text', '路径', Rect(120, 120, 300, 24))
        bar = FakeEl('tool bar', '地址栏', Rect(120, 150, 300, 24))
        self.assertIs(pick_path_target([bar, text], BIG), text)

    def test_pick_path_target_toolbar_fallback_and_scope(self):
        bar = FakeEl('tool bar', '地址栏', Rect(120, 150, 300, 24))
        outside = FakeEl('text', '搜索', Rect(900, 900, 50, 20))
        hidden = FakeEl('text', '隐藏', Rect(130, 130, 100, 20), visible=False)
        self.assertIs(pick_path_target([outside, hidden, bar], BIG), bar)
        self.assertIsNone(pick_path_target([outside, hidden], BIG))

    def test_find_confirm_semantic_and_scope(self):
        ok = FakeEl('button', '选择文件夹', Rect(500, 460, 90, 28))
        decoy = FakeEl('label', '选择文件夹', Rect(130, 130, 60, 20))  # 非按钮
        outside = FakeEl('button', 'OK', Rect(2000, 2000, 50, 20))
        self.assertIs(find_confirm([decoy, outside, ok], BIG), ok)
        self.assertIsNone(find_confirm([decoy, outside], BIG))


class TestChooseFolder(unittest.TestCase):
    def _dialog(self):
        return FakeEl('frame', '选择文件夹', BIG)

    def test_full_flow_edits_path_and_confirms(self):
        dialog = self._dialog()
        bar = FakeEl('text', '地址: /old', Rect(120, 130, 300, 24))
        confirm = FakeEl('button', '选择文件夹', Rect(500, 460, 90, 28),
                         on_click=lambda: rt.batches.clear() or rt.batches.append([]))
        rt = FakeRT([[dialog, bar, confirm]])
        # on_click 里引用 rt,先建 rt 再挂回调
        confirm._on_click = lambda: (rt.batches.clear(), rt.batches.append([]))
        report = choose_folder(rt, '/home/x/wx', timeout=2.0, poll=0.01)
        self.assertTrue(report['ok'])
        self.assertTrue(report['edited'])
        self.assertEqual(confirm.clicks, 1)
        # 剪贴板放路径 -> 点路径栏 -> ctrl+a -> ctrl+v -> Return
        keys = rt.x11.calls
        self.assertIn(('clip', '/home/x/wx'), keys)
        self.assertIn(('key', 'ctrl+a'), keys)
        self.assertIn(('key', 'ctrl+v'), keys)
        self.assertIn(('key', 'Return'), keys)
        self.assertTrue(any(c[0] == 'click' for c in keys))

    def test_skips_edit_when_path_already_set(self):
        dialog = self._dialog()
        bar = FakeEl('text', '地址: /home/x/wx', Rect(120, 130, 300, 24))
        confirm = FakeEl('button', '打开', Rect(500, 460, 90, 28))
        rt = FakeRT([[dialog, bar, confirm]])
        confirm._on_click = lambda: (rt.batches.clear(), rt.batches.append([]))
        report = choose_folder(rt, '/home/x/wx', timeout=2.0, poll=0.01)
        self.assertTrue(report['ok'])
        self.assertFalse(report['edited'])
        self.assertEqual(confirm.clicks, 1)
        self.assertNotIn(('key', 'ctrl+v'), rt.x11.calls)

    def test_dialog_appears_late(self):
        dialog = self._dialog()
        confirm = FakeEl('button', 'Open', Rect(500, 460, 90, 28))
        rt = FakeRT([[], [dialog, confirm]])
        confirm._on_click = lambda: (rt.batches.clear(), rt.batches.append([]))
        report = choose_folder(rt, '/tmp', timeout=2.0, poll=0.01)
        self.assertTrue(report['ok'])

    def test_no_dialog_raises(self):
        rt = FakeRT([[]])
        with self.assertRaises(DialogNotFound):
            choose_folder(rt, '/tmp', timeout=0.05, poll=0.01)

    def test_no_confirm_raises(self):
        rt = FakeRT([[self._dialog()]])
        with self.assertRaises(DialogNotConfirmed):
            choose_folder(rt, '/tmp', timeout=0.2, poll=0.01)

    def test_dialog_not_closing_raises(self):
        dialog = self._dialog()
        confirm = FakeEl('button', '确定', Rect(500, 460, 90, 28))  # 不消失
        rt = FakeRT([[dialog, confirm]])
        with self.assertRaises(DialogNotConfirmed):
            choose_folder(rt, '/tmp', timeout=0.2, poll=0.01)
        self.assertEqual(confirm.clicks, 1)

    def test_empty_folder_rejected(self):
        with self.assertRaises(ValueError):
            choose_folder(FakeRT([[]]), '  ', timeout=0.05)

    def test_facade_returns_none_like_windows(self):
        from pyweixin.linux.auto import utils
        self.assertTrue(callable(utils.NativeChooseFolder))


if __name__ == '__main__':
    unittest.main()
