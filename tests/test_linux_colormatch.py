'''
像素识别移植(`pyweixin.linux.colormatch`)的验收测试（合成像素缓冲）。

阈值与 Windows `_is_green_pixel` / `_find_*_center` 逐行一致；点击路由：
颜色命中点扫描中心、失败回退原坐标（Windows 同语义）。
'''
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import colormatch as CM
from pyweixin.platform.base import Rect

GREEN = (4, 182, 72)        # 微信绿
BG = (32, 32, 32)
LIGHT = (235, 235, 235)


def buf(width, height, bg=BG, patches=()):
    data = bytearray()
    grid = [[bg] * width for _ in range(height)]
    for (x0, y0, x1, y1, color) in patches:
        for y in range(y0, y1):
            for x in range(x0, x1):
                grid[y][x] = color
    for y in range(height):
        for x in range(width):
            r, g, b = grid[y][x]
            data += bytes((r, g, b))
    return bytes(data)


class FakeX11:
    def __init__(self, results=None):
        self.calls = []
        self._results = list(results or [])

    def capture_rgb(self, region, scale=1):
        self.calls.append(('capture', tuple(region)))
        if self._results:
            return self._results.pop(0)
        return 0, 0, b''

    def click(self, x, y, button=1, count=1):
        self.calls.append(('click', x, y))


class FakeRt:
    def __init__(self, results=None):
        self.x11 = FakeX11(results)


class TestGreenScan(unittest.TestCase):
    def test_is_green_pixel_truth_table(self):
        self.assertTrue(CM.is_green_pixel(*GREEN))
        self.assertFalse(CM.is_green_pixel(20, 30, 20))    # 太暗
        self.assertFalse(CM.is_green_pixel(200, 210, 200))  # 近白
        self.assertFalse(CM.is_green_pixel(255, 255, 0))    # 黄

    def test_scan_finds_blob_center(self):
        # 16x8 绿块（命中 4x4=16 步进采样，包围盒 16x8）
        raw = buf(60, 40, patches=[(20, 10, 36, 18, GREEN)])
        c = CM.scan_green_center(60, 40, raw)
        self.assertEqual(c, (27, 13))

    def test_scan_rejects_tiny_or_sparse(self):
        raw = buf(60, 40, patches=[(10, 10, 12, 12, GREEN)])   # 太小
        self.assertIsNone(CM.scan_green_center(60, 40, raw))
        self.assertIsNone(CM.scan_green_center(60, 40, buf(60, 40)))

    def test_light_scan(self):
        raw = buf(50, 30, patches=[(30, 8, 38, 14, LIGHT)])
        c = CM.scan_light_center(50, 30, raw)
        self.assertEqual(c, (33, 10))
        self.assertIsNone(CM.scan_light_center(50, 30, buf(50, 30)))


class TestClickRouting(unittest.TestCase):
    def _rect(self):
        return Rect(500, 800, 200, 60)     # right=700 bottom=860

    def test_green_hit_clicks_scan_center(self):
        # fallback=(630,818); region1=(550,773,170,90)
        raw = buf(170, 90, patches=[(80, 40, 96, 48, GREEN)])
        rt = FakeRt([(170, 90, raw)])
        ok = CM.click_green_send_button(rt, self._rect())
        self.assertTrue(ok)
        self.assertIn(('click', 550 + 87, 773 + 43), rt.x11.calls)

    def test_green_miss_falls_back(self):
        rt = FakeRt([(170, 90, buf(170, 90))])
        ok = CM.click_green_send_button(rt, self._rect())
        self.assertFalse(ok)
        self.assertIn(('click', 630, 818), rt.x11.calls)   # 回退原坐标

    def test_gray_hit_clicks_center(self):
        raw = buf(170, 90, patches=[(20, 20, 30, 28, LIGHT)])
        rt = FakeRt([(170, 90, raw)])
        ok = CM.click_gray_ellipsis_button(rt, self._rect())
        self.assertTrue(ok)
        clicks = [c for c in rt.x11.calls if c[0] == 'click']
        # gray 的 y_offset=33 -> fallback=(630,827),region1=(550,782)
        self.assertEqual(clicks[-1], ('click', 550 + 24, 782 + 23))


class TestFacade(unittest.TestCase):
    def test_utils_namespace_methods(self):
        from pyweixin.linux.auto import utils
        self.assertTrue(callable(utils.ColorMatch.click_green_send_button))
        self.assertTrue(callable(utils.ColorMatch.click_gray_ellipsis_button))


if __name__ == '__main__':
    unittest.main()
