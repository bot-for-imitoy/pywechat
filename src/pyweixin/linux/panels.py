'''
pyweixin.linux.panels
=====================
只读"打开面板"：打开 → 读取 → 关闭/还原，**绝不点面板里的任何开关/保存/删除**。

授权边界（来自用户）：
* 允许打开收藏/笔记/设置/聊天文件/聊天信息/聊天记录/通讯录管理等窗口，看完**点「关闭」按钮**还原
  （**不按 Esc / 任何快捷键**，见 dismiss 模块）；
* 禁止点开关、下拉、保存、删除、拉黑、改备注、发消息、@、发送文件、加好友、发朋友圈。

本模块只实现**能可靠定位入口**的那几个。入口找不到的，一律抛
`PanelUnavailable` 并说明原因，不硬猜坐标。
'''
from __future__ import annotations

import time
from typing import Optional

from . import dismiss, empirical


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
    '''关闭面板并回到聊天视图（点面板「关闭」按钮 → 点侧边栏「微信」）。

    **不按 Esc / 任何快捷键**：实测 Esc 会叠出「确定退出登录」框，
    ctrl+w 更是直接退出登录（见 docs/MENU-MAP.md 危险快捷键）。
    '''
    if dismiss.close_panel(rt):
        # 没有可点的关闭按钮：退化为点侧边栏「微信」，绝不用键盘
        pass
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
    出现模态框时**必须停止**，只点「取消」，绝不点确定、不按 Esc。
    """
    names = {(e.window_text() or '').strip() for e in rt.app_elements()
             if e.is_visible() and e.role in ('push button', 'button')}
    if '确定' in names and '取消' in names:
        return True
    # dialog 角色必须有**真实几何**才算（2026-12-03 真机教训：面板切换瞬间会
    # 冒出 0x0 的 dialog 状态残影，误报模态框把安全流程打断）
    for e in rt.app_elements():
        if e.is_visible() and e.role in ('dialog',):
            r = e.rectangle()
            if r.width > 0 and r.height > 0:
                return True
    return False


def abort_if_modal(rt) -> None:
    if modal_open(rt):
        # 只点「取消」，不按 Esc、不点「确定」
        dismiss.cancel_danger_dialog(rt)
        time.sleep(0.2)
        raise PanelUnsafe('面板里出现了模态框（确定/取消），已点「取消」退出、未做任何确认操作')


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


#: 「快捷操作」弹层的已知条目词汇（2026-12-06 Xfce 真机取证：发起群聊/添加朋友）
ADD_FRIEND_POPUP_ITEMS = ('发起群聊', '添加朋友', '扫一扫', '面对面', '添加群')


def _flat(rt):
    """元素平铺：真机 app_elements 已平铺；假件行挂在 children() 下。"""
    for e in rt.app_elements():
        yield e
        try:
            for k in e.children():
                yield k
        except Exception:
            pass


#: 通讯录管理窗的三个分区（2026-12-06 Xfce 取证：朋友权限/标签/最近群聊）
MANAGE_SECTIONS = ('朋友权限', '标签', '最近群聊')


def open_contacts_manage(rt, *, timeout: float = 6.0) -> dict:
    """打开「通讯录管理」窗并只读读分区（不改任何设置）。

    入口是通讯录页顶部的「通讯录管理」条——a11y 暗（空名 list item，
    2026-12-06 取证），取通讯录列表**首个空名行**定位点击。
    2026-12-06 Xfce 复测翻案：入口实测可开（原「入口未开放」=输入损坏误判）。
    返回 `{'opened', 'sections', 'rows'}`。"""
    from . import contacts as _c
    _c._ensure_contacts_view(rt) if hasattr(_c, '_ensure_contacts_view') else None
    entry = _find_by_names(rt, ('通讯录', 'Contacts'))
    if entry is not None:
        r = entry.rectangle()
        rt.x11.move(r.center.x, r.center.y)
        time.sleep(0.3)
        rt.x11.click(r.center.x, r.center.y)      # 切到通讯录页
        time.sleep(1.0)
    bar = None
    for e in _flat(rt):
        if (getattr(e, 'role', '') or '').lower() != 'list item':
            continue
        if (e.window_text() or '').strip():
            continue
        try:
            rr = e.rectangle()
        except Exception:
            continue
        if e.is_visible() and rr.width > 0 and rr.left < 481 and rr.top < 220:
            bar = e
            break
    if bar is None:
        raise PanelUnavailable('通讯录页顶部找不到「通讯录管理」条（a11y 暗入口）')
    br = bar.rectangle()
    rt.x11.click(br.center.x, br.center.y)
    deadline = time.time() + timeout
    rows = []
    opened = False
    while time.time() < deadline:
        rows = []
        for e in rt.app_elements():
            t = (e.window_text() or '').strip()
            try:
                rr = e.rectangle()
            except Exception:
                continue
            if e.is_visible() and rr.width > 0 and rr.left > 430 \
                    and t in MANAGE_SECTIONS:
                rows.append(t)
        if rows:
            opened = True
            break
        time.sleep(0.3)
    return {'opened': opened, 'sections': sorted(set(rows)), 'rows': rows}


def manage_section_items(rt, section: str, *, timeout: float = 6.0) -> list[str]:
    """点通讯录管理窗里的分区行（如「标签」「最近群聊」），读右侧条目名。

    只读导航：只点分区行本身（切换视图），不碰任何设置项/开关。"""
    if section not in MANAGE_SECTIONS:
        raise PanelError(f'未知分区: {section!r}')
    target = None
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() == 'list item' \
                and (e.window_text() or '').strip() == section and e.is_visible():
            try:
                rr = e.rectangle()
            except Exception:
                continue
            if rr.width > 0 and rr.left > 430:
                target = e
    if target is None:
        raise PanelUnavailable(f'通讯录管理窗里找不到分区 {section!r}（窗未开？）')
    tr = target.rectangle()
    rt.x11.click(tr.center.x, tr.center.y)
    time.sleep(0.8)
    deadline = time.time() + timeout
    names: list[str] = []
    while time.time() < deadline:
        names = []
        for e in _flat(rt):
            t = (e.window_text() or '').strip()
            try:
                rr = e.rectangle()
            except Exception:
                continue
            # 只读分区内容列表行（排除窗框按钮/列头：最小化/昵称/搜索 等）
            if e.is_visible() and (getattr(e, 'role', '') or '').lower() == 'list item' \
                    and rr.width > 0 and rr.left >= 700 and t \
                    and t not in MANAGE_SECTIONS and len(t) < 60:
                if t not in names:
                    names.append(t)
        if names:
            break
        time.sleep(0.3)
    return names


def collapse_contact_manage(rt) -> dict:
    """逐级收起通讯录管理窗三个分区（只点分区行本身，不碰设置项）。

    Windows 同名函数：逐级收起 朋友权限/标签/最近群聊。返回点击报告。"""
    done = []
    for sec in MANAGE_SECTIONS:
        try:
            target = None
            for e in rt.app_elements():
                if (getattr(e, 'role', '') or '').lower() == 'list item' \
                        and (e.window_text() or '').strip() == sec and e.is_visible():
                    rr = e.rectangle()
                    if rr.width > 0 and rr.left > 430:
                        target = e
            if target is not None:
                rr = target.rectangle()
                rt.x11.click(rr.center.x, rr.center.y)
                time.sleep(0.5)
                done.append(sec)
        except Exception:
            continue
    return {'collapsed': done}


def open_miniprogram_pane(rt, *, timeout: float = 8.0) -> dict:
    """打开小程序面板（对应 Windows `Navigator.open_miniprogram_pane`，
    WeChatTools.py:1173：SideBar.Discovery -> SideBar.MiniProgram 双击）。

    2026-12-09 老板指路复核：「只是要求打开」——Linux 4.13 侧栏直接有
    「小程序面板」按钮（无需「发现」中转），实测点击后面板内嵌主窗打开
    （「最近使用/我的常用」网格视觉可读、a11y 暗，内容读取仍受限）。
    返回 `{'opened': bool, 'surface': 'embedded'}`。"""
    entry = None
    for e in _flat(rt):
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() in ('小程序面板', '小程序') \
                and e.is_visible():
            try:
                rr = e.rectangle()
            except Exception:
                continue
            if rr.width > 0:
                entry = e
    if entry is None:
        raise PanelUnavailable('侧栏找不到「小程序面板」按钮')
    r = entry.rectangle()
    rt.x11.move(r.center.x, r.center.y)
    time.sleep(0.3)
    rt.x11.click(r.center.x, r.center.y)      # 切换语义：已开则关（返回态如实）
    deadline = time.time() + timeout
    while time.time() < deadline:
        opened = False
        for e in _flat(rt):
            t = (e.window_text() or '').strip()
            if e.is_visible() and t in ('最近使用', '我的常用'):
                opened = True
                break
        if opened:
            return {'opened': True, 'surface': 'embedded'}
        time.sleep(0.3)
    return {'opened': False, 'surface': 'embedded'}


def open_chatfiles(rt, *, timeout: float = 8.0) -> dict:
    """打开「聊天文件」窗并读文件行（对应 Windows `Navigator.open_chatfiles`，
    WeChatTools.py:1260：SideBar.More -> ChatFilesButton -> ChatFilesWindow）。

    2026-12-08 老板 Windows 实测指路：入口**不在**聊天信息面板，而在侧栏底部
    「更多」弹出菜单里的「聊天文件」——原「入口不存在」判定系查错面（旧探针
    只查了聊天信息面板/主界面按钮）。菜单实测含：聊天文件/聊天记录管理/锁定/
    意见反馈/设置。返回 `{'opened', 'rows': [文件行名...]}`。"""
    more = None
    for e in _flat(rt):
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() == '更多' and e.is_visible():
            try:
                rr = e.rectangle()
            except Exception:
                continue
            if rr.width > 0 and (more is None or rr.top > more.rectangle().top):
                more = e          # 侧栏底部那个「更多」（y 最大）
    if more is None:
        raise PanelUnavailable('找不到侧栏底部「更多」按钮')
    mr = more.rectangle()
    rt.x11.move(mr.center.x, mr.center.y)
    time.sleep(0.3)
    rt.x11.click(mr.center.x, mr.center.y)
    deadline = time.time() + timeout
    entry = None
    while time.time() < deadline:
        for e in _flat(rt):
            if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                    and (e.window_text() or '').strip() == '聊天文件' and e.is_visible():
                try:
                    rr = e.rectangle()
                except Exception:
                    continue
                if rr.width > 0:
                    entry = e
                    break
        if entry is not None:
            break
        time.sleep(0.3)
    if entry is None:
        raise PanelUnavailable('「更多」菜单里找不到「聊天文件」入口')
    er = entry.rectangle()
    rt.x11.click(er.center.x, er.center.y)
    while time.time() < deadline:
        rows = []
        for e in _flat(rt):
            t = (e.window_text() or '').strip()
            try:
                rr = e.rectangle()
            except Exception:
                continue
            if e.is_visible() and (getattr(e, 'role', '') or '').lower() == 'list item' \
                    and rr.width > 0 and rr.left > 350 and t:
                if t not in rows:
                    rows.append(t)
        if rows:
            return {'opened': True, 'rows': rows}
        time.sleep(0.4)
    return {'opened': False, 'rows': []}


def open_add_friend_panel(rt, *, load_delay: float = 1.0,
                          timeout: float = 6.0) -> dict:
    """打开「快捷操作」弹层并**只读 dump 条目**（不点任何条目）。

    2026-12-06 Xfce 复测翻案：入口实测可开（原「吞点击 fail-closed」判定是
    裸 X 输入层损坏时代的误判）。Windows 对应 `Navigator.open_add_friend_panel`
    （打开添加好友窗口）；Linux 返回读取 dict（B 级偏差）。读完即 Esc 收起。"""
    entry = _find_by_names(rt, ('快捷操作',))
    if entry is None:
        raise PanelUnavailable('找不到「快捷操作」入口')
    r = entry.rectangle()
    rt.x11.move(r.center.x, r.center.y)
    time.sleep(0.3)
    rt.x11.click(r.center.x, r.center.y)
    deadline = time.time() + timeout
    items: list[str] = []
    while time.time() < deadline:
        seen = []
        for e in rt.app_elements():
            t = (e.window_text() or '').strip()
            if e.is_visible() and t and any(k in t for k in ADD_FRIEND_POPUP_ITEMS):
                if t not in seen:
                    seen.append(t)
        if seen:
            items = seen
            break
        time.sleep(0.3)
    opened = bool(items)
    if opened:
        # 读完收起：点弹层外安全空白（menu.dismiss 同款约定，**不用 Esc** ——
        # Esc 在微信里可能叠出退出登录框，守卫测试明令禁用）
        from .menu import MENU_DISMISS_POINT
        try:
            rt.x11.click(*MENU_DISMISS_POINT)
            time.sleep(0.3)
        except Exception:
            pass
    return {'opened': opened, 'items': items}


def search_friend(rt, friend: str, *, limit: int = 10, settle: float = 1.0) -> list[str]:
    '''在顶部搜索框里搜索并**只返回结果**（不选中、不回车、不打开会话）。

    与 Windows `Navigator.search_friend` 的差异：Windows 会切换到该聊天；
    Linux 侧只搜索（切换会话需要授权）。
    '''
    from .search import search
    rows = search(rt, friend, number=limit, settle=settle)
    return [r['name'] for r in rows]


# --------------------------------------------------------------------------- #
# 聊天信息面板（只读）
# --------------------------------------------------------------------------- #
def header_buttons(rt):
    """聊天标题栏里 x>窗口70% 的按钮（AT-SPI 定位，不用盲坐标）。"""
    try:
        r = rt.client.main_window().resolve().rectangle()
    except Exception:
        return []
    out = []
    for el in _visible_buttons(rt):
        try:
            b = el.rectangle()
        except Exception:
            continue
        if r.top <= b.top <= r.top + 70 and b.left > r.left + r.width * 0.55:
            out.append(el)
    return out


def _panel_signature(rt):
    """面板指纹：可见 checkbox/label 的数量与文本集合。"""
    els = [e for e in rt.app_elements() if e.is_visible()]
    checks = [e for e in els if e.role in ('check box', 'switch')]
    labels = [e.window_text().strip() for e in els
              if e.role in ('label', 'text') and e.window_text().strip()]
    return len(checks), tuple(sorted(labels)[:80])


def open_chat_info(rt, *, settle: float = 1.0, max_tries: int = 4) -> dict:
    """打开「聊天信息」面板（只读）。

    入口是标题栏右侧的**无标签按钮**（实测 2 个），所以：
    按宽度从大到小逐个试，点完看面板指纹是否变化；没变化就点「关闭」再试下一个。
    **绝不点面板里的任何开关。**
    """
    from .panels import abort_if_modal, modal_open   # 同模块，保持显式

    before = _panel_signature(rt)
    tried = []
    # 只试**无标签**按钮：实测「聊天记录」等具名按钮会弹出"清空聊天记录"确认框
    unnamed = [e for e in header_buttons(rt) if not (e.window_text() or '').strip()]
    for el in sorted(unnamed, key=lambda e: e.rectangle().width, reverse=True)[:max_tries]:
        r = el.rectangle()
        if r.width < 8:
            continue
        tried.append((r.left, r.top, r.width))
        rt.click_element(el)
        time.sleep(settle)
        if modal_open(rt):
            abort_if_modal(rt)
            raise PanelUnsafe(f'点标题栏按钮 ({r.left},{r.top}) 后出现模态框，已退出')
        after = _panel_signature(rt)
        if after != before:
            return _read_chat_info(rt, tried)
        dismiss.close_panel(rt)
        time.sleep(0.3)
    raise PanelUnavailable(f'没有找到能打开聊天信息面板的标题栏按钮（试过 {tried}）')


def _read_chat_info(rt, tried) -> dict:
    els = [e for e in rt.app_elements() if e.is_visible()]
    checks = [{'name': e.window_text().strip(), 'role': e.role,
               'x': e.rectangle().left, 'y': e.rectangle().top}
              for e in els if e.role in ('check box', 'switch')]
    labels = [e.window_text().strip() for e in els
              if e.role in ('label', 'text') and e.window_text().strip()]
    lists = [{'name': e.window_text().strip(), 'count': len(e.children())}
             for e in els if e.role == 'list']
    return {'opened': True, 'tried_buttons': tried,
            'switches': checks, 'labels': labels[:60],
            'lists': lists, 'readonly': True}


#: 聊天信息面板里的固定文案（用于判断"面板确实开了"）
CHAT_INFO_MARKERS = ('群聊名称', '群公告', '聊天信息', '消息免打扰', '置顶聊天', '查找聊天记录')

#: 面板里的 UI 文案，提取成员昵称时要排除
_UI_TEXT = frozenset({
    '搜索群成员', '添加', '移除', '更多', '群聊名称', '群公告', '群成员',
    '消息免打扰', '置顶聊天', '查找聊天记录', '设置当前聊天背景', '清空聊天记录',
    '删除并退出', '投诉', '复制', '转发', '收藏', '引用', '删除', '多选', '提醒',
})


def _labels(rt):
    out = []
    for e in rt.app_elements():
        if e.is_visible() and e.role in ('label', 'text'):
            t = (e.window_text() or '').strip()
            if t:
                r = e.rectangle()
                out.append((t, r.left, r.top, r.width, r.height))
    return out


def open_chat_info(rt, *, max_tries: int = 2, settle: float = 1.2,
                   timeout: float = 2.0) -> dict:
    """打开「聊天信息」面板（只读）。

    入口是**聊天头部最右侧的无标签按钮**（群聊实测 `(1396,113)`）。
    从右往左试，最多 `max_tries` 次；每次点完轮询 `timeout` 秒看面板是否出现。
    """
    from .panels import abort_if_modal, modal_open

    before = _panel_signature(rt)
    # 语义定位（MENU-MAP 9.13.8 更正；2026-12-03 真机复验两次）：点**有名字的
    # button「聊天信息」**，必须 hover 0.3s 再点（不 hover 单击无效）。**绝不点
    # 墨迹坐标**：(1389~1396,113) 一带是「…」无名图标，点它有概率叠出
    # 「确定退出登录」确认框（9.8 两次复现；2026-12-03 又触发，靠模态熔断救回）。
    btn = next((e for e in header_buttons(rt)
                if (e.window_text() or '').strip() in ('聊天信息', 'Chat Info',
                                                       'Chat info')
                and e.is_visible()), None)
    if btn is None:
        raise PanelUnavailable(
            '找不到语义按钮「聊天信息」（会话未打开或版本差异），不盲点墨迹坐标')
    r = btn.rectangle()
    cx, cy = r.left + r.width // 2, r.top + r.height // 2
    tried = []
    for _ in range(max_tries):
        tried.append((cx, cy))
        rt.x11.move(cx, cy); time.sleep(0.35)
        rt.x11.click(cx, cy, move=False)
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(0.2)
            if modal_open(rt):
                abort_if_modal(rt)
                raise PanelUnsafe(f'点「聊天信息」({cx},{cy}) 后出现模态框，已退出')
            labels = _labels(rt)
            if any(t in CHAT_INFO_MARKERS for t, *_ in labels) and _panel_signature(rt) != before:
                return _read_chat_info(rt, labels, tried)
        dismiss.close_panel(rt)
        time.sleep(0.3)
    raise PanelUnavailable(f'聊天信息面板未出现（试过 {tried}）')


#: 成员列表容器名（实测：群聊聊天信息面板里是 list '聊天成员'）
MEMBER_LIST_NAME = '聊天成员'

#: 成员网格里不是人的项（操作按钮）
MEMBER_NOT_PERSON = frozenset({'添加', '移出', '移除', '搜索群成员'})


def read_members(rt) -> list[dict]:
    """从**已打开**的聊天信息面板里读群成员（精确路径）。

    实测（2026-12-01）：成员不是 label，而是
    ``list '聊天成员'`` 下的 ``list item``，每个都带完整昵称和坐标::

        list '聊天成员' @1168,189 250x749
          list item '王朝'        @1191,205 45x66
          list item '25软工贾锐航' @1244,205 45x66
          ...

    这比按 label 猜可靠得多：不用过滤 UI 文案，也不会把公告当成员。
    """
    container = None
    for el in rt.app_elements():
        try:
            if not el.is_visible():
                continue
            if (el.role or '') != 'list':
                continue
            if (el.window_text() or '').strip() != MEMBER_LIST_NAME:
                continue
            container = el
            break
        except Exception:
            continue
    if container is None:
        return []

    members = []
    try:
        children = container.children()
    except Exception:
        children = []
    for el in children:
        try:
            if (el.role or '') != 'list item':
                continue
            name = (el.window_text() or '').strip()
            if not name or name in MEMBER_NOT_PERSON:
                continue
            r = el.rectangle()
            members.append({'index': len(members), 'name': name,
                            'bbox': [r.left, r.top, r.width, r.height]})
        except Exception:
            continue
    return members


def _read_chat_info(rt, labels, tried) -> dict:
    """从面板标签里提取群名/公告/成员。"""
    texts = [t for t, *_ in labels]
    name, notice = '', ''
    for i, t in enumerate(texts):
        if t == '群聊名称' and i + 1 < len(texts):
            name = texts[i + 1]
        if t == '群公告' and i + 1 < len(texts):
            notice = texts[i + 1]
    # 优先走精确路径（list '聊天成员'），读不到才退回 label 猜测
    members = read_members(rt)
    if not members:
        for t, x, y, w, h in labels:
            if t in _UI_TEXT or t in CHAT_INFO_MARKERS:
                continue
            if t == name or t == notice:
                continue
            # 成员昵称：短文本、位于群名上方（头像网格区）
            if len(t) <= 16:
                members.append({'index': len(members), 'name': t,
                                'bbox': [x, y, w, h]})
    return {'opened': True, 'name': name, 'notice': notice,
            'member_count': len(members), 'members': members,
            'tried_buttons': tried, 'readonly': True}


def open_chat_history(rt, *, settle: float = 1.2) -> dict:
    """打开当前会话的「聊天记录」面板并只读 dump（不点任何条目）。

    入口：标题栏右侧**无标签、宽度≥16px** 的按钮（实测 1356,106）。
    另一个更窄的无标签按钮会弹确认框，必须排除。
    """
    from .panels import abort_if_modal, modal_open

    r = rt.client.main_window().resolve().rectangle()
    cands = [e for e in header_buttons(rt)
             if not (e.window_text() or '').strip()
             and e.rectangle().width >= 16]
    if not cands:
        raise PanelUnavailable('找不到聊天记录入口按钮')
    btn = cands[0]
    rt.click_element(btn)
    time.sleep(settle)
    if modal_open(rt):
        abort_if_modal(rt)
        raise PanelUnsafe('打开聊天记录时出现模态框，已退出')

    els = [e for e in rt.app_elements() if e.is_visible()]
    titles = [e.window_text().strip() for e in els
              if e.role == 'label' and '聊天记录' in (e.window_text() or '')]
    if not titles:
        raise PanelError('没有出现聊天记录面板', kind='no_panel')
    lists = [{'name': e.window_text().strip(), 'count': len(e.children())}
             for e in els if e.role == 'list']
    labels = [e.window_text().strip() for e in els
              if e.role in ('label', 'text') and e.window_text().strip()]
    return {'opened': True, 'title': titles[0], 'lists': lists,
            'labels': labels[:40], 'readonly': True}
