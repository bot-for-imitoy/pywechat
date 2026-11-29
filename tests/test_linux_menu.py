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


class TestRegistryReplyQuote(unittest.TestCase):
    def test_implemented_again(self):
        from pyweixin.linux import compat
        self.assertEqual(compat.get('WeChatAuto.Messages.reply_with_quote').status,
                         'implemented')


if __name__ == '__main__':
    unittest.main(verbosity=2)
