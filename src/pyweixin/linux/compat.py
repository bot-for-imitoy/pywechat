'''
pyweixin.linux.compat
=====================
名称 → 实现的注册表、A/B/C 分级、别名。

**核心不变量**：Windows 侧每一个公开名，在 Linux 门面上都必须存在。
做不到就抛 `NotImplementedError`（带分级与可读原因），**绝不允许 AttributeError** ——
AttributeError 会让上层"看起来像接口不存在"，而实际上是我们还没做或做不了，
这两种情况必须能被区分。

分级：

* **A**：用现有 AT-SPI + XTest 可对齐
* **B**：可实现但有已知偏差（截图/OCR/滚动/WebView），见 `docs/DEVIATIONS.md`
* **C**：不可行/不划算，见 `docs/LINUX-PARITY.md`

状态：

* `implemented`：现在就能用
* `planned`：可行但尚未实现
* `infeasible`：C 级
'''
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional

from ._registry import SPECS

GRADE_LABEL = {'A': '可对齐', 'B': '有偏差', 'C': '不可行'}
STATUS_LABEL = {'implemented': '已实现', 'planned': '计划中', 'infeasible': '不可行'}

#: Windows 名 -> Linux 侧额外暴露的别名（习惯叫法，方便从 linux_auto 迁移）
ALIASES: dict[str, tuple[str, ...]] = {
    'Navigator.open_dialog_window': ('open_chat',),
    'Navigator.capture_Login_QRCode': ('capture_login_qrcode',),
    'Tools.get_weixin_hwnd': ('get_window_id',),
    'utils.get_focused_element': ('get_focused',),
}


@dataclass(frozen=True)
class Spec:
    '''一个 Windows 公开名在 Linux 侧的分级与状态。'''

    name: str
    cls: str
    member: str
    kind: str          # method / function
    grade: str         # A / B / C
    status: str        # implemented / planned / infeasible
    phase: str         # S0..S4
    note: str = ''
    params: tuple[str, ...] = ()
    doc: str = ''

    @property
    def implemented(self) -> bool:
        return self.status == 'implemented'

    @property
    def grade_label(self) -> str:
        return GRADE_LABEL.get(self.grade, self.grade)

    def describe(self) -> str:
        sig = ', '.join(self.params)
        return (f'{self.name}({sig})  等级={self.grade}({self.grade_label}) '
                f'状态={self.status} 阶段={self.phase}')


_REGISTRY: dict[str, Spec] = {
    s['name']: Spec(
        name=s['name'], cls=s['class'], member=s['member'], kind=s['kind'],
        grade=s['grade'], status=s['status'], phase=s['phase'],
        note=s.get('note', ''), params=tuple(s.get('params', ())),
        doc=s.get('doc', ''),
    )
    for s in SPECS
}


def all_specs() -> list[Spec]:
    return list(_REGISTRY.values())


def names() -> list[str]:
    return sorted(_REGISTRY)


def get(name: str) -> Optional[Spec]:
    return _REGISTRY.get(name)


def specs_for_class(cls_name: str) -> list[Spec]:
    return [s for s in _REGISTRY.values() if s.cls == cls_name]


def summary() -> dict[str, Any]:
    '''对齐率基线。分母**排除 C 级不可行项**。'''
    total = len(_REGISTRY)
    grades = {'A': 0, 'B': 0, 'C': 0}
    statuses = {'implemented': 0, 'planned': 0, 'infeasible': 0}
    for s in _REGISTRY.values():
        grades[s.grade] = grades.get(s.grade, 0) + 1
        statuses[s.status] = statuses.get(s.status, 0) + 1
    reachable = total - grades['C']
    implemented = statuses['implemented']
    return {
        'total': total,
        'grades': grades,
        'statuses': statuses,
        'reachable': reachable,
        'infeasible': grades['C'],
        'implemented': implemented,
        'alignment_rate': round(implemented / reachable, 4) if reachable else 0.0,
        'alignment_rate_vs_total': round(implemented / total, 4) if total else 0.0,
    }


# --------------------------------------------------------------------------- #
# 桩
# --------------------------------------------------------------------------- #
def _not_implemented_message(spec: Spec) -> str:
    head = (f'[pyweixin.linux] {spec.cls}.{spec.member} '
            f'{"不可用" if spec.grade == "C" else "尚未实现"}'
            f'（等级 {spec.grade}：{spec.grade_label}；状态：{spec.status}；阶段：{spec.phase}）')
    lines = [head]
    if spec.note:
        lines.append(f'原因：{spec.note}')
    if spec.params:
        lines.append(f'Windows 侧签名：{spec.member}({", ".join(spec.params)})')
    lines.append('说明：Linux 侧该名字保留是为了与 Windows 接口对齐；'
                 '详见 docs/LINUX-PARITY.md'
                 + ('、docs/DEVIATIONS.md' if spec.grade == 'B' else '') + '。')
    return '\n'.join(lines)


def make_stub(spec: Spec) -> Callable[..., Any]:
    '''生成一个"可调用但会给出可读原因"的桩。'''

    def _stub(*args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError(_not_implemented_message(spec))

    _stub.__name__ = spec.member
    _stub.__qualname__ = f'{spec.cls}.{spec.member}'
    _stub.__doc__ = (f'[未实现] {spec.doc}\n\n'
                     f'等级：{spec.grade}（{spec.grade_label}）/ 阶段：{spec.phase}\n'
                     f'{("原因：" + spec.note) if spec.note else ""}')
    _stub._linux_spec = spec          # type: ignore[attr-defined]
    return _stub


def finalize(cls: type, extra_names: Iterable[str] = ()) -> type:
    '''给门面类补齐注册表里的全部成员。

    - 已经定义（implemented）的成员保持原样；
    - 其余全部挂上桩，保证"名字存在但会解释原因"。
    '''
    defined = set(dir(cls))
    for spec in specs_for_class(cls.__name__):
        if spec.member in defined:
            continue
        setattr(cls, spec.member, staticmethod(make_stub(spec)))
    # 别名：指向同一个实现（`Navigator.open_chat is Navigator.open_dialog_window`）
    for alias, targets in ALIASES.items():
        spec = _REGISTRY.get(alias)
        if spec is None or spec.cls != cls.__name__:
            continue
        base = getattr(cls, spec.member, None)
        if base is None:
            continue
        for target in targets:
            if target not in dir(cls):
                setattr(cls, target, staticmethod(base))
    return cls
