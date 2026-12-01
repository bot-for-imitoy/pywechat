'''
pyweixin.linux.actions
======================
消息级动作：引用回复、转发。

两者都是"右键菜单 + 弹层/选择器"的组合，菜单文案随语言变化，
所以文案集中放在 `empirical.MENU_*`，这里只做匹配。

失败语义统一用 `ActionError`（带 `kind`）：

* ``quote_target_missing``：会话里找不到要引用的那条消息
* ``menu_missing``：右键菜单里没有"引用/转发"
* ``picker_missing``：转发选择器没出现
* ``target_missing``：选择器里找不到目标会话
* ``send_failed``：回读不到发送结果
'''
from __future__ import annotations

import time
from typing import Iterable, Optional, Sequence

from . import empirical, menu as menu_mod


class ActionError(RuntimeError):
    kind = 'action_error'

    def __init__(self, message: str, kind: Optional[str] = None):
        if kind:
            self.kind = kind
        super().__init__(f'[{self.kind}] {message}')

    def to_dict(self) -> dict:
        return {'kind': self.kind, 'message': str(self)}


def _find_message_element(rt, text: str):
    '''在当前会话消息列表里找包含 `text` 的那一条（取最后一条匹配）。'''
    target = (text or '').strip()
    if not target:
        return None
    hits = [el for el in rt.message_elements()
            if target in (el.window_text() or '')]
    return hits[-1] if hits else None


def _find_menu_item(rt, names: Sequence[str], timeout: float = 2.0,
                    interval: float = 0.1):
    deadline = time.time() + timeout
    while time.time() < deadline:
        for el in rt.app_elements():
            if el.role in ('menu item', 'list item') and el.is_visible():
                if (el.window_text() or '').strip() in names:
                    return el
        time.sleep(interval)
    return None


def _right_click_message(rt, element) -> None:
    rect = element.rectangle()
    element.right_click_input(coords=(rect.left + 80, rect.top + 20))


def reply_with_quote(rt, friend: str, quote_text: str, reply_messages: Sequence[str],
                     *, timeout: float = 2.0, verify: bool = True) -> dict:
    '''引用 `quote_text` 那条消息并回复。'''
    policy = rt.config.policy
    name = policy.allow.check(friend)
    messages = [m for m in (reply_messages or []) if str(m).strip()]
    if not messages:
        raise ActionError('reply_messages 不能为空', kind='empty_message')
    if policy.dry_run:
        policy.audit.record('reply_with_quote', name, text='|'.join(messages),
                            dry_run=True, ok=True, note=quote_text[:20])
        return {'friend': name, 'quote': quote_text, 'messages': messages,
                'dry_run': True}

    rt.require_login()
    rt.open_chat(name)
    current = rt.current_chat()
    if current and current.strip() != name:
        raise ActionError(f'当前会话是 {current!r}，与目标 {name!r} 不一致',
                          kind='wrong_chat')

    element = _find_message_element(rt, quote_text)
    if element is None:
        raise ActionError(f'找不到要引用的消息：{quote_text[:30]!r}',
                          kind='quote_target_missing')

    # 走 menu 模块：右键气泡 → AT-SPI 找"引用" → 单次点击（安全白名单内）
    try:
        items = menu_mod.open_message_menu(rt, element, timeout=timeout)
        target = menu_mod.find(items, '引用')
        menu_mod.click(rt, target)
    except menu_mod.MenuError as exc:
        raise ActionError(f'引用菜单操作失败：{exc}', kind='menu_missing') from exc
    time.sleep(0.4)

    policy.rate.acquire()
    for text in messages:
        rt.focus_input()
        rt.paste_text(text)
        rt.key('Return')
        time.sleep(0.6)
    rt.dismiss_error_dialog()

    if verify:
        recent = rt.read_messages(8)
        blob = '\n'.join(getattr(m, 'content', '') or '' for m in recent)
        if not all(m[:20] in blob for m in messages):
            raise ActionError('引用回复没有出现在会话里', kind='send_failed')
    policy.audit.record('reply_with_quote', name, text='|'.join(messages),
                        dry_run=False, ok=True, note=quote_text[:20])
    return {'friend': name, 'quote': quote_text, 'messages': messages,
            'dry_run': False}


def forward_message(rt, source: str, target: str, quote_text: str,
                    *, timeout: float = 3.0, verify: bool = True) -> dict:
    '''把 `source` 会话里的一条消息转发给 `target`（当前只支持文本）。'''
    policy = rt.config.policy
    src = policy.allow.check(source)
    dst = policy.allow.check(target)
    if policy.dry_run:
        policy.audit.record('forward_message', dst, text=quote_text,
                            dry_run=True, ok=True, note=f'from={src}')
        return {'source': src, 'target': dst, 'quote': quote_text, 'dry_run': True}

    rt.require_login()
    rt.open_chat(src)
    element = _find_message_element(rt, quote_text)
    if element is None:
        raise ActionError(f'源会话里找不到消息：{quote_text[:30]!r}',
                          kind='quote_target_missing')
    _right_click_message(rt, element)
    time.sleep(0.3)
    menu = _find_menu_item(rt, empirical.MENU_FORWARD, timeout=timeout)
    if menu is None:
        menu_mod.dismiss(rt)
        raise ActionError('右键菜单里没有"转发"', kind='menu_missing')
    rt.click_element(menu)
    time.sleep(0.6)

    # 选择器：一般会自动聚焦搜索框
    rt.type_text(dst)
    time.sleep(0.8)
    candidates = [el for el in rt.app_elements()
                  if el.role == 'list item' and el.is_visible()
                  and (el.window_text() or '').strip() == dst]
    if not candidates:
        menu_mod.dismiss(rt)
        raise ActionError(f'转发选择器里找不到 {dst!r}', kind='target_missing')
    rt.click_element(candidates[0])
    time.sleep(0.3)
    send_btn = [el for el in rt.app_elements()
                if el.role in ('push button', 'button') and el.is_visible()
                and (el.window_text() or '').strip() in empirical.MENU_SEND]
    if not send_btn:
        raise ActionError('转发选择器里没有"发送"按钮', kind='picker_missing')
    rt.click_element(send_btn[0])
    time.sleep(0.8)
    rt.dismiss_error_dialog()

    policy.rate.acquire()
    if verify:
        rt.open_chat(dst)
        recent = rt.read_messages(5)
        blob = '\n'.join(getattr(m, 'content', '') or '' for m in recent)
        if quote_text[:20] not in blob:
            raise ActionError('转发后没有在目标会话里看到该消息', kind='send_failed')
    policy.audit.record('forward_message', dst, text=quote_text,
                        dry_run=False, ok=True, note=f'from={src}')
    return {'source': src, 'target': dst, 'quote': quote_text, 'dry_run': False}
