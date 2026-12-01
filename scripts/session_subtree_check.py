#!/usr/bin/env python3
'''会话列表「子树快照」快速路径的现场检查（跑在真机 / Xvfb 上）。

它回答六个问题，每个都打印真实数字，并可选写成 JSON（放 `evidence/`）：

1. **耗时对比**：`session_rows()`（快路径）vs `_rescan_session_list()`（整树重扫）。
   多次取中位数。目标：快路径 < 200ms。
2. **一致性**：快路径读到的行 vs **强制整树重扫**读到的行，必须完全相同
   （这是"快但正确"的硬证据，不是靠"看起来动了"）。
3. **滚动后仍然正确**：滚动会话列表后，快路径必须能读到**新的首项**，
   并且与强制重扫一致（`is_scrollable` 修复时用过的验证法）。
4. **窗口几何变化**：小幅移动（容差内）不许回退；改尺寸后必须读到**实时行数**
   （微信只渲染可见行，13 行会变 11 行）；大幅移动必须触发 `rect_drift` 回退。
5. **失效恢复**：切到「通讯录」把会话列表控件销毁 → 快路径必须
   **回退整树重扫**（计数 +1），而不是返回过期数据；切回来结果必须是对的。
   注：**没有做整进程重启**（要重新扫码登录，见 LINUX.md §3.3 的边界说明）。
6. **计数可观测**：回退计数、原因、时间戳的落点。

用法::

    source scripts/env.sh
    python3 scripts/session_subtree_check.py --json evidence/session-subtree-check.json

全部动作都可逆且只读：滚动会滚回原位，切页会切回来，窗口位置/尺寸会还原，
不点任何危险按钮、不发任何消息。
'''
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                '..', 'src'))

from pyweixin import linux_auto as wx           # noqa: E402
from pyweixin.Errors import NotFoundError       # noqa: E402
from pyweixin.platform.linux.atspi import screen_extents  # noqa: E402


def fresh_snapshot_names(bot) -> list[str]:
    '''强制整树重扫后读会话列表（= 慢路径/权威读数）。'''
    session = bot.backend.session
    app = bot.backend.desktop().app_name()
    session.invalidate()
    snap = session.snapshot(app, force=True)
    from pyweixin.Uielements import Lists          # 单一数据源
    from pyweixin.platform.selector import translate
    sel = translate(Lists.ConversationList)
    node = snap.find_first(sel.match)
    if node is None:
        raise NotFoundError('整树重扫里没有会话列表')
    return [c.name for c in snap.children_of(node)]


def find_button(bot, name):
    session = bot.backend.session
    app = bot.backend.desktop().app_name()
    snap = session.snapshot(app, force=True)
    for n in snap.iter_nodes():
        if n.role == 'button' and (n.name or '').strip() == name and n.visible:
            return n
    return None


def click_button(bot, name) -> tuple:
    node = find_button(bot, name)
    if node is None:
        raise RuntimeError(f'侧边栏找不到按钮 {name!r}')
    x, y = node.rect.center
    bot.backend.x11.click(x, y)
    return (x, y)


def list_center(bot) -> tuple:
    node = bot.session_list_view()._node
    return node.rect.center


def measure(fn, n: int) -> dict:
    samples = []
    for _ in range(n):
        t0 = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - t0)
    return {
        'n': n,
        'samples_ms': [round(s * 1000, 1) for s in samples],
        'median_ms': round(statistics.median(samples) * 1000, 1),
        'min_ms': round(min(samples) * 1000, 1),
        'max_ms': round(max(samples) * 1000, 1),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--timing', type=int, default=5, help='耗时采样次数(默认 5)')
    ap.add_argument('--json', default='', help='把结果写成 JSON 到这个路径')
    ap.add_argument('--no-scroll', action='store_true', help='跳过滚动检查')
    ap.add_argument('--no-invalidate', action='store_true', help='跳过切页失效检查')
    ap.add_argument('--no-window-move', action='store_true',
                    help='跳过窗口移动/改尺寸检查')
    args = ap.parse_args(argv)

    bot = wx.client()
    out = {'started_at': time.strftime('%Y-%m-%dT%H:%M:%S'), 'checks': {}}
    failures = []

    # -- 0. 预热（首个快照在冷进程里非常慢，不放进采样） ------------------- #
    t0 = time.perf_counter()
    bot.session_rows()
    out['warmup_first_call_s'] = round(time.perf_counter() - t0, 2)
    print(f'[预热] 首次 session_rows(): {out["warmup_first_call_s"]}s '
          f'（冷进程的首个整树快照，含 ~%d 个节点）' % len(bot.backend.session.snapshot(
              bot.backend.desktop().app_name()).nodes))

    # -- 1. 耗时对比 ------------------------------------------------------ #
    fast = measure(bot.session_rows, args.timing)
    legacy = measure(bot._rescan_session_list, max(args.timing, 3))
    out['checks']['timing'] = {'fast': fast, 'legacy_rescan': legacy}
    print(f'\n[1] 耗时  fast path : median {fast["median_ms"]}ms '
          f'(min {fast["min_ms"]} / max {fast["max_ms"]}, n={fast["n"]})')
    print(f'         整树重扫 : median {legacy["median_ms"]}ms '
          f'(min {legacy["min_ms"]} / max {legacy["max_ms"]}, n={legacy["n"]})')
    speedup = legacy['median_ms'] / fast['median_ms'] if fast['median_ms'] else 0
    print(f'         加速     : x{speedup:.0f}')
    if fast['median_ms'] >= 200:
        failures.append(f'快路径中位数 {fast["median_ms"]}ms 未达到 <200ms 目标')

    # -- 2. 一致性 -------------------------------------------------------- #
    bot.session_rows()
    authoritative = fresh_snapshot_names(bot)
    fast_rows = bot.session_rows()
    same = authoritative == fast_rows
    out['checks']['consistency'] = {
        'rows': len(fast_rows),
        'identical': same,
        'authoritative_first': authoritative[0][:40] if authoritative else None,
        'fast_first': fast_rows[0][:40] if fast_rows else None,
    }
    print(f'\n[2] 一致性  快路径 {len(fast_rows)} 行 vs 强制重扫 {len(authoritative)} 行 '
          f'-> {"一致" if same else "不一致!"}')
    if not same:
        failures.append('快路径与强制整树重扫结果不一致')

    # -- 3. 滚动后能读到新首项 ------------------------------------------- #
    if not args.no_scroll:
        cx, cy = list_center(bot)
        before = bot.session_rows()
        bot.backend.x11.scroll(cx, cy, -3)          # 向下滚
        time.sleep(0.7)
        after = bot.session_rows()
        after_snap = fresh_snapshot_names(bot)
        bot.backend.x11.scroll(cx, cy, 6)           # 滚回顶部（可逆）
        time.sleep(0.7)
        restored = bot.session_rows()
        changed = before[0].split('\n')[0] != after[0].split('\n')[0]
        out['checks']['scroll'] = {
            'before_first': before[0].split('\n')[0],
            'after_first': after[0].split('\n')[0],
            'after_matches_snapshot': after == after_snap,
            'first_item_changed': changed,
            'restored_matches_before': restored == before,
        }
        print(f'\n[3] 滚动   首项 {before[0].split(chr(10))[0]!r} -> '
              f'{after[0].split(chr(10))[0]!r}')
        print(f'         滚动后 快路径 == 强制重扫 : {after == after_snap}')
        print(f'         滚回顶部 恢复原样        : {restored == before}')
        if not changed:
            failures.append('滚动后首项没变（快路径可能读到残影）')
        if after != after_snap:
            failures.append('滚动后快路径与强制重扫不一致')
        if restored != before:
            failures.append('滚回顶部后没有恢复原样')

    # -- 4. 窗口改尺寸 / 移动：坐标校验的真实场景 ------------------------ #
    if not args.no_window_move:
        win = bot.backend.x11.find_window('微信')
        rect = bot.backend.main_window(timeout=2).rectangle()
        baseline_rows = bot.session_rows()

        def move_window(x, y):
            bot.backend.x11.resize_window(win['id'], rect.width, rect.height,
                                          int(x), int(y))
            time.sleep(0.9)
            return bot.session_rows()

        small = move_window(rect.left, rect.top + 120)      # 只改位置(容差内)
        bot.backend.x11.resize_window(win['id'], rect.width - 140, rect.height - 120,
                                     rect.left, rect.top + 120)  # 再改尺寸
        time.sleep(0.9)
        resized = bot.session_rows()
        far = move_window(rect.left + 1000, rect.top + 120)  # 位置漂出容差
        far_stats = bot.session_list_stats()
        back = move_window(rect.left, rect.top)              # 还原
        bot.backend.x11.resize_window(win['id'], rect.width, rect.height,
                                      rect.left, rect.top)
        time.sleep(0.9)
        final = bot.session_rows()

        out['checks']['window_geometry'] = {
            'moved_within_tolerance_ok': small == baseline_rows,
            'resized_rows_before': len(baseline_rows),
            'resized_rows_after': len(resized),
            'resized_still_live': all(r.split('\n')[0].strip() for r in resized),
            'far_move_fallback_reason': far_stats['last_fallback_reason'],
            'far_move_rows_ok': far == baseline_rows,
            'restored_ok': final == baseline_rows,
        }
        print(f'\n[4] 窗口  位置 +120px（容差内）: 结果不变 {small == baseline_rows}')
        print(f'         缩小窗口: {len(baseline_rows)} -> {len(resized)} 行'
              f'（微信只渲染可见行；快路径读到的是**实时**行数）')
        print(f'         位置 +1000px（超容差）: fallback={far_stats["last_fallback_reason"]!r} '
              f'结果正确={far == baseline_rows}')
        print(f'         还原后与基线一致: {final == baseline_rows}')
        if small != baseline_rows:
            failures.append('窗口小幅移动后快路径结果变了')
        if far != baseline_rows:
            failures.append('窗口大幅移动后回退重扫的结果不正确')
        if final != baseline_rows:
            failures.append('窗口还原后结果与基线不一致')
        if not far_stats['last_fallback_reason'].startswith('rect_drift'):
            failures.append('窗口大幅移动没有触发坐标校验回退')

    # -- 5. 失效恢复（切页销毁会话列表控件） ----------------------------- #
    if not args.no_invalidate:
        bot.session_rows()
        bot.reset_session_list_stats()
        baseline = bot.session_rows()
        before_stats = bot.session_list_stats()
        click_button(bot, '通讯录')                  # 会话列表控件被销毁
        time.sleep(1.2)
        raised = None
        try:
            bot.session_rows()
        except Exception as exc:                     # noqa: BLE001
            raised = f'{type(exc).__name__}: {str(exc)[:80]}'
        during_stats = bot.session_list_stats()
        click_button(bot, '微信')                    # 切回来
        time.sleep(1.2)
        restored = bot.session_rows()
        out['checks']['invalidate'] = {
            'before_fast_hits': before_stats['fast_hits'],
            'raised_while_list_gone': raised,
            'fallbacks_after': during_stats['fallbacks'],
            'last_fallback_reason': during_stats['last_fallback_reason'],
            'fallback_reasons': during_stats['fallback_reasons'],
            'restored_matches_baseline': restored == baseline,
            'restored_rows': len(restored),
        }
        print(f'\n[5] 失效   切到通讯录 -> 抛 {raised}')
        print(f'         fallbacks {before_stats["fallbacks"]} -> '
              f'{during_stats["fallbacks"]} '
              f'reason={during_stats["last_fallback_reason"]!r}')
        print(f'         切回后与基线一致: {restored == baseline}（{len(restored)} 行）')
        if during_stats['fallbacks'] <= before_stats['fallbacks']:
            failures.append('列表被销毁后没有记 fallback（缓存失效没被发现）')
        if raised is None:
            failures.append('列表被销毁后仍然"成功"返回（静默读到过期数据）')
        if restored != baseline:
            failures.append('切回后结果与基线不一致')

    # -- 6. 计数可观测 ---------------------------------------------------- #
    stats = bot.session_list_stats()
    out['checks']['stats'] = stats
    print(f'\n[6] 计数   {bot.session_list_view().stats.line()}')
    out['fallback_counter_api'] = (
        'LinuxWeChat.session_list_stats() / pyweixin.linux_auto.session_list_stats()')
    out['failures'] = failures
    out['ok'] = not failures
    print(f'\n结论: {"PASS" if not failures else "FAIL " + "; ".join(failures)}')

    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print(f'JSON -> {args.json}')
    return 0 if not failures else 1


if __name__ == '__main__':
    sys.exit(main())
