'''
收藏面板移植(`pyweixin.linux.collections`)的验收测试。

安全钉死（老板批示）：`cardLink_to_url(delete=True)` 删收藏卡 = 破坏性 ——
分支由单测覆盖，真机只用 delete=False；`save_files` 只复制文件出来（非破坏）。
live-deferred：收藏面板当晚打不开（UI 输入层故障）。
'''
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import collections as C
from pyweixin.linux.menu import MenuItem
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
    def __init__(self, text=None):
        self.calls = []
        self._text = text

    def click(self, x, y, button=1, count=1):
        self.calls.append(('click', x, y))

    def move(self, x, y):
        self.calls.append(('move', x, y))

    def key(self, spec):
        self.calls.append(('key', spec))

    def clipboard_text_or_none(self):
        return self._text


class FakeRt:
    def __init__(self, elements, text=None):
        self._elements = elements
        self.x11 = FakeX11(text)
        self.dismissed = 0

    def app_elements(self):
        return list(self._elements)


def make_rows(*names):
    return [FakeEl('list item', n, Rect(300, 100 + i * 60, 500, 50))
            for i, n in enumerate(names)]


def env_rows():
    lst = FakeEl('list', '收藏', Rect(260, 140, 800, 700),
                 children=make_rows('链接卡标题 2026年12月3日',
                                    '报告.docx 6月2日',
                                    '普通卡片'))
    return FakeRt([lst])


class TestCollectionRows(unittest.TestCase):
    def test_finds_collection_list_not_session_list(self):
        sess = FakeEl('list', '会话', Rect(241, 141, 240, 700),
                      children=make_rows('a'))
        rt = env_rows()
        rt._elements.append(sess)
        rows = C.collection_rows(rt)
        self.assertTrue(all(r.rectangle().left > 240 for r in rows))
        self.assertEqual(len(rows), 3)

    def test_decoy_categories_list_never_satisfies_selector(self):
        cats = FakeEl('list', '收藏', Rect(241, 141, 240, 757),
                      children=make_rows('全部收藏', '最近使用', '笔记'))
        content = FakeEl('list', '收藏', Rect(481, 142, 927, 796),
                         children=make_rows('笔记A 1月1日'))
        rows = C.collection_rows(FakeRt([cats, content]))
        self.assertEqual([r.window_text() for r in rows], ['笔记A 1月1日'])

    def test_feed_list_decoy_never_satisfies_collection_selector(self):
        # 真实诱饵（2026-12-04 复验实测）：朋友圈 feed 列表 438 宽，能漏过
        # 纯宽度过滤；名字限定后永不匹配收藏行选择器
        feed = FakeEl('list', '朋友圈', Rect(580, 268, 438, 510),
                      children=make_rows('Heo 摸鱼日常 1小时前', '评论区'))
        content = FakeEl('list', '收藏', Rect(481, 142, 927, 796),
                         children=make_rows('笔记A 1月1日'))
        rows = C.collection_rows(FakeRt([feed, content]))
        self.assertEqual([r.window_text() for r in rows], ['笔记A 1月1日'])

    def test_message_list_decoy_never_satisfies(self):
        msg = FakeEl('list', '消息', Rect(481, 141, 927, 736),
                     children=make_rows('你好', '在吗'))
        with self.assertRaises(C.CollectionsError):
            C.collection_rows(FakeRt([msg]))

    def test_unnamed_content_list_still_matches(self):
        # 实测：内容区列表名字不稳定，'' 也出现过（2026-12-04 复验）
        content = FakeEl('list', '', Rect(481, 142, 927, 796),
                         children=make_rows('链接家长怒骂 2025年2月5日'))
        rows = C.collection_rows(FakeRt([content]))
        self.assertEqual([r.window_text() for r in rows],
                         ['链接家长怒骂 2025年2月5日'])

    def test_renamed_content_list_still_matches(self):
        # 实测：选中分类后内容区列表改名（'收藏' -> '链接' 等）
        content = FakeEl('list', '链接', Rect(481, 142, 927, 796),
                         children=make_rows('家长怒骂 2025年2月5日'))
        cats = FakeEl('list', '收藏', Rect(241, 141, 240, 757),
                      children=make_rows('全部收藏'))
        rows = C.collection_rows(FakeRt([cats, content]))
        self.assertEqual([r.window_text() for r in rows], ['家长怒骂 2025年2月5日'])

    def test_feed_list_alone_raises(self):
        feed = FakeEl('list', '朋友圈', Rect(580, 268, 438, 510),
                      children=make_rows('Heo 摸鱼日常 1小时前'))
        with self.assertRaises(C.CollectionsError):
            C.collection_rows(FakeRt([feed]))

    def test_only_side_panel_lists_raises(self):
        cats = FakeEl('list', '收藏', Rect(241, 141, 240, 757),
                      children=make_rows('全部收藏'))
        sess = FakeEl('list', '会话', Rect(241, 141, 240, 700),
                      children=make_rows('a'))
        with self.assertRaises(C.CollectionsError):
            C.collection_rows(FakeRt([cats, sess]))

    def test_missing_raises(self):
        with self.assertRaises(C.CollectionsError):
            C.collection_rows(FakeRt([]))


class TestCardLinkToUrl(unittest.TestCase):
    def _run(self, rt, menu_map, **kw):
        clicked = []

        def fake_open(rt_, row, **k):
            return [MenuItem(n, 10, 10, 80, 20) for n in menu_map.get(
                (row.window_text() or ''), [])]

        def fake_click(rt_, item, **k):
            clicked.append(item.name)

        with mock.patch.object(C.menu, 'open_message_menu', fake_open), \
             mock.patch.object(C.menu, 'click', fake_click), \
             mock.patch.object(C.menu, 'dismiss',
                               lambda rt_, **k: setattr(rt_, 'dismissed',
                                                        rt_.dismissed + 1)):
            out = C.cardLink_to_url(rt, **kw)
        return out, clicked

    def test_reads_urls_and_skips_non_link_rows(self):
        rt = env_rows()
        rt.x11._text = 'https://x.y/z'
        out, clicked = self._run(
            rt, {'链接卡标题 2026年12月3日': ['复制链接'],
                 '普通卡片': ['收藏']},
            number=5)
        self.assertEqual(out, {'https://x.y/z': '链接卡标题'})
        self.assertIn('复制链接', clicked)
        self.assertNotIn('收藏', clicked)      # 非链接行只 dismiss 不点
        self.assertEqual(rt.dismissed, 2)   # 两个非链接行都只 dismiss

    def test_number_limits(self):
        rt = FakeRt([FakeEl('list', '收藏', Rect(260, 140, 800, 700),
                            children=make_rows('A 1月1日', 'B 1月2日'))])
        rt.x11._text = 'https://u/1'
        out, _ = self._run(rt, {'A 1月1日': ['复制链接'], 'B 1月2日': ['复制链接']},
                           number=1)
        self.assertEqual(len(out), 1)

    def test_delete_branch_clicks_delete_and_confirm_unit_only(self):
        # 破坏性分支：单测覆盖，真机禁用
        rt = env_rows()
        rt.x11._text = 'https://x.y/z'
        confirm = FakeEl('button', '确定', Rect(700, 500, 80, 30))
        rt._elements.append(confirm)
        out, clicked = self._run(
            rt, {'链接卡标题 2026年12月3日': ['复制链接', '删除']},
            number=1, delete=True)
        self.assertIn('删除', clicked)
        self.assertIn(('click', 740, 515), rt.x11.calls)   # 确认被点（分支内）


class TestSaveFiles(unittest.TestCase):
    def test_saves_via_copy_and_save_pasted_file(self):
        rt = env_rows()
        saved = []

        def fake_open(rt_, row, **k):
            names = {'报告.docx 6月2日': ['复制'],
                     '链接卡标题 2026年12月3日': ['复制链接']}.get(
                         (row.window_text() or ''), [])
            return [MenuItem(n, 10, 10, 80, 20) for n in names]

        def fake_save(folder, x11=None):
            saved.append(folder)
            return '报告.docx'

        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(C.menu, 'open_message_menu', fake_open), \
             mock.patch.object(C.menu, 'click', lambda rt_, it, **k: None), \
             mock.patch.object(C.menu, 'dismiss', lambda rt_, **k: None), \
             mock.patch.object(C.SystemSettings, 'save_pasted_file', fake_save):
            out = C.save_files(rt, 5, td)
        self.assertEqual(out, [('6月2日', '报告.docx')])
        self.assertEqual(len(saved), 1)        # 只对「复制」行保存

    def test_bad_target_raises(self):
        with self.assertRaises(C.CollectionsError):
            C.save_files(env_rows(), 1, '/nonexistent-dir-xyz')


class TestFacade(unittest.TestCase):
    def test_facade_methods(self):
        from pyweixin.linux.auto import Collections
        self.assertTrue(callable(Collections.cardLink_to_url))
        self.assertTrue(callable(Collections.save_files))
        import inspect
        self.assertIn('delete',
                      inspect.signature(Collections.cardLink_to_url).parameters)


if __name__ == '__main__':
    unittest.main()


class TestNotes(unittest.TestCase):
    """take_notes / save_notes：Windows 流程组合 + 策略钉死。"""

    def _win(self):
        return FakeEl('frame', '新建笔记', Rect(400, 150, 600, 500))

    def test_take_notes_share_moments_forbidden(self):
        # 发朋友圈=破坏性 -> 显式报错，绝不静默
        with self.assertRaises(NotImplementedError):
            C.take_notes(FakeRt([]), text='x', share_moments=True)

    def test_take_notes_fills_and_saves(self):
        win = self._win()
        editor = FakeEl('text', '', Rect(420, 220, 560, 380))
        win._children.append(editor)
        rt = FakeRt([win, editor])   # 扁平列表（app_elements 语义）
        rt.pasted = []

        def paste(t):
            rt.pasted.append(t)

        rt.paste_text = paste
        with mock.patch.object(C, 'open_note', lambda rt_, **k: win):
            out = C.take_notes(rt, text='你好', files=['/tmp/a.txt'])
        self.assertTrue(out['ok'])
        self.assertEqual(rt.pasted, ['你好'])          # CJK 走剪贴板
        self.assertIn(('key', 'ctrl+v'), rt.x11.calls)  # 文件粘贴
        self.assertIn(('key', 'ctrl+s'), rt.x11.calls)  # 保存

    def test_save_notes_exports_via_notes2md(self):
        import tempfile
        win = self._win()
        row = FakeEl('list item', '笔记标题 2026年12月3日',
                     Rect(300, 100, 500, 50))
        lst = FakeEl('list', '收藏', Rect(260, 140, 800, 700), children=[row])
        rt = FakeRt([lst])
        calls = []

        def fake_open(rt_, **k):
            return win


        def fake_fav(rt_):
            d = tempfile.mkdtemp()
            with open(os.path.join(d, 'note.htm'), 'w') as f:
                f.write('<html></html>')
            return d

        def fake_export(res_dir, md_name='Notes.md'):
            calls.append((res_dir, md_name))
            return 'md'


        with tempfile.TemporaryDirectory() as tdir, \
             mock.patch.object(C, 'open_note', fake_open), \
             mock.patch.object(C, '_favorite_temp', fake_fav), \
             mock.patch.object(C, '_export_note', fake_export), \
             mock.patch.object(C, '_close_window', lambda rt_, w: None), \
             mock.patch.object(C, '_note_window', lambda rt_: win):
            out = C.save_notes(rt, 2, target_folder=tdir)
        self.assertEqual(out, ['2026年12月3日'])
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][1].endswith('.md'))

    def test_facade_note_methods(self):
        from pyweixin.linux.auto import Collections
        self.assertTrue(callable(Collections.take_notes))
        self.assertTrue(callable(Collections.save_notes))


class TestArticleLinks(unittest.TestCase):
    def test_collect_article_links_copy_pattern(self):
        lst = FakeEl('list', '收藏', Rect(260, 140, 800, 700),
                     children=make_rows('文章A 2026年12月4日', '文章B 2026年12月3日'))
        rt = FakeRt([lst], text='https://mp.weixin.qq.com/s/abc')

        def fake_open(rt_, row, **k):
            return [MenuItem('复制链接', 10, 10, 80, 20)]

        n = {'i': 0}

        def fake_click(rt_, it, **k):
            n['i'] += 1
            rt_.x11._text = f'https://mp.weixin.qq.com/s/{n["i"]}'

        with mock.patch.object(C.menu, 'open_message_menu', fake_open), \
             mock.patch.object(C.menu, 'click', fake_click), \
             mock.patch.object(C.menu, 'dismiss', lambda rt_, **k: None):
            out = C.collect_article_links(rt, number=2, delay=0)
        self.assertEqual(len(out), 2)          # 每篇 url 不同 -> 两条
        self.assertIn('文章A', out['https://mp.weixin.qq.com/s/1'])

    def test_offacc_partial_dependency_raises(self):
        # 打开公众号依赖 planned 的 search_official_account -> 可读 NotImplementedError
        from pyweixin.linux import collections as Cc
        with self.assertRaises(NotImplementedError):
            Cc.collect_offAcc_articles(FakeRt([]), '某号', 1)
