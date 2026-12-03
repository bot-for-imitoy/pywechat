'''
`Settings.auto_download_size` / `settings.set_auto_download` 的验收测试
（2026-12-03 真机更正：设置在「账号与存储」页、有数字输入框）。
'''
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import settings
from pyweixin.linux.settings import SettingsError, set_auto_download
from pyweixin.platform.base import Rect


class FakeEl:
    def __init__(self, role, name, rect):
        self.role = role
        self._name = name
        self._rect = rect

    def window_text(self):
        return self._name

    def rectangle(self):
        return self._rect

    def is_visible(self):
        return True


class FakeX11:
    def __init__(self):
        self.calls = []

    def click(self, x, y, button=1, count=1):
        self.calls.append(('click', x, y))

    def key(self, spec):
        self.calls.append(('key', spec))

    def type_text(self, t):
        self.calls.append(('type', t))


class FakeRt:
    def __init__(self, elements):
        self._elements = elements
        self.x11 = FakeX11()

    def app_elements(self):
        return list(self._elements)


def row_elements(value='20'):
    return [
        FakeEl('label', '自动下载小于', Rect(676, 675, 84, 22)),
        FakeEl('label', value, Rect(764, 674, 36, 24)),
        FakeEl('label', 'MB的文件', Rect(804, 675, 62, 22)),
        FakeEl('text', '', Rect(764, 674, 36, 24)),
    ]


class TestSetAutoDownload(unittest.TestCase):
    def test_sets_size_via_input_and_reads_back(self):
        rt = FakeRt(row_elements('20'))
        out = set_auto_download(rt, 30, True, settle=0.01)
        self.assertTrue(out['size_supported'])
        self.assertEqual(out['readback'], '20')  # 假件不变 -> 回读仍是旧值
        self.assertIn(('key', 'ctrl+a'), rt.x11.calls)
        self.assertIn(('type', '30'), rt.x11.calls)
        self.assertIn(('key', 'Return'), rt.x11.calls)

    def test_missing_row_raises(self):
        rt = FakeRt([FakeEl('label', '别的', Rect(676, 675, 84, 22))])
        with self.assertRaises(SettingsError):
            set_auto_download(rt, 30, True, settle=0.01)

    def test_missing_input_raises(self):
        els = [e for e in row_elements() if e.role != 'text']
        with self.assertRaises(SettingsError):
            set_auto_download(FakeRt(els), 30, True, settle=0.01)

    def test_bad_size_raises(self):
        with self.assertRaises(SettingsError):
            set_auto_download(FakeRt(row_elements()), 0, True)
        with self.assertRaises(SettingsError):
            set_auto_download(FakeRt(row_elements()), 2048, True)

    def test_state_uses_no_nameless_toggle_blindly(self):
        els = row_elements() + [FakeEl('check box', '', Rect(1047, 677, 28, 16))]
        out = set_auto_download(FakeRt(els), 30, False, settle=0.01)
        self.assertFalse(out['toggle']['ok'])     # 无名开关不盲点

    def test_facade_targets_account_category(self):
        import inspect
        from pyweixin.linux import auto
        src = inspect.getsource(auto.Settings.auto_download_size)
        self.assertIn('账号与存储', src)           # 真机更正：不在「通用」


if __name__ == '__main__':
    unittest.main()
