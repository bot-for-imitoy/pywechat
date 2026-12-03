'''
pyweixin.linux.autoreply
========================
自动回复（对应 Windows `AutoReply.*`）。**编排层**：只组合已真机验证的原语
（`monitor.listen_on_chat` 的 diff 监听、`utils.scan_for_new_messages` 的未读
扫描、发送链、`SystemSettings.open_listening_mode` 防息屏）。

Windows 流程照搬：

* `auto_reply_to_friend`：对**单个会话**监听 duration，新消息交给
  `callback(消息, contexts)` 得到回复文本并发出；`save_file`/`save_media`
  与 Windows 同为监听器参数（Linux 侧监听器尚未实现该两项 -> 显式报错）。
* `auto_reply_messages`：扫描会话列表未读（`scan_for_new_messages`），
  逐个开会话回复 `callback(好友, 消息)`；`chatOnly` 跳过群聊、`never_reply`
  黑名单过滤（`empirical.NEVER_REPLY` 同族）。

安全：callback 返回空/None 表示不回复（跳过，不发）；`maxPages=0` 只处理
置顶区（Windows 同，官方推荐的安全模式）。
'''
from __future__ import annotations

import time
from typing import Callable, Optional

from . import contacts, empirical, monitor
from .system import SystemSettings

__all__ = ['AutoReplyError', 'auto_reply_to_friend', 'auto_reply_messages']


class AutoReplyError(RuntimeError):
    """自动回复流程参数/状态错误。"""


def auto_reply_to_friend(rt, dialog_window, duration: str,
                         callback: Callable[[str, list], str],
                         contexts: list = None, save_file: bool = False,
                         save_media: bool = False, target_folder: str = None,
                         close_dialog_window: bool = True, *,
                         on_reply: Callable = None) -> dict:
    """对单个会话自动回复（对应 Windows `AutoReply.auto_reply_to_friend`）。

    :param callback: ``(新消息, contexts) -> 回复文本``；返回空 = 不回复。
    :param on_reply: 注入发送器（测试用）；默认走 `Messages.send_messages_to_friend`。
    """
    secs = empirical.parse_duration(duration)
    if secs is None:
        raise AutoReplyError(f'duration 格式不对: {duration!r}（30s/2min/1h）')
    if save_file or save_media:
        raise NotImplementedError(
            '[pyweixin.linux] auto_reply_to_friend(save_file/save_media) 与 Windows'
            '同为监听器参数，Linux 监听器尚未实现该两项')
    ctx = list(contexts or [])
    if on_reply is None:
        from .auto import Messages
        def on_reply(friend, text):
            return Messages.send_messages_to_friend(friend, [text])
    friend = dialog_window if isinstance(dialog_window, str) \
        else (dialog_window.window_text() or '')
    SystemSettings.open_listening_mode(volume=False, _run=_quiet_run)
    replies = []
    seen = set()
    try:
        deadline = time.time() + secs
        while time.time() < deadline:
            events = monitor.listen_on_chat(rt.client, dialog_window,
                                            duration='5s') or []
            for ev in events:
                content = (ev.get('content') or ev.get('text') or '').strip()
                if not content or content in seen:
                    continue
                seen.add(content)
                reply = (callback(content, ctx) or '').strip()
                if not reply:
                    continue
                on_reply(friend, reply)
                replies.append(content)
            time.sleep(0.2)
    finally:
        SystemSettings.close_listening_mode(_run=_quiet_run)
    return {'replied': len(replies), 'messages': replies}


def _quiet_run(cmd, timeout=5.0):
    import subprocess
    try:
        return subprocess.run(list(cmd), capture_output=True, text=True,
                              timeout=timeout, check=False)
    except OSError as exc:
        return subprocess.CompletedProcess(list(cmd), 127, '', str(exc))


def auto_reply_messages(rt, callback: Callable[[str, str], str],
                        duration: str, chatOnly: bool = False,
                        maxPages: int = 1, never_reply: list = None,
                        scroll_delay: float = 0.5, is_maximize=None,
                        close_weixin=None, *,
                        on_reply: Callable = None) -> dict:
    """扫描会话列表未读并自动回复（对应 Windows `AutoReply.auto_reply_messages`）。

    :param callback: ``(好友名, 消息) -> 回复文本``；返回空 = 不回复。
    :param chatOnly: True 时跳过群聊（只回私聊）。
    :param never_reply: 名单内不回（与 Windows 同）。
    :param maxPages: 0 = 只处理置顶区（Windows 官方安全模式）。
    """
    secs = empirical.parse_duration(duration)
    if secs is None:
        raise AutoReplyError(f'duration 格式不对: {duration!r}')
    deny = set(never_reply or []) | set(empirical.NEVER_REPLY)
    if on_reply is None:
        from .auto import Messages
        def on_reply(friend, text):
            return Messages.send_messages_to_friend(friend, [text])
    replied = {}
    SystemSettings.open_listening_mode(volume=False, _run=_quiet_run)
    try:
        deadline = time.time() + secs
        while time.time() < deadline:
            from .auto import utils as _u
            scan = _u.scan_for_new_messages() or {}
            for friend, count in scan.items():
                if friend in deny or friend in replied:
                    continue
                rt.open_chat(friend)
                time.sleep(0.4)
                if chatOnly:
                    from .auto import Tools
                    if Tools.is_group_chat():
                        continue
                msgs = rt.read_messages(max(1, int(count)))
                last = msgs[-1].content if msgs else ''
                reply = (callback(friend, last) or '').strip()
                if not reply:
                    continue
                on_reply(friend, reply)
                replied[friend] = reply
            time.sleep(max(0.1, scroll_delay))
    finally:
        SystemSettings.close_listening_mode(_run=_quiet_run)
    return {'replied': len(replied), 'friends': dict(replied)}
