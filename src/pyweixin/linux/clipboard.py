'''
pyweixin.linux.clipboard
========================
剪贴板"借还"：发送前保存、发送后恢复，避免污染用户自己的剪贴板。

X11 剪贴板没有"原子替换"的概念，只能尽力而为：

* 原来是纯文本 → 读完再写回，可完整恢复；
* 原来是图片/文件列表 → 只能记录 TARGETS，**无法可靠复原**，
  此时 `restorable=False`，`restore()` 会保持沉默（不会把用户的图片冲掉成空）。

用法::

    with ClipboardGuard(rt.x11) as guard:
        rt.x11.set_clipboard_uris(paths)
        rt.x11.key('ctrl+v')
    # 退出时自动恢复
'''
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

TEXT_TARGETS = ('UTF8_STRING', 'text/plain;charset=utf-8', 'text/plain', 'STRING')


@dataclass(frozen=True)
class ClipboardSnapshot:
    '''一次剪贴板快照。'''

    targets: tuple[str, ...] = ()
    text: Optional[str] = None

    @property
    def empty(self) -> bool:
        return not self.targets and self.text is None

    @property
    def restorable(self) -> bool:
        '''只有"原本就是文本"才能可靠恢复。'''
        return self.text is not None

    def to_dict(self) -> dict:
        return {'targets': list(self.targets),
                'has_text': self.text is not None,
                'restorable': self.restorable}


class ClipboardGuard:
    '''上下文管理器：进入时快照，退出时恢复（仅文本）。'''

    def __init__(self, x11):
        self.x11 = x11
        self.snapshot: Optional[ClipboardSnapshot] = None

    def __enter__(self) -> ClipboardSnapshot:
        targets: tuple[str, ...] = ()
        text: Optional[str] = None
        try:
            targets = tuple(self.x11.clipboard_targets())
            if any(t in targets for t in TEXT_TARGETS):
                text = self.x11.clipboard_text_or_none()
        except Exception:
            pass
        self.snapshot = ClipboardSnapshot(targets=targets, text=text)
        return self.snapshot

    def __exit__(self, exc_type, exc, tb) -> bool:
        try:
            if self.snapshot is not None:
                self.x11.restore_clipboard_text(self.snapshot.text)
        except Exception:
            pass
        return False      # 不吞异常
