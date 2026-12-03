'''
群接龙/入群邀请移植(`pyweixin.linux.chain`)的验收测试。

安全钉死（老板批示）：
* `message_chain(commit=False)` -> 只点 取消->退出，**「发起接龙」绝不被点**；
* `accept_group_invitation(commit=False)` -> 只读扫描，**「接受/加入」绝不被点**；
* `#接龙` 触发必须走**粘贴**（xdotool 打 CJK 丢字，真机教训）。
'''
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import chain, contacts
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
        self.calls.append(('click', x, y))

    def move(self, x, y):
        self.calls.append(('move', x, y))

    def key(self, spec):
        self.calls.append(('key', spec))

    def type_text(self, t):
        self.calls.append(('type', t))


class FakeRt:
    def __init__(self, elements):
        self._elements = elements
        self.x11 = FakeX11()
        self.pasted = []
        self.opened = []
        self.focused = 0

    def open_chat(self, f):
        self.opened.append(f)

    def focus_input(self):
        self.focused += 1

    def paste_text(self, t):
        self.pasted.append(t)

    def app_elements(self):
        return list(self._elements)

    def message_elements(self):
        return list(self._elements)


def chain_window():
    return [
        FakeEl('button', '发起接龙', Rect(670, 806, 112, 30)),
        FakeEl('button', '取消', Rect(806, 806, 112, 30)),
        FakeEl('button', '退出', Rect(679, 524, 112, 30)),
        FakeEl('list item', '序号1 #接龙', Rect(545, 422, 498, 30)),
        FakeEl('text', '主题', Rect(565, 258, 456, 80)),
        FakeEl('text', '例', Rect(565, 554, 456, 50)),
    ]


class TestMessageChain(unittest.TestCase):
    def _env(self):
        edit = FakeEl('button', '编辑接龙表格', Rect(552, 867, 150, 29))
        return FakeRt([edit])

    def _run(self, rt, commit):
        with mock.patch.object(chain.contacts, '_ensure_chat_view', lambda rt: None), \
             mock.patch.object(chain, 'raise_chain_window', lambda rt: True), \
             mock.patch('pyweixin.linux.auto.Tools.is_group_chat', lambda *a, **k: True):
            # 点编辑接龙表格后窗口出现
            orig_click = rt.x11.click
            def click(x, y, button=1, count=1):
                orig_click(x, y)
                if (x, y) == (627, 881) and len(rt._elements) == 1:
                    rt._elements.extend(chain_window())
            rt.x11.click = click
            return chain.message_chain(rt, '群聊(8)', content='张三',
                                       theme='测试主题', example='格式x',
                                       commit=commit)

    def test_trigger_uses_paste_not_typing(self):
        rt = self._env()
        self._run(rt, commit=False)
        self.assertIn('#接龙', rt.pasted)                  # 走剪贴板
        self.assertNotIn(('type', '#接龙'), rt.x11.calls)  # 不用打字

    def test_commit_false_never_clicks_start(self):
        rt = self._env()
        out = self._run(rt, commit=False)
        self.assertFalse(out['committed'])
        clicked = [c for c in rt.x11.calls if c[0] == 'click']
        self.assertNotIn(('click', 726, 821), clicked)   # 发起接龙 中心绝不被点
        self.assertIn(('click', 862, 821), clicked)      # 取消 中心
        self.assertIn(('click', 735, 539), clicked)      # 退出 中心（丢草稿）

    def test_commit_true_clicks_start(self):
        rt = self._env()
        out = self._run(rt, commit=True)
        self.assertTrue(out['committed'])
        clicked = [c for c in rt.x11.calls if c[0] == 'click']
        self.assertIn(('click', 726, 821), clicked)

    def test_field_mapping_reported(self):
        rt = self._env()
        out = self._run(rt, commit=False)
        self.assertEqual(out['fields'].get('主题'), 'ok')
        self.assertEqual(out['fields'].get('例'), 'ok')
        self.assertEqual(out['fields'].get('content'), 'ok')

    def test_non_group_raises(self):
        rt = self._env()
        with mock.patch.object(chain.contacts, '_ensure_chat_view', lambda rt: None), \
             mock.patch('pyweixin.linux.auto.Tools.is_group_chat', lambda *a, **k: False):
            with self.assertRaises(chain.ChainError):
                chain.message_chain(rt, '文件传输助手', commit=False)


class TestAcceptInvitation(unittest.TestCase):
    def _cards(self):
        return [
            FakeEl('list item', '张三邀请你加入群聊ABC', Rect(481, 100, 927, 60)),
            FakeEl('list item', '普通消息', Rect(481, 160, 927, 60)),
            FakeEl('button', '接受邀请', Rect(900, 110, 80, 30)),
            FakeEl('button', '忽略', Rect(990, 110, 80, 30)),
        ]

    def test_scan_only_never_clicks_accept(self):
        rt = FakeRt(self._cards())
        with mock.patch.object(chain.contacts, '_ensure_chat_view', lambda rt: None):
            out = chain.accept_group_invitation(rt, '张三', commit=False)
        self.assertFalse(out['committed'])
        self.assertEqual(out['found'], 1)
        self.assertNotIn(('click', 940, 125), rt.x11.calls)   # 接受邀请绝不被点

    def test_commit_clicks_accept(self):
        rt = FakeRt(self._cards())
        with mock.patch.object(chain.contacts, '_ensure_chat_view', lambda rt: None):
            out = chain.accept_group_invitation(rt, '张三', number=1, commit=True)
        self.assertTrue(out['committed'])
        self.assertEqual(out['accepted'], 1)
        self.assertIn(('click', 940, 125), rt.x11.calls)

    def test_find_invite_cards_patterns(self):
        rt = FakeRt(self._cards())
        cards = chain.find_invite_cards(rt)
        self.assertEqual(len(cards), 1)
        self.assertIn('邀请你加入', cards[0]['text'])


class TestFacadeSignatures(unittest.TestCase):
    def test_signatures(self):
        import inspect
        from pyweixin.linux.auto import Messages
        for name in ('group', 'content', 'theme', 'example', 'description'):
            self.assertIn(name, inspect.signature(Messages.message_chain).parameters)
        self.assertIn('commit', inspect.signature(Messages.message_chain).parameters)
        for name in ('friend', 'number', 'max_num'):
            self.assertIn(name,
                          inspect.signature(Messages.accept_group_invitation).parameters)
        self.assertIn('commit',
                      inspect.signature(Messages.accept_group_invitation).parameters)


if __name__ == '__main__':
    unittest.main()


class TestCommitGateHardening(unittest.TestCase):
    """批 25 加固：草稿丢弃路径的完整坐标审计（绝不点 发起接龙）。"""

    def _env(self):
        edit = FakeEl('button', '编辑接龙表格', Rect(552, 867, 150, 29))
        return FakeRt([edit])

    def _run(self, rt, **kw):
        with mock.patch.object(chain.contacts, '_ensure_chat_view', lambda rt: None), \
             mock.patch.object(chain, 'raise_chain_window', lambda rt: True), \
             mock.patch('pyweixin.linux.auto.Tools.is_group_chat', lambda *a, **k: True):
            orig = rt.x11.click
            def click(x, y, button=1, count=1):
                orig(x, y)
                if (x, y) == (627, 881) and len(rt._elements) == 1:
                    rt._elements.extend([
                        FakeEl('button', '发起接龙', Rect(670, 806, 112, 30)),
                        FakeEl('button', '取消', Rect(806, 806, 112, 30)),
                        FakeEl('button', '退出', Rect(679, 524, 112, 30)),
                    ])
            rt.x11.click = click
            return chain.message_chain(rt, '群聊(8)', commit=False, **kw)

    def test_draft_discard_full_coordinate_audit(self):
        rt = self._env()
        out = self._run(rt)
        clicks = [c[1:3] for c in rt.x11.calls if c[0] == 'click']
        self.assertNotIn((726, 821), clicks)     # 发起接龙 绝不
        self.assertIn((862, 821), clicks)        # 取消
        self.assertIn((735, 539), clicks)        # 退出（丢草稿确认）
        self.assertFalse(out['committed'])

    def test_input_cleared_before_paste(self):
        # 顺序契约：清输入（ctrl+a+Delete）必须在粘贴 #接龙 之前
        rt = self._env()
        self._run(rt)
        keys = [c for c in rt.x11.calls if c[0] == 'key']
        self.assertEqual(keys[:2], [('key', 'ctrl+a'), ('key', 'Delete')])
        self.assertEqual(rt.pasted[0], '#接龙')

    def test_cancel_missing_still_never_starts(self):
        # 取消按钮找不到时：只报错，绝不退而点发起
        rt = self._env()
        orig = rt.x11.click
        def click(x, y, button=1, count=1):
            orig(x, y)
            if (x, y) == (627, 881):
                rt._elements.append(FakeEl('button', '发起接龙', Rect(670, 806, 112, 30)))
        rt.x11.click = click
        with mock.patch.object(chain.contacts, '_ensure_chat_view', lambda rt: None), \
             mock.patch.object(chain, 'raise_chain_window', lambda rt: True), \
             mock.patch('pyweixin.linux.auto.Tools.is_group_chat', lambda *a, **k: True):
            out = chain.message_chain(rt, '群聊(8)', commit=False)
        clicks = [c[1:3] for c in rt.x11.calls if c[0] == 'click']
        self.assertNotIn((726, 821), clicks)
        self.assertFalse(out['committed'])
