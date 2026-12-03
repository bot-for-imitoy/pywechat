'''
`FriendSettings` 移植(`pyweixin.linux.friend_settings`)的验收测试。

重点钉死老板批示的安全策略：
* `clear_chat_history` 默认 confirm=False -> **只点「取消」，绝不点「确定」**；
* `delete_friend`/`block_friend`/`change_privacy` 只点对应菜单项（单测覆盖，
  不真机演练）；
* `change_remark` 电话字段显式报错（不静默忽略）。
'''
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import friend_settings as fs
from pyweixin.linux.menu import MenuItem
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

    def move(self, x, y):
        self.calls.append(('move', x, y))


class FakeRt:
    def __init__(self, elements=None):
        self._elements = list(elements or [])
        self.x11 = FakeX11()
        self.opened = []

    def open_chat(self, friend):
        self.opened.append(friend)

    def app_elements(self):
        return list(self._elements)


def items(*names):
    return [MenuItem(n, 1093, 172 + i * 33, 152, 33) for i, n in enumerate(names)]


class TestMoreMenu(unittest.TestCase):
    def test_never_clicks_sidebar_dangerous_more(self):
        # safe_zones：侧边栏底部「更多」(193,886) 是 fail-closed 危险墨迹按钮
        els = [FakeEl('button', '更多', Rect(193, 886, 36, 36)),   # 危险
               FakeEl('button', '更多', Rect(1452, 179, 24, 24)),  # 资料页
               FakeEl('label', '朋友资料', Rect(1244, 316, 232, 21))]
        rt = FakeRt(els)
        with mock.patch.object(fs, '_profile_els', lambda *a, **k: els), \
             mock.patch.object(fs.menu, 'list_items', lambda **k: items('x')):
            fs.open_more_menu(rt, 'A')
        clicked = [c for c in rt.x11.calls if c[0] == 'click']
        self.assertIn(('click', 1464, 191), clicked)       # 资料页更多中心
        self.assertNotIn(('click', 211, 904), clicked)     # 侧边栏更多绝不点


class TestStarFriend(unittest.TestCase):
    def test_stars_via_menu_item(self):
        rt = FakeRt()
        clicked = []
        with mock.patch.object(fs, 'open_more_menu',
                               lambda *a, **k: items('设置备注和标签',
                                                     '设为星标朋友')), \
             mock.patch.object(fs.menu, 'click',
                               lambda rt, it, **k: clicked.append((it.name, k))):
            out = fs.star_friend(rt, 'A', 1)
        self.assertTrue(out['ok'])
        self.assertEqual(clicked[0][0], '设为星标朋友')
        self.assertFalse(clicked[0][1].get('allow_safe_only', True))  # 显式放行

    def test_unstars_via_menu_item(self):
        rt = FakeRt()
        clicked = []
        with mock.patch.object(fs, 'open_more_menu',
                               lambda *a, **k: items('取消星标朋友')), \
             mock.patch.object(fs.menu, 'click',
                               lambda rt, it, **k: clicked.append(it.name)):
            out = fs.star_friend(rt, 'A', 0)
        self.assertTrue(out['changed'])
        self.assertEqual(clicked, ['取消星标朋友'])

    def test_noop_when_already_target(self):
        rt = FakeRt()
        with mock.patch.object(fs, 'open_more_menu',
                               lambda *a, **k: items('取消星标朋友')), \
             mock.patch.object(fs.menu, 'click') as c:
            out = fs.star_friend(rt, 'A', 1)      # 想星标但已是星标
        self.assertFalse(out['changed'])
        c.assert_not_called()


class TestChangeRemark(unittest.TestCase):
    def _env(self):
        return [
            FakeEl('text', '修改备注名', Rect(1204, 279, 284, 28)),
            FakeEl('text', '修改描述', Rect(1204, 571, 284, 31)),
            FakeEl('button', '完成', Rect(1224, 773, 112, 30)),
            FakeEl('button', '取消', Rect(1360, 773, 112, 30)),
        ]

    def test_fills_remark_and_clicks_done(self):
        rt = FakeRt(self._env())
        with mock.patch.object(fs, 'open_more_menu',
                               lambda *a, **k: items('设置备注和标签')), \
             mock.patch.object(fs.menu, 'click'), \
             mock.patch.object(fs, '_profile_els', lambda *a, **k: []):
            out = fs.change_remark(rt, 'A', 'zz测试')
        self.assertTrue(out['ok'])
        self.assertIn(('key', 'ctrl+a'), rt.x11.calls)
        self.assertIn(('type', 'zz测试'), rt.x11.calls)
        self.assertIn(('click', 1280, 788), rt.x11.calls)   # 「完成」中心

    def test_phone_fields_raise(self):
        with self.assertRaises(NotImplementedError):
            fs.change_remark(FakeRt(), 'A', 'x', phoneNum='138')

    def test_missing_remark_field_raises(self):
        rt = FakeRt([FakeEl('button', '完成', Rect(1, 1, 10, 10))])
        with mock.patch.object(fs, 'open_more_menu',
                               lambda *a, **k: items('设置备注和标签')), \
             mock.patch.object(fs.menu, 'click'):
            with self.assertRaises(fs.FriendSettingsError):
                fs.change_remark(rt, 'A', 'x')


class TestClearChatHistoryPolicy(unittest.TestCase):
    def _env(self, with_confirm=True):
        els = [FakeEl('button', '清空聊天记录', Rect(1178, 386, 210, 19))]
        if with_confirm:
            els += [FakeEl('button', '确定', Rect(700, 500, 80, 30)),
                    FakeEl('button', '取消', Rect(790, 500, 80, 30))]
        return els

    def test_default_reaches_confirm_then_cancels(self):
        # 策略钉死：confirm=False 时「确定」的坐标**绝不允许**出现在点击序列
        rt = FakeRt(self._env())
        with mock.patch.object(fs, 'panels') as p:
            p.open_chat_info = lambda rt: None
            out = fs.clear_chat_history(rt, 'A')     # 默认 confirm=False
        self.assertFalse(out['confirmed'])
        self.assertTrue(out['cancelled'])
        clicked = [c for c in rt.x11.calls if c[0] == 'click']
        self.assertIn(('click', 830, 515), clicked)      # 取消 中心被点
        self.assertNotIn(('click', 740, 515), clicked)   # 确定 中心绝不被点

    def test_explicit_confirm_clicks_ok(self):
        rt = FakeRt(self._env())
        with mock.patch.object(fs, 'panels') as p:
            p.open_chat_info = lambda rt: None
            out = fs.clear_chat_history(rt, 'A', confirm=True)
        self.assertTrue(out['confirmed'])
        clicked = [c for c in rt.x11.calls if c[0] == 'click']
        self.assertIn(('click', 740, 515), clicked)

    def test_no_confirm_box_raises(self):
        rt = FakeRt(self._env(with_confirm=False))
        with mock.patch.object(fs, 'panels') as p:
            p.open_chat_info = lambda rt: None
            with self.assertRaises(fs.FriendSettingsError):
                fs.clear_chat_history(rt, 'A')


class TestDestructiveUnitOnly(unittest.TestCase):
    """delete/block/privacy：只验菜单路由（真机不演练）。"""

    def _run(self, fn, menu_names, item, **kw):
        rt = FakeRt()
        clicked = []
        with mock.patch.object(fs, 'open_more_menu',
                               lambda *a, **k: items(*menu_names)), \
             mock.patch.object(fs.menu, 'click',
                               lambda rt, it, **k: clicked.append(it.name)), \
             mock.patch.object(fs, '_profile_els', lambda *a, **k: []):
            out = fn(rt, 'A', **kw)
        return out, clicked

    def test_delete_friend_routes_menu_item(self):
        out, clicked = self._run(fs.delete_friend, ('删除联系人',), None)
        self.assertEqual(clicked, ['删除联系人'])

    def test_block_friend_roundtrip_items(self):
        out, clicked = self._run(fs.block_friend, ('加入黑名单',), None, state=1)
        self.assertEqual(clicked, ['加入黑名单'])
        out, clicked = self._run(fs.block_friend, ('移出黑名单',), None, state=0)
        self.assertEqual(clicked, ['移出黑名单'])

    def test_change_privacy_opens_panel(self):
        els = [FakeEl('label', '不让他看', Rect(1, 1, 10, 10))]
        rt = FakeRt(els)
        with mock.patch.object(fs, 'open_more_menu',
                               lambda *a, **k: items('设置朋友权限')), \
             mock.patch.object(fs.menu, 'click'), \
             mock.patch.object(fs, '_profile_els', lambda *a, **k: []):
            out = fs.change_privacy(rt, 'A')
        self.assertTrue(out['ok'])
        self.assertIn('逐项开关未实现', out['note'])


class TestFacadeSignatures(unittest.TestCase):
    def test_facade_methods_exist(self):
        from pyweixin.linux.auto import FriendSettings
        for n in ('star_friend', 'change_remark', 'clear_chat_history',
                  'delete_friend', 'block_friend', 'change_privacy'):
            self.assertTrue(callable(getattr(FriendSettings, n)), n)
        import inspect
        self.assertIn('confirm',
                      inspect.signature(
                          FriendSettings.clear_chat_history).parameters)


if __name__ == '__main__':
    unittest.main()
