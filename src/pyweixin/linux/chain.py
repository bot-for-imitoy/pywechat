'''
pyweixin.linux.chain
====================
群接龙与入群邀请（对应 Windows `Messages.message_chain` /
`Messages.accept_group_invitation`）。

`message_chain` 真机探明的链路（2026-12-03）：

1. 开**群聊**（非群报错）；
2. 输入框**粘贴** `#接龙`（xdotool 打 CJK 会丢字，必须走剪贴板）->
   内联「群接龙」卡（`button '编辑接龙表格'`）；
3. 点「编辑接龙表格」-> **独立 X 窗口**（标题 ``"群聊"的接龙``，562x723）：
   主题/补充内容文本框、`list '接龙'`（序号项 + `例`格式示例行）、
   `添加接龙项`、`button '发起接龙'` + `button '取消'`；
4. `commit=True` 点「发起接龙」（**真发到群里**）；`commit=False` 点「取消」->
   弹「退出接龙后此次编辑的内容不会保存」-> 点「退出」（丢草稿）。

安全语义：`commit` 默认 True（Windows 行为）；**真机验证一律 commit=False**
（老板批示：到取消为止）。已知陷阱：独立窗口可能压在主窗**下层**，屏幕坐标
点击会被主窗吃掉 —— 驱动前先 raise 窗口。

`accept_group_invitation`：扫会话消息里的入群邀请卡并点「接受/加入」。
**注意：接受 = 真的进群（账号状态改变）**——按老板批示只做实现与单测，
真机只做只读的"定位邀请卡"扫描，不点接受。
'''
from __future__ import annotations

import re
import time
from typing import Optional

from . import contacts

__all__ = ['ChainError', 'ChainNotPosted', 'INVITE_PATTERNS',
           'message_chain', 'accept_group_invitation', 'find_invite_cards',
           'raise_chain_window']


class ChainError(RuntimeError):
    """接龙流程失败（入口/窗口/字段找不到）。"""


#: 入群邀请卡的文本特征（只读扫描用）
INVITE_PATTERNS = (
    re.compile(r'邀请你加入'),
    re.compile(r'加入群聊'),
    re.compile(r'邀请你加入了'),
)


def raise_chain_window(rt) -> bool:
    """把独立的接龙窗抬到主窗之上（屏幕坐标点击的前提）。

    裸 Xvfb 无 WM，`windowactivate` 不可用；用底层 windowraise。找不到
    窗口返回 False（不抛）。"""
    try:
        import subprocess
        out = subprocess.run(['xdotool', 'search', '--name', '的接龙'],
                             capture_output=True, text=True, timeout=5)
        wids = out.stdout.split()
        for wid in wids:
            subprocess.run(['xdotool', 'windowraise', wid.strip()],
                           capture_output=True, timeout=5)
        return bool(wids)
    except Exception:
        return False


def _click(rt, el, hover: bool = True):
    r = el.rectangle()
    if hover:
        rt.x11.move(r.center.x, r.center.y)
        time.sleep(0.3)
    rt.x11.click(r.center.x, r.center.y)
    time.sleep(0.5)


def _find(els, name, roles=('button', 'push button')):
    for e in els:
        if (getattr(e, 'role', '') or '').lower() in roles \
                and (e.window_text() or '').strip() == name and e.is_visible():
            return e
    return None


def message_chain(rt, group: str, content: str = None, theme: str = None,
                  example: str = None, description: str = None,
                  search_pages=None, is_maximize=None, close_weixin=None, *,
                  commit: bool = True, timeout: float = 12.0) -> dict:
    """在群聊中发起接龙（对应 Windows `Messages.message_chain`）。

    :param commit: True=点「发起接龙」（真发，Windows 语义）；False=填完走
        「取消->退出」丢弃草稿（真机验证用）。默认 True。
    """
    contacts._ensure_chat_view(rt)
    rt.open_chat(group)
    time.sleep(0.8)
    # 群校验（Windows 同：在群聊里发起）
    from .auto import Tools
    if not Tools.is_group_chat():
        raise ChainError(f'{group!r} 不是群聊（无成员数标签）')
    # 2) 粘贴触发（CJK 必须走剪贴板）
    rt.focus_input()
    time.sleep(0.3)
    rt.x11.key('ctrl+a')
    rt.x11.key('Delete')
    rt.paste_text('#接龙')
    time.sleep(1.2)
    els = [e for e in rt.app_elements() if e.is_visible()]
    edit = _find(els, '编辑接龙表格')
    if edit is None:
        raise ChainError('粘贴 #接龙 后没有出现「编辑接龙表格」入口')
    _click(rt, edit)
    time.sleep(1.2)
    # 3) 独立窗口：先抬到上层再找按钮
    raise_chain_window(rt)
    time.sleep(0.4)
    els = [e for e in rt.app_elements() if e.is_visible()]
    start_btn = _find(els, '发起接龙')
    cancel_btn = _find(els, '取消')
    if start_btn is None:
        raise ChainError('接龙窗口里找不到「发起接龙」按钮')
    # 4) 字段填充（尽力映射；映射不到如实记录）
    filled = {}
    for label, value in (('主题', theme), ('描述', description),
                         ('例', example)):
        if not value:
            continue
        field = None
        for e in els:
            if (getattr(e, 'role', '') or '').lower() in ('text', 'entry') \
                    and e.is_visible() and (e.window_text() or '').strip() == label:
                field = e
                break
        if field is None:
            filled[label] = 'unmapped'
            continue
        _fill(rt, field, value)
        filled[label] = 'ok'
    if content:
        # 序号1 内容行（真机 list item '序号1 #接龙'）
        row = None
        for e in els:
            if (getattr(e, 'role', '') or '').lower() == 'list item' \
                    and '序号1' in (e.window_text() or ''):
                row = e
                break
        if row is not None:
            _click(rt, row)
            time.sleep(0.4)
            rt.x11.key('ctrl+a')
            rt.paste_text(content)
            filled['content'] = 'ok'
        else:
            filled['content'] = 'unmapped'
    # 5) 提交或丢弃
    if commit:
        _click(rt, start_btn)
        time.sleep(1.0)
        return {'ok': True, 'committed': True, 'group': group,
                'fields': filled, 'note': '已发起接龙（真发）'}
    # 取消 -> 「退出接龙后此次编辑的内容不会保存」-> 退出
    if cancel_btn is not None:
        _click(rt, cancel_btn)
    time.sleep(0.8)
    els = [e for e in rt.app_elements() if e.is_visible()]
    exit_btn = _find(els, '退出')
    if exit_btn is not None:
        _click(rt, exit_btn)
    time.sleep(0.8)
    return {'ok': True, 'committed': False, 'group': group,
            'fields': filled, 'note': '草稿已丢弃（未发起）'}


def _fill(rt, field, value):
    r = field.rectangle()
    rt.x11.click(r.left + r.width // 2, r.top + r.height // 2)
    time.sleep(0.2)
    rt.x11.key('ctrl+a')
    rt.paste_text(value)
    time.sleep(0.15)


def find_invite_cards(rt, limit: int = 20) -> list:
    """只读扫描：当前会话可见消息里的**入群邀请卡**文本（不点任何东西）。

    返回 ``[{index, text}]``；用于 accept_group_invitation 的定位与真机只读验证。
    """
    out = []
    for i, el in enumerate(rt.message_elements()):
        text = (el.window_text() or '').strip()
        if any(p.search(text) for p in INVITE_PATTERNS):
            out.append({'index': i, 'text': text[:120]})
            if len(out) >= limit:
                break
    return out


def accept_group_invitation(rt, friend: str, number: int = 1, max_num: int = 10,
                            is_maximize=None, close_weixin=None, *,
                            commit: bool = True, timeout: float = 12.0) -> dict:
    """从聊天消息里找入群邀请并接受（对应 Windows `Messages.accept_group_invitation`）。

    **接受 = 真的进群（账号状态改变）**：按老板批示（2026-12-03），真机只做
    只读扫描；`commit=True` 的点击链路由单测覆盖，真机执行需人工明确授权。

    :param commit: True=点「接受/加入」（真进群）；False=只扫描定位。
    """
    contacts._ensure_chat_view(rt)
    rt.open_chat(friend)
    time.sleep(0.8)
    cards = find_invite_cards(rt, limit=max(max_num, number))
    if not commit:
        return {'ok': True, 'committed': False, 'found': len(cards),
                'cards': cards, 'note': '只读扫描，未点接受'}
    if not cards:
        return {'ok': True, 'committed': False, 'found': 0, 'cards': [],
                'note': '没有可接受的入群邀请'}
    els = [e for e in rt.app_elements() if e.is_visible()]
    accepted = 0
    for e in els:
        if accepted >= min(number, max_num):
            break
        role = (getattr(e, 'role', '') or '').lower()
        name = (e.window_text() or '').strip()
        if role in ('button', 'push button') and name in ('接受邀请', '加入',
                                                          '接受', 'Join'):
            _click(rt, e)
            accepted += 1
            time.sleep(0.8)
    return {'ok': True, 'committed': True, 'found': len(cards),
            'accepted': accepted}
