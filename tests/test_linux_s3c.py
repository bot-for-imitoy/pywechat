'''
S3 零许可组 2：本地导出 + 只查不点类工具。

全部 fake / 临时目录，不连微信、不复制真实文件。
'''
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from pyweixin.platform.base import Rect
from pyweixin.linux import exporter, files


class El:
    def __init__(self, role, name, rect=(0, 0, 200, 40)):
        self.role = role
        self._name = name
        self._rect = Rect(*rect)
        self.clicks = 0

    def window_text(self):
        return self._name

    def rectangle(self):
        return self._rect

    def is_visible(self):
        return True

    def click_input(self, coords=None):
        self.clicks += 1


class FakeList:
    role = 'list'

    def __init__(self, rows, name='通讯录'):
        self._rows = list(rows)
        self._name = name

    def is_visible(self):
        return True

    def children(self):
        return list(self._rows)

    def window_text(self):
        return self._name

    def rectangle(self):
        return Rect(0, 0, 240, 800)

    def click_input(self, coords=None):
        pass


class FakeRT:
    def __init__(self, app_elements=None):
        self._app = list(app_elements or [])
        self.clicks = []
        self._msg_list = FakeList([], name='消息')
        self.keys = []
        self.client = self

    def app_elements(self):
        return list(self._app)

    def click_element(self, el):
        self.clicks.append(el)
        el.click_input()

    def key(self, spec):
        self.keys.append(spec)

    def message_list(self):
        return getattr(self, '_msg_list', FakeList([], name='消息'))

    def main_window(self):
        return El('frame', '微信', (0, 0, 1240, 880))

    @property
    def x11(self):
        rt = self

        class _X:
            def remove_window_above(self, wid):
                return True
        return _X()


def make_tree(root):
    """构造 2026-10 / 2026-11 两个月的假文件树。"""
    base = os.path.join(root, 'wxid_x_aaaa', 'msg')
    for rel in ('file/2026-11', 'file/2026-10', 'video/2026-11'):
        os.makedirs(os.path.join(base, rel), exist_ok=True)
    paths = {
        'nov.pdf': os.path.join(base, 'file', '2026-11', 'nov.pdf'),
        'nov2.png': os.path.join(base, 'file', '2026-11', 'nov2.png'),
        'oct.pdf': os.path.join(base, 'file', '2026-10', 'oct.pdf'),
        'vid.mp4': os.path.join(base, 'video', '2026-11', 'vid.mp4'),
    }
    for name, p in paths.items():
        with open(p, 'wb') as fh:
            fh.write(name.encode() * 10)
    return paths


class TestExportPlan(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.paths = make_tree(self.root)
        self.lib = files.FileLibrary(root=self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_plan_all(self):
        p = exporter.plan(self.lib)
        self.assertEqual(p.total_files, 4)

    def test_plan_by_month(self):
        p = exporter.plan(self.lib, year=2026, month=11)
        self.assertEqual(p.total_files, 3)
        self.assertEqual({i.name for i in p.items}, {'nov.pdf', 'nov2.png', 'vid.mp4'})

    def test_plan_by_kind(self):
        p = exporter.plan(self.lib, kinds={'video'})
        self.assertEqual([i.name for i in p.items], ['vid.mp4'])

    def test_limit_files(self):
        with self.assertRaises(exporter.ExportLimitError):
            exporter.plan(self.lib, max_files=2)

    def test_limit_bytes(self):
        with self.assertRaises(exporter.ExportLimitError):
            exporter.plan(self.lib, max_bytes=10)


class TestExportTarget(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        make_tree(self.root)
        self.lib = files.FileLibrary(root=self.root)
        import shutil
        self.out = os.path.join(self.root, '..', 'out-%d' % os.getpid())
        shutil.rmtree(self.out, ignore_errors=True)   # 每个用例从干净目录开始

    def tearDown(self):
        self.tmp.cleanup()
        import shutil
        shutil.rmtree(self.out, ignore_errors=True)

    def test_requires_target(self):
        with self.assertRaises(exporter.ExportTargetError):
            exporter.export(self.lib, '')

    def test_rejects_target_inside_root(self):
        with self.assertRaises(exporter.ExportTargetError):
            exporter.export(self.lib, os.path.join(self.root, 'exported'))

    def test_rejects_parent_of_root(self):
        with self.assertRaises(exporter.ExportTargetError):
            exporter.export(self.lib, os.path.dirname(self.root.rstrip(os.sep)))

    def test_dry_run_does_not_copy(self):
        res = exporter.export(self.lib, self.out, dry_run=True)
        self.assertTrue(res['dry_run'])
        self.assertEqual(res['copied'], [])
        self.assertFalse(os.path.exists(self.out))

    def test_copy(self):
        res = exporter.export(self.lib, self.out, dry_run=False)
        self.assertEqual(len(res['copied']), 4)
        self.assertTrue(os.path.isdir(self.out))
        self.assertEqual(sorted(os.listdir(self.out)),
                         sorted(['nov.pdf', 'nov2.png', 'oct.pdf', 'vid.mp4']))

    def test_copy_skips_existing(self):
        exporter.export(self.lib, self.out, dry_run=False)
        res = exporter.export(self.lib, self.out, dry_run=False)
        self.assertEqual(res['copied'], [])
        self.assertEqual(len(res['skipped']), 4)

    def test_copy_month_filter(self):
        res = exporter.export(self.lib, self.out, year=2026, month=10, dry_run=False)
        self.assertEqual(res['copied'], ['oct.pdf'])


class TestToolsNoClick(unittest.TestCase):
    def setUp(self):
        self.rt = FakeRT()
        self._orig = None

    def _install(self, rt):
        from pyweixin.linux.runtime import default_runtime, set_default_runtime
        self._orig = default_runtime()
        set_default_runtime(rt)
        self.addCleanup(lambda: set_default_runtime(None))

    def test_find_popover_none(self):
        from pyweixin import linux
        rt = FakeRT([El('frame', '微信', (0, 0, 1240, 880))])
        self._install(rt)
        self.assertIsNone(linux.Tools.find_Popover())

    def test_find_popover_returns_small_layer(self):
        from pyweixin import linux
        pop = El('menu', '', (300, 200, 180, 120))
        rt = FakeRT([El('frame', '微信', (0, 0, 1240, 880)), pop])
        self._install(rt)
        self.assertIs(linux.Tools.find_Popover(), pop)

    def test_get_search_result(self):
        from pyweixin import linux
        items = [El('list item', '张三: 明天见'), El('list item', '李四: 在吗')]
        rt = FakeRT()
        self._install(rt)
        hit = linux.Tools.get_search_result('李四', search_result=FakeList(items))
        self.assertIsNotNone(hit)
        self.assertIn('李四', hit.window_text())
        self.assertEqual(hit.clicks, 0)          # 只查不点

    def test_get_search_result_missing(self):
        from pyweixin import linux
        rt = FakeRT()
        self._install(rt)
        self.assertIsNone(linux.Tools.get_search_result(
            '不存在', search_result=FakeList([El('list item', '别的内容')])))

    def test_collapse_contacts(self):
        from pyweixin import linux
        rows = [El('list item', '群聊2'), El('list item', 'g1'),
                El('list item', '联系人1'), El('list item', 'a')]
        lst = FakeList(rows)
        rt = FakeRT()
        self._install(rt)
        # 群聊已展开(g1)、联系人已展开(a) -> 两个都应被收起
        n = linux.Tools.collapse_contacts(contact_list=lst)
        self.assertEqual(n, 2)

    def test_activate_and_select_chat_list(self):
        from pyweixin import linux
        rows = [El('list item', '20:20'), El('list item', '消息一'),
                El('list item', '消息二')]
        lst = FakeList(rows, name='消息')
        rt = FakeRT()
        rt._msg_list = lst
        self._install(rt)
        self.assertTrue(linux.Tools.activate_chatList(lst))
        picked = linux.Tools.select_chatList()
        self.assertEqual(picked.window_text(), '消息二')   # 跳过时间行


class TestRegistryS3C(unittest.TestCase):
    def test_alignment(self):
        from pyweixin import linux
        s = linux.summary()
        self.assertGreaterEqual(s['implemented'], 58)
        self.assertGreater(s['alignment_rate'], 0.43)

    def test_names(self):
        from pyweixin.linux import compat
        for name in ('WeChatAuto.Files.export_wxfiles',
                     'WeChatAuto.Files.export_videos',
                     'Tools.find_Popover', 'Tools.collapse_contacts',
                     'Tools.cancel_pin', 'Tools.activate_chatList',
                     'Tools.select_chatList', 'Tools.get_search_result'):
            with self.subTest(name=name):
                self.assertEqual(compat.get(name).status, 'implemented')

    def test_manage_now_implemented(self):
        # 2026-12-07 翻案：通讯录管理入口实测可开（原「入口未开放」=输入损坏误判），
        # collapse_contact_manage 已真机落地 -> 守卫翻面钉死"已实现且非桩"
        from pyweixin.linux import compat
        from tests.test_linux_parity import resolve
        spec = compat.get('Tools.collapse_contact_manage')
        self.assertEqual(spec.status, 'implemented')
        self.assertFalse(hasattr(resolve(spec.name), '_linux_spec'))


if __name__ == '__main__':
    unittest.main(verbosity=2)


class TestPanels(unittest.TestCase):
    def _install(self, rt):
        from pyweixin.linux.runtime import set_default_runtime
        set_default_runtime(rt)
        self.addCleanup(lambda: set_default_runtime(None))

    def _collections_rt(self):
        btn = El('push button', '收藏')
        rows = [El('list item', '笔记一'), El('list item', '链接二')]
        lst = FakeList(rows, name='收藏')
        rt = FakeRT([btn, lst, El('push button', '微信')])
        rt._rows = rows
        return rt, btn, lst

    def test_open_collections_reads_items(self):
        from pyweixin.linux import panels
        rt, btn, lst = self._collections_rt()
        self._install(rt)
        out = panels.open_collections(rt, settle=0)
        self.assertTrue(out['opened'])
        self.assertEqual(out['items'], ['笔记一', '链接二'])
        self.assertEqual(btn.clicks, 1)

    def test_open_collections_missing_entry(self):
        from pyweixin.linux import panels
        rt = FakeRT([El('push button', '微信')])
        self._install(rt)
        with self.assertRaises(panels.PanelUnavailable):
            panels.open_collections(rt, settle=0)

    def test_restore_closes_by_button_not_escape(self):
        """新规则：关面板点「关闭」按钮，**不按 Esc**（会弹退出登录框）。"""
        from pyweixin.linux import panels
        rt, _, _ = self._collections_rt()
        self._install(rt)
        panels.restore(rt, settle=0)
        self.assertNotIn('Escape', rt.keys if hasattr(rt, 'keys') else [])
        # restore 会点侧边栏「微信」
        self.assertTrue(any(e.window_text() == '微信' for e in rt.clicks))

    def test_search_friend_only_searches(self):
        from pyweixin.linux import panels
        rt = FakeRT()
        self._install(rt)
        from unittest import mock
        with mock.patch('pyweixin.linux.search.search',
                        lambda rt, kw, number=10, settle=1.0: [{'name': '结果A'}]):
            out = panels.search_friend(rt, '好友')
        self.assertEqual(out, ['结果A'])
