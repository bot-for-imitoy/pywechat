'''
pyweixin.linux.friend_settings
==============================
好友设置（对应 Windows `FriendSettings.*`）。

入口：资料页右上「更多」弹出菜单（2026-12-03 真机 6 项：设置备注和标签 /
设置朋友权限 / 把他推荐给朋友 / 设为星标朋友 / 加入黑名单 / 删除联系人）。

安全策略（老板批示 2026-12-03）：

* `star_friend` / `change_remark`：可逆，允许真机往返验证（设->验->还原）；
* `clear_chat_history`：真机只做**到确认框为止**（默认 `confirm=False` 点
  「取消」收场）；真删需显式 `confirm=True`；
* `delete_friend` / `block_friend` / `change_privacy`：**只做实现与单测**，
  不真机演练（不可逆/改状态）；
* 任何可能把老板客户端留在"被修改"状态的步骤一律跳过并如实报告。
'''
from __future__ import annotations

import time
from typing import Optional

from . import menu, panels

__all__ = ['FriendSettingsError', 'open_more_menu', 'star_friend',
           'change_remark', 'clear_chat_history', 'delete_friend',
           'block_friend', 'change_privacy']


class FriendSettingsError(RuntimeError):
    """好友设置流程失败（找不到入口/菜单项/面板）。"""


def _profile_els(rt, friend):
    from . import contacts
    return contacts.open_profile_pane(rt, friend)


def open_more_menu(rt, friend: str, *, timeout: float = 8.0):
    """资料页右上「更多」-> 弹出菜单项列表（MenuItem）。"""
    els = _profile_els(rt, friend)
    btn = None
    for e in els:
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() == '更多' and e.is_visible():
            rr = e.rectangle()
            # 只认资料页的「更多」（右半屏、标题带高度）；**绝不点侧边栏底部
            # 的「更多」(193,886)**——那是 fail-closed 的危险墨迹按钮
            # （safe_zones：点它菜单不弹），误点过一次（2026-12-03）
            if rr.left > 600 and rr.top < 400:
                btn = e
    if btn is None:
        raise FriendSettingsError('资料页里找不到「更多」按钮（右半屏）')
    r = btn.rectangle()
    rt.x11.click(r.center.x, r.center.y)
    items = menu.list_items(timeout=timeout)
    if not items:
        raise FriendSettingsError('点「更多」后没有弹出菜单')
    return items


def star_friend(rt, friend: str, state: int = 1, *, search_pages=None,
                is_maximize=None, close_weixin=None, timeout: float = 8.0) -> dict:
    """设为/取消星标朋友（对应 Windows `FriendSettings.star_friend`）。

    state=1 星标 / 0 取消。真机往返验证用。验证方式：重开菜单看条目翻转
    （设为星标朋友 <-> 取消星标朋友）。
    """
    want_star = bool(int(state))
    items = open_more_menu(rt, friend, timeout=timeout)
    names = [i.name.strip() for i in items]
    star_item = next((i for i in items if i.name.strip() == '设为星标朋友'), None)
    # 真机(2026-12-03)：已星标时菜单文案是「不再设为星标朋友」
    unstar_item = next((i for i in items
                        if i.name.strip() in ('不再设为星标朋友', '取消星标朋友')), None)
    if want_star and star_item is not None:
        menu.click(rt, star_item, allow_safe_only=False)
        action = 'star'
    elif not want_star and unstar_item is not None:
        menu.click(rt, unstar_item, allow_safe_only=False)
        action = 'unstar'
    else:
        # 已是目标状态（菜单条目自证），不动
        return {'ok': True, 'changed': False, 'menu': names,
                'reason': '已是目标状态'}
    time.sleep(0.6)
    return {'ok': True, 'changed': True, 'action': action, 'menu': names}


def change_remark(rt, friend: str, remark: str, description: str = None,
                  phoneNum: str = None, clear_phoneNum: bool = False,
                  *, search_pages=None, is_maximize=None, close_weixin=None,
                  timeout: float = 8.0) -> dict:
    """修改备注/描述（对应 Windows `FriendSettings.change_remark`）。

    菜单「设置备注和标签」-> 面板（备注名 text + 描述 text + 完成/取消）。
    `phoneNum` 需走「添加电话」二级流程，未移植（显式报错不静默）。
    """
    if phoneNum or clear_phoneNum:
        raise NotImplementedError(
            '[pyweixin.linux] change_remark 的电话字段需「添加电话」二级流程，未移植')
    items = open_more_menu(rt, friend, timeout=timeout)
    item = next((i for i in items if i.name.strip() == '设置备注和标签'), None)
    if item is None:
        raise FriendSettingsError(f'菜单里没有「设置备注和标签」：'
                                  f'{[i.name for i in items]}')
    menu.click(rt, item, allow_safe_only=False)
    time.sleep(0.8)
    els = [e for e in rt.app_elements() if e.is_visible()]
    remark_field = _find_text(els, '修改备注名')
    if remark_field is None:
        raise FriendSettingsError('备注面板里找不到备注名输入框')
    _fill(rt, remark_field, remark)
    if description is not None:
        desc_field = _find_text(els, '修改描述')
        if desc_field is None:
            raise FriendSettingsError('备注面板里找不到描述输入框')
        _fill(rt, desc_field, description)
    done = next((e for e in els
                 if (getattr(e, 'role', '') or '').lower() in ('button', 'push button')
                 and (e.window_text() or '').strip() == '完成' and e.is_visible()), None)
    if done is None:
        raise FriendSettingsError('备注面板里找不到「完成」按钮')
    r = done.rectangle()
    rt.x11.click(r.center.x, r.center.y)
    time.sleep(0.8)
    return {'ok': True, 'friend': friend, 'remark': remark,
            'description': description}


def _find_text(els, name):
    for e in els:
        if (getattr(e, 'role', '') or '').lower() in ('text', 'entry') \
                and (e.window_text() or '').strip() == name and e.is_visible():
            return e
    return None


def _fill(rt, field, value):
    r = field.rectangle()
    rt.x11.click(r.left + r.width // 2, r.top + r.height // 2)
    time.sleep(0.2)
    rt.x11.key('ctrl+a')
    if value:
        rt.x11.type_text(value)
    time.sleep(0.15)


def clear_chat_history(rt, friend: str, *, confirm: bool = False,
                       search_pages=None, is_maximize=None, close_weixin=None,
                       timeout: float = 8.0) -> dict:
    """清空聊天记录（对应 Windows `FriendSettings.clear_chat_history`）。

    **默认 `confirm=False`：走到确认框后点「取消」收场**（老板批示的
    reach-confirm-then-cancel）；真删必须显式 `confirm=True`。
    验证方式：确认框出现/消失的语义判据。
    """
    rt.open_chat(friend)
    time.sleep(0.6)
    panels.open_chat_info(rt)
    els = [e for e in rt.app_elements() if e.is_visible()]
    btn = next((e for e in els
                if (getattr(e, 'role', '') or '').lower() in ('button', 'push button')
                and (e.window_text() or '').strip() == '清空聊天记录'), None)
    if btn is None:
        raise FriendSettingsError('聊天信息面板里找不到「清空聊天记录」按钮')
    r = btn.rectangle()
    rt.x11.click(r.center.x, r.center.y)
    time.sleep(0.8)
    els = [e for e in rt.app_elements() if e.is_visible()]
    names = {(e.window_text() or '').strip() for e in els
             if (getattr(e, 'role', '') or '').lower() in ('button', 'push button')}
    if '确定' not in names and '清空' not in names:
        raise FriendSettingsError('点「清空聊天记录」后没出现确认框（状态差异？）')
    if not confirm:
        # 只点「取消」收场——绝不点确定
        cancel = next((e for e in els
                       if (getattr(e, 'role', '') or '').lower() in ('button', 'push button')
                       and (e.window_text() or '').strip() == '取消'), None)
        if cancel is not None:
            cr = cancel.rectangle()
            rt.x11.click(cr.center.x, cr.center.y)
            time.sleep(0.5)
        return {'ok': True, 'confirmed': False, 'cancelled': True,
                'note': 'reach-confirm-then-cancel（未清空）'}
    ok_btn = next((e for e in els
                   if (getattr(e, 'role', '') or '').lower() in ('button', 'push button')
                   and (e.window_text() or '').strip() in ('确定', '清空')), None)
    if ok_btn is None:
        raise FriendSettingsError('找不到确认按钮')
    r = ok_btn.rectangle()
    rt.x11.click(r.center.x, r.center.y)
    time.sleep(0.8)
    return {'ok': True, 'confirmed': True, 'note': '已清空（显式 confirm=True）'}


def _menu_action(rt, friend, item_name, timeout=8.0):
    items = open_more_menu(rt, friend, timeout=timeout)
    item = next((i for i in items if i.name.strip() == item_name), None)
    if item is None:
        raise FriendSettingsError(f'菜单里没有 {item_name!r}：{[i.name for i in items]}')
    menu.click(rt, item, allow_safe_only=False)
    time.sleep(0.8)
    return {'ok': True, 'clicked': item_name}


def delete_friend(rt, friend: str, *, clear_chat_history: bool = False,
                  search_pages=None, is_maximize=None, close_weixin=None) -> dict:
    """删除联系人（不可逆）。**只实现不真机演练**；调用即授权。"""
    return _menu_action(rt, friend, '删除联系人')


def block_friend(rt, friend: str, state: int = 1, *, search_pages=None,
                 is_maximize=None, close_weixin=None) -> dict:
    """加入/移出黑名单。**只实现不真机演练**；调用即授权。"""
    want = '加入黑名单' if int(state) else '移出黑名单'
    return _menu_action(rt, friend, want)


def change_privacy(rt, friend: str, chat_privacy=None, sns_privacy=None, *,
                   search_pages=None, is_maximize=None, close_weixin=None) -> dict:
    """设置朋友权限（不让他看/不看他）。**只实现不真机演练**；
    权限面板逐项控件未取证，点击入口后返回面板现状。"""
    items = open_more_menu(rt, friend)
    item = next((i for i in items if i.name.strip() == '设置朋友权限'), None)
    if item is None:
        raise FriendSettingsError('菜单里没有「设置朋友权限」')
    menu.click(rt, item, allow_safe_only=False)
    time.sleep(0.8)
    els = [e for e in rt.app_elements() if e.is_visible()]
    named = [(getattr(e, 'role', ''), (e.window_text() or '').strip())
             for e in els if (e.window_text() or '').strip()]
    return {'ok': True, 'panel_state': named[:30],
            'note': '逐项开关未实现（控件语义未取证），返回面板现状'}
