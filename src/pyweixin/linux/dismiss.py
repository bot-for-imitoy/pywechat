'''
pyweixin.linux.dismiss
======================
**受控关闭**：关菜单/面板/弹层的唯一合法方式。

## 为什么有这个模块

2026-12-01 事故：为了关掉设置面板，我按了 `ctrl+w` —— 在微信里它是**退出登录**，
直接弹出 282×170「确定退出登录」确认框。之前只把 `Esc` 写进禁止清单，于是换了个
快捷键，**绕过了规则的本意**。

> 规则要写成原则，不是黑名单。
> **真正禁止的是：用"猜测的方式"去操作一个没验证过的控件。**
> `Esc` 只是当时发现的那一个例子。

## 硬规则（本模块强制）

1. **禁止任何键盘快捷键**用于关闭/取消/确认。
   已知危险：`Esc`（弹退出框）、`ctrl+w`（退出登录）、`ctrl+q`、`alt+f4`。
   以后发现新的也一律禁止 —— 白名单不是按名字列，是按"是不是有名字的控件"判。
2. 关闭只能通过**有名字的控件**：面板右上角 `button '关闭'`、
   再点一次同一个入口按钮（幂等）、或点菜单外空白。
3. **操作前先断言干净状态**（`assert_clean_state`）——
   否则你测到的是上一步的残骸。这是 2026-12-01 反复踩的坑。
'''
from __future__ import annotations

import time
from typing import Optional

#: 已知会触发退出登录/关闭的**危险快捷键**（一律禁止，且不许以任何形式按下）
DANGEROUS_KEYS = ('Escape', 'ESC', 'esc',
                  'ctrl+w', 'ctrl+q', 'ctrl+W', 'ctrl+Q',
                  'alt+f4', 'alt+F4', 'super+q')

#: 关闭面板时可用的控件名（按优先级）
CLOSE_BUTTON_NAMES = ('关闭', 'Close')

#: 已知的「危险对话框」标识：出现即熔断，只点「取消」，绝不点「确定」
DANGER_DIALOG_MARKERS = ('退出登录', '确定退出登录', '清空聊天记录', '删除')
DANGER_DIALOG_CANCEL = '取消'


class DismissError(RuntimeError):
    kind = 'dismiss_error'

    def __init__(self, message: str, kind: Optional[str] = None):
        if kind:
            self.kind = kind
        super().__init__(f'[{self.kind}] {message}')


def _named_buttons(rt, names, *, box=None):
    """按名字找可见按钮，返回 [(name, x, y, w, h)]。"""
    out = []
    for el in rt.app_elements():
        try:
            if not el.is_visible():
                continue
            if (el.role or '') not in ('button', 'push button'):
                continue
            name = (el.window_text() or '').strip()
            if name not in names:
                continue
            r = el.rectangle()
            if r.width <= 0:
                continue
            if box is not None:
                x1, y1, x2, y2 = box
                if not (x1 <= r.left <= x2 and y1 <= r.top <= y2):
                    continue
            out.append((name, r.left, r.top, r.width, r.height))
        except Exception:
            continue
    return out


def danger_dialog_open(rt) -> Optional[str]:
    """当前是否出现危险对话框（退出登录等）。返回命中的标识，否则 None。"""
    names = set()
    for el in rt.app_elements():
        try:
            if el.is_visible() and (el.window_text() or '').strip():
                names.add((el.window_text() or '').strip())
        except Exception:
            continue
    # 典型特征：同时有「确定」和「取消」，且文案里有危险词
    if '确定' in names and '取消' in names:
        for marker in DANGER_DIALOG_MARKERS:
            if any(marker in n for n in names):
                return marker
        return '确定/取消'
    return None


def cancel_danger_dialog(rt, *, settle: float = 1.2) -> bool:
    """只点「取消」关掉危险对话框。**绝不点确定、绝不按 Esc。**"""
    hit = _named_buttons(rt, (DANGER_DIALOG_CANCEL,))
    if not hit:
        return False
    _n, x, y, w, h = hit[0]
    rt.x11.click(x + w // 2, y + h // 2)
    time.sleep(settle)
    return True


def assert_clean_state(rt, *, where: str = '', max_cancel: int = 3) -> dict:
    """断言当前是「干净状态」：无危险对话框、无残留菜单。

    有危险对话框 → 点「取消」清掉（最多 `max_cancel` 次）；
    清不掉就抛错，**绝不带着残留状态继续操作**。

    :return: {'cancelled': n, 'menus': 0}
    """
    from . import menu as menu_mod

    cancelled = 0
    while cancelled < max_cancel:
        marker = danger_dialog_open(rt)
        if marker is None:
            break
        if not cancel_danger_dialog(rt):
            raise DismissError(
                f'{where}: 检测到危险对话框 {marker!r} 但找不到「取消」按钮，停止操作',
                kind='stuck_dialog')
        cancelled += 1

    marker = danger_dialog_open(rt)
    if marker is not None:
        raise DismissError(
            f'{where}: 危险对话框 {marker!r} 清不掉（已尝试 {cancelled} 次），停止操作',
            kind='stuck_dialog')

    # 残留菜单：用点空白关（menu.dismiss 内部不用 Esc）
    if menu_mod.menu_open():
        menu_mod.dismiss(rt)

    return {'cancelled': cancelled, 'menus': 0}


def close_panel(rt, *, title: Optional[str] = None,
                settle: float = 1.2) -> bool:
    """关闭面板：优先点面板右上角 `button '关闭'`。

    `title` 给定时，只认落在该面板窗口内的关闭按钮（避免点成主窗口的关闭）。
    找不到关闭按钮就返回 False（调用方决定是否降级），**不按任何键**。
    """
    box = None
    if title is not None:
        for el in rt.app_elements():
            try:
                if el.is_visible() and (el.role or '') == 'frame' \
                        and (el.window_text() or '').strip() == title:
                    r = el.rectangle()
                    box = (r.left, r.top, r.left + r.width, r.top + r.height)
                    break
            except Exception:
                continue
        if box is None:
            return False

    hits = _named_buttons(rt, CLOSE_BUTTON_NAMES, box=box)
    if not hits:
        return False
    _n, x, y, w, h = hits[0]
    rt.x11.click(x + w // 2, y + h // 2)
    time.sleep(settle)
    return True
