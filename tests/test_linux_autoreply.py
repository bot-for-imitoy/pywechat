'''
自动回复移植(`pyweixin.linux.autoreply`)的验收测试。

只测编排逻辑（监听器/扫描器/发送器全部注入假件）：
callback 路由、空回复跳过、never_reply/chatOnly 过滤、duration 校验、
save_file/save_media 显式报错、监听模式开/关（防息屏）。
'''
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import autoreply as A
from pyweixin.linux.autoreply import (AutoReplyError, auto_reply_messages,
                                      auto_reply_to_friend)


class FakeClient:
    pass


class FakeRt:
    def __init__(self):
        self.client = FakeClient()
        self.opened = []
        self._msgs = []

    def open_chat(self, f):
        self.opened.append(f)

    def read_messages(self, n=10):
        return self._msgs


class TestAutoReplyToFriend(unittest.TestCase):
    def _run(self, events, cb, **kw):
        rt = FakeRt()
        sent = []
        with mock.patch.object(A.monitor, 'listen_on_chat',
                               lambda *a, **k: list(events)), \
             mock.patch.object(A.SystemSettings, 'open_listening_mode',
                               lambda **k: None), \
             mock.patch.object(A.SystemSettings, 'close_listening_mode',
                               lambda **k: None):
            out = auto_reply_to_friend(rt, '好友A', kw.pop('duration', '2s'),
                                       cb, on_reply=lambda f, t: sent.append(t),
                                       **kw)
        return out, sent

    def test_replies_new_messages(self):
        out, sent = self._run(
            [{'content': '在吗'}, {'content': '在吗'}, {'content': '急事'}],
            lambda msg, ctx: f'自动回复:{msg}')
        self.assertEqual(out['replied'], 2)         # 去重
        self.assertEqual(sent, ['自动回复:在吗', '自动回复:急事'])

    def test_empty_reply_skips_send(self):
        out, sent = self._run([{'content': 'hi'}], lambda m, c: '')
        self.assertEqual(out['replied'], 0)
        self.assertEqual(sent, [])

    def test_bad_duration_raises(self):
        with self.assertRaises(AutoReplyError):
            self._run([], lambda m, c: 'x', duration='abc')

    def test_save_flags_not_implemented(self):
        with self.assertRaises(NotImplementedError):
            self._run([], lambda m, c: 'x', save_file=True)


class TestAutoReplyMessages(unittest.TestCase):
    def _run(self, scan, cb, msgs=None, **kw):
        rt = FakeRt()
        rt._msgs = msgs or []
        sent = []
        is_group = kw.pop('is_group', False)
        with mock.patch('pyweixin.linux.auto.utils') as u, \
             mock.patch('pyweixin.linux.auto.Tools') as T, \
             mock.patch.object(A.SystemSettings, 'open_listening_mode',
                               lambda **k: None), \
             mock.patch.object(A.SystemSettings, 'close_listening_mode',
                               lambda **k: None):
            u.scan_for_new_messages = lambda **k: dict(scan)
            T.is_group_chat = lambda *a, **k: is_group
            out = auto_reply_messages(rt, cb, kw.pop('duration', '2s'),
                                      on_reply=lambda f, t: sent.append((f, t)),
                                      **kw)
        return out, sent, rt

    def test_replies_unread_friends(self):
        out, sent, rt = self._run({'甲': 1, '乙': 2}, lambda f, m: '收到')
        self.assertEqual(out['replied'], 2)
        self.assertEqual(len(sent), 2)

    def test_never_reply_filter(self):
        out, sent, _ = self._run({'甲': 1, '乙': 1}, lambda f, m: 'x',
                                 never_reply=['甲'])
        self.assertEqual(out['replied'], 1)

    def test_chatonly_skips_groups(self):
        out, sent, _ = self._run({'群': 1}, lambda f, m: 'x',
                                 chatOnly=True, is_group=True)
        self.assertEqual(out['replied'], 0)

    def test_deny_list_includes_empirical_never_reply(self):
        from pyweixin.linux import empirical
        name = next(iter(empirical.NEVER_REPLY))
        out, sent, _ = self._run({name: 1}, lambda f, m: 'x')
        self.assertEqual(out['replied'], 0)


class TestFacade(unittest.TestCase):
    def test_facade_methods(self):
        from pyweixin.linux.auto import AutoReply
        self.assertTrue(callable(AutoReply.auto_reply_to_friend))
        self.assertTrue(callable(AutoReply.auto_reply_messages))


if __name__ == '__main__':
    unittest.main()
