'''
pyweixin.linux.sessions
=======================
会话列表相关的**纯逻辑**：dump、筛选、未读汇总、查找。

这里只处理 `ChatRow`（已解析的会话行），不碰 UI —— UI 读取在
`linux_auto.session_rows()`，格式解析在 `empirical.parse_chat_row`。
这样"读 UI / 解析文本 / 业务筛选"三层可以分别测试。
'''
from __future__ import annotations

from typing import Iterable, Optional, Sequence

from .empirical import RECENT_WINDOWS, classify_ts
from .models import ChatRow


def dump_sessions(rows: Iterable[ChatRow], chat_only: bool = False
                  ) -> list[tuple[str, str, str]]:
    '''返回 ``[(名称, 最后聊天时间, 最后聊天内容)]``。

    与 Windows `Messages.dump_sessions` 的返回结构一致。
    :param chat_only: 只要"有消息"的会话（预览非空）
    '''
    out = []
    for row in rows:
        if chat_only and not row.preview.strip():
            continue
        out.append((row.name, row.ts, row.preview))
    return out


def dump_recent_sessions(rows: Iterable[ChatRow], recent: str = 'Today',
                         chat_only: bool = False) -> list[tuple[str, str, str]]:
    '''按时间窗口筛选会话。

    :param recent: ``Today`` / ``Yesterday`` / ``Week`` / ``Month`` / ``Year``
    '''
    window = RECENT_WINDOWS.get(str(recent))
    if window is None:
        raise ValueError(f'recent 只支持 {sorted(RECENT_WINDOWS)}，收到 {recent!r}')
    out = []
    for row in rows:
        if chat_only and not row.preview.strip():
            continue
        if classify_ts(row.ts) in window:
            out.append((row.name, row.ts, row.preview))
    return out


def find_session_row(rows: Iterable[ChatRow], friend: str) -> Optional[ChatRow]:
    '''在会话行里按名称精确查找（忽略首尾空白）。'''
    target = (friend or '').strip()
    if not target:
        return None
    for row in rows:
        if row.name.strip() == target:
            return row
    return None


def unread_rows(rows: Iterable[ChatRow], include_muted: bool = False
                ) -> list[ChatRow]:
    '''筛出有未读的会话。

    :param include_muted: 是否把"消息免打扰"的会话也算进来（默认不算）
    '''
    out = []
    for row in rows:
        if row.unread <= 0:
            continue
        if row.muted and not include_muted:
            continue
        out.append(row)
    return out


def total_unread(rows: Iterable[ChatRow], include_muted: bool = False) -> int:
    '''未读总数。**没有未读时返回 0，不是 None**（与 Windows 一致）。'''
    return sum(r.unread for r in unread_rows(rows, include_muted=include_muted))


def unread_summary(rows: Iterable[ChatRow], include_muted: bool = False
                   ) -> dict[str, int]:
    '''``{会话名: 未读数}``，供 `check_new_messages` / 监听使用。'''
    return {r.name: r.unread for r in unread_rows(rows, include_muted=include_muted)}


def signatures(rows: Sequence[ChatRow]) -> dict[str, tuple]:
    '''会话行的"指纹"，用于监听时做 diff。

    指纹包含未读数与预览文本：任一变化都说明有新消息。
    '''
    return {r.name: (r.unread, r.preview, r.ts) for r in rows}


def diff_signatures(old: dict[str, tuple], new: dict[str, tuple]) -> dict[str, int]:
    '''比较两次指纹，返回 ``{会话名: 新增未读数}``。

    规则：新出现的会话按全部未读算；已有会话按未读增量算；
    预览变了但未读没变（例如自己刚发完消息）记为 1，便于上层感知"有变化"。
    '''
    changed: dict[str, int] = {}
    for name, sig in new.items():
        prev = old.get(name)
        if prev is None:
            if sig[0] > 0:
                changed[name] = sig[0]
            continue
        delta = sig[0] - prev[0]
        if delta > 0:
            changed[name] = delta
        elif sig[1] != prev[1] and sig[0] > 0:
            changed[name] = sig[0]
    return changed
