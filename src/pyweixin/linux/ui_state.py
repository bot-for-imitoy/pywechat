'''面板状态的**可见语义判据**。

教训（2026-12-02）：`list '聊天成员'` 在面板**关闭**时 `kids` 仍是 10（列表常驻
无障碍树，只是不显示）。所以"节点数不变"≠"状态不变"，**不能用 kids 判断面板开没开**。
'''
from __future__ import annotations

from typing import Iterable

#: 面板专属的可见控件名（出现任意一个就算打开）
PANEL_MARKERS = ('移出', '添加', '聊天成员', '群公告', '群设置', '转让群主', '解散群聊')


def chat_info_panel_open(named_items: Iterable) -> bool:
    '''聊天信息面板是否**已打开**。

    :param named_items: 可见且有名字的节点，元素可为 `str`、`Node`（取 `.name`）
        或 `(role, name)` 元组
    '''
    for item in named_items:
        name = item if isinstance(item, str) else (
            getattr(item, 'name', None) or (item[1] if isinstance(item, tuple) else ''))
        if (name or '').strip() in PANEL_MARKERS:
            return True
    return False
