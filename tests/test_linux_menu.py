'''菜单层测试：只测定位/白名单/无副作用，不连 UI。'''
import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
from unittest import mock

from pyweixin.linux import menu


class FakeX11:
    def __init__(self):
        self.clicks = []
        self.shots = []
    def click(self, x, y, button=1, count=1, move=True):
        self.clicks.append((x, y, button))
    def screenshot(self, path, region=None):
        self.shots.append(path); return path


class FakeRT:
    def __init__(self):
        self.x11 = FakeX11()
        self.keys = []
    def key(self, spec):
        self.keys.append(spec)
    def app_elements(self):
        return []


def items():
    return [menu.MenuItem('复制', 1319, 197, 152, 33),
            menu.MenuItem('引用', 1319, 472, 152, 33),
            menu.MenuItem('删除', 1319, 514, 152, 33),
            menu.MenuItem('引用', 10, 20, 100, 30)]


class TestMenu(unittest.TestCase):
    def test_find_unique(self):
        hit = menu.find(items(), '复制')
        self.assertEqual(hit.center, (1319 + 76, 197 + 16))

    def test_find_ambiguous(self):
        with self.assertRaises(menu.MenuItemAmbiguous):
            menu.find(items(), '引用')          # 两个同名

    def test_find_missing(self):
        with self.assertRaises(menu.MenuItemAmbiguous):
            menu.find(items(), '置顶')

    def test_click_blocks_dangerous(self):
        rt = FakeRT()
        with self.assertRaises(menu.MenuItemBlocked):
            menu.click(rt, menu.MenuItem('删除', 1, 2, 3, 4))
        self.assertEqual(rt.x11.clicks, [])

    def test_click_allows_safe(self):
        rt = FakeRT()
        res = menu.click(rt, menu.MenuItem('复制', 100, 200, 40, 20),
                         evidence='x.png')
        self.assertEqual(res['clicked'], '复制')
        self.assertEqual(rt.x11.clicks[0], (120, 210, 1))
        self.assertEqual(rt.x11.shots, ['x.png'])

    def test_whitelist_contents(self):
        self.assertIn('删除', menu.DANGEROUS_ITEMS)
        self.assertNotIn('删除', menu.ALLOWED_SAFE_ITEMS)
        self.assertIn('引用', menu.ALLOWED_SAFE_ITEMS)


class TestSessionMenu(unittest.TestCase):
    def test_session_dangerous_blocked(self):
        rt = FakeRT()
        items = [menu.MenuItem('置顶', 260, 157, 210, 33),
                 menu.MenuItem('删除', 260, 322, 210, 33)]
        with self.assertRaises(menu.MenuItemBlocked):
            menu.click_session_item(rt, items, '删除')
        self.assertEqual(rt.x11.clicks, [])

    def test_session_toggle(self):
        rt = FakeRT()
        items = [menu.MenuItem('置顶', 260, 157, 210, 33)]
        res = menu.click_session_item(rt, items, '置顶')
        self.assertEqual(res['clicked'], '置顶')
        self.assertEqual(rt.x11.clicks[0], (365, 173, 1))

    def test_toggle_map(self):
        self.assertEqual(menu.SESSION_TOGGLES['置顶'][0], '取消置顶')
        self.assertIn('删除', menu.SESSION_MENU_DANGEROUS)


class TestRegistryReplyQuote(unittest.TestCase):
    def test_implemented_again(self):
        from pyweixin.linux import compat
        self.assertEqual(compat.get('WeChatAuto.Messages.reply_with_quote').status,
                         'implemented')


if __name__ == '__main__':
    unittest.main(verbosity=2)


class TestFriendSettingsToggle(unittest.TestCase):
    def _rt(self, names, dry_run=True):
        rt = FakeRT()
        rt.config = type('C', (), {'policy': type('P', (), {
            'dry_run': dry_run, 'rate': type('R', (), {'acquire': lambda s: None})(),
            'audit': type('A', (), {'record': lambda *a, **k: None})(),
        })()})()
        rt.app_elements = lambda: [menu.MenuItem.__new__(menu.MenuItem)] and []
        return rt

    def test_pair_labels(self):
        self.assertEqual(menu.SESSION_TOGGLES['置顶'][0], '取消置顶')
        self.assertEqual(menu.SESSION_TOGGLES['消息免打扰'][0], '允许消息通知')

    def test_dangerous_blocked(self):
        rt = FakeRT()
        items = [menu.MenuItem('删除', 335, 393, 152, 33)]
        with self.assertRaises(menu.MenuItemBlocked):
            menu.click_session_item(rt, items, '删除')
        self.assertEqual(rt.x11.clicks, [])


class TestRobustOpener(unittest.TestCase):
    def _rt(self):
        rt = FakeRT()
        rt.moves = []
        rt.x11.move = lambda x, y: rt.moves.append((x, y))
        return rt

    def test_success_on_first_point(self):
        rt = self._rt()
        row = type('R', (), {'rectangle': lambda s: type('Q', (), {
            'left': 241, 'top': 657, 'width': 240, 'height': 65})()})()
        seq = [[], [menu.MenuItem('置顶', 260, 716, 210, 33)]]
        with mock.patch.object(menu, 'list_items', side_effect=lambda timeout=0: seq.pop(0) if seq else []):
            with mock.patch.object(menu, 'blockers', return_value=[]):
                res = menu.open_session_menu_robust(rt, row, attempts=1, poll_timeout=0.3,
                                                    poll_interval=0.01, hover=0)
        self.assertTrue(res['ok'])
        self.assertEqual(res['items'][0].name, '置顶')
        self.assertEqual(res['point'], (241 + 150, 657 + 32))   # left+150 优先
        self.assertEqual(rt.moves[0], (241 + 150, 657 + 32))

    def test_failure_reports_diagnostics(self):
        rt = self._rt()
        row = type('R', (), {'rectangle': lambda s: type('Q', (), {
            'left': 241, 'top': 657, 'width': 240, 'height': 65})()})()
        with mock.patch.object(menu, 'list_items', return_value=[]):
            with mock.patch.object(menu, 'blockers', return_value=['搜一搜']):
                res = menu.open_session_menu_robust(rt, row, attempts=1, poll_timeout=0.1,
                                                    poll_interval=0.01, hover=0)
        self.assertFalse(res['ok'])
        self.assertEqual(len(res['attempts']), 3)      # 三个落点都试过
        self.assertEqual(res['blockers'], ['搜一搜'])

    def test_dynamic_rect_reread(self):
        rt = self._rt()
        calls = {'n': 0}
        def rect(*_a, **_k):
            calls['n'] += 1
            return type('Q', (), {'left': 241, 'top': 657 + (10 if calls['n'] > 2 else 0),
                                  'width': 240, 'height': 65})()
        row = type('R', (), {'rectangle': rect})()
        with mock.patch.object(menu, 'list_items', return_value=[]):
            with mock.patch.object(menu, 'blockers', return_value=[]):
                menu.open_session_menu_robust(rt, row, attempts=1, poll_timeout=0.02,
                                              poll_interval=0.01, hover=0)
        self.assertGreater(calls['n'], 2)              # 每次点击前重读矩形

    def test_blockers_detects_search_window(self):
        with mock.patch.object(menu, '_top_level_windows',
                               return_value=['0x1 "文件传输助手 - 搜一搜"', '0x2 "微信"']):
            self.assertEqual(len(menu.blockers()), 1)


class TestNoEscapeRegression(unittest.TestCase):
    """机械防回归：menu.py 里不允许再出现 Esc/Escape 按键调用。

    背景：菜单/面板打开时按 Esc **不关闭面板**，反而会叠出
    「退出登录后将无法收到新消息，确定退出登录?」确认框（实测，见
    docs/MENU-MAP.md 9.9）。所以关闭面板/菜单的唯一可靠方式是点空白或
    再点同一个「…」按钮，代码里一旦出现 Esc 就是硬回归。
    """

    def _menu_src(self):
        import pathlib
        return pathlib.Path(menu.__file__).read_text(encoding='utf-8')

    def test_source_has_no_escape_literal(self):
        src = self._menu_src()
        for bad in ('Escape', 'ESC', 'esc'):
            with self.subTest(literal=bad):
                self.assertNotIn(bad, src,
                                 f'menu.py 不应再出现 {bad!r}（Esc 会弹退出登录确认框）')

    def test_ast_has_no_key_call_with_escape(self):
        import ast
        tree = ast.parse(self._menu_src())
        offenders = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            name = getattr(fn, 'attr', None) or getattr(fn, 'id', None)
            if name not in ('key', 'send_key', 'press'):
                continue
            for arg in node.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str) \
                        and arg.value.strip().lower() in ('escape', 'esc'):
                    offenders.append(arg.value)
        self.assertEqual(offenders, [],
                         f'menu.py 仍在调用按键 Esc：{offenders}')

    def test_close_uses_dismiss_not_escape(self):
        rt = FakeRT()
        rt.x11.move = lambda x, y: None
        # 第一次问「菜单开着吗」= True，点击后轮询返回 False（已关闭）
        seq = [True, False]
        with mock.patch.object(menu, 'menu_open',
                               side_effect=lambda: seq.pop(0) if seq else False):
            self.assertTrue(menu.dismiss(rt, settle=0))
        self.assertEqual(rt.keys, [])                       # 一次 Esc 都不按
        self.assertEqual(rt.x11.clicks[0][:2], menu.MENU_DISMISS_POINT)

    def test_dismiss_is_idempotent_when_already_closed(self):
        rt = FakeRT()
        with mock.patch.object(menu, 'menu_open', return_value=False):
            self.assertTrue(menu.dismiss(rt, settle=0))
        self.assertEqual(rt.x11.clicks, [])                 # 已关就不再点
        self.assertEqual(rt.keys, [])

    def test_open_attempts_capped(self):
        rt = FakeRT()
        rt.x11.move = lambda x, y: None
        row = type('R', (), {'rectangle': lambda s: type('Q', (), {
            'left': 241, 'top': 657, 'width': 240, 'height': 65})()})()
        with mock.patch.object(menu, 'list_items', return_value=[]), \
                mock.patch.object(menu, 'blockers', return_value=[]), \
                mock.patch.object(menu, 'dismiss', return_value=True):
            res = menu.open_session_menu_robust(
                rt, row, attempts=99, poll_timeout=0.02, poll_interval=0.01, hover=0)
        self.assertFalse(res['ok'])
        # 3 个落点 × 硬上限 MAX_OPEN_ATTEMPTS，不会被 attempts=99 放大
        self.assertEqual(len(res['attempts']), 3 * menu.MAX_OPEN_ATTEMPTS)
        self.assertEqual(menu.MAX_OPEN_ATTEMPTS, 2)
        self.assertEqual(rt.keys, [])                       # 失败路径也不按 Esc


class _PanelEl:
    def __init__(self, role, name, rect=(0, 0, 10, 10)):
        from pyweixin.platform.base import Rect
        self.role = role
        self._name = name
        self._rect = Rect(*rect)

    def window_text(self):
        return self._name

    def rectangle(self):
        return self._rect

    def is_visible(self):
        return True

    def click_input(self, coords=None):
        pass


class TestChatInfoPanel(unittest.TestCase):
    def _rt(self, labels, unnamed=True):
        rt = FakeRT()
        # 语义定位（9.13.8 更正）：有名字的「聊天信息」按钮；墨迹坐标已废弃
        btns = [_PanelEl('button', '聊天信息', (1364, 102, 28, 28))] if unnamed else []
        lbl_els = [_PanelEl('label', t[0], t[1:]) for t in labels]
        rt.app_elements = lambda: btns + lbl_els
        rt.config = type('C', (), {'policy': type('P', (), {
            'dry_run': True, 'rate': type('R', (), {'acquire': lambda s: None})(),
            'audit': type('A', (), {'record': lambda *a, **k: None})(),
        })()})()
        return rt

    def test_read_extracts_name_notice_members(self):
        from pyweixin.linux import panels
        labels = [('搜索群成员', 0, 50, 10, 10), ('王朝', 0, 100, 10, 10),
                  ('李许嘉', 0, 140, 10, 10), ('群聊名称', 0, 300, 10, 10),
                  ('群聊', 0, 320, 10, 10), ('群公告', 0, 400, 10, 10),
                  ('发布会通知全体群成员', 0, 420, 10, 10)]
        rt = self._rt(labels)
        info = panels._read_chat_info(rt, labels, [])
        self.assertEqual(info['name'], '群聊')
        self.assertIn('发布会', info['notice'])
        names = [m['name'] for m in info['members']]
        self.assertIn('王朝', names)
        self.assertNotIn('搜索群成员', names)     # UI 文案要排除

    def test_no_semantic_button_refuses(self):
        from pyweixin.linux import panels
        rt = self._rt([], unnamed=False)
        with self.assertRaises(panels.PanelUnavailable):
            panels.open_chat_info(rt)


class TestParityCriteria(unittest.TestCase):
    """3×3 脚本的复原判据（Windows 版：只验可逆状态，不验列表顺序）。"""

    @staticmethod
    def _rows(*specs):
        return [{"order": i, "name": n, "unread": u, "muted": m, "pinned": p}
                for i, (n, u, m, p) in enumerate(specs)]

    def _mod(self):
        import importlib.util, pathlib
        path = pathlib.Path(__file__).resolve().parent.parent / 'scripts' / \
            'linux_menu_parity_test.py'
        spec = importlib.util.spec_from_file_location('_parity', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_order_change_alone_is_not_failure(self):
        # Windows 判据：取消置顶不回原位，顺序变化不算失败
        m = self._mod()
        before = {"rows": self._rows(("A", 0, False, False), ("B", 2, False, False)),
                  "menu": ["置顶"], "target": "B"}
        after = {"rows": self._rows(("B", 2, False, False), ("A", 0, False, False)),
                 "menu": ["置顶"], "target": "B"}
        res = m.restore_and_compare(before, after)
        self.assertTrue(res["ok"])
        self.assertTrue(res["order_changed"])
        self.assertTrue(res["pin_order_irreversible"])

    def test_target_must_still_exist(self):
        m = self._mod()
        before = {"rows": self._rows(("A", 0, False, False), ("B", 2, False, False)),
                  "menu": ["置顶"], "target": "B"}
        after = {"rows": self._rows(("A", 0, False, False)),
                 "menu": ["置顶"], "target": "B"}
        self.assertFalse(m.restore_and_compare(before, after)["ok"])

    def test_pinned_must_be_cleared(self):
        m = self._mod()
        before = {"rows": self._rows(("B", 2, False, False)), "menu": ["置顶"],
                  "target": "B"}
        after = {"rows": self._rows(("B", 2, False, True)), "menu": ["置顶"],
                 "target": "B"}
        self.assertFalse(m.restore_and_compare(before, after)["ok"])

    def test_unread_change_is_external_traffic(self):
        m = self._mod()
        before = {"rows": self._rows(("B", 2, False, False)), "menu": ["置顶"],
                  "target": "B"}
        after = {"rows": self._rows(("B", 3, False, False)), "menu": ["置顶"],
                 "target": "B"}
        res = m.restore_and_compare(before, after)
        self.assertFalse(res["ok"])
        self.assertTrue(res["external_traffic"])

    def test_script_has_no_escape_key(self):
        import ast, pathlib
        path = pathlib.Path(__file__).resolve().parent.parent / 'scripts' / \
            'linux_menu_parity_test.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = getattr(node.func, 'attr', None) or getattr(node.func, 'id', None)
                if fn in ('key', 'send_key', 'press'):
                    for a in node.args:
                        if isinstance(a, ast.Constant) and isinstance(a.value, str) \
                                and a.value.strip().lower() in ('escape', 'esc'):
                            self.fail('真机脚本不得按 Esc')


class TestScrollOutNotFailure(unittest.TestCase):
    """会话列表只渲染可见行（实测恒为 13 行）；外部新消息把别的会话顶上来，
    会把某行挤出可视区。这不是"被删除"，不能判失败。"""

    @staticmethod
    def _rows(*names):
        return [{"order": i, "name": n, "unread": 0, "muted": False, "pinned": False}
                for i, n in enumerate(names)]

    def _mod(self):
        import importlib.util, pathlib
        path = pathlib.Path(__file__).resolve().parent.parent / 'scripts' / \
            'linux_menu_parity_test.py'
        spec = importlib.util.spec_from_file_location('_parity2', path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_non_target_scrolled_out_is_ok(self):
        m = self._mod()
        before = {"rows": self._rows("A", "B", "C"), "menu": ["置顶"], "target": "A"}
        after = {"rows": self._rows("A", "D", "E"), "menu": ["置顶"], "target": "A"}
        res = m.restore_and_compare(before, after)
        self.assertTrue(res["ok"])
        self.assertEqual(sorted(res["observed_scroll"]), ["B", "C"])

    def test_target_disappeared_is_failure(self):
        m = self._mod()
        before = {"rows": self._rows("A", "B", "C"), "menu": ["置顶"], "target": "A"}
        after = {"rows": self._rows("D", "E", "F"), "menu": ["置顶"], "target": "A"}
        res = m.restore_and_compare(before, after)
        self.assertFalse(res["ok"])
        self.assertEqual(len(res["diff"]), 1)      # 不重复报
        self.assertIn("目标会话", res["diff"][0])
