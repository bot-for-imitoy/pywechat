'''
S3 免许可组验收：搜索（只搜不点）、历史解析、遍历、本地文件库索引/对账。

全部 fake：不连微信。
'''
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from pyweixin.linux import files, parsing, search
from pyweixin.linux.models import Message


class FakeBox:
    def __init__(self):
        self.clicks = 0

    def click_input(self, coords=None):
        self.clicks += 1

    def rectangle(self):
        from pyweixin.platform.base import Rect
        return Rect(100, 50, 148, 22)


class FakeEl:
    def __init__(self, role, name):
        self.role = role
        self._name = name

    def window_text(self):
        return self._name

    def is_visible(self):
        return True


class FakeRT:
    def __init__(self, app_elements=None):
        self._app = list(app_elements or [])
        self.keys = []
        self.pasted = []

    def app_elements(self):
        return list(self._app)

    def key(self, spec):
        self.keys.append(spec)

    def paste_text(self, text):
        self.pasted.append(text)


class TestSearch(unittest.TestCase):
    def setUp(self):
        self.box = FakeBox()
        self.rt = FakeRT([FakeEl('list item', '张三: 明天见'),
                          FakeEl('list item', '李四: 在吗')])
        patcher = mock.patch.object(search, '_search_box', lambda rt: self.box)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_empty_keyword(self):
        with self.assertRaises(search.SearchError):
            search.search(self.rt, '  ')

    def test_unsafe_focus_aborts_without_typing(self):
        with mock.patch.object(search, '_focus_is_on_box', lambda r: False), \
                mock.patch.object(search, '_focused_name', lambda rt: '输入'):
            with self.assertRaises(search.SearchUnsafe):
                search.search(self.rt, '关键词')
        self.assertEqual(self.rt.pasted, [])     # 没有输入任何东西
        # 新规则：放弃时不按任何快捷键（Esc 会弹退出登录框，见 dismiss 模块）
        self.assertNotIn('Escape', self.rt.keys)

    def test_unknown_focus_aborts(self):
        with mock.patch.object(search, '_focus_is_on_box', lambda r: False), \
                mock.patch.object(search, '_focused_name', lambda rt: None):
            with self.assertRaises(search.SearchUnsafe):
                search.search(self.rt, '关键词')
        self.assertEqual(self.rt.pasted, [])

    def test_happy_path_never_presses_enter(self):
        with mock.patch.object(search, '_focus_is_on_box', lambda r: True):
            rows = search.search(self.rt, '明天', number=5, settle=0)
        self.assertEqual(self.rt.pasted, ['明天'])
        self.assertEqual(len(rows), 2)
        self.assertNotIn('Return', self.rt.keys)   # 回车会打开第一个结果
        # 关搜索面板走「清空」按钮，不按 Esc
        self.assertNotIn('Escape', self.rt.keys)

    def test_respects_number_limit(self):
        with mock.patch.object(search, '_focus_is_on_box', lambda r: True):
            rows = search.search(self.rt, 'x', number=1, settle=0)
        self.assertEqual(len(rows), 1)


class TestParseChatHistory(unittest.TestCase):
    def test_extracts_timestamp(self):
        contents, senders, stamps, types = parsing.parse_chat_history([
            '你好 20:20',
            '[图片] 昨天 08:08',
        ])
        self.assertEqual(contents, ['你好', '[图片]'])
        self.assertEqual(stamps, ['20:20', '昨天 08:08'])
        self.assertEqual(types, ['text', 'image'])
        self.assertEqual(senders, [None, None])

    def test_unknown_timestamp(self):
        contents, _, stamps, _ = parsing.parse_chat_history(['没有时间戳'])
        self.assertEqual(stamps, ['未知'])

    def test_skips_empty(self):
        contents, _, _, _ = parsing.parse_chat_history(['', '  ', 'ok'])
        self.assertEqual(contents, ['ok'])

    def test_accepts_message_and_dict(self):
        _, senders, stamps, _ = parsing.parse_chat_history([
            Message(content='在吗 20:20', sender='张三'),
            {'content': '收到', 'sender': '李四', 'ts': '昨天 08:08'},
        ])
        self.assertEqual(senders, ['张三', '李四'])
        self.assertEqual(stamps, ['20:20', '昨天 08:08'])

    def test_traverse_chat_list_shape(self):
        rows = parsing.traverse_chat_list(['[文件] a.pdf', '普通'])
        self.assertEqual(rows, [('[文件] a.pdf', None, 'file'), ('普通', None, 'text')])


class TestFileIndex(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        base = os.path.join(root, 'wxid_t_aaaa', 'msg')
        os.makedirs(os.path.join(base, 'file', 'chatA'), exist_ok=True)
        os.makedirs(os.path.join(base, 'attach', 'chatA'), exist_ok=True)
        os.makedirs(os.path.join(base, 'video', 'chatB'), exist_ok=True)
        self.files = {
            'a.pdf': os.path.join(base, 'file', 'chatA', 'a.pdf'),
            'b.png': os.path.join(base, 'attach', 'chatA', 'b.png'),
            'c.mp4': os.path.join(base, 'video', 'chatB', 'c.mp4'),
        }
        for name, path in self.files.items():
            with open(path, 'wb') as fh:
                fh.write(name.encode())

    def tearDown(self):
        self.tmp.cleanup()

    def _lib(self):
        return files.FileLibrary(root=os.path.join(self.tmp.name))

    def test_index_by_conversation(self):
        idx = files.index_by_conversation(self._lib().iter_files())
        self.assertEqual(set(idx), {'chatA', 'chatB'})
        self.assertEqual(idx['chatA']['count'], 2)
        self.assertEqual(idx['chatB']['kinds'], {'video': 1})

    def test_index_by_kind(self):
        idx = files.index_by_kind(self._lib().iter_files())
        self.assertEqual(idx['image']['count'], 1)
        self.assertEqual(idx['doc']['conversations'], 1)
        self.assertEqual(set(idx), {'doc', 'image', 'video'})

    def test_manifest_shape(self):
        m = files.manifest(self._lib())
        self.assertEqual(m['total_files'], 3)
        self.assertEqual(set(m['by_conversation']), {'chatA', 'chatB'})
        self.assertFalse(any(os.path.isabs(f['path']) for f in m['files']))
        self.assertEqual({f['name'] for f in m['files']}, set(self.files))

    def test_manifest_limit(self):
        m = files.manifest(self._lib(), limit=2)
        self.assertEqual(m['total_files'], 2)

    def test_ui_file_names(self):
        names = files.ui_file_names([
            {'content': '[文件] a.pdf'}, Message(content='[文件] b.png'),
            {'content': '普通文本'}, {'content': '[文件]'},
        ])
        self.assertEqual(names, ['a.pdf', 'b.png'])

    def test_reconcile(self):
        out = files.reconcile(self._lib(), ['a.pdf', 'not_there.zip'])
        self.assertEqual(out['matched'], ['a.pdf'])
        self.assertEqual(out['missing_locally'], ['not_there.zip'])
        self.assertIn('b.png', out['unlisted_locally'])
        self.assertIn('c.mp4', out['unlisted_locally'])


class TestRegistryS3B(unittest.TestCase):
    def test_alignment(self):
        from pyweixin import linux
        s = linux.summary()
        self.assertGreaterEqual(s['implemented'], 50)
        self.assertGreater(s['alignment_rate'], 0.37)

    def test_names(self):
        from pyweixin.linux import compat
        for name in ('WeChatAuto.Messages.search_chat_history',
                     'utils.parse_chat_history', 'utils.traverse_chatList'):
            with self.subTest(name=name):
                self.assertEqual(compat.get(name).status, 'implemented')


if __name__ == '__main__':
    unittest.main(verbosity=2)
