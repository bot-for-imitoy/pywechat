'''
pyweixin.linux_auto
===================
Linux 下的最小可用 API:打开会话 / 发送消息 / 读取消息。

设计约束
--------
1. **收件人白名单(可选,默认不限制)**:与 Windows 端行为对齐 —— 默认可以发给任意
   会话。需要限制时显式传 ``allowed_recipients``::

       LinuxWeChat()                               # 不限制(默认)
       LinuxWeChat(allowed_recipients={'某个群'})   # 只允许这个会话

   校验发生在**真正按回车之前**,并且以"当前实际打开的会话名"为准,所以即使绕过
   `send_message` 直接调私有方法也拦得住。违反时抛 `RecipientNotAllowed`。
2. 读走 AT-SPI,写走 XTest;绝不注入微信进程、不改注册表、不逆向二进制。
3. 找不到控件时抛 `ElementNotFound` / `NotLoginError`,不做"猜一个坐标点下去"。
4. `open_chat` 只做导航/读取,不受白名单限制(Windows 端同样不拦)。

用法::

    from pyweixin import linux_auto as wx

    wx.is_logged_in()                       # True/False
    wx.open_chat('任意会话')                  # 打开会话(不受白名单限制)
    wx.send_message('任意会话', 'hello')      # 发送(默认不限制收件人)
    wx.read_messages(5)                     # [{'sender':..,'content':..,'type':..}, ...]

    # 需要限制收件人时:
    bot = wx.LinuxWeChat(allowed_recipients={'文件传输助手'})
    bot.send_message('文件传输助手', 'ok')   # 放行
    bot.send_message('别人', 'hi')           # -> RecipientNotAllowed
'''
from __future__ import annotations

import os
import re
import time
from typing import Iterable, Optional

from .Errors import NotFriendError, NotLoginError, NotStartError, NotFoundError
from .linux.empirical import LONG_TEXT_LIMIT
from .platform.base import ElementNotFound, PlatformNotSupported

#: 主窗口标题(多语言) —— 用于把主窗口自身从"会话窗口"里排除
MAIN_WINDOW_TITLES = ('微信', 'Weixin', 'WeChat')

# --------------------------------------------------------------------------- #
# 收件人白名单 —— 唯一的"安全闸"
# --------------------------------------------------------------------------- #
#: 默认不限制收件人。``None`` 表示不启用白名单。
#:
#: 历史说明:PR #306 曾把这里硬编码成 ``frozenset({'文件传输助手', '<某位联系人>'})``。
#: 那是移植期为避免自动化误发而临时加的自保护栏,不属于上游的产品行为,而且和
#: Windows 端(任意备注都能发)不一致 —— 现已改为"默认不限制 + 可选白名单"。
DEFAULT_ALLOWED_RECIPIENTS: Optional[frozenset[str]] = None


class RecipientNotAllowed(PermissionError):
    '''收件人不在**调用方显式指定**的白名单内,或无法确认收件人。'''

    def __init__(self, friend: str, allowed=None):
        self.friend = friend
        self.allowed = None if allowed is None else frozenset(allowed)
        if self.allowed:
            detail = (f'拒绝向 {friend!r} 发送:它不在调用方指定的白名单 '
                      f'{sorted(self.allowed)} 内。\n'
                      f'白名单由 LinuxWeChat(allowed_recipients=...) 显式传入;'
                      f'不传则默认不限制(与 Windows 行为一致)。')
        else:
            detail = f'无法确认收件人 {friend!r},出于安全拒绝发送。'
        super().__init__(detail)


def normalize_allowed_recipients(allowed) -> Optional[frozenset]:
    '''把调用方传入的白名单规范成 ``frozenset`` 或 ``None``。

    * ``None`` / 空集合 / 全是空白的名字  -> ``None``(不限制)
    * 其它可迭代对象                      -> 名字 strip 后的 frozenset
    '''
    if allowed is None:
        return None
    if isinstance(allowed, str):
        # 常见误用:传了字符串。按"单个名字"处理,不做逗号拆分,避免歧义
        allowed = [allowed]
    pool = frozenset(str(x).strip() for x in allowed if str(x).strip())
    return pool or None


def assert_allowed_recipient(friend: str, allowed=None) -> str:
    '''校验收件人并返回规范化后的名字。

    :param allowed: ``None`` 表示不限制(直接放行);否则必须精确命中(忽略首尾空白)。
    :raises RecipientNotAllowed: 收件人不是字符串,或不在白名单内。
    '''
    if not isinstance(friend, str):
        raise RecipientNotAllowed(str(friend), allowed)
    name = friend.strip()
    pool = normalize_allowed_recipients(allowed)
    if pool is None:
        return name
    if name not in pool:
        raise RecipientNotAllowed(name, pool)
    return name


def is_allowed_recipient(friend: str, allowed=None) -> bool:
    '''只判断不抛异常。``allowed=None`` 时有名字即视为允许。'''
    try:
        assert_allowed_recipient(friend, allowed)
        return True
    except RecipientNotAllowed:
        return False


# --------------------------------------------------------------------------- #
# 主体
# --------------------------------------------------------------------------- #
class LinuxWeChat:
    '''一个绑定到某个 X display 的微信操作句柄。'''

    #: 只含时间的分割行,如 "20:20" / "昨天 08:08" / "2026年11月26日 20:20"
    # ---- Windows 同源解析件（直搬 Uielements.Regex_Patterns 中文版） --------
    # 2026-12-11 应老板「参考 Windows 实现直接搬过来」：时间行判定/未读徽标/
    # 标签剥离全部与 Windows 同一模式，去掉手搓启发式的不确定性。
    WIN_MSG_TIME = re.compile(r'(\d{4}年\d{1,2}月\d{1,2}日\s星期\w\s\d{2}:\d{2}|\d{1,2}月\d{1,2}日\s星期\w\s\d{2}:\d{2}|\d{1,2}月\d{1,2}日\s\d{2}:\d{2}|昨天\s\d{2}:\d{2}|星期\w\s\d{2}:\d{2}|\d{2}:\d{2})')
    WIN_SESSION_TIME = re.compile(r'(?<=\s)(\d{4}/\d{1,2}/\d{1,2}|\d{1,2}/\d{1,2}|\d{2}:\d{2}|昨天 \d{2}:\d{2}|星期\w)$')
    WIN_NEW_MSG = re.compile(r'\n\[(\d+)条\]')
    WIN_LABELS = ('已置顶\n', '消息免打扰\n')

    _TIME_ONLY = re.compile(
        r'^(\d{1,2}:\d{2}|昨天\s*\d{1,2}:\d{2}|前天\s*\d{1,2}:\d{2}'
        r'|\d{4}年\d{1,2}月\d{1,2}日(\s*\d{1,2}:\d{2})?'
        r'|\d{1,2}月\d{1,2}日(\s*\d{1,2}:\d{2})?)$')

    def __init__(self, backend=None, dry_run: bool = False,
                 allowed_recipients: Optional[Iterable[str]] = None):
        '''
        Args:
            backend: 平台驱动,默认用 `pyweixin.platform.backend()`
            dry_run: 只做定位不改 UI(测试用)
            allowed_recipients: 可选的收件人白名单。``None`` 或空集合 = **不限制**
                (默认,与 Windows 行为一致);传入集合则只允许这些名字
                (忽略首尾空白,精确匹配)。
        '''
        self._backend = backend
        self.dry_run = dry_run
        #: None = 不限制收件人;frozenset = 只允许这些名字
        self.allowed_recipients: Optional[frozenset] = normalize_allowed_recipients(
            allowed_recipients)
        #: 会话列表的子树快照缓存(惰性创建,见 `session_list_view()`)
        self._session_list_view = None

    def _assert_allowed(self, friend: str) -> str:
        '''按实例级白名单校验(未启用白名单时是空操作)。'''
        return assert_allowed_recipient(friend, self.allowed_recipients)

    # -- 惰性拿 backend,避免 import 时就要求有 DISPLAY -------------------- #
    @property
    def backend(self):
        if self._backend is None:
            from .platform import backend as get_backend
            self._backend = get_backend()
        return self._backend

    # -- 状态 ------------------------------------------------------------- #
    def main_window(self, timeout: float = 5.0):
        win = self.backend.main_window(timeout=timeout)
        if win is None:
            raise NotStartError()
        return win

    def is_logged_in(self) -> bool:
        """是否已登录。

        不能只看「会话」列表：切到通讯录/朋友圈后那个列表会消失，
        会被误判成未登录。这里改成：主窗口存在，且要么有「会话」列表，
        要么有侧边栏的「通讯录」按钮（登录窗口没有这些）。
        """
        if bool(self.backend.is_logged_in()):
            return True
        try:
            snap = self.main_window().resolve()._snap
        except Exception:
            return False
        for n in snap.iter_nodes():
            if not n.visible:
                continue
            if n.role == 'button' and (n.name or '').strip() in (
                    '通讯录', 'Contacts', '通訊錄'):
                return True
        return False

    def require_login(self) -> None:
        if not self.is_logged_in():
            raise NotLoginError(
                '微信当前停在登录界面。请先扫码登录;二维码可用 '
                '`wx.capture_login_qrcode(path)` 保存后人工扫描。')

    # -- 登录二维码 ------------------------------------------------------- #
    def capture_login_qrcode(self, path: str = 'qr_login.png') -> str:
        '''把登录窗口里的二维码区域截出来(纯截图,不解析二维码内容)。'''
        win = self.backend.login_window(timeout=5) or self.backend.main_window(timeout=2)
        if win is None:
            raise NotFoundError()
        rect = win.rectangle()
        # 二维码在登录窗口里居中偏上,占窗口宽度的 ~68%,这里按比例裁剪,
        # 不依赖任何控件坐标(不同版本布局会变)
        side = int(rect.width * 0.68)
        x = rect.left + (rect.width - side) // 2
        y = rect.top + int(rect.height * 0.14)
        self.backend.x11.screenshot(path, region=(x, y, side, side))
        return os.path.abspath(path)

    # -- 会话 ------------------------------------------------------------- #
    def _session_list(self):
        from .Uielements import Lists
        win = self.main_window()
        spec = win.child_window(**Lists.ConversationList)
        if not spec.exists(timeout=2):
            raise NotFoundError('找不到会话列表(AT-SPI 里没有 role=list, name=会话 的节点)')
        return spec

    def session_items(self) -> list:
        """会话列表项的原始元素（带 rect），供方向/定位类能力使用。

        只读、不点击。

        注意：这条路径**仍然整树重扫**（需要每个元素的坐标与快照绑定），
        要"只要名字"的高频读请用 `session_rows()`（走子树快照快速路径）。
        """
        return self._session_list().children()

    # -- 会话列表:子树快照快速路径 ------------------------------------------ #
    def _rescan_session_list(self):
        """整树重扫一次会话列表，返回 ``(list 节点, [子项名字...])``。

        这是快速路径的**慢路径**：只在冷启动或缓存失效时走。
        异常语义与旧实现完全一致（找不到窗口 -> `NotStartError`，
        找不到列表 -> `NotFoundError`），所以调用方不用改。
        """
        # 失效回退必须读实时树：0.3s 的 Snapshot 缓存会让我们把旧树又缓存一遍
        session = getattr(self.backend, 'session', None)
        if session is not None:
            session.invalidate()
        lst = self._session_list()
        el = lst.resolve()
        return el.node, [(item.window_text() or '') for item in el.children()]

    def _list_extents(self, obj):
        """缓存节点坐标（物理像素，与 `Node.x/y/w/h` 同一坐标系）。"""
        from .platform.linux.atspi import screen_extents
        x, y, w, h = screen_extents(obj)
        scale = getattr(getattr(self.backend, 'session', None), 'scale', 1.0) or 1.0
        if scale != 1.0:
            x, y, w, h = (int(round(x * scale)), int(round(y * scale)),
                          int(round(w * scale)), int(round(h * scale)))
        return x, y, w, h

    def _rescan_message_list(self):
        """整树重扫一次消息列表（H2：与会话列表同款缓存构件，空会话合法）。"""
        session = getattr(self.backend, 'session', None)
        if session is not None:
            session.invalidate()
        lst = self._message_list()
        el = lst.resolve()
        return el.node, [(item.window_text() or '') for item in el.children()]

    def message_list_view(self):
        """消息列表的"缓存视图"（H2 子树快路径；min_items=0 —— 空会话是合法态）。"""
        if getattr(self, '_message_list_view', None) is None:
            from .Uielements import Lists
            from .platform.linux.subtree import CachedSubtreeChildren
            from .platform.selector import translate
            self._message_list_view = CachedSubtreeChildren(
                rescan=self._rescan_message_list,
                selector=translate(Lists.FriendChatList),
                extents_fn=self._list_extents,
                min_items=0,
            )
        return self._message_list_view

    def session_list_view(self):
        """会话列表的"缓存视图"（首次调用会整树重扫一次，之后只读缓存节点）。"""
        if self._session_list_view is None:
            from .Uielements import Lists
            from .platform.linux.subtree import CachedSubtreeChildren
            from .platform.selector import translate
            self._session_list_view = CachedSubtreeChildren(
                rescan=self._rescan_session_list,
                selector=translate(Lists.ConversationList),
                extents_fn=self._list_extents,
            )
        return self._session_list_view

    def session_list_stats(self) -> dict:
        """快速路径的计数（可观测性）。

        形如::

            {'fast_hits': 120, 'rescans': 3, 'fallbacks': 2,
             'fallback_reasons': {'proxy_dead:GLib.Error': 1,
                                  'identity_changed:list/会话->list/联系人': 1},
             'last_fallback_reason': '...', 'last_fallback_at': 1764...}

        `fallbacks` 只统计**校验失败导致的回退**，不含首次冷启动。
        常驻 > 0 说明缓存经常失效（窗口重建 / 列表被换掉），值得查。
        """
        return self.session_list_view().stats.as_dict()

    def reset_session_list_stats(self) -> None:
        """清零计数（不影响缓存本身）。"""
        self.session_list_view().reset_stats()

    def session_rows(self) -> list[str]:
        """枚举会话列表项的原始 name（形如 ``备注\\n预览\\n时间``）。

        只读、不点击。解析交给 `pyweixin.linux.empirical.parse_chat_row`，
        这样"格式怎么解析"与"怎么读 UI"分开，改版时只动前者。

        **性能**：走"子树快照"快路径 —— 首次整树重扫（~2.5s）后缓存 list 节点，
        之后只读该节点的直接子节点（实测 ~8ms；含有效性校验 < 20ms）。
        校验不过（节点失效 / 身份变了 / 读到空）会**自动回退**整树重扫一次，
        并记一次 fallback（见 `session_list_stats()`）。
        """
        return self.session_list_view().names()

    @staticmethod
    def _norm_title(name: str) -> str:
        """会话标题归一化：群聊标题带成员数，如 ``群聊(8)`` -> ``群聊``。

        H5（移交）：纯 emoji 标题（如 '🐼'）原样保留——只裁 (N) 数字尾缀，
        不做任何 unicode 类裁剪；标题比较始终整串精确（归一化后）。"""
        text = (name or '').strip()
        return re.sub(r'\s*[（(]\d+[）)]\s*$', '', text)

    @staticmethod
    class _RowHandle:
        """缓存子树行句柄：点击/选中判定都不走整树快照（移交 §6.2 性能修复）。"""
        __slots__ = ('_obj', '_rect')
        def __init__(self, obj, rect):
            self._obj = obj; self._rect = rect
        def window_text(self):
            try: return self._obj.get_name() or ''
            except Exception: return ''
        def rectangle(self):
            from .platform.base import Rect
            try:
                r = self._obj.rectangle()
                if r is not None and getattr(r, 'width', 0) > 0:
                    return r
            except Exception:
                pass
            if self._rect is None:
                try:
                    from .platform.linux.atspi import screen_extents
                    x, y, w, h = screen_extents(self._obj)
                    self._rect = (int(x), int(y), int(w), int(h))
                except Exception:
                    self._rect = (0, 0, 0, 0)
            x, y, w, h = self._rect
            return Rect(x, y, w, h)
        def click_input(self, pt):
            pass  # 由 open_chat 用 x11 点（保持落点语义）
        def selected_now(self) -> bool:
            try:
                import gi
                gi.require_version('Atspi', '2.0')
                from gi.repository import Atspi
                return bool(self._obj.get_state_set().contains(Atspi.StateType.SELECTED))
            except Exception:
                return False

    @staticmethod
    def _row_title_point(item) -> tuple:
        """会话行里"能触发切换"的落点（**标题区**，不是行中心）。

        实测（2026-12-01，四路径实验）：点行**中心** `(361,303)` 落在
        "预览/时间"区，**不切换会话**；点**标题区** `(301,303)` 100% 切换
        （连续 3/3）。而会话行本身**没有子节点**（`kids=0`），拿不到
        语义化的标题 label，所以只能按比例取：

            x = left + min(60, max(12, width // 4))   # 240px 宽 -> +60
            y = top + height // 2

        统一放在这里，避免主路径/搜索路径/菜单路径各写一份魔法数。
        """
        r = item.rectangle()
        dx = min(60, max(12, r.width // 4))
        return r.left + dx, r.top + r.height // 2

    def open_chat(self, friend: str):
        """按会话列表项的名字打开会话(名字匹配"备注\n最后一条消息\n时间"的首行)。

        幂等:目标会话已经打开时直接返回,不会重复点击(重复点击会把会话切走)。
        """
        if not isinstance(friend, str) or not friend.strip():
            raise ValueError('friend 必须是非空字符串')
        # 注意:open_chat 不做收件人白名单校验 —— 打开会话只是导航/读取,
        # Windows 端同样不拦;白名单只约束"真正发出去"的动作(见 _compose_and_send)。
        name = friend.strip()
        # 幂等短路**零成本**（多数调用是"已经开着"）。
        if self._norm_title(self.current_chat()) == self._norm_title(name):
            return None
        # H6 终版（2026-12-11 移交 §6.2 三建议全采纳）：**不在每次 open 时失效
        # 任何缓存**——缓存读自带身份/坐标校验，命中即用（~0.1s 级）；只有
        # 「缓存里找不到目标行」才失效并重扫一次（兜底）。
        deadline = time.time() + 8.0
        # 行查找走**缓存子树**（H2 同款快路径；不再每开一次会话就整树快照）。
        # 2026-12-12 HANDOFF §7 修复：每次 attempt **重新生成**扫描迭代器——
        # 旧代码 `scans = (_scan_rows(),)` 只建一个惰性生成器，第二轮
        # `scans[1]` 直接 IndexError（生产 431 次：目标行不在首屏可见区时必炸）。
        def _scan_rows():
            for _nm, _rect, _proxy in self.session_list_view().rows(with_proxy=True, with_rects=False):
                yield _nm, _proxy
        found = None
        for attempt in range(2):
            for _nm, _proxy in _scan_rows():
                item = self._RowHandle(_proxy, None)
                if self._norm_title((item.window_text() or '').split('\n')[0].strip()) == self._norm_title(name):
                    found = item
                    break
            if found is not None:
                break
            self.session_list_view().invalidate()   # 兜底：缓存里没有 -> 重扫一次
        if found is not None:
            item = found
            try:
                if item.selected_now():
                    return item
            except Exception:
                pass
            px, py = self._row_title_point(item)
            self.backend.x11.click(px, py)
            self._wait_chat_open(name, deadline=deadline, row=item)
            return item
        return self._open_chat_by_search(name, deadline=deadline)

    def _chat_frames(self):
        """已打开会话的"子窗口"。

        微信 4.x 在 Linux 上把聊天区渲染成一个**以会话标题命名的子 frame**
        (例如 `[frame] '文件传输助手'`),没有打开任何会话时这棵子树不存在。
        这个信号比"消息列表非空"可靠得多:空会话的消息列表本来就是空的。
        """
        win = self.main_window()
        snap = win.resolve()._snap
        # 微信 4.x 把每个已打开的会话渲染成一个独立的顶层 frame,名字就是会话标题;
        # 主窗口自己叫 微信/Weixin/WeChat,所以按名字把主窗口排除掉。
        # 「聊天记录」窗口也是 frame,标题含"聊天记录/Chat History",不是会话 ——
        # 2026-12-03 真机教训:不排掉它,current_chat() 会返回
        # '与"X"的聊天记录',导致 open_chat 自我校验失败。
        return [n for n in snap.iter_nodes()
                if n.role in ('frame', 'window') and n.visible
                and (n.name or '') not in MAIN_WINDOW_TITLES
                and '聊天记录' not in (n.name or '')
                and 'Chat History' not in (n.name or '')
                and self._x_window_alive(n.name, getattr(win, '_x11', None))
                and self._frame_has_messages(snap, n)]

    def _frame_has_messages(self, snap, frame) -> bool:
        """结构判据：聊天窗里必有「消息」列表；朋友圈窗/笔记窗/小程序窗没有。

        2026-12-04 教训：`朋友圈`等非聊天顶层窗也以名字命名，靠名字猜会把
        current_chat() 毒成 '朋友圈'，open_chat 自我校验必败。"""
        from .Uielements import Lists
        title = Lists.FriendChatList.get('title', '消息')
        for n in snap.iter_nodes():
            if n.role == 'list' and getattr(n, 'visible', False) \
                    and (n.name or '') == title \
                    and frame.x <= n.x and n.x + n.w <= frame.x + frame.w \
                    and frame.y <= n.y and n.y + n.h <= frame.y + frame.h:
                return True
        return False

    def _x_window_alive(self, name: Optional[str], x11=None) -> bool:
        """坑#2 防御：关窗后 a11y 会留幽灵 frame（陈旧 extents + visible=True，
        2026-12-04 实测：设置窗关闭后仍报 640x560 可见），会把 current_chat()
        毒成旧标题、让 open_chat 自我校验必败。以 X 服务器为准：没有同名活窗
        的 frame 一律丢弃。"""
        if not name:
            return False
        try:
            x11 = x11 or self.backend.x11
            found = x11.find_window(name)
            return bool(found)
        except Exception:
            return True        # X 查询失败时不误杀，走原行为

    def _message_list_node(self, snap=None):
        '''在当前快照里找可见的「消息」列表节点(多语言标题取自 Uielements)。'''
        from .Uielements import Lists
        title = Lists.FriendChatList.get('title', '消息')
        if snap is None:
            snap = self.main_window().resolve()._snap
        for n in snap.iter_nodes():
            if n.role == 'list' and n.visible and (n.name or '') == title:
                return n
        return None

    def current_chat(self) -> Optional[str]:
        """当前打开的会话标题;没有打开任何会话时返回 None。

        微信 4.x 有两种渲染方式,必须都认:
        1. **独立 frame**:聊天区是一个以会话标题命名的顶层 frame(与主窗口平级);
        2. **内嵌**:聊天区直接画在主窗口里,此时靠「消息」列表正上方的标题 label 判断。
        只认第一种会在内嵌模式下误判成"没有打开会话"。
        """
        frames = self._chat_frames()
        if frames:
            frames.sort(key=lambda n: n.w * n.h, reverse=True)
            return frames[0].name or None
        # -- 内嵌模式 --
        snap = self.main_window().resolve()._snap
        msg = self._message_list_node(snap)
        if msg is None:
            return None
        header = []
        for n in snap.iter_nodes():
            if not n.visible or n.role not in ('label', 'heading'):
                continue
            if (n.name or '').strip() == '':
                continue
            if n.x + n.w <= msg.x:          # 还在左侧会话列表那一列
                continue
            if n.y + n.h > msg.y:           # 不在消息列表上方
                continue
            if msg.y - (n.y + n.h) > 60:    # 离标题栏太远,不是标题
                continue
            header.append(n)
        if not header:
            return None
        header.sort(key=lambda n: (n.y, -n.w))
        return (header[0].name or '').strip() or None

    def _chat_spec(self):
        """当前会话所在的窗口(用于定位消息列表和输入框)。

        微信 4.x 在 Linux 上把聊天区做成**独立顶层 frame**,它不在主窗口的子树里。
        所以"从主窗口 child_window 找消息列表"必然失败 —— 必须从会话 frame 往下找。
        若某个版本确实是内嵌渲染(没有独立 frame),退回主窗口。
        """
        title = self.current_chat()
        if title:
            spec = self.backend.desktop().window(role='frame', title=title)
            if spec.exists():
                return spec
        return self.main_window()

    def _wait_chat_open(self, name: str, timeout: float = 8.0,
                        deadline: float = None, row=None) -> None:
        """等目标会话真正打开。

        2026-12-11 移交 §6.2 复修：改用行 **SELECTED 状态**做毫秒级快判
        （Windows 侧同款语义：行选中=会话切换），**不再每轮全树刷新**；末尾
        做一次硬校验（标题 frame 归一化相等），不符才抛。
        """
        deadline = deadline if deadline is not None else time.time() + timeout
        if row is not None:
            # 行 SELECTED = **硬校验信号**（移交 §6.2 推荐 #2）：AT-SPI 的
            # SELECTED 态直接回答"切换是否发生"，不再为校验做整树重建——
            # 整树重建正是 8.87s 回归的元凶（本机实测单次 ~5-15s）。
            while time.time() < deadline:
                try:
                    if row.selected_now():
                        return
                except Exception:
                    pass
                time.sleep(0.15)
        else:
            # 无行句柄（搜索兜底路径）：走标题校验；乐观读不匹配才刷新重读一次。
            while time.time() < deadline:
                if self._norm_title(self.current_chat()) == self._norm_title(name):
                    return
                time.sleep(0.2)
        # 失败路径才付重建成本。
        session = getattr(self.backend, 'session', None)
        if session is not None:
            session.invalidate()
        if self._norm_title(self.current_chat()) == self._norm_title(name):
            return
        raise NotFoundError(
            f'点击会话后没有打开 {name!r}(当前会话是 {self.current_chat()!r})')

    def _open_chat_by_search(self, name: str, deadline: float = None):
        from .Uielements import Main_window
        win = self.main_window()
        box = win.child_window(**Main_window.Search)
        if not box.exists(timeout=2):
            raise NotFoundError('找不到顶部搜索框')
        box.click_input()
        box.set_text(name)
        # H1：轮询等结果行出现（旧固定 sleep(1.0) 叠加 _wait 的 8s=无界阻塞）
        end = deadline if deadline is not None else time.time() + 8.0
        while time.time() < end:
            snap0 = win.resolve()._snap
            if any(n.role == 'list item' and n.visible and (n.name or '').strip()
                   for n in snap0.iter_nodes()):
                break
            time.sleep(0.2)
        # 搜索下拉分段：「搜索网络结果」= 网络建议行（**点它只是重新触发搜索**，
        # 2026-12-09 真机实测=静默失败源）；「功能/联系人/群聊/公众号」等段下
        # 的行才是**实体入口**（真开聊天）。按段落归属挑行：实体段精确名优先。
        snap = win.resolve()._snap
        section = None
        cands = []          # (实体段? 0/1, 精确名? 0/1, node)
        for node in snap.iter_nodes():
            if not node.visible:
                continue
            t = (node.name or '').strip()
            role = node.role
            if role in ('label', 'text', 'heading') and t in (
                    '功能', '联系人', '群聊', '公众号', '服务号',
                    '聊天记录', '收藏', '最近使用'):
                section = t
                continue
            if role != 'list item' or not t:
                continue
            exact = t.split('\n')[0].strip() == name
            entity = 0 if section not in (None, '搜索网络结果') else 1
            cands.append((entity, 0 if exact else 1, node))
        cands.sort(key=lambda x: (x[0], x[1]))
        if not cands:
            raise ElementNotFound({'search': name})
        node = cands[0][2]

        class _Row:
            __slots__ = ('_r',)
            def __init__(self, r):
                self._r = r
            def rectangle(self):
                return self._r
        px, py = self._row_title_point(_Row(node.rect))
        # 用窗规格注入的 x11（与 _x_window_alive 同款测试隔离；生产同实例）
        (getattr(win, '_x11', None) or self.backend.x11).click(px, py)
        # 打开与否必须真校验（旧实现点完即返 None="成功"，建议行根本没开会话）
        self._wait_chat_open(name)
        return node

    # -- 发送 ------------------------------------------------------------- #
    def _input_box(self):
        """定位聊天输入框。

        Linux 侧输入框的 AT-SPI 角色是 `text`,而且 **name 是当前会话标题**
        (不是占位符),所以不能靠 name 或 auto_id 定位。这里用两条判据:
            1. 必须在下半屏(排除顶部搜索框);
            2. 取面积最大的那个(聊天输入区 > 其它文本控件)。
        找不到才退化到 Windows 那套 `auto_id=chat_input_field` 的选择器。
        """
        win = self._chat_spec()
        snap = win.resolve()._snap
        rect = win.rectangle()
        half = rect.top + rect.height // 2
        cands = [n for n in snap.iter_nodes()
                 if n.role in ('text', 'entry', 'paragraph')
                 and n.visible and n.y >= half
                 and n.w > rect.width * 0.3]
        if cands:
            cands.sort(key=lambda n: n.w * n.h, reverse=True)
            node = cands[0]
            from .platform.linux.element import LinuxElement
            return LinuxElement(node, snap, self.backend.session, self.backend.x11)
        # 退化:Windows 风格选择器(部分版本会暴露 auto_id)
        from .Uielements import Main_window
        spec = win.child_window(**Main_window.EditArea)
        if spec.exists(timeout=2):
            return spec
        # Windows（`src/pyweixin/WeChatAuto.py:3424-3426`）：edit_area 不存在 ->
        # `NotFriendError('非正常好友,无法发送消息')`。Linux 用子类保持兼容。
        raise NotFriendError('找不到聊天输入框(下半屏没有可见的 text 控件)')

    def send_message(self, friend: str, message: str) -> dict:
        """向指定会话发送一条文本消息,返回读回的那条记录。

        收件人默认**不限制**(与 Windows 行为一致);若构造时传了
        `allowed_recipients`,则只允许白名单内的会话,且会在触碰 UI 之前就报错。

        发送后一定**回读校验**:微信的"发送失败"是弹窗而不是异常,不发校验就
        会把失败当成功。校验失败时先关掉"发送失败"弹窗、清空输入框再重试一次。
        """
        # 尽早报错:白名单未启用时这是个空操作
        name = self._assert_allowed(friend)
        if not isinstance(message, str) or message.strip() == '':
            raise ValueError('message 不能为空')
        if len(message) > LONG_TEXT_LIMIT:
            # Windows 在门面层就把超长文本转成 txt 发（WeChatAuto.py:3432-3440）。
            # 这里直接发会被微信**静默截断**——宁可报错，也不发一份残缺的内容。
            raise ValueError(
                f'单条消息 {len(message)} 字，超过微信上限 {LONG_TEXT_LIMIT} 字；'
                '请用 Messages.send_messages_to_friend()（会自动转成 txt 文件发送），'
                '不要直发——微信会静默截断')
        self.require_login()
        self.open_chat(name)

        for attempt in (1, 2):
            self._compose_and_send(message, recipient=name)
            # 注意顺序:微信弹出"发送失败/我知道了"这类模态框时,整棵无障碍树的
            # 其它节点都会丢掉 SHOWING 状态(visible=False),此时读列表必然失败。
            # 所以必须先把弹窗关掉,再回读。
            self._dismiss_error_dialog()
            hit = self._read_back(message)
            if hit is not None:
                return hit
            if attempt == 1:
                self._clear_input()
                time.sleep(0.5)
        recent = [m['content'][:40] for m in self.read_messages(5)]
        raise RuntimeError(
            f'消息连续两次没有出现在会话里,判定发送失败。最近消息: {recent}')

    def _compose_and_send(self, message: str, recipient: Optional[str] = None) -> None:
        """真正把消息写进输入框并按回车。

        **白名单的最后一道闸就在这里**,而且用的是"当前实际打开的会话名",不是
        调用方传进来的名字 —— 这样即使有人绕过 `send_message` 直接调本方法,或者
        搜索把会话开错了人,也会在**触碰输入框之前**被挡住。
        """
        target = recipient.strip() if isinstance(recipient, str) else recipient
        if self.allowed_recipients is not None:
            # 1) 调用方声称的目标先过一遍白名单（报错信息更直观）
            if target is not None:
                self._assert_allowed(target)
            # 2) 再以"当前实际打开的会话"为准复核，拿不到就 fail closed
            current = self.current_chat()
            actual = current.strip() if current else None
            if actual is None:
                raise RecipientNotAllowed(target or '<unknown>', self.allowed_recipients)
            self._assert_allowed(actual)
            # 3) 两者不一致说明会话开错了人，同样拒绝
            if target is not None and \
                    self._norm_title(actual) != self._norm_title(target):
                raise RuntimeError(
                    f'目标会话 {target!r} 与当前打开的会话 {actual!r} 不一致,拒绝发送。')
        box = self._input_box()
        box.set_focus()
        time.sleep(0.2)
        self.backend.x11.paste_text(message)
        time.sleep(0.25)
        self.backend.x11.key('Return')
        time.sleep(0.9)

    def _read_back(self, message: str) -> Optional[dict]:
        target = message.strip()
        for _ in range(3):
            try:
                for item in self.read_messages(8):
                    if target in item['content']:
                        return item
            except Exception:
                pass
            time.sleep(0.4)
        return None

    def _clear_input(self) -> None:
        """清空输入框。只在重试前用:先全选再删,避免残留内容被拼到新消息前面。"""
        try:
            box = self._input_box()
            box.set_focus()
            time.sleep(0.1)
            self.backend.x11.key('ctrl+a')
            time.sleep(0.05)
            self.backend.x11.key('BackSpace')
            time.sleep(0.1)
        except Exception:
            pass

    def _dismiss_error_dialog(self) -> None:
        """关掉"发送失败/我知道了"这类弹窗(它们会阻塞后续的 UI 交互)。"""
        try:
            snap = self.main_window().resolve()._snap
        except Exception:
            return
        for node in snap.iter_nodes():
            if node.role in ('button', 'push button') and (node.name or '') == '我知道了':
                self.backend.x11.click(node.rect.center.x, node.rect.center.y)
                time.sleep(0.6)
                return

    # -- 读取 ------------------------------------------------------------- #
    def _message_list(self):
        from .Uielements import Lists
        for anchor in (self._chat_spec(), self.main_window()):
            spec = anchor.child_window(**Lists.FriendChatList)
            if spec.exists(timeout=2):
                return spec
        raise NotFoundError('找不到消息列表(role=list, name=消息)')

    @classmethod
    def _classify(cls, content: str) -> str:
        """消息类型推断。统一走 `linux.empirical.classify_text`（返回 text/image/...）。"""
        try:
            from .linux.empirical import classify_text
            return classify_text(content)
        except Exception:      # 极端情况下退回纯文本，不影响正文
            return 'text'

    def _direction_of(self, el) -> str:
        '''消息方向（Windows `Tools.is_my_bubble` 同一像素启发式；两侧同源）。

        True=self / False=other / None=判不出 -> 映射 self/other/unknown。
        '''
        try:
            from .linux import pixels
            v = pixels.is_my_bubble(self.backend.x11, el)
            return 'self' if v is True else ('other' if v is False else 'unknown')
        except Exception:
            return 'unknown'

    def input_box(self):
        """聊天输入框元素（公开包装，供媒体/@ 等编排复用）。"""
        return self._input_box()

    def app_elements(self) -> list:
        """整个应用里所有可见元素（用于找弹层/菜单/对话框）。

        只读快照，不点击。
        """
        from .platform.linux.element import LinuxElement
        win = self.main_window()
        snap = win.resolve()._snap
        return [LinuxElement(n, snap, self.backend.session, self.backend.x11)
                for n in snap.nodes if n.visible]

    def dismiss_error_dialog(self) -> bool:
        """关掉"发送失败/我知道了"这类模态框；关掉了返回 True。"""
        before = len([n for n in self.app_elements() if n.window_text() == '我知道了'])
        self._dismiss_error_dialog()
        return before > 0

    def message_list(self):
        """当前会话的「消息」列表**定位器**（未绑定快照，便于滚动后重新解析）。

        注意：不能返回已解析的 `LinuxElement` —— 它绑定的是当时那份快照，
        滚动后读到的仍是旧一屏。
        """
        from .Uielements import Lists
        title = Lists.FriendChatList.get('title', '消息')
        return self.backend.desktop().window(role='list', title=title)

    def message_items(self) -> list:
        """当前会话可见消息项的原始元素（带 rect），用于方向判定/截图。

        与 `read_messages` 的区别：这里返回元素而不是解析后的 dict。
        """
        return self._message_list().children()

    def read_messages(self, count: int = 10, with_direction: bool = False) -> list[dict]:
        '''读取当前会话最近 `count` 条消息。

        AT-SPI 里消息列表项没有 `class_name`,只能靠文本前缀推断类型。

        **`sender` 的三态契约（2026-12-01 探针后定稿）**：

        * ``sender is None`` = **确定拿不到**（本环境不支持），不是"还没实现"，
          也不是"未知但可能能拿到"。调用方应当**敢于依赖这个 None**。
        * 本项目**不做**"猜一个名字"：探针（群聊，只读）显示消息 ``list item``
          的 ``name`` 只有正文（`'看来是没有'` / `'动画表情'`），**没有任何子节点**
          （见 WIN32-PARITY §8）。Windows 4.x 也没有消息级 sender 的取法；旧上游
          ``pywechat`` 靠 ``descendants(control_type='Button')[0].window_text()``
          （``src/pywechat/WeChatTools.py:713``），Linux 的 AT-SPI 里没有那个 Button。
        * 需要"谁发的"时，唯一可靠的办法是**像素方向判定**
          （`Tools.is_my_bubble`：只分自己/对方，不给昵称）。
        '''
        if count <= 0:
            return []
        out = []
        for text, rect in self.message_list_view().rows():
            text = (text or '').strip()
            # Windows 同源：Special_Labels 剥离（extract_info 同款 .replace）
            for label in self.WIN_LABELS:
                text = text.replace(label, '').replace(label.strip(), '', 1) if label.strip() in text else text
            text = text.strip()
            # 时间行判定（Windows Message_Timestamp_pattern 全量模式；
            # pywinauto 侧靠 class_name 判系统消息，这里保留文本兜底 _TIME_ONLY）
            # H5（移交）：裸星期行（'星期一'）也是时间分隔行——Windows 模式
            # 只认'星期\w 10:00'，漏了裸星期（会被当消息误回）。这里补齐。
            if (not text or self.WIN_MSG_TIME.fullmatch(text)
                    or self._TIME_ONLY.match(text)
                    or re.fullmatch(r'星期[一二三四五六日天]', text)
                    or re.fullmatch(r'昨天|今天', text)):
                continue
            item = {'sender': None, 'content': text,
                    'type': self._classify(text), 'role': 'list item', 'rect': rect}
            out.append(item)
        out = out[-count:] if count else out
        if with_direction:
            # 方向信号：Windows=头像按钮名+myName 比对（Linux AT-SPI 无该按钮，
            # WIN32-PARITY §8）；Linux 只能给像素判定的 self/other/unknown
            # （与 Windows Tools.is_my_bubble 同一启发式）。
            for item in out:
                try:
                    item['direction'] = self._direction_of(item.get('rect'))
                except Exception:
                    item['direction'] = 'unknown'
        return out

    # -- 截图 ------------------------------------------------------------- #
    def screenshot(self, path: str) -> str:
        return self.backend.screenshot(path)


# --------------------------------------------------------------------------- #
# 模块级便捷函数(单例)
# --------------------------------------------------------------------------- #
_default: Optional[LinuxWeChat] = None


def client(allowed_recipients: Optional[Iterable[str]] = None) -> LinuxWeChat:
    '''取模块级单例。``allowed_recipients=None`` 时保持单例原样(默认不限制)。'''
    global _default
    if _default is None:
        _default = LinuxWeChat(allowed_recipients=allowed_recipients)
    elif allowed_recipients is not None:
        _default.allowed_recipients = normalize_allowed_recipients(allowed_recipients)
    return _default


def is_logged_in() -> bool:
    return client().is_logged_in()


def open_chat(friend: str):
    return client().open_chat(friend)


def send_message(friend: str, message: str) -> None:
    return client().send_message(friend, message)


def read_messages(count: int = 10) -> list[dict]:
    return client().read_messages(count)


def capture_login_qrcode(path: str = 'qr_login.png') -> str:
    return client().capture_login_qrcode(path)


def session_list_stats() -> dict:
    '''会话列表快速路径的计数(单例视角)。见 `LinuxWeChat.session_list_stats`。'''
    return client().session_list_stats()


def reset_session_list_stats() -> None:
    '''清零会话列表快速路径的计数(单例视角)。'''
    client().reset_session_list_stats()


# --------------------------------------------------------------------------- #
# 别名：Linux 门面（``from pyweixin.linux_auto import LinuxAuto``）
# --------------------------------------------------------------------------- #
def __getattr__(name):
    """惰性提供 ``LinuxAuto`` 别名。

    直接写 ``LinuxAuto = WeChatAuto`` 会造成循环导入（``pyweixin.linux.auto``
    反过来要用本模块的 ``LinuxWeChat``）；PEP 562 的模块级 ``__getattr__``
    两种导入顺序都能工作。
    """
    if name == 'LinuxAuto':
        from .linux import WeChatAuto
        return WeChatAuto
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
