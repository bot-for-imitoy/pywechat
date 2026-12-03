'''
pyweixin.linux.colormatch
=========================
朋友圈点赞/评论按钮的像素识别（对应 Windows `utils.ColorMatch`）。

Windows 靠 `pyautogui.screenshot` + RGB 启发式找「绿色发送按钮」与「浅灰
省略号」；Linux 用已验证的 `x11.capture_rgb` 抓区域，**扫描逻辑纯 Python**
（可合成像素单测）。阈值与区域公式**逐行照抄 Windows**（同一套启发式）。

真机说明：`click_*` 返回 True=颜色命中后点击；False=识别失败回退原坐标点击
（Windows 同语义）。
'''
from __future__ import annotations

from typing import Optional, Tuple

__all__ = ['is_green_pixel', 'scan_green_center', 'scan_light_center',
           'click_green_send_button', 'click_gray_ellipsis_button']


def is_green_pixel(r: int, g: int, b: int) -> bool:
    '''微信发送按钮绿色像素启发式判断（与 Windows `_is_green_pixel` 一致）。'''
    if g < 80:
        return False
    if (g - r) < 18 or (g - b) < 8:
        return False
    if g < int(r * 1.18):
        return False
    if g < int(b * 1.10):
        return False
    return True


def scan_green_center(width: int, height: int, rgb: bytes,
                      step: int = 2) -> Optional[Tuple[int, int]]:
    '''扫描 RGB 缓冲找绿色按钮中心（区域相对坐标）；找不到返回 None。

    规则与 Windows 一致：步进 2px、命中数 >=16、包围盒 >=10x6。
    '''
    if width <= 0 or height <= 0:
        return None
    min_x, min_y = width, height
    max_x, max_y = -1, -1
    hits = 0
    for y in range(0, height, step):
        for x in range(0, width, step):
            i = (y * width + x) * 3
            r, g, b = rgb[i], rgb[i + 1], rgb[i + 2]
            if is_green_pixel(r, g, b):
                hits += 1
                if x < min_x: min_x = x
                if y < min_y: min_y = y
                if x > max_x: max_x = x
                if y > max_y: max_y = y
    if hits < 16 or max_x < 0 or max_y < 0:
        return None
    if (max_x - min_x) < 10 or (max_y - min_y) < 6:
        return None
    return (min_x + max_x) // 2, (min_y + max_y) // 2


def scan_light_center(width: int, height: int, rgb: bytes) -> Optional[Tuple[int, int]]:
    '''扫描近白/浅灰像素块中心（省略号按钮；Windows `_find_light_button_center`）。

    条件与 Windows 一致：r/g/b > 220 且两两差 < 15、命中 >=5、中心=包围盒中心。
    '''
    pts = []
    for y in range(height):
        for x in range(width):
            i = (y * width + x) * 3
            r, g, b = rgb[i], rgb[i + 1], rgb[i + 2]
            if r > 220 and g > 220 and b > 220:
                if abs(r - g) < 15 and abs(g - b) < 15:
                    pts.append((x, y))
    if len(pts) < 5:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2


def _capture(rt, region):
    try:
        w, h, raw = rt.x11.capture_rgb(region)
        return w, h, raw
    except Exception:
        return 0, 0, b''


def click_green_send_button(rt, rectangle, x_offset: int = 70,
                            y_offset: int = 42) -> bool:
    '''识别并点击评论区绿色发送按钮（对应 Windows 同名）。

    失败回退原坐标点击（Windows 同语义），返回 False。'''
    fallback = (rectangle.right - x_offset, rectangle.bottom - y_offset)
    regions = [
        (max(fallback[0] - 80, 0), max(fallback[1] - 45, 0), 170, 90),
        (max(rectangle.right - (x_offset + 150), 0),
         max(rectangle.bottom - (y_offset + 90), 0), 280, 170),
    ]
    for region in regions:
        w, h, raw = _capture(rt, region)
        c = scan_green_center(w, h, raw)
        if c is not None:
            rt.x11.click(region[0] + c[0], region[1] + c[1])
            return True
    rt.x11.click(fallback[0], fallback[1])
    return False


def click_gray_ellipsis_button(rt, rectangle, x_offset: int = 70,
                              y_offset: int = 33) -> bool:
    '''识别并点击灰色省略号按钮（对应 Windows 同名）。失败回退原坐标。'''
    fallback = (rectangle.right - x_offset, rectangle.bottom - y_offset)
    regions = [
        (max(fallback[0] - 80, 0), max(fallback[1] - 45, 0), 170, 90),
        (max(rectangle.right - (x_offset + 150), 0),
         max(rectangle.bottom - (y_offset + 90), 0), 280, 170),
    ]
    for region in regions:
        w, h, raw = _capture(rt, region)
        c = scan_light_center(w, h, raw)
        if c is not None:
            rt.x11.click(region[0] + c[0], region[1] + c[1])
            return True
    rt.x11.click(fallback[0], fallback[1])
    return False
