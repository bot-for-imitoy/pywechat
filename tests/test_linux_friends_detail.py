'''
`Contacts.get_friends_detail`（通讯录逐行资料采集）与
`get_tags`/`get_recent_groups` 计划守卫 的验收测试。

守卫测试的意图（与 test_manage_still_planned 同族）：这两个函数依赖
「通讯录管理」窗口（DEVIATIONS 6.15：入口未开放），**无入口不冒充已完成**。
'''
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from unittest import mock
from pyweixin.linux import contacts
from pyweixin.linux.contacts import (ProfileNotOpened, get_friends_detail,
                                     parse_profile, read_contact_profile)
from pyweixin.platform.base import Rect


class FakeEl:
    def __init__(self, role, name, rect, children=None):
        self.role = role
        self._name = name
        self._rect = rect
        self._children = list(children or [])

    def window_text(self):
        return self._name

    def rectangle(self):
        return self._rect

    def is_visible(self):
        return True

    def children(self, **kw):
        return list(self._children)


class FakeX11:
    def __init__(self):
        self.calls = []

    def click(self, x, y, button=1, count=1):
        self.calls.append(('click', x, y))

    def move(self, x, y):
        self.calls.append(('move', x, y))

    def key(self, spec):
        self.calls.append(('key', spec))

    def type_text(self, t):
        self.calls.append(('type', t))


class FakeRt:
    def __init__(self, elements):
        self._elements = elements
        self.x11 = FakeX11()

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
    return [
        FakeEl('label', '朋友资料', Rect(1244, 316, 232, 21)),
        FakeEl('label', '昵称：', Rect(1320, 209, 36, 19)),
        FakeEl('label', '某人', Rect(1356, 209, 48, 19)),
        FakeEl('label', '共同群聊', Rect(1244, 501, 57, 21)),
        FakeEl('label', '1个', Rect(1318, 501, 22, 21)),
    ]


class TestReadContactProfile(unittest.TestCase):
    def test_clicks_row_then_reads_profile(self):
        row = FakeEl('list item', '张三', Rect(241, 200, 240, 65))
        rt = FakeRt([row])

        def click(x, y, button=1, count=1):
            rt.x11.calls.append(('click', x, y))
            if not any((e.window_text() or '') == '朋友资料'
                       for e in rt._elements):
                for e in profile_elements():
                    rt._elements.append(e)
        rt.x11.click = click
        out = read_contact_profile(rt, '张三', timeout=1.0, poll=0.01)
        self.assertEqual(out['昵称'], '某人')

    def test_stale_pane_not_accepted_when_previous_given(self):
        row = FakeEl('list item', '张三', Rect(241, 200, 240, 65))
        rt = FakeRt([row] + profile_elements())   # 面板内容自始不变（残影）
        same = parse_profile(profile_elements())
        with self.assertRaises(ProfileNotOpened):
            read_contact_profile(rt, '张三', previous=same,
                                 timeout=0.2, poll=0.01)

    def test_missing_row_raises(self):
        rt = FakeRt([FakeEl('list item', '别人', Rect(241, 200, 240, 65))])
        with self.assertRaises(ProfileNotOpened):
            read_contact_profile(rt, '张三', timeout=0.2, poll=0.01)


class TestGetFriendsDetail(unittest.TestCase):
    @staticmethod
    def _patch_names(*names):
        return mock.patch.object(
            contacts, 'collect_section',
            lambda rt, c, p, **k: (list(names), None))

    def test_loop_collects_and_limits(self):
        rows = [FakeEl('list item', n, Rect(241, 200 + i * 65, 240, 65))
                for i, n in enumerate(('甲', '乙', '丙'))]
        lst = FakeEl('list', '联系人', Rect(241, 141, 240, 700), children=rows)
        rt = FakeRt([lst])

        counter = {'n': 0}

        def click(x, y, button=1, count=1):
            rt.x11.calls.append(('click', x, y))
            counter['n'] += 1
            els = profile_elements()   # 内容随点击变化（模拟换人）：改昵称值
            els[2] = FakeEl('label', f'人{counter["n"]}', Rect(1356, 209, 48, 19))
            rt._elements = [lst] + els
        rt.x11.click = click
        with self._patch_names('甲', '乙', '丙'):
            out = get_friends_detail(rt, interval=0, limit=2)
        self.assertEqual(len(out), 2)            # limit 生效
        for d in out:
            self.assertIn('昵称', d)

    def test_is_json_returns_string(self):
        rows = [FakeEl('list item', '甲', Rect(241, 200, 240, 65))]
        lst = FakeEl('list', '联系人', Rect(241, 141, 240, 700), children=rows)
        rt = FakeRt([lst])

        def click(x, y, button=1, count=1):
            rt._elements = [lst] + profile_elements()
        rt.x11.click = click
        with self._patch_names('甲'):
            out = get_friends_detail(rt, interval=0, is_json=True, limit=1)
        self.assertIsInstance(out, str)
        self.assertIn('昵称', out)

    def test_single_failure_does_not_abort_loop(self):
        rows = [FakeEl('list item', n, Rect(241, 200 + i * 65, 240, 65))
                for i, n in enumerate(('甲', '乙'))]
        lst = FakeEl('list', '联系人', Rect(241, 141, 240, 700), children=rows)
        rt = FakeRt([lst])
        calls = {'n': 0}

        def click(x, y, button=1, count=1):
            calls['n'] += 1
            if calls['n'] == 1:
                return                      # 第一行点不开资料页 -> error 记录
            rt._elements = [lst] + profile_elements()
        rt.x11.click = click
        with self._patch_names('甲', '乙'):
            out = get_friends_detail(rt, interval=0, limit=2)
        self.assertEqual(len(out), 2)
        self.assertIn('error', out[0])
        self.assertIn('昵称', out[1])


class TestPlannedGuards(unittest.TestCase):
    def test_tags_and_recent_groups_still_planned(self):
        # 依赖不可达入口（通讯录管理窗口/快捷操作 fail-closed）——不冒充完成；
        # open_note 已真正实现（2026-12-03），从守卫名单移除
        from pyweixin.linux import compat
        for name in ('WeChatAuto.Contacts.get_tags',
                     'WeChatAuto.Contacts.get_recent_groups',
                     'WeChatAuto.Contacts.check_new_friends',
                     'Navigator.open_chatfiles',
                     'Navigator.open_add_friend_panel'):
            spec = compat.get(name)
            self.assertEqual(spec.status, 'planned', name)


if __name__ == '__main__':
    unittest.main()


class TestSectionDetails(unittest.TestCase):
    """get_wecom/ser/offAcc_detail：同内核、分区参数、同切片差异。"""

    def _env(self, rows):
        lst = FakeEl('list', '联系人', Rect(241, 141, 240, 700), children=rows)
        return FakeRt([lst])

    def _run(self, fn, names, expect_prefix, **kw):
        rt = self._env([FakeEl('list item', n, Rect(241, 200, 240, 65))
                        for n in names])
        captured = {}

        def fake_collect(rt_, container, prefix, **k):
            captured['prefix'] = prefix
            return (list(names), None)

        counter = {'n': 0}

        def fake_click(x, y, button=1, count=1):
            counter['n'] += 1
            els = [FakeEl('label', '朋友资料', Rect(1244, 316, 232, 21)),
                   FakeEl('label', '昵称：', Rect(1320, 209, 36, 19)),
                   FakeEl('label', f'人{counter["n"]}', Rect(1356, 209, 48, 19))]
            rt._elements = [rt._elements[0]] + els

        rt.x11.click = fake_click
        with mock.patch.object(contacts, 'collect_section', fake_collect), \
             mock.patch.object(contacts, 'open_profile_pane',
                               lambda rt_, name, **k: [
                                   FakeEl('label', '朋友资料', Rect(1244, 316, 232, 21))]):
            pass
        # read_contact_profile 走点击行 -> 资料页；用 open_profile_pane 不适用，
        # 这里 patch read_contact_profile 为内容变化的假
        state = {'n': 0}

        def fake_read(rt_, name, previous=None, **k):
            state['n'] += 1
            return {'昵称': f'人{state["n"]}', '_name': name}

        with mock.patch.object(contacts, 'collect_section', fake_collect), \
             mock.patch.object(contacts, 'read_contact_profile', fake_read):
            out = fn(rt, interval=0, **kw)
        self.assertEqual(captured['prefix'], expect_prefix)
        return out

    def test_wecom_uses_wecom_section(self):
        out = self._run(contacts.get_wecom_friends_detail, ['甲', '乙'],
                        '企业微信联系人')
        self.assertEqual(len(out), 2)

    def test_seracc_and_offacc_share_section(self):
        out1 = self._run(contacts.get_serAcc_detail, ['号1'], '公众号、服务号')
        out2 = self._run(contacts.get_offAcc_detail, ['号1'], '公众号、服务号')
        self.assertEqual(len(out1), 1)
        self.assertEqual(len(out2), 1)

    def test_json_mode(self):
        out = self._run(contacts.get_serAcc_detail, ['号1'], '公众号、服务号',
                        is_json=True)
        self.assertIsInstance(out, str)
