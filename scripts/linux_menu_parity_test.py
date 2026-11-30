#!/usr/bin/env python3
"""Linux 会话菜单「置顶 / 消息免打扰」3×3 真机测试骨架。

默认 **dry-run**：只打印测试计划与安全约束，不连接 AT-SPI、不碰真机。
只有同时给出 ``--execute --allow-ui`` 且用户已确认 ④（群聊(8) 是否存在）
与 ⑤（依依账号仅列表/菜单级操作）后，才允许接线执行。

目标：文件传输助手 / 群聊(8) / 依依；每目标 3 轮。
只操作会话行右键菜单与列表顺序；**一条消息都不发**。

安全硬规则（与 docs/MENU-MAP.md 9.8/9.9 一致）：
* 点击必须落在按钮墨迹矩形中心 ±3px，禁止贴边/盲点；
* 禁用 Esc 关面板（会叠出「确定退出登录」确认框）；
* 底部危险区 y >= 900（退出登录/删除/清空聊天记录）一律不触达；
* 任何一次退出框、或连续 2 次失败：立即停止并留证诊断；
* 未 3×3 全绿 + 基线逐字段一致，绝不汇报“通过”。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TARGETS = ("文件传输助手", "群聊(8)", "依依")
ROUNDS = 3
DANGER_Y = 900
CLICK_TOLERANCE = 3
OUT_DIR = Path("evidence")


def plan(targets: list[str] | None = None) -> dict:
    targets = list(targets or TARGETS)
    return {
        "script": "scripts/linux_menu_parity_test.py",
        "mode": "dry-run",
        "targets": targets,
        "rounds": ROUNDS,
        "per_round": [
            "baseline: screenshot + session rows (name/rect/order) + chat header subtree + pinned/mute markers",
            "open session menu: dump all items (name/enabled/rect)",
            "click 置顶: verify row -> first + menu label 取消置顶",
            "click 取消置顶: restore",
            "click 消息免打扰: verify label 允许消息通知 / mute marker",
            "click 允许消息通知: restore",
            "compare baseline field-by-field; any diff = FAIL",
        ],
        "record_schema": {
            "target": "str", "trial": "int", "step": "str", "ok": "bool",
            "latency_ms": "int", "screenshot": "str", "menu_dump": "list",
        },
        "artifacts": "evidence/parity-<timestamp>/",
        "criteria": "3 targets × 3 rounds all green + restore identical",
        "abort": "any exit dialog, or 2 consecutive failures -> stop + diagnose",
        "safety": {
            "click": "ink-rect center ±3px; no edge/blind clicks",
            "forbidden": ["Esc", "确定退出登录", "删除", "清空聊天记录", "发送消息"],
            "danger_zone": f"y >= {DANGER_Y}",
            "blockers": "menu.blockers() must be empty before each click",
        },
        "pending_user_confirm": ["④ 群聊(8) 是否还存在", "⑤ 依依账号仅做列表/菜单级操作"],
    }


def _todo(*_args, **_kwargs):
    raise NotImplementedError("真机分支尚未接线：确认 ④⑤ 后再实现 baseline/open_menu/click/restore")


def baseline(rt, target: str) -> dict:
    """TODO: 截全屏；dump 会话行 name/role/rect/order、聊天头子树、置顶/免打扰标记。"""
    return _todo(rt, target)


def open_menu(rt, target: str) -> dict:
    """TODO: 调 menu.open_session_menu_robust()，dump 菜单项 name/enabled/rect。"""
    return _todo(rt, target)


def click_item_center(rt, item, *, tolerance: int = CLICK_TOLERANCE) -> dict:
    """TODO: 断言目标中心与墨迹中心偏差 <= tolerance 再点；返回点击坐标与耗时。"""
    return _todo(rt, item, tolerance=tolerance)


def restore_and_compare(before: dict, after: dict) -> dict:
    """TODO: 逐字段比较；任何差异返回 {'ok': False, 'diff': ...}。"""
    return _todo(before, after)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Linux 会话菜单 3×3 真机测试骨架（默认 dry-run）")
    p.add_argument("--execute", action="store_true", help="真正执行 UI 操作（需 --allow-ui）")
    p.add_argument("--allow-ui", action="store_true", help="用户已确认 ④⑤ 且允许真机操作")
    p.add_argument("--targets", nargs="*", default=list(TARGETS), help="默认三个目标")
    p.add_argument("--out", default=str(OUT_DIR), help="产物目录")
    args = p.parse_args(argv)

    if not args.execute:
        print(json.dumps(plan(args.targets), ensure_ascii=False, indent=2))
        return 0

    if not args.allow_ui:
        print("拒绝：真机执行需同时给出 --execute --allow-ui，且 ④⑤ 已确认。", file=sys.stderr)
        return 2

    # 故意保持未接线：确认 ④⑤ 后，在这里实现 baseline/open_menu/click/restore 与 JSONL 记录。
    print("骨架：真机分支尚未接线；先确认 ④ 群聊(8) 是否存在、⑤ 依依是否只做列表/菜单级操作。",
          file=sys.stderr)
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
