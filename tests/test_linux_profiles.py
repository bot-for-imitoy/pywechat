'''
好友资料页移植(`pyweixin.linux.contacts` 资料页部分)的验收测试。

覆盖：`parse_profile`（标签：+值 / 键名+值 / 显示名 配对规则，纯函数）、
`open_profile_pane`（名字按钮 hover+点、语义标记等待、失败抛错）、
`get_common_groups`（点数值标签 -> 浮层 list 读取 -> 关浮层）、
`get_friend_profile`（head_image 显式报错）。假件注入，不碰 DISPLAY/AT-SPI。
'''
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import contacts
from pyweixin.linux.contacts import (ProfileNotOpened, get_common_groups,
                                     get_friend_profile, open_profile_pane,
                                     parse_profile)
from pyweixin.platform.base import Rect


class FakeEl:
    def __init__(self, role, name, rect, visible=True, children=None):
        self.role = role
        self._name = name
        self._rect = rect
        self._visible = visible
        self._children = list(children or [])

    def window_text(self):
        return self._name

    def rectangle(self):
        return self._rect

    def is_visible(self):
        return self._visible

    def children(self, **kw):
        return list(self._children)


class FakeX11:
    def __init__(self):
        self.calls = []

    def move(self, x, y):
        self.calls.append(('move', x, y))

    def click(self, x, y, button=1, count=1):
        self.calls.append(('click', x, y))

    def key(self, spec):
        self.calls.append(('key', spec))


class FakeRt:
    def __init__(self, elements):
        self._elements = elements
        self.x11 = FakeX11()
        self.opened = []

    def open_chat(self, friend):
        self.opened.append(friend)

    def app_elements(self):
        out = []

        def flat(e):
            out.append(e)
            for c in e.children():
                flat(c)
        for e in self._elements:
            flat(e)
        return out


def profile_elements():
    """真机排布（郭柄谦 2026-12-03）的最小复刻。"""
    return [
        FakeEl('label', '郭柄谦', Rect(1320, 179, 68, 26)),
        FakeEl('button', '更多', Rect(1452, 179, 24, 24)),
        FakeEl('label', '昵称：', Rect(1320, 209, 36, 19)),
        FakeEl('label', '～漫雾～', Rect(1356, 209, 48, 19)),
        FakeEl('label', '微信号：', Rect(1320, 228, 48, 19)),
        FakeEl('label', 'wxid_g18znf1lop0d22', Rect(1368, 228, 108, 37)),
        FakeEl('label', '地区：', Rect(1320, 265, 36, 19)),
        FakeEl('label', '河北 邯郸', Rect(1356, 265, 51, 19)),
        FakeEl('label', '朋友资料', Rect(1244, 316, 232, 21)),
        FakeEl('label', '备注', Rect(1244, 347, 57, 21)),
        FakeEl('label', '郭柄谦', Rect(1318, 347, 42, 21)),
        FakeEl('label', '共同群聊', Rect(1244, 501, 57, 21)),
        FakeEl('label', '3个', Rect(1318, 501, 22, 21)),
        FakeEl('label', '来源', Rect(1244, 528, 57, 21)),
        FakeEl('label', '朋友验证', Rect(1318, 528, 56, 21)),
        FakeEl('label', '添加时间', Rect(1244, 555, 57, 21)),
        FakeEl('label', '2025-09-12', Rect(1318, 555, 74, 21)),
        FakeEl('button', '发消息', Rect(1253, 620, 59, 59)),
    ]


class TestParseProfile(unittest.TestCase):
    def test_pairs_and_display_name(self):
        els = [FakeEl('label', '微信', Rect(181, 157, 60, 36)),          # 左栏
               FakeEl('button', '置顶', Rect(1232, 61, 44, 32)),        # 标题栏
               FakeEl('button', '更多', Rect(1452, 179, 24, 24))] \
              + profile_elements()
        out = parse_profile(els)
        self.assertEqual(out['显示名'], '郭柄谦')      # 不能命中左栏/标题栏文案
        self.assertEqual(out['昵称'], '～漫雾～')
        self.assertEqual(out['微信号'], 'wxid_g18znf1lop0d22')
        self.assertEqual(out['地区'], '河北 邯郸')
        self.assertEqual(out['备注'], '郭柄谦')
        self.assertEqual(out['共同群聊'], '3个')
        self.assertEqual(out['来源'], '朋友验证')
        self.assertEqual(out['添加时间'], '2025-09-12')

    def test_empty_elements(self):
        self.assertEqual(parse_profile([]), {})


class TestOpenProfilePane(unittest.TestCase):
    def setUp(self):
        self._saved = contacts.panels.open_chat_info

    def tearDown(self):
        contacts.panels.open_chat_info = self._saved

    def test_clicks_name_button_and_waits_marker(self):
        contacts.panels.open_chat_info = lambda rt: None
        name_btn = FakeEl('button', '郭柄谦', Rect(1176, 155, 36, 59))
        rt = FakeRt([name_btn])           # 资料页初始不存在

        def click(x, y, button=1, count=1):
            rt.x11.calls.append(('click', x, y))
            if (x, y) == (1194, 184):     # 点名字按钮后资料页出现
                for e in profile_elements():
                    rt._elements.append(e)
        rt.x11.click = click
        got = open_profile_pane(rt, '郭柄谦', timeout=1.0, poll=0.01)
        self.assertTrue(any((e.window_text() or '') == '朋友资料' for e in got))
        # hover + 点名字按钮中心
        self.assertIn(('move', 1194, 184), rt.x11.calls)
        self.assertIn(('click', 1194, 184), rt.x11.calls)

    def test_idempotent_when_profile_already_open(self):
        contacts.panels.open_chat_info = lambda rt: None
        rt = FakeRt(profile_elements())   # 资料页已开
        got = open_profile_pane(rt, '郭柄谦', timeout=0.5, poll=0.01)
        self.assertTrue(any((e.window_text() or '') == '朋友资料' for e in got))
        self.assertNotIn(('click', 1194, 184), rt.x11.calls)   # 不再点名字按钮

    def test_ensure_chat_view_clicks_sidebar_when_no_session_list(self):
        # 真机教训：客户端停在通讯录页时 open_chat 找不到「会话」列表
        rt = FakeRt([FakeEl('button', '微信', Rect(181, 157, 60, 36))])
        contacts._ensure_chat_view(rt)
        self.assertIn(('click', 211, 175), rt.x11.calls)

    def test_ensure_chat_view_noop_when_chat_visible(self):
        rt = FakeRt([FakeEl('button', '微信', Rect(181, 157, 60, 36)),
                     FakeEl('list', '会话', Rect(241, 141, 240, 797))])
        contacts._ensure_chat_view(rt)
        self.assertNotIn(('click', 211, 175), rt.x11.calls)

    def test_missing_name_button_raises(self):
        contacts.panels.open_chat_info = lambda rt: None
        rt = FakeRt([FakeEl('label', '查找聊天内容', Rect(1172, 247, 72, 19))])
        with self.assertRaises(ProfileNotOpened):
            open_profile_pane(rt, '不存在的人', timeout=0.2, poll=0.01)

    def test_no_marker_raises(self):
        contacts.panels.open_chat_info = lambda rt: None
        name_btn = FakeEl('button', 'A', Rect(1176, 155, 36, 59))
        rt = FakeRt([name_btn])
        with self.assertRaises(ProfileNotOpened):
            open_profile_pane(rt, 'A', timeout=0.2, poll=0.01)


class TestCommonGroups(unittest.TestCase):
    def setUp(self):
        self._saved = contacts.panels.open_chat_info
        contacts.panels.open_chat_info = lambda rt: None

    def tearDown(self):
        contacts.panels.open_chat_info = self._saved

    def test_clicks_value_and_reads_popover(self):
        name_btn = FakeEl('button', '郭柄谦', Rect(1176, 155, 36, 59))
        popover = FakeEl('list', '共同群聊', Rect(1011, 416, 200, 160), children=[
            FakeEl('list item', '25级管理科学与工程', Rect(1011, 416, 200, 50)),
            FakeEl('list item', '25软工闲聊群', Rect(1011, 470, 200, 50)),
            FakeEl('list item', '7️⃣营', Rect(1011, 524, 200, 50)),
        ])
        rt = FakeRt([name_btn] + profile_elements())
        # 点数值标签后浮层才出现
        def on_click():
            if popover not in rt._elements:
                rt._elements.append(popover)
        rt.x11.calls = rt.x11.calls  # noqa
        orig_click = rt.x11.click
        def click(x, y, button=1, count=1):
            orig_click(x, y)
            if (x, y) == (1329, 511):
                on_click()
        rt.x11.click = click
        names = get_common_groups(rt, '郭柄谦', timeout=1.0)
        self.assertEqual(names, ['25级管理科学与工程', '25软工闲聊群', '7️⃣营'])
        self.assertIn(('click', 1329, 511), rt.x11.calls)   # 点了数值标签
        self.assertIn(('click', 1000, 100), rt.x11.calls)   # 读完关浮层

    def test_no_common_section_raises(self):
        rt = FakeRt([FakeEl('button', 'A', Rect(1176, 155, 36, 59)),
                     FakeEl('label', '朋友资料', Rect(1244, 316, 232, 21))])
        with self.assertRaises(ProfileNotOpened):
            get_common_groups(rt, 'A', timeout=0.3)


class TestGetFriendProfile(unittest.TestCase):
    def test_head_image_not_implemented(self):
        with self.assertRaises(NotImplementedError):
            get_friend_profile(FakeRt([]), 'A', head_image='/tmp/a.png')

    def test_facade_signatures(self):
        import inspect
        from pyweixin.linux.auto import Contacts, Navigator
        for name in ('friend', 'head_image', 'search_pages', 'is_maximize',
                     'close_weixin'):
            self.assertIn(name,
                          inspect.signature(Contacts.get_friend_profile).parameters)
        self.assertIn('friend',
                      inspect.signature(Navigator.open_friend_profile).parameters)
        self.assertTrue(callable(Contacts.get_common_groups))


if __name__ == '__main__':
    unittest.main()


class TestMyProfile(unittest.TestCase):
    def setUp(self):
        self._saved = contacts.panels.open_chat_info

    def tearDown(self):
        contacts.panels.open_chat_info = self._saved

    def _env(self):
        toolbar = FakeEl('tool bar', '导航', Rect(181, 61, 60, 877))
        btn = FakeEl('button', '微信', Rect(181, 157, 60, 36))
        return FakeRt([toolbar, btn]), (211, 109)

    def _popover(self):
        return [
            FakeEl('text', '搜索', Rect(279, 106, 200, 26)),
            FakeEl('button', '天枰座', Rect(261, 129, 60, 36)),
            FakeEl('label', '天枰座', Rect(337, 129, 60, 26)),
            FakeEl('label', '微信号：', Rect(337, 159, 48, 19)),
            FakeEl('label', 'Xiao_874216562', Rect(385, 159, 108, 19)),
            FakeEl('label', '地区：', Rect(337, 178, 36, 19)),
            FakeEl('label', '河北 沧州', Rect(373, 178, 51, 19)),
            FakeEl('button', '发消息', Rect(348, 303, 59, 59)),
        ]

    def test_clicks_avatar_slot_above_weixin_button(self):
        rt, pt = self._env()
        pop = self._popover()

        def click(x, y, button=1, count=1):
            rt.x11.calls.append(('click', x, y))
            if (x, y) == pt:
                rt._elements.extend(pop)
        rt.x11.click = click
        els = contacts.open_my_profile(rt, timeout=1.0, poll=0.01)
        self.assertIn(('click', pt[0], pt[1]), rt.x11.calls)
        self.assertTrue(contacts._own_profile_open(els))

    def test_idempotent_when_popover_open(self):
        rt, pt = self._env()
        rt._elements.extend(self._popover())
        els = contacts.open_my_profile(rt, timeout=0.5, poll=0.01)
        self.assertTrue(contacts._own_profile_open(els))
        self.assertNotIn(('click', pt[0], pt[1]), rt.x11.calls)

    def test_parse_my_profile_pairs(self):
        out = contacts.parse_my_profile(self._popover())
        self.assertEqual(out['昵称'], '天枰座')          # 不能命中「搜索」
        self.assertEqual(out['微信号'], 'Xiao_874216562')
        self.assertEqual(out['地区'], '河北 沧州')

    def test_check_my_info_keys_and_head_image(self):
        rt, pt = self._env()
        pop = self._popover()
        rt._elements.extend(pop)
        with self.assertRaises(NotImplementedError):
            contacts.check_my_info(rt, head_image='/tmp/a.png')
        out = contacts.check_my_info(rt)   # 浮层已开 -> 幂等读
        self.assertIn('wxid', out)
        self.assertEqual(out['昵称'], '天枰座')

    def test_friend_profile_not_mistaken_for_own(self):
        # 真机教训：好友资料页（右半屏）也有「微信号：」，不能当「我」的浮层
        friend_side = [FakeEl('label', '微信号：', Rect(1320, 228, 48, 19)),
                       FakeEl('label', 'ForKitten', Rect(1368, 228, 108, 19))]
        self.assertFalse(contacts._own_profile_open(friend_side))
        own_side = [FakeEl('label', '微信号：', Rect(337, 159, 48, 19))]
        self.assertTrue(contacts._own_profile_open(own_side))

    def test_titlebar_button_not_nickname(self):
        els = [FakeEl('button', '置顶', Rect(1232, 61, 44, 32))] + self._popover()
        out = contacts.parse_my_profile(els)
        self.assertEqual(out['昵称'], '天枰座')

    def test_facade_signatures(self):
        import inspect
        from pyweixin.linux.auto import Contacts, Navigator
        self.assertIn('head_image',
                      inspect.signature(Contacts.check_my_info).parameters)
        self.assertIn('is_maximize',
                      inspect.signature(Navigator.open_my_profile).parameters)
