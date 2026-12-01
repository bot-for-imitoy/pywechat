'''账号目录判定：选错账号 = 操作到别人的微信数据，属隐私事故。

2026-12-01 实测发现的 bug：
原 HOT_FILES 包含 `msg` 目录，而 `msg` 的 mtime 会被读写操作污染。
构造场景：账号 A 正在登录（config 最新），但账号 B 的 `msg` 被外部工具
碰了一下 → current_account() 返回 B（**选错账号**）。
'''
import os, sys, time, tempfile, shutil, unittest
from pathlib import Path
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from pyweixin.linux import paths


class TestAccountSelection(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.A = Path(self.root) / 'wxid_aaa_1111'
        self.B = Path(self.root) / 'wxid_bbb_2222'
        for d in (self.A, self.B):
            (d / 'config').mkdir(parents=True)
            (d / 'db_storage' / 'general').mkdir(parents=True)
            (d / 'msg').mkdir(parents=True)
            (d / 'config' / 'login_configv2.crc').touch()
            (d / 'db_storage' / 'general' / 'general.db').touch()
        self._old = os.environ.pop('PYWEIXIN_ACCOUNT', None)

    def tearDown(self):
        if self._old is not None:
            os.environ['PYWEIXIN_ACCOUNT'] = self._old
        else:
            os.environ.pop('PYWEIXIN_ACCOUNT', None)
        shutil.rmtree(self.root, ignore_errors=True)

    def _touch(self, p, t):
        os.utime(p, (t, t))

    def test_msg_mtime_does_not_change_selection(self):
        """**核心回归**：B 的 msg 更新不能把选择从 A 抢走。"""
        now = time.time()
        for f in ('config/login_configv2.crc', 'db_storage/general/general.db'):
            self._touch(self.A / f, now)
            self._touch(self.B / f, now - 500)
        self._touch(self.B / 'msg', now + 1000)     # B 的 msg 被污染
        self.assertEqual(paths.current_account(self.root), 'wxid_aaa_1111')

    def test_single_account_is_deterministic(self):
        shutil.rmtree(self.B)
        self.assertEqual(paths.current_account(self.root), 'wxid_aaa_1111')

    def test_no_account_returns_none(self):
        shutil.rmtree(self.A)
        shutil.rmtree(self.B)
        self.assertIsNone(paths.current_account(self.root))

    def test_clear_mtime_difference_is_resolved(self):
        now = time.time()
        # 两个账号的所有热点文件都要拉开，否则 B 的 general.db 仍是新建时间
        for f in ('config/login_configv2.crc', 'db_storage/general/general.db'):
            self._touch(self.A / f, now)
            self._touch(self.B / f, now - 500)
        self.assertEqual(paths.current_account(self.root, strict=True),
                         'wxid_aaa_1111')

    def test_ambiguous_mtime_raises_in_strict_mode(self):
        """两账号活跃时间接近 -> 不许猜，必须报错。"""
        now = time.time()
        for f in ('config/login_configv2.crc', 'db_storage/general/general.db'):
            self._touch(self.A / f, now)
            self._touch(self.B / f, now - 5)
        with self.assertRaises(paths.AccountAmbiguous):
            paths.current_account(self.root, strict=True)

    def test_explicit_env_wins(self):
        now = time.time()
        for f in ('config/login_configv2.crc', 'db_storage/general/general.db'):
            self._touch(self.A / f, now)
            self._touch(self.B / f, now - 500)
        os.environ['PYWEIXIN_ACCOUNT'] = 'wxid_bbb_2222'
        self.assertEqual(paths.current_account(self.root, strict=True),
                         'wxid_bbb_2222')

    def test_explicit_env_missing_dir_raises(self):
        os.environ['PYWEIXIN_ACCOUNT'] = 'wxid_nonexistent_9999'
        with self.assertRaises(paths.AccountAmbiguous):
            paths.current_account(self.root)

    def test_hot_files_excludes_directories(self):
        """HOT_FILES 不许包含目录（mtime 会被读写污染）。"""
        for rel in paths.HOT_FILES:
            self.assertIn('.', rel,
                          f'{rel!r} 看起来是目录，不应参与账号判定')


if __name__ == '__main__':
    unittest.main()
