#!/usr/bin/env python3
'''逐点扫描某个侧边栏按钮的安全落点（三类判定 + 副作用检查 + 立即中止）。

判定（点完 0.6s 内）：
* 出现 282x170 退出框  -> DANGER（先点「取消」恢复）
* 出现菜单 128x190+229+733 -> SAFE（记 dy）
* 两者都没有 -> NOOP（点击无效，**不算安全**）

收面板只用已验证的方式：**再点同一个按钮**（幂等切换）。禁止 (700,500)。
'''
from __future__ import annotations
import argparse, json, sys, time, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
from pyweixin import linux_auto as wx                       # noqa: E402

MENU = (128, 190, 229, 733)     # x,y,w,h
DANGER = (282, 170)
DISABLED_POINTS = {(700, 500)}  # 从没验证过，禁止使用


def state():
    bot = wx.client()
    app = bot.backend.desktop().app_name()
    bot.backend.session.invalidate()
    snap = bot.backend.session.snapshot(app, force=True)
    rects = [(n.x, n.y, n.w, n.h) for n in snap.iter_nodes() if n.visible and n.role in ('frame', 'dialog')]
    names = {n.name for n in snap.iter_nodes() if n.visible}
    unread = 0
    for r in bot.session_rows():
        import re
        m = re.search(r'\[(\d+)条\]', r)
        unread += int(m.group(1)) if m else 0
    return {'rects': rects, 'names': names, 'unread': unread,
            'chat': bot.current_chat(), 'snap': snap}


def classify(st):
    for (x, y, w, h) in st['rects']:
        if (w, h) == MENU[::-2][::-1] or (w, h) == (190, 128):
            return 'SAFE'
        if (w, h) == DANGER:
            return 'DANGER'
    if (DANGER[0], DANGER[1]) in [(w, h) for (_x, _y, w, h) in st['rects']]:
        return 'DANGER'
    if any((w, h) == (MENU[2], MENU[3]) for (_x, _y, w, h) in st['rects']):
        return 'SAFE'
    return 'NOOP'


def dismiss(bot, cx, cy, st):
    '''按已验证方式收面板：点「取消」或再点同一按钮。'''
    if '取消' in st['names']:
        for n in st['snap'].iter_nodes():
            if n.visible and (n.name or '') == '取消':
                bot.backend.x11.click(*n.rect.center); time.sleep(0.8); return 'cancel'
    bot.backend.x11.click(cx, cy); time.sleep(0.6)
    return 'toggle'


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--zone', default='更多')
    ap.add_argument('--dys', default='16,18,20')
    a = ap.parse_args()
    bot = wx.client()
    st = state()
    btn = [n for n in st['snap'].iter_nodes()
           if n.role in ('button', 'push button') and (n.name or '').strip() == a.zone and n.visible]
    if not btn:
        print('!! 找不到按钮', a.zone); return 1
    b = btn[0]; rect = (b.x, b.y, b.w, b.h); cx = b.x + b.w // 2
    print(f'按钮 {a.zone} rect={rect} center_x={cx} 基线 unread={st["unread"]} chat={st["chat"]!r}')
    rows, danger_run = [], 0
    for dy in [int(v) for v in a.dys.split(',')]:
        s0 = state()
        if s0['rects'] and classify(s0) != 'NOOP':
            print('   [干净检查] 有残留，先恢复'); dismiss(bot, cx, b.y + dy, s0)
        y = b.y + dy
        bot.backend.x11.move(cx, y); time.sleep(0.4); bot.backend.x11.click(cx, y); time.sleep(0.6)
        s1 = state(); kind = classify(s1)
        side = (s1['unread'] != s0['unread']) or (s1['chat'] != s0['chat'])
        print(f'  dy={dy:<2} y={y:<4} -> {kind:<6} side_effect={side}')
        rows.append({'dy': dy, 'y': y, 'kind': kind, 'side_effect': side})
        if kind == 'DANGER':
            danger_run += 1; dismiss(bot, cx, y, s1)
            if danger_run >= 2: print('  !! 连续 2 次 DANGER，中止'); break
        else:
            danger_run = 0
            if kind == 'SAFE': dismiss(bot, cx, y, s1)
        if side:
            print('  !! 检测到副作用，中止'); break
        time.sleep(0.6)
    safe = [r['dy'] for r in rows if r['kind'] == 'SAFE']
    print('\nSAFE dy:', safe, '| NOOP:', [r['dy'] for r in rows if r['kind']=='NOOP'],
          '| DANGER:', [r['dy'] for r in rows if r['kind']=='DANGER'])
    print("\n可粘贴登记：")
    print("{'name':%r,'rect':%r,'dpi':96,'resolution':'1600x1000','theme':'dark',"
          "'version':'4.1.13.29','dy_safe':%r,'probed_at':'2026-12-01'}"
          % (a.zone, rect, (min(safe), max(safe)) if safe else None))
    return 0


if __name__ == '__main__':
    sys.exit(main())
