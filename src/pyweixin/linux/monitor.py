'''
pyweixin.linux.monitor
======================
消息监听。三条硬要求：

1. **可中断**：支持 `stop`（`threading.Event` / 可调用对象 / `Listener.stop()`）
   与 `duration` 双重退出条件；绝不允许 `while True` 死循环。
2. **可测试**：时钟与 sleep 可注入，单测里能在毫秒级跑完"30 秒监听"。
3. **只读优先**：默认只读会话列表做 diff，**不打开任何会话**；
   需要读正文时才显式 `open_chat=True`（并受白名单约束）。

对应 Windows：`Monitor.listen_on_sessionList` / `listen_on_newMessages` /
`listen_on_chat`。前两个基于会话列表 diff，第三个基于当前会话的消息列表 diff。
'''
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Optional

from .empirical import parse_chat_row, parse_duration
from .models import ChatRow, Message
from .parsing import parse_messages
from .sessions import diff_signatures, signatures


class ListenTimeout(RuntimeError):
    '''监听在没有拿到任何变化时到达上限（可选抛出，默认不抛）。'''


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
    '''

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
                 max_iterations: int = 100_000):
        self.interval = float(interval)
        self.clock = clock
        self.sleep = sleep
        self.max_iterations = int(max_iterations)
        self._stop_when = stop
        self._event = threading.Event()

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
        '''跑到达时/被停/迭代上限，返回每次 `poll()` 的非空结果列表。'''
        if duration is not None and not isinstance(duration, (int, float)):
            duration = parse_duration(duration)
        start = self.clock()
        events: list = []
        iterations = 0
        while True:
            if self.stopped:
                break
            elapsed = self.clock() - start
            if duration is not None and elapsed >= duration:
                break
            if iterations >= self.max_iterations:
                break
            result = self.poll(elapsed)
            if result:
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
        return events


class _SessionListener(Listener):
    '''监听会话列表：轮询 `session_rows()` 并做指纹 diff。'''

    def __init__(self, client, *, with_detail: bool = False,
                 open_chat: bool = False, include_muted: bool = False, **kwargs):
        super().__init__(**kwargs)
        self.client = client
        self.with_detail = with_detail
        self.open_chat = open_chat
        self.include_muted = include_muted
        self._base = signatures(self._rows())

    def _rows(self) -> list[ChatRow]:
        return [parse_chat_row(r) for r in self.client.session_rows()]

    def poll(self, elapsed: float) -> Optional[dict]:
        current = signatures(self._rows())
        changed = diff_signatures(self._base, current)
        if not changed:
            return None
        rows = {r.name: r for r in self._rows()}
        self._base = current
        out: dict[str, Any] = {}
        for name, delta in changed.items():
            row = rows.get(name)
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
                           max_iterations: int = 100_000) -> dict[str, int]:
    '''监听会话列表，返回 ``{会话名: 新增未读数}``（不打开会话）。'''
    listener = _SessionListener(client, interval=interval, stop=stop,
                                include_muted=include_muted,
                                max_iterations=max_iterations)
    events = listener.run(duration, on_event=on_event)
    merged: dict[str, int] = {}
    for ev in events:
        for name, delta in ev.items():
            merged[name] = merged.get(name, 0) + int(delta)
    return merged


def listen_on_new_messages(client, duration='30s', *, interval: float = 1.0,
                           stop=None, on_event=None, include_muted: bool = False,
                           max_iterations: int = 100_000) -> dict[str, list[dict]]:
    '''监听会话列表，返回 ``{会话名: [{'unread','preview','ts'}, ...]}``。

    与 `listen_on_session_list` 的区别只是保留每次变化的明细。
    '''
    listener = _SessionListener(client, with_detail=True, interval=interval,
                                stop=stop, include_muted=include_muted,
                                max_iterations=max_iterations)
    events = listener.run(duration, on_event=on_event)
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
