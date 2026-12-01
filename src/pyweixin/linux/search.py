'''
pyweixin.linux.search
=====================
聊天记录搜索（**只搜索，不点结果**）。

为什么这么保守：搜索结果里的每一条都指向一个会话，点下去就会打开它。
在"未批准会话不得打开"的前提下，自动点结果等于擅自开聊天。

所以本模块只做：

    定位顶部搜索框 → 确认焦点真的在搜索框（AT-SPI FOCUSED）→ 输入关键字
    → 等结果 → 读取可见结果 → Esc 关闭

**不会按回车、不会点任何结果、不会切换会话。**

安全前提：输入前必须确认焦点在搜索框。确认不了就抛 `SearchUnsafe`，
绝不"盲敲" —— 万一焦点还在聊天输入框，虽然不会发送（没按回车），
但会把文字留在输入框里，属于脏状态。
'''
from __future__ import annotations

import time
from typing import Optional

from . import empirical


class SearchError(RuntimeError):
    kind = 'search_error'

    def __init__(self, message: str, kind: Optional[str] = None):
        if kind:
            self.kind = kind
        super().__init__(f'[{self.kind}] {message}')


class SearchUnsafe(SearchError):
    kind = 'unsafe_focus'

    def __init__(self, message: str):
        super().__init__(message, kind='unsafe_focus')


SEARCH_NAMES = ('搜索', 'Search', '搜尋')


def _clear_search_box(rt) -> bool:
    """清空搜索框并收起搜索面板：点「清空」按钮。

    **不按 Esc** —— 实测 Esc 在微信里会叠出「确定退出登录」框
    （见 docs/MENU-MAP.md 危险快捷键）。找不到「清空」按钮就返回 False，
    由调用方决定，绝不退化成按键盘。
    """
    for el in rt.app_elements():
        try:
            if not el.is_visible():
                continue
            if (el.role or '') not in ('button', 'push button'):
                continue
            if (el.window_text() or '').strip() != '清空':
                continue
            r = el.rectangle()
            if r.width <= 0:
                continue
            rt.x11.click(r.left + r.width // 2, r.top + r.height // 2)
            return True
        except Exception:
            continue
    return False


def _search_box(rt):
    from ..Uielements import Main_window
    criterion = dict(Main_window.Search)
    spec = rt.client.main_window().child_window(**criterion)
    if not spec.exists(timeout=2):
        # 退回"按名字找 text/entry 角色"
        for el in rt.app_elements():
            if el.role in ('text', 'entry') and (el.window_text() or '').strip() in SEARCH_NAMES:
                return el
        raise SearchError('找不到顶部搜索框', kind='no_search_box')
    return spec


def _focused_element():
    try:
        from .auto import _utils_get_focused_element
        return _utils_get_focused_element()
    except Exception:
        return None


def _focused_name(rt) -> Optional[str]:
    el = _focused_element()
    return (el.window_text() or '').strip() if el is not None else None


def _focus_is_on_box(box_rect) -> bool:
    """焦点是否落在搜索框上。

    实测：点击搜索框后，AT-SPI 的 FOCUSED 落在它的**容器**（filler）上，
    容器名字为空但矩形包住搜索框。所以除了比名字，还要比矩形包含关系。
    """
    el = _focused_element()
    if el is None:
        return False
    name = (el.window_text() or '').strip()
    if name in SEARCH_NAMES:
        return True
    try:
        rect = el.rectangle()
    except Exception:
        return False
    cx = box_rect.left + box_rect.width // 2
    cy = box_rect.top + box_rect.height // 2
    return (rect.left <= cx < rect.left + rect.width
            and rect.top <= cy < rect.top + rect.height)


def search(rt, keyword: str, number: int = 10, *, with_content: bool = True,
           settle: float = 1.0) -> list[dict]:
    '''在顶部搜索框里搜索关键字，返回可见结果（**不点开任何结果**）。

    :return: ``[{'name': 结果文本, 'role': 'list item'}]``
    '''
    text = (keyword or '').strip()
    if not text:
        raise SearchError('keyword 不能为空', kind='empty_keyword')

    box = _search_box(rt)
    try:
        box_rect = box.rectangle()
    except Exception:
        box_rect = getattr(box, 'resolve', lambda: box)().rectangle()
    box.click_input()
    time.sleep(0.4)

    if not _focus_is_on_box(box_rect):
        # 焦点不在搜索框：放弃输入（不按 Esc，见 dismiss 模块的说明）
        raise SearchUnsafe(
            f'无法确认焦点在搜索框（当前焦点：{_focused_name(rt)!r}），已放弃输入')

    rt.paste_text(text)          # 不用 Enter：回车会"选中第一个结果"从而打开会话
    time.sleep(settle)

    rows = []
    for el in rt.app_elements():
        if el.role in ('list item', 'menu item') and el.is_visible():
            name = (el.window_text() or '').strip()
            if not name or name == text:
                continue
            rows.append({'name': name, 'role': el.role})
            if len(rows) >= number:
                break

    # 关掉搜索面板：点「清空」按钮，**不按 Esc**（Esc 会叠出退出登录框）
    _clear_search_box(rt)
    time.sleep(0.3)
    return rows
