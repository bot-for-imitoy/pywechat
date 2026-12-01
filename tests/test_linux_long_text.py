'''
长文本发送：对齐 Windows 的"超过 2000 字转 txt 发"分支。

Windows 依据：`src/pyweixin/WeChatAuto.py:3428-3442`
（`Messages.send_messages_to_friend`）::

    for message in messages:
        if 0<len(message)<2000:
            edit_area.set_text(message); hotkey('alt','s')
        elif len(message)>2000:            # 超过 2000 字发送 txt 文件
            SystemSettings.convert_long_text_to_txt(message)
            hotkey('ctrl','v'); hotkey('alt','s')
            warn(..., LongTextWarning)

为什么必须有这个分支：微信超过 2000 字会**静默截断**，直接发 = 发出一份残缺
内容且不报错（属于"静默改错数据"，比报错严重）。Linux 这里两处对齐：

1. 门面 `Messages.send_messages_to_friend()` —— 超长转 txt 文件发送 + `LongTextWarning`；
2. 低层 `LinuxWeChat.send_message()` —— 超长直接 `ValueError`，绝不静默截断。
'''
import os
import sys
import unittest
import warnings
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from pyweixin.Warnings import LongTextWarning
from pyweixin.linux import auto as linux_auto_mod
from pyweixin.linux.empirical import LONG_TEXT_LIMIT


class FakeRuntime:
    '''只记录"文本发送"调用；文件发送单独打桩。'''

    def __init__(self):
        self.texts = []
        self.client = None

    def send_text(self, friend, text):
        self.texts.append((friend, text))
        return {'friend': friend, 'content': text}


class TestLongTextBranch(unittest.TestCase):
    def setUp(self):
        self.rt = FakeRuntime()
        self._old = linux_auto_mod.default_runtime
        linux_auto_mod.default_runtime = lambda: self.rt

    def tearDown(self):
        linux_auto_mod.default_runtime = self._old

    def test_short_text_goes_through_text_path(self):
        with mock.patch.object(linux_auto_mod.Messages, 'send_file') as send_file:
            linux_auto_mod.Messages.send_messages_to_friend('好友', ['短消息'])
        self.assertEqual(self.rt.texts, [('好友', '短消息')])
        send_file.assert_not_called()

    def test_long_text_is_sent_as_txt_file_and_warns(self):
        long_text = '长' * (LONG_TEXT_LIMIT + 1)
        with mock.patch.object(linux_auto_mod.Messages, 'send_file',
                               return_value={'file': 'ok'}) as send_file:
            with self.assertWarns(LongTextWarning):
                linux_auto_mod.Messages.send_messages_to_friend('好友', [long_text])
        send_file.assert_called_once()
        friend, path = send_file.call_args[0][:2]
        self.assertEqual(friend, '好友')
        self.assertTrue(path.endswith('.txt'), path)
        with open(path, encoding='utf-8') as f:
            self.assertEqual(f.read(), long_text, 'txt 内容必须是完整原文')
        self.assertEqual(self.rt.texts, [], '超长文本绝不能走"直接发文本"的路径')
        os.remove(path)

    def test_boundary_2000_is_still_text(self):
        text = 'x' * LONG_TEXT_LIMIT
        with mock.patch.object(linux_auto_mod.Messages, 'send_file') as send_file:
            linux_auto_mod.Messages.send_messages_to_friend('好友', [text])
        self.assertEqual(len(self.rt.texts), 1)
        send_file.assert_not_called()

    def test_empty_message_list_raises_like_windows(self):
        with self.assertRaises(ValueError):
            linux_auto_mod.Messages.send_messages_to_friend('好友', [])

    def test_long_text_failure_is_loud_not_truncated(self):
        '''文件发失败要抛出去，不能回退成"只发前 2000 字"。'''
        long_text = '长' * (LONG_TEXT_LIMIT + 1)
        with mock.patch.object(linux_auto_mod.Messages, 'send_file',
                               side_effect=RuntimeError('发送失败')):
            with self.assertWarns(LongTextWarning):
                with self.assertRaises(RuntimeError):
                    linux_auto_mod.Messages.send_messages_to_friend('好友', [long_text])
        self.assertEqual(self.rt.texts, [])


class TestLowLevelGuard(unittest.TestCase):
    def test_send_message_rejects_overlong_text(self):
        from pyweixin.linux_auto import LinuxWeChat
        bot = LinuxWeChat(dry_run=True)
        with self.assertRaises(ValueError) as ctx:
            bot.send_message('好友', '长' * (LONG_TEXT_LIMIT + 1))
        self.assertIn('静默截断', str(ctx.exception))

    def test_limit_matches_windows_threshold(self):
        self.assertEqual(LONG_TEXT_LIMIT, 2000)


if __name__ == '__main__':
    unittest.main()


class TestFileCardName(unittest.TestCase):
    '''文件消息文件名：上游 `File_pattern = r'文件\n(.*)\n'`（Uielements.py:831）。

    真机样本（2026-12-01，文件传输助手）：
    `文件\npyweixin_s3_test.txt\n29B\n微信电脑版`。
    '''

    def test_matches_windows_multiline_shape(self):
        from pyweixin.linux.files import file_name_of, is_file_card
        raw = '文件\npyweixin_s3_test.txt\n29B\n微信电脑版'
        self.assertEqual(file_name_of(raw), 'pyweixin_s3_test.txt')
        self.assertTrue(is_file_card(raw))

    def test_english_and_traditional(self):
        from pyweixin.linux.files import file_name_of
        self.assertEqual(file_name_of('File\nreport.pdf\n1KB\nWeixin'), 'report.pdf')
        self.assertEqual(file_name_of('檔案\n報告.pdf\n1KB\n微信'), '報告.pdf')

    def test_legacy_bracket_form_still_works(self):
        from pyweixin.linux.files import file_name_of
        self.assertEqual(file_name_of('[文件] 报告.pdf'), '报告.pdf')

    def test_plain_text_is_not_a_file_card(self):
        from pyweixin.linux.files import file_name_of, is_file_card
        self.assertIsNone(file_name_of('hiiiiii'))
        self.assertIsNone(file_name_of('文件'))
        self.assertFalse(is_file_card('普通聊天内容\n第二行'))

    def test_ui_file_names_picks_only_file_cards(self):
        from pyweixin.linux.files import ui_file_names
        msgs = [{'content': 'hiiiiii'}, {'content': '图片'},
                {'content': '文件\n报告.pdf\n29B\n微信电脑版'}]
        self.assertEqual(ui_file_names(msgs), ['报告.pdf'])
