'''
pyweixin.linux.models
=====================
跨接口共用的数据结构。全部 ``frozen=True``（不可变），并提供 ``to_dict()``，
方便上层直接 `json.dumps`。

设计上刻意不用 dict 传值：Windows 侧那些方法返回的是 tuple/list 混合结构，
Linux 侧用明确的类型，能在 S1-S4 逐个补齐时保持可读。
'''
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Optional


@dataclass(frozen=True)
class Message:
    '''一条聊天消息。'''

    content: str
    kind: str = 'text'              # text/image/file/link/voice/video/emoji/...
    sender: Optional[str] = None    # 发送者显示名；自己发的为 None 或 'self'
    is_self: Optional[bool] = None  # True=自己 False=对方 None=未判定
    ts: Optional[str] = None        # 时间分割行（如 '20:20' / '昨天 08:08'）
    raw: Optional[str] = None       # 未经清洗的原始 name，便于回溯

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ChatRow:
    '''会话列表里的一行。

    Linux 侧会话项的 AT-SPI ``name`` 形如 ``备注\\n预览\\n时间``，免打扰会话
    末尾还会多一行「消息免打扰」。这个结构就是它的规范化结果。
    '''

    name: str
    preview: str = ''
    ts: str = ''
    unread: int = 0
    muted: bool = False
    pinned: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Contact:
    '''通讯录里的一个联系人（或群）。'''

    name: str
    remark: str = ''
    alias: str = ''                 # 微信号
    kind: str = 'friend'            # friend/group/official/service/wecom
    tags: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class GroupMember:
    '''群成员。'''

    name: str                       # 群昵称
    alias: str = ''                 # 群备注/微信号
    is_owner: bool = False
    is_admin: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
