'''
pyweixin.linux.contacts
=======================
通讯录的只读枚举（**不点任何联系人的资料页、不发消息、不做增删**）。

通讯录是一个虚拟列表，结构是"分区头 + 条目"：

    群聊2 / 公众号、服务号36 / 企业微信联系人13 / 联系人275
    ↑ 分区头（数字是该区条目数）
    之后是该区的条目

分区头可以点击展开/收起（Windows 侧也是这么做的）。这里只做：
`展开分区 → 滚动采集 → 按名称去重 → 按分区切片`。
'''
from __future__ import annotations

import re
import time
from typing import Optional

from .scrolling import collect_by_scroll, ScrollStats

#: 分区头：`群聊2` / `联系人275` / `公众号、服务号36` / `企业微信联系人13`
SECTION_RE = re.compile(r'^(群聊|公众号、服务号|企业微信联系人|联系人)\s*(\d+)$')


def is_section_header(name: str) -> bool:
    return bool(SECTION_RE.match((name or '').strip()))


def section_kind(name: str) -> Optional[str]:
    m = SECTION_RE.match((name or '').strip())
    return m.group(1) if m else None


def slice_section(names: list[str], prefix: str) -> list[str]:
    '''从"分区头 + 条目"的扁平序列里切出某个分区。'''
    start = None
    for i, name in enumerate(names):
        if is_section_header(name) and section_kind(name) == prefix:
            start = i + 1
            continue
        if start is not None and is_section_header(name):
            return [n for n in names[start:i] if not is_section_header(n)]
    if start is None:
        return []
    return [n for n in names[start:] if not is_section_header(n)]


def find_section_header(container, prefix: str):
    for el in container.children():
        name = (el.window_text() or '').strip()
        if is_section_header(name) and section_kind(name) == prefix:
            return el
    return None


def is_collapsed(container, header) -> bool:
    '''分区头后面紧跟另一个分区头（或什么都没有）→ 视为收起。'''
    rows = container.children()
    # 不能按对象身份 index：children() 每次返回新包装对象
    target = (header.window_text() or '').strip()
    idx = next((i for i, el in enumerate(rows)
                if (el.window_text() or '').strip() == target), None)
    if idx is None:
        return True
    if idx + 1 >= len(rows):
        return True
    nxt = (rows[idx + 1].window_text() or '').strip()
    return is_section_header(nxt)


def expand_section(rt, container, prefix: str, settle: float = 0.5) -> bool:
    '''展开分区（已展开则不动）。返回是否执行了点击。'''
    header = find_section_header(container, prefix)
    if header is None:
        return False
    if not is_collapsed(container, header):
        return False
    rt.click_element(header)
    time.sleep(settle)
    return True


def collect_section(rt, container, prefix: str, *, max_screens: int = 5,
                    step: int = 3, expand: bool = True,
                    settle: float = 0.45) -> tuple[list[str], ScrollStats]:
    '''收集某个分区的条目名。'''
    if expand:
        expand_section(rt, container, prefix, settle=settle)
    names, stats = collect_by_scroll(rt, container, max_screens=max_screens,
                                     step=step, settle=settle, direction='down')
    return slice_section(names, prefix), stats


def collect_all(rt, container, *, max_screens: int = 5, step: int = 3,
                settle: float = 0.45) -> tuple[list[str], ScrollStats]:
    '''收集整个通讯录（所有分区），保留分区头，便于上层自己切。'''
    return collect_by_scroll(rt, container, max_screens=max_screens, step=step,
                             settle=settle, direction='down')
