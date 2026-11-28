'''
pyweixin.linux.history
======================
历史消息滚动原型（`pull_messages` / `dump_chat_history` 的共用内核）。

消息列表也是虚拟列表：只渲染可见项。所以"往上读历史"只能：

    滚上去 → 等重绘 → 读当前一屏 → 与已采集序列做**重叠合并** → 重复

为什么不用名字去重：消息正文重复很常见（连发两条"好的"），名字去重会丢消息。
这里用 `scrolling.merge_overlap` 做"末尾 == 开头"的最长重叠拼接。

只读：只滚动，不点击任何消息。
'''
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

from .empirical import TIME_ONLY, classify_text
from .scrolling import merge_overlap, scroll_by


@dataclass
class HistoryStats:
    screens: int = 0
    rows_per_screen: list[int] = field(default_factory=list)
    added: int = 0
    stopped_reason: str = ''

    def to_dict(self) -> dict:
        return {'screens': self.screens, 'rows_per_screen': self.rows_per_screen,
                'added': self.added, 'stopped_reason': self.stopped_reason}


def _read_screen(container) -> list[str]:
    if hasattr(container, 'resolve'):
        try:
            container = container.resolve()
        except Exception:
            pass
    out = []
    for el in container.children():
        name = (el.window_text() or '').strip()
        if not name or TIME_ONLY.match(name):
            continue
        out.append(name)
    return out


def collect_history(rt, container, *, max_screens: int = 5, step: int = 3,
                    settle: float = 0.5,
                    restore_bottom: bool = True) -> tuple[list[str], HistoryStats]:
    '''向上滚动采集消息（按时间正序返回：最旧 → 最新）。'''
    stats = HistoryStats()
    acc = _read_screen(container)
    stats.rows_per_screen.append(len(acc))

    for _ in range(max_screens):
        before = len(acc)
        scroll_by(rt, container, step)         # 向上
        time.sleep(settle)
        screen = _read_screen(container)
        stats.rows_per_screen.append(len(screen))
        # 向上滚：新读出的是"更旧的一屏"，要前置拼接
        acc = merge_overlap(screen, acc)
        stats.screens += 1
        stats.added += len(acc) - before
        if len(acc) == before:
            stats.stopped_reason = 'no_new'
            break
    else:
        stats.stopped_reason = 'max_screens'

    if restore_bottom:
        try:
            scroll_by(rt, container, -step * (stats.screens + 2))
            time.sleep(settle)
        except Exception:
            pass
    return acc, stats


def to_messages(names: list[str], limit: Optional[int] = None) -> list[dict]:
    '''把采集到的文本行转成消息 dict（类型按前缀推断，发送者未知）。'''
    rows = names[-limit:] if limit else names
    return [{'content': n, 'type': classify_text(n), 'sender': None, 'role': 'list item'}
            for n in rows]
