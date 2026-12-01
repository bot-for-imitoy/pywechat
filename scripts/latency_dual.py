#!/usr/bin/env python3
'''双频对拍测监听延迟：高频探针给"真值"，真实 Listener 做"被测"。

延迟 = Listener 上报时刻 - 快探针首次观测到未读变化的时刻。
不依赖任何人配合（群里本来就会来消息）。

注意：快探针自身有采样盲区（两次采样之间的消息会被算到下一拍），
所以同时记录探针间隔分布，盲区误差按"中位间隔"给出。
'''
from __future__ import annotations
import argparse, json, os, statistics, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))
from pyweixin import linux_auto as wx                      # noqa: E402
from pyweixin.linux.empirical import parse_chat_row         # noqa: E402
from pyweixin.linux.monitor import _SessionListener          # noqa: E402
from pyweixin.linux.sessions import signatures               # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--duration', type=float, default=360.0)
    ap.add_argument('--probe-interval', type=float, default=0.1)
    ap.add_argument('--listener-interval', type=float, default=0.5)
    ap.add_argument('--out', default='evidence/latency-dual.json')
    a = ap.parse_args()

    bot = wx.client()
    base = signatures([parse_chat_row(r) for r in bot.session_rows()])
    seen = dict(base)                  # 探针维护的"已知指纹"
    arrival = {}                       # name -> 首次观察到变化的 monotonic 时间
    probe_gaps = []
    errors = []
    stop = threading.Event()

    def probe():
        last = time.monotonic()
        while not stop.is_set():
            try:
                now_rows = signatures([parse_chat_row(r) for r in bot.session_rows()])
            except Exception as exc:            # noqa: BLE001
                errors.append(f'{type(exc).__name__}: {exc}'[:80])
                time.sleep(a.probe_interval)
                continue
            t = time.monotonic()
            probe_gaps.append(t - last)
            last = t
            for name, sig in now_rows.items():
                old = seen.get(name)
                if old is not None and sig != old:
                    # 每检测到一次变化就刷新"到达时刻"；消费后由 on_event 清掉，
                    # 否则同一会话的后续事件都会拿第一次的到达时间算延迟（实测踩过）。
                    arrival[name] = t
            seen.clear(); seen.update(now_rows)
            time.sleep(a.probe_interval)

    th = threading.Thread(target=probe, daemon=True); th.start()
    time.sleep(0.3)

    events = []
    lis = _SessionListener(bot, interval=a.listener_interval)
    t0 = time.monotonic()

    def on_event(ev):
        now = time.monotonic()
        for name in ev:
            at = arrival.pop(name, None)      # 用掉即清，避免跨事件串味
            events.append({'name': name, 'reported_at_s': round(now - t0, 3),
                           'probe_first_saw_s': None if at is None else round(at - t0, 3),
                           'latency_s': None if at is None else round(now - at, 3)})
    try:
        lis.run(duration=a.duration, on_event=on_event)
    finally:
        stop.set(); th.join(timeout=2)
        lats = [e['latency_s'] for e in events if e['latency_s'] is not None]
        gaps = [g for g in probe_gaps if g > 0]
        res = {
            'duration_s': a.duration,
            'probe_interval_s': a.probe_interval,
            'listener_interval_s': a.listener_interval,
            'events': events,
            'samples': len(lats),
            'latency_s': {
                'min': min(lats) if lats else None,
                'median': statistics.median(lats) if lats else None,
                'p95': (sorted(lats)[max(0, int(len(lats) * 0.95) - 1)] if lats else None),
                'max': max(lats) if lats else None,
            },
            'probe_gap_s': {
                'median': statistics.median(gaps) if gaps else None,
                'p95': (sorted(gaps)[max(0, int(len(gaps) * 0.95) - 1)] if gaps else None),
                'max': max(gaps) if gaps else None,
                'n': len(gaps),
            },
            'probe_errors': errors[:5],
            'listener_panel': lis.panel_line(),
            'verdict': 'ok' if len(lats) >= 3 else f'samples_insufficient({len(lats)})',
        }
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, 'w', encoding='utf-8') as f:
            json.dump(res, f, ensure_ascii=False, indent=2)
        print('DONE', json.dumps(res, ensure_ascii=False)[:600], flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
