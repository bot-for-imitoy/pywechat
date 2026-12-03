'''
pyweixin.linux
==============
Linux 后端门面：**与 Windows 同名**的 `WeChatAuto` / `Tools` / `Navigator`。

这个包是纯 Python 的"接线层"，import 阶段**不连接 AT-SPI、不需要 DISPLAY**：
真正碰 X11/D-Bus 的代码在 `pyweixin.platform.linux`，只有调用到时才加载。

```python
from pyweixin import WeChatAuto, Tools, Navigator      # 与 Windows 写法一致

WeChatAuto.Messages.send_messages_to_friend('文件传输助手', ['hi'])
Navigator.open_dialog_window('文件传输助手')
Tools.is_weixin_running()
```

分级（A/B/C）与覆盖情况见 `docs/LINUX-PARITY.md`，机器可读版本见
`docs/api-surface.json`。

注意：发送默认 **dry_run=True**，即默认只做检查与审计、不真发。
要真发必须显式 `pyweixin.linux.runtime.set_default_runtime(...)` 并构造
`SafetyPolicy.live(...)`。
'''
from __future__ import annotations

from types import SimpleNamespace

from . import compat, empirical, models, safety
from .auto import (AutoReply, Call, Collections, ColorMatch, Contacts, Files,
                   FriendSettings, Messages, Moments, Monitor, Navigator,
                   Settings, Tools, utils)
from .runtime import (LinuxRuntimeError, Runtime, RuntimeConfig,
                      default_runtime, set_default_runtime)
from .system import SystemSettings

__all__ = [
    'WeChatAuto', 'Tools', 'Navigator', 'utils', 'ColorMatch',
    'SystemSettings',
    'models', 'empirical', 'safety', 'compat', 'runtime',
    'Runtime', 'RuntimeConfig', 'LinuxRuntimeError',
    'default_runtime', 'set_default_runtime',
    'summary', 'describe', 'surface',
]

#: 与 Windows `pyweixin.WeChatAuto` 模块同名同形的命名空间
WeChatAuto = SimpleNamespace(
    AutoReply=AutoReply,
    Call=Call,
    Collections=Collections,
    Contacts=Contacts,
    Files=Files,
    FriendSettings=FriendSettings,
    Messages=Messages,
    Moments=Moments,
    Monitor=Monitor,
    Settings=Settings,
)

#: 让 `pyweixin.linux.runtime` 这个属性也指向模块（而不是被 runtime.py 遮蔽）
import sys as _sys
runtime = _sys.modules[__name__ + '.runtime']


def summary() -> dict:
    '''对齐率基线（分母排除 C 级不可行项）。'''
    return compat.summary()


def describe(name: str) -> str:
    '''查看某个 Windows 名字在 Linux 侧的分级/状态。

    允许省略前缀：`Call.voice_call`、`WeChatAuto.Call.voice_call`、
    `Tools.is_weixin_running`、`utils.At` 都能查到。
    '''
    spec = compat.get(name)
    if spec is None:
        for prefix in ('WeChatAuto.', ''):
            spec = compat.get(prefix + name)
            if spec is not None:
                break
    if spec is None:
        matches = [s for s in compat.all_specs() if s.name.endswith('.' + name)]
        spec = matches[0] if len(matches) == 1 else None
    if spec is None:
        raise KeyError(f'未登记的名字：{name!r}（共 {len(compat.all_specs())} 条）')
    return spec.describe()


def surface() -> list[dict]:
    '''导出全部条目的机器可读视图（与 docs/api-surface.json 一致）。'''
    return [
        {
            'name': s.name, 'class': s.cls, 'member': s.member, 'kind': s.kind,
            'grade': s.grade, 'status': s.status, 'phase': s.phase,
            'note': s.note, 'params': list(s.params), 'doc': s.doc,
        }
        for s in compat.all_specs()
    ]
