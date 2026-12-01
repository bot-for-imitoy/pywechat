'''面板状态的**可见语义判据**。

教训（2026-12-02）：`list '聊天成员'` 在面板**关闭**时 `kids` 仍是 10（列表常驻
无障碍树，只是不显示）。所以"节点数不变"≠"状态不变"，**不能用 kids 判断面板开没开**。
'''
from __future__ import annotations

import time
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


class PanelNotOpened(RuntimeError):
    '''`聊天信息` 面板在超时内没有打开（**抛异常而不是返回 False**）。'''


def open_chat_info(bot, timeout: float = 12.0) -> float:
    '''打开「聊天信息」面板，返回**实际耗时（秒）**；失败抛 :class:`PanelNotOpened`。

    实测（2026-12-02，群聊(8)）：
    * **单次点击无效**（轮询 4.7s 仍 False）；
    * `move(按钮中心) -> sleep 0.3 -> click` **可以打开**（与右键菜单需悬停同族）；
    * 关闭：再点一次按钮，判据变 False。

    计时说明：每次判断都要取一次全树快照（2.5–3s），所以**轮询粒度很粗**，
    真实耗时以本函数返回的 wall-clock 为准（可能与"理论超时"差 2–3 倍）。
    '''
    t0 = time.monotonic()
    session = bot.backend.session

    def _named(snap):
        return [(n.role, n.name or '') for n in snap.iter_nodes()
                if n.visible and (n.name or '').strip()]

    def _snap():
        app = bot.backend.desktop().app_name()
        session.invalidate()
        return session.snapshot(app, force=True)

    snap = _snap()
    btn = next((n for n in snap.iter_nodes()
                if n.role in ('button', 'push button') and (n.name or '') == '聊天信息'
                and n.visible), None)
    if btn is None:
        raise PanelNotOpened('找不到「聊天信息」按钮（会话是否已打开？）')
    cx, cy = btn.rect.center
    bot.backend.x11.move(cx, cy)          # 必须 hover，否则点击无效（实测）
    time.sleep(0.3)
    bot.backend.x11.click(cx, cy)
    last = None
    while time.monotonic() - t0 < timeout:
        snap = _snap()
        last = _named(snap)
        if chat_info_panel_open(last):
            return round(time.monotonic() - t0, 2)
    raise PanelNotOpened(
        f'点击后 {timeout:.0f}s 内面板未打开（判据=可见语义项；'
        f'最后 named={0 if last is None else len(last)} 个）')
