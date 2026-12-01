'''
pyweixin.linux.single_instance
==============================
单实例互斥（`flock`）。

**上游对照**：Windows 版 pywechat **没有**用 `CreateMutex`（grep 无命中），
所以这里不是"对齐某个 Windows 接口"，而是补一个 Linux 侧真正需要的护栏：
防止两份自动化脚本同时驱动同一个微信窗口（互相抢焦点、把界面点乱）。

设计取舍：

* 用 `flock(LOCK_EX | LOCK_NB)` 而不是 PID 文件 —— 进程崩溃时内核自动释放，
  不会留下"陈旧锁"（PID 文件方案需要额外的存活检测，且有竞态）；
* 锁文件放在 `$XDG_RUNTIME_DIR`（用户私有、登录会话结束自动清理）；
  该变量缺失时退回 `~/.cache/pyweixin/`；
* **不阻止**微信客户端本身多开，只约束"自动化脚本"这一层；
* 拿不到锁时抛 `SingleInstanceError`，调用方自己决定是等待还是退出。

典型用法::

    with single_instance.acquire('wechat') as guard:
        ...  # 独占操作
    # 退出 with 自动释放（进程退出也会释放）
'''
from __future__ import annotations

import errno
import fcntl
import os
from pathlib import Path
from typing import Optional


class SingleInstanceError(RuntimeError):
    kind = 'single_instance'

    def __init__(self, message: str, kind: Optional[str] = None):
        if kind:
            self.kind = kind
        super().__init__(f'[{self.kind}] {message}')


def lock_dir() -> Path:
    """锁文件目录：优先 `$XDG_RUNTIME_DIR`，否则 `~/.cache/pyweixin`。"""
    runtime = os.environ.get('XDG_RUNTIME_DIR')
    base = Path(runtime) if runtime else Path.home() / '.cache' / 'pyweixin'
    return base


def lock_path(name: str = 'wechat') -> Path:
    """锁文件完整路径。`name` 会被清洗，避免路径穿越。"""
    safe = ''.join(c for c in name if c.isalnum() or c in '-_.')
    if not safe:
        raise SingleInstanceError(f'非法的锁名 {name!r}')
    return lock_dir() / f'pyweixin-{safe}.lock'


class InstanceGuard:
    """持有中的锁。支持 `with`，也支持显式 `release()`（幂等）。"""

    def __init__(self, path: Path, fd: int):
        self.path = path
        self._fd: Optional[int] = fd

    @property
    def held(self) -> bool:
        return self._fd is not None

    def release(self) -> bool:
        """释放锁；幂等，重复调用返回 False。"""
        if self._fd is None:
            return False
        try:
            fcntl.flock(self._fd, fcntl.LOCK_UN)
        finally:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
        return True

    def __enter__(self) -> 'InstanceGuard':
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.release()
        return False

    def to_dict(self) -> dict:
        return {'path': str(self.path), 'held': self.held}


def try_acquire(name: str = 'wechat') -> InstanceGuard:
    """非阻塞尝试拿锁；拿不到抛 `SingleInstanceError`。"""
    path = lock_path(name)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        os.close(fd)
        if exc.errno in (errno.EACCES, errno.EAGAIN):
            raise SingleInstanceError(
                f'已有另一个实例持有锁 {path}（防止两个脚本同时驱动微信）',
                kind='already_running') from exc
        raise SingleInstanceError(f'无法获取锁 {path}: {exc}') from exc
    # 写入持有者 PID，便于人工排查（不影响锁语义）
    try:
        os.truncate(fd, 0)
        os.write(fd, f'{os.getpid()}\n'.encode())
    except OSError:
        pass
    return InstanceGuard(path, fd)


def acquire(name: str = 'wechat') -> InstanceGuard:
    """`try_acquire` 的同义词，保持调用侧可读性。"""
    return try_acquire(name)


def is_held(name: str = 'wechat') -> bool:
    """只探测、不抢占：当前是否有别的进程持有锁。"""
    path = lock_path(name)
    if not path.exists():
        return False
    fd = os.open(str(path), os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return True
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)
