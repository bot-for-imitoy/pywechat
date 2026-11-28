'''
pyweixin.linux.panels
=====================
只读"打开面板"：打开 → 读取 → 关闭/还原，**绝不点面板里的任何开关/保存/删除**。

授权边界（来自用户）：
* 允许打开收藏/笔记/设置/聊天文件/聊天信息/聊天记录/通讯录管理等窗口，看完按 Escape 还原；
* 禁止点开关、下拉、保存、删除、拉黑、改备注、发消息、@、发送文件、加好友、发朋友圈。

本模块只实现**能可靠定位入口**的那几个。入口找不到的，一律抛
`PanelUnavailable` 并说明原因，不硬猜坐标。
'''
from __future__ import annotations

import time
from typing import Optional

from . import empirical


class PanelError(RuntimeError):
    kind = 'panel_error'

    def __init__(self, message: str, kind: Optional[str] = None):
        if kind:
            self.kind = kind
        super().__init__(f'[{self.kind}] {message}')


class PanelUnavailable(PanelError, NotImplementedError):
    kind = 'panel_unavailable'


class PanelUnsafe(PanelError, RuntimeError):
    kind = 'panel_unsafe'


def _visible_buttons(rt):
    return [e for e in rt.app_elements()
            if e.is_visible() and e.role in ('push button', 'button')]


def _find_by_names(rt, names):
    for el in _visible_buttons(rt):
        if (el.window_text() or '').strip() in names:
            return el
    return None


def _frames(rt):
    return [e for e in rt.app_elements()
            if e.is_visible() and e.role in ('frame', 'dialog')]


def snapshot_frames(rt) -> list[str]:
    return [e.window_text() for e in _frames(rt)]


def restore(rt, *, settle: float = 0.5) -> bool:
    '''关闭面板并回到聊天视图（Escape → 点侧边栏「微信」）。'''
    rt.key('Escape')
    time.sleep(settle)
    home = _find_by_names(rt, ('微信', 'Weixin', 'WeChat'))
    if home is not None:
        try:
            rt.click_element(home)
            time.sleep(settle)
        except Exception:
            pass
    return True


def modal_open(rt) -> bool:
    """是否出现了模态框（确定/取消 按钮组，或 dialog 角色）。

    实测：打开收藏面板后曾出现一个「确定/取消」模态框挡住界面。
    出现模态框时**必须停止**，按 Escape 退出，绝不点确定。
    """
    names = {(e.window_text() or '').strip() for e in rt.app_elements()
             if e.is_visible() and e.role in ('push button', 'button')}
    if '确定' in names and '取消' in names:
        return True
    return any(e.is_visible() and e.role in ('dialog',) for e in rt.app_elements())


def abort_if_modal(rt) -> None:
    if modal_open(rt):
        rt.key('Escape')
        time.sleep(0.4)
        raise PanelUnsafe('面板里出现了模态框（确定/取消），已按 Escape 退出、未做任何确认操作')


def open_collections(rt, *, settle: float = 1.2) -> dict:
    '''打开「收藏」面板并读取列表（只读；收藏是内嵌面板，不新开窗口）。'''
    before = snapshot_frames(rt)
    entry = _find_by_names(rt, ('收藏', 'Favorites', '收藏夹'))
    if entry is None:
        raise PanelUnavailable('找不到侧边栏「收藏」入口')
    rt.click_element(entry)
    time.sleep(settle)
    abort_if_modal(rt)

    lists = [e for e in rt.app_elements()
             if e.is_visible() and e.role == 'list'
             and (e.window_text() or '').strip() in ('收藏', 'Favorites', '收藏夹')]
    if not lists:
        restore(rt)
        raise PanelError('点了收藏但没有出现收藏列表', kind='no_panel')

    items = []
    for el in lists:
        for child in el.children():
            name = (child.window_text() or '').strip()
            if name:
                items.append(name)
    return {'opened': True, 'frames_before': before,
            'frames_after': snapshot_frames(rt),
            'lists': len(lists), 'items': items,
            'restored': False}


def search_friend(rt, friend: str, *, limit: int = 10, settle: float = 1.0) -> list[str]:
    '''在顶部搜索框里搜索并**只返回结果**（不选中、不回车、不打开会话）。

    与 Windows `Navigator.search_friend` 的差异：Windows 会切换到该聊天；
    Linux 侧只搜索（切换会话需要授权）。
    '''
    from .search import search
    rows = search(rt, friend, number=limit, settle=settle)
    return [r['name'] for r in rows]
