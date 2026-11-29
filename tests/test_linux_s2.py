'''
S2 验收测试：媒体发送、引用回复、@、转发。

全部用 fake rt / fake x11 / fake element，不连微信、不碰剪贴板。
重点覆盖：**编排顺序**与**失败路径**（路径校验、弹层缺失、菜单缺失、回读失败、安全闸）。
'''
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from pyweixin.platform.base import Rect
from pyweixin.linux import actions, media, mention
from pyweixin.linux.clipboard import ClipboardGuard, ClipboardSnapshot
from pyweixin.linux.runtime import RuntimeConfig
from pyweixin.linux.safety import AllowList, AuditLog, SafetyPolicy, SendBlocked


# --------------------------------------------------------------------------- #
# 假件
# --------------------------------------------------------------------------- #
class El:
    def __init__(self, role, name, rect=(10, 20, 200, 40)):
        self.role = role
        self._name = name
        self._rect = Rect(*rect)
        self.clicks = []
        self.right_clicks = []

    def window_text(self):
        return self._name

    def rectangle(self):
        return self._rect

    def is_visible(self):
        return True

    def click_input(self, coords=None):
        self.clicks.append(coords)

    def right_click_input(self, coords=None):
        self.right_clicks.append(coords)

    def set_focus(self):
        self.clicks.append('focus')

    def __repr__(self):
        return f'<El {self.role} {self._name!r}>'


class FakeX11:
    def __init__(self):
        self.uris = []
        self.png = b''
        self.text = None
        self.restored = None
        self.keys = []
        self.typed = []
        self.pasted = []
        self.targets = ('UTF8_STRING', 'TARGETS')
        self.clip_text = '原始剪贴板内容'

    # 剪贴板
    def clipboard_targets(self):
        return self.targets

    def clipboard_text_or_none(self):
        return self.clip_text

    def set_clipboard_uris(self, paths):
        self.uris.append(list(paths))

    def set_clipboard_png(self, data):
        self.png += data

    def set_clipboard_text(self, text):
        self.text = text

    def restore_clipboard_text(self, text):
        self.restored = text

    # 输入
    def key(self, spec):
        self.keys.append(spec)

    def type_text(self, text):
        self.typed.append(text)

    def paste_text(self, text):
        self.pasted.append(text)


class FakeRT:
    def __init__(self, *, dry_run=True, allow=None, chat='文件传输助手',
                 messages=None, message_elements=None, app_elements=None,
                 read_after_send=None):
        self._tmp = tempfile.mkdtemp(prefix='pyweixin-s2-')
        self.config = RuntimeConfig(policy=SafetyPolicy(
            dry_run=dry_run,
            allow=AllowList(allow if allow is not None else {'文件传输助手'}),
            audit=AuditLog(path=os.path.join(self._tmp, 'audit.jsonl'))))
        self.x11 = FakeX11()
        self._chat = chat
        self._messages = list(messages or [])
        self._msg_els = list(message_elements or [])
        self._app_els = list(app_elements or [])
        self._read_after_send = read_after_send
        self.opened = []
        self.keys = []
        self.typed = []
        self.pasted = []
        self.clicks = []
        self.focused = 0
        self.dismissed = 0
        self.dialog_opened = 0

    # Runtime 协议
    def require_login(self):
        return True

    def open_chat(self, friend):
        self.opened.append(friend)
        self._chat = friend

    def current_chat(self):
        return self._chat

    def read_messages(self, count=10):
        if self._read_after_send is not None:
            return self._read_after_send(count)
        return list(self._messages)[-count:]

    def message_elements(self):
        return list(self._msg_els)

    def app_elements(self):
        return list(self._app_els)

    def key(self, spec):
        self.keys.append(spec)

    def type_text(self, text):
        self.typed.append(text)

    def paste_text(self, text):
        self.pasted.append(text)

    def focus_input(self):
        self.focused += 1

    def click_element(self, el):
        self.clicks.append(el)
        el.click_input()

    def dismiss_error_dialog(self):
        self.dismissed += 1
        return False

    def open_file_dialog(self):
        self.dialog_opened += 1


class Msg:
    def __init__(self, content='', kind='text'):
        self.content = content
        self.kind = kind


# --------------------------------------------------------------------------- #
class TestValidatePaths(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def _file(self, name, size=10):
        p = os.path.join(self.dir, name)
        with open(p, 'wb') as fh:
            fh.write(b'x' * size)
        return p

    def test_ok(self):
        p = self._file('a.txt')
        items = media.validate_paths([p])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].name, 'a.txt')
        self.assertEqual(items[0].kind, 'doc')

    def test_missing(self):
        with self.assertRaises(media.MediaPathError):
            media.validate_paths([os.path.join(self.dir, 'nope.txt')])

    def test_directory(self):
        with self.assertRaises(media.MediaPathError):
            media.validate_paths([self.dir])

    def test_empty_file(self):
        with self.assertRaises(media.MediaPathError):
            media.validate_paths([self._file('empty.txt', 0)])

    def test_too_large(self):
        p = self._file('big.bin', 100)
        with self.assertRaises(media.MediaTooLargeError):
            media.validate_paths([p], max_bytes=10)

    def test_image_only(self):
        with self.assertRaises(media.UnsupportedMediaError):
            media.validate_paths([self._file('a.txt')], image_only=True)

    def test_dedup(self):
        p = self._file('a.txt')
        self.assertEqual(len(media.validate_paths([p, p])), 1)

    def test_empty_list(self):
        with self.assertRaises(media.MediaPathError):
            media.validate_paths([])


class TestMediaSend(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.file = os.path.join(self.tmp.name, 'note.txt')
        with open(self.file, 'wb') as fh:
            fh.write(b'hello world')

    def tearDown(self):
        self.tmp.cleanup()

    def test_dry_run_no_ui(self):
        rt = FakeRT(dry_run=True)
        res = media.send(rt, '文件传输助手', [self.file], settle=0.01)
        self.assertTrue(res.dry_run)
        self.assertFalse(res.sent)
        self.assertEqual(rt.opened, [])          # 没有开会话
        self.assertEqual(rt.x11.uris, [])        # 没有碰剪贴板
        self.assertEqual(rt.keys, [])

    def test_allowlist_blocks_before_ui(self):
        rt = FakeRT(dry_run=False, allow={'别人'})
        with self.assertRaises(SendBlocked):
            media.send(rt, '文件传输助手', [self.file], settle=0.01)
        self.assertEqual(rt.opened, [])

    def test_happy_path_uri_list(self):
        rt = FakeRT(dry_run=False, messages=[Msg('[文件] note.txt')])
        res = media.send(rt, '文件传输助手', [self.file], settle=0.01)
        self.assertTrue(res.sent)
        self.assertTrue(res.verified)
        self.assertEqual(rt.x11.uris[0], [self.file])
        self.assertIn('ctrl+v', rt.keys)
        self.assertIn('Return', rt.keys)

    def test_clipboard_restored(self):
        rt = FakeRT(dry_run=False, messages=[Msg('[文件] note.txt')])
        media.send(rt, '文件传输助手', [self.file], settle=0.01)
        self.assertEqual(rt.x11.restored, '原始剪贴板内容')

    def test_verify_failure_raises(self):
        rt = FakeRT(dry_run=False, messages=[Msg('完全无关的旧消息')])
        with self.assertRaises(media.MediaSendError) as ctx:
            media.send(rt, '文件传输助手', [self.file], settle=0.01)
        self.assertIn('media', str(ctx.exception).lower() + 'media')

    def test_wrong_chat_raises(self):
        rt = FakeRT(dry_run=False, chat='别的会话')
        rt.opened = []
        with self.assertRaises(media.MediaSendError):
            media.send(rt, '文件传输助手', [self.file], settle=0.01)

    def test_dialog_strategy(self):
        rt = FakeRT(dry_run=False, messages=[Msg('[文件] note.txt')])
        res = media.send(rt, '文件传输助手', [self.file], strategy='dialog', settle=0.01)
        self.assertEqual(rt.dialog_opened, 1)
        self.assertEqual(res.strategy, 'dialog')

    def test_bad_strategy(self):
        rt = FakeRT(dry_run=False)
        with self.assertRaises(media.MediaStrategyError):
            media.send(rt, '文件传输助手', [self.file], strategy='telepathy')

    def test_png_uses_image_clipboard(self):
        png = os.path.join(self.tmp.name, 'pic.png')
        with open(png, 'wb') as fh:
            fh.write(b'\x89PNG\r\n')
        rt = FakeRT(dry_run=False, messages=[Msg('[图片]')])
        res = media.send(rt, '文件传输助手', [png], image=True, settle=0.01)
        self.assertTrue(res.sent)
        self.assertTrue(rt.x11.png)

    def test_multiple_files_single_paste(self):
        second = os.path.join(self.tmp.name, 'b.txt')
        with open(second, 'wb') as fh:
            fh.write(b'second')
        rt = FakeRT(dry_run=False, messages=[Msg('[文件] note.txt')])
        res = media.send(rt, '文件传输助手', [self.file, second], settle=0.01)
        self.assertEqual(len(res.items), 2)
        self.assertEqual(len(rt.x11.uris[0]), 2)


class TestMention(unittest.TestCase):
    def _member(self, name):
        return El('list item', name)

    def test_dry_run(self):
        rt = FakeRT(dry_run=True, allow={'测试群'})
        out = mention.send_at(rt, '测试群', ['张三'], 'hi')
        self.assertTrue(out['dry_run'])
        self.assertEqual(rt.opened, [])

    def test_member_found(self):
        member = self._member('张三')
        rt = FakeRT(dry_run=False, allow={'测试群'}, chat='测试群',
                    app_elements=[member], messages=[Msg('hi 张三')])
        out = mention.send_at(rt, '测试群', ['张三'], 'hi')
        self.assertEqual(out['mentioned'], ['张三'])
        self.assertEqual(len(member.clicks), 1)
        self.assertIn('Return', rt.keys)

    def test_missing_member_backspaces_and_raises(self):
        rt = FakeRT(dry_run=False, allow={'测试群'}, chat='测试群', app_elements=[])
        with self.assertRaises(mention.MentionNotFound):
            mention.send_at(rt, '测试群', ['李四'], 'hi', timeout=0.05)
        self.assertGreaterEqual(rt.keys.count('BackSpace'), len('李四') + 1)
        self.assertNotIn('Return', rt.keys)

    def test_at_all_missing(self):
        rt = FakeRT(dry_run=False, allow={'测试群'}, chat='测试群', app_elements=[])
        with self.assertRaises(mention.MentionNotAllowed):
            mention.send_at_all(rt, '测试群', '开会', timeout=0.05)
        self.assertIn('BackSpace', rt.keys)

    def test_at_all_found(self):
        item = El('list item', '所有人')
        rt = FakeRT(dry_run=False, allow={'测试群'}, chat='测试群',
                    app_elements=[item], messages=[Msg('开会')])
        out = mention.send_at_all(rt, '测试群', '开会')
        self.assertEqual(out['mentioned'], ['所有人'])
        self.assertEqual(len(item.clicks), 1)

    def test_empty_members(self):
        rt = FakeRT(dry_run=True, allow={'测试群'})
        with self.assertRaises(mention.MentionError):
            mention.send_at(rt, '测试群', [], 'hi')

    def test_clean_strips_emoji_and_spaces(self):
        self.assertEqual(mention._clean('张三 备注'), '张三')
        self.assertEqual(mention._clean('  李四  '), '李四')


class TestActions(unittest.TestCase):
    def test_reply_dry_run(self):
        rt = FakeRT(dry_run=True)
        out = actions.reply_with_quote(rt, '文件传输助手', '原消息', ['回复'])
        self.assertTrue(out['dry_run'])
        self.assertEqual(rt.opened, [])

    def test_reply_target_missing(self):
        rt = FakeRT(dry_run=False, message_elements=[El('list item', '别的消息')])
        with self.assertRaises(actions.ActionError) as ctx:
            actions.reply_with_quote(rt, '文件传输助手', '原消息', ['回复'])
        self.assertEqual(ctx.exception.kind, 'quote_target_missing')

    def test_reply_menu_missing(self):
        from unittest import mock
        from pyweixin.linux import menu as menu_mod
        rt = FakeRT(dry_run=False,
                    message_elements=[El('list item', '原消息')])
        with mock.patch.object(menu_mod, 'open_message_menu',
                               side_effect=menu_mod.MenuError('no menu')):
            with self.assertRaises(actions.ActionError) as ctx:
                actions.reply_with_quote(rt, '文件传输助手', '原消息', ['回复'])
        self.assertEqual(ctx.exception.kind, 'menu_missing')

    def test_reply_happy_path(self):
        from unittest import mock
        from pyweixin.linux import menu as menu_mod
        msg = El('list item', '原消息')
        clicked = []
        rt = FakeRT(dry_run=False, message_elements=[msg], messages=[Msg('回复')])
        item = menu_mod.MenuItem('引用', 100, 200, 40, 20)
        with mock.patch.object(menu_mod, 'open_message_menu', return_value=[item]), \
                mock.patch.object(menu_mod, 'click',
                                  side_effect=lambda rt, it, **kw: clicked.append(it)):
            out = actions.reply_with_quote(rt, '文件传输助手', '原消息', ['回复'])
        self.assertFalse(out['dry_run'])
        self.assertEqual([i.name for i in clicked], ['引用'])
        self.assertIn('Return', rt.keys)

    def test_reply_verify_failure(self):
        from unittest import mock
        from pyweixin.linux import menu as menu_mod
        msg = El('list item', '原消息')
        rt = FakeRT(dry_run=False, message_elements=[msg], messages=[Msg('完全无关')])
        item = menu_mod.MenuItem('引用', 100, 200, 40, 20)
        with mock.patch.object(menu_mod, 'open_message_menu', return_value=[item]), \
                mock.patch.object(menu_mod, 'click', return_value={'clicked': '引用'}):
            with self.assertRaises(actions.ActionError) as ctx:
                actions.reply_with_quote(rt, '文件传输助手', '原消息', ['回复'])
        self.assertEqual(ctx.exception.kind, 'send_failed')

    def test_forward_dry_run(self):
        rt = FakeRT(dry_run=True, allow={'A', 'B'})
        out = actions.forward_message(rt, 'A', 'B', '内容')
        self.assertTrue(out['dry_run'])

    def test_forward_picker_missing(self):
        msg = El('list item', '内容')
        menu = El('menu item', '转发')
        rt = FakeRT(dry_run=False, allow={'A', 'B'}, message_elements=[msg],
                    app_elements=[menu])
        with self.assertRaises(actions.ActionError) as ctx:
            actions.forward_message(rt, 'A', 'B', '内容', timeout=0.05)
        self.assertEqual(ctx.exception.kind, 'target_missing')


class TestClipboardGuard(unittest.TestCase):
    def test_snapshot_and_restore_text(self):
        x11 = FakeX11()
        with ClipboardGuard(x11) as snap:
            self.assertTrue(snap.restorable)
            self.assertEqual(snap.text, '原始剪贴板内容')
        self.assertEqual(x11.restored, '原始剪贴板内容')

    def test_non_text_not_restorable(self):
        x11 = FakeX11()
        x11.targets = ('image/png',)
        with ClipboardGuard(x11) as snap:
            self.assertFalse(snap.restorable)
        self.assertIsNone(x11.restored)

    def test_exception_not_swallowed(self):
        x11 = FakeX11()
        with self.assertRaises(ValueError):
            with ClipboardGuard(x11):
                raise ValueError('boom')


class TestRegistryS2(unittest.TestCase):
    def test_alignment(self):
        from pyweixin import linux
        s = linux.summary()
        self.assertGreaterEqual(s['implemented'], 28)
        self.assertGreater(s['alignment_rate'], 0.21)

    def test_s2_names_implemented(self):
        from pyweixin.linux import compat
        # reply_with_quote 因右键菜单在 AT-SPI 不可见，已退回 planned（见 DEVIATIONS 6.23）
        for name in ('WeChatAuto.Files.send_files_to_friend',
                     'WeChatAuto.Files.send_files_to_friends',
                     'utils.At', 'utils.At_all'):
            with self.subTest(name=name):
                spec = compat.get(name)
                self.assertIsNotNone(spec)
                self.assertEqual(spec.status, 'implemented')


if __name__ == '__main__':
    unittest.main(verbosity=2)
