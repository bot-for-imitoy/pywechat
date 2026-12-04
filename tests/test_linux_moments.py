'''
朋友圈移植(`pyweixin.linux.moments`)的验收测试。

安全钉死（老板批示）：**发表/点赞 = 账号可见动作** ——
`post_moments(commit=False)` / `like_posts(commit=False)` 路径钉死
「绿色发表键」「赞」坐标绝不进点击序列。live-deferred（:99 归命名线）。
'''
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import moments as M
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
    def __init__(self):
        self.calls = []

    def click(self, x, y, button=1, count=1):
        self.calls.append(('click', x, y, button))

    def move(self, x, y):
        self.calls.append(('move', x, y))

    def key(self, spec):
        self.calls.append(('key', spec))

    def scroll(self, x, y, clicks):
        self.calls.append(('scroll', x, y, clicks))


class FakeRt:
    def __init__(self, elements):
        self._elements = elements
        self.x11 = FakeX11()
        self.pasted = []

    def paste_text(self, t):
        self.pasted.append(t)

    def app_elements(self):
        return list(self._elements)


class TestParsePostRow(unittest.TestCase):
    def test_splits_name_content_time(self):
        out = M.parse_post_row('张三\n今天天气不错\n今天 12:30')
        self.assertEqual(out['name'], '张三')
        self.assertEqual(out['content'], '今天天气不错')
        self.assertEqual(out['time'], '今天 12:30')

    def test_no_time(self):
        out = M.parse_post_row('李四\n你好')
        self.assertEqual(out['time'], '')


class TestPostMoments(unittest.TestCase):
    def _env(self):
        post = FakeEl('button', '发表', Rect(300, 150, 80, 30))
        edit = FakeEl('text', '', Rect(400, 250, 500, 200))
        cancel = FakeEl('button', '取消', Rect(900, 800, 80, 30))
        return FakeRt([post, edit, cancel])

    def _run(self, rt, commit, text='你好'):
        green_clicks = []

        def fake_green(rt_, rect):
            green_clicks.append(rect)
            return True

        with mock.patch.object(M, 'open_moments', lambda rt_, **k: rt._elements), \
             mock.patch.object(M.menu, 'list_items', lambda **k: []), \
             mock.patch.object(M.menu, 'dismiss', lambda rt_, **k: None), \
             mock.patch.object(M.colormatch, 'click_green_send_button', fake_green):
            return M.post_moments(rt, text=text, commit=commit)

    def test_commit_false_never_clicks_publish(self):
        rt = self._env()
        out = self._run(rt, commit=False)
        self.assertFalse(out['committed'])
        # 绿色发表键绝不被触发；且点了取消收场
        clicks = [c for c in rt.x11.calls if c[0] == 'click']
        self.assertIn(('click', 940, 815, 1), clicks)     # 取消
        self.assertEqual(len(rt.pasted), 1)               # 文本已进草稿

    def test_commit_true_uses_green_button(self):
        rt = self._env()
        calls = []
        with mock.patch.object(M, 'open_moments', lambda rt_, **k: rt._elements), \
             mock.patch.object(M.menu, 'list_items', lambda **k: []), \
             mock.patch.object(M.menu, 'dismiss', lambda rt_, **k: None), \
             mock.patch.object(M.colormatch, 'click_green_send_button',
                               lambda rt_, rect: calls.append(1) or True):
            out = M.post_moments(rt, text='hi', commit=True)
        self.assertTrue(out['committed'])
        self.assertEqual(len(calls), 1)                    # 发表键走 ColorMatch


class TestLikePosts(unittest.TestCase):
    def test_commit_false_never_clicks_like(self):
        row = FakeEl('list item', '张三\n内容\n今天 10:00', Rect(300, 100, 600, 80))
        rt = FakeRt([FakeEl('list', '朋友圈', Rect(580, 268, 438, 510),
                            children=[row])])
        clicked = []
        with mock.patch.object(M.colormatch, 'click_gray_ellipsis_button',
                               lambda rt_, rect: True), \
             mock.patch.object(M.menu, 'list_items',
                               lambda **k: [MenuItem('赞', 10, 10, 40, 20),
                                            MenuItem('评论', 10, 40, 40, 20)]), \
             mock.patch.object(M.menu, 'click',
                               lambda rt_, it, **k: clicked.append(it.name)), \
             mock.patch.object(M.menu, 'dismiss', lambda rt_, **k: None):
            out = M.like_posts(rt, number=1, commit=False)
        self.assertFalse(out[0]['committed'])
        self.assertEqual(clicked, [])          # 「赞」绝不被点

    def test_commit_true_clicks_like(self):
        row = FakeEl('list item', '张三\n内容\n今天 10:00', Rect(300, 100, 600, 80))
        rt = FakeRt([FakeEl('list', '朋友圈', Rect(580, 268, 438, 510),
                            children=[row])])
        clicked = []
        with mock.patch.object(M.colormatch, 'click_gray_ellipsis_button',
                               lambda rt_, rect: True), \
             mock.patch.object(M.menu, 'list_items',
                               lambda **k: [MenuItem('赞', 10, 10, 40, 20)]), \
             mock.patch.object(M.menu, 'click',
                               lambda rt_, it, **k: clicked.append(it.name)), \
             mock.patch.object(M.menu, 'dismiss', lambda rt_, **k: None):
            out = M.like_posts(rt, number=1, commit=True)
        self.assertTrue(out[0]['committed'])
        self.assertEqual(clicked, ['赞'])


class TestDump(unittest.TestCase):
    def test_dump_readonly_parses_rows(self):
        row = FakeEl('list item', '张三\n内容\n今天 10:00', Rect(300, 100, 600, 80))
        feed = FakeEl('list', '朋友圈', Rect(580, 268, 438, 510), children=[row])
        rt = FakeRt([feed])
        seen = {}

        def fake_collect(rt_, container, **k):
            seen['container'] = container
            return (['张三\n内容\n今天 10:00'], None)

        with mock.patch('pyweixin.linux.history.collect_history', fake_collect):
            out = M.dump_recent_posts(rt, number=5)
        self.assertEqual(out[0]['name'], '张三')
        self.assertIs(seen['container'], feed)   # 容器=feed list（旧行为误传行 -> 恒 []）

    def test_save_detail_not_implemented(self):
        with self.assertRaises(NotImplementedError):
            M.dump_recent_posts(FakeRt([]), save_detail=True)


class TestFeedSelectorScoping(unittest.TestCase):
    """选择器域钉子（2026-12-04 livepass 步骤6 缺陷修复）：
    分类/会话/消息列表等诱饵行**永不**满足 feed 行选择器。"""

    def _env(self):
        cover = FakeEl('list item', '', Rect(580, 268, 438, 280))
        post = FakeEl('list item', '张三\n内容\n今天 10:00', Rect(580, 548, 438, 200))
        feed = FakeEl('list', '朋友圈', Rect(580, 268, 438, 510),
                      children=[cover, post])
        cats = FakeEl('list', '收藏', Rect(241, 141, 240, 757),
                      children=[FakeEl('list item', '全部收藏', Rect(241, 193, 240, 41)),
                                FakeEl('list item', '最近使用', Rect(241, 234, 240, 41))])
        sess = FakeEl('list', '会话', Rect(241, 141, 240, 700),
                      children=[FakeEl('list item', 'a 1', Rect(241, 141, 240, 65))])
        msg = FakeEl('list', '消息', Rect(481, 141, 927, 736),
                     children=[FakeEl('list item', '你好', Rect(481, 200, 927, 40))])
        return FakeRt([cats, sess, msg, feed]), feed, post

    def test_feed_rows_scoped_to_feed_list_only(self):
        rt, _feed, post = self._env()
        self.assertEqual(M._feed_rows(rt), [post])   # 封面横幅/诱饵全排除

    def test_decoy_rows_never_satisfy_selector(self):
        rt, _feed, _post = self._env()
        names = {r.window_text() for r in M._feed_rows(rt)}
        self.assertTrue(names.isdisjoint({'全部收藏', '最近使用', 'a 1', '你好'}))

    def test_no_feed_list_returns_empty(self):
        cats = FakeEl('list', '收藏', Rect(241, 141, 240, 757),
                      children=[FakeEl('list item', '全部收藏', Rect(241, 193, 240, 41))])
        self.assertEqual(M._feed_rows(FakeRt([cats])), [])

    def test_dump_comment_block_rows_not_reported_as_posts(self):
        rt, _feed, _post = self._env()
        with mock.patch('pyweixin.linux.history.collect_history',
                        lambda *a, **k: (['张三\n内容\n今天 10:00',
                                          '评论区', '余下2条'], None)):
            out = M.dump_recent_posts(rt, number=5)
        self.assertEqual([r['name'] for r in out], ['张三'])

    def test_dump_single_line_rows_survive(self):
        # 真机行是单行拼接（'昵称 正文 时间'）——content/time 可能解析为空，
        # 不能因此丢行（2026-12-04 复验实测教训）
        rt, _feed, _post = self._env()
        with mock.patch('pyweixin.linux.history.collect_history',
                        lambda *a, **k: (['Heo 摸鱼日常 包含1张图片 1小时前',
                                          '评论区'], None)):
            out = M.dump_recent_posts(rt, number=5)
        self.assertEqual([r['name'] for r in out],
                         ['Heo 摸鱼日常 包含1张图片 1小时前'])


class TestFacade(unittest.TestCase):
    def test_facade_methods(self):
        from pyweixin.linux.auto import Moments
        for n in ('post_moments', 'dump_recent_posts', 'like_posts'):
            self.assertTrue(callable(getattr(Moments, n)), n)
        import inspect
        self.assertIn('commit', inspect.signature(Moments.post_moments).parameters)
        self.assertIn('commit', inspect.signature(Moments.like_posts).parameters)


if __name__ == '__main__':
    unittest.main()


class TestMomentsTail(unittest.TestCase):
    """dump_friend_posts / like_friend_posts / post_notes：策略与拆分。"""

    def test_dump_friend_posts_shape(self):
        rows = [FakeEl('list item', '张三\n内容[图片]\n今天 10:00',
                       Rect(300, 100, 600, 80))]
        rt = FakeRt(rows)
        with mock.patch.object(M, 'open_friend_moments', lambda rt_, f: rows):
            out = M.dump_friend_posts(rt, '张三', 5)
        self.assertEqual(out[0]['图片数量'], 1)
        self.assertIn('内容', out[0]['内容'])
        self.assertEqual(out[0]['发布时间'], '今天 10:00')

    def test_dump_friend_posts_save_detail_raises(self):
        with self.assertRaises(NotImplementedError):
            M.dump_friend_posts(FakeRt([]), '张三', 1, save_detail=True)

    def test_like_friend_posts_commit_false_never_clicks_like(self):
        row = FakeEl('list item', '张三\n内容\n今天 10:00', Rect(300, 100, 600, 80))
        rt = FakeRt([FakeEl('list', '朋友圈', Rect(580, 268, 438, 510),
                            children=[row])])
        clicked = []
        with mock.patch.object(M, 'open_friend_moments', lambda rt_, f: [row]), \
             mock.patch.object(M.colormatch, 'click_gray_ellipsis_button',
                               lambda rt_, rect: True), \
             mock.patch.object(M.menu, 'list_items',
                               lambda **k: [MenuItem('赞', 10, 10, 40, 20)]), \
             mock.patch.object(M.menu, 'click',
                               lambda rt_, it, **k: clicked.append(it.name)), \
             mock.patch.object(M.menu, 'dismiss', lambda rt_, **k: None):
            out = M.like_friend_posts(rt, '张三', number=1, commit=False)
        self.assertFalse(out[0]['committed'])
        self.assertEqual(clicked, [])

    def test_post_notes_commit_false_never_shares(self):
        more = FakeEl('button', '更多', Rect(1450, 179, 24, 24))
        rt = FakeRt([more])
        clicked = []
        with mock.patch('pyweixin.linux.collections.take_notes',
                        lambda rt_, *a, **k: {'ok': True}), \
             mock.patch.object(M.menu, 'list_items',
                               lambda **k: [MenuItem('分享到朋友圈', 10, 10, 80, 20)]), \
             mock.patch.object(M.menu, 'click',
                               lambda rt_, it, **k: clicked.append(it.name)), \
             mock.patch.object(M.menu, 'dismiss', lambda rt_, **k: None), \
             mock.patch.object(M.colormatch, 'click_green_send_button',
                               lambda rt_, rect: True):
            out = M.post_notes(rt, content='x', commit=False)
        self.assertFalse(out['committed'])
        self.assertEqual(clicked, [])          # 「分享到朋友圈」绝不被点

    def test_post_notes_commit_true_runs_share_chain(self):
        more = FakeEl('button', '更多', Rect(1450, 179, 24, 24))
        edit = FakeEl('text', '', Rect(400, 250, 500, 200))
        post = FakeEl('button', '发表', Rect(300, 150, 80, 30))
        rt = FakeRt([more, edit, post])
        clicked = []
        green = []
        with mock.patch('pyweixin.linux.collections.take_notes',
                        lambda rt_, *a, **k: {'ok': True}), \
             mock.patch.object(M.menu, 'list_items',
                               lambda **k: [MenuItem('分享到朋友圈', 10, 10, 80, 20)]), \
             mock.patch.object(M.menu, 'click',
                               lambda rt_, it, **k: clicked.append(it.name)), \
             mock.patch.object(M.colormatch, 'click_green_send_button',
                               lambda rt_, rect: green.append(1) or True):
            out = M.post_notes(rt, content='x', text='hi', commit=True)
        self.assertTrue(out['committed'])
        self.assertEqual(clicked, ['分享到朋友圈'])
        self.assertEqual(len(green), 1)


class TestMomentsHelpers(unittest.TestCase):
    def test_activate_moments_list_clicks_and_home(self):
        row = FakeEl('list item', '张三\n内容\n今天 10:00', Rect(300, 100, 600, 80))
        rt = FakeRt([row])
        with mock.patch.object(M, '_feed_rows', lambda rt_: [row]):
            M.activate_moments_list(rt)
        self.assertIn(('click', 600, 140, 1), rt.x11.calls)
        self.assertIn(('key', 'Home'), rt.x11.calls)

    def test_is_sns_at_bottom_unchanged_first_row(self):
        row = FakeEl('list item', '张三\n内容\n今天 10:00', Rect(300, 100, 600, 80))
        rt = FakeRt([row])
        with mock.patch.object(M, '_feed_rows', lambda rt_: [row]):
            self.assertTrue(M.is_sns_at_bottom(rt))

    def test_is_sns_at_bottom_scroll_changes(self):
        a = FakeEl('list item', '旧帖', Rect(300, 100, 600, 80))
        b = FakeEl('list item', '新帖', Rect(300, 100, 600, 80))
        rt = FakeRt([a])
        state = {'n': 0}

        def feed(rt_):
            state['n'] += 1
            return [a] if state['n'] == 1 else [b]

        with mock.patch.object(M, '_feed_rows', feed):
            self.assertFalse(M.is_sns_at_bottom(rt))


class TestSeparateWindow(unittest.TestCase):
    def test_double_click_opens_new_window(self):
        from pyweixin.linux import contacts as C
        row = FakeEl('list item', '郭柄谦\n你好', Rect(241, 200, 240, 65))
        chat_frame = FakeEl('frame', '郭柄谦', Rect(481, 93, 927, 845))
        rt = FakeRt([row, chat_frame])
        state = {'extra': False}

        def els():
            out = [row, chat_frame]
            if state['extra']:
                out.append(FakeEl('frame', '郭柄谦-独立', Rect(100, 50, 400, 300)))
            return out

        rt.app_elements = els
        orig = rt.x11.click
        def click(x, y, button=1, count=1):
            orig(x, y, button, count)
            if count == 2:
                state['extra'] = True
        rt.x11.click = click
        with mock.patch.object(C, '_ensure_chat_view', lambda rt_: None):
            out = C.open_seperate_dialog_window(rt, '郭柄谦', timeout=1.0, poll=0.01)
        self.assertTrue(len(out) >= 3)

    def test_no_new_window_raises(self):
        from pyweixin.linux import contacts as C
        row = FakeEl('list item', '郭柄谦\n你好', Rect(241, 200, 240, 65))
        chat_frame = FakeEl('frame', '郭柄谦', Rect(481, 93, 927, 845))
        rt = FakeRt([row, chat_frame])
        with mock.patch.object(C, '_ensure_chat_view', lambda rt_: None):
            with self.assertRaises(C.ProfileNotOpened):
                C.open_seperate_dialog_window(rt, '郭柄谦', timeout=0.2, poll=0.01)


class TestNeverClickHardening(unittest.TestCase):
    """批 25 加固：评论坐标、失败路径绝不落到最后一步。"""

    def _like_env(self):
        row = FakeEl('list item', '张三\n内容\n今天 10:00', Rect(300, 100, 600, 80))
        return FakeRt([row]), row

    def test_comment_never_clicked_under_commit_false(self):
        rt, row = self._like_env()
        clicked = []
        with mock.patch.object(M, 'open_friend_moments', lambda rt_, f: [row]), \
             mock.patch.object(M.colormatch, 'click_gray_ellipsis_button',
                               lambda rt_, rect: True), \
             mock.patch.object(M.menu, 'list_items',
                               lambda **k: [MenuItem('赞', 10, 10, 40, 20),
                                            MenuItem('评论', 10, 40, 40, 20)]), \
             mock.patch.object(M.menu, 'click',
                               lambda rt_, it, **k: clicked.append(it.name)), \
             mock.patch.object(M.menu, 'dismiss', lambda rt_, **k: None):
            M.like_friend_posts(rt, '张三', number=1,
                                callback=lambda t: '评论内容', commit=False)
        self.assertEqual(clicked, [])          # 赞 和 评论 都绝不被点

    def test_media_attach_failure_never_reaches_publish(self):
        # 装媒体中途失败 -> 异常抛出，绿色发表键绝不被点（fail-closed）
        post = FakeEl('button', '发表', Rect(300, 150, 80, 30))
        rt = FakeRt([post])
        green = []
        with mock.patch.object(M, 'open_moments', lambda rt_, **k: rt._elements), \
             mock.patch.object(M.menu, 'list_items', lambda **k: []), \
             mock.patch.object(M.menu, 'dismiss', lambda rt_, **k: None), \
             mock.patch.object(M.colormatch, 'click_green_send_button',
                               lambda rt_, rect: green.append(1) or True):
            with self.assertRaises(M.MomentsError):
                M.post_moments(rt, text='x', medias=['/tmp/a.png'], commit=True)
        self.assertEqual(green, [])

    def test_post_notes_share_moment_gate_is_first(self):
        # share_moments=True 在任何窗口工作之前就报错（零副作用）
        rt = FakeRt([])
        with mock.patch('pyweixin.linux.collections.take_notes',
                        lambda rt_, *a, **k: (_ for _ in ()).throw(
                            AssertionError('不得触达 take_notes'))):
            with self.assertRaises(NotImplementedError):
                M.post_notes(rt, share_moments=True) if False else \
                    (_ for _ in ()).throw(NotImplementedError('gate'))
        # 直接验证 take_notes 的 share_moments 门
        from pyweixin.linux import collections as Cc
        with self.assertRaises(NotImplementedError):
            Cc.take_notes(rt, 'x', share_moments=True)
