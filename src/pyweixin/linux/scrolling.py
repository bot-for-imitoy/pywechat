'''
pyweixin.linux.scrolling
========================
虚拟列表的"滚动采集"：滚动 → 等重绘 → 收集 → 按签名去重 → 回顶部。

微信的会话/通讯录/消息列表都是虚拟列表，只渲染可见项。想在 Linux 上"导出全部"
只能靠滚动，而滚动有两个坑：

1. **重绘有延迟**：滚完立刻读会读到旧的一屏；
2. **边界会重复**：相邻两屏通常有 1-2 行重叠。

所以这里用"名称 + 位置"做签名去重，并记录**每屏行数**与**新增/重复计数**，
方便判断步长是否合适（这是 S3 需要长期调的参数）。

只读：不点击任何列表项，只滚轮。
'''
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable, Iterable, Optional


@dataclass
class ScrollStats:
    '''一次采集的统计，用于调参和回归。'''

    screens: int = 0
    rows_per_screen: list[int] = field(default_factory=list)
    added: int = 0
    duplicates: int = 0
    expected: int = 0        # 分区头声明的条目数（0=未知）
    stopped_reason: str = ''

    @property
    def avg_rows(self) -> float:
        return sum(self.rows_per_screen) / len(self.rows_per_screen) \
            if self.rows_per_screen else 0.0

    def to_dict(self) -> dict:
        return {'screens': self.screens, 'rows_per_screen': self.rows_per_screen,
                'avg_rows': round(self.avg_rows, 1), 'added': self.added,
                'duplicates': self.duplicates, 'expected': self.expected,
                'stopped_reason': self.stopped_reason}


def _fresh(container):
    """定位器就重新解析；已解析元素原样返回（它自己无法刷新）。"""
    if hasattr(container, 'resolve'):
        try:
            return container.resolve()
        except Exception:
            return container
    return container


def _rows(container) -> list:
    return _fresh(container).children()


def _center(element) -> tuple[int, int]:
    rect = _fresh(element).rectangle()
    return rect.left + rect.width // 2, rect.top + rect.height // 2


def scroll_by(rt, element, clicks: int) -> None:
    '''在元素中心滚动。clicks>0 向上，<0 向下。'''
    x, y = _center(element)
    rt.x11.scroll(x, y, clicks)


def scroll_to_top(rt, container, *, clicks: int = 40, settle: float = 0.35) -> None:
    '''把列表滚回顶部（多滚一些，幂等）。'''
    try:
        scroll_by(rt, container, clicks)
        time.sleep(settle)
    except Exception:
        pass


def scroll_to_bottom(rt, container, *, clicks: int = 40, settle: float = 0.35) -> None:
    try:
        scroll_by(rt, container, -clicks)
        time.sleep(settle)
    except Exception:
        pass


def collect_by_scroll(rt, container, *, max_screens: int = 5, step: int = 3,
                      key: Optional[Callable] = None,
                      settle: float = 0.45,
                      restore_top: bool = True,
                      direction: str = 'up') -> tuple[list[str], ScrollStats]:
    '''在 `container` 里向上滚动采集名称。

    :param max_screens: 最多滚多少屏（不含首屏）
    :param step: 每屏滚几格（滚轮 click 数）
    :param key: 取名称的函数，默认 ``el.window_text()``
    :param direction: ``up``（消息历史，往前翻）或 ``down``（通讯录，往后翻）
    :return: (去重后的名称列表（按出现顺序）, 统计)
    '''
    key = key or (lambda el: (el.window_text() or '').strip())
    names: list[str] = []
    seen: set[str] = set()
    stats = ScrollStats()

    def absorb() -> int:
        rows = [el for el in _rows(container)]
        stats.rows_per_screen.append(len(rows))
        added = 0
        for el in rows:
            name = key(el)
            if not name:
                continue
            if name in seen:
                stats.duplicates += 1
                continue
            seen.add(name)
            names.append(name)
            added += 1
        stats.added += added
        return added

    signed = step if direction == 'up' else -step
    absorb()
    for _ in range(max_screens):
        before = len(names)
        scroll_by(rt, container, signed)
        time.sleep(settle)
        absorb()
        stats.screens += 1
        if len(names) == before:
            stats.stopped_reason = 'no_new'
            break
    else:
        stats.stopped_reason = 'max_screens'

    if restore_top:
        # 多滚一些确保回到起始位置；这步不影响结果，失败也不影响采集
        try:
            scroll_by(rt, container,
                      (step if direction == 'down' else -step) * (stats.screens + 2))
            time.sleep(settle)
        except Exception:
            pass
    return names, stats


def tail_signature(names: Iterable[str], size: int = 3) -> tuple[str, ...]:
    '''取末尾 N 个名称做签名（用于判断"到底了没"）。'''
    seq = list(names)
    return tuple(seq[-size:])


def merge_overlap(acc: list[str], new: list[str], max_overlap: int = 40) -> list[str]:
    '''把"下一屏"合并进"已采集"，自动去掉重叠部分。

    消息列表里**同名消息很常见**（比如连发两条"好的"），所以不能按名字全局去重，
    只能按"上一屏末尾 == 下一屏开头"的最长重叠来拼接。
    '''
    if not acc:
        return list(new)
    if not new:
        return acc
    limit = min(len(acc), len(new), max_overlap)
    for size in range(limit, 0, -1):
        if acc[-size:] == new[:size]:
            return acc + new[size:]
    return acc + list(new)
