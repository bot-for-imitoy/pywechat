'''点击安全带：AT-SPI 矩形 != 真实可点区。

取证（2026-12-01，1600x1000@96dpi，深色主题，微信 4.1.13.29，无 WM）：
侧边栏「更多」AT-SPI 报 (193,886,36,36)，但逐点扫描 x=211 得到：
  886/890/894/898 -> 退出登录框
  902/906         -> 正确菜单
  910             -> 退出登录框
即矩形 36px 高，真实可点区只有约 5px，且上半部分是危险语义。
'''
import os, sys, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'src'))

from pyweixin.linux import safe_zones as Z


class TestSafeZone(unittest.TestCase):
    def test_more_zone_registered(self):
        z = Z.zone_for('更多')
        self.assertIsNotNone(z)
        self.assertEqual(z.declared, (193, 886, 36, 36))

    def test_rect_center_is_not_the_click_point(self):
        """矩形中心 (211,904) 不应作为点击点 —— 它未被逐点验证。"""
        z = Z.zone_for('更多')
        rect_center = (z.declared[0] + z.declared[2] // 2,
                       z.declared[1] + z.declared[3] // 2)
        self.assertEqual(rect_center, (211, 904))
        self.assertNotEqual(z.center(), rect_center,
                            '有安全带的控件不得返回矩形中心')

    def test_click_point_is_verified(self):
        z = Z.zone_for('更多')
        self.assertEqual(z.center(), (211, 902))
        self.assertTrue(z.contains(*z.center()))

    def test_dangerous_points_rejected(self):
        z = Z.zone_for('更多')
        for y in (886, 890, 894, 898, 910):
            with self.subTest(y=y):
                self.assertFalse(z.contains(211, y),
                                 f'y={y} 实测会弹退出登录框，必须判为不安全')

    def test_check_click_raises_on_danger(self):
        with self.assertRaises(Z.UnsafeClick):
            Z.check_click('更多', 211, 886)

    def test_check_click_passes_on_safe(self):
        Z.check_click('更多', 211, 902)   # 不抛

    def test_unknown_control_is_passthrough(self):
        """未登记的控件不拦（调用方自负），但也不假装有安全带。"""
        self.assertIsNone(Z.zone_for('不存在的按钮'))
        Z.check_click('不存在的按钮', 0, 0)   # 不抛

    def test_environment_is_recorded(self):
        """安全带必须写明适用条件，换分辨率要重扫。"""
        env = Z.ENVIRONMENT
        for k in ('resolution', 'dpi', 'theme', 'window_geometry',
                  'wechat_version', 'probed_at'):
            self.assertIn(k, env)
        self.assertEqual(env['resolution'], '1600x1000')
        self.assertEqual(env['dpi'], 96)

    def test_describe_exports_environment(self):
        d = Z.describe()
        self.assertIn('更多', d)
        self.assertIn('environment', d['更多'])
        self.assertEqual(d['更多']['center'], [211, 902])


if __name__ == '__main__':
    unittest.main()


class TestBeltPointFailClosed(unittest.TestCase):
    '''矩形签名制：签名不匹配就**拒绝**，不许沿用未验证的绝对坐标。'''

    def test_known_signature_uses_verified_dy(self):
        from pyweixin.linux.safe_zones import belt_point
        x, y = belt_point('更多', (193, 886, 36, 36))
        self.assertEqual(x, 211)
        self.assertIn(y, (902, 906, 904))

    def test_shifted_rect_is_refused(self):
        '''实测矩形已从 (193,886) 上移到 (193,881) —— 必须拒绝并提示重扫。'''
        from pyweixin.linux.safe_zones import belt_point, UnsafeZoneError
        with self.assertRaises(UnsafeZoneError) as ctx:
            belt_point('更多', (193, 881, 36, 36))
        msg = str(ctx.exception)
        self.assertIn('拒绝点击', msg)
        self.assertIn('scan_safe_zone.py', msg)

    def test_force_is_allowed_but_recorded(self):
        from pyweixin.linux.safe_zones import belt_point
        audit = []
        x, y = belt_point('更多', (193, 881, 36, 36), force=True, audit=audit)
        self.assertEqual((x, y), (211, 881 + 18))
        self.assertEqual(audit[0]['event'], 'safe_zone_forced')

    def test_dpi_or_screen_change_is_refused(self):
        from pyweixin.linux.safe_zones import belt_point, UnsafeZoneError
        with self.assertRaises(UnsafeZoneError):
            belt_point('更多', (193, 886, 36, 36), dpi=120)
        with self.assertRaises(UnsafeZoneError):
            belt_point('更多', (193, 886, 36, 36), screen=(1920, 1080))
