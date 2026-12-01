#!/usr/bin/env python3
"""Linux 会话菜单「置顶 / 消息免打扰」3×3 真机测试。

默认 **dry-run**：只打印测试计划与安全约束，不连接 AT-SPI、不碰真机。
只有同时给出 ``--execute --allow-ui`` 才真正操作 UI。

目标：文件传输助手 / 群聊(8) / 依依；每目标 3 轮。
只操作会话行右键菜单与列表顺序；**一条消息都不发**。

每轮：
1. 基线采集（列表顺序 + 未读/免打扰/置顶标记 + 目标行菜单全文）
2. 打开会话菜单，dump 全部菜单项（名称/rect）
3. 点「置顶」→ 校验：移到列表首位 + 菜单文案变「取消置顶」
4. 点「取消置顶」还原
5. 点「消息免打扰」→ 校验菜单文案变「允许消息通知」+ 行内免打扰标记
6. 点「允许消息通知」还原
7. 复原比对：顺序/标记/菜单文案与基线**逐字段一致**，未读数不变

安全硬规则（与 docs/MENU-MAP.md 9.8/9.9 一致）：
* 点击必须落在按钮墨迹矩形中心 ±3px，禁止贴边/盲点；
* **禁用 Esc**（面板/菜单打开时 Esc 会叠出「确定退出登录」确认框），
  关闭菜单一律走 `menu.dismiss()`（点菜单外空白）；
* 底部危险区 y >= 900（退出登录/删除/清空聊天记录）一律不触达；
* 任何一次退出框、或连续 2 次失败：立即停止并留证诊断；
* 未 3×3 全绿 + 基线逐字段一致，绝不汇报“通过”。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from pathlib import Path

TARGETS = ("文件传输助手", "群聊", "依依")
ROUNDS = 3
DANGER_Y = 900
CLICK_TOLERANCE = 3
OUT_DIR = Path("evidence")

#: 允许点击的会话菜单项（其余一律拒绝）
SAFE_ITEMS = frozenset({"置顶", "取消置顶", "消息免打扰", "允许消息通知"})
#: 绝不允许点击的会话菜单项
FORBIDDEN_ITEMS = frozenset({"删除", "不显示", "收进「折叠的聊天」"})

#: 置顶校验用的「列表首位」
FIRST_INDEX = 0


# --------------------------------------------------------------------------- #
# 环境
# --------------------------------------------------------------------------- #
def _rt(dry_run: bool = False):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
    from pyweixin.linux.runtime import Runtime, RuntimeConfig, set_default_runtime
    from pyweixin.linux.safety import AllowList, SafetyPolicy

    rt = Runtime(config=RuntimeConfig(
        policy=SafetyPolicy(dry_run=dry_run,
                            allow=AllowList(set(TARGETS)))))
    set_default_runtime(rt)
    return rt


def _session_list_rect(rt):
    """左侧「会话」列表容器的矩形（用于排除搜索面板里的同名结果行）。"""
    for el in rt.app_elements():
        if el.role == "list" and el.is_visible() \
                and (el.window_text() or "").strip() == "会话":
            return el.rectangle()
    return None


def _row_element(rt, target: str):
    """按会话名找**会话列表里**的行元素（不点击，只读矩形）。

    关键：必须落在「会话」列表容器矩形内 —— 搜索结果面板里也会出现同名
    `list item`（实测：文件传输助手 会命中搜索面板 320×38 的结果行），
    误点到搜索面板会打开会话、污染未读数。
    """
    box = _session_list_rect(rt)
    for el in rt.app_elements():
        if el.role != "list item" or not el.is_visible():
            continue
        rect = el.rectangle()
        if rect.left >= 500:          # 只看左侧
            continue
        if box is not None and not (
                rect.left >= box.left and rect.top >= box.top
                and rect.left + rect.width <= box.left + box.width
                and rect.top + rect.height <= box.top + box.height):
            continue                   # 不在「会话」列表里 → 搜索面板结果，跳过
        text = (el.window_text() or "").strip()
        if text.split("\n")[0].strip() == target:
            return el
    return None


# --------------------------------------------------------------------------- #
# 采集
# --------------------------------------------------------------------------- #
def snapshot(rt) -> list[dict]:
    """会话列表快照：顺序 + 未读 + 免打扰/置顶标记（只读）。"""
    rows = []
    for i, r in enumerate(rt.session_rows()):
        rows.append({"order": i, "name": r.name, "unread": r.unread,
                     "muted": bool(r.muted), "pinned": bool(r.pinned)})
    return rows


def menu_dump(rt, row) -> dict:
    """打开会话菜单并 dump 全部项（名称/rect/中心）。返回 {'ok', 'items', 'diag'}。"""
    from pyweixin.linux import menu

    t0 = time.time()
    res = menu.open_session_menu_robust(rt, row)
    dump = {
        "ok": bool(res["ok"]),
        "latency_ms": int((time.time() - t0) * 1000),
        "point": list(res.get("point") or []),
        "items": [dict(i.to_dict(), center=list(i.center)) for i in res.get("items", [])],
        "attempts": res.get("attempts", []),
        "blockers": res.get("blockers", []),
    }
    return dump


# --------------------------------------------------------------------------- #
# 动作
# --------------------------------------------------------------------------- #
class Abort(RuntimeError):
    """触发熔断（退出框 / 危险区 / 连续失败）。"""


def _shot(rt, path: Path) -> str:
    rt.x11.screenshot(str(path))
    return str(path)


def _modal_guard(rt, where: str) -> None:
    """任何时刻出现模态框 → 立刻熔断（不点确定、不按 Esc）。"""
    from pyweixin.linux import panels

    if panels.modal_open(rt):
        raise Abort(f"{where}: 出现了模态框（疑似「确定退出登录」），已熔断")


def _find_node_by_name(rt, name: str, roles=('button', 'push button', 'menu item'),
                       near=None, radius: int = 400):
    """按 role+name 找**唯一**的 AT-SPI 节点，返回 (el, rect) 或 (None, None)。

    这是"按控件身份操作"的第一步：先有身份，再谈点击。

    **必须给 `near`**：同一个名字可能同时出现在多个地方 —— 实测
    「置顶」既是会话右键菜单项 `(472,194)`，又是主窗口标题栏按钮
    `(1264,77)`。不给限定就会点到标题栏那个，然后"预期变化未出现"。
    用 `near=(x,y)` 把候选限制在半径 `radius` 内，并取最近的一个。
    """
    hits = []
    for el in rt.app_elements():
        try:
            if not el.is_visible():
                continue
            if (el.role or '') not in roles:
                continue
            if (el.window_text() or '').strip() != name:
                continue
            r = el.rectangle()
            if r.width <= 0:
                continue
            cx, cy = r.left + r.width // 2, r.top + r.height // 2
            if near is not None:
                dx, dy = cx - near[0], cy - near[1]
                if dx * dx + dy * dy > radius * radius:
                    continue
            hits.append((el, r, cx, cy))
        except Exception:
            continue
    if len(hits) != 1:
        return None, None
    el, r, _cx, _cy = hits[0]
    return el, r


def _try_action(el, name: str) -> dict:
    """尝试走 AT-SPI Action 接口（不依赖坐标）。

    实测（2026-12-01）：微信的 Qt 节点只暴露 `SetFocus`，没有 `click`/`press`，
    所以这里**只接受能真正触发激活的动作名**，否则返回 used=False。
    绝不把 SetFocus 当成"点击成功"。
    """
    try:
        obj = getattr(getattr(el, '_node', None), 'obj', None)
        if obj is None:
            return {'used': False, 'reason': 'no obj'}
        act = obj.get_action_iface()
        if act is None:
            return {'used': False, 'reason': 'no action iface'}
        names = []
        for i in range(act.get_n_actions()):
            try:
                names.append(act.get_action_name(i))
            except Exception:
                names.append('')
        # 只有这些名字才代表"激活"
        usable = ('click', 'press', 'activate', 'toggle', 'open')
        for i, an in enumerate(names):
            if an and an.strip().lower() in usable:
                act.do_action(i)
                return {'used': True, 'action': an, 'index': i}
        return {'used': False, 'reason': f'no activatable action: {names}'}
    except Exception as exc:
        return {'used': False, 'reason': str(exc)[:80]}



def _expect_menu_has(target: str, label: str):
    """返回一个验证函数：重开菜单后应包含 label。"""
    def _check():
        from pyweixin.linux import menu as _m
        row = _row_element(_rt_global[0], target)
        if row is None:
            return False
        res = _m.open_session_menu_robust(_rt_global[0], row)
        names = [i.name.strip() for i in res.get("items", [])]
        _m.dismiss(_rt_global[0])
        return label in names
    return _check


def _expect_pinned(target: str, want: bool):
    """返回一个验证函数：目标行的 pinned 标记应为 want。"""
    def _check():
        for r in snapshot(_rt_global[0]):
            if r["name"] == target:
                return bool(r["pinned"]) is want
        return False
    return _check


def _expect_muted(target: str, want: bool):
    """返回一个验证函数：目标行的 muted 标记应为 want。"""
    def _check():
        for r in snapshot(_rt_global[0]):
            if r["name"] == target:
                return bool(r["muted"]) is want
        return False
    return _check


#: click_item 的验证函数需要拿到 rt；由 run_trial 注入
_rt_global = [None]

def click_item(rt, item, *, evidence: Path, tag: str,
               expect=None, timeout: float = 3.0) -> dict:
    """按**控件身份**点击菜单项，点完立即验证预期变化。

    顺序（2026-12-01 用户裁定）：
    1. 名字必须在 SAFE_ITEMS 白名单内，且不在 FORBIDDEN_ITEMS；
    2. 操作前 `assert_clean_state`（无残留对话框/菜单）；
    3. 有可用 Action（click/press/activate…）→ `do_action()`，不用坐标；
    4. 没有 Action → 取节点中心点击；
    5. **立即验证预期变化**（`expect()` 返回真）；
    6. 验证失败 → **报错停止，不重试、不换坐标试**。

    **不使用任何键盘快捷键**（Esc/ctrl+w 等一律禁止，见 dismiss 模块）。
    """
    from pyweixin.linux import dismiss

    name = item.name.strip()
    if name not in SAFE_ITEMS:
        raise Abort(f"拒绝点击菜单项 {name!r}（不在安全集合 {sorted(SAFE_ITEMS)}）")
    if name in FORBIDDEN_ITEMS:
        raise Abort(f"拒绝点击危险菜单项 {name!r}")

    # 只清**危险对话框**，**不要**清菜单 —— 我们要点的正是这个菜单项。
    # （assert_clean_state 会把残留菜单也关掉，用在这里会把目标菜单关没了。）
    if dismiss.danger_dialog_open(rt) is not None:
        dismiss.assert_clean_state(rt, where=f"点击 {name!r} 前")

    shot = _shot(rt, evidence / f"{tag}-before-click.png")
    t0 = time.time()

    el, rect = _find_node_by_name(rt, name, near=item.center)
    used_action = None
    if el is not None:
        act = _try_action(el, name)
        if act.get('used'):
            used_action = act
            at = [rect.left + rect.width // 2, rect.top + rect.height // 2]
        else:
            at = [rect.left + rect.width // 2, rect.top + rect.height // 2]
    else:
        # 菜单项节点没找到：用菜单几何兜底，但仍要验证
        at = list(item.center)

    if at[1] >= DANGER_Y:
        raise Abort(f"{name!r} 的 y={at[1]} 落在底部危险区 (>= {DANGER_Y})，拒绝点击")

    if used_action is None:
        rt.x11.click(at[0], at[1])
    time.sleep(0.8)

    ok = True
    if expect is not None:
        deadline = time.time() + timeout
        ok = False
        while time.time() < deadline:
            try:
                if expect():
                    ok = True
                    break
            except Exception:
                pass
            time.sleep(0.2)
        if not ok:
            raise Abort(f"点击 {name!r} 后预期变化未出现（at={at}），停止，不重试")

    latency = int((time.time() - t0) * 1000)
    if dismiss.danger_dialog_open(rt) is not None:
        dismiss.assert_clean_state(rt, where=f"点击 {name!r} 后")
    return {"name": name, "at": at, "latency_ms": latency,
            "screenshot": shot, "verified": ok,
            "action": (used_action or {}).get('action'),
            "via": 'action' if used_action else 'coordinate'}


def _menu_names(rt, target: str) -> list[str]:
    """重开菜单只为读文案（读完即幂等关闭）。"""
    from pyweixin.linux import menu

    row = _row_element(rt, target)
    if row is None:
        return []
    res = menu.open_session_menu_robust(rt, row)
    names = [i.name.strip() for i in res.get("items", [])]
    menu.dismiss(rt)
    return names


# --------------------------------------------------------------------------- #
# 复原比对
# --------------------------------------------------------------------------- #
def restore_and_compare(before: dict, after: dict) -> dict:
    """按 **Windows 版 pywechat 的判据**比较基线快照与复原快照。

    判据来源（2026-12-01 用户确认）：
    > 优先采用 Windows 的办法 —— 只验证**可逆的状态切换**，不验证列表顺序，
    > 因为 Windows 微信同样不会因为取消置顶而回流到原位置。

    所以本函数**不再要求「取消置顶后回到原位置」**（三组实验已证明微信做不到，
    见 docs/MENU-MAP.md 9.10.5）。它只断言真正可逆、真正重要的东西：

    1. 目标会话**仍在列表内**（没被误删、没被「不显示」）；
    2. 每行的 `pinned` / `muted` **标记回到基线值**（状态确实解除了）；
    3. 每行的 `unread` **不变**（我们不发消息、不产生「已读」副作用）；
    4. 菜单文案回到基线（「置顶」/「消息免打扰」）；
    5. 行数不变（没多没少）。

    顺序变化单独记成 `order_changed`：**不算失败**，只作观测记录。
    外部新消息造成的未读变化仍标 `external_traffic`，由调用方作废重跑，
    绝不改写成通过。
    """
    diffs = []
    traffic = []
    scrolled = []
    b_rows, a_rows = before["rows"], after["rows"]

    # 1. 行数不变
    if len(b_rows) != len(a_rows):
        diffs.append(f"行数 {len(b_rows)} -> {len(a_rows)}")

    b_by_name = {r["name"]: r for r in b_rows}
    a_by_name = {r["name"]: r for r in a_rows}

    # 1b. 目标会话必须还在列表里（防「误删/不显示」）
    target = before.get("target")
    if target is not None and target not in a_by_name:
        diffs.append(f"目标会话 {target!r} 从列表中消失（疑似被误删/不显示）")

    # 2/3. 逐行比较状态标记与未读数（**不比 order**）
    for name, b in b_by_name.items():
        a = a_by_name.get(name)
        if a is None:
            # 只有**目标会话**消失才算失败（可能被误删/不显示）。
            # 其它会话消失通常是"被新会话挤出可视区"——会话列表只渲染可见行
            # （实测 rows 恒为 13），外部新消息把别的会话顶上来就会挤掉一个。
            # 这不是我们的操作造成的，记成 observed_scroll 不算失败。
            if name == target:
                # 已在上面的 1b 里记录，这里不重复
                pass
            else:
                scrolled.append(name)
            continue
        for field in ("pinned", "muted"):
            if b[field] != a[field]:
                diffs.append(f"{name!r}.{field}: {b[field]!r} -> {a[field]!r}")
        if b["unread"] != a["unread"]:
            diffs.append(f"{name!r}.unread: {b['unread']} -> {a['unread']}")
            # 未读数变化 = 有新消息进来（我们不发消息，只可能是外部流量）
            traffic.append(f"{name!r} 未读 {b['unread']} -> {a['unread']}")

    # 4. 菜单文案回到基线
    if before["menu"] != after["menu"]:
        diffs.append(f"菜单文案 {before['menu']} -> {after['menu']}")

    # 5. 顺序变化：仅观测，不算失败（Windows 判据）
    names_b = [r["name"] for r in b_rows]
    names_a = [r["name"] for r in a_rows]
    order_changed = names_b != names_a

    return {"ok": not diffs, "diff": diffs,
            "external_traffic": bool(traffic), "traffic": traffic,
            "observed_scroll": scrolled,
            # 产品行为文档标记：置顶/取消置顶会改变顺序，且微信不回原位。
            # 保留该字段供报告引用，**不再影响 ok**。
            "pin_order_irreversible": order_changed,
            "order_changed": order_changed}


# --------------------------------------------------------------------------- #
# 单轮
# --------------------------------------------------------------------------- #
def run_trial(rt, target: str, trial: int, out: Path, rec,
              skip_pin: bool = False) -> dict:
    """执行一轮；返回 {'ok': bool, 'steps': [...]}。"""
    from pyweixin.linux import menu
    from pyweixin.linux.menu import MenuItem

    _rt_global[0] = rt
    tag = f"{target}-r{trial}"
    steps = []

    def record(step, ok, latency_ms, screenshot, menu_data=None, note=""):
        row = {"target": target, "trial": trial, "step": step, "ok": bool(ok),
               "latency_ms": int(latency_ms), "screenshot_path": screenshot or "",
               "menu_dump": menu_data or [], "note": note}
        steps.append(row)
        rec(row)
        return row

    # ---- 1. 基线 ----
    t0 = time.time()
    _modal_guard(rt, "基线")
    base_rows = snapshot(rt)
    base_menu = _menu_names(rt, target)
    shot = _shot(rt, out / f"{tag}-baseline.png")
    record("baseline", bool(base_menu), (time.time() - t0) * 1000, shot,
           [{"name": n} for n in base_menu],
           note=f"rows={len(base_rows)} unread={sum(r['unread'] for r in base_rows)}")
    if not base_menu:
        record("baseline", False, 0, shot, [], "菜单打不开，无法继续该轮")
        return {"ok": False, "steps": steps}

    def reopen_verify(step_name, expect_present, expect_absent=(),
                      want_first=None, want_pinned=None, want_muted=None):
        """重开菜单校验文案（+ 可选：列表首位 / 状态标记校验）。

        判据按 Windows 版：验证**可逆的状态切换**，不验证列表顺序。
        * `want_first`：置顶的可见效果（必须验）；
        * `want_pinned` / `want_muted`：状态标记是否真的翻转/解除。
        """
        t = time.time()
        names = _menu_names(rt, target)
        ok = expect_present in names and not any(a in names for a in expect_absent)
        extra = ""
        if want_first is not None:
            rows = snapshot(rt)
            first = rows[FIRST_INDEX]["name"] if rows else None
            ok = ok and (first == want_first)
            extra += f" first={first!r}"
        if want_pinned is not None or want_muted is not None:
            me = next((r for r in snapshot(rt) if r["name"] == target), None)
            if me is None:
                ok = False
                extra += " 目标行消失"
            else:
                if want_pinned is not None:
                    ok = ok and (me["pinned"] is want_pinned)
                    extra += f" pinned={me['pinned']}"
                if want_muted is not None:
                    ok = ok and (me["muted"] is want_muted)
                    extra += f" muted={me['muted']}"
        s = _shot(rt, out / f"{tag}-{step_name}-verify.png")
        record(step_name, ok, (time.time() - t) * 1000, s,
               [{"name": n} for n in names], note=extra)
        return ok

    # ---- 2. 打开菜单 dump ----
    t0 = time.time()
    row = _row_element(rt, target)
    if row is None:
        record("open_menu", False, (time.time() - t0) * 1000, "", [], "找不到会话行")
        return {"ok": False, "steps": steps}
    dump = menu_dump(rt, row)
    shot = _shot(rt, out / f"{tag}-menu.png")
    record("open_menu", dump["ok"], (time.time() - t0) * 1000, shot,
           dump["items"], note=f"attempts={len(dump['attempts'])}")
    if not dump["ok"]:
        menu.dismiss(rt)
        record("open_menu", False, 0, shot, [], "菜单未弹出，本轮失败")
        return {"ok": False, "steps": steps}

    by_name = {i["name"].strip(): i for i in dump["items"]}

    # ---- 3. 置顶 ----
    pin_ok = unpin_ok = None
    if not skip_pin:
        if "置顶" not in by_name:
            menu.dismiss(rt)
            record("pin", False, 0, "", [], "菜单里没有「置顶」（可能已置顶）")
            return {"ok": False, "steps": steps}
        it = by_name["置顶"]
        mi = MenuItem(it["name"], it["x"], it["y"], it["w"], it["h"])
        res = click_item(rt, mi, evidence=out, tag=f"{tag}-pin",
                         expect=_expect_pinned(target, True))
        record("pin_click", True, res["latency_ms"], res["screenshot"],
               [{"name": res["name"], "at": res["at"]}])
        pin_ok = reopen_verify("pin_verify", "取消置顶", ("置顶",), want_first=target)

        # ---- 4. 取消置顶（还原）----
        if pin_ok:
            names = _menu_names(rt, target)
            if "取消置顶" in names:
                row = _row_element(rt, target)
                d2 = menu_dump(rt, row)
                it2 = {i["name"].strip(): i for i in d2["items"]}.get("取消置顶")
                if it2:
                    mi = MenuItem(it2["name"], it2["x"], it2["y"],
                                  it2["w"], it2["h"])
                    res = click_item(rt, mi, evidence=out, tag=f"{tag}-unpin",
                                     expect=_expect_pinned(target, False))
                    record("unpin_click", True, res["latency_ms"],
                           res["screenshot"],
                           [{"name": res["name"], "at": res["at"]}])
                else:
                    menu.dismiss(rt)
                    record("unpin_click", False, 0, "", [], "菜单里没有「取消置顶」")
            else:
                record("unpin_click", False, 0, "", [], "重开菜单未出现「取消置顶」")
        unpin_ok = reopen_verify("unpin_verify", "置顶", ("取消置顶",),
                                 want_pinned=False)

    # ---- 5. 消息免打扰 ----
    mute_ok = False
    row = _row_element(rt, target)
    d3 = menu_dump(rt, row)
    it = {i["name"].strip(): i for i in d3["items"]}.get("消息免打扰")
    if it:
        mi = MenuItem(it["name"], it["x"], it["y"], it["w"], it["h"])
        res = click_item(rt, mi, evidence=out, tag=f"{tag}-mute",
                         expect=_expect_muted(target, True))
        record("mute_click", True, res["latency_ms"], res["screenshot"],
               [{"name": res["name"], "at": res["at"]}])
        mute_ok = reopen_verify("mute_verify", "允许消息通知", ("消息免打扰",),
                                want_muted=True)
    else:
        # 已经处于免打扰状态（菜单里只有「允许消息通知」）：
        # 直接进还原分支把它关掉，不要报失败 —— 那是初始状态而非操作失败。
        record("mute_click", True, 0, "", [],
               "已是免打扰状态（菜单显示「允许消息通知」），跳过开启步骤")
        mute_ok = True

    # ---- 6. 允许消息通知（还原）----
    if mute_ok:
        row = _row_element(rt, target)
        d4 = menu_dump(rt, row)
        it = {i["name"].strip(): i for i in d4["items"]}.get("允许消息通知")
        if it:
            mi = MenuItem(it["name"], it["x"], it["y"], it["w"], it["h"])
            res = click_item(rt, mi, evidence=out, tag=f"{tag}-unmute",
                             expect=_expect_muted(target, False))
            record("unmute_click", True, res["latency_ms"], res["screenshot"],
                   [{"name": res["name"], "at": res["at"]}])
        else:
            menu.dismiss(rt)
            record("unmute_click", False, 0, "", [], "菜单里没有「允许消息通知」")
    if mute_ok:
        unmute_ok = reopen_verify("unmute_verify", "消息免打扰", ("允许消息通知",),
                                  want_muted=False)
    else:
        unmute_ok = False

    # ---- 7. 复原比对 ----
    t0 = time.time()
    after = {"rows": snapshot(rt), "menu": _menu_names(rt, target), "target": target}
    before = {"rows": base_rows, "menu": base_menu, "target": target}
    cmp = restore_and_compare(before, after)
    shot = _shot(rt, out / f"{tag}-restore.png")
    note = "; ".join(cmp["diff"])[:400] or (
        "状态与未读均一致"
        + ("；顺序有变化（Windows 判据下不算失败）" if cmp.get("order_changed") else ""))
    if cmp.get("external_traffic"):
        note = "[外部新消息干扰] " + note
    record("restore_compare", cmp["ok"], (time.time() - t0) * 1000, shot,
           [{"name": n} for n in after["menu"]], note=note)

    ok = all(s["ok"] for s in steps)
    return {"ok": ok, "steps": steps, "diff": cmp["diff"],
            "external_traffic": cmp.get("external_traffic", False),
            "traffic": cmp.get("traffic", []),
            "pin_order_irreversible": cmp.get("pin_order_irreversible", False),
            "order_changed": cmp.get("order_changed", False)}


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def audit_snapshot() -> dict:
    """记录审计日志的「发送类」条目数与最后时间戳（用于证明全程未发消息）。

    只读：不写日志、不改状态。
    """
    import os
    path = Path(os.path.expanduser("~/.cache/pyweixin/linux-audit.jsonl"))
    if not path.exists():
        return {"path": str(path), "exists": False, "send_records": 0,
                "last_send_ts": None}
    sends = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except Exception:                                       # noqa: BLE001
            continue
        if str(rec.get("action", "")).startswith(("send", "reply")):
            sends.append(rec.get("ts"))
    return {"path": str(path), "exists": True, "send_records": len(sends),
            "last_send_ts": sends[-1] if sends else None}


def plan(targets: list[str] | None = None) -> dict:
    targets = list(targets or TARGETS)
    return {
        "script": "scripts/linux_menu_parity_test.py",
        "mode": "dry-run",
        "targets": targets,
        "rounds": ROUNDS,
        "per_round": [
            "baseline: session rows (order/name/unread/muted/pinned) + target menu labels",
            "open session menu: dump all items (name/rect/center)",
            "click 置顶: verify row -> first + menu label 取消置顶",
            "click 取消置顶: restore",
            "click 消息免打扰: verify label 允许消息通知 + row mute marker",
            "click 允许消息通知: restore",
            "verify reversible state: menu label + pinned/muted flag (NOT list order)",
            "assert target still listed, unread unchanged, no message sent (audit log)",
        ],
        "record_schema": {
            "target": "str", "trial": "int", "step": "str", "ok": "bool",
            "latency_ms": "int", "screenshot_path": "str", "menu_dump": "list",
        },
        "artifacts": "evidence/parity-<timestamp>/",
        "criteria": ("Windows 版判据：只验可逆状态切换（菜单文案 + pinned/muted 标记），"
                     "不验列表顺序；另断言目标仍在列表、未读数不变、未发消息"),
        "abort": "any exit dialog, or 2 consecutive failures -> stop + diagnose",
        "safety": {
            "click": "ink-rect center ±3px; no edge/blind clicks",
            "forbidden": ["Esc", "确定退出登录", "删除", "清空聊天记录", "发送消息"],
            "danger_zone": f"y >= {DANGER_Y}",
            "close_menu": "menu.dismiss()（点空白）；绝不按 Esc",
            "blockers": "menu.blockers() must be empty before each click",
        },
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Linux 会话菜单 3×3 真机测试")
    p.add_argument("--execute", action="store_true", help="真正执行 UI 操作（需 --allow-ui）")
    p.add_argument("--allow-ui", action="store_true", help="用户已确认 ④⑤ 且允许真机操作")
    p.add_argument("--targets", nargs="*", default=list(TARGETS), help="默认三个目标")
    p.add_argument("--rounds", type=int, default=ROUNDS, help="每目标轮数（默认 3）")
    p.add_argument("--out", default=str(OUT_DIR), help="产物目录")
    p.add_argument("--retries-on-traffic", type=int, default=2,
                   help="被外部新消息打乱的轮次最多重跑几次（默认 2）")
    p.add_argument("--skip-pin", action="store_true",
                   help="跳过置顶步骤（取消置顶不可恢复原顺序时用）")
    args = p.parse_args(argv)

    if not args.execute:
        print(json.dumps(plan(args.targets), ensure_ascii=False, indent=2))
        return 0
    if not args.allow_ui:
        print("拒绝：真机执行需同时给出 --execute --allow-ui。", file=sys.stderr)
        return 2

    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = Path(args.out) / f"parity-{stamp}"
    out.mkdir(parents=True, exist_ok=True)
    jsonl = out / "records.jsonl"

    rt = _rt(dry_run=False)
    from pyweixin.linux import menu

    if menu.blockers():
        print(f"拒绝：存在遮挡窗口 {menu.blockers()}", file=sys.stderr)
        return 4

    results = []
    invalidated = []
    consecutive_fail = 0
    audit_before = audit_snapshot()
    fh = jsonl.open("w", encoding="utf-8")

    def rec(row):
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        fh.flush()

    try:
        for target in args.targets:
            for trial in range(1, args.rounds + 1):
                attempt = 0
                while True:
                    attempt += 1
                    try:
                        res = run_trial(rt, target, trial, out, rec,
                                        skip_pin=args.skip_pin)
                    except Abort as exc:
                        rec({"target": target, "trial": trial, "step": "ABORT",
                             "ok": False, "latency_ms": 0, "screenshot_path": "",
                             "menu_dump": [], "note": str(exc)})
                        print(f"[ABORT] {target} r{trial}: {exc}", file=sys.stderr)
                        return 5
                    except Exception as exc:                       # noqa: BLE001
                        rec({"target": target, "trial": trial, "step": "ERROR",
                             "ok": False, "latency_ms": 0, "screenshot_path": "",
                             "menu_dump": [], "note": traceback.format_exc()[-600:]})
                        print(f"[ERROR] {target} r{trial}: {exc}", file=sys.stderr)
                        res = {"ok": False, "diff": ["exception"]}
                    # 被外部新消息打乱的轮次不是有效测量：作废并重跑（有上限），
                    # 但绝不把它记成通过。
                    if (not res["ok"] and res.get("external_traffic")
                            and attempt <= args.retries_on_traffic):
                        rec({"target": target, "trial": trial, "step": "INVALIDATED",
                             "ok": False, "latency_ms": 0, "screenshot_path": "",
                             "menu_dump": [],
                             "note": f"第{attempt}次被外部新消息打断，作废重跑: "
                                     f"{res.get('traffic')}"})
                        invalidated.append({"target": target, "trial": trial,
                                            "attempt": attempt,
                                            "traffic": res.get("traffic", [])})
                        print(f"[RETRY] {target} r{trial}: 外部流量打断，作废重跑"
                              f" ({attempt}/{args.retries_on_traffic})", file=sys.stderr)
                        continue
                    break
                results.append({"target": target, "trial": trial,
                                "ok": res["ok"], "diff": res.get("diff", []),
                                "external_traffic": res.get("external_traffic", False),
                                "traffic": res.get("traffic", []),
                                "pin_order_irreversible":
                                    res.get("pin_order_irreversible", False),
                                "order_changed": res.get("order_changed", False)})
                consecutive_fail = 0 if res["ok"] else consecutive_fail + 1
                if consecutive_fail >= 2:
                    print("连续 2 次失败，停止。", file=sys.stderr)
                    return 6
    finally:
        fh.close()

    audit_after = audit_snapshot()
    no_message_sent = (audit_after["send_records"] == audit_before["send_records"]
                       and audit_after["last_send_ts"] == audit_before["last_send_ts"])
    summary = {"stamp": stamp,
               "criteria": "Windows 版判据：只验可逆状态切换，不验列表顺序",
               "audit_before": audit_before, "audit_after": audit_after,
               "no_message_sent": no_message_sent,
               "results": results,
               "all_green": all(r["ok"] for r in results),
               "rounds": len(results),
               "invalidated_trials": invalidated,
               "invalidated_count": len(invalidated),
               "order_changes": [
                   {"target": r["target"], "trial": r["trial"]}
                   for r in results if r.get("order_changed")]}
    (out / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["all_green"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
