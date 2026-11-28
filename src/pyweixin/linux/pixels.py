'''
pyweixin.linux.pixels
=====================
消息方向判定（对应 Windows `Tools.is_my_bubble`）。

**重要事实：Windows 自己也是"截图看头像"，不是读 UIA 属性。**
`Tools.is_my_bubble` 的做法是：把消息项截图，取最左侧 65px，统计"既不像深色背景
也不像浅色背景"的像素数；超过阈值就认为左侧有头像 → 对方发的；否则是自己发的。
（超长消息 top<0 时改判右侧绿色像素。）

所以 Linux 侧不是"退化实现"，而是**用同一套启发式**，只是截图从
`pyautogui.screenshot` 换成 `ffmpeg x11grab` 的 RGB24 直出。
判定逻辑放在 `empirical.is_self_bubble_from_pixels`（纯函数、可离线单测），
本模块只负责"取像素"。

依赖：**不引入 Pillow**。ffmpeg 直接输出 rawvideo/rgb24。
'''
from __future__ import annotations

from typing import Any, Optional, Union

from . import empirical

Rect = tuple  # (x, y, w, h)


def _rect_of(target: Any) -> Optional[Rect]:
    '''从 LinuxElement / Rect / 四元组里取出 (x, y, w, h)。'''
    if target is None:
        return None
    if isinstance(target, (tuple, list)) and len(target) == 4:
        return tuple(int(v) for v in target)
    rect = getattr(target, 'rectangle', None)
    if callable(rect):
        r = rect()
        return (r.left, r.top, r.width, r.height)
    node = getattr(target, 'node', None)
    if node is not None:
        return (node.x, node.y, node.w, node.h)
    return None


def direction_from_rgb(width: int, height: int, raw: bytes,
                       left_width: int = empirical.BUBBLE_LEFT_WIDTH,
                       threshold: int = empirical.BUBBLE_THRESHOLD) -> Optional[bool]:
    '''从 RGB24 字节流判定方向。True=自己 / False=对方 / None=证据不足。'''
    if width <= 0 or height <= 0 or len(raw) < width * height * 3:
        return None
    need = width * height
    pixels = [(raw[i * 3], raw[i * 3 + 1], raw[i * 3 + 2]) for i in range(need)]
    return empirical.is_self_bubble_from_pixels(
        pixels, width, height, left_width=left_width, threshold=threshold)


def is_my_bubble(x11, target: Any, left_width: int = empirical.BUBBLE_LEFT_WIDTH,
                 threshold: int = empirical.BUBBLE_THRESHOLD,
                 scale: int = 2) -> Optional[bool]:
    '''判定一条消息是否自己发的。

    :param x11: `platform.linux.X11` 实例
    :param target: `LinuxElement`、`Rect` 或 `(x, y, w, h)`
    :param scale: 截图降采样倍数（2 或 4 足够，能显著减少像素比较量）
    :return: True=自己 / False=对方 / None=无法判定（矩形为空、截图失败等）
    '''
    rect = _rect_of(target)
    if not rect or rect[2] <= 0 or rect[3] <= 0:
        return None
    width, height, raw = x11.capture_rgb(rect, scale=scale)
    if not raw:
        return None
    return direction_from_rgb(width, height, raw, left_width=left_width,
                              threshold=threshold)
