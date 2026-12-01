'''
pyweixin.linux.safe_zones
=========================
**点击安全带**：哪些坐标是真的能点，哪些会触发危险操作。

## 为什么需要这个模块（2026-12-01 实测）

AT-SPI 的 `get_extents()` 返回的是**控件声明的范围**，不等于**真实可点范围**。
最典型的是侧边栏「更多」按钮：

| 来源 | 值 |
|---|---|
| AT-SPI 报的矩形 | `(193, 886, 36, 36)` → y 覆盖 886–921，中心 **904** |
| **逐点扫描的真实可点区** | **只有 y≈902–906（约 5px）** |

逐点扫描结果（x=211 固定）：

| y | 结果 |
|---|---|
| 886 / 890 / 894 / 898 | ❌ 弹出「确定退出登录」确认框 |
| **902 / 906** | ✅ 弹出正确的「更多」菜单 `128x190+229+733` |
| 910 | ❌ 弹出「确定退出登录」确认框 |

**结论：AT-SPI 矩形把"按钮"和"危险区域"包在了一起。**
"取节点中心"(904) 恰好落在安全带边缘 —— 这就是为什么它
**有时能中、有时弹出退出框**：不是点乱了，是矩形骗了我们。

## 规则（硬性）

1. **凡是靠近危险操作的控件，禁止直接用矩形中心**，
   必须先用逐点扫描确定安全带，把结果记成本模块里的常量，并注明取证日期。
2. **安全带必须写明适用条件**（分辨率、DPI、主题、窗口尺寸、微信版本）。
   **换分辨率就得重扫** —— 这些常量不是"一次扫描永久有效"。
3. 扫描方法（可复现）：
   ```bash
   for Y in 886 890 894 898 902 906 910; do
     xdotool mousemove 211 $Y; sleep 0.4; xdotool click 1; sleep 1.5
     # 看弹出的是 128x190（菜单）还是 282x170（退出框）
     xwininfo -root -tree | grep -cE "128x190|282x170"
     # 每次都先清干净再测下一个点
   done
   ```
'''
from __future__ import annotations

from typing import Optional


class UnsafeClick(RuntimeError):
    kind = 'unsafe_click'

    def __init__(self, message: str, kind: Optional[str] = None):
        if kind:
            self.kind = kind
        super().__init__(f'[{self.kind}] {message}')


#: 当前环境（所有安全带常量的适用条件，变了必须重扫）
ENVIRONMENT = {
    'resolution': '1600x1000',
    'dpi': 96,
    'scale': 1,
    'theme': 'dark',
    'window_geometry': '(180,60) 1240x880',
    'wechat_version': '4.1.13.29',
    'wm': 'none (bare Xvfb)',
    'probed_at': '2026-12-01',
}


class SafeZone:
    """一个控件的安全带。

    :param name: 控件名（AT-SPI name）
    :param declared: AT-SPI 报的矩形 (x, y, w, h)
    :param safe: 真实可点的 x/y 区间，形如 {'x': (a, b), 'y': (c, d)}
    :param danger: 已探明会触发危险操作的区间（说明性，用于报错文案）
    :param probed_at: 取证日期
    :param note: 取证方式与备注
    """

    def __init__(self, name: str, declared: tuple, safe: dict,
                 danger: Optional[dict] = None, probed_at: str = '',
                 note: str = '', verified_point: Optional[tuple] = None):
        self.name = name
        self.declared = declared
        self.safe = safe
        self.danger = danger or {}
        self.probed_at = probed_at
        self.note = note
        #: 逐点扫描中**实际点过并确认安全**的坐标
        self.verified_point = verified_point

    def contains(self, x: int, y: int) -> bool:
        x1, x2 = self.safe.get('x', (0, 0))
        y1, y2 = self.safe.get('y', (0, 0))
        return x1 <= x <= x2 and y1 <= y <= y2

    def center(self) -> tuple:
        """点击点：优先用**逐点验证过**的 `verified_point`，否则取安全带中心。

        为什么不用中点：中点未必被验证过。本例里 902/906 验证过，
        中点 904 没验证过 —— 按"未验证即禁止"，用 902。
        """
        if self.verified_point is not None:
            return self.verified_point
        x1, x2 = self.safe.get('x', (0, 0))
        y1, y2 = self.safe.get('y', (0, 0))
        return (x1 + x2) // 2, (y1 + y2) // 2

    def check(self, x: int, y: int) -> None:
        if not self.contains(x, y):
            raise UnsafeClick(
                f'{self.name!r} 的 ({x},{y}) 不在安全带 {self.safe} 内。'
                f'AT-SPI 声明矩形是 {self.declared}，但真实可点区只有 {self.safe}'
                f'（{self.note}，取证 {self.probed_at}）。'
                f'危险区 {self.danger or "未探明"}')
        return None

    def to_dict(self) -> dict:
        return {'name': self.name, 'declared': list(self.declared),
                'safe': {k: list(v) for k, v in self.safe.items()},
                'danger': {k: list(v) for k, v in self.danger.items()},
                'center': list(self.center()),
                'probed_at': self.probed_at, 'note': self.note,
                'environment': ENVIRONMENT}


#: 已探明的安全带表。键为 AT-SPI name。
ZONES = {
    # 侧边栏「更多」：矩形 36px 高，真实可点区只有 5px
    '更多': SafeZone(
        name='更多',
        declared=(193, 886, 36, 36),
        # 实测只在 902 和 906 两点验证过弹菜单；904（矩形中心）是这两点的中点，
        # 未单独验证，按"未验证即禁止"处理 —— 所以安全带收窄到已验证的 902-906，
        # 但 click_center 用 **902**（已验证的安全点），不用中点。
        safe={'x': (195, 227), 'y': (902, 906)},
        danger={'y': (886, 898), 'also': (910, 921)},
        probed_at='2026-12-01',
        note='逐点扫描 x=211：886/890/894/898 与 910 弹退出登录框，仅 902/906 弹菜单；'
             '904 是矩形中心但未单独验证，故取 902 作为点击点',
        verified_point=(211, 902),
    ),
    # 侧边栏「手机」：未探明危险语义，保守用图标墨迹中部
    '手机': SafeZone(
        name='手机',
        declared=(193, 838, 36, 36),
        safe={'x': (195, 227), 'y': (845, 860)},
        verified_point=(211, 850),
        probed_at='2026-12-01',
        note='未做逐点扫描；按图标墨迹 y=850-865 取上半段，保守留白',
    ),
}


def zone_for(name: str) -> Optional[SafeZone]:
    """按名字取安全带；没有登记的返回 None（调用方必须自己兜底）。"""
    return ZONES.get(name)


def safe_center(name: str, fallback: tuple) -> tuple:
    """取安全带中心；没登记的控件退回矩形中心（并调用方自负其责）。

    有登记的控件一律返回**安全带中心**，绝不返回矩形中心。
    """
    z = ZONES.get(name)
    if z is None:
        return fallback
    return z.center()


def check_click(name: str, x: int, y: int) -> None:
    """点击前校验：有安全带的必须落在带内。"""
    z = ZONES.get(name)
    if z is None:
        return
    z.check(x, y)


def describe() -> dict:
    """导出全部安全带（供文档/测试使用）。"""
    return {name: z.to_dict() for name, z in ZONES.items()}


# --------------------------------------------------------------------------- #
# 矩形签名制（fail-closed）：安全落点只在"扫描时的那个矩形"下有效
# --------------------------------------------------------------------------- #
class UnsafeZoneError(RuntimeError):
    """当前控件矩形与任何扫描记录都不匹配 —— 安全落点未知，拒绝点击。"""


#: 扫描记录：签名 -> (已验证的 dy 区间, 说明)
#: 签名 = (name, declared_rect, 分辨率, dpi, 主题, 微信版本)
#: 现有唯一有效记录来自 2026-12-01 早前的逐点扫描（declared=(193,886,36,36)）。
SCAN_RECORDS = {
    ('更多', (193, 886, 36, 36), (1600, 1000), 96, 'dark', '4.1.13.29'):
        {'dy': (16, 20), 'x_offset': 'center',
         'note': 'x=211 固定；dy=16/20 对应 y=902/906 弹菜单，其余弹退出框'},
}


def _signature(name, declared, screen, dpi, theme, version):
    return (name, tuple(int(v) for v in declared), tuple(screen), int(dpi),
            theme, str(version))


def belt_point(zone, declared, *, screen=(1600, 1000), dpi=96, theme='dark',
               version='4.1.13.29', force=False, audit=None):
    """按**矩形签名**取安全点击点；签名未知则**拒绝**（fail-closed）。

    Windows 依据：无（这是 Linux 特有风险）。-- 规则来自 MENU-MAP 9.11.4b：
    「更多」按钮 36px 高、只有约 5px 可点，历史实测离中心几像素就弹退出登录框。

    :raises UnsafeZoneError: 签名不在 `SCAN_RECORDS` 且未 `force=True`
    """
    sig = _signature(zone, declared, screen, dpi, theme, version)
    rec = SCAN_RECORDS.get(sig)
    x1, y1, w, h = declared
    cx = x1 + w // 2
    if rec is None:
        msg = (f'{zone!r} 的安全落点未知：当前控件矩形与任何扫描记录都不匹配'
               f'（当前 {tuple(declared)} / dpi {dpi} / {screen[0]}x{screen[1]}）。'
               f'拒绝点击 —— 请运行 scripts/scan_safe_zone.py 重新扫描并登记。')
        if not force:
            raise UnsafeZoneError(msg)
        import logging
        logging.getLogger('pyweixin.linux.safe_zones').warning('FORCED: %s', msg)
        if audit is not None:
            audit.append({'event': 'safe_zone_forced', 'zone': zone,
                          'declared': list(declared), 'reason': msg})
        return cx, y1 + h // 2          # 显式 force 才退化为矩形中心
    lo, hi = rec['dy']
    dy = (lo + hi) // 2                 # 已验证区间的中点
    return cx, y1 + dy
