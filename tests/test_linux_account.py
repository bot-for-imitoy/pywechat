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


# --------------------------------------------------------------------------- #
# 进程信号：/proc/<pid>/maps（Windows 侧 memory_maps/MMKV 的等价物）
# --------------------------------------------------------------------------- #
MAPS_SAMPLE = """\
7f00-7f10 r--p 00000000 08:02 111 /home/u/Documents/xwechat_files/wxid_aaa_1111/db_storage/general/general.db-shm
7f10-7f20 r--p 00000000 08:02 112 /home/u/Documents/xwechat_files/wxid_aaa_1111/db_storage/general/general.db
7f20-7f30 r--p 00000000 08:02 113 /home/u/Documents/xwechat_files/wxid_aaa_1111/config/rs_config.crc
7f30-7f40 r--s 00000000 08:02 114 /home/u/Documents/xwechat_files/wxid_bbb_2222/db_storage/message/message_0.db-shm
7f40-7f50 r--p 00000000 08:02 115 /home/u/OTHER/xwechat_files/wxid_ccc_3333/db_storage/general/general.db
7f50-7f60 r--p 00000000 08:02 116 /usr/lib/libc.so.6
7f60-7f70 r--p 00000000 08:02 117 /home/u/Documents/xwechat_files/not_an_account/file.bin
7f70-7f80 r--p 00000000 08:02 118  /home/u/Documents/xwechat_files/wxid_aaa_1111/db_storage/x.db
"""


class TestProcessAccountSignal(unittest.TestCase):
    '''对齐 Windows：`Tools.where_wxid_folder` 扫 `memory_maps()` 找 MMKV
    （`src/pyweixin/WeChatTools.py:186-192`）。Linux 用 `/proc/<pid>/maps`。'''

    PREFIX = '/home/u/Documents/xwechat_files/'

    def test_accounts_in_maps_counts_only_under_prefix(self):
        counts = paths.accounts_in_maps(MAPS_SAMPLE, self.PREFIX)
        self.assertEqual(counts, {'wxid_aaa_1111': 4, 'wxid_bbb_2222': 1},
                         '别的根目录/非账号目录/系统库都不该算进来')

    def test_account_from_process_picks_most_mapped(self):
        old = (paths._main_process_pids, paths._read_maps)
        try:
            paths._main_process_pids = lambda names=None: iter(['999999'])
            paths._read_maps = lambda pid: MAPS_SAMPLE
            self.assertEqual(paths.account_from_process('/home/u/Documents/xwechat_files'),
                             'wxid_aaa_1111')
        finally:
            paths._main_process_pids, paths._read_maps = old

    def test_account_from_process_none_when_no_wechat(self):
        old = paths._main_process_pids
        try:
            paths._main_process_pids = lambda names=None: iter([])
            self.assertIsNone(paths.account_from_process('/home/u/Documents/xwechat_files'))
        finally:
            paths._main_process_pids = old

    def test_account_from_process_none_when_root_missing(self):
        self.assertIsNone(paths.account_from_process(''))


class TestProcessBeatsMtime(unittest.TestCase):
    '''进程说的账号必须胜过 mtime 猜的（这就是"选错账号"的结构性修复）。'''

    def setUp(self):
        self.root = tempfile.mkdtemp()
        for name, hot_age in (('wxid_aaa_1111', 500), ('wxid_bbb_2222', 0)):
            d = Path(self.root) / name
            (d / 'config').mkdir(parents=True)
            (d / 'db_storage' / 'general').mkdir(parents=True)
            for f in ('config/login_configv2.crc', 'db_storage/general/general.db'):
                (d / f).touch()
                os.utime(d / f, (time.time() - hot_age, time.time() - hot_age))
        self._old = os.environ.pop('PYWEIXIN_ACCOUNT', None)

    def tearDown(self):
        if self._old is not None:
            os.environ['PYWEIXIN_ACCOUNT'] = self._old
        os.environ.pop('PYWEIXIN_ACCOUNT', None)
        shutil.rmtree(self.root, ignore_errors=True)

    def test_process_signal_wins_over_newest_mtime(self):
        old = paths.account_from_process
        try:
            # 进程说是 A（旧的那个），mtime 会选 B —— 必须以进程为准
            paths.account_from_process = lambda root=None: 'wxid_aaa_1111'
            self.assertEqual(paths.current_account(self.root), 'wxid_aaa_1111')
        finally:
            paths.account_from_process = old

    def test_falls_back_to_mtime_when_process_unknown(self):
        old = paths.account_from_process
        try:
            paths.account_from_process = lambda root=None: None
            self.assertEqual(paths.current_account(self.root), 'wxid_bbb_2222')
        finally:
            paths.account_from_process = old


class TestFavoriteTempMatchesWindows(unittest.TestCase):
    def test_points_at_business_favorite_temp(self):
        '''Windows: `where_favoriteTemp_folder` -> <wxid>/business/favorite/temp
        （`src/pyweixin/WeChatTools.py:786-800`）。`db_storage/favorite` 是数据库。'''
        p = paths.WeChatPaths(root='/r', account='wxid_a_1111')
        self.assertEqual(p.favorite_temp_folder,
                         os.path.join('/r', 'wxid_a_1111', 'business', 'favorite', 'temp'))
        self.assertNotEqual(p.favorite_temp_folder, os.path.join(p.db_folder, 'favorite'))
