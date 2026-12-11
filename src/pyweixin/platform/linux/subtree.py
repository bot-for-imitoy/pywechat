'''
platform.linux.subtree
======================
AT-SPI「子树快照」:只重读一个**已定位容器**的直接子节点,而不是每次整树重扫。

为什么需要它
------------
`AtspiSession.snapshot()` 每次都遍历整棵树(微信主界面实测 1125–1178 个节点),
单次 **2.0–3.4 秒**。`Monitor` 每秒轮询一次会话列表,于是**每轮都要重扫** ——
真实漏检窗口因此变成 3 秒量级(`docs/VERIFIED-ASSUMPTIONS.md` §一 #19)。

AT-SPI 的 proxy 对象(`Node.obj`)本身可以直接再查询:对一个已经定位到的 `list`
节点调 `get_child_count()` / `get_child_at_index(i).get_name()`,13 行只要 **~8ms**,
加上有效性校验仍 **< 20ms**。所以"只读会话列表"这条路不必整树重扫。

可靠性:为什么必须有校验 + 回退计数
-----------------------------------
缓存的 proxy 会失效:窗口被销毁/重建后,原来的对象路径要么直接报错,要么
**被回收给别的节点**(更危险:名字/坐标都变成了别的东西)。因此每次读之前都做
一遍低成本(≈1ms)校验:

1. `get_name()` / `get_role_name()` 不抛异常(失效 proxy 会抛);
2. 角色 + 名字仍满足原选择器(路径被回收成别的控件时,这里就挡住);
3. **SHOWING 状态位仍为真**;
4. 坐标仍在**合理范围**(宽高 > 0、绝对值 < `MAX_COORD`),且与缓存时的坐标
   漂移不超过 `RECT_DRIFT_TOLERANCE` —— 防窗口重建后读到错位数据;
5. 读出来的子节点:数量 > 0、每项角色都是列表项、名字非空。

第 3、4 条不是"锦上添花",而是实测出来的**唯一可靠信号**。2026-12-01 真机实测
(切到「通讯录」把会话列表控件销毁后,持有它的旧 proxy):

===================  ==========================  ============================
接口                 控件活着                    控件已销毁
===================  ==========================  ============================
`get_name()`         ``'会话'``                  ``'会话'``(**不变**)
`get_role_name()`    ``'list'``                  ``'list'``(**不变**)
`get_child_count()`  ``13``                       ``13``(**不变,仍是旧值**)
`get_child_at_index` 完整行文本                  **旧的、被截断的行文本**
`get_extents()`      ``(241,141,240,797)``       ``(0,0,0,0)``(不抛异常!)
SHOWING / VISIBLE    True / True                 **False / False**
DEFUNCT              False                       **False**(指望不上)
===================  ==========================  ============================

也就是说:Qt **不会**抛异常、**不会**置 DEFUNCT、名字角色子节点**全都还读得到
旧值** —— 只查 `get_name()` 会让缓存永久返回**过期数据**(`Monitor` 从此
再也看不到新消息,而且不报错)。这就是必须查 SHOWING + 坐标的原因。

任何一条不过 → 清缓存 → **整树重扫一次** → 重新定位并缓存,同时
`stats.fallbacks += 1` 并记下原因。

第 5 条里"0 个子节点判失效"是**刻意**的:登录态下微信的会话列表至少有一行,
读到 0 行只可能是节点坏了。宁可回退到慢路径,也不要静默返回空列表 ——
空列表会让 `Monitor` 以为"所有会话都消失了"。同理,**重扫结果不判空**:
那是权威读数,空就是空。

计数为什么是必须项
------------------
没有计数,"缓存永久失效"会表现为"永远慢"或"永远读到空"而无人发现。
`stats` 里有 `fast_hits` / `rescans` / `fallbacks` / `fallback_reasons` /
`last_fallback_reason` / `last_fallback_at`,可用 `LinuxWeChat.session_list_stats()`
或模块级 `pyweixin.linux_auto.session_list_stats()` 取到。
'''
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from ..selector import Selector
from .atspi import Node, is_showing, screen_extents

logger = logging.getLogger('pyweixin.linux.subtree')
# 库不该往 stderr 打日志：没有配置 logging 时不刷屏（lastResort 只处理 WARNING+）
logger.addHandler(logging.NullHandler())

#: 列表项在 AT-SPI 上的角色(与 `platform.selector` 的 ListItem 映射一致)
ITEM_ROLES = ('list item', 'table row', 'tree item')

#: 坐标漂移容差(像素)。超过就认为缓存节点已指向别处 → 回退整树重扫。
RECT_DRIFT_TOLERANCE = 800

#: 坐标绝对合理范围(像素)。超过这个值只可能是脏数据。
MAX_COORD = 30000


class SubtreeInvalid(RuntimeError):
    '''缓存节点已不可用:proxy 失效、身份变了、或读出来的东西不自洽。

    `reason` 是给观测用的稳定短标识(英文,便于 grep),例如
    ``proxy_dead:GLib.Error`` / ``identity_changed`` / ``child_count=0``。
    '''

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass
class SubtreeStats:
    '''快速路径的计数器。字段名是稳定接口(测试与文档都按它断言)。'''

    #: 直接读缓存节点成功(快路径)的次数
    fast_hits: int = 0
    #: 整树重扫次数(含首次冷启动与每次失效回退)
    rescans: int = 0
    #: 校验失败导致回退的次数(**不含**首次冷启动)
    fallbacks: int = 0
    #: 回退原因 → 次数
    fallback_reasons: dict = field(default_factory=dict)
    last_fallback_reason: str = ''
    last_fallback_at: float = 0.0

    def as_dict(self) -> dict:
        return {
            'fast_hits': self.fast_hits,
            'rescans': self.rescans,
            'fallbacks': self.fallbacks,
            'fallback_reasons': dict(self.fallback_reasons),
            'last_fallback_reason': self.last_fallback_reason,
            'last_fallback_at': self.last_fallback_at,
        }

    def line(self) -> str:
        '''一行可读摘要(日志 / 面板都能直接用)。'''
        reasons = ', '.join(f'{k}={v}' for k, v in
                            sorted(self.fallback_reasons.items())) or '-'
        return (f'fast_hits={self.fast_hits} rescans={self.rescans} '
                f'fallbacks={self.fallbacks} reasons[{reasons}] '
                f'last={self.last_fallback_reason or "-"}')


class CachedSubtreeChildren:
    '''缓存一个容器节点,之后只读它的直接子节点名字。

    :param rescan: 整树重扫回调,返回 ``(Node, [子项名字...])``。
        **由上层提供**,这样"找不到窗口/列表时抛什么异常"的语义保持不变
        (见 `linux_auto.LinuxWeChat._rescan_session_list`)。
    :param selector: 目标容器的选择器(`Selector`),校验时用它判定身份。
    :param extents_fn: ``obj -> (x, y, w, h)``;默认走 AT-SPI Component 接口,
        单测里可以注入假的(不必装 gi)。
    :param showing_fn: ``obj -> bool``(是否带 SHOWING 状态位)。默认走 AT-SPI。
    :param drift_tolerance: 坐标漂移容差(像素)。
    :param min_items: 少于这个子节点数就判失效(默认 1:会话列表至少一行)。
    '''

    def __init__(self, rescan: Callable[[], tuple],
                 selector: Selector,
                 extents_fn: Optional[Callable] = None,
                 showing_fn: Optional[Callable] = None,
                 drift_tolerance: int = RECT_DRIFT_TOLERANCE,
                 min_items: int = 1):
        self._rescan = rescan
        self._selector = selector
        self._extents = extents_fn or screen_extents
        self._showing = showing_fn or is_showing
        self._drift = int(drift_tolerance)
        self._min_items = int(min_items)
        self._node: Optional[Node] = None
        self._obj = None
        self._lock = threading.RLock()
        self.stats = SubtreeStats()

    # -- 对外 ------------------------------------------------------------- #
    def names(self) -> list[str]:
        '''读会话列表的子项名字。缓存可用走快路径,否则回退整树重扫。'''
        with self._lock:
            if self._node is not None:
                try:
                    return self._read_cached()
                except SubtreeInvalid as exc:
                    self._note_fallback(exc)
                    self._clear()
            return self._rescan_and_cache()

    def rows(self, with_proxy: bool = False, with_rects: bool = True):
        '''名字+坐标（H2：供消息读取等需要矩形的场景；校验语义同 names()）。

        快路径 = 只读缓存容器的直接子节点（同 names() 的 15ms 级成本）。
        '''
        with self._lock:
            if self._node is not None:
                try:
                    self._check_identity(self._node, self._obj)
                    self._check_showing(self._obj)
                    self._check_rect(self._node, self._obj)
                    out = self._read_rows(self._obj, with_proxy, with_rects)
                    self._refresh_rect(self._node, self._obj)
                    self.stats.fast_hits += 1
                    return out
                except SubtreeInvalid as exc:
                    self._note_fallback(exc)
                    self._clear()
            self._rescan_and_cache()
            return self._read_rows(self._obj, with_proxy, with_rects)

    def _read_rows(self, obj, with_proxy: bool = False, with_rects: bool = True):
        try:
            count = int(obj.get_child_count())
        except Exception as exc:                    # noqa: BLE001
            raise SubtreeInvalid(f'child_count_failed:{type(exc).__name__}') from exc
        out = []
        for i in range(count):
            try:
                ch = obj.get_child_at_index(i)
            except Exception:                      # noqa: BLE001
                continue
            if ch is None:
                continue
            try:
                name = ch.get_name() or ''
                if with_rects:
                    x, y, w, h = self._extents(ch)
                    item = (name, (int(x), int(y), int(w), int(h)))
                else:
                    item = (name, None)
                out.append(item + (ch,) if with_proxy else item)
            except Exception:                      # noqa: BLE001
                continue
        return out

    def invalidate(self) -> None:
        '''丢掉缓存(不计数)。测试与"已知状态变了"的场景用。'''
        with self._lock:
            self._clear()

    def reset_stats(self) -> None:
        with self._lock:
            self.stats = SubtreeStats()

    # -- 快路径 ----------------------------------------------------------- #
    def _read_cached(self) -> list[str]:
        node, obj = self._node, self._obj
        self._check_identity(node, obj)
        self._check_showing(obj)
        self._check_rect(node, obj)
        names = self._read_items(obj)
        # 校验通过 = 节点是活的:顺手把坐标刷成实时值,窗口移动后缓存不会越漂越远
        self._refresh_rect(node, obj)
        self.stats.fast_hits += 1
        return names

    def _check_showing(self, obj) -> None:
        '''控件被销毁后 Qt 不置 DEFUNCT,只把 SHOWING 置 False —— 必须查它。'''
        try:
            showing = self._showing(obj)
        except Exception as exc:                    # noqa: BLE001
            raise SubtreeInvalid(f'showing_check_failed:{type(exc).__name__}') from exc
        if not showing:
            raise SubtreeInvalid('not_showing')

    def _check_identity(self, node: Node, obj) -> None:
        if obj is None:
            raise SubtreeInvalid('no_proxy')
        try:
            role = obj.get_role_name() or ''
            name = obj.get_name() or ''
        except Exception as exc:                    # noqa: BLE001 - 失效 proxy 什么都可能抛
            raise SubtreeInvalid(f'proxy_dead:{type(exc).__name__}') from exc
        if role != node.role or name != node.name:
            raise SubtreeInvalid(
                f'identity_changed:{node.role}/{node.name}->{role}/{name}')
        if not self._selector.match(role, name):
            raise SubtreeInvalid(f'selector_mismatch:{role}/{name}')

    def _check_rect(self, node: Node, obj) -> None:
        try:
            x, y, w, h = self._extents(obj)
        except Exception as exc:                    # noqa: BLE001
            raise SubtreeInvalid(f'extents_failed:{type(exc).__name__}') from exc
        x, y, w, h = int(x), int(y), int(w), int(h)
        if w <= 0 or h <= 0:
            raise SubtreeInvalid(f'rect_degenerate:{w}x{h}')
        if not (0 <= x < MAX_COORD and 0 <= y < MAX_COORD
                and w < MAX_COORD and h < MAX_COORD):
            raise SubtreeInvalid(f'rect_out_of_range:{x},{y},{w},{h}')
        if abs(x - node.x) > self._drift or abs(y - node.y) > self._drift:
            raise SubtreeInvalid(f'rect_drift:{node.x},{node.y}->{x},{y}')

    def _refresh_rect(self, node: Node, obj) -> None:
        try:
            x, y, w, h = self._extents(obj)
        except Exception:                           # noqa: BLE001 - 刷新失败不影响读数
            return
        node.x, node.y, node.w, node.h = int(x), int(y), int(w), int(h)

    def _read_items(self, obj) -> list[str]:
        try:
            count = int(obj.get_child_count())
        except Exception as exc:                    # noqa: BLE001
            raise SubtreeInvalid(f'child_count_failed:{type(exc).__name__}') from exc
        if count < self._min_items:
            raise SubtreeInvalid(f'child_count={count}')
        out: list[str] = []
        for i in range(count):
            try:
                child = obj.get_child_at_index(i)
                if child is None:
                    raise SubtreeInvalid(f'child_none:{i}')
                role = child.get_role_name() or ''
                name = child.get_name() or ''
            except SubtreeInvalid:
                raise
            except Exception as exc:                # noqa: BLE001
                raise SubtreeInvalid(
                    f'child_read_failed:{type(exc).__name__}@{i}') from exc
            if role not in ITEM_ROLES:
                raise SubtreeInvalid(f'child_role:{role!r}@{i}')
            if not name.strip():
                raise SubtreeInvalid(f'child_name_empty:{i}')
            out.append(name)
        return out

    # -- 慢路径 ----------------------------------------------------------- #
    def _rescan_and_cache(self) -> list[str]:
        self.stats.rescans += 1
        logger.debug('会话列表整树重扫(第 %d 次)', self.stats.rescans)
        node, names = self._rescan()
        self._node = node
        self._obj = getattr(node, 'obj', None)
        return list(names)

    def _clear(self) -> None:
        self._node = None
        self._obj = None

    def _note_fallback(self, exc: SubtreeInvalid) -> None:
        self.stats.fallbacks += 1
        reason = exc.reason or 'unknown'
        self.stats.fallback_reasons[reason] = \
            self.stats.fallback_reasons.get(reason, 0) + 1
        self.stats.last_fallback_reason = reason
        self.stats.last_fallback_at = time.time()
        # 回退 = 走了慢路径。不静默:日志里留一行,面板/统计里能查次数。
        logger.info('会话列表缓存失效,回退整树重扫: %s (累计 %d 次)',
                    reason, self.stats.fallbacks)
