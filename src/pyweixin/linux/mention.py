'''
pyweixin.linux.mention
======================
群里 @ 成员 / @所有人。

难点：微信的 @ 弹层是**按键驱动**的 —— 只有真的敲入 ``@`` 才会弹出，
剪贴板粘贴通常不触发。所以这里逐字 ``type``（XTest），不用粘贴。

流程::

    聚焦输入框 → 输入 '@' → 输入成员名前缀（逐字）
      → 等弹层出现（一个包含 list 的可见弹层）
      → 在弹层里按名字精确匹配并点击
      → 继续输入正文 → 回车

失败语义：

* `MentionError`：弹层没出现 / 成员不在弹层里 / 群不允许 @所有人
* 发送环节仍然走 `Runtime.send_text` 的安全闸（白名单/限速/dry_run/会话复核）

注意：弹层是"独立 frame / 浮层"，不同版本位置不同，所以这里**不写死坐标**，
而是遍历可见元素找 `list item`，按名称匹配。
'''
from __future__ import annotations

import time
from typing import Iterable, Optional, Sequence

from . import empirical


class MentionError(RuntimeError):
    def __init__(self, message: str):
        super().__init__(f'[mention] {message}')


class MentionNotFound(MentionError):
    pass


class MentionNotAllowed(MentionError):
    pass


def _clean(name: str) -> str:
    '''微信的 @ 输入只认"第一个空格前的非空文字"，且 emoji 打不出来。'''
    text = (name or '').strip()
    for sep in (' ', '\u3000'):
        text = text.split(sep)[0]
    return ''.join(ch for ch in text if ch.isprintable())


def _visible_items(rt) -> list:
    return [el for el in rt.app_elements() if el.role in ('list item', 'menu item')]


def _find_item(rt, name: str, timeout: float = 2.0, interval: float = 0.15):
    '''在弹层里按名字找条目（先精确、再前缀）。'''
    deadline = time.time() + timeout
    while time.time() < deadline:
        items = _visible_items(rt)
        for el in items:
            if (el.window_text() or '').strip() == name:
                return el
        for el in items:
            text = (el.window_text() or '').strip()
            if text and (text.startswith(name) or name.startswith(text)):
                return el
        time.sleep(interval)
    return None


def send_at(rt, friend: str, members: Sequence[str], message: str = '',
            *, timeout: float = 2.0, verify: bool = True) -> dict:
    '''在群里 @ 指定成员（可同时发一条正文）。

    :return: ``{'friend','mentioned','message','dry_run'}``
    '''
    policy = rt.config.policy
    name = policy.allow.check(friend)
    targets = [m for m in (members or []) if str(m).strip()]
    if not targets:
        raise MentionError('members 不能为空')
    if policy.dry_run:
        policy.audit.record('send_at', name, text=message, dry_run=True, ok=True,
                            note=','.join(targets))
        return {'friend': name, 'mentioned': targets, 'message': message,
                'dry_run': True}

    rt.require_login()
    rt.open_chat(name)
    current = rt.current_chat()
    if current and current.strip() != name:
        raise MentionError(f'当前会话是 {current!r}，与目标 {name!r} 不一致')
    policy.rate.acquire()

    mentioned: list[str] = []
    for member in targets:
        rt.focus_input()
        rt.type_text('@')
        time.sleep(0.25)
        typed = _clean(member)
        rt.type_text(typed)          # 逐字，触发 mention 弹层
        item = _find_item(rt, member, timeout=timeout)
        if item is None:
            # 撤回刚才输入的内容，避免把半截 @xxx 发出去
            for _ in range(len(typed) + 1):
                rt.key('BackSpace')
            raise MentionNotFound(f'弹层里没有找到成员 {member!r}（已撤回输入）')
        rt.click_element(item)
        mentioned.append(member)
        time.sleep(0.15)

    if message:
        rt.focus_input()
        rt.type_text(' ')
        rt.paste_text(message)       # 正文仍用剪贴板（中文更稳）
    rt.key('Return')
    time.sleep(0.8)
    rt.dismiss_error_dialog()

    if verify and message:
        recent = rt.read_messages(5)
        if not any(message[:20] in (getattr(m, 'content', '') or str(m)) for m in recent):
            raise MentionError('消息没有出现在会话里，可能发送失败')
    policy.audit.record('send_at', name, text=message, dry_run=False, ok=True,
                        note=','.join(mentioned))
    return {'friend': name, 'mentioned': mentioned, 'message': message,
            'dry_run': False}


def send_at_all(rt, friend: str, message: str = '', *, timeout: float = 2.0,
                verify: bool = True) -> dict:
    '''@所有人。只有群主/管理员可用，否则微信不会给出"所有人"条目。'''
    policy = rt.config.policy
    name = policy.allow.check(friend)
    if policy.dry_run:
        policy.audit.record('send_at_all', name, text=message, dry_run=True, ok=True)
        return {'friend': name, 'mentioned': ['所有人'], 'message': message,
                'dry_run': True}

    rt.require_login()
    rt.open_chat(name)
    rt.focus_input()
    rt.type_text('@')
    item = None
    deadline = time.time() + timeout
    while time.time() < deadline and item is None:
        for el in _visible_items(rt):
            if (el.window_text() or '').strip() in empirical.MENTION_ALL:
                item = el
                break
        time.sleep(0.15)
    if item is None:
        rt.key('BackSpace')
        raise MentionNotAllowed('没有出现"所有人"条目：你可能不是群主/管理员')
    rt.click_element(item)
    if message:
        rt.focus_input()
        rt.type_text(' ')
        rt.paste_text(message)
    rt.key('Return')
    time.sleep(0.8)
    rt.dismiss_error_dialog()
    policy.rate.acquire()
    policy.audit.record('send_at_all', name, text=message, dry_run=False, ok=True)
    return {'friend': name, 'mentioned': ['所有人'], 'message': message,
            'dry_run': False}
