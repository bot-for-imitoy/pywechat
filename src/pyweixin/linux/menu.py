'''
pyweixin.linux.menu
===================
上下文菜单的受控操作层。

**重要更正**：早前结论"右键菜单在 AT-SPI 不可见"是错的 —— 真实原因是右键坐标
没点在气泡上（消息行宽 900+ px，气泡只占最右侧一小块）。点在气泡上后，菜单是一个
独立的顶层 X 窗口（`wechat` 162x360），10 个 `menu item` **全部可读、带坐标**。

所以本模块**不走坐标盲点**，而是：

1. 用 AT-SPI 找 `menu item`（名字 + 矩形）；
2. 每个菜单项都必须**唯一命中**才点，多于一个或零个都报错；
3. 点之前截图、点之后立刻检查模态框（有就取消并报错）；
4. 只允许点"无副作用"白名单里的项，其它一律拒绝（默认拒绝，显式放行）。

安全默认：`click()` 只接受 `ALLOWED_SAFE_ITEMS` 里的文案（引用/复制/收藏/多选…）；
`删除`、`转发`、`翻译` 等不在白名单，调用即抛 `MenuItemBlocked`。
'''
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

from .panels import abort_if_modal, modal_open

#: 允许点击的"无副作用/可逆"菜单项
ALLOWED_SAFE_ITEMS = frozenset({
    '引用', '复制', '收藏', '多选', '提醒', '放大阅读',
    # 另存为/保存：把聊天内容**复制到用户指定目录**，无破坏性；
    # Messages.save_media 移植（2026-12-03）依赖此项
    '另存为...', '另存为', '保存', '保存为...',
})

#: 明确禁止（需要单独授权 + 人工确认）
DANGEROUS_ITEMS = frozenset({
    '删除', '转发...', '转发', '撤回', '举报',
})


#: 打开菜单的最大尝试轮数（硬上限）。失败重试必须有上限，
#: 超限就报错退出，不要无限重试把界面点乱。
MAX_OPEN_ATTEMPTS = 2


class MenuError(RuntimeError):
    kind = 'menu_error'

    def __init__(self, message: str, kind: Optional[str] = None):
        if kind:
            self.kind = kind
        super().__init__(f'[{self.kind}] {message}')


class MenuItemBlocked(MenuError, PermissionError):
    kind = 'item_blocked'


class MenuItemAmbiguous(MenuError):
    kind = 'ambiguous'


@dataclass(frozen=True)
class MenuItem:
    name: str
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self) -> tuple[int, int]:
        return self.x + self.w // 2, self.y + self.h // 2

    def to_dict(self) -> dict:
        return {'name': self.name, 'x': self.x, 'y': self.y,
                'w': self.w, 'h': self.h}


def _fresh_walk():
    """直接遍历 AT-SPI 桌面（不用缓存快照），返回所有 menu item。

    **调用 get_desktop 前必须先探测总线**：没有会话总线时 glib 会 abort，
    进程 core dump，Python 的 try/except 抓不到（见 atspi.bus_available）。
    """
    import gi
    gi.require_version('Atspi', '2.0')
    from gi.repository import Atspi
    from ..platform.linux import atspi as _atspi_mod
    _atspi_mod.ensure_bus_env()
    Atspi.init()
    desktop = Atspi.get_desktop(0)
    items: list[MenuItem] = []

    def walk(node, depth=0):
        try:
            role = node.get_role_name() or ''
        except Exception:
            return
        if role == 'menu item':
            try:
                e = node.get_extents(Atspi.CoordType.SCREEN)
                items.append(MenuItem(node.get_name() or '', e.x, e.y, e.width, e.height))
            except Exception:
                pass
        if depth > 14:
            return
        try:
            n = node.get_child_count()
        except Exception:
            return
        for i in range(n):
            child = node.get_child_at_index(i)
            if child is not None:
                walk(child, depth + 1)

    for i in range(desktop.get_child_count()):
        walk(desktop.get_child_at_index(i))
    return items


def list_items(timeout: float = 1.5) -> list[MenuItem]:
    """等菜单出现并返回条目；超时返回空列表。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        items = _fresh_walk()
        if items:
            return items
        time.sleep(0.15)
    return []


def open_message_menu(rt, message_element, *, timeout: float = 1.5) -> list[MenuItem]:
    """对一条消息打开右键菜单。

    坐标取"气泡侧"：自己发的消息气泡右对齐，所以点 `item.right - 100`；
    对方的消息气泡左对齐，点 `item.left + 100`。这里两种都试。
    """
    rect = message_element.rectangle()
    cy = rect.top + rect.height // 2
    candidates = [rect.right - 100, rect.left + 100]
    tried = []
    for x in candidates:
        rt.x11.click(x, cy, button=3)
        tried.append((x, cy))
        items = list_items(timeout=timeout)
        if items:
            return items
    # H3（插件组移交）：失败必须带上下文——清理脚本的静默失败全部溯源于此。
    text = ''
    try:
        text = (message_element.window_text() or '')[:40]
    except Exception:
        pass
    chat = ''
    try:
        chat = str(rt.client.current_chat() or '')
    except Exception:
        pass
    raise MenuError(
        '右键后没有出现菜单（坐标可能没落在气泡上）'
        f' | 尝试落点={tried} 消息矩形={rect} 消息={text!r} 当前会话={chat!r}',
        kind='no_menu')


def find(items: list[MenuItem], name: str) -> MenuItem:
    """按名字找菜单项；必须唯一命中。"""
    hits = [i for i in items if i.name.strip() == name]
    if len(hits) != 1:
        raise MenuItemAmbiguous(
            f'菜单项 {name!r} 命中 {len(hits)} 个（需唯一）：'
            f'{[i.name for i in items]}')
    return hits[0]


def click(rt, item: MenuItem, *, allow_safe_only: bool = True,
          allow_dialog: bool = False,
          settle: float = 0.6, evidence: Optional[str] = None) -> dict:
    """单击一个菜单项（默认只允许无副作用项）。

    `allow_dialog=True`：点击后**预期弹出对话框**（如「另存为...」的保存框），
    此时跳过"模态框即中止"的熔断——对话框由调用方显式驱动（fail-closed 的
    语义在对话框驱动里，如 `dialogs.choose_folder`）。白名单检查照旧。
    """
    name = item.name.strip()
    if allow_safe_only and name not in ALLOWED_SAFE_ITEMS:
        raise MenuItemBlocked(
            f'菜单项 {name!r} 不在安全白名单 {sorted(ALLOWED_SAFE_ITEMS)} 内，'
            f'需要单独授权')
    if evidence:
        rt.x11.screenshot(evidence)
    x, y = item.center
    rt.x11.click(x, y)
    time.sleep(settle)
    if not allow_dialog and modal_open(rt):
        abort_if_modal(rt)
        raise MenuError(f'点击 {name!r} 后出现了模态框，已停止（未按 Esc、未点确定）',
                        kind='modal_after_click')
    return {'clicked': name, 'at': (x, y)}


#: 关掉弹出菜单用的「安全空白落点」（屏幕坐标）。
#: 实测（2026-11-30 22:45，3/3）：菜单打开时点聊天头部空白 `(1000,100)` 能关掉菜单，
#: 且不改变会话列表、不弹模态框。**绝不用 Esc**：面板/菜单打开时按 Esc 不关闭面板，
#: 反而会叠出「确定退出登录？」确认框（见 docs/MENU-MAP.md 9.9）。
MENU_DISMISS_POINT = (1000, 100)

#: 关闭后确认菜单已消失的轮询次数上限（每次 0.2s）
DISMISS_POLLS = 10


def menu_open() -> bool:
    """当前是否有弹出的菜单（`role=menu item` 是否存在）。"""
    return bool(list_items(timeout=0.2))


def dismiss(rt, *, settle: float = 0.3) -> bool:
    """幂等关闭弹出菜单：点菜单外空白。**不使用 Esc**。

    返回关闭后是否已无菜单。已经是关的也返回 True（幂等）。
    点击落点固定在 `MENU_DISMISS_POINT`（聊天头部空白），
    不会触达底部危险区、也不会改变会话列表。
    """
    if not menu_open():
        return True
    x, y = MENU_DISMISS_POINT
    rt.x11.click(x, y)
    for _ in range(DISMISS_POLLS):
        time.sleep(settle / DISMISS_POLLS if settle else 0.05)
        if not menu_open():
            return True
    return False


def close(rt, settle: float = 0.4) -> None:
    """兼容旧调用名：等同于 :func:`dismiss`，**不按 Esc**。"""
    dismiss(rt, settle=settle)


# --------------------------------------------------------------------------- #
# 会话列表右键菜单
# --------------------------------------------------------------------------- #
#: 会话菜单项（实测文案；部分项会随状态变化，如「置顶」↔「取消置顶」）
SESSION_MENU_ITEMS = ('置顶', '取消置顶', '标为未读', '标为已读',
                      '消息免打扰', '允许消息通知', '收进「折叠的聊天」',
                      '独立窗口显示', '不显示', '删除')

#: 会话菜单里**绝不允许自动点击**的项
SESSION_MENU_DANGEROUS = frozenset({'删除', '不显示'})

#: 会切换状态的项 -> (期望的新文案, 对应的还原文案)
SESSION_TOGGLES = {
    '置顶': ('取消置顶', '置顶'),
    '取消置顶': ('置顶', '取消置顶'),
    # 实测：开启免打扰后菜单项变成「允许消息通知」（不是"取消消息免打扰"）
    '消息免打扰': ('允许消息通知', '消息免打扰'),
    '允许消息通知': ('消息免打扰', '允许消息通知'),
}


def open_session_menu(rt, session_row, *, timeout: float = 1.5) -> list[MenuItem]:
    """对会话列表行打开右键菜单。

    实测（2026-11-29）：消息气泡右键能弹菜单，但**会话行右键在当前环境没有反应**
    （普通/慢速右键、元素中心与用户给的坐标都试过）。这里保留实现，
    弹不出来就抛 `MenuError(kind='no_menu')`，不重试、不盲点菜单项。
    """
    rect = session_row.rectangle()
    cy = rect.top + rect.height // 2
    for x, y in ((rect.left + 90, cy),
                 (rect.left + 150, cy),
                 (rect.left + rect.width // 2, cy)):
        # 关键：必须先悬停约 0.45s 再右键，微信才认（立刻右键不弹菜单）
        rt.x11.move(x, y)
        time.sleep(0.45)
        # 注意 move=False：否则 mousemove 会重置悬停状态，菜单不弹
        rt.x11.click(x, y, button=3, move=False)
        items = list_items(timeout=timeout)
        if items:
            return items
    raise MenuError('会话行右键没有弹出菜单（当前环境未能复现）', kind='no_menu')


def click_session_item(rt, items: list[MenuItem], name: str, *,
                       settle: float = 0.8, evidence: str = None) -> dict:
    """点击会话菜单项；删除/不显示一律拒绝。"""
    if name in SESSION_MENU_DANGEROUS:
        raise MenuItemBlocked(f'会话菜单项 {name!r} 属于不可逆操作，已拒绝')
    item = find(items, name)
    if evidence:
        rt.x11.screenshot(evidence)
    x, y = item.center
    rt.x11.click(x, y)
    time.sleep(settle)
    return {'clicked': name, 'at': (x, y)}


# --------------------------------------------------------------------------- #
# 稳健版会话菜单打开（轮询 + 多落点 + 顶层窗口校验）
# --------------------------------------------------------------------------- #
def _top_level_windows() -> list[str]:
    """xwininfo -root -tree 的顶层窗口行（用于确认有没有浮层盖住主窗口）。"""
    import subprocess
    try:
        out = subprocess.run(['xwininfo', '-root', '-tree'], capture_output=True,
                             text=True, timeout=5).stdout
    except Exception:
        return []
    lines = []
    for ln in out.splitlines():
        s = ln.strip()
        if s.startswith('0x') and '"' in s:
            lines.append(s)
    return lines


def blockers() -> list[str]:
    """已知会遮住主窗口、且会吃掉点击的顶层窗口（如搜一搜）。"""
    out = []
    for ln in _top_level_windows():
        if '搜一搜' in ln or 'Sogou' in ln:
            out.append(ln)
    return out


def open_session_menu_robust(rt, session_row, *, attempts: int = MAX_OPEN_ATTEMPTS,
                             poll_timeout: float = 2.0,
                             poll_interval: float = 0.2,
                             hover: float = 0.45) -> dict:
    """稳健打开会话菜单。

    流程（按用户给的规程）：
    1. 动态读行矩形（不缓存）；
    2. 落点依次 left+150 / left+90 / 居中；
    3. 每个落点：move → 悬停 hover → click 3（move=False）→ **轮询** poll_timeout 秒；
    4. 轮询期间每 poll_interval 检查 AT-SPI 的 menu item，出现即返回；
    5. 全部失败则**幂等关闭**（点空白，不按 Esc）后返回诊断信息（不抛）。

    `attempts` 上限被 `MAX_OPEN_ATTEMPTS` 夹住：失败重试必须有上限，
    否则会把界面点乱。调用方拿到 ``ok=False`` 应停止，不要无限重试。
    """
    attempts = max(1, min(int(attempts), MAX_OPEN_ATTEMPTS))
    diag = {'attempts': [], 'blockers': blockers()}
    rect = session_row.rectangle()
    cy = rect.top + rect.height // 2
    points = [rect.left + 150, rect.left + 90, rect.left + rect.width // 2]

    for _attempt in range(attempts):
        for x in points:
            # 动态重读矩形：列表可能因排序/滚动变化
            try:
                rect = session_row.rectangle()
                cy = rect.top + rect.height // 2
            except Exception:
                pass
            rt.x11.move(x, cy)
            time.sleep(hover)
            rt.x11.click(x, cy, button=3, move=False)
            deadline = time.time() + poll_timeout
            seen = 0
            while time.time() < deadline:
                items = list_items(timeout=0.05)
                if items:
                    diag['attempts'].append({'x': x, 'y': cy, 'ok': True,
                                             'items': [i.name for i in items]})
                    return {'ok': True, 'items': items, 'point': (x, cy),
                            'attempts': diag['attempts'], 'blockers': diag['blockers']}
                seen += 1
                time.sleep(poll_interval)
            diag['attempts'].append({'x': x, 'y': cy, 'ok': False, 'polls': seen})
            # 关掉可能残留的菜单：点空白，**不按 Esc**（Esc 会弹退出登录确认框）
            diag['attempts'][-1]['dismissed'] = dismiss(rt)
    return {'ok': False, 'items': [], 'attempts': diag['attempts'],
            'blockers': diag['blockers']}
