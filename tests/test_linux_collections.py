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
        def _forbidden(*a, **k):
            raise AssertionError('take_notes 绝不能走 open_note（会覆盖现存笔记）')

        with mock.patch.object(C, 'open_note', _forbidden), \
             mock.patch.object(C, '_new_note_window', lambda rt_, **k: win):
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
    """search_official_account 的通讯录「公众号、服务号」名单路由
    （2026-12-04 follow-up v2）：精确名匹配、歧义报错、仅已关注 OA。"""

    def setUp(self):
        p = mock.patch('pyweixin.linux.contacts._ensure_chat_view',
                       lambda rt_: None)
        p.start()
        self.addCleanup(p.stop)

    def _env(self, oa_names=('超视', '河北经贸大学',
                             '河北经贸大学数智学院'), with_profile=False,
             collapsed=False):
        sidebar = FakeEl('button', '通讯录', Rect(181, 205, 60, 36))
        sec = FakeEl('list item', '公众号、服务号36', Rect(241, 265, 240, 36))
        hdr = FakeEl('list item', '', Rect(241, 301, 240, 36))
        oa_rows = [FakeEl('list item', n, Rect(241, 337 + i * 54, 240, 54))
                   for i, n in enumerate(oa_names)]
        contact_decoy = FakeEl('list item', '张三', Rect(241, 900, 240, 54))
        next_sec = FakeEl('list item', '联系人276', Rect(241, 850, 240, 36))
        lst = FakeEl('list', '通讯录', Rect(241, 141, 240, 797),
                     children=[sec, hdr] + ([] if collapsed else oa_rows)
                     + [next_sec, contact_decoy])
        els = [sidebar, lst]
        rt = FakeRt(els)
        rt.x11 = CountingX11()
        if collapsed:
            orig_click0 = rt.x11.click

            def click0(x, y, button=1, count=1):
                orig_click0(x, y, button, count)
                sr = sec.rectangle()
                if (x, y) == (sr.center.x, sr.top + 12):
                    lst._children.extend(oa_rows)

            rt.x11.click = click0
        if with_profile:
            els.append(FakeEl('button', '查看历史消息', Rect(891, 329, 108, 30)))
        else:
            orig_click = rt.x11.click

            def click(x, y, button=1, count=1):
                orig_click(x, y, button, count)
                # OA 行（标题区）点击后资料页才出现
                for row in oa_rows:
                    rr = row.rectangle()
                    if (x, y) == (rr.center.x, rr.top + 12):
                        els.append(FakeEl('button', '查看历史消息',
                                          Rect(891, 329, 108, 30)))
            rt.x11.click = click
        return rt, sec, oa_rows

    def test_route_exact_name_hit(self):
        rt, sec, oa_rows = self._env(collapsed=True)
        out = C.open_official_account(rt, '河北经贸大学', load_delay=0)
        self.assertTrue(out['opened'])
        self.assertTrue(out['followed_only'])
        self.assertEqual(out['oa_rows'], 3)     # 组界内 OA 行（联系人诱饵被排除）
        clicks = [c for c in rt.x11.calls if c[0] == 'click']
        self.assertEqual(len(clicks), 3)        # 通讯录 -> 分组行 -> OA 行
        sr = sec.rectangle()
        self.assertEqual(clicks[1][2], sr.top + 12)
        hr = oa_rows[1].rectangle()
        self.assertEqual(clicks[2][1:3], (hr.center.x, hr.top + 12))
        self.assertTrue(all(c[3] == 1 for c in clicks), clicks)

    def test_prefix_rows_do_not_false_match(self):
        from pyweixin.Errors import NoResultsError
        rt, _s, _r = self._env(oa_names=('河北经贸大学数智学院',))
        with self.assertRaises(NoResultsError):
            C.open_official_account(rt, '河北经贸大学', load_delay=0)

    def test_manage_window_rows_do_not_poison_group_bounds(self):
        # 2026-12-07 实测毒化：通讯录管理窗行 x=440 混进平铺 -> '全部(273)' 被当
        # 组界 -> OA 组算出 0 行。scoped 到「通讯录」列表 children 后修复。
        sidebar = FakeEl('button', '通讯录', Rect(181, 205, 60, 36))
        sec = FakeEl('list item', '公众号、服务号36', Rect(241, 265, 240, 36))
        oa = FakeEl('list item', '河北经贸大学', Rect(241, 301, 240, 54))
        lst = FakeEl('list', '通讯录', Rect(241, 141, 240, 797), children=[sec, oa])
        manage_decoy = FakeEl('list', '管理内容', Rect(440, 219, 720, 560),
                              children=[FakeEl('list item', '全部(273)', Rect(440, 260, 200, 40)),
                                        FakeEl('list item', '标签', Rect(440, 376, 200, 40))])
        rt = FakeRt([sidebar, lst, manage_decoy])
        rt.x11 = CountingX11()
        rows = C.official_account_rows(rt)
        self.assertEqual([r.window_text() for r in rows], ['河北经贸大学'])

    def test_render_duplicate_rows_dedupe(self):
        # 虚拟列表渲染残影：同名同矩形只算一行（不触发歧义）
        sidebar = FakeEl('button', '通讯录', Rect(181, 205, 60, 36))
        sec = FakeEl('list item', '公众号、服务号36', Rect(241, 265, 240, 36))
        r1 = FakeEl('list item', '河北经贸大学', Rect(241, 337, 240, 54))
        r1b = FakeEl('list item', '河北经贸大学', Rect(241, 337, 240, 54))
        lst = FakeEl('list', '通讯录', Rect(241, 141, 240, 797),
                     children=[sec, r1, r1b])
        els = [sidebar, lst]
        rt = FakeRt(els)
        rt.x11 = CountingX11()
        orig = rt.x11.click

        def click(x, y, button=1, count=1):
            orig(x, y, button, count)
            els.append(FakeEl('button', '查看历史消息', Rect(891, 329, 108, 30)))

        rt.x11.click = click
        out = C.open_official_account(rt, '河北经贸大学', load_delay=0)
        self.assertTrue(out['opened'])
        self.assertEqual(out['oa_rows'], 1)      # 残影已去重

    def test_expanded_group_not_reclicked(self):
        # 组已展开 -> 不再点分组行（再点会折叠 -> 名单消失）
        sidebar = FakeEl('button', '通讯录', Rect(181, 205, 60, 36))
        sec = FakeEl('list item', '公众号、服务号36', Rect(241, 265, 240, 36))
        row = FakeEl('list item', '河北经贸大学', Rect(241, 337, 240, 54))
        lst = FakeEl('list', '通讯录', Rect(241, 141, 240, 797),
                     children=[sec, row])
        els = [sidebar, lst]
        rt = FakeRt(els)
        rt.x11 = CountingX11()
        orig = rt.x11.click

        def click(x, y, button=1, count=1):
            orig(x, y, button, count)
            els.append(FakeEl('button', '查看历史消息', Rect(891, 329, 108, 30)))

        rt.x11.click = click
        C.open_official_account(rt, '河北经贸大学', load_delay=0)
        clicks = [c for c in rt.x11.calls if c[0] == 'click']
        self.assertEqual(len(clicks), 2)   # 通讯录 + OA 行；分组行未被再点
        sr = sec.rectangle()
        self.assertNotIn((sr.center.x, sr.top + 12), [c[1:3] for c in clicks])

    def test_scrolled_name_found(self):
        # 虚拟列表：目标 OA 不在首屏 -> 向下滚动后命中
        seen = {'n': 0}

        class Scroller(CountingX11):
            def scroll(self, x, y, clicks):
                self.calls.append(('scroll', x, y, clicks))

        sidebar = FakeEl('button', '通讯录', Rect(181, 205, 60, 36))
        sec = FakeEl('list item', '公众号、服务号36', Rect(241, 265, 240, 36))

        def make_rows(names):
            return [FakeEl('list item', n, Rect(241, 337 + i * 54, 240, 54))
                    for i, n in enumerate(names)]

        first = FakeEl('list', '通讯录', Rect(241, 141, 240, 797),
                       children=[sec] + make_rows(['超视', '创青春']))
        els = [sidebar, first]
        rt = FakeRt(els)
        rt.x11 = Scroller()

        def on_scroll(x, y, clicks):
            if seen['n'] == 0:
                seen['n'] = 1
                els[1] = FakeEl('list', '通讯录', Rect(241, 141, 240, 797),
                                children=[sec] + make_rows(['河北经贸大学']))

        rt.x11.scroll = lambda x, y, c: (rt.x11.calls.append(('scroll', x, y, c)),
                                         on_scroll(x, y, c))
        orig_click = rt.x11.click

        def click(x, y, button=1, count=1):
            orig_click(x, y, button, count)
            els.append(FakeEl('button', '查看历史消息', Rect(891, 329, 108, 30)))

        rt.x11.click = click
        out = C.open_official_account(rt, '河北经贸大学', load_delay=0)
        self.assertTrue(out['opened'])
        self.assertTrue(any(c[0] == 'scroll' and c[3] < 0
                            for c in rt.x11.calls))

    def test_contact_group_namesake_not_ambiguous(self):
        # 实测回归（2026-12-04）：联系人组里也有「河北经贸大学」——组界外同名
        # 不构成歧义
        rt, _s, _r = self._env(oa_names=('河北经贸大学',))
        # 把联系人诱饵改成同名
        for e in rt._elements:
            for k in e.children():
                if (k.window_text() or '') == '张三':
                    k._name = '河北经贸大学'
        out = C.open_official_account(rt, '河北经贸大学', load_delay=0)
        self.assertTrue(out['opened'])
        self.assertEqual(out['oa_rows'], 1)

    def test_ambiguity_raises(self):
        rt, _s, _r = self._env(oa_names=('同名号', '同名号', '别的号'))
        with self.assertRaises(C.CollectionsError):
            C.open_official_account(rt, '同名号', load_delay=0)

    def test_not_found_raises_no_results(self):
        from pyweixin.Errors import NoResultsError
        rt, _s, _r = self._env(oa_names=('超视',))
        with self.assertRaises(NoResultsError):
            C.open_official_account(rt, '不存在的号', load_delay=0)

    def test_section_missing_raises(self):
        sidebar = FakeEl('button', '通讯录', Rect(181, 205, 60, 36))
        rt = FakeRt([sidebar])
        rt.x11 = CountingX11()
        with self.assertRaises(C.CollectionsError):
            C.open_official_account(rt, '某号', load_delay=0)

    def test_subscribe_forbidden(self):
        with self.assertRaises(NotImplementedError):
            C.open_official_account(FakeRt([]), '某号', subscribe=True)

    def test_open_official_chat_clicks_sini_and_reads_rows(self):
        sini = FakeEl('button', '私信', Rect(734, 307, 60, 25))
        art = FakeEl('list item', '', Rect(501, 256, 596, 230))
        msg = FakeEl('list', '消息', Rect(501, 260, 596, 497), children=[art])
        rt = FakeRt([sini, msg])
        rt.x11 = CountingX11()
        rows = C._open_official_chat(rt, '河北经贸大学', load_delay=0, timeout=1)
        self.assertEqual(rows, [art])
        clicks = [c for c in rt.x11.calls if c[0] == 'click']
        self.assertEqual(clicks[0][1:3], (sini.rectangle().center.x,
                                          sini.rectangle().center.y))

    def test_open_official_chat_via_history_window(self):
        # 实测链：私信在「查看历史消息」开出的主页窗里——先开主页窗再点私信
        hist = FakeEl('button', '查看历史消息', Rect(891, 329, 108, 30))
        sini = FakeEl('button', '私信', Rect(734, 307, 60, 25))
        art = FakeEl('list item', '', Rect(501, 256, 596, 230))
        msg = FakeEl('list', '消息', Rect(501, 260, 596, 497), children=[art])
        els = [hist]
        rt = FakeRt(els)
        rt.x11 = CountingX11()
        orig = rt.x11.click

        def click(x, y, button=1, count=1):
            orig(x, y, button, count)
            if (x, y) == (hist.rectangle().center.x, hist.rectangle().center.y):
                els.extend([sini, msg])     # 主页窗出现后才有私信/消息流

        rt.x11.click = click
        rows = C._open_official_chat(rt, '某号', load_delay=0, timeout=2)
        self.assertEqual(rows, [art])
        clicks = [c for c in rt.x11.calls if c[0] == 'click']
        self.assertEqual(len(clicks), 2)    # 查看历史消息 -> 私信
        self.assertEqual(clicks[1][1:3], (sini.rectangle().center.x,
                                          sini.rectangle().center.y))

    def test_open_official_chat_missing_sini_raises(self):
        with self.assertRaises(C.CollectionsError):
            C._open_official_chat(FakeRt([]), '某号', timeout=0.3)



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
             mock.patch.object(C, '_open_official_chat',
                               lambda rt_, n, **k: art_rows), \
             mock.patch.object(C, 'collect_article_links', fake_links):
            out = C.collect_offAcc_articles(FakeRt([]), '某号', 1)
        self.assertEqual(out, {'https://u/1': '标题'})
        self.assertEqual(calls['open'], '某号')
        self.assertEqual(calls['rows'], art_rows)

    def test_facade_offacc_methods(self):
        from pyweixin.linux.auto import Collections, Navigator
        self.assertTrue(callable(Collections.collect_offAcc_articles))
        self.assertTrue(callable(Navigator.search_official_account))


class TestOpenAddFriendPanel(unittest.TestCase):
    """open_add_friend_panel：只读 dump 弹层条目（2026-12-06 翻案实现）。"""

    def test_opens_dumps_and_dismisses(self):
        btn = FakeEl('button', '快捷操作', Rect(441, 103, 28, 28))
        els = [btn]
        rt = FakeRt(els)
        rt.x11 = CountingX11()
        orig = rt.x11.click
        def click(x, y, button=1, count=1):
            orig(x, y, button, count)
            els.extend([FakeEl('list item', '发起群聊', Rect(421, 129, 120, 36)),
                        FakeEl('list item', '添加朋友', Rect(421, 165, 120, 36))])
        rt.x11.click = click
        from pyweixin.linux import panels as P
        out = P.open_add_friend_panel(rt, timeout=1.0)
        self.assertTrue(out['opened'])
        self.assertEqual(out['items'], ['发起群聊', '添加朋友'])
        from pyweixin.linux.menu import MENU_DISMISS_POINT
        self.assertTrue(any(c[0] == 'click' and c[1:3] == MENU_DISMISS_POINT
                            for c in rt.x11.calls))  # 空白点收起，不用 Esc

    def test_no_popup_reports_closed(self):
        btn = FakeEl('button', '快捷操作', Rect(441, 103, 28, 28))
        rt = FakeRt([btn])
        rt.x11 = CountingX11()
        from pyweixin.linux import panels as P
        out = P.open_add_friend_panel(rt, timeout=0.4)
        self.assertFalse(out['opened'])
        self.assertEqual(out['items'], [])

    def test_missing_entry_raises(self):
        from pyweixin.linux import panels as P
        with self.assertRaises(P.PanelUnavailable):
            P.open_add_friend_panel(FakeRt([]), timeout=0.3)


class TestContactsManagePack(unittest.TestCase):
    """通讯录管理四件套（2026-12-07 翻案实现）：开窗/收起/标签/最近群聊。"""

    def _env(self):
        from pyweixin.linux import panels as P
        side = FakeEl('button', '通讯录', Rect(181, 205, 60, 36))
        bar = FakeEl('list item', '', Rect(261, 131, 240, 52))
        lst = FakeEl('list', '通讯录', Rect(241, 141, 240, 797),
                     children=[bar, FakeEl('list item', '新的朋友', Rect(241, 193, 240, 36))])
        els = [side, lst]
        rt = FakeRt(els)
        rt.x11 = CountingX11()
        orig = rt.x11.click
        def click(x, y, button=1, count=1):
            orig(x, y, button, count)
            if (x, y) == (bar.rectangle().center.x, bar.rectangle().center.y):
                els.extend([FakeEl('list item', '朋友权限', Rect(440, 336, 120, 36)),
                            FakeEl('list item', '标签', Rect(440, 376, 120, 36)),
                            FakeEl('list item', '最近群聊', Rect(440, 416, 120, 36)),
                            FakeEl('list item', '跑步群(5)', Rect(800, 300, 200, 40))])
        rt.x11.click = click
        return rt

    def test_open_reads_sections(self):
        from pyweixin.linux import panels as P
        rt = self._env()
        out = P.open_contacts_manage(rt, timeout=1.5)
        self.assertTrue(out['opened'])
        self.assertEqual(set(out['sections']), {'朋友权限', '标签', '最近群聊'})

    def test_section_items_read(self):
        from pyweixin.linux import panels as P
        rt = self._env()
        P.open_contacts_manage(rt, timeout=1.5)
        items = P.manage_section_items(rt, '最近群聊', timeout=1.0)
        self.assertIn('跑步群(5)', items)

    def test_collapse_touches_only_section_rows(self):
        from pyweixin.linux import panels as P
        rt = self._env()
        P.open_contacts_manage(rt, timeout=1.5)
        out = P.collapse_contact_manage(rt)
        self.assertEqual(out['collapsed'], ['朋友权限', '标签', '最近群聊'])

    def test_unknown_section_raises(self):
        from pyweixin.linux import panels as P
        with self.assertRaises(P.PanelError):
            P.manage_section_items(self._env(), '不存在', timeout=0.3)

    def test_missing_bar_raises(self):
        from pyweixin.linux import panels as P
        rt = FakeRt([FakeEl('button', '通讯录', Rect(181, 205, 60, 36))])
        rt.x11 = CountingX11()
        with self.assertRaises(P.PanelUnavailable):
            P.open_contacts_manage(rt, timeout=0.4)


class TestSendAudios(unittest.TestCase):
    """send_audios_to_friend：音频文件走文件发送链（Linux 偏差如实入档）。"""

    def test_sends_via_file_chain(self):
        import tempfile, os
        from pyweixin.linux.auto import Messages
        import unittest.mock as mock
        f = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
        f.write(b'RIFF'); f.close()
        captured = {}
        def fake_send(rt_, friend, files, **k):
            captured['friend'] = friend; captured['files'] = files
            return {'ok': True}
        try:
            with mock.patch('pyweixin.linux.media.send', fake_send):
                out = Messages.send_audios_to_friend('文件传输助手', [f.name], audio_length=30)
            self.assertEqual(out, {'ok': True})
            self.assertEqual(captured['friend'], '文件传输助手')
            self.assertEqual(captured['files'], [f.name])
        finally:
            os.unlink(f.name)

    def test_missing_file_raises(self):
        from pyweixin.linux.auto import Messages
        from pyweixin.Errors import NoFilesToSendError
        with self.assertRaises(NoFilesToSendError):
            Messages.send_audios_to_friend('文件传输助手', ['/tmp/不存在的音频.wav'])

    def test_empty_list_raises(self):
        from pyweixin.linux.auto import Messages
        from pyweixin.Errors import NoFilesToSendError
        with self.assertRaises(NoFilesToSendError):
            Messages.send_audios_to_friend('文件传输助手', [])

    def test_audio_length_bounds(self):
        import tempfile, os
        from pyweixin.linux.auto import Messages
        f = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
        f.write(b'RIFF'); f.close()
        try:
            with self.assertRaises(ValueError):
                Messages.send_audios_to_friend('文件传输助手', [f.name], audio_length=61)
        finally:
            os.unlink(f.name)


class TestProcessAudios(unittest.TestCase):
    """Linux 版 process_audios（Windows utils.py win32gui 不可导入 -> 独立模块）。"""

    def _wav(self, seconds=3, sr=8000):
        import wave, struct, tempfile, os
        f = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
        f.close()
        w = wave.open(f.name, 'wb')
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(struct.pack('<' + 'h' * (sr * seconds), *([0] * (sr * seconds))))
        w.close()
        return f.name

    def test_truncates_to_audio_length(self):
        import os
        from pyweixin.linux.audio import process_audios
        f = self._wav(seconds=3, sr=8000)
        try:
            out = process_audios([f], audio_length=1)
            self.assertEqual(len(out), 1)
            sr, samples = out[0]
            self.assertEqual(sr, 8000)
            self.assertLessEqual(len(samples), 8000)   # 截到 1s
        finally:
            os.unlink(f)

    def test_skips_missing_and_unsupported(self):
        from pyweixin.linux.audio import process_audios
        self.assertEqual(process_audios(['/tmp/不存在.wav', '/tmp/a.txt']), [])

    def test_facade_matches_windows_shape(self):
        import os
        from pyweixin.linux.auto import Tools
        f = self._wav(seconds=1)
        try:
            out = Tools.process_audios([f], audio_length=1)
            self.assertEqual(len(out), 1)
        finally:
            os.unlink(f)


class TestSaveNotesDegraded(unittest.TestCase):
    """save_notes 降级导出：Notes2MD 路线必空时兜底行摘要 Markdown。"""

    def _env(self):
        rows = [FakeEl('list item', '笔记一 你好世界…', Rect(300, 200, 320, 72)),
                FakeEl('list item', '笔记二 计划清单…', Rect(300, 280, 320, 72))]
        lst = FakeEl('list', '收藏内容', Rect(261, 185, 320, 793), children=rows)
        cat = FakeEl('list item', '笔记', Rect(31, 322, 180, 36))
        return FakeRt([FakeEl('button', '收藏', Rect(181, 270, 60, 36)), cat, lst])

    def test_degraded_export_writes_summaries(self):
        import tempfile
        rt = self._env()
        with tempfile.TemporaryDirectory() as d:
            out = C._save_notes_degraded(rt, d)
            self.assertTrue(out['degraded'])
            self.assertEqual(out['count'], 2)
            text = open(out['saved'][0], encoding='utf-8').read()
            self.assertIn('笔记一 你好世界', text)
            self.assertIn('**非全文**', text)

    def test_save_notes_falls_back_to_degraded(self):
        import tempfile, os, unittest.mock as mock
        rt = self._env()
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(C, '_favorite_temp', lambda rt_: d):
                with mock.patch.object(C, '_note_window', lambda rt_: None):
                    with mock.patch.object(C, '_export_note',
                                           lambda *a, **k: (_ for _ in ()).throw(RuntimeError('no cache'))):
                        saved = C.save_notes(rt, 2, d, timeout=0.3)
            self.assertEqual(saved, ['degraded-summary'])
            self.assertTrue(os.path.exists(os.path.join(d, 'notes-summary.md')))

    def test_requires_explicit_target(self):
        from pyweixin.linux.exporter import ExportTargetError
        with self.assertRaises(ExportTargetError):
            C._save_notes_degraded(FakeRt([]), None)

    def test_target_must_be_folder(self):
        from pyweixin.linux.exporter import ExportTargetError
        with self.assertRaises(ExportTargetError):
            C._save_notes_degraded(FakeRt([]), '/tmp/不存在的文件夹-xyz')


class TestOpenChatfiles(unittest.TestCase):
    """open_chatfiles：侧栏「更多」->「聊天文件」（2026-12-08 翻案实现）。"""

    def _env(self):
        more = FakeEl('button', '更多', Rect(213, 896, 36, 36))
        els = [more]
        rt = FakeRt(els)
        rt.x11 = CountingX11()
        orig = rt.x11.click
        def click(x, y, button=1, count=1):
            orig(x, y, button, count)
            if (x, y) == (more.rectangle().center.x, more.rectangle().center.y):
                els.append(FakeEl('button', '聊天文件', Rect(254, 747, 120, 32)))
            elif els and (x, y) == (254+60, 747+16):
                els.append(FakeEl('list item', '报告.pdf 天枰座 ', Rect(510, 485, 300, 60)))
        rt.x11.click = click
        return rt

    def test_opens_and_reads_rows(self):
        from pyweixin.linux import panels as P
        rt = self._env()
        out = P.open_chatfiles(rt, timeout=1.5)
        self.assertTrue(out['opened'])
        self.assertIn('报告.pdf 天枰座', out['rows'][0])

    def test_missing_more_raises(self):
        from pyweixin.linux import panels as P
        rt = FakeRt([])
        rt.x11 = CountingX11()
        with self.assertRaises(P.PanelUnavailable):
            P.open_chatfiles(rt, timeout=0.4)


class TestChatfilesExport(unittest.TestCase):
    """save_chatfiles/export_recent_files：窗内行名+磁盘双源拷贝（只读）。"""

    def test_export_copies_matching_files(self):
        import tempfile, os
        from pyweixin.linux import files as FL
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
            open(os.path.join(src, '报告.pdf'), 'wb').write(b'x')
            open(os.path.join(src, '无关.txt'), 'wb').write(b'y')
            def fake_open(rt):
                return {'opened': True, 'rows': ['报告.pdf 天枰座 ', '压缩文件', '文件管理']}
            import unittest.mock as mock
            class P:
                chatfiles_folder = src
            with mock.patch('pyweixin.linux.panels.open_chatfiles', fake_open), \
                 mock.patch('pyweixin.linux.paths.resolve', lambda *a, **k: P()):
                out = FL.export_recent_files(None, dst)
            self.assertEqual([os.path.basename(x) for x in out], ['报告.pdf'])
            self.assertTrue(os.path.exists(os.path.join(dst, '报告.pdf')))

    def test_save_chatfiles_filters_by_friend_and_number(self):
        import tempfile, os, unittest.mock as mock
        from pyweixin.linux import files as FL
        with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as dst:
            open(os.path.join(src, 'a.pdf'), 'wb').write(b'x')
            open(os.path.join(src, 'b.pdf'), 'wb').write(b'y')
            def fake_open(rt):
                return {'opened': True, 'rows': ['a.pdf 天枰座 ', 'b.pdf 群友 ']}
            class P:
                chatfiles_folder = src
            with mock.patch('pyweixin.linux.panels.open_chatfiles', fake_open), \
                 mock.patch('pyweixin.linux.paths.resolve', lambda *a, **k: P()):
                out = FL.save_chatfiles(None, '天枰座', 5, dst)
            self.assertEqual([os.path.basename(x) for x in out], ['a.pdf'])


class TestOpenMiniprogramPane(unittest.TestCase):
    """open_miniprogram_pane：侧栏「小程序面板」直达（2026-12-09 翻案）。"""

    def test_opens_embedded_pane(self):
        from pyweixin.linux import panels as P
        btn = FakeEl('button', '小程序面板', Rect(201, 339, 60, 36))
        els = [btn]
        rt = FakeRt(els)
        rt.x11 = CountingX11()
        orig = rt.x11.click
        def click(x, y, button=1, count=1):
            orig(x, y, button, count)
            els.append(FakeEl('label', '最近使用', Rect(350, 300, 120, 30)))
        rt.x11.click = click
        out = P.open_miniprogram_pane(rt, timeout=1.5)
        self.assertTrue(out['opened'])
        self.assertEqual(out['surface'], 'embedded')

    def test_missing_button_raises(self):
        from pyweixin.linux import panels as P
        rt = FakeRt([])
        rt.x11 = CountingX11()
        with self.assertRaises(P.PanelUnavailable):
            P.open_miniprogram_pane(rt, timeout=0.4)
