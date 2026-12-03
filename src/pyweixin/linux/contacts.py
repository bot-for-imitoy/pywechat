'''
pyweixin.linux.contacts
=======================
通讯录的只读枚举（**不点任何联系人的资料页、不发消息、不做增删**）。

通讯录是一个虚拟列表，结构是"分区头 + 条目"：

    群聊2 / 公众号、服务号36 / 企业微信联系人13 / 联系人275
    ↑ 分区头（数字是该区条目数）
    之后是该区的条目

分区头可以点击展开/收起（Windows 侧也是这么做的）。这里只做：
`展开分区 → 滚动采集 → 按名称去重 → 按分区切片`。
'''
from __future__ import annotations

import re
import time
from typing import Optional

from .scrolling import (collect_by_scroll, scroll_by, scroll_to_top, ScrollStats)
from . import panels

#: 分区头：`群聊2` / `联系人275` / `公众号、服务号36` / `企业微信联系人13` / `标签5`
SECTION_RE = re.compile(
    r'^(群聊|公众号、服务号|公众号|服务号|企业微信联系人|联系人|标签|最近群聊)\s*(\d+)$')

#: Linux 客户端把"公众号"和"服务号"合并成一个分区了（实测表头 `公众号、服务号36`），
#: 所以两个 Windows 方法在这里拿到的会是同一份列表。见 docs/DEVIATIONS.md。
SECTION_ALIASES = {'公众号': ('公众号、服务号', '公众号'),
                   '服务号': ('公众号、服务号', '服务号')}


def is_section_header(name: str) -> bool:
    return bool(SECTION_RE.match((name or '').strip()))


def section_kind(name: str) -> Optional[str]:
    m = SECTION_RE.match((name or '').strip())
    return m.group(1) if m else None


def slice_section(names: list[str], prefix: str) -> list[str]:
    '''从"分区头 + 条目"的扁平序列里切出某个分区。

    `prefix` 支持别名：`'公众号'` / `'服务号'` 都会命中 `公众号、服务号N` 这个合并分区。
    '''
    wanted = set(SECTION_ALIASES.get(prefix, ())) | {prefix}
    start = None
    for i, name in enumerate(names):
        if is_section_header(name) and section_kind(name) in wanted:
            start = i + 1
            continue
        if start is not None and is_section_header(name):
            return [n for n in names[start:i] if not is_section_header(n)]
    if start is None:
        return []
    return [n for n in names[start:] if not is_section_header(n)]


def find_section_header(container, prefix: str):
    wanted = set(SECTION_ALIASES.get(prefix, ())) | {prefix}
    for el in container.children():
        name = (el.window_text() or '').strip()
        if is_section_header(name) and section_kind(name) in wanted:
            return el
    return None


def is_collapsed(container, header) -> bool:
    '''分区头后面紧跟另一个分区头（或什么都没有）→ 视为收起。'''
    rows = container.children()
    # 不能按对象身份 index：children() 每次返回新包装对象
    target = (header.window_text() or '').strip()
    idx = next((i for i, el in enumerate(rows)
                if (el.window_text() or '').strip() == target), None)
    if idx is None:
        return True
    if idx + 1 >= len(rows):
        return True
    nxt = (rows[idx + 1].window_text() or '').strip()
    return is_section_header(nxt)


def find_header_by_scrolling(rt, container, prefix: str, *, max_steps: int = 40,
                             step: int = 3, settle: float = 0.3):
    '''先把列表滚回顶部，再逐步向下找分区头。

    不这样做的话，方法的行为会依赖"当前滚到哪了"——真机上出现过：
    先展开公众号分区后，`联系人` 分区被推出屏幕，导致返回空列表。
    '''
    scroll_to_top(rt, container, settle=settle)
    for _ in range(max_steps):
        header = find_section_header(container, prefix)
        if header is not None:
            return header
        scroll_by(rt, container, -step)      # 向下
        time.sleep(settle)
    return None


def expand_section(rt, container, prefix: str, settle: float = 0.5) -> bool:
    '''展开分区（已展开则不动）。返回是否执行了点击。'''
    header = find_header_by_scrolling(rt, container, prefix) \
        if hasattr(rt, 'x11') else find_section_header(container, prefix)
    if header is None:
        return False
    if not is_collapsed(container, header):
        return False
    rt.click_element(header)
    time.sleep(settle)
    # 展开/收起是同一个点击：点完必须复核，避免"以为是展开其实收起了"
    if is_collapsed(container, header):
        header2 = find_section_header(container, prefix) or header
        rt.click_element(header2)
        time.sleep(settle)
    return True


def collect_section(rt, container, prefix: str, *, max_screens: int = 6,
                    step: int = 3, expand: bool = True,
                    settle: float = 0.45) -> tuple[list[str], ScrollStats]:
    '''收集某个分区的条目名。'''
    if expand:
        expand_section(rt, container, prefix, settle=settle)
        # 再定位一次（展开会改变布局），确保采集从分区头所在屏开始
        find_header_by_scrolling(rt, container, prefix)
    names, stats = collect_by_scroll(rt, container, max_screens=max_screens,
                                     step=step, settle=settle, direction='down')
    section = slice_section(names, prefix)
    stats.expected = expected_count(container, prefix)
    return section, stats


def expected_count(container, prefix: str) -> int:
    '''分区头里写的条目数（`企业微信联系人13` → 13）；拿不到返回 0。'''
    wanted = set(SECTION_ALIASES.get(prefix, ())) | {prefix}
    for el in container.children():
        name = (el.window_text() or '').strip()
        m = SECTION_RE.match(name)
        if m and m.group(1) in wanted:
            return int(m.group(2))
    return 0


def collect_all(rt, container, *, max_screens: int = 6, step: int = 3,
                settle: float = 0.45) -> tuple[list[str], ScrollStats]:
    '''收集整个通讯录（所有分区），保留分区头，便于上层自己切。'''
    return collect_by_scroll(rt, container, max_screens=max_screens, step=step,
                             settle=settle, direction='down')


# --------------------------------------------------------------------------- #
# 好友资料页（2026-12-03 真机实测，郭柄谦）
# open_profile_pane / parse_profile / get_friend_profile / get_common_groups
# --------------------------------------------------------------------------- #

#: 资料页的可见语义标记（任一出现即视为打开）
PROFILE_MARKERS = ('朋友资料', '昵称：', '共同群聊')


def _ensure_chat_view(rt) -> None:
    """回到聊天视图（真机教训：客户端可能停在通讯录/收藏页，此时
    `open_chat` 找不到「会话」列表）。无「会话」列表就点侧边栏「微信」。"""
    els = [e for e in rt.app_elements() if e.is_visible()]
    if any((getattr(e, 'role', '') or '').lower() == 'list'
           and (e.window_text() or '').strip() == '会话' for e in els):
        return
    for e in els:
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() in ('微信', 'Weixin', 'WeChat') \
                and e.rectangle().left < 250:
            r = e.rectangle()
            rt.x11.click(r.center.x, r.center.y)
            time.sleep(0.8)
            return


def _profile_matches(els, friend) -> bool:
    """资料页属于目标好友：语义标记 + 同屏出现目标名字（备注名/显示名）。"""
    has_marker = any((e.window_text() or '').strip() in PROFILE_MARKERS
                     for e in els)
    has_name = any((e.window_text() or '').strip() == friend for e in els)
    return has_marker and has_name


class ProfileNotOpened(RuntimeError):
    """资料页在超时内没有打开。"""


def open_profile_pane(rt, friend: str, *, timeout: float = 10.0, poll: float = 0.4):
    """打开好友资料页（对应 Windows `Navigator.open_friend_profile` 的面板路径）。

    流程与 Windows 一致：开「聊天信息」面板 -> 点好友**名字按钮**（头像区）->
    右侧替换为资料页。真机（2026-12-03，郭柄谦）：资料页是**右侧替换面板**
    （非独立窗口），字段全部是可见 label，可读。

    返回资料页内**可见命名元素**列表（供 parse_profile 解析）。
    """
    import re as _re
    # 幂等（带身份判据，真机教训：只看标记会把**别人**的资料页当目标页）：
    # 标记存在且同屏有目标名字才复用；否则开会话 + 走聊天信息面板
    els0 = [e for e in rt.app_elements() if e.is_visible()]
    if _profile_matches(els0, friend):
        return els0
    _ensure_chat_view(rt)       # 可能在通讯录/收藏等页 -> 先回聊天视图
    rt.open_chat(friend)        # 与 Windows open_friend_profile 同：先开会话
    time.sleep(0.5)
    panels.open_chat_info(rt)   # hover+点击+语义判据（已真机验证的实现）
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        els = rt.app_elements()
        # 名字按钮：panel 区（右半）role=button 且名字 == friend
        btn = None
        for e in els:
            if (getattr(e, 'role', '') or '').lower() not in ('button', 'push button'):
                continue
            try:
                if not e.is_visible():
                    continue
                rr = e.rectangle()
            except Exception:
                continue
            if (e.window_text() or '').strip() == friend and rr.left > 1050:
                btn = e
                break
        if btn is not None:
            rr = btn.rectangle()
            rt.x11.move(rr.center.x, rr.center.y)
            time.sleep(0.3)
            rt.x11.click(rr.center.x, rr.center.y)
            break
        time.sleep(poll)
    else:
        raise ProfileNotOpened(f'聊天信息面板里没找到 {friend!r} 的名字按钮')
    # 等资料页语义标记
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        els = [e for e in rt.app_elements()
               if e.is_visible() and (e.window_text() or '').strip()]
        if any((e.window_text() or '').strip() in PROFILE_MARKERS for e in els):
            return els
        time.sleep(poll)
    raise ProfileNotOpened(f'{timeout:.0f}s 内资料页未打开（无 {PROFILE_MARKERS} 标记）')


def parse_profile(elements) -> dict:
    """把资料页可见元素解析成字段 dict（纯函数，可单测）。

    真机排布：``昵称：``/``微信号：``/``地区：`` 是"标签：+右侧值"同行成对；
    ``备注``/``共同群聊``/``来源``/``添加时间`` 是左键名 + 右值同行成对；
    顶部大字是显示名。全部按 **同 y 行、右邻即值** 的规则配对。
    """
    named = []
    for e in elements:
        try:
            if not e.is_visible():
                continue
            rr = e.rectangle()
        except Exception:
            continue
        n = (e.window_text() or '').strip()
        if n:
            named.append((n, rr))
    named.sort(key=lambda t: (t[1].top, t[1].left))
    out: dict = {}
    for i, (n, rr) in enumerate(named):
        key = n.rstrip('：:')
        if not key or key == n and not n.endswith(('：', ':')):
            # 非"标签："形态：若是同行左列的键名（备注/共同群聊/来源/添加时间）
            if key in ('备注', '共同群聊', '来源', '添加时间', '朋友圈'):
                val = ''
                for n2, rr2 in named[i + 1:]:
                    if rr2.top > rr.top + 25:
                        break
                    if rr2.left > rr.left and (n2, rr2) != (n, rr):
                        val = n2
                        break
                out[key] = val
            continue
        # "标签：" 形态：取右侧最近的非标签值
        val = ''
        for n2, rr2 in named[i + 1:]:
            if rr2.top > rr.top + 25:
                break
            if rr2.left > rr.left and not n2.endswith(('：', ':')):
                val = n2
                break
        out[key] = val
    # 显示名：资料页区域（右半）最上方的大字 label（真机教训：不加区域约束会
    # 命中左侧栏「微信」等按钮文案）
    for n, rr in named:
        if rr.height >= 24 and 140 < rr.top < 220 and rr.left >= 1050 \
                and not n.endswith(('：', ':')) and n not in ('更多',):
            out.setdefault('显示名', n)
            break
    return out


def get_friend_profile(rt, friend: str, head_image: str = None, *,
                       timeout: float = 10.0) -> dict:
    """获取好友资料（对应 Windows `Contacts.get_friend_profile`）。

    返回资料页全部可读字段（键去掉结尾冒号；含 显示名/昵称/微信号/地区/
    备注/共同群聊/来源/添加时间）。`head_image` 暂不支持导出头像（会抛
    NotImplementedError）——需要图片预览窗另存链路，尚未移植。
    """
    if head_image:
        raise NotImplementedError(
            '[pyweixin.linux] get_friend_profile(head_image=...) 头像导出尚未'
            '移植（需要图片预览窗另存链路）；先读文字字段')
    els = open_profile_pane(rt, friend, timeout=timeout)
    return parse_profile(els)


def get_common_groups(rt, friend: str, *, timeout: float = 10.0) -> list:
    """获取我与某好友的共同群聊名称（对应 Windows `Contacts.get_common_groups`）。

    真机（2026-12-03，郭柄谦）：资料页「共同群聊」行**点右侧数值标签**（如
    `3个`）弹出 `list '共同群聊'` 浮层，成员即群名。点行本身是 NOOP（实测）。
    """
    els = open_profile_pane(rt, friend, timeout=timeout)
    # 找「共同群聊」行 + 右侧数值标签
    row_y = None
    value = None
    for e in els:
        if not e.is_visible():
            continue
        n = (e.window_text() or '').strip()
        rr = e.rectangle()
        if n == '共同群聊':
            row_y = rr.top
    if row_y is None:
        raise ProfileNotOpened('资料页里没有「共同群聊」区块')
    import re as _re
    for e in els:
        n = (e.window_text() or '').strip()
        if _re.fullmatch(r'\d+个?', n) and abs(e.rectangle().top - row_y) < 25:
            value = e
            break
    if value is None:
        raise ProfileNotOpened('「共同群聊」行没有可点的数值标签')
    rr = value.rectangle()
    rt.x11.click(rr.center.x, rr.center.y)
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        names = []
        for e in rt.app_elements():
            if (getattr(e, 'role', '') or '').lower() == 'list' \
                    and (e.window_text() or '').strip() == '共同群聊':
                for it in e.children():
                    try:
                        if it.is_visible() and it.rectangle().width > 0:
                            names.append((it.window_text() or '').strip())
                    except Exception:
                        continue
        if names:
            # 关掉浮层：点安全空白位（menu.MENU_DISMISS_POINT 同款）
            rt.x11.click(1000, 100)
            return names
        time.sleep(0.3)
    raise ProfileNotOpened('点数值后「共同群聊」浮层未出现')


def read_contact_profile(rt, name: str, *, previous: Optional[dict] = None,
                          timeout: float = 8.0, poll: float = 0.3):
    """通讯录里点某个联系人行 -> 资料页 -> 字段 dict（2026-12-03 真机：行点击
    直接开资料页，标记 朋友资料/共同群聊 可见）。"""
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        row = None
        for e in rt.app_elements():
            if (getattr(e, 'role', '') or '').lower() != 'list item':
                continue
            try:
                rr = e.rectangle()
            except Exception:
                continue
            if (e.window_text() or '').strip() == name and e.is_visible() \
                    and rr.left < 400 and rr.width > 0:
                row = e
                break
        if row is not None:
            rr = row.rectangle()
            rt.x11.click(rr.center.x, rr.center.y)
            break
        time.sleep(poll)
    else:
        raise ProfileNotOpened(f'通讯录里找不到联系人行 {name!r}')
    t0 = time.monotonic()
    last = None
    while time.monotonic() - t0 < timeout:
        els = [e for e in rt.app_elements()
               if e.is_visible() and (e.window_text() or '').strip()]
        if any((e.window_text() or '').strip() in PROFILE_MARKERS for e in els):
            prof = parse_profile(els)
            # 新鲜度判据（真机教训：点下一行后面板先是**上一人的残影**）：
            # 给了 previous 必须等到内容变化；且字段渐进渲染，要**连续两次
            # 一致**才算稳定
            if previous is not None and prof == previous:
                last = None
            elif prof == last:
                return prof
            else:
                last = prof
        time.sleep(poll)
    raise ProfileNotOpened(f'点 {name!r} 后资料页未刷新（仍是上一人的内容？）')


def _section_details(rt, prefix: str, interval: float,
                     is_json: bool, limit: Optional[int] = None):
    """按分区逐行点开资料页采集（get_*_detail 族共用内核）。

    残影判据 + 稳定性判据（2026-12-03 真机各抓一例）沿用
    `read_contact_profile`；单个失败不断全量（Windows 同为尽力收集）。"""
    import json as _json
    names, _stats = collect_section(rt, _contacts_list(rt), prefix,
                                    max_screens=20, step=3)
    out = []
    prev = None
    for name in (names[:limit] if limit else names):
        try:
            prof = read_contact_profile(rt, name, previous=prev, timeout=5.0)
            out.append(prof)
            prev = prof
        except Exception as exc:
            out.append({'显示名': name, 'error': f'{type(exc).__name__}: {exc}'})
        time.sleep(max(0.0, float(interval or 0)))
    return _json.dumps(out, ensure_ascii=False) if is_json else out


def get_wecom_friends_detail(rt, interval: float = 0.1, is_maximize=None,
                             close_weixin=None, is_json: bool = False, *,
                             limit: Optional[int] = None):
    """企业微信联系人详情（对应 Windows `Contacts.get_wecom_friends_detail`）。

    「企业微信联系人」分区逐行采集（get_friends_detail 同内核）。"""
    return _section_details(rt, '企业微信联系人', interval, is_json, limit)


def get_serAcc_detail(rt, interval: float = 0.1, is_maximize=None,
                      close_weixin=None, is_json: bool = False, *,
                      limit: Optional[int] = None):
    """服务号详情（对应 Windows `Contacts.get_serAcc_detail`）。

    ⚠ 已记录差异：Linux 客户端**公众号与服务号同一分区**（与
    `get_serAcc_info`/`get_offAcc_info` 同分区的事实一致），无法仅凭列表区分
    两者；本函数与 `get_offAcc_detail` 返回同一切片。"""
    return _section_details(rt, '公众号、服务号', interval, is_json, limit)


def get_offAcc_detail(rt, interval: float = 0.1, is_maximize=None,
                      close_weixin=None, is_json: bool = False, *,
                      limit: Optional[int] = None):
    """公众号详情（对应 Windows `Contacts.get_offAcc_detail`）。

    与 `get_serAcc_detail` 同分区同切片（见上，已记录差异）。"""
    return _section_details(rt, '公众号、服务号', interval, is_json, limit)


def get_friends_detail(rt, interval: float = 0.1, is_maximize=None,
                       close_weixin=None, is_json: bool = False,
                       *, limit: Optional[int] = None):
    """获取通讯录内好友信息（对应 Windows `Contacts.get_friends_detail`）。

    逐个点通讯录联系人行 -> 资料页 -> 字段 dict。与 Windows 同为"全量遍历"；
    `limit` 是 Linux 扩展（限前 N 个，便于验证/节流），默认不限。
    `is_json=True` 返回 json 字符串（与 Windows 同）。
    """
    return _section_details(rt, '联系人', interval, is_json, limit)


def _contacts_list(rt):
    """通讯录列表容器（role=list、名字含『联系人』或通讯录主列表）。"""
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() == 'list' and e.is_visible():
            rr = e.rectangle()
            if rr.left < 400 and rr.width > 0:
                return e
    raise ProfileNotOpened('找不到通讯录列表容器')


def open_my_profile(rt, *, timeout: float = 8.0, poll: float = 0.3) -> list:
    """打开「我」的资料浮层（对应 Windows `Navigator.open_my_profile`）。

    Windows：点侧边栏「微信」按钮上方的**头像位**（MousePos.AvatarPos）->
    find_Popover。Linux 同一坐标族：`导航`工具栏顶与「微信」按钮顶的中点
    （2026-12-03 真机 (211,110) 命中，弹出 own-profile 浮层：显示名/微信号/
    地区/发消息）。幂等：浮层已开则直接返回。
    """
    els = [e for e in rt.app_elements() if e.is_visible()]
    if _own_profile_open(els):
        return els
    btn = None
    toolbar = None
    for e in els:
        if (getattr(e, 'role', '') or '').lower() not in ('button', 'push button',
                                                          'tool bar'):
            continue
        n = (e.window_text() or '').strip()
        rr = e.rectangle()
        if n in ('微信', 'Weixin', 'WeChat') and rr.left < 250:
            btn = e
        if n == '导航' and rr.left < 250:
            toolbar = e
    if btn is None or toolbar is None:
        raise ProfileNotOpened('找不到侧边栏「微信」按钮/导航工具栏（版本差异？）')
    brr, trr = btn.rectangle(), toolbar.rectangle()
    cx = brr.left + brr.width // 2
    cy = (trr.top + brr.top) // 2          # 头像位 = 工具栏顶与按钮顶的中点
    rt.x11.click(cx, cy)
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        els = [e for e in rt.app_elements() if e.is_visible()]
        if _own_profile_open(els):
            return els
        time.sleep(poll)
    raise ProfileNotOpened('点头像位后「我」的资料浮层未出现')


def _own_profile_open(els) -> bool:
    """own-profile 浮层判据：**左半屏**的 `微信号：` 标签。

    真机教训：好友资料页也有 `微信号：`（右半屏），判据不带区域会把旧的
    联系人资料页误认成「我」的浮层（2026-12-03 实测中招）。
    """
    return any((e.window_text() or '').strip() == '微信号：'
               and e.rectangle().left < 600 for e in els)


def parse_my_profile(els) -> dict:
    """解析「我」的资料浮层字段（纯函数）：标签：+值 配对 + 顶部大字=昵称。

    浮层在**左半屏**（好友资料页在右半），故不套右半区域约束；排除搜索框等
    UI 文案。
    """
    named = []
    for e in els:
        try:
            rr = e.rectangle()
        except Exception:
            continue
        n = (e.window_text() or '').strip()
        # 只取**左半屏浮层**：真机教训——同屏可能还有右半的好友资料页，
        # 不设区域会把好友的「微信号」配进「我」的资料（2026-12-03 实测中招）
        if n and 250 < rr.left < 600:
            named.append((n, rr))
    named.sort(key=lambda t: (t[1].top, t[1].left))
    out = {}
    for i, (n, rr) in enumerate(named):
        if not n.endswith(('：', ':')):
            continue
        key = n.rstrip('：:')
        val = ''
        for n2, rr2 in named[i + 1:]:
            if rr2.top > rr.top + 25:
                break
            if rr2.left > rr.left and not n2.endswith(('：', ':')):
                val = n2
                break
        out.setdefault(key, val)
    for n, rr in named:
        # 昵称 = 浮层顶部大字：排除搜索框与标题栏窗口按钮（真机教训：不排
        # 「置顶」这类标题栏文案会命中 y=61 的窗口按钮）
        if 110 < rr.top < 160 and n not in ('搜索', '置顶', '最小化', '最大化',
                                            '关闭', '更多') \
                and not n.endswith(('：', ':')):
            out.setdefault('昵称', n)
            break
    return out


def check_my_info(rt, head_image: str = None, *, timeout: float = 8.0) -> dict:
    """查看个人信息（对应 Windows `Contacts.check_my_info`）。

    返回 ``{'昵称','微信号','wxid','地区'}``（Windows 同键集）；`wxid` 与
    Windows 一样取 `Tools.get_current_wxid()`。`head_image` 头像导出未移植
    （与 get_friend_profile 同，显式报错）。真机交叉校验：昵称/微信号与
    设置页「账号」区一致（天枰座 / Xiao_874216562）。
    """
    if head_image:
        raise NotImplementedError(
            '[pyweixin.linux] check_my_info(head_image=...) 头像导出尚未移植')
    els = open_my_profile(rt, timeout=timeout)
    out = parse_my_profile(els)
    # wxid 与 Windows 同源：账号目录推导（Tools.get_current_wxid 同一机制）
    from . import paths as _paths
    p = _paths.resolve()
    out['wxid'] = p.wxid if p is not None else ''
    return out


def open_seperate_dialog_window(rt, friend: str, select: bool = True,
                                window_minimize: bool = False, *,
                                timeout: float = 10.0, poll: float = 0.3):
    """单独打开某好友的聊天窗口（对应 Windows `Navigator.open_seperate_dialog_window`）。

    链：会话行**双击** -> 微信弹出独立聊天窗（2026-12-03 真机取证：出现过
    922x892 的独立 `微信` 窗口，AT-SPI/截图双确认）。返回新窗口的元素集。
    """
    _ensure_chat_view(rt)
    els = [e for e in rt.app_elements() if e.is_visible()]
    row = None
    for e in els:
        if (getattr(e, 'role', '') or '').lower() == 'list item' \
                and (e.window_text() or '').strip().startswith(friend) \
                and e.rectangle().left < 480 and e.rectangle().width > 0:
            row = e
            break
    if row is None:
        raise ProfileNotOpened(f'会话列表里找不到 {friend!r}')
    def _matches():
        return [e for e in rt.app_elements()
                if (getattr(e, 'role', '') or '').lower() in ('frame', 'window')
                and e.is_visible() and friend in (e.window_text() or '')]

    before = len(_matches())          # 内嵌聊天 frame 也叫好友名 -> 基线差分
    rr = row.rectangle()
    rt.x11.click(rr.center.x, rr.center.y, count=2)     # 双击 = 独立窗
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if len(_matches()) > before:
            return [e for e in rt.app_elements() if e.is_visible()]
        time.sleep(poll)
    raise ProfileNotOpened(f'双击后 {timeout:.0f}s 内没有出现 {friend!r} 的独立聊天窗')
