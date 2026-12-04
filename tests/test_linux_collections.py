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


class CountingX11(FakeX11):
    """记录 count 的点击器（钉单击/双击语义）。"""

    def click(self, x, y, button=1, count=1):
        self.calls.append(('click', x, y, count))


class TestOpenNoteChain(unittest.TestCase):
    """open_note 真机链路重映射（2026-12-04）：收藏 ->「笔记」分类单击 ->
    笔记项单击 -> 笔记窗。旧映射的双击绝不出现。"""

    def _env(self):
        entry = FakeEl('button', '收藏', Rect(181, 253, 60, 36))
        cats = FakeEl('list', '收藏', Rect(241, 141, 240, 757),
                      children=[FakeEl('list item', '全部收藏', Rect(241, 193, 240, 41)),
                                FakeEl('list item', '笔记', Rect(241, 357, 240, 41))])
        content = FakeEl('list', '收藏', Rect(481, 142, 927, 796),
                         children=[FakeEl('list item', '笔记A 1月1日',
                                          Rect(481, 150, 927, 94))])
        rt = FakeRt([entry, cats, content])
        rt.x11 = CountingX11()
        return rt, cats, content

    def test_chain_category_then_item_single_clicks(self):
        rt, cats, content = self._env()
        win = FakeEl('frame', '笔记', Rect(450, 180, 700, 640))
        with mock.patch('pyweixin.linux.contacts._ensure_chat_view',
                        lambda rt_: None), \
             mock.patch.object(C, '_note_window', lambda rt_: win):
            out = C.open_note(rt, timeout=0.5)
        self.assertIs(out, win)
        clicks = [c for c in rt.x11.calls if c[0] == 'click']
        # 侧边栏、分类行、笔记项各一次，全部单击（count=1）
        self.assertEqual(len(clicks), 3)
        self.assertTrue(all(c[3] == 1 for c in clicks), clicks)
        cat_c = cats.children()[1].rectangle().center
        item_c = content.children()[0].rectangle().center
        self.assertEqual(clicks[1][1:3], (cat_c.x, cat_c.y))   # 「笔记」分类行
        self.assertEqual(clicks[2][1:3], (item_c.x, item_c.y))  # 内容区笔记项

    def test_item_clicked_is_content_row_not_category(self):
        rt, cats, content = self._env()
        win = FakeEl('frame', '笔记', Rect(450, 180, 700, 640))
        with mock.patch('pyweixin.linux.contacts._ensure_chat_view',
                        lambda rt_: None), \
             mock.patch.object(C, '_note_window', lambda rt_: win):
            C.open_note(rt, timeout=0.5)
        item_click = [c for c in rt.x11.calls if c[0] == 'click'][-1]
        self.assertGreater(item_click[1], 400)   # 内容区 x>400，不是 241 面板

    def test_note_category_missing_raises(self):
        entry = FakeEl('button', '收藏', Rect(181, 253, 60, 36))
        cats = FakeEl('list', '收藏', Rect(241, 141, 240, 757),
                      children=[FakeEl('list item', '全部收藏', Rect(241, 193, 240, 41))])
        rt = FakeRt([entry, cats])
        rt.x11 = CountingX11()
        with mock.patch('pyweixin.linux.contacts._ensure_chat_view',
                        lambda rt_: None):
            with self.assertRaises(C.CollectionsError):
                C.open_note(rt, timeout=0.3)

    def test_inert_first_row_falls_through_to_next(self):
        # 实测：个别笔记卡点不动——顺序试下一项直到笔记窗出现
        entry = FakeEl('button', '收藏', Rect(181, 253, 60, 36))
        cats = FakeEl('list', '收藏', Rect(241, 141, 240, 757),
                      children=[FakeEl('list item', '笔记', Rect(241, 357, 240, 41))])
        content = FakeEl('list', '收藏', Rect(481, 142, 927, 796),
                         children=[FakeEl('list item', '笔记A 1月1日',
                                          Rect(481, 150, 927, 94)),
                                   FakeEl('list item', '笔记B 2月2日',
                                          Rect(481, 244, 927, 94))])
        rt = FakeRt([entry, cats, content])
        rt.x11 = CountingX11()
        win = FakeEl('frame', '笔记', Rect(450, 180, 700, 640))
        clicked = []
        orig = rt.x11.click

        def click(x, y, button=1, count=1):
            orig(x, y, button, count)
            clicked.append((x, y))

        rt.x11.click = click

        def note_window(rt_):
            return win if (481 + 463, 244 + 47) in clicked else None

        with mock.patch('pyweixin.linux.contacts._ensure_chat_view',
                        lambda rt_: None), \
             mock.patch.object(C, '_note_window', note_window):
            out = C.open_note(rt, timeout=0.4, poll=0.05)
        self.assertIs(out, win)
        self.assertEqual(clicked[-1], (944, 291))   # 最后命中第二条笔记行

    def test_note_window_x_name_fallback(self):
        # 真机坑#2：笔记窗 AT-SPI frame 空名 0x0 —— 兜底走 X 窗口名「笔记」
        rt = FakeRt([])
        geo = "Window 10485790\n  Position: 450,180 (screen: 0)\n  Geometry: 700x640 \n"

        class R:
            def __init__(self, stdout):
                self.stdout = stdout

        def fake_run(cmd, **k):
            return R('10485790\n' if 'search' in cmd else geo)

        with mock.patch('subprocess.run', fake_run):
            win = C._note_window(rt)
        self.assertEqual(win.window_text(), '笔记')
        self.assertEqual((win.rectangle().width, win.rectangle().height),
                         (700, 640))

    def test_note_window_x_fallback_skips_small_windows(self):
        rt = FakeRt([])
        geo = "Window 1\n  Position: 0,0 (screen: 0)\n  Geometry: 10x10 \n"

        class R:
            def __init__(self, stdout):
                self.stdout = stdout

        with mock.patch('subprocess.run', lambda cmd, **k: R(geo)):
            self.assertIsNone(C._note_window(rt))

    def test_close_window_titlebar_fallback(self):
        # AT-SPI 无关窗按钮时点标题栏 X（真机验证坐标），且限 win 矩形内
        rt = FakeRt([])
        rt.x11 = CountingX11()
        win = FakeEl('frame', '笔记', Rect(450, 180, 700, 640))
        C._close_window(rt, win)
        clicks = [c for c in rt.x11.calls if c[0] == 'click']
        self.assertEqual(len(clicks), 1)
        self.assertEqual(clicks[0][1:3], (450 + 700 - 27, 180 + 20))

    def test_no_note_window_after_click_raises(self):
        rt, _cats, _content = self._env()
        with mock.patch('pyweixin.linux.contacts._ensure_chat_view',
                        lambda rt_: None), \
             mock.patch.object(C, '_note_window', lambda rt_: None):
            with self.assertRaises(C.CollectionsError):
                C.open_note(rt, timeout=0.3, poll=0.05)


class TestOpenOfficialAccount(unittest.TestCase):
    """search_official_account 的列表模式路由（2026-12-04 livepass 步骤7）。"""

    def setUp(self):
        p = mock.patch('pyweixin.linux.contacts._ensure_chat_view',
                       lambda rt_: None)
        p.start()
        self.addCleanup(p.stop)

    def _env(self, oa_rows=None, with_mode_click=False):
        folder = FakeEl('list item', '公众号 [3条] 河北经贸大学: 直播预告 08:50 ',
                        Rect(241, 661, 240, 65))
        mode = FakeEl('button', '列表模式', Rect(1348, 102, 28, 28))
        msg = FakeEl('list', '消息', Rect(681, 141, 727, 736),
                     children=[FakeEl('list item', '', Rect(681, 200, 727, 230)),
                               FakeEl('list item', '昨天 15:04', Rect(681, 430, 727, 41))])
        els = [folder, mode, msg]
        rt = FakeRt(els)
        rt.x11 = CountingX11()
        if oa_rows is not None and not with_mode_click:
            els.append(self._oa_list(oa_rows))
        elif oa_rows is not None:
            orig_click = rt.x11.click
            def click(x, y, button=1, count=1):
                orig_click(x, y, button, count)
                if (x, y) == (mode.rectangle().center.x, mode.rectangle().center.y):
                    els.append(self._oa_list(oa_rows))
            rt.x11.click = click
        return rt, folder, mode

    def _oa_list(self, names):
        return FakeEl('list', '公众号', Rect(481, 140, 200, 798),
                      children=[FakeEl('list item', n, Rect(481, 140 + i * 68, 200, 68))
                                for i, n in enumerate(names)])

    def test_route_folder_listmode_exact_name_hit(self):
        rt, folder, mode = self._env(
            oa_rows=['河北经贸大学 “职” 达未来 08:50 ',
                     '河北经贸大学数智学院 [1条] 培训 ',
                     '创青春 [2条] 讲话 '], with_mode_click=True)
        out = C.open_official_account(rt, '河北经贸大学', load_delay=0)
        self.assertTrue(out['opened'])
        self.assertTrue(out['name'].startswith('河北经贸大学 “职'))  # 精确名，非数智学院
        clicks = [c for c in rt.x11.calls if c[0] == 'click']
        self.assertEqual(len(clicks), 3)   # 聚合行(标题区) -> 列表模式 -> OA 行(标题区)
        self.assertEqual(clicks[0][2], folder.rectangle().top + 12)
        self.assertEqual(clicks[1][1:3], (mode.rectangle().center.x,
                                          mode.rectangle().center.y))
        self.assertEqual(clicks[2][2], 140 + 12)   # 命中行=第一行标题区
        self.assertTrue(all(c[3] == 1 for c in clicks), clicks)
        self.assertEqual(out['article_rows'], 2)

    def test_no_mode_click_when_list_already_open(self):
        rt, _folder, mode = self._env(oa_rows=['创青春 [2条] 讲话 '])
        C.open_official_account(rt, '创青春', load_delay=0)
        clicks = [c for c in rt.x11.calls if c[0] == 'click']
        self.assertEqual(len(clicks), 2)   # 无「列表模式」点击
        self.assertNotIn((mode.rectangle().center.x, mode.rectangle().center.y),
                         [c[1:3] for c in clicks])

    def test_not_found_raises_no_results(self):
        from pyweixin.Errors import NoResultsError
        rt, _f, _m = self._env(oa_rows=['创青春 [2条] 讲话 '])
        with self.assertRaises(NoResultsError):
            C.open_official_account(rt, '河北经贸大学', load_delay=0)

    def test_prefix_rows_do_not_false_match(self):
        from pyweixin.Errors import NoResultsError
        rt, _f, _m = self._env(oa_rows=['河北经贸大学数智学院 [1条] 培训 '])
        with self.assertRaises(NoResultsError):   # '河北经贸大学' 不吃 '…数智学院'
            C.open_official_account(rt, '河北经贸大学', load_delay=0)

    def test_cards_label_without_oa_list_raises_but_never_clicks(self):
        # 列表态下按钮标签是「卡片模式」：无 OA 列表时如实报错、且绝不点它
        # （点了会退回卡片态）
        folder = FakeEl('list item', '公众号 更新 ', Rect(241, 661, 240, 65))
        cards_btn = FakeEl('button', '卡片模式', Rect(645, 102, 28, 28))
        msg = FakeEl('list', '消息', Rect(681, 141, 727, 736),
                     children=[FakeEl('list item', '', Rect(681, 200, 727, 230))])
        rt = FakeRt([folder, cards_btn, msg])
        rt.x11 = CountingX11()
        with self.assertRaises(C.CollectionsError):
            C.open_official_account(rt, '创青春', load_delay=0)
        self.assertNotIn((cards_btn.rectangle().center.x,
                          cards_btn.rectangle().center.y),
                         [c[1:3] for c in rt.x11.calls])

    def test_subscribe_forbidden(self):
        with self.assertRaises(NotImplementedError):
            C.open_official_account(FakeRt([]), '某号', subscribe=True)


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

    def test_collect_article_links_explicit_rows(self):
        # rows 参数：公众号正文流行来源（不再依赖收藏行选择器）
        row = FakeEl('list item', '', Rect(681, 200, 727, 230))
        rt = FakeRt([], text='https://mp.weixin.qq.com/s/oa1')
        with mock.patch.object(C.menu, 'open_message_menu',
                               lambda rt_, r, **k: [MenuItem('复制链接', 10, 10, 80, 20)]), \
             mock.patch.object(C.menu, 'click', lambda rt_, it, **k: None), \
             mock.patch.object(C.menu, 'dismiss', lambda rt_, **k: None):
            out = C.collect_article_links(rt, number=1, delay=0, rows=[row])
        self.assertEqual(list(out), ['https://mp.weixin.qq.com/s/oa1'])

    def test_collect_offacc_full_chain(self):
        # OA 打开步已补全（2026-12-04 follow-up）：路由 + 文章行来源接线
        calls = {}

        def fake_open(rt_, name, **k):
            calls['open'] = name
            return {'opened': True, 'name': name}

        art_rows = [FakeEl('list item', '', Rect(681, 200, 727, 230))]

        def fake_links(rt_, number, delay, rows=None):
            calls['rows'] = rows
            return {'https://u/1': '标题'}

        with mock.patch.object(C, 'open_official_account', fake_open), \
             mock.patch.object(C, 'official_account_article_rows',
                               lambda rt_: art_rows), \
             mock.patch.object(C, 'collect_article_links', fake_links):
            out = C.collect_offAcc_articles(FakeRt([]), '某号', 1)
        self.assertEqual(out, {'https://u/1': '标题'})
        self.assertEqual(calls['open'], '某号')
        self.assertEqual(calls['rows'], art_rows)

    def test_facade_offacc_methods(self):
        from pyweixin.linux.auto import Collections, Navigator
        self.assertTrue(callable(Collections.collect_offAcc_articles))
        self.assertTrue(callable(Navigator.search_official_account))
