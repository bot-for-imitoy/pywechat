'''
pyweixin.linux.parsing
======================
消息解析：把「读到的原始项」规范化成 Windows `utils.parse_messages` 的三元组。

Windows 的 `parse_messages(details)` 依赖 `class_name` 判断消息类型；
Linux 没有类名，只能用 `name` 的文本前缀推断（`empirical.TYPE_PREFIXES`）。
这是 **B 级偏差**：以 `[图片]` 开头的纯文本会被误判为图片，但正文不受影响。

输入刻意做得宽容：`str` / `dict` / `Message` / `(content, sender)` 都接受，
方便从 `read_messages()`、`message_items()`、单元测试三种来源复用。
'''
from __future__ import annotations

from typing import Any, Iterable, Optional

from .empirical import classify_text
from .models import Message


def _normalize(item: Any) -> Message:
    if isinstance(item, Message):
        return item
    if isinstance(item, dict):
        return Message(
            content=item.get('content', ''),
            kind=item.get('kind') or item.get('type') or '',
            sender=item.get('sender'),
            is_self=item.get('is_self'),
            ts=item.get('ts'),
            raw=item.get('raw'),
        )
    if isinstance(item, (tuple, list)):
        content = item[0] if len(item) > 0 else ''
        sender = item[1] if len(item) > 1 else None
        return Message(content=str(content), sender=sender, kind='')
    return Message(content=str(item), kind='')


def parse_messages(details: Iterable[Any]
                   ) -> tuple[list[str], list[Optional[str]], list[str]]:
    '''返回 ``(contents, senders, message_types)``，与 Windows 同名函数一致。

    * ``contents``：消息正文（已去掉时间分割行）
    * ``senders``：发送者；**拿不到就是 None**，绝不猜
    * ``message_types``：文本 / 图片 / 文件 / 链接 / 语音 …（按前缀推断）
    '''
    contents: list[str] = []
    senders: list[Optional[str]] = []
    types: list[str] = []
    for raw in details:
        msg = _normalize(raw)
        content = (msg.content or '').strip()
        if not content:
            continue
        contents.append(content)
        senders.append(msg.sender)
        # kind 是默认值 'text' 时仍按文本前缀重判：否则从 str/tuple 进来的一律是 text
        types.append(msg.kind if msg.kind and msg.kind != 'text'
                     else classify_text(content))
    return contents, senders, types


def message_type_of(content: str) -> str:
    '''单条消息的类型推断（供需要逐个判断的调用方使用）。'''
    return classify_text(content)
