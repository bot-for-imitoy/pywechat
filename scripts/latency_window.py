#!/usr/bin/env python3
'''监听延迟长窗口：后台跑，收到第一个真实事件就退出并记录。

用法::
  nohup python3 scripts/latency_window.py --target 依依 --duration 900 \
      --out evidence/latency-result.json > evidence/latency.log 2>&1 &

约束：**全程不点开任何会话**（点开会清零未读，正好破坏要测的东西）。
启动即写 READY 时间戳到 stdout（父进程负责落盘）。
'''
from __future__ import annotations
import argparse, json, os, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
from pyweixin import linux_auto as wx                    # noqa: E402
from pyweixin.linux.monitor import _SessionListener      # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--target', default='依依')
    ap.add_argument('--duration', type=float, default=900.0)
    ap.add_argument('--out', default='evidence/latency-result.json')
    a = ap.parse_args()

    bot = wx.client()
    rows = bot.session_rows()
    base = {r.split('\n')[0].strip(): r for r in rows}
    ready = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    print('READY', ready, '| baseline rows:', len(rows), flush=True)

    events = []
    listener = _SessionListener(bot, interval=0.5)
    t0 = time.time()

    def on_event(ev):
        events.append({'detected_after_s': round(time.time() - t0, 2), 'payload': ev})

    try:
        listener.run(duration=a.duration, on_event=on_event)
    finally:
        res = {'ready': ready, 'target': a.target,
               'baseline_rows': len(rows), 'events': events,
               'panel': listener.panel_line(),
               'elapsed_s': round(time.time() - t0, 1),
               'verdict': 'event' if events else 'timeout'}
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump(res, f, ensure_ascii=False, indent=2)
        print('DONE', json.dumps(res, ensure_ascii=False)[:300], flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
