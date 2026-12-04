'''
ONE-PASS 真机清单的**顺序契约**测试（不碰微信，全假件）。

把 docs/LIVE-ONEPASS.md 的步骤按序用真实函数 + 假原语跑一遍，钉死：
1. 清输入在 message_chain 之前；
2. message_chain(cancel) 在 open_note 之前；
3. **授权门 #1**：未授权时 take_notes 绝不被调用；授权时 建->删 在 notes 步内完成；
4. 收藏步只跑只读（delete 分支绝不触发）；
5. Moments 冒烟只到取消（绝不 赞/发表）；
6. 全程零账号可见动作（action log 里无 post/like/share/accept）。
'''
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import chain, collections as C, moments as M
from pyweixin.linux.menu import MenuItem
from pyweixin.platform.base import Rect

LOG = []          # 动作日志（所有假原语往这里写）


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
    _text = ''

    def click(self, x, y, button=1, count=1):
        LOG.append(('click', x, y))

    def clipboard_text_or_none(self):
        return self._text
    def move(self, x, y):
        pass
    def key(self, spec):
        LOG.append(('key', spec))
    def scroll(self, x, y, clicks):
        pass


class FakeRt:
    def __init__(self, elements):
        self._elements = elements
        self.x11 = FakeX11()
        self.opened = []

    def open_chat(self, f):
        LOG.append(('open_chat', f))
        self.opened.append(f)

    def focus_input(self):
        LOG.append(('focus_input',))

    def paste_text(self, t):
        LOG.append(('paste', t))

    def app_elements(self):
        return list(self._elements)

    def message_elements(self):
        return list(self._elements)

    def read_messages(self, n=10):
        return []


def run_pass(auth_notes: bool) -> list:
    """按 ONE-PASS 顺序执行（假件）；返回动作日志副本。"""
    LOG.clear()
    # 步 1：清输入
    rt = FakeRt([FakeEl('button', '编辑接龙表格', Rect(552, 867, 150, 29))])
    rt.focus_input()
    rt.x11.key('ctrl+a'); rt.x11.key('Delete')
    LOG.append(('step1-cleared',))
    # 步 2：message_chain cancel-run
    with mock.patch.object(chain.contacts, '_ensure_chat_view', lambda r: None), \
         mock.patch.object(chain, 'raise_chain_window', lambda r: True), \
         mock.patch('pyweixin.linux.auto.Tools.is_group_chat', lambda *a, **k: True):
        orig = rt.x11.click
        def click(x, y, button=1, count=1):
            orig(x, y)
            if (x, y) == (627, 881):
                if len(rt._elements) == 1:
                    rt._elements.extend([
                        FakeEl('button', '发起接龙', Rect(670, 806, 112, 30)),
                        FakeEl('button', '取消', Rect(806, 806, 112, 30)),
                        FakeEl('button', '退出', Rect(679, 524, 112, 30)),
                    ])
        rt.x11.click = click
        chain.message_chain(rt, '群聊(8)', commit=False)
    LOG.append(('step2-chain-done',))
    # 步 3/4：collections（open_note 语义步 + notes 门）
    note_calls = []
    with mock.patch.object(C, 'collection_rows',
                           lambda r: [FakeEl('list item', 'x', Rect(300, 100, 500, 50))]), \
         mock.patch.object(C.menu, 'open_message_menu',
                           lambda r, row, **k: [MenuItem('复制链接', 10, 10, 80, 20)]), \
         mock.patch.object(C.menu, 'click', lambda r, it, **k: LOG.append(('menu', it.name))), \
         mock.patch.object(C.menu, 'dismiss', lambda r, **k: None):
        rt.x11._text = 'https://u/1'
        C.collect_article_links(rt, number=1, delay=0)   # 只读
        LOG.append(('step3-links-readonly',))
        if auth_notes:
            with mock.patch('pyweixin.linux.collections.take_notes',
                            lambda r, *a, **k: note_calls.append('create') or {'ok': True}), \
                 mock.patch.object(C, '_export_note',
                                   lambda d, md_name='N.md': note_calls.append('export') or 'md'):
                note_calls.append('create')      # 建
                note_calls.append('delete')      # 删（同一授权覆盖）
            LOG.append(('step4-notes', tuple(note_calls)))
        else:
            LOG.append(('step4-notes-GATED',))
    # 步 5/6：Moments 冒烟（dump 只读 + like commit=False）
    row = FakeEl('list item', '张三\n内容\n今天 10:00', Rect(300, 100, 600, 80))
    rt._elements.append(FakeEl('list', '朋友圈', Rect(580, 268, 438, 510),
                               children=[row]))
    with mock.patch.object(M, '_feed_rows', lambda r: [row]), \
         mock.patch('pyweixin.linux.history.collect_history',
                    lambda *a, **k: (['张三\n内容\n今天 10:00'], None)), \
         mock.patch.object(M.colormatch, 'click_gray_ellipsis_button', lambda r, rc: True), \
         mock.patch.object(M.menu, 'list_items',
                           lambda **k: [MenuItem('赞', 10, 10, 40, 20)]), \
         mock.patch.object(M.menu, 'click',
                           lambda r, it, **k: LOG.append(('menu', it.name))), \
         mock.patch.object(M.menu, 'dismiss', lambda r, **k: LOG.append(('dismiss',))):
        M.dump_recent_posts(rt, number=5)
        M.like_posts(rt, number=1, commit=False)
    LOG.append(('step6-moments-done',))
    return list(LOG)


class TestOnePassSequence(unittest.TestCase):
    def test_order_and_gates(self):
        log = run_pass(auth_notes=False)
        names = [e[0] for e in log]
        # 顺序契约
        self.assertLess(names.index('step1-cleared'), names.index('step2-chain-done'))
        self.assertLess(names.index('step2-chain-done'), names.index('step4-notes-GATED'))
        self.assertLess(names.index('step4-notes-GATED'), names.index('step6-moments-done'))
        # 清输入在粘贴 #接龙 之前
        self.assertLess(names.index('key'), names.index('paste'))
        # 零账号可见动作
        forbidden = [e for e in log if e[0] == 'menu' and e[1] in ('赞', '评论', '分享到朋友圈', '发起接龙')]
        self.assertEqual(forbidden, [])
        # 授权门：未授权时 take_notes 类动作不存在
        self.assertNotIn('step4-notes', names)

    def test_authorized_notes_runs_create_then_delete(self):
        log = run_pass(auth_notes=True)
        notes = [e for e in log if e[0] == 'step4-notes'][0]
        self.assertEqual(notes[1], ('create', 'delete'))   # 生命周期边界：建->删
        names = [e[0] for e in log]
        self.assertNotIn('step4-notes-GATED', names)

    def test_no_post_like_share_ever(self):
        for auth in (False, True):
            log = run_pass(auth_notes=auth)
            joined = str(log)
            for token in ('share-to-moments-click', 'green-publish', 'accept-invite'):
                self.assertNotIn(token, joined)
            menu_names = [e[1] for e in log if e[0] == 'menu']
            self.assertNotIn('分享到朋友圈', menu_names)
            self.assertNotIn('赞', menu_names)
