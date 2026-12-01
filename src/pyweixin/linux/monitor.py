'''
pyweixin.linux.monitor
======================
消息监听。三条硬要求：

1. **可中断**：支持 `stop`（`threading.Event` / 可调用对象 / `Listener.stop()`）
   与 `duration` 双重退出条件；绝不允许 `while True` 死循环。
2. **可测试**：时钟与 sleep 可注入，单测里能在毫秒级跑完"30 秒监听"。
3. **只读优先**：默认只读会话列表做 diff，**不打开任何会话**；
   需要读正文时才显式 `open_chat=True`（并受白名单约束）。
4. **不静默死亡**：UI 暂时读不到（用户切到「通讯录」时微信会销毁会话列表控件）
   → 跳过本轮并计数；**未登录 → 立刻终止并报错**；连续跳过超过上限
   → `ListenAbandoned` + 警告。`Listener.panel()` 里能查到跳过轮数、
   最后成功时间、停止原因。见 `_SessionListener` 的说明与
   docs/VERIFIED-ASSUMPTIONS.md §二 J。

对应 Windows：`Monitor.listen_on_sessionList` / `listen_on_newMessages` /
`listen_on_chat`。前两个基于会话列表 diff，第三个基于当前会话的消息列表 diff。
'''
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

from ..Errors import NotFoundError
from .empirical import NEVER_REPLY, parse_chat_row, parse_duration
from .models import ChatRow, Message
from .parsing import parse_messages
from .sessions import diff_signatures, signatures

logger = logging.getLogger('pyweixin.linux.monitor')
# 库不该往 stderr 打日志：没有配置 logging 时不刷屏（lastResort 只处理 WARNING+）
logger.addHandler(logging.NullHandler())


class ListenTimeout(RuntimeError):
    '''监听在没有拿到任何变化时到达上限（可选抛出，默认不抛）。'''


class ListenAbandoned(RuntimeError):
    '''监听**主动放弃**：`poll()` 所需的 UI 长时间读不到，或已经不在登录态。

    与"没有变化"不是一回事：这是"**监听已经不可信**"，必须让调用方看到，
    不能默默继续（那等于把"漏检"换成"根本没在监听"）。

    `Listener.panel()` 里有 `stop_reason` / `skipped_rounds` 等现场信息。
    '''


def _as_stop(stop: Any) -> Callable[[], bool]:
    '''把 Event / callable / None 统一成 "是否要停" 的判定函数。'''
    if stop is None:
        return lambda: False
    if isinstance(stop, threading.Event):
        return stop.is_set
    if callable(stop):
        return lambda: bool(stop())
    raise TypeError(f'stop 只支持 threading.Event / callable，收到 {type(stop)!r}')


class Listener:
    '''一次可中断的轮询。子类实现 `poll()`，本类负责循环与停止条件。

    :param stop: 外部停止信号，``threading.Event`` 或返回 bool 的可调用对象
    :param clock / sleep: 可注入，便于单测在毫秒级跑完"30 秒监听"
    :param max_consecutive_unavailable: 连续多少轮"读不到所需 UI"就放弃
        （默认 :data:`Listener.MAX_CONSECUTIVE_UNAVAILABLE` 轮）。
        "读不到"与"没变化"必须分开：前者说明监听已经不可信，需要有上限，
        否则"永远跳过"会变成第二种静默死亡。

    查登录态只在两种场合发生，别的地方一律不查：

    * **"读不到"期间**（退避）：第 1 轮必查，之后每
      `LOGIN_PROBE_INTERVAL_ROUNDS` 轮一次，**不做指数退避**。
    * **"可疑成功"**：读到列表但 **0 行**，或这一轮走了**整树重扫**
      （缓存失效过）—— 见 `_suspicious_success_reason()`。

    正常快路径（缓存直读 + 有行）**绝不探测**：列表能读出来本身就证明已登录，
    而探测在恢复场景要自建一次整树快照（**~2.8s**），会把 15ms 的热路径打回 2.8s。
    跳过轮里的探测只要 5–10ms（紧跟在失败的整树重扫之后，快照缓存还是热的）。

    可观测：`panel()` 返回计数与现场（跳过了几轮、登录态查了几次/省了几次、
    最后成功是第几秒、停止原因）。子类在 `poll()` 里：读不到 UI 调
    `note_unavailable(reason)`，成功读到调 `note_ok(elapsed)`。
    '''

    #: 连续多少轮读不到 UI 就放弃。默认 60 轮。**注意每轮真实成本**：会话列表
    #: 找不到时每轮都要整树重扫（实测 ~3s），所以 60 轮 ≈ 1 分钟（正常轮询）
    #: ～ 4 分钟（每轮都在重扫）。真正的"多久算太久"由下面那条秒数封顶。
    MAX_CONSECUTIVE_UNAVAILABLE = 60

    #: 连续读不到 UI 多少**秒**就放弃（默认 5 分钟）。与轮数上限取"先到先算"。
    MAX_UNAVAILABLE_SECONDS = 300.0

    #: 登录态**瞬时假阴性**的宽限轮数：`is_logged_in()` 返回 False 时先等这么多轮
    #: 再复核，仍 False 才放弃。实测（2026-12-01）点「进入微信」后约 2s 内
    #: `session_rows()` 已可读、而 `is_logged_in()` 仍是 False —— 不宽限会把
    #: "跳过一轮"误升级成 `ListenAbandoned`（长跑监听被误杀）。
    LOGIN_FALSE_GRACE_ROUNDS = 2

    #: "读不到"期间多久查一次登录态（退避）：第 1 轮必查，之后每 N 轮查一次。
    #: **不许改成指数退避** —— 见 `_should_probe_login()`。
    LOGIN_PROBE_INTERVAL_ROUNDS = 3

    #: 实测（2026-12-01）：单轮 `poll()` ≈ **10.5ms**（中位数，n=6）—— 会话列表
    #: 走「子树快照」快路径（只读缓存节点的直接子节点），不再整树重扫。
    #: 所以**真实漏检窗口 ≈ `interval`**（默认 1s），不再是 3 秒量级。
    #:
    #: 历史：修复前每轮都整树重扫（1176 节点，2.1–3.4s），漏检窗口是 3 秒量级。
    #: 见 docs/VERIFIED-ASSUMPTIONS.md §一 #19 / #20。冷启动的第一轮仍要
    #: 2–3s（首个整树快照），那是构造 `_SessionListener` 时的一次性成本。
    def __init__(self, interval: float = 1.0, stop: Any = None,
                 clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep,
                 max_iterations: int = 100_000,
                 max_consecutive_unavailable: Optional[int] = None,
                 max_unavailable_seconds: Optional[float] = None):
        self.interval = float(interval)
        self.clock = clock
        self.sleep = sleep
        self.max_iterations = int(max_iterations)
        self.max_consecutive_unavailable = int(
            self.MAX_CONSECUTIVE_UNAVAILABLE
            if max_consecutive_unavailable is None
            else max_consecutive_unavailable)
        self.max_unavailable_seconds = float(
            self.MAX_UNAVAILABLE_SECONDS
            if max_unavailable_seconds is None
            else max_unavailable_seconds)
        self._stop_when = stop
        self._event = threading.Event()
        # -- 可观测状态 --------------------------------------------------- #
        self._rounds = 0                    # 已执行的 poll 次数
        self._events = 0                    # 命中的事件数
        self._skipped = 0                   # 累计"读不到 UI"的轮数
        self._consecutive = 0               # 连续"读不到 UI"的轮数
        self._last_unavailable_reason = ''
        self._last_ok_elapsed: Optional[float] = None
        self._gap_seconds: Optional[float] = None   # 当前这段"读不到"已经持续多久
        self._last_ok_at: Optional[float] = None   # 墙钟时间
        self._stop_reason = ''
        #: 会话列表监听专用：实际查了几次登录态 / 因退避省了几次
        self._login_probes = 0
        self._login_probe_skipped = 0
        #: 连续几次 `is_logged_in()` 为 False（超过宽限才放弃）
        self._login_false_streak = 0
        #: 宽限实际用掉几次（可观测：说明"差点被误杀"发生过）
        self._login_grace_used = 0

    # -- 状态 ------------------------------------------------------------- #
    def panel(self) -> dict:
        '''监听现场（计数/原因/最后成功时间）。日志之外的第二条可查通道。'''
        return {
            'interval': self.interval,
            'rounds': self._rounds,
            'events': self._events,
            # 不用 self.stopped：那是"外部停止信号"，可能是个用户回调，
            # 查面板不该有副作用
            'stop_requested': self._event.is_set(),
            'stop_reason': self._stop_reason,
            'skipped_rounds': self._skipped,
            'consecutive_skipped': self._consecutive,
            'skip_limit': self.max_consecutive_unavailable,
            'skip_limit_seconds': self.max_unavailable_seconds,
            'gap_seconds': self._gap_seconds,
            'login_probes': self._login_probes,
            'login_probe_skipped': self._login_probe_skipped,
            'login_false_streak': self._login_false_streak,
            'login_grace_used': self._login_grace_used,
            'last_skip_reason': self._last_unavailable_reason,
            'last_ok_elapsed': self._last_ok_elapsed,
            'last_ok_at': self._last_ok_at,
        }

    def panel_line(self) -> str:
        '''一行摘要（日志用）。'''
        p = self.panel()
        return (f"rounds={p['rounds']} events={p['events']} "
                f"skipped={p['skipped_rounds']}/{p['skip_limit']} "
                f"consecutive={p['consecutive_skipped']} "
                f"last_ok_elapsed={p['last_ok_elapsed']} "
                f"stop_reason={p['stop_reason'] or '-'}")

    def note_unavailable(self, reason: str,
                         elapsed: Optional[float] = None) -> None:
        '''本轮读不到所需 UI：记一笔；连续超上限（轮数 **或** 秒数）就**放弃**
        （抛 `ListenAbandoned`）。

        子类在 `poll()` 的"暂时读不到"分支里调用它，然后 `return None`
        （= 本轮没有变化）。注意：这条路径**不动 diff 基线**，
        所以 UI 回来之后仍然能算出这期间的真实变化。

        :param elapsed: 当前这条 `run()` 已经跑了多久（与 `poll(elapsed)` 同一个值）。
            给了才能算"这段持续了多久"，用来做秒数封顶。
        '''
        self._skipped += 1
        self._consecutive += 1
        self._last_unavailable_reason = reason
        if elapsed is not None:
            # 还没成功过一次时，就以"本轮 run 开始"(elapsed=0)为锚点
            anchor = self._last_ok_elapsed if self._last_ok_elapsed is not None else 0.0
            self._gap_seconds = elapsed - anchor
        logger.debug('第 %d 轮读不到所需 UI：%s（连续 %d 轮 / %.1fs，累计 %d 轮）',
                     self._rounds, reason, self._consecutive,
                     self._gap_seconds or 0.0, self._skipped)
        too_many_rounds = self._consecutive >= self.max_consecutive_unavailable
        too_long = (self._gap_seconds is not None
                    and self._gap_seconds >= self.max_unavailable_seconds)
        if too_many_rounds or too_long:
            why = (f'连续 {self._consecutive} 轮' if too_many_rounds
                   else f'连续 {self._gap_seconds:.0f}s')
            self._stop_reason = f'unavailable_too_long: {reason}（{why}）'
            logger.warning('监听放弃：%s', self._stop_reason)
            raise ListenAbandoned(self._stop_reason)

    def note_ok(self, elapsed: float) -> None:
        '''本轮成功读到 UI：清连续计数，记下"最后成功"的时间。'''
        self._consecutive = 0
        self._gap_seconds = None
        self._last_ok_elapsed = elapsed
        self._last_ok_at = time.time()

    def stop(self) -> None:
        '''从其它线程/回调里中断监听。'''
        self._event.set()

    @property
    def stopped(self) -> bool:
        return self._event.is_set() or _as_stop(self._stop_when)()

    def poll(self, elapsed: float) -> Any:      # pragma: no cover - 由子类实现
        raise NotImplementedError

    def run(self, duration: Optional[float] = None,
            on_event: Optional[Callable[[Any], None]] = None) -> list:
        '''跑到达时/被停/迭代上限，返回每次 `poll()` 的非空结果列表。

        :raises ListenAbandoned: 连续多轮读不到所需 UI，或已经不在登录态。
            这是**故意的**：监听"静默死掉"比漏检更糟，必须让调用方看到。
            想容忍的话就 ``except ListenAbandoned`` 并读 `panel()`。
        '''
        if duration is not None and not isinstance(duration, (int, float)):
            duration = parse_duration(duration)
        start = self.clock()
        events: list = []
        iterations = 0
        try:
            while True:
                if self.stopped:
                    self._stop_reason = self._stop_reason or 'stopped'
                    break
                elapsed = self.clock() - start
                if duration is not None and elapsed >= duration:
                    self._stop_reason = self._stop_reason or 'duration'
                    break
                if iterations >= self.max_iterations:
                    self._stop_reason = self._stop_reason or 'max_iterations'
                    break
                result = self.poll(elapsed)
                self._rounds += 1
                if result:
                    self._events += 1
                    events.append(result)
                    if on_event is not None:
                        on_event(result)
                remaining = None
                if duration is not None:
                    remaining = duration - (self.clock() - start)
                    if remaining <= 0:
                        break
                self.sleep(min(self.interval, remaining) if remaining is not None
                           else self.interval)
                iterations += 1
        finally:
            if self._skipped:
                # 只在"曾经跳过"时打一行，正常监听不留噪音
                logger.info('监听结束：%s', self.panel_line())
        return events


class _SessionListener(Listener):
    '''监听会话列表：轮询 `session_rows()` 并做指纹 diff。

    **会话列表"暂时读不到"必须与"没变化"分开**（2026-12-01 实测）：用户点侧边栏
    「通讯录」时微信会**销毁**会话列表控件，`session_rows()` 抛 `NotFoundError`。
    修复前这里没有人接，`run()` 直接终止 —— 用户以为还在监听，实际已经死了，
    而且没有任何提示（见 docs/VERIFIED-ASSUMPTIONS.md §二 J）。

    现在分成三条路（这就是 `poll()` 里那段 try/except 的全部意义）：

    =============================  ==========================================
    情况                            行为
    =============================  ==========================================
    已登录 + 列表暂时不可见          跳过本轮（return None），计数 +1；
                                   连续超上限 -> `ListenAbandoned` + 警告
    未登录 / 确认不了登录态          立刻 `ListenAbandoned`（**必须报**）
    其它异常                        原样抛出（不吞）
    =============================  ==========================================
    '''

    def __init__(self, client, *, with_detail: bool = False,
                 open_chat: bool = False, include_muted: bool = False,
                 never_reply=None, filter_never_reply: bool = True, **kwargs):
        super().__init__(**kwargs)
        self.client = client
        self.with_detail = with_detail
        self.open_chat = open_chat
        self.include_muted = include_muted
        #: Windows 的 `Special_Labels.NeverReply`（Uielements.py:923）默认过滤
        #: 系统号/公众号；传 `never_reply=[...]` 追加，`filter_never_reply=False` 关掉
        self.filter_never_reply = bool(filter_never_reply)
        self.never_reply = frozenset(NEVER_REPLY) | frozenset(never_reply or ())
        #: 最近一次读取有没有走整树重扫（= 快路径缓存失效过）
        self._last_read_rescanned = False
        # 构造时读一次基线。此时列表就该在；不在就直接抛（不给"带病启动"的机会）。
        self._base = signatures(self._rows())

    def _rescan_count(self) -> Optional[int]:
        '''客户端暴露的"整树重扫次数"（没有这个能力就返回 None）。

        用来判断"这一轮读到的数据是不是走重扫来的"。`LinuxWeChat` /
        `runtime` 层都有 `session_list_stats()`；假替身/第三方实现没有也算正常。
        '''
        fn = getattr(self.client, 'session_list_stats', None)
        if fn is None:
            return None
        try:
            return int((fn() or {}).get('rescans', 0))
        except Exception:                           # noqa: BLE001 - 统计失败不该影响监听
            return None

    def _rows(self) -> list[ChatRow]:
        before = self._rescan_count()
        raw = self.client.session_rows()
        after = self._rescan_count()
        self._last_read_rescanned = (before is not None and after is not None
                                     and after > before)
        rows = [parse_chat_row(r) for r in raw]
        if self.filter_never_reply:
            # Windows `Special_Labels.NeverReply`（Uielements.py:923）：系统号/公众号
            # 不参与新消息统计。Linux 按标题比（Windows 监听分支比 automation_id，
            # 但 Linux 没有；:257/:266 就是按名字比的，语义一致）。
            rows = [r for r in rows if r.name.strip() not in self.never_reply]
        return rows

    @staticmethod
    def _is_unavailable(exc: BaseException) -> bool:
        '''这个异常是"这块 UI 暂时不在"，还是"未登录/没启动"？

        * `NotFoundError`（`linux_auto` 直连时抛）
        * `LinuxRuntimeError(kind='not_found')`（走 `runtime` 层时归一化后的样子）

        `not_started` / `not_login` **不算**不可用 —— 那是"真的不能监听"。
        '''
        if isinstance(exc, NotFoundError):
            return True
        return getattr(exc, 'kind', None) == 'not_found'

    def _is_logged_in(self) -> bool:
        '''能不能确认"只是 UI 暂时不可见"？

        客户端没有 `is_logged_in()`、或调用抛异常 -> 都按**不能确认**处理：
        宁可抛 `ListenAbandoned` 让人看到，也不要把"读不到"当成"没变化"。
        '''
        fn = getattr(self.client, 'is_logged_in', None)
        if fn is None:
            raise ListenAbandoned(
                '读不到会话列表，且 client 没有 is_logged_in()，'
                '无法确认是"暂时不可见"还是"未登录"')
        try:
            return bool(fn())
        except Exception as exc:                    # noqa: BLE001
            logger.warning('is_logged_in() 调用失败，按"不在登录态"处理：%s', exc)
            return False

    def _should_probe_login(self) -> bool:
        '''这一轮"读不到"要不要去确认登录态？

        第 1 轮**必查**（否则"未登录"永远发现不了），之后每
        `LOGIN_PROBE_INTERVAL_ROUNDS` 轮查一次 —— 即**最多间隔 3 轮**。
        刻意**不做指数退避**：1/2/4/8… 会退到"几分钟才查一次"，
        等于把"未登录必停"这条废掉。
        '''
        if self._consecutive == 0:
            return True
        if self._login_false_streak > 0:
            # 登录态存疑（宽限期内）时**每轮都复核**，不退避：这时省下的是
            # "确认是否被登出"的时间，而它决定要不要终止长跑监听。
            return True
        return self._consecutive % self.LOGIN_PROBE_INTERVAL_ROUNDS == 0

    def _abandon_not_logged_in(self, note: str) -> None:
        self._stop_reason = f'not_logged_in: {note}'
        logger.warning('监听终止：%s', self._stop_reason)
        raise ListenAbandoned(f'微信不在登录态（{note}）')

    def _suspicious_success_reason(self, rows) -> Optional[str]:
        '''读到了列表，但"读到的可能是假数据"的两种情形（都要补探测登录态）。

        1. **0 行**：登录态下微信的会话列表至少有一行，读到 0 行只可能是
           节点坏了 / 树状态错乱；
        2. **这一轮走了整树重扫**（快路径缓存失效过）：说明 UI 刚重建过，
           数据来源值得再确认一次。这两条都属于**罕见且本来就慢**的路径，
           多花 5–10ms 探测无感；正常快路径（缓存直读 + 有行）一律不探测。

        2026-12-01 实测：跳过轮里的探测 5–10ms；恢复当轮若探测要 ~2.8s
        （快路径不建快照，探测得自己建一次）—— 所以"恢复当轮必查"已被砍掉，
        只保留上面两种可疑情形。
        '''
        if not rows:
            return '成功读到会话列表但 0 行（登录态下不该发生）'
        if self._last_read_rescanned:
            return '成功读到会话列表，但这一轮走了整树重扫（缓存曾失效）'
        return None

    def poll(self, elapsed: float) -> Optional[dict]:
        try:
            rows = self._rows()
        except Exception as exc:                    # noqa: BLE001
            if not self._is_unavailable(exc):
                raise                               # 未登录/没启动/其它错误：照常抛
            if self._should_probe_login():
                self._login_probes += 1
                if self._is_logged_in():
                    self._login_false_streak = 0
                else:
                    # 宽限：连续 False 超过 LOGIN_FALSE_GRACE_ROUNDS 才放弃
                    self._login_false_streak += 1
                    if self._login_false_streak > self.LOGIN_FALSE_GRACE_ROUNDS:
                        self._abandon_not_logged_in(str(exc))
                    self._login_grace_used += 1
            else:
                # 退避：这一轮省掉一次登录态检查（实测 5–10ms），但**照样**记一轮"读不到"
                self._login_probe_skipped += 1
            # 已登录、只是列表暂时不可见：当"本轮无变化"，但**必须计数**。
            self.note_unavailable(f'会话列表当前不可见：{exc}', elapsed=elapsed)
            return None
        # 正常路径**不探测**登录态：会话列表能读出来，本身就证明已登录
        #（列表数据的来源就是登录后的 UI 树）。只有"可疑成功"才补一次探测
        #（5–10ms，且这些路径本来就已经慢了）：
        suspicious = self._suspicious_success_reason(rows)
        if suspicious:
            self._login_probes += 1
            if not self._is_logged_in():
                self._abandon_not_logged_in(suspicious)
        self.note_ok(elapsed)          # 这一轮确实读到了 UI
        current = signatures(rows)
        changed = diff_signatures(self._base, current)
        if not changed:
            return None
        rows_by_key = {r.name: r for r in rows}
        self._base = current
        out: dict[str, Any] = {}
        for name, delta in changed.items():
            row = rows_by_key.get(name)
            if row is None:
                continue
            if row.muted and not self.include_muted:
                continue
            if self.with_detail:
                out[name] = {'unread': delta, 'preview': row.preview, 'ts': row.ts}
            else:
                out[name] = delta
        return out or None


class _ChatListener(Listener):
    '''监听当前已打开的会话：轮询消息列表项并找出新增项。'''

    def __init__(self, client, expected: Optional[str] = None, **kwargs):
        super().__init__(**kwargs)
        self.client = client
        self.expected = expected
        self._seen = self._names()

    def _names(self) -> list[str]:
        return [m.get('content', '') for m in self.client.read_messages(200)]

    def _check_target(self) -> Optional[str]:
        current = self.client.current_chat()
        if self.expected and current and current.strip() != self.expected.strip():
            raise RuntimeError(
                f'监听目标 {self.expected!r} 与当前会话 {current!r} 不一致，拒绝继续')
        return current

    def poll(self, elapsed: float) -> Optional[list]:
        self._check_target()
        names = self._names()
        self.note_ok(elapsed)          # 这一轮确实读到了消息列表
        if names == self._seen:
            return None
        # 找最长公共前缀，后面全算新增（消息只会往后追加）
        i = 0
        while i < len(self._seen) and i < len(names) and self._seen[i] == names[i]:
            i += 1
        new_items = names[i:]
        self._seen = names
        if not new_items:
            return None
        contents, senders, types = parse_messages(new_items)
        return [Message(content=c, kind=k, sender=s).to_dict()
                for c, s, k in zip(contents, senders, types)]


def listen_on_session_list(client, duration='30s', *, interval: float = 1.0,
                           stop=None, on_event=None, include_muted: bool = False,
                           max_iterations: int = 100_000,
                           max_consecutive_unavailable: Optional[int] = None,
                           max_unavailable_seconds: Optional[float] = None,
                           never_reply=None, filter_never_reply: bool = True,
                           panel: Optional[dict] = None) -> dict[str, int]:
    '''监听会话列表，返回 ``{会话名: 新增未读数}``（不打开会话）。

    :param max_consecutive_unavailable: 连续多少轮读不到会话列表就放弃
        （默认 60 轮）。UI 暂时不可见（例如切到「通讯录」）会被跳过并计数，
        但**不能无限跳过** —— 那等于另一种静默死亡。
    :param panel: 传入一个 dict，函数返回/抛异常时都会填上 `Listener.panel()`
        （跳过了几轮、最后成功在第几秒、停止原因）。
    :raises ListenAbandoned: 未登录，或连续超上限。
    '''
    listener = _SessionListener(client, interval=interval, stop=stop,
                                include_muted=include_muted,
                                max_iterations=max_iterations,
                                max_consecutive_unavailable=max_consecutive_unavailable,
                                max_unavailable_seconds=max_unavailable_seconds,
                                never_reply=never_reply,
                                filter_never_reply=filter_never_reply)
    try:
        events = listener.run(duration, on_event=on_event)
    finally:
        if panel is not None:
            panel.update(listener.panel())
    merged: dict[str, int] = {}
    for ev in events:
        for name, delta in ev.items():
            merged[name] = merged.get(name, 0) + int(delta)
    return merged


def listen_on_new_messages(client, duration='30s', *, interval: float = 1.0,
                           stop=None, on_event=None, include_muted: bool = False,
                           max_iterations: int = 100_000,
                           max_consecutive_unavailable: Optional[int] = None,
                           max_unavailable_seconds: Optional[float] = None,
                           never_reply=None, filter_never_reply: bool = True,
                           panel: Optional[dict] = None) -> dict[str, list[dict]]:
    '''监听会话列表，返回 ``{会话名: [{'unread','preview','ts'}, ...]}``。

    与 `listen_on_session_list` 的区别只是保留每次变化的明细。
    参数（`max_consecutive_unavailable` / `panel`）含义相同。
    '''
    listener = _SessionListener(client, with_detail=True, interval=interval,
                                stop=stop, include_muted=include_muted,
                                max_iterations=max_iterations,
                                max_consecutive_unavailable=max_consecutive_unavailable,
                                max_unavailable_seconds=max_unavailable_seconds,
                                never_reply=never_reply,
                                filter_never_reply=filter_never_reply)
    try:
        events = listener.run(duration, on_event=on_event)
    finally:
        if panel is not None:
            panel.update(listener.panel())
    merged: dict[str, list[dict]] = {}
    for ev in events:
        for name, detail in ev.items():
            merged.setdefault(name, []).append(detail)
    return merged


def listen_on_chat(client, dialog_window: Any = None, duration='30s', *,
                   interval: float = 1.0, stop=None, on_event=None,
                   max_iterations: int = 100_000) -> list[dict]:
    '''监听**当前已打开**会话内的新消息。

    :param dialog_window: Windows 里是 WindowSpecification；Linux 侧接受
        会话名字符串、或带 `window_text()` 的对象、或 None（用当前会话）。
    :return: 新消息列表（``Message.to_dict()``）
    '''
    expected = None
    if isinstance(dialog_window, str):
        expected = dialog_window.strip()
    elif dialog_window is not None:
        try:
            expected = dialog_window.window_text().strip()
        except Exception:
            expected = None
    listener = _ChatListener(client, expected=expected, interval=interval,
                             stop=stop, max_iterations=max_iterations)
    events = listener.run(duration, on_event=on_event)
    merged: list[dict] = []
    for ev in events:
        merged.extend(ev)
    return merged
