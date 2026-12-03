'''
pyweixin.linux.settings
=======================
微信「设置」面板的只读探测 + 受控修改。

**为什么能做**（2026-12-01 实测，见 docs/MENU-MAP.md 9.7）：

微信 4.x 的设置面板**不是自绘**，AT-SPI 里有完整节点：

* `frame '设置'` @(479,219,640,560)，左侧 6 个分类按钮
  （账号与存储 / 通用 / 快捷键 / 通知 / 插件 / 关于微信）全部带名称；
* 「通用」页：
  - `combo box` @(994,312,86,25) 「外观」，点开后 3 个 `menu item`：
    「跟随系统」「浅色模式」「深色模式」；
  - `slider` @(883,362,197,24) 「字体大小」，value 0–80（当前 10），
    action `Increase`/`Decrease`；
  - `combo box` @(994,429,86,25) 「语言」；
  - 多个 `check box`（自动翻译 / 只读打开文件 / 显示网络搜索历史 …）。

**安全边界**：本模块只点"分类导航 / 下拉项 / 开关"，**绝不点**
「退出登录」等危险项；所有点击先按节点身份定位（role + name），
不盲点坐标。
'''
from __future__ import annotations

import time
from typing import Optional

from . import menu as menu_mod

#: 设置面板左侧分类（实测文案）
SETTINGS_CATEGORIES = ('账号与存储', '通用', '快捷键', '通知', '插件', '关于微信')

#: 「外观」下拉的选项 -> Windows `change_style(style)` 的枚举值
STYLE_OPTIONS = {0: '跟随系统', 1: '浅色模式', 2: '深色模式'}

#: 「语言」下拉的选项 -> Windows `change_language(language)` 的枚举值
LANGUAGE_OPTIONS = {0: '跟随系统', 1: '简体中文', 2: 'English', 3: '繁體中文'}

#: 通知设置页的开关名。
#:
#: 实测（2026-12-01）「通知」页只有 4 个 check box，名称是：
#:   仅提醒朋友与我的互动 / 通知标记朋友圈 /
#:   语音和视频通话通知声音 / 新消息通知声音
#: 与 Windows `alert_map` 的 5 个键**不是一一对应**：
#: Windows 有 Game（游戏）而 Linux 没有；Linux 的"仅提醒朋友与我的互动"
#: 在 Windows 里对应 Interaction_only。这里做显式映射，缺的直接报错，
#: 不假装成功。
NOTIFICATION_KEYS = {
    'newMessage': '新消息通知声音',
    'Call': '语音和视频通话通知声音',
    'Moments': '通知标记朋友圈',
    'Interaction_only': '仅提醒朋友与我的互动',
    # Windows 有、Linux 设置页没有对应开关 -> 显式标为不支持
}

#: Windows 有但 Linux 设置页不存在的通知键
NOTIFICATION_UNSUPPORTED = ('Game',)


class SettingsError(RuntimeError):
    kind = 'settings_error'

    def __init__(self, message: str, kind: Optional[str] = None):
        if kind:
            self.kind = kind
        super().__init__(f'[{self.kind}] {message}')


def _walk_named(rt, roles, want_name=None, *, box=None):
    """按 role + name 找可见节点，返回 [(name, x, y, w, h)]。

    `box` 为 (x1, y1, x2, y2) 时只保留落在其中的节点（用于限定面板区域）。
    """
    out = []
    for el in rt.app_elements():
        try:
            if not el.is_visible():
                continue
            role = el.role or ''
            if roles and role not in roles:
                continue
            name = (el.window_text() or '').strip()
            if want_name is not None and name != want_name:
                continue
            r = el.rectangle()
            if r.width <= 0 or r.height <= 0:
                continue
            if box is not None:
                x1, y1, x2, y2 = box
                if not (x1 <= r.left <= x2 and y1 <= r.top <= y2):
                    continue
            out.append((name, r.left, r.top, r.width, r.height))
        except Exception:
            continue
    return out


def settings_open(rt) -> bool:
    """设置面板是否开着（按 frame 名判断）。"""
    return bool(_walk_named(rt, {'frame'}, '设置'))


def open_settings(rt, *, settle: float = 1.5, max_tries: int = 2) -> dict:
    """打开设置面板：侧边栏「更多」→「设置」。

    两步都**按节点身份**点击（`button '更多'`、`button '设置'`），
    不盲点坐标。失败重试上限 `max_tries`。
    """
    if settings_open(rt):
        return {'ok': True, 'already_open': True}
    diag = []
    for attempt in range(max(1, max_tries)):
        more = _walk_named(rt, {'button', 'push button'}, '更多')
        if not more:
            diag.append({'step': '更多', 'ok': False, 'reason': '节点不存在'})
            continue
        _name, x, y, w, h = more[0]
        # 「更多」的 AT-SPI 矩形 36px 高，但真实可点区只有约 5px，
        # 且矩形上半部分是「退出登录」语义（见 safe_zones 模块）。
        # 必须用安全带中心，不能用矩形中心。
        from . import safe_zones
        cx, cy = safe_zones.safe_center('更多', (x + w // 2, y + h // 2))
        safe_zones.check_click('更多', cx, cy)
        rt.x11.click(cx, cy)
        time.sleep(1.0)
        item = _walk_named(rt, {'button', 'push button'}, '设置',
                           box=(200, 700, 400, 960))
        if not item:
            diag.append({'step': '设置', 'ok': False, 'reason': '菜单项未出现'})
            menu_mod.dismiss(rt)
            continue
        _n, ix, iy, iw, ih = item[0]
        rt.x11.click(ix + iw // 2, iy + ih // 2)
        for _ in range(int(settle / 0.2) + 1):
            time.sleep(0.2)
            if settings_open(rt):
                return {'ok': True, 'attempts': diag, 'attempt': attempt + 1}
        diag.append({'step': 'open', 'ok': False, 'reason': 'frame 设置 未出现'})
    raise SettingsError('打不开设置面板', kind='no_panel')


def close_settings(rt, *, settle: float = 1.0) -> bool:
    """关闭设置面板：点面板右上角 `button '关闭'`（不按 Esc）。"""
    if not settings_open(rt):
        return True
    close = _walk_named(rt, {'button', 'push button'}, '关闭',
                        box=(1000, 200, 1140, 280))
    if not close:
        raise SettingsError('找不到设置面板的关闭按钮', kind='no_close')
    _n, x, y, w, h = close[0]
    rt.x11.click(x + w // 2, y + h // 2)
    for _ in range(int(settle / 0.2) + 1):
        time.sleep(0.2)
        if not settings_open(rt):
            return True
    return False


def categories(rt) -> list[str]:
    """左侧分类名列表（按 y 排序）。"""
    hits = _walk_named(rt, {'button', 'push button'},
                       box=(470, 250, 650, 520))
    hits = [h for h in hits if h[0] in SETTINGS_CATEGORIES]
    hits.sort(key=lambda h: h[2])
    return [h[0] for h in hits]


def open_category(rt, name: str, *, settle: float = 1.2) -> bool:
    """点开某个分类页。"""
    if name not in SETTINGS_CATEGORIES:
        raise SettingsError(f'未知设置分类 {name!r}', kind='bad_category')
    hit = _walk_named(rt, {'button', 'push button'}, name,
                      box=(470, 250, 650, 520))
    if not hit:
        raise SettingsError(f'找不到分类按钮 {name!r}', kind='no_category')
    _n, x, y, w, h = hit[0]
    rt.x11.click(x + w // 2, y + h // 2)
    time.sleep(settle)
    return True


def combo_boxes(rt) -> list[dict]:
    """当前页的下拉框（带当前显示值）。"""
    out = []
    for name, x, y, w, h in _walk_named(rt, {'combo box'}):
        # 下拉框自身名字常为空，取右侧 label 作为当前值
        value = ''
        for lname, lx, ly, lw, lh in _walk_named(rt, {'label'}):
            if abs(ly - y) <= 8 and 0 <= lx - x <= w:
                value = lname
                break
        out.append({'name': name, 'value': value,
                    'x': x, 'y': y, 'w': w, 'h': h,
                    'center': (x + w // 2, y + h // 2)})
    return out


def open_combo(rt, center, *, settle: float = 1.2) -> list[str]:
    """点开下拉框，返回选项文案列表（按 y 排序）。"""
    rt.x11.click(center[0], center[1])
    time.sleep(settle)
    opts = _walk_named(rt, {'menu item'})
    opts.sort(key=lambda o: o[2])
    return [o[0] for o in opts]


def choose_option(rt, label: str, *, settle: float = 1.2) -> bool:
    """在下拉框展开状态下点某个选项。"""
    hit = _walk_named(rt, {'menu item'}, label)
    if len(hit) != 1:
        raise SettingsError(f'下拉项 {label!r} 命中 {len(hit)} 个（需唯一）',
                            kind='ambiguous_option')
    _n, x, y, w, h = hit[0]
    rt.x11.click(x + w // 2, y + h // 2)
    time.sleep(settle)
    return True


def check_boxes(rt) -> list[dict]:
    """当前页的复选框（名称 + 选中态 + 中心）。"""
    out = []
    for name, x, y, w, h in _walk_named(rt, {'check box'}):
        state = None
        for el in rt.app_elements():
            try:
                if (el.window_text() or '').strip() != name:
                    continue
                if (el.role or '') != 'check box':
                    continue
                r = el.rectangle()
                if r.left == x and r.top == y:
                    state = _checked(el, rt)
                    break
            except Exception:
                continue
        out.append({'name': name, 'checked': state,
                    'center': (x + w // 2, y + h // 2)})
    return out


#: 开关"开启"态的主题色（实测深色主题下 (0,160,96) 微信绿）
SWITCH_ON_RGB = (0, 160, 96)
#: 判定容差：单通道差值之和
SWITCH_TOL = 60


def _checked(el, rt=None) -> Optional[bool]:
    """读 check box 的选中态。

    **实测教训（2026-12-01）**：AT-SPI 的 `Node.selected` 对微信的开关**不可靠** ——
    开关实际是绿色（开）时它仍报 `selected=False`。所以这里以**像素**为准：
    截取开关矩形，统计接近微信绿 `(0,160,96)` 的像素占比，>15% 判为开。

    退路：拿不到截图时才用 `Node.selected`（可能不准，会在返回值里体现）。
    """
    node = getattr(el, '_node', None)
    if node is not None and rt is not None:
        try:
            px = _switch_pixels(rt, node.x, node.y, node.w, node.h)
            if px is not None:
                return px
        except Exception:
            pass
    if node is not None:
        try:
            if node.selected is not None:
                return bool(node.selected)
        except Exception:
            pass
    try:
        val = el.is_selected()
        if val is not None:
            return bool(val)
    except Exception:
        pass
    return None


def _switch_pixels(rt, x: int, y: int, w: int, h: int) -> Optional[bool]:
    """截取开关区域，按微信绿占比判断开/关。"""
    try:
        img = rt.x11.capture_rgb((int(x), int(y), max(int(w), 1), max(int(h), 1)))
    except Exception:
        return None
    if not img:
        return None
    # capture_rgb 返回 (width, height, bytes)
    data = img[2] if isinstance(img, tuple) and len(img) == 3 else img
    if not isinstance(data, (bytes, bytearray)) or not data:
        return None
    total = len(data) // 3
    if total <= 0:
        return None
    on = 0
    for i in range(0, len(data) - 2, 3):
        r, g, b = data[i], data[i + 1], data[i + 2]
        if abs(r - SWITCH_ON_RGB[0]) + abs(g - SWITCH_ON_RGB[1]) \
                + abs(b - SWITCH_ON_RGB[2]) <= SWITCH_TOL:
            on += 1
    return (on / total) > 0.15


def _atspi():
    """返回 Atspi 模块；**调用前先探测总线**，否则 get_desktop 会 abort。"""
    import gi
    gi.require_version('Atspi', '2.0')
    from gi.repository import Atspi
    from ..platform.linux import atspi as _atspi_mod
    _atspi_mod.ensure_bus_env()
    Atspi.init()
    return Atspi


def toggle_check(rt, name: str, *, settle: float = 1.2) -> dict:
    """点一下某个复选框（切换）。返回切换前后的选中态。"""
    hits = _walk_named(rt, {'check box'}, name)
    if len(hits) != 1:
        raise SettingsError(f'复选框 {name!r} 命中 {len(hits)} 个（需唯一）',
                            kind='ambiguous_check')
    before = {c['name']: c['checked'] for c in check_boxes(rt)}.get(name)
    _n, x, y, w, h = hits[0]
    rt.x11.click(x + w // 2, y + h // 2)
    time.sleep(settle)
    after = {c['name']: c['checked'] for c in check_boxes(rt)}.get(name)
    return {'name': name, 'before': before, 'after': after}


def sliders(rt) -> list[dict]:
    """当前页的滑块（名称 + value 范围）。"""
    out = []
    for name, x, y, w, h in _walk_named(rt, {'slider'}):
        out.append({'name': name, 'x': x, 'y': y, 'w': w, 'h': h,
                    'center': (x + w // 2, y + h // 2)})
    return out


def dump_current_page(rt) -> dict:
    """dump 当前设置页的可读控件（只读）。"""
    return {
        'open': settings_open(rt),
        'categories': categories(rt),
        'combo_boxes': combo_boxes(rt),
        'check_boxes': check_boxes(rt),
        'sliders': sliders(rt),
    }


# --------------------------------------------------------------------------- #
# 写入操作（全部按节点身份定位）
# --------------------------------------------------------------------------- #
def _slider_node(rt):
    """取「字体大小」slider 的 AT-SPI 节点（带 value/action 接口）。"""
    Atspi = _atspi()
    desktop = Atspi.get_desktop(0)
    found = []

    def walk(node, depth=0):
        try:
            if (node.get_role_name() or '') == 'slider':
                ext = node.get_extents(Atspi.CoordType.SCREEN)
                if ext.width > 0:
                    found.append(node)
        except Exception:
            return
        if depth > 30:
            return
        try:
            n = node.get_child_count()
        except Exception:
            return
        for i in range(n):
            ch = node.get_child_at_index(i)
            if ch is not None:
                walk(ch, depth + 1)

    walk(desktop)
    if not found:
        raise SettingsError('设置页里找不到 slider', kind='no_slider')
    return found[0]


def slider_value(rt) -> Optional[float]:
    """读 slider 当前值。"""
    try:
        v = _slider_node(rt).get_value_iface()
        return v.get_current_value() if v else None
    except Exception:
        return None


def set_fontsize(rt, target: int, *, max_steps: int = 40,
                 settle: float = 0.35) -> dict:
    """把字体大小调到 `target`（1–9，2 为标准）。

    实现：slider 的 value 范围是 0–80，步长 10（实测 min 0 / max 80 /
    当前 10 对应"标准"）。所以 `value = (target - 1) * 10`。
    用 action `Increase`/`Decrease` 步进，避免拖拽（拖拽落点不可控）。
    """
    if not 1 <= int(target) <= 9:
        raise SettingsError(f'字体大小只能是 1-9，收到 {target!r}', kind='bad_arg')
    want = (int(target) - 1) * 10
    node = _slider_node(rt)
    value_iface = node.get_value_iface()
    action_iface = node.get_action_iface()
    if value_iface is None or action_iface is None:
        raise SettingsError('slider 缺少 value/action 接口', kind='no_iface')

    before = value_iface.get_current_value()
    steps = 0
    while abs(value_iface.get_current_value() - want) > 0.5 and steps < max_steps:
        cur = value_iface.get_current_value()
        idx = 0 if cur < want else 1          # 0=Increase, 1=Decrease
        action_iface.do_action(idx)
        steps += 1
        time.sleep(settle)
    after = value_iface.get_current_value()
    return {'target': int(target), 'want_value': want, 'before': before,
            'after': after, 'steps': steps, 'ok': abs(after - want) <= 0.5}


def set_auto_download(rt, size: int, state: bool, *, settle: float = 1.0) -> dict:
    """自动下载大小：设「自动下载小于 [N] MB的文件」的数字输入框。

    2026-12-03 真机更正：该设置在**「账号与存储」**页（旧结论找错页，误称
    "无数字输入框"）；输入框是 `text ''`（无可读名，值由旁路 label 显示），
    点击 -> Ctrl+A -> 输入 -> Return 设置；设置后读同排 label 校验。
    `state`：同排若有无名开关则切换，找不到如实报告 toggle=None。
    """
    if not 1 <= int(size) <= 1024:
        raise SettingsError(f'size 只能是 1-1024，收到 {size!r}', kind='bad_arg')
    els = rt.app_elements()
    # 自动下载行：以 label '自动下载小于' 定位行带
    row_y = None
    for e in els:
        if e.is_visible() and (e.window_text() or '').strip() == '自动下载小于':
            row_y = e.rectangle().top
            break
    if row_y is None:
        raise SettingsError('设置页找不到「自动下载小于」行（页面/版本差异）',
                            kind='not_found')
    # 数字输入框：text 角色、同行带、窄
    field = None
    for e in els:
        if not e.is_visible():
            continue
        if (getattr(e, 'role', '') or '').lower() not in ('text', 'entry'):
            continue
        rr = e.rectangle()
        if abs(rr.top - row_y) < 25 and 20 <= rr.width <= 80:
            field = e
            break
    if field is None:
        raise SettingsError('「自动下载小于」行没有数字输入框', kind='not_found')
    rr = field.rectangle()
    rt.x11.click(rr.left + rr.width // 2, rr.top + rr.height // 2)
    time.sleep(0.3)
    rt.x11.key('ctrl+a')
    rt.x11.type_text(str(int(size)))
    rt.x11.key('Return')
    time.sleep(settle)
    # 校验：同排 value label 应变成新值
    after = None
    for e in rt.app_elements():
        if e.is_visible() and abs(e.rectangle().top - row_y) < 25 \
                and (e.window_text() or '').strip().isdigit():
            after = (e.window_text() or '').strip()
    # state：同排无名开关（有才动）
    toggle = None
    for e in rt.app_elements():
        if not e.is_visible():
            continue
        if (getattr(e, 'role', '') or '').lower() != 'check box':
            continue
        if (e.window_text() or '').strip():
            continue
        rr = e.rectangle()
        if abs(rr.top - row_y) < 40:
            # 无名开关不盲点（读不到语义，防误触相邻设置）
            toggle = {'ok': False, 'reason': '无名开关不盲点（无法读其语义）'}
            break
    return {'size': int(size), 'state': bool(state), 'toggle': toggle,
            'size_supported': True, 'readback': after,
            'note': 'size 经数字输入框设置并回读；state 见 toggle'}


def _has_check(rt, name: str) -> bool:
    return bool(_walk_named(rt, {'check box'}, name))


def set_check(rt, name: str, want: bool, *, settle: float = 1.0,
              max_tries: int = 2) -> dict:
    """把某个复选框设成 `want` 状态（已是该状态则不动）。"""
    hits = _walk_named(rt, {'check box'}, name)
    if len(hits) != 1:
        raise SettingsError(f'复选框 {name!r} 命中 {len(hits)} 个（需唯一）',
                            kind='ambiguous_check')
    cur = {c['name']: c['checked'] for c in check_boxes(rt)}.get(name)
    if cur is None:
        raise SettingsError(f'读不到复选框 {name!r} 的选中态', kind='no_state')
    if cur == want:
        return {'name': name, 'before': cur, 'after': cur, 'changed': False}
    for _ in range(max(1, max_tries)):
        _n, x, y, w, h = _walk_named(rt, {'check box'}, name)[0]
        rt.x11.click(x + w // 2, y + h // 2)
        time.sleep(settle)
        after = {c['name']: c['checked'] for c in check_boxes(rt)}.get(name)
        if after == want:
            return {'name': name, 'before': cur, 'after': after, 'changed': True}
    return {'name': name, 'before': cur, 'after': after, 'changed': False,
            'ok': False}
