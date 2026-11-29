'''菜单层测试：只测定位/白名单/无副作用，不连 UI。'''
import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))
from pyweixin.linux import menu


class FakeX11:
    def __init__(self):
        self.clicks = []
        self.shots = []
    def click(self, x, y, button=1, count=1):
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
