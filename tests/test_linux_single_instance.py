'''单实例锁测试：只用临时目录 + 子进程，不碰真机 UI。'''
import os, sys, unittest, tempfile, subprocess
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from pyweixin.linux import single_instance as si


class TestSingleInstance(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._old = os.environ.get('XDG_RUNTIME_DIR')
        os.environ['XDG_RUNTIME_DIR'] = self.tmp

    def tearDown(self):
        if self._old is None:
            os.environ.pop('XDG_RUNTIME_DIR', None)
        else:
            os.environ['XDG_RUNTIME_DIR'] = self._old

    def test_lock_path_under_runtime_dir(self):
        self.assertEqual(si.lock_path('wechat').parent, si.lock_dir())
        self.assertEqual(si.lock_dir(), si.Path(self.tmp))

    def test_acquire_release_roundtrip(self):
        g = si.acquire('t1')
        self.assertTrue(g.held)
        self.assertTrue(si.is_held('t1'))
        self.assertTrue(g.release())
        self.assertFalse(g.held)
        self.assertFalse(si.is_held('t1'))

    def test_second_acquire_refused(self):
        g = si.acquire('t2')
        with self.assertRaises(si.SingleInstanceError) as ctx:
            si.acquire('t2')
        self.assertEqual(ctx.exception.kind, 'already_running')
        g.release()
        # 释放后可以重新拿到
        si.acquire('t2').release()

    def test_release_is_idempotent(self):
        g = si.acquire('t3')
        self.assertTrue(g.release())
        self.assertFalse(g.release())      # 第二次不再释放

    def test_context_manager_releases(self):
        with si.acquire('t4') as g:
            self.assertTrue(g.held)
        self.assertFalse(g.held)
        self.assertFalse(si.is_held('t4'))

    def test_is_held_does_not_steal_lock(self):
        g = si.acquire('t5')
        self.assertTrue(si.is_held('t5'))
        self.assertTrue(g.held)            # 探测后父锁仍在
        g.release()

    def test_name_sanitized_against_traversal(self):
        p = si.lock_path('../../etc/passwd')
        self.assertEqual(p.parent, si.lock_dir())   # 不许跑出锁目录

    def test_empty_name_rejected(self):
        with self.assertRaises(si.SingleInstanceError):
            si.lock_path('///')

    def test_cross_process_exclusion(self):
        g = si.acquire('t6')
        code = ('import sys; sys.path.insert(0,%r)\n'
                'from pyweixin.linux import single_instance as si\n'
                'try:\n'
                '    si.acquire("t6"); print("GOT")\n'
                'except si.SingleInstanceError as e: print("REFUSED", e.kind)\n'
                % os.path.join(ROOT, 'src'))
        out = subprocess.run([sys.executable, '-c', code], capture_output=True,
                             text=True, env={**os.environ}).stdout
        self.assertIn('REFUSED', out)
        g.release()
        out2 = subprocess.run([sys.executable, '-c', code], capture_output=True,
                              text=True, env={**os.environ}).stdout
        self.assertIn('GOT', out2)


if __name__ == '__main__':
    unittest.main()


class TestExtensionNotInRegistry(unittest.TestCase):
    """Linux 独有扩展不得进入对齐注册表（否则虚增对齐率）。"""

    def test_single_instance_not_in_registry(self):
        from pyweixin.linux import _registry as R
        names = {s['name'] for s in R.SPECS}
        for ext in ('Tools.acquire_single_instance', 'Tools.is_single_instance_held'):
            self.assertNotIn(ext, names,
                             f'{ext} 是 Linux 扩展，不该进 Windows 接口面注册表')

    def test_registry_size_is_windows_surface(self):
        from pyweixin.linux import _registry as R
        self.assertEqual(len(R.SPECS), 141, '注册表必须等于 Windows 公开接口面')

    def test_extension_still_reachable_on_facade(self):
        from pyweixin.linux.auto import LINUX_ONLY_TOOLS, Tools
        for name in LINUX_ONLY_TOOLS:
            self.assertTrue(hasattr(Tools, name), f'{name} 应在 Tools 门面上可用')
