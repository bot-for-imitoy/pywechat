'''is_scrollable：滚动后必须重取快照，否则读到残影。

2026-12-01 实测 bug：滚动后列表首项明明从「25级管理科学与工程」变成「赵天」，
但 `list_control.children()` 返回的仍是旧内容（快照有 0.3s 缓存且绑定后不刷新），
于是 `is_scrollable()` **恒返回 False** —— 表现成"列表滚不动"。

后果：判断错会导致"以为到底了其实没到底" → **消息漏读**。
'''
import os, sys, unittest
from unittest import mock
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))


class _FakeEl:
    def __init__(self, name):
        self._name = name

    def window_text(self):
        return self._name


class _FakeList:
    """children() 永远返回旧内容（模拟绑定快照不刷新的行为）。"""

    def __init__(self, stale):
        self._stale = stale

    def children(self):
        return [_FakeEl(n) for n in self._stale]

    def window_text(self):
        return '会话'

    def rectangle(self):
        return type('R', (), {'left': 241, 'top': 141,
                              'width': 240, 'height': 797})()


class TestIsScrollableUsesFreshRows(unittest.TestCase):
    def test_uses_fresh_rows_not_stale_children(self):
        """核心回归：必须用 _fresh_rows，不能用 children() 的残影。"""
        from pyweixin.linux import auto

        lst = _FakeList(['旧1', '旧2'])
        calls = {'n': 0}

        def fake_fresh(rt, control):
            calls['n'] += 1
            return ['旧1', '旧2'] if calls['n'] == 1 else ['新1', '新2']

        fake_rt = mock.MagicMock()
        fake_rt.x11.scroll = lambda *a, **k: None

        with mock.patch.object(auto, '_rt', lambda: fake_rt), \
                mock.patch.object(auto.Tools, '_fresh_rows', staticmethod(fake_fresh)):
            self.assertTrue(auto.Tools.is_scrollable(lst))
        self.assertGreaterEqual(calls['n'], 2, '应至少取两次新鲜快照')

    def test_returns_false_when_content_unchanged(self):
        from pyweixin.linux import auto

        lst = _FakeList(['同1', '同2'])
        fake_rt = mock.MagicMock()
        fake_rt.x11.scroll = lambda *a, **k: None

        with mock.patch.object(auto, '_rt', lambda: fake_rt), \
                mock.patch.object(auto.Tools, '_fresh_rows',
                                  staticmethod(lambda rt, c: ['同1', '同2'])):
            self.assertFalse(auto.Tools.is_scrollable(lst))

    def test_empty_list_is_not_scrollable(self):
        from pyweixin.linux import auto

        lst = _FakeList([])
        fake_rt = mock.MagicMock()
        with mock.patch.object(auto, '_rt', lambda: fake_rt):
            self.assertFalse(auto.Tools.is_scrollable(lst))


if __name__ == '__main__':
    unittest.main()
