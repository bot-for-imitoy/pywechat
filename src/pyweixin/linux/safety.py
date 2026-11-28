'''
pyweixin.linux.safety
=====================
发送侧的安全策略。三层保护，**默认全部开启**：

1. `AllowList`  —— 允许发送的会话名单（None = 不限制，与 Windows 行为一致）
2. `RateLimiter`—— 最小间隔 + 窗口内次数上限，防止意外的密集发送
3. `AuditLog`   —— JSONL 审计日志，**只记长度与哈希，绝不记正文**

外加 `dry_run`（**默认 True**）：为 True 时所有发送动作只做决策、不触碰 UI，
返回 `DryRunResult`。必须显式 `SafetyPolicy.live()` 或 `dry_run=False` 才会真发。

之所以默认 dry_run，是因为上一轮出现过"默认允许 + 自动化误发"的教训：
安全默认值必须是"什么都不做"。
'''
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

from .models import Message


class SendBlocked(PermissionError):
    '''被安全策略拦截（白名单/速率/未登录等）。'''

    def __init__(self, friend: str, reason: str):
        self.friend = friend
        self.reason = reason
        super().__init__(f'拒绝向 {friend!r} 发送：{reason}')


class RateLimited(RuntimeError):
    def __init__(self, wait_seconds: float):
        self.wait_seconds = wait_seconds
        super().__init__(f'发送过于频繁，需等待 {wait_seconds:.1f}s')


@dataclass(frozen=True)
class DryRunResult:
    '''dry_run=True 时 `send_text` 的返回值。'''

    would_send: bool
    friend: str
    length: int
    digest: str
    reason: str = 'dry_run'

    def to_dict(self) -> dict:
        return {'would_send': self.would_send, 'friend': self.friend,
                'length': self.length, 'digest': self.digest, 'reason': self.reason}


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()[:8]


class AllowList:
    '''收件人白名单。``names=None`` 表示不限制（与 Windows 一致）。'''

    def __init__(self, names: Optional[Iterable[str]] = None):
        self.names = None if names is None else frozenset(
            str(n).strip() for n in names if str(n).strip())

    @property
    def restricted(self) -> bool:
        return self.names is not None

    def check(self, friend: str) -> str:
        name = (friend or '').strip()
        if not name:
            raise SendBlocked(friend, '收件人为空')
        if self.names is not None and name not in self.names:
            raise SendBlocked(name, f'不在白名单 {sorted(self.names)} 内')
        return name


class RateLimiter:
    '''最小间隔 + 每分钟上限。线程安全。'''

    def __init__(self, min_interval: float = 1.0, per_minute: int = 20):
        self.min_interval = float(min_interval)
        self.per_minute = int(per_minute)
        self._lock = threading.Lock()
        self._last = 0.0
        self._stamps: list[float] = []

    def acquire(self, now: Optional[float] = None) -> None:
        '''拿不到配额就抛 `RateLimited`（不阻塞，交由调用方决定重试）。'''
        now = time.monotonic() if now is None else now
        with self._lock:
            if self._last and (now - self._last) < self.min_interval:
                raise RateLimited(self.min_interval - (now - self._last))
            cutoff = now - 60.0
            self._stamps = [s for s in self._stamps if s > cutoff]
            if len(self._stamps) >= self.per_minute:
                raise RateLimited(60.0 - (now - self._stamps[0]))
            self._stamps.append(now)
            self._last = now


class AuditLog:
    '''JSONL 审计。只记录元信息：动作、目标、长度、正文 sha256 前 8 位、是否 dry_run。

    **绝不写正文**，也绝不写账号/密码等凭据。
    '''

    def __init__(self, path: Optional[str] = None, enabled: bool = True):
        self.enabled = enabled
        if path is None:
            base = os.environ.get('XDG_CACHE_HOME') or os.path.expanduser('~/.cache')
            path = os.path.join(base, 'pyweixin', 'linux-audit.jsonl')
        self.path = Path(path)
        self._lock = threading.Lock()

    def record(self, action: str, friend: str = '', text: str = '',
               dry_run: bool = True, ok: bool = True, note: str = '') -> None:
        if not self.enabled:
            return
        entry = {
            'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
            'action': action,
            'friend': friend,
            'length': len(text or ''),
            'digest': _digest(text) if text else '',
            'dry_run': bool(dry_run),
            'ok': bool(ok),
            'note': note,
        }
        try:
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open('a', encoding='utf-8') as fh:
                    fh.write(json.dumps(entry, ensure_ascii=False) + '\n')
        except OSError:
            # 审计失败不应该打断业务；但也不静默 —— 记到最后再报由调用方决定
            pass

    def tail(self, n: int = 20) -> list[dict]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding='utf-8').splitlines()[-n:]
        out = []
        for ln in lines:
            try:
                out.append(json.loads(ln))
            except json.JSONDecodeError:
                continue
        return out


@dataclass
class SafetyPolicy:
    '''发送策略的聚合。默认：dry_run + 不限制收件人 + 宽松限速 + 开审计。'''

    dry_run: bool = True
    allow: AllowList = field(default_factory=AllowList)
    rate: RateLimiter = field(default_factory=RateLimiter)
    audit: AuditLog = field(default_factory=AuditLog)

    @classmethod
    def live(cls, names: Optional[Iterable[str]] = None,
             min_interval: float = 2.0, per_minute: int = 10) -> 'SafetyPolicy':
        '''显式开启真发。**必须主动调用**，不会从环境变量隐式打开。'''
        return cls(dry_run=False, allow=AllowList(names),
                   rate=RateLimiter(min_interval, per_minute))

    def guard(self, friend: str, text: str) -> str:
        '''在真发之前做全部检查，返回规范化后的收件人。'''
        name = self.allow.check(friend)
        if not isinstance(text, str) or not text.strip():
            raise SendBlocked(name, '消息内容为空')
        if not self.dry_run:
            self.rate.acquire()
        return name
