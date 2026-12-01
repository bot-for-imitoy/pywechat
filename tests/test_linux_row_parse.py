'''会话行文本解析：免打扰/置顶/群名。

核心风险（2026-12-01 用户指出）：消息正文里完全可能出现"消息免打扰"这几个字
（比如群里有人在聊这个功能）。若用 `marker in raw` 判定会误判成 muted=True。
所以标记必须**独立成行**才算 —— 本文件用反向用例锁死这条。
'''
import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from pyweixin.linux.empirical import parse_chat_row


class TestMutedMarker(unittest.TestCase):
    def test_marker_on_own_line_is_muted(self):
        row = parse_chat_row('某群\n[3条] 你好\n10:00\n消息免打扰\n')
        self.assertTrue(row.muted)

    def test_marker_inside_preview_is_not_muted(self):
        """正文含"消息免打扰"四个字，不能误判。"""
        row = parse_chat_row('某群\n有人聊到消息免打扰这个功能\n10:00\n')
        self.assertFalse(row.muted)

    def test_marker_inside_preview_with_others_is_not_muted(self):
        row = parse_chat_row('某群\nA: 你开了消息免打扰吗\n10:00\n')
        self.assertFalse(row.muted)

    def test_no_marker_is_not_muted(self):
        row = parse_chat_row('某群\n普通消息\n10:00\n')
        self.assertFalse(row.muted)

    def test_real_sample_from_live_machine(self):
        """真机实测样本（25级管理科学与工程）。"""
        raw = ('25级管理科学与工程\n宿管。吴丽萍17331105214: 好的\n'
               '@209 李畅 13082350322\u2005\n昨天 19:05\n消息免打扰\n')
        row = parse_chat_row(raw)
        self.assertTrue(row.muted)
        self.assertEqual(row.name, '25级管理科学与工程')


class TestPinMarker(unittest.TestCase):
    def test_pin_on_own_line(self):
        row = parse_chat_row('某群\n已置顶\n消息\n10:00\n')
        self.assertTrue(row.pinned)

    def test_pin_inside_preview_not_misjudged(self):
        row = parse_chat_row('某群\n正文提到已置顶\n10:00\n')
        self.assertFalse(row.pinned)

    def test_not_pinned(self):
        row = parse_chat_row('某群\n消息\n10:00\n')
        self.assertFalse(row.pinned)


class TestGroupName(unittest.TestCase):
    def test_name_is_first_line(self):
        row = parse_chat_row('群聊(8)\n25王超越: 吓哭了\n22:22\n')
        self.assertEqual(row.name, '群聊(8)')

    def test_name_with_multiline_preview(self):
        raw = ('25级管理科学与工程\n宿管: 好的\n@209 李畅 13082350322\u2005\n19:05\n')
        self.assertEqual(parse_chat_row(raw).name, '25级管理科学与工程')

    def test_empty_row(self):
        row = parse_chat_row('')
        self.assertEqual(row.name, '')

    def test_trailing_newlines_stripped(self):
        row = parse_chat_row('文件传输助手\n\n\n')
        self.assertEqual(row.name, '文件传输助手')


if __name__ == '__main__':
    unittest.main()
