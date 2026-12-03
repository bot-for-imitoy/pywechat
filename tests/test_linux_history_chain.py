'''
聊天记录窗口链的 Linux 移植(`pyweixin.linux.history`)验收测试。

覆盖：`open_chat_history`（按钮 hover+点、frame 语义发现、分区映射与
「群成员」不支持）/ `history_list`（跳过 0x0 残影）/ `traverse_chatHistoryList`
（返回 (文本, None, 类型) 三元组、条数上限）/ `activate_chatHistoryList` /
`select_chatHistoryList`。全部用假元素，不依赖 DISPLAY / AT-SPI。
'''
import sys
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import history
from pyweixin.linux.history import (HistoryWindowNotFound, activate_chatHistoryList,
                                    find_history_frame, history_list,
                                    open_chat_history, select_chatHistoryList,
                                    traverse_chatHistoryList)
from pyweixin.platform.base import Rect


class FakeEl:
    def __init__(self, role, name, rect=None, visible=True, children=None,
                 selected=False):
        self.role = role
        self._name = name
        self._rect = rect or Rect(0, 0, 0, 0)
        self._visible = visible
        self._children = list(children or [])
        self._selected = selected
        self.clicks = 0

    def window_text(self):
        return self._name

    def rectangle(self):
        return self._rect

    def is_visible(self):
        return self._visible

    def is_selected(self):
        return self._selected

    def children(self, **kw):
        return list(self._children)

    def descendants(self, **kw):
        out = []
        for c in self._children:
            out.append(c)
            out.extend(c.descendants(**kw))
        return out

    def click_input(self, coords=None):
        self.clicks += 1


class FakeX11:
    def __init__(self):
        self.calls = []
        self.on_click = None

    def move(self, x, y):
        self.calls.append(('move', x, y))

    def click(self, x, y, button=1, count=1):
        self.calls.append(('click', x, y))
        if self.on_click:
            self.on_click()

    def key(self, spec):
        self.calls.append(('key', spec))

    def scroll(self, x, y, clicks):
        self.calls.append(('scroll', x, y, clicks))


class FakeRt:
    def __init__(self, elements):
        self._elements = elements
        self.x11 = FakeX11()
        self.opened = []

    def open_chat(self, friend):
        self.opened.append(friend)

    def app_elements(self):
        # 与真实实现一致：返回全树扁平可见元素
        out = []

        def flat(e):
            out.append(e)
            for c in e.children():
                flat(c)
        for e in self._elements:
            flat(e)
        return out


def make_history_frame(items=None, with_tabs=True, empty_lists=True):
    tabs = FakeEl('page tab list', '消息类型', Rect(544, 244, 488, 25),
                  children=[FakeEl('page tab', t, Rect(544, 244, 36, 25))
                            for t in ('文件', '图片与视频', '链接', '音乐',
                                      '小程序', '视频号', '日期')])
    lst = FakeEl('list', '聊天记录', Rect(520, 278, 560, 580),
                 children=list(items or []))
    kids = ([tabs] if with_tabs else []) + \
           ([FakeEl('list', '聊天记录', Rect(0, 0, 0, 0), children=[]),
             FakeEl('list', '聊天记录', Rect(0, 0, 0, 0), children=[])]
            if empty_lists else []) + [lst]
    frame = FakeEl('frame', '与"文件传输助手"的聊天记录', Rect(519, 139, 560, 720),
                   children=kids)
    return frame, lst


class TestFindHistoryFrame(unittest.TestCase):
    def test_match_by_title_and_friend(self):
        frame, _ = make_history_frame()
        rt = FakeRt([frame])
        self.assertIs(find_history_frame(rt, '文件传输助手'), frame)
        self.assertIsNone(find_history_frame(rt, '别人'))

    def test_ignores_main_window(self):
        main = FakeEl('frame', '微信', Rect(180, 60, 1229, 879))
        rt = FakeRt([main])
        self.assertIsNone(find_history_frame(rt))


class TestOpenChatHistory(unittest.TestCase):
    def _env(self):
        btn = FakeEl('button', '聊天记录', Rect(1342, 102, 26, 28))
        main = FakeEl('frame', '微信', Rect(180, 60, 1229, 879), children=[btn])
        frame, lst = make_history_frame()
        rt = FakeRt([main])                    # 窗口初始不存在
        rt.x11.on_click = lambda: rt._elements.append(frame)   # 点按钮后才出现
        return rt, btn, frame

    def test_opens_via_semantic_button(self):
        rt, btn, frame = self._env()
        got = open_chat_history(rt, '文件传输助手', timeout=1.0, poll=0.01)
        self.assertIs(got, frame)
        self.assertEqual(rt.opened, ['文件传输助手'])
        # hover 后点击按钮中心
        self.assertIn(('move', 1355, 116), rt.x11.calls)
        self.assertIn(('click', 1355, 116), rt.x11.calls)

    def test_idempotent_when_window_already_open(self):
        rt, btn, frame = self._env()
        open_chat_history(rt, '文件传输助手', timeout=1.0, poll=0.01)
        opened_after_first = list(rt.opened)
        got = open_chat_history(rt, '文件传输助手', timeout=1.0, poll=0.01)
        self.assertIs(got, frame)
        # 第二次不再开会话、不再点按钮（幂等）
        self.assertEqual(rt.opened, opened_after_first)

    def test_tab_alias_music(self):
        rt, btn, frame = self._env()
        open_chat_history(rt, '文件传输助手', tab='音乐与音频', timeout=1.0,
                          poll=0.01)
        # 点了「音乐」page tab 的中心
        self.assertIn(('click', 562, 256), rt.x11.calls)

    def test_group_members_tab_unsupported(self):
        rt, btn, frame = self._env()
        with self.assertRaises(ValueError):
            open_chat_history(rt, 'A', tab='群成员', timeout=1.0)

    def test_missing_button_raises(self):
        rt = FakeRt([FakeEl('frame', '微信', Rect(180, 60, 1229, 879))])
        with self.assertRaises(HistoryWindowNotFound):
            open_chat_history(rt, 'A', timeout=0.05, poll=0.01)

    def test_window_timeout_raises(self):
        btn = FakeEl('button', '聊天记录', Rect(1342, 102, 26, 28))
        rt = FakeRt([FakeEl('frame', '微信', Rect(180, 60, 1229, 879),
                            children=[btn])])
        with self.assertRaises(HistoryWindowNotFound):
            open_chat_history(rt, 'A', timeout=0.1, poll=0.01)


class TestHistoryList(unittest.TestCase):
    def test_skips_zero_rect_and_empty_ghosts(self):
        frame, lst = make_history_frame(items=[
            FakeEl('list item', '文件|x 2026', Rect(520, 288, 560, 138))])
        self.assertIs(history_list(FakeRt([]), frame), lst)

    def test_none_when_no_populated_list(self):
        frame = FakeEl('frame', '与"A"的聊天记录', Rect(1, 1, 10, 10), children=[
            FakeEl('list', '聊天记录', Rect(0, 0, 0, 0), children=[])])
        self.assertIsNone(history_list(FakeRt([]), frame))


class TestTraverse(unittest.TestCase):
    def test_returns_text_none_kind_tuples(self):
        items = [FakeEl('list item', '文件|x.txt 2026年12月1日', Rect(520, 288, 560, 138)),
                 FakeEl('list item', '图片 2026年12月1日 19:02', Rect(520, 426, 560, 211))]
        frame, lst = make_history_frame(items=items)
        rt = FakeRt([frame])
        out = traverse_chatHistoryList(rt, frame, 10)
        self.assertEqual(len(out), 2)
        for text, sender, kind in out:
            self.assertIsNone(sender)          # 发送者拿不到就是 None
            self.assertIsInstance(kind, str)
        self.assertEqual(out[1][0], '图片 2026年12月1日 19:02')

    def test_media_tab_grid_fallback(self):
        # 真机:图片与视频分区是缩略图网格,没有 list '聊天记录' 容器
        frame = FakeEl('frame', '与"文件传输助手"的聊天记录', Rect(519, 139, 560, 720),
                       children=[
                           FakeEl('list', '聊天记录', Rect(0, 0, 0, 0), children=[]),
                           FakeEl('list item', '图片', Rect(554, 326, 120, 120)),
                           FakeEl('list item', '图片', Rect(678, 326, 120, 120)),
                           FakeEl('list item', '图片', Rect(0, 0, 0, 0)),  # 残影
                       ])
        out = traverse_chatHistoryList(FakeRt([frame]), frame, 10)
        self.assertEqual([o[0] for o in out], ['图片', '图片'])
        sel = select_chatHistoryList(FakeRt([frame]), frame)
        self.assertIsNotNone(sel)

    def test_number_caps_rows(self):
        items = [FakeEl('list item', f'消息{i}', Rect(520, 288 + i, 560, 30))
                 for i in range(5)]
        frame, lst = make_history_frame(items=items)
        out = traverse_chatHistoryList(FakeRt([frame]), frame, 2)
        self.assertEqual(len(out), 2)

    def test_accepts_friend_string(self):
        items = [FakeEl('list item', 'hi', Rect(520, 288, 560, 30))]
        frame, _ = make_history_frame(items=items)
        out = traverse_chatHistoryList(FakeRt([frame]), '文件传输助手', 5)
        self.assertEqual(len(out), 1)

    def test_missing_window_raises(self):
        with self.assertRaises(HistoryWindowNotFound):
            traverse_chatHistoryList(FakeRt([]), '无人', 5)


class TestActivateAndSelect(unittest.TestCase):
    def test_activate_clicks_center_and_home_twice(self):
        rt = FakeRt([])
        lst = FakeEl('list', '聊天记录', Rect(520, 278, 560, 580))
        activate_chatHistoryList(rt, lst)
        self.assertEqual(rt.x11.calls[0], ('click', 800, 568))
        self.assertEqual([c for c in rt.x11.calls if c[0] == 'key'],
                         [('key', 'Home'), ('key', 'Home')])

    def test_select_returns_latest_item(self):
        # 真机:is_selected 恒 False -> 「选中最新」的可用语义 = End 后的末项
        sel = FakeEl('list item', '最新', Rect(520, 843, 560, 138))
        items = [FakeEl('list item', '旧', Rect(520, 288, 560, 138)), sel]
        frame, lst = make_history_frame(items=items)
        rt = FakeRt([frame])
        got = select_chatHistoryList(rt, frame)
        self.assertIs(got, sel)
        self.assertIn(('key', 'End'), rt.x11.calls)

    def test_select_none_when_no_rows(self):
        frame, lst = make_history_frame(items=[])
        self.assertIsNone(select_chatHistoryList(FakeRt([frame]), frame))


class TestFacadeWiring(unittest.TestCase):
    def test_facades_exist_with_windows_signatures(self):
        import inspect
        from pyweixin.linux.auto import Navigator, Tools, utils
        self.assertTrue(callable(Navigator.open_chat_history))
        self.assertTrue(callable(Tools.activate_chatHistoryList))
        self.assertTrue(callable(Tools.select_chatHistoryList))
        self.assertTrue(callable(utils.traverse_chatHistoryList))
        self.assertIn('TabItem',
                      inspect.signature(Navigator.open_chat_history).parameters)
        self.assertIn('number',
                      inspect.signature(utils.traverse_chatHistoryList).parameters)


if __name__ == '__main__':
    unittest.main()


class TestChatSearch(unittest.TestCase):
    def test_open_chat_search_clicks_find_content_and_window(self):
        from pyweixin.linux import history as H
        btn = FakeEl('button', '查找聊天内容', Rect(1172, 247, 210, 30))
        win = FakeEl('frame', '与"A"的聊天记录', Rect(519, 139, 560, 720))
        rt = FakeRt([btn])
        state = {'opened': False}

        def els():
            return [btn, win] if state['opened'] else [btn]

        rt.app_elements = els
        orig = rt.x11.click
        def click(x, y, button=1, count=1):
            orig(x, y)
            if (x, y) == (1277, 262):
                state['opened'] = True
        rt.x11.click = click
        with mock.patch('pyweixin.linux.panels.open_chat_info', lambda rt_: None), \
             mock.patch.object(H, '_ensure_chat_view_open', lambda rt_, f: None):
            out = H.open_chat_search(rt, 'A', timeout=1.0, poll=0.01)
        self.assertIn(('click', 1277, 262), rt.x11.calls)
        self.assertTrue(any((e.window_text() or '') == '与"A"的聊天记录'
                            for e in out))

    def test_keyword_pasted_without_enter(self):
        from pyweixin.linux import history as H
        btn = FakeEl('button', '查找聊天内容', Rect(1172, 247, 210, 30))
        win = FakeEl('frame', '搜索', Rect(519, 139, 560, 720))
        search = FakeEl('text', '搜索', Rect(560, 160, 300, 26))
        rt = FakeRt([btn])
        state = {'opened': False}

        def els():
            return [btn, win, search] if state['opened'] else [btn]

        rt.app_elements = els
        rt.pasted = []
        rt.paste_text = lambda t: rt.pasted.append(t)
        orig = rt.x11.click
        def click(x, y, button=1, count=1):
            orig(x, y)
            state['opened'] = True
        rt.x11.click = click
        with mock.patch('pyweixin.linux.panels.open_chat_info', lambda rt_: None), \
             mock.patch.object(H, '_ensure_chat_view_open', lambda rt_, f: None):
            H.open_chat_search(rt, 'A', keyword='你好', timeout=1.0, poll=0.01)
        self.assertEqual(rt.pasted, ['你好'])
        self.assertNotIn(('key', 'Return'), rt.x11.calls)   # 绝不回车

    def test_missing_button_raises(self):
        from pyweixin.linux import history as H
        rt = FakeRt([FakeEl('label', '别的', Rect(1, 1, 10, 10))])
        with mock.patch('pyweixin.linux.panels.open_chat_info', lambda rt_: None), \
             mock.patch.object(H, '_ensure_chat_view_open', lambda rt_, f: None):
            with self.assertRaises(H.HistoryWindowNotFound):
                H.open_chat_search(rt, 'A', timeout=0.2, poll=0.01)
