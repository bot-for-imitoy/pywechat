'''
pyweixin.linux.history
======================
历史消息滚动原型（`pull_messages` / `dump_chat_history` 的共用内核）。

消息列表也是虚拟列表：只渲染可见项。所以"往上读历史"只能：

    滚上去 → 等重绘 → 读当前一屏 → 与已采集序列做**重叠合并** → 重复

为什么不用名字去重：消息正文重复很常见（连发两条"好的"），名字去重会丢消息。
这里用 `scrolling.merge_overlap` 做"末尾 == 开头"的最长重叠拼接。

只读：只滚动，不点击任何消息。
'''
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

from ..platform.base import iter_depth_first
from .empirical import TIME_ONLY, classify_text
from .scrolling import merge_overlap, scroll_by


@dataclass
class HistoryStats:
    screens: int = 0
    rows_per_screen: list[int] = field(default_factory=list)
    added: int = 0
    stopped_reason: str = ''

    def to_dict(self) -> dict:
        return {'screens': self.screens, 'rows_per_screen': self.rows_per_screen,
                'added': self.added, 'stopped_reason': self.stopped_reason}


def _read_screen(container) -> list[str]:
    if hasattr(container, 'resolve'):
        try:
            container = container.resolve()
        except Exception:
            pass
    out = []
    for el in container.children():
        name = (el.window_text() or '').strip()
        if not name or TIME_ONLY.match(name):
            continue
        out.append(name)
    return out


def collect_history(rt, container, *, max_screens: int = 5, step: int = 3,
                    settle: float = 0.5,
                    restore_bottom: bool = True) -> tuple[list[str], HistoryStats]:
    '''向上滚动采集消息（按时间正序返回：最旧 → 最新）。'''
    stats = HistoryStats()
    acc = _read_screen(container)
    stats.rows_per_screen.append(len(acc))

    for _ in range(max_screens):
        before = len(acc)
        scroll_by(rt, container, step)         # 向上
        time.sleep(settle)
        screen = _read_screen(container)
        stats.rows_per_screen.append(len(screen))
        # 向上滚：新读出的是"更旧的一屏"，要前置拼接
        acc = merge_overlap(screen, acc)
        stats.screens += 1
        stats.added += len(acc) - before
        if len(acc) == before:
            stats.stopped_reason = 'no_new'
            break
    else:
        stats.stopped_reason = 'max_screens'

    if restore_bottom:
        try:
            scroll_by(rt, container, -step * (stats.screens + 2))
            time.sleep(settle)
        except Exception:
            pass
    return acc, stats


def to_messages(names: list[str], limit: Optional[int] = None) -> list[dict]:
    '''把采集到的文本行转成消息 dict（类型按前缀推断，发送者未知）。'''
    rows = names[-limit:] if limit else names
    return [{'content': n, 'type': classify_text(n), 'sender': None, 'role': 'list item'}
            for n in rows]


# --------------------------------------------------------------------------- #
# 聊天记录窗口链（2026-12-03 真机实测结构）
# open_chat_history / activate_chatHistoryList / traverse_chatHistoryList /
# select_chatHistoryList —— 对应 Windows `Navigator.open_chat_history` 与
# `Tools/utils` 同名函数。
#
# 真机结构（文件传输助手，4.13.x）：
#   frame '与"X"的聊天记录' -> page tab list '消息类型'
#       (文件/图片与视频/链接/音乐/小程序/视频号/日期，**无「群成员」**)
#   -> list '聊天记录'（多个 0x0 状态残影 + 1 个可见的）
#   -> list item '正文 …时间'（**kids=0，无发送者子控件**）
# --------------------------------------------------------------------------- #

#: Linux 实际存在的分区（Windows 多 '群成员'、'音乐'叫 '音乐与音频'）
HISTORY_TABS = ('文件', '图片与视频', '链接', '音乐', '小程序', '视频号', '日期')

#: Windows 名 -> Linux 名（语义等价映射）
_TAB_ALIASES = {'音乐与音频': '音乐'}


class HistoryWindowNotFound(LookupError):
    '''聊天记录窗口没出现/找不到。'''


def find_history_frame(rt, friend: Optional[str] = None):
    '''找聊天记录窗口 frame（标题含「聊天记录」，可选校验含好友名）。'''
    for el in rt.app_elements():
        if (getattr(el, 'role', '') or '').lower() not in ('frame', 'dialog', 'window'):
            continue
        try:
            if not el.is_visible():
                continue
        except Exception:
            continue
        title = (el.window_text() or '').strip()
        if '聊天记录' in title and (friend is None or friend in title):
            return el
    return None


def _tree(root):
    '''root 的全部后代（含 root）。真机教训:LinuxElement.descendants() **必填
    选择器**，裸调用抛 UnsupportedSelector；一律用 children() 递归。'''
    return [el for _d, el in iter_depth_first([root])]


def _fresh_frame(rt, window):
    """按标题重新找一次聊天记录窗口：`children()` 读的是绑定时快照，
    跨状态（切分区/滚动）复用旧元素会读到残影（Tools._fresh_rows 同族教训）。"""
    if isinstance(window, str):
        return find_history_frame(rt, window)
    want = (window.window_text() or '') if window is not None else ''
    fresh = find_history_frame(rt, None)
    if fresh is not None and (not want or (fresh.window_text() or '') == want):
        return fresh
    return fresh if fresh is not None else window


def history_list(rt, frame):
    '''聊天记录窗口里的**可见且有内容**的 `list '聊天记录'`（跳过 0x0 残影）。'''
    found = None
    for el in _tree(frame):
        if (getattr(el, 'role', '') or '').lower() != 'list':
            continue
        if (el.window_text() or '').strip() != '聊天记录':
            continue
        try:
            rect = el.rectangle()
            kids = el.children()
        except Exception:
            continue
        if rect.width > 0 and rect.height > 0 and kids:
            found = el      # 多候选取树序最后一个（真机：残影在前、真列表在后）
    return found


def open_chat_history(rt, friend: str, tab: Optional[str] = None, *,
                      timeout: float = 12.0, poll: float = 0.4):
    '''打开某会话的聊天记录窗口（对应 Windows `Navigator.open_chat_history`）。

    流程与 Windows 一致：打开会话 -> 点标题栏「聊天记录」语义按钮（hover+点，
    与「聊天信息」同族）-> 等窗口。`tab` 可选切分区（语义点击 page tab）。

    与 Windows 的差异：
    * 返回聊天记录 **frame 元素**（Windows 返回 WindowSpecification；语义等价）；
    * 分区名映射：Windows `音乐与音频` -> Linux `音乐`；**`群成员` 分区 Linux
      不存在**（真机 7 个 tab），传入即抛 ValueError；
    * 标题按语义匹配（含「聊天记录」+ 好友名），不做逐语言正则。
    '''
    import re as _re
    if tab is not None:
        tab = _TAB_ALIASES.get(tab, tab)
        if tab not in HISTORY_TABS:
            raise ValueError(
                f'分区 {tab!r} 在 Linux 版不存在（真机只有 {HISTORY_TABS}；'
                f'Windows 的「群成员」分区 Linux 客户端未提供）')
    # 幂等：窗口已开就不再点「聊天记录」按钮（再点可能把窗口关掉）
    frame = find_history_frame(rt, friend)
    if frame is None:
        rt.open_chat(friend)
        els = rt.app_elements()
        btn = next((e for e in els
                    if (getattr(e, 'role', '') or '').lower() in ('button', 'push button')
                    and (e.window_text() or '').strip() == '聊天记录'
                    and e.is_visible()), None)
        if btn is None:
            raise HistoryWindowNotFound('找不到「聊天记录」按钮（会话未打开或版本差异）')
        r = btn.rectangle()
        rt.x11.move(r.center.x, r.center.y)     # hover（与聊天信息按钮同族经验）
        time.sleep(0.3)
        rt.x11.click(r.center.x, r.center.y)
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            frame = find_history_frame(rt, friend)
            if frame is not None:
                break
            time.sleep(poll)
        if frame is None:
            raise HistoryWindowNotFound(f'{timeout:.0f}s 内聊天记录窗口未出现')
    if tab is not None:
        for el in _tree(frame):
            if ((getattr(el, 'role', '') or '').lower() == 'page tab'
                    and (el.window_text() or '').strip() == tab
                    and el.is_visible()):
                rr = el.rectangle()
                rt.x11.click(rr.center.x, rr.center.y)
                time.sleep(0.6)
                break
    return frame


def activate_chatHistoryList(rt, chat_history_list) -> None:
    '''激活聊天记录列表以便按键遍历（对应 Windows `Tools.activate_chatHistoryList`）。

    Windows：鼠标移到列表激活位 + `{HOME}`×2。Linux：点列表**空区/中部**置焦
    （同 `activate_chatList` 的做法）+ Home×2。
    '''
    rect = chat_history_list.rectangle()
    rt.x11.click(rect.center.x, rect.center.y)
    time.sleep(0.2)
    rt.x11.key('Home')
    rt.x11.key('Home')


def traverse_chatHistoryList(rt, chat_history_window, number: int) -> list:
    '''遍历聊天记录列表取指定数量记录（对应 Windows `utils.traverse_chatHistoryList`）。

    返回 ``[(文本, 发送者, 类型)]``，与 `utils.traverse_chatList` 同约定：
    **发送者拿不到就是 None**（真机：历史项 kids=0，无 Windows 的 Button
    发送者子控件；群聊历史是否暴露发送者未取证）。

    Windows 用焦点游走（get_focused_element + runtime_id 去重）；Linux 改
    **滚动采集**（`collect_history`，与 pull_messages 同内核）：只读、不点消息。
    '''
    frame = _fresh_frame(rt, chat_history_window)
    if frame is None:
        raise HistoryWindowNotFound('没有可用的聊天记录窗口')
    container = history_list(rt, frame)
    if container is None:
        # 媒体分区（图片与视频/文件…）是**缩略图网格**：list item 直接铺在面板里，
        # 没有 `list '聊天记录'` 容器（2026-12-03 真机）
        items = _grid_items(rt, frame)
        rows = [(el.window_text() or '') for el in items]
        rows = rows[-int(number):] if number else rows
        return [(n, None, classify_text(n)) for n in rows]
    names, _stats = collect_history(rt, container, max_screens=max(1, number // 3 + 1))
    rows = names[-int(number):] if number else names
    out = []
    for n in rows:
        out.append((n, None, classify_text(n)))
    return out


def select_chatHistoryList(rt, chat_history_window):
    '''在聊天记录窗口内选中最新一条消息（对应 Windows `Tools.select_chatHistoryList`）。

    Windows 用键盘焦点游走并跳过系统消息（`mmui::ChatItemView`）；Linux 无
    class_name，改为：激活列表 -> `End`（跳到最新）-> 返回列表末项。
    系统消息**不做跳过**（无可区分信号，与 listen_on_newMemberJoin 同因）；
    真机该自绘列表 `is_selected` 恒 False、无 has_keyboard_focus 对应物，
    「选中最新一条」的可用语义 = End 之后的末项（最新）。
    '''
    frame = _fresh_frame(rt, chat_history_window)
    if frame is None:
        raise HistoryWindowNotFound('没有可用的聊天记录窗口')
    container = history_list(rt, frame)
    if container is None:
        items = _grid_items(rt, frame)     # 媒体分区网格
        return items[-1] if items else None
    activate_chatHistoryList(rt, container)
    rt.x11.key('End')
    time.sleep(0.3)
    fresh = history_list(rt, _fresh_frame(rt, chat_history_window)) or container
    rows = fresh.children()
    return rows[-1] if rows else None


def _grid_items(rt, frame) -> list:
    """媒体分区的缩略图网格项：可见且有真实几何的 `list item`（跳过 0x0 残影）。"""
    out = []
    for el in _tree(frame):
        if (getattr(el, 'role', '') or '').lower() != 'list item':
            continue
        try:
            if el.rectangle().width > 0 and el.rectangle().height > 0:
                out.append(el)
        except Exception:
            continue
    return out


def open_chat_search(rt, friend: str, keyword: str = None, *,
                     timeout: float = 10.0, poll: float = 0.3):
    """打开聊天记录搜索窗口（对应 Windows `Navigator.open_chatSearch_window`）。

    链（入口已真机确认）：开「聊天信息」面板 -> 点 `查找聊天内容` (1172,247)
    -> 聊天记录/搜索窗口（与 open_chat_history 同族的独立窗）。可选输关键词
    （Clipboard 粘贴；**不按回车** —— 与 `search.search` 同安全约定，纯浏览）。
    """
    from . import panels
    _ensure_chat_view_open(rt, friend)
    panels.open_chat_info(rt)
    els = [e for e in rt.app_elements() if e.is_visible()]
    btn = None
    for e in els:
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() == '查找聊天内容' and e.is_visible():
            btn = e
    if btn is None:
        raise HistoryWindowNotFound('聊天信息面板里找不到「查找聊天内容」按钮')
    r = btn.rectangle()
    rt.x11.move(r.center.x, r.center.y); time.sleep(0.3)
    rt.x11.click(r.center.x, r.center.y)
    t0 = time.monotonic()
    win = None
    while time.monotonic() - t0 < timeout:
        for e in rt.app_elements():
            role = (getattr(e, 'role', '') or '').lower()
            name = (e.window_text() or '')
            if role in ('frame', 'dialog', 'window') and e.is_visible() \
                    and ('聊天记录' in name or '搜索' in name or '查找' in name):
                win = e
                break
        if win is not None:
            break
        time.sleep(poll)
    if win is None:
        raise HistoryWindowNotFound('点「查找聊天内容」后搜索窗口未出现')
    if keyword:
        # 纯浏览：只粘贴关键词进搜索框，不回车（search.search 同安全约定）
        els = [e for e in rt.app_elements() if e.is_visible()]
        for e in els:
            if (getattr(e, 'role', '') or '').lower() in ('text', 'entry') \
                    and '搜索' in (e.window_text() or '') and e.is_visible():
                rr = e.rectangle()
                rt.x11.click(rr.center.x, rr.center.y)
                time.sleep(0.2)
                rt.paste_text(keyword)
                break
    return [e for e in rt.app_elements() if e.is_visible()]


def _ensure_chat_view_open(rt, friend):
    """确保目标会话已开（open_chat_search 的前置）。"""
    from . import contacts
    contacts._ensure_chat_view(rt)
    rt.open_chat(friend)
    import time as _t
    _t.sleep(0.5)
