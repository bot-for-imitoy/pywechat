'''AT-SPI 不可用时必须"优雅跳过/抛异常"，绝不能 core dump。

事故（2026-12-01 复核时）：在没有 `DBUS_SESSION_BUS_ADDRESS` 的 shell 里跑
全量测试，进程直接崩了：

    atspi-ERROR **: AT-SPI: Couldn't connect to accessibility bus.
    timeout: 被监视的命令已核心转储

原因：`Atspi.get_desktop(0)` 在 glib 层 `abort()`，**Python 的 try/except
抓不到**。崩溃比失败更糟 —— 失败说明代码有问题，崩溃只会让人怀疑环境。

对策：调用 `get_desktop` 之前用纯 Python 探测总线（不碰 gi），
不可用就抛 `AtspiUnavailable`。
'''
import os, sys, unittest

def _display_reachable() -> bool:
    """X 显示可达性预检：libatspi 在显示不可达时会 **abort**（SIGABRT，except
    接不住），必须在构造 AtspiSession 前跳过（2026-12-08 教训）。"""
    import os
    import subprocess
    d = os.environ.get('DISPLAY', '')
    if not d:
        return False
    try:
        subprocess.run(['xdotool', 'getdisplaygeometry'], capture_output=True,
                       timeout=3, env={**os.environ})
        return True
    except Exception:
        return False


from unittest import mock
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from pyweixin.platform.linux import atspi as A


class TestBusProbe(unittest.TestCase):
    def test_probe_returns_tuple(self):
        ok, reason = A.bus_available()
        self.assertIsInstance(ok, bool)
        self.assertIsInstance(reason, str)
        self.assertTrue(reason)

    def test_probe_finds_runtime_bus(self):
        """没设环境变量但 socket 存在时应判定可用。"""
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('DBUS_SESSION_BUS_ADDRESS', None)
            ok, reason = A.bus_available()
        # 本机 /run/user/<uid>/bus 存在，应可用
        if os.path.exists(f'/run/user/{os.getuid()}/bus'):
            self.assertTrue(ok, reason)

    def test_ensure_bus_env_sets_variable(self):
        if not os.path.exists(f'/run/user/{os.getuid()}/bus'):
            self.skipTest('本机没有 /run/user/<uid>/bus')
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('DBUS_SESSION_BUS_ADDRESS', None)
            ok, reason = A.ensure_bus_env()
            self.assertTrue(ok, reason)
            self.assertTrue(os.environ.get('DBUS_SESSION_BUS_ADDRESS', '')
                            .startswith('unix:path='))

    def test_no_bus_raises_instead_of_aborting(self):
        """**核心断言**：总线不可用时抛 AtspiUnavailable，不能 abort。"""
        with mock.patch.object(A, 'bus_available', lambda: (False, '模拟无总线')), \
                mock.patch.object(A, 'ensure_bus_env', lambda: (False, '模拟无总线')):
            if not _display_reachable():
                self.skipTest('X 显示不可达（libatspi 会 abort），跳过实况抽查')
            sess = A.AtspiSession()
            with self.assertRaises(A.AtspiUnavailable) as ctx:
                sess.applications()
            self.assertIn('总线不可用', str(ctx.exception))

    def test_snapshot_also_guarded(self):
        with mock.patch.object(A, 'bus_available', lambda: (False, '模拟无总线')), \
                mock.patch.object(A, 'ensure_bus_env', lambda: (False, '模拟无总线')):
            if not _display_reachable():
                self.skipTest('X 显示不可达（libatspi 会 abort），跳过实况抽查')
            sess = A.AtspiSession()
            with self.assertRaises(A.AtspiUnavailable):
                sess.snapshot('wechat')


if __name__ == '__main__':
    unittest.main()
