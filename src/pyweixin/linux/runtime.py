'''
pyweixin.linux.runtime
======================
运行时：驱动注入、懒连接、重连、异常归一化。

为什么单独一层：`platform.linux` 是"怎么操作 UI"，`linux_auto` 是"具体动作"，
而这一层是"**这次调用能不能做、失败算什么**"。它有四个职责：

1. **注入**：测试时可塞一个假 driver，不碰 X / D-Bus；
2. **懒连接**：模块 import 阶段绝不连接 AT-SPI（没有 DISPLAY 也能 import）；
3. **重连**：AT-SPI 对象路径会失效，失败后 invalidate 缓存再试一次；
4. **异常归一化**：把 platform/底层的异常统一成 `LinuxRuntimeError`，带 `kind`，
   上层不用分别 catch AtspiUnavailable / X11Unavailable / NotFoundError。
'''
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Optional

from ..Errors import NotLoginError, NotFoundError, NotStartError
from .models import ChatRow, Message
from .safety import DryRunResult, SafetyPolicy

#: 归一化后的错误类别
ERROR_KINDS = ('not_started', 'not_login', 'not_found',
               'a11y_unavailable', 'x11_unavailable', 'blocked', 'unknown')


class LinuxRuntimeError(RuntimeError):
    '''Linux 侧的统一异常。`kind` 见 `ERROR_KINDS`。'''

    def __init__(self, kind: str, message: str, cause: Optional[BaseException] = None):
        self.kind = kind if kind in ERROR_KINDS else 'unknown'
        self.cause = cause
        super().__init__(f'[{self.kind}] {message}')

    def to_dict(self) -> dict:
        return {'kind': self.kind, 'message': str(self),
                'cause': type(self.cause).__name__ if self.cause else None}


@dataclass
class RuntimeConfig:
    '''运行时配置。注意 `policy.dry_run` 默认 True。'''

    display: Optional[str] = None
    policy: SafetyPolicy = None            # type: ignore[assignment]

    def __post_init__(self):
        if self.policy is None:
            self.policy = SafetyPolicy()


class Runtime:
    '''一次 Python 进程内的 Linux 运行时。'''

    def __init__(self, driver: Any = None, config: Optional[RuntimeConfig] = None):
        self._driver = driver
        self.config = config or RuntimeConfig()
        self._client = None

    # -- 注入 / 懒连接 ----------------------------------------------------- #
    @property
    def driver(self):
        '''平台驱动。第一次访问才创建（此时才会碰 AT-SPI）。

        显式钉显示（2026-12-06 Xfce 实测教训）：X11 投递**和 AT-SPI 总线
        解析都跟 DISPLAY 走**（a11y 总线按 DISPLAY 的 X 原子解析，无视
        DBUS_SESSION_BUS_ADDRESS）——探针/驱动必须与微信同 DISPLAY，故这里
        显式构造并传入 display，不再靠环境变量"碰巧"一致。'''
        if self._driver is None:
            import os
            from ..platform.linux.driver import LinuxBackend
            disp = self.config.display or os.environ.get('DISPLAY') or ':99'
            self._driver = LinuxBackend(display=disp)
        return self._driver

    @property
    def client(self):
        '''`linux_auto.LinuxWeChat` 实例，带着策略里的白名单。'''
        if self._client is None:
            from ..linux_auto import LinuxWeChat
            self._client = LinuxWeChat(
                backend=self.driver,
                allowed_recipients=self.config.policy.allow.names,
            )
        return self._client

    def set_driver(self, driver: Any) -> None:
        '''换驱动（测试 / 重连用）。'''
        self._driver = driver
        self._client = None

    def reconnect(self) -> None:
        '''丢弃缓存的连接与快照。AT-SPI 对象路径失效后调用。'''
        self._client = None
        session = getattr(self._driver, 'session', None)
        if session is not None and hasattr(session, 'invalidate'):
            try:
                session.invalidate()
            except Exception:
                pass

    # -- 异常归一化 -------------------------------------------------------- #
    def normalize(self, exc: BaseException) -> LinuxRuntimeError:
        '''把底层异常翻译成 `LinuxRuntimeError`。'''
        if isinstance(exc, LinuxRuntimeError):
            return exc
        if isinstance(exc, NotLoginError):
            return LinuxRuntimeError('not_login', str(exc), exc)
        if isinstance(exc, NotStartError):
            return LinuxRuntimeError('not_started', str(exc), exc)
        if isinstance(exc, (NotFoundError, LookupError)):
            return LinuxRuntimeError('not_found', str(exc), exc)
        name = type(exc).__name__
        if 'Atspi' in name:
            return LinuxRuntimeError('a11y_unavailable', str(exc), exc)
        if 'X11' in name:
            return LinuxRuntimeError('x11_unavailable', str(exc), exc)
        if isinstance(exc, PermissionError):
            return LinuxRuntimeError('blocked', str(exc), exc)
        return LinuxRuntimeError('unknown', f'{name}: {exc}', exc)

    def _call(self, fn, *args, retry: bool = True, **kwargs):
        '''执行一次底层调用；失败时归一化，必要时重连重试一次。'''
        try:
            return fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - 统一归一化
            err = self.normalize(exc)
            if retry and err.kind in ('not_found', 'a11y_unavailable'):
                try:
                    self.reconnect()
                    return fn(*args, **kwargs)
                except Exception as exc2:  # noqa: BLE001
                    raise self.normalize(exc2) from exc2
            raise err from exc

    # -- 只读能力（S0 起可用） --------------------------------------------- #
    def is_logged_in(self) -> bool:
        try:
            return bool(self._call(self.client.is_logged_in))
        except LinuxRuntimeError as exc:
            if exc.kind in ('not_started', 'a11y_unavailable'):
                return False
            raise

    def require_login(self) -> None:
        if not self.is_logged_in():
            raise LinuxRuntimeError('not_login', '微信未登录（或停在登录窗口）')

    def open_chat(self, friend: str):
        """打开会话（导航动作，不受白名单限制；发送才受限）。"""
        return self._call(self.client.open_chat, friend)

    def current_chat(self) -> Optional[str]:
        return self._call(self.client.current_chat)

    def session_rows(self) -> list[ChatRow]:
        '''把会话列表读成 `ChatRow`（只读，不点击）。'''
        from .empirical import parse_chat_row
        rows = self._call(self.client.session_rows)
        return [parse_chat_row(r) for r in rows]

    # -- 供编排层（media / mention / actions）使用的最小原语 --------------- #
    def key(self, spec: str) -> None:
        self.x11.key(spec)

    def type_text(self, text: str) -> None:
        self.x11.type_text(text)

    def paste_text(self, text: str) -> None:
        self.x11.paste_text(text)

    def focus_input(self) -> None:
        """聚焦聊天输入框。"""
        el = self._call(self.client.input_box)
        el.set_focus()
        time.sleep(0.1)

    def click_element(self, element) -> None:
        element.click_input()

    def dismiss_error_dialog(self) -> bool:
        """关掉微信的"发送失败"模态框（有就关，返回 True）。"""
        try:
            return bool(self._call(self.client.dismiss_error_dialog))
        except Exception:
            return False

    def open_file_dialog(self) -> None:
        """点工具栏「发送文件」打开 GTK 选择器（备选发送路径用）。"""
        from . import empirical
        for el in self.app_elements():
            if el.role in ('push button', 'button') and el.is_visible() \
                    and (el.window_text() or '').strip() in empirical.BTN_SEND_FILE:
                el.click_input()
                return
        raise LinuxRuntimeError('not_found', '找不到「发送文件」按钮')

    def app_elements(self) -> list:
        """整个应用的可见元素（找菜单/弹层/对话框）。"""
        return self._call(self.client.app_elements)

    def message_elements(self) -> list:
        """当前会话消息项元素（带 rect），供方向判定使用。"""
        return self._call(self.client.message_items)

    def session_elements(self) -> list:
        """会话列表项元素（带 rect）。"""
        return self._call(self.client.session_items)

    @property
    def x11(self):
        """X11 原语（截图/RGB 抓取）；会触发驱动创建。"""
        return self.driver.x11

    def read_messages(self, count: int = 10) -> list[Message]:
        """读当前会话最近 `count` 条消息（只读）。"""
        raw = self._call(self.client.read_messages, count)
        out: list[Message] = []
        for item in raw:
            if isinstance(item, Message):
                out.append(item)
                continue
            out.append(Message(
                content=item.get('content', ''),
                kind=item.get('kind') or item.get('type') or 'text',
                sender=item.get('sender'),
                is_self=item.get('is_self'),
                ts=item.get('ts'),
                raw=item.get('raw'),
            ))
        return out

    # -- 发送（受策略约束） ------------------------------------------------- #
    def send_text(self, friend: str, text: str) -> Any:
        '''受 `SafetyPolicy` 约束的发送入口。

        * `dry_run=True`（默认）：只做检查与审计，返回 `DryRunResult`，**不碰 UI**
        * `dry_run=False`：真发，发送前后都记审计（只记长度与哈希）
        '''
        policy = self.config.policy
        try:
            name = policy.guard(friend, text)
        except PermissionError as exc:            # SendBlocked
            policy.audit.record('send_text', friend, text, dry_run=policy.dry_run,
                                ok=False, note=str(exc))
            raise self.normalize(exc) from exc

        if policy.dry_run:
            policy.audit.record('send_text', name, text, dry_run=True, ok=True,
                                note='dry_run')
            return DryRunResult(would_send=True, friend=name, length=len(text),
                                digest=hashlib_sha8(text))

        self.require_login()
        try:
            rec = self._call(self.client.send_message, name, text)
        except Exception as exc:  # noqa: BLE001
            policy.audit.record('send_text', name, text, dry_run=False, ok=False,
                                note=type(exc).__name__)
            raise self.normalize(exc) from exc
        policy.audit.record('send_text', name, text, dry_run=False, ok=True)
        return rec


def hashlib_sha8(text: str) -> str:
    '''正文哈希前 8 位（审计用，不可逆）。'''
    import hashlib
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()[:8]


# --------------------------------------------------------------------------- #
# 进程级默认运行时
# --------------------------------------------------------------------------- #
_default_runtime: Optional[Runtime] = None


def default_runtime() -> Runtime:
    '''取进程级默认运行时（懒创建，不连接任何东西）。'''
    global _default_runtime
    if _default_runtime is None:
        _default_runtime = Runtime()
    return _default_runtime


def set_default_runtime(rt: Optional[Runtime]) -> None:
    '''替换默认运行时（测试 / 手工注入用）。'''
    global _default_runtime
    _default_runtime = rt
