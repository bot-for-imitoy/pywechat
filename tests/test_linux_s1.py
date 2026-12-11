'''
S1 验收测试：会话 dump、批量发送、未读、解析、方向、监听。

全部用伪 driver / 伪快照，不连 AT-SPI、不碰微信。
监听相关用例注入假时钟与假 sleep，毫秒级跑完，且每个用例都验证"能停下来"。
'''
import os
import sys
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from pyweixin import linux
from pyweixin.linux import empirical, monitor, parsing, pixels, sessions
from pyweixin.linux.models import ChatRow, Message
from pyweixin.linux.runtime import Runtime, RuntimeConfig, set_default_runtime
from pyweixin.linux.safety import (AllowList, AuditLog, DryRunResult, SafetyPolicy,
                                   SendBlocked)

SAMPLE_ROWS = [
    '文件传输助手\n\n\n',
    '公众号\n[5条] 某某直播间: 直播\n20:00\n',
    '测试群B\n\n\n消息免打扰\n',
    '好友群C\n[2条] 张三: 在吗\n昨天 08:08\n',
    '好友D\n\n2026年11月20日\n',
]


# --------------------------------------------------------------------------- #
# 伪实现
# --------------------------------------------------------------------------- #
class FakeClient:
    def __init__(self, rows=None, messages=None, current='文件传输助手'):
        self._rows = list(rows or SAMPLE_ROWS)
        self._messages = list(messages or ['hello'])
        self._current = current
        self.opened = []
        self.read_calls = 0

    def session_rows(self):
        return list(self._rows)

    def read_messages(self, count=10):
        self.read_calls += 1
        return [{'content': m, 'type': empirical.classify_text(m), 'sender': None,
                 'role': 'list item'} for m in self._messages[-count:]]

    def current_chat(self):
        return self._current

    def open_chat(self, friend):
        self.opened.append(friend)
        self._current = friend
        return None

    def message_items(self):
        return []


class FakeRuntime(Runtime):
    '''只替换数据来源，其余（安全策略、错误归一化）用真实实现。'''

    def __init__(self, client=None, policy=None):
        super().__init__(driver=object(),
                         config=RuntimeConfig(policy=policy or SafetyPolicy()))
        self._fake = client or FakeClient()

    @property
    def client(self):
        return self._fake

    def session_rows(self):
        from pyweixin.linux.empirical import parse_chat_row
        return [parse_chat_row(r) for r in self._fake.session_rows()]

    def read_messages(self, count=10):
        from pyweixin.linux.models import Message
        return [Message(content=m['content'], kind=m.get('type') or 'text',
                        sender=m.get('sender'))
                for m in self._fake.read_messages(count)]

    def current_chat(self):
        return self._fake.current_chat()

    def open_chat(self, friend):
        return self._fake.open_chat(friend)

    @property
    def x11(self):
        return self._x11 if hasattr(self, '_x11') else None


class FakeX11:
    def __init__(self, raw=b'', width=0, height=0):
        self.raw, self.width, self.height = raw, width, height
        self.calls = []

    def capture_rgb(self, region, scale=1):
        self.calls.append((tuple(region), scale))
        return self.width, self.height, self.raw


def install(rt):
    set_default_runtime(rt)
    return rt


# --------------------------------------------------------------------------- #
class TestDumpSessions(unittest.TestCase):
    def setUp(self):
        self.rt = install(FakeRuntime())

    def tearDown(self):
        set_default_runtime(None)

    def test_dump_all(self):
        out = linux.WeChatAuto.Messages.dump_sessions()
        self.assertEqual(len(out), 5)
        self.assertEqual(out[0], ('文件传输助手', '', ''))
        name, ts, msg = out[1]
        self.assertEqual(name, '公众号')
        self.assertEqual(ts, '20:00')
        self.assertIn('[5条]', msg)

    def test_dump_chat_only(self):
        out = linux.WeChatAuto.Messages.dump_sessions(chat_only=True)
        names = [r[0] for r in out]
        self.assertIn('公众号', names)
        self.assertNotIn('文件传输助手', names)

    def test_dump_recent_today(self):
        out = linux.WeChatAuto.Messages.dump_recent_sessions(recent='Today')
        names = [r[0] for r in out]
        self.assertIn('公众号', names)
        self.assertNotIn('好友群C', names)   # 昨天

    def test_dump_recent_week(self):
        out = linux.WeChatAuto.Messages.dump_recent_sessions(recent='Week')
        names = [r[0] for r in out]
        self.assertIn('好友群C', names)

    def test_dump_recent_invalid(self):
        with self.assertRaises(ValueError):
            linux.WeChatAuto.Messages.dump_recent_sessions(recent='Decade')

    def test_find_friend(self):
        found, row = linux.Navigator.find_friend_in_SessionList('好友群C')
        self.assertTrue(found)
        self.assertIsInstance(row, ChatRow)
        self.assertEqual(row.unread, 2)

    def test_find_friend_missing(self):
        found, row = linux.Navigator.find_friend_in_SessionList('不存在的人')
        self.assertFalse(found)
        self.assertIsNone(row)


class TestUnread(unittest.TestCase):
    def setUp(self):
        self.rows = [empirical.parse_chat_row(r) for r in SAMPLE_ROWS]

    def test_total_excludes_muted(self):
        # 5(公众号) + 2(闲聊群)；免打扰群没有数字
        self.assertEqual(sessions.total_unread(self.rows), 7)

    def test_total_zero_not_none(self):
        rows = [empirical.parse_chat_row('A\n\n\n')]
        self.assertEqual(sessions.total_unread(rows), 0)
        self.assertIs(sessions.total_unread(rows), 0)

    def test_unread_summary(self):
        summary = sessions.unread_summary(self.rows)
        self.assertEqual(summary, {'公众号': 5, '好友群C': 2})

    def test_muted_excluded_but_counted_when_asked(self):
        rows = [ChatRow(name='群', unread=3, muted=True)]
        self.assertEqual(sessions.total_unread(rows), 0)
        self.assertEqual(sessions.total_unread(rows, include_muted=True), 3)

    def test_utils_facade(self):
        install(FakeRuntime())
        try:
            self.assertEqual(linux.utils.get_new_message_num(), 7)
            self.assertEqual(linux.utils.scan_for_new_messages(),
                             {'公众号': 5, '好友群C': 2})
        finally:
            set_default_runtime(None)


class TestSendMessagesToFriends(unittest.TestCase):
    def setUp(self):
        self.audit = os.path.join('/tmp', f'audit-{os.getpid()}.jsonl')
        Policy = lambda **kw: SafetyPolicy(dry_run=True, audit=AuditLog(path=self.audit), **kw)
        self.rt = install(FakeRuntime(policy=Policy(allow=AllowList({'A', 'B'}))))

    def tearDown(self):
        set_default_runtime(None)

    def test_dry_run_returns_results(self):
        res = linux.WeChatAuto.Messages.send_messages_to_friends(
            ['A', 'B'], [['a1', 'a2'], ['b1']])
        self.assertEqual(len(res), 3)
        self.assertTrue(all(isinstance(r, DryRunResult) for r in res))
        self.assertEqual([r.friend for r in res], ['A', 'A', 'B'])

    def test_length_mismatch(self):
        with self.assertRaises(ValueError):
            linux.WeChatAuto.Messages.send_messages_to_friends(['A'], [['a'], ['b']])

    def test_blocked_midway_aborts(self):
        rt = install(FakeRuntime(policy=SafetyPolicy(
            dry_run=True, allow=AllowList({'A'}), audit=AuditLog(path=self.audit))))
        with self.assertRaises(Exception) as ctx:
            linux.WeChatAuto.Messages.send_messages_to_friends(
                ['A', '陌生人'], [['ok'], ['nope']])
        self.assertEqual(getattr(ctx.exception, 'kind', None), 'blocked')

    def test_does_not_bypass_rate_limit_in_live(self):
        policy = SafetyPolicy.live(names={'A'}, min_interval=0.0, per_minute=2)
        policy.audit = AuditLog(path=self.audit)
        install(FakeRuntime(policy=policy))
        with self.assertRaises(Exception):
            linux.WeChatAuto.Messages.send_messages_to_friends(
                ['A'], [['1', '2', '3']])


class TestCheckNewMessages(unittest.TestCase):
    def setUp(self):
        self.audit = os.path.join('/tmp', f'audit2-{os.getpid()}.jsonl')
        self.client = FakeClient()
        self.policy = SafetyPolicy(dry_run=True, allow=AllowList({'公众号'}),
                                   audit=AuditLog(path=self.audit))
        install(FakeRuntime(client=self.client, policy=self.policy))

    def tearDown(self):
        set_default_runtime(None)

    def test_default_does_not_open_chats(self):
        out = linux.WeChatAuto.Messages.check_new_messages()
        self.assertEqual(out, {'公众号': 5, '好友群C': 2})
        self.assertEqual(self.client.opened, [])

    def test_open_chat_respects_allowlist(self):
        out = linux.WeChatAuto.Messages.check_new_messages(open_chat=True)
        # 只有白名单里的「公众号」被打开
        self.assertEqual(self.client.opened, ['公众号'])
        self.assertIn('公众号', out)
        self.assertNotIn('好友群C', out)


class TestParsing(unittest.TestCase):
    def test_parse_messages_types(self):
        contents, senders, types = parsing.parse_messages(
            ['[图片]', '[文件] a.pdf', '普通文本'])
        self.assertEqual(contents, ['[图片]', '[文件] a.pdf', '普通文本'])
        self.assertEqual(types, ['image', 'file', 'text'])
        self.assertEqual(senders, [None, None, None])

    def test_parse_messages_accepts_message_and_dict(self):
        _, senders, types = parsing.parse_messages([
            Message(content='[语音]', sender='张三'),
            {'content': '[链接] x', 'sender': None},
            ('tuple 内容', '李四'),
        ])
        self.assertEqual(senders, ['张三', None, '李四'])
        self.assertEqual(types, ['voice', 'link', 'text'])

    def test_parse_messages_skips_empty(self):
        contents, _, _ = parsing.parse_messages(['', '  ', 'ok'])
        self.assertEqual(contents, ['ok'])

    def test_facade_utils_parse_messages(self):
        out = linux.utils.parse_messages(['[视频]'])
        self.assertEqual(out[2], ['video'])


class TestDirection(unittest.TestCase):
    BG = (0x1E, 0x1E, 0x1F)

    def _raw(self, w, h, color):
        return bytes([c for _ in range(w * h) for c in color])

    def test_self_bubble(self):
        w, h = 16, 8
        x11 = FakeX11(self._raw(w, h, self.BG), w, h)
        self.assertTrue(pixels.direction_from_rgb(
            w, h, x11.raw))
        self.assertTrue(pixels.is_my_bubble(x11, (0, 0, 160, 80)))

    def test_other_bubble(self):
        w, h = 16, 8
        x11 = FakeX11(self._raw(w, h, (250, 200, 90)), w, h)
        self.assertFalse(pixels.is_my_bubble(x11, (0, 0, 160, 80)))

    def test_bad_rect(self):
        x11 = FakeX11(b'', 0, 0)
        self.assertIsNone(pixels.is_my_bubble(x11, (0, 0, 0, 0)))

    def test_missing_data(self):
        x11 = FakeX11(b'', 0, 0)
        self.assertIsNone(pixels.direction_from_rgb(4, 4, b''))

    def test_facade_tool(self):
        w, h = 16, 8
        rt = FakeRuntime()
        rt._x11 = FakeX11(self._raw(w, h, self.BG), w, h)
        install(rt)
        try:
            self.assertTrue(linux.Tools.is_my_bubble((0, 0, 160, 80)))
        finally:
            set_default_runtime(None)


class TestMonitor(unittest.TestCase):
    def test_session_listener_detects_new_unread(self):
        client = FakeClient()
        listener = monitor._SessionListener(client, interval=0, clock=lambda: 0.0,
                                            sleep=lambda s: None)
        # 第一次 poll 没有变化
        self.assertIsNone(listener.poll(0))
        # 模拟来新消息
        client._rows[3] = '好友群C\n[5条] 张三: 在吗\n昨天 08:08\n'
        out = listener.poll(0)
        self.assertEqual(out, {'好友群C': 3})

    def test_session_listener_stops_via_callable(self):
        client = FakeClient()
        counter = {'n': 0}

        def stop():
            counter['n'] += 1
            return counter['n'] > 3

        listener = monitor._SessionListener(client, interval=0, stop=stop,
                                            clock=lambda: 0.0, sleep=lambda s: None)
        events = listener.run(duration=10_000)
        self.assertLessEqual(counter['n'], 5)          # 确实停了
        self.assertEqual(events, [])

    def test_session_listener_stops_via_event(self):
        client = FakeClient()
        ev = threading.Event()
        listener = monitor._SessionListener(client, interval=0, stop=ev,
                                            clock=lambda: 0.0, sleep=lambda s: None)
        threading.Timer(0.05, ev.set).start()
        events = listener.run(duration=0.2)
        self.assertEqual(events, [])

    def test_listen_on_session_list_public(self):
        client = FakeClient()
        out = monitor.listen_on_session_list(client, duration='0.05s', interval=0.001,
                                             max_iterations=100)
        self.assertEqual(out, {})

    def test_listen_on_new_messages_empty(self):
        client = FakeClient()
        out = monitor.listen_on_new_messages(client, duration='0.05s', interval=0.001,
                                             max_iterations=100)
        self.assertEqual(out, {})

    def test_chat_listener_detects_append(self):
        client = FakeClient(messages=['a', 'b'])
        listener = monitor._ChatListener(client, interval=0, clock=lambda: 0.0,
                                         sleep=lambda s: None)
        self.assertIsNone(listener.poll(0))
        client._messages.append('c')
        out = listener.poll(0)
        self.assertEqual([m['content'] for m in out], ['c'])

    def test_chat_listener_guards_target(self):
        client = FakeClient(messages=['a'], current='别的会话')
        listener = monitor._ChatListener(client, expected='文件传输助手', interval=0,
                                         clock=lambda: 0.0, sleep=lambda s: None)
        with self.assertRaises(RuntimeError):
            listener.poll(0)

    def test_chat_listener_never_loops_forever(self):
        client = FakeClient(messages=['a'])
        listener = monitor._ChatListener(client, interval=0, clock=lambda: 0.0,
                                         sleep=lambda s: None, max_iterations=5)
        events = listener.run(duration=10_000)
        self.assertEqual(events, [])


class TestRegistryAfterS1(unittest.TestCase):
    def test_alignment_increased(self):
        s = linux.summary()
        self.assertGreaterEqual(s['implemented'], 23)
        self.assertGreater(s['alignment_rate'], 0.17)

    def test_new_names_are_implemented(self):
        for name in ('WeChatAuto.Messages.dump_sessions',
                     'WeChatAuto.Messages.dump_recent_sessions',
                     'WeChatAuto.Messages.send_messages_to_friends',
                     'WeChatAuto.Messages.check_new_messages',
                     'Navigator.find_friend_in_SessionList',
                     'Tools.is_my_bubble',
                     'WeChatAuto.Monitor.listen_on_sessionList',
                     'WeChatAuto.Monitor.listen_on_newMessages',
                     'WeChatAuto.Monitor.listen_on_chat',
                     'utils.get_new_message_num',
                     'utils.scan_for_new_messages',
                     'utils.parse_messages'):
            with self.subTest(name=name):
                spec = linux.compat.get(name)
                self.assertIsNotNone(spec)
                self.assertEqual(spec.status, 'implemented')


if __name__ == '__main__':
    unittest.main(verbosity=2)


class _PhantomNode:
    """坑#2 幽灵 frame：关窗后 a11y 仍报 visible + 陈旧 extents。"""
    def __init__(self, role, name, w, h, visible=True, x=0, y=0):
        self.role = role
        self.name = name
        self.x = x
        self.y = y
        self.w = w
        self.h = h
        self.visible = visible


class _PhantomSnap:
    def __init__(self, nodes):
        self._nodes = nodes

    def iter_nodes(self):
        return iter(self._nodes)


class _PhantomSpec:
    def __init__(self, snap):
        self._snap = snap

    def resolve(self):
        return self


class _PhantomX11:
    def __init__(self, alive):
        self._alive = set(alive)

    def find_window(self, name):
        return {'id': 1} if name in self._alive else None


class _PhantomBackend:
    def __init__(self, snap, alive):
        self._spec = _PhantomSpec(snap)
        self.x11 = _PhantomX11(alive)

    def main_window(self, timeout=0.0):
        return self._spec


class TestChatFramesPhantomFilter(unittest.TestCase):
    """current_chat() 绝不能被关窗幽灵 frame 毒化（2026-12-04 真机教训）。"""

    def _client(self, nodes, alive):
        from pyweixin.linux_auto import LinuxWeChat
        backend = _PhantomBackend(_PhantomSnap(nodes), alive)
        return LinuxWeChat(backend=backend, allowed_recipients=None)

    def test_phantom_frame_never_wins(self):
        phantom = _PhantomNode('frame', '设置', 640, 560, x=474, y=219)
        live = _PhantomNode('frame', '文件传输助手', 598, 641, x=500, y=179)
        msg = _PhantomNode('list', '消息', 596, 497, x=501, y=260)  # 聊天窗内
        c = self._client([phantom, live, msg], alive={'文件传输助手'})
        self.assertEqual(c.current_chat(), '文件传输助手')

    def test_only_phantom_returns_none(self):
        phantom = _PhantomNode('frame', '设置', 640, 560, x=474, y=219)
        c = self._client([phantom], alive=set())
        self.assertIsNone(c.current_chat())

    def test_non_chat_window_is_not_a_chat_frame(self):
        # 朋友圈窗（名字是标题、也活着）不是聊天窗：里面没有「消息」列表
        moments = _PhantomNode('frame', '朋友圈', 440, 560, x=579, y=219)
        feed = _PhantomNode('list', '朋友圈', 438, 510, x=580, y=268)
        c = self._client([moments, feed], alive={'朋友圈'})
        self.assertIsNone(c.current_chat())

    def test_no_x_query_keeps_old_behavior(self):
        # X 查询不可用时不误杀（防御性 except -> True）
        frame = _PhantomNode('frame', '某会话', 598, 641, x=500, y=179)
        msg = _PhantomNode('list', '消息', 596, 497, x=501, y=260)
        c = self._client([frame, msg], alive=set())

        class Boom:
            def find_window(self, name):
                raise RuntimeError('no x11')
        c.backend.x11 = Boom()
        self.assertEqual(c.current_chat(), '某会话')


class TestRuntimeDisplayPinning(unittest.TestCase):
    """驱动显式钉 DISPLAY（2026-12-06：a11y 总线按 DISPLAY 的 X 原子解析）。"""

    def test_config_display_pins_backend(self):
        from pyweixin.linux.runtime import Runtime, RuntimeConfig
        created = {}
        import pyweixin.platform.linux.driver as drv
        orig = drv.LinuxBackend

        class Spy(orig):
            def __init__(self, display=None, **kw):
                created['display'] = display
                super().__init__(display=display, **kw)
        import unittest.mock as mock
        with mock.patch.object(drv, 'LinuxBackend', Spy), \
             mock.patch.object(drv, 'AtspiSession', lambda *a, **k: object()):
            rt = Runtime(config=RuntimeConfig(display=':97'))
            _ = rt.driver
        self.assertEqual(created['display'], ':97')

    def test_default_falls_back_to_env_display(self):
        import os
        from pyweixin.linux.runtime import Runtime, RuntimeConfig
        created = {}
        import pyweixin.platform.linux.driver as drv
        class Spy(drv.LinuxBackend):
            def __init__(self, display=None, **kw):
                created['display'] = display
                super().__init__(display=display, **kw)
        import unittest.mock as mock
        with mock.patch.object(drv, 'LinuxBackend', Spy), \
             mock.patch.object(drv, 'AtspiSession', lambda *a, **k: object()):
            rt = Runtime(config=RuntimeConfig())
            _ = rt.driver
        self.assertEqual(created['display'], os.environ.get('DISPLAY') or ':99')


class TestWhereUserlibFolder(unittest.TestCase):
    """where_userlib_folder：Windows --user-lib-dir 的 Linux 等价（目录约定）。"""

    def test_facade_returns_wxid_folder(self):
        from pyweixin.linux.auto import Tools
        import unittest.mock as mock
        class P:
            wxid_folder = '/home/u/Documents/xwechat_files/wxid_abc_1234'
        with mock.patch.object(Tools, '_paths', staticmethod(lambda: P())):
            self.assertEqual(Tools.where_userlib_folder(),
                             '/home/u/Documents/xwechat_files/wxid_abc_1234')

    def test_paths_wxid_folder_is_account_dir(self):
        from pyweixin.linux import paths
        p = paths.WeChatPaths(root='/root/xwechat_files', account='wxid_t_0001')
        self.assertEqual(p.wxid_folder, '/root/xwechat_files/wxid_t_0001')


class TestReadMessagesWindowsParity(unittest.TestCase):
    """read_messages Windows 同源解析（2026-12-11 直搬）：时间行正则/标签剥离/方向信号。"""

    def _client(self, names):
        from pyweixin import linux_auto as wx
        class FakeView:
            def rows(self):
                return [(n, (500, 200, 800, 40)) for n in names]
        class _Bot(wx.LinuxWeChat):
            def message_list_view(self): return FakeView()
            def _direction_of(self, rect): return 'other'
        return _Bot()

    def test_windows_timestamp_rows_are_filtered(self):
        bot = self._client(['20:20', '昨天 08:08', '12月1日 20:01', '2024年11月26日 星期二 10:00', '你好'])
        out = bot.read_messages(10)
        self.assertEqual([m['content'] for m in out], ['你好'])

    def test_special_labels_are_stripped(self):
        bot = self._client(['已置顶\n消息免打扰\n今晚开会记得带电脑'])
        out = bot.read_messages(10)
        self.assertEqual(out[0]['content'], '今晚开会记得带电脑')

    def test_with_direction_exposes_clean_signal(self):
        bot = self._client(['你好', '在吗'])
        out = bot.read_messages(10, with_direction=True)
        self.assertEqual([m['direction'] for m in out], ['other', 'other'])
        out2 = bot.read_messages(10)
        self.assertNotIn('direction', out2[0])     # 默认关闭：接口面稳定

    def test_h5_bare_weekday_and_emoji_titles(self):
        # H5（移交）：裸星期/昨天 也是时间行；emoji 标题不被裁剪
        bot = self._client(['星期一', '昨天', '🐼', '你好'])
        out = bot.read_messages(10)
        self.assertEqual([m['content'] for m in out], ['🐼', '你好'])
        from pyweixin.linux_auto import LinuxWeChat as LW
        self.assertEqual(LW._norm_title('🐼'), '🐼')
        self.assertEqual(LW._norm_title('群聊(8)'), '群聊')
