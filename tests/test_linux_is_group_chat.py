'''
`Tools.is_group_chat` 的 Linux 移植(标题栏成员数标签「(8)」存在性判据)的验收测试。

Windows 侧靠 `current_chat_count_label`(auto_id)存在性判断;Linux 无
automation_id,语义等价物 = 可见 label、文本形如 `(N)`、位于顶部标题行。
'''
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import auto
from pyweixin.linux.runtime import (Runtime, RuntimeConfig, SafetyPolicy,
                                    set_default_runtime)
from pyweixin.platform.base import Rect


class FakeEl:
    def __init__(self, role, name, rect, visible=True):
        self.role = role
        self._name = name
        self._rect = rect
        self._visible = visible

    def window_text(self):
        return self._name

    def rectangle(self):
        return self._rect

    def is_visible(self):
        return self._visible


class FakeRt(Runtime):
    def __init__(self, elements):
        super().__init__(driver=object(),
                         config=RuntimeConfig(policy=SafetyPolicy()))
        self._elements = elements

    def app_elements(self):
        return list(self._elements)


class TestIsGroupChat(unittest.TestCase):
    def setUp(self):
        self._saved = None

    def tearDown(self):
        set_default_runtime(None)

    def _run(self, elements):
        set_default_runtime(FakeRt(elements))
        return auto.Tools.is_group_chat()

    def test_group_count_label_in_title(self):
        els = [
            FakeEl('label', '群聊', Rect(497, 106, 28, 21)),
            FakeEl('label', '(8)', Rect(527, 106, 18, 21)),
        ]
        self.assertTrue(self._run(els))

    def test_private_chat_has_no_count_label(self):
        els = [FakeEl('label', '文件传输助手', Rect(497, 106, 84, 21))]
        self.assertFalse(self._run(els))

    def test_count_text_outside_title_strip_ignored(self):
        # 消息/列表里的 "(8)" 文本不算(标题行判据)
        els = [FakeEl('label', '(8)', Rect(600, 500, 18, 21))]
        self.assertFalse(self._run(els))

    def test_wide_label_ignored(self):
        els = [FakeEl('label', '(8)', Rect(527, 106, 300, 21))]
        self.assertFalse(self._run(els))

    def test_non_label_role_ignored(self):
        els = [FakeEl('button', '(8)', Rect(527, 106, 18, 21))]
        self.assertFalse(self._run(els))

    def test_hidden_count_label_ignored(self):
        els = [FakeEl('label', '(8)', Rect(527, 106, 18, 21), visible=False)]
        self.assertFalse(self._run(els))

    def test_plain_numbers_without_parens_ignored(self):
        els = [FakeEl('label', '8', Rect(527, 106, 18, 21))]
        self.assertFalse(self._run(els))

    def test_accepts_windows_style_main_window_arg(self):
        # Windows 签名 is_group_chat(main_window):参数可以传但不必须
        set_default_runtime(FakeRt([FakeEl('label', '(3)', Rect(527, 106, 18, 21))]))
        self.assertTrue(auto.Tools.is_group_chat(main_window='群聊'))


if __name__ == '__main__':
    unittest.main()
