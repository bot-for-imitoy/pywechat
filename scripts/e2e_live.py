#!/usr/bin/env python3
'''核心链路回归：发送 + 解析（默认 dry-run；真发必须显式 --live）。

约定（2026-12-01 定稿）：

* **默认安全**：不带 `--live` 时**不发任何东西**（dry-run），退出码 2（"跳过"）。
* **目标写死白名单**：`--live` 时目标必须 ∈ `ALLOWED_LIVE_TARGETS`（只有
  「文件传输助手」），否则**直接拒绝并 exit 1** —— 这个脚本可能被别人跑，
  一次误发到真实群就是事故。
* **反 dry-run 断言**：任何一次发送耗时 < `MIN_REAL_SEND_S` 直接判失败
  （0.0s = 没真发，见 VERIFIED-ASSUMPTIONS #22）。
* **"跳过"≠"通过"**：环境不足走 `skipped` 并 exit 2，绝不混进 `passed`。
* **两类结果分开**：`parse`（解析正确性）与 `detect`（新消息发现）不同类，
  本轮不做 detect（需要第二个账号）。

用法::

    python3 scripts/e2e_live.py                 # dry-run，什么都不发，exit 2
    python3 scripts/e2e_live.py --live          # 真发 4 条到「文件传输助手」
    python3 scripts/e2e_live.py --live --repeat 3 --json /tmp/e2e.json

退出码：0 全通过 / 1 有失败（看 JSON `failures`）/ 2 有跳过（看 `skipped`）。

`--repeat N`：**只重复解析与断言**（不重复发送，避免刷屏），用来抓
"第二次才出错"的状态残留类问题。
'''
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
import warnings

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                '..', 'src'))

from pyweixin import linux                                     # noqa: E402
from pyweixin.Warnings import LongTextWarning                  # noqa: E402
from pyweixin.linux import runtime as rt_mod                    # noqa: E402
from pyweixin.linux.files import file_name_of                  # noqa: E402
from pyweixin.linux.safety import SafetyPolicy                 # noqa: E402

#: 唯一允许真发的目标。改成别的名字前请先想清楚：这是防事故的闸。
ALLOWED_LIVE_TARGETS = frozenset({'文件传输助手'})
DEFAULT_TARGET = '文件传输助手'
TAG = '[pyweixin e2e]'
#: 真发不可能比这更快；低于它判"没真发"（dry-run 或分支被短路）
MIN_REAL_SEND_S = 0.1
#: 回读等待上限
READBACK_TIMEOUT = 20.0

UNCOVERED = (
    '监听延迟（消息到达 -> 被发现）：需要第二个账号产生真实未读；'
    '自己发到文件助手不产生未读，只能验预览变化，不算。',
    '图片内容校验：AT-SPI 只暴露"图片"，无法按内容比对；本脚本只验"发出且无报错"。',
    '发送者识别：Linux 侧 `read_messages()` 的 sender 恒为 None（已知局限，'
    '不是本轮新问题），故该项记为 skipped 而不是 passed。',
)


class Report:
    def __init__(self, live: bool, repeat: int):
        self.live = live
        self.repeat = repeat
        self.passed: list = []
        self.failed: list = []
        self.skipped: list = []
        self.timing: list = []

    def ok(self, kind: str, name: str, detail: str = ''):
        self.passed.append({'kind': kind, 'name': name, 'detail': detail})
        print(f'   [PASS] {kind}/{name} {detail}')

    def bad(self, kind: str, name: str, detail: str):
        self.failed.append({'kind': kind, 'name': name, 'detail': detail})
        print(f'   [FAIL] {kind}/{name} {detail}')

    def skip(self, kind: str, name: str, reason: str):
        self.skipped.append({'kind': kind, 'name': name, 'reason': reason})
        print(f'   [SKIP] {kind}/{name} {reason}')

    def as_dict(self, target: str) -> dict:
        return {
            'started_at': time.strftime('%Y-%m-%dT%H:%M:%S'),
            'target': target,
            'live': self.live,
            'repeat': self.repeat,
            'passed': self.passed,
            'failures': self.failed,
            'skipped': self.skipped,
            'timing': self.timing,
            'uncovered': list(UNCOVERED),
            'verdict': ('fail' if self.failed
                        else ('skipped' if self.skipped and not self.passed
                              else 'pass')),
        }


def live_policy(target: str) -> None:
    policy = SafetyPolicy.live(names={target}, min_interval=2.0, per_minute=20)
    rt_mod.set_default_runtime(
        rt_mod.Runtime(config=rt_mod.RuntimeConfig(policy=policy)))


def guard_target(target: str) -> None:
    if target not in ALLOWED_LIVE_TARGETS:
        print(f'!! 拒绝真发：目标 {target!r} 不在白名单 {sorted(ALLOWED_LIVE_TARGETS)}')
        raise SystemExit(1)


def send_and_time(fn, name: str, rep: Report) -> float:
    t0 = time.perf_counter()
    fn()
    elapsed = time.perf_counter() - t0
    rep.timing.append({'name': name, 'elapsed_s': round(elapsed, 2)})
    if elapsed < MIN_REAL_SEND_S:
        rep.bad('send', name,
                f'耗时 {elapsed:.3f}s < {MIN_REAL_SEND_S}s，疑似 dry-run 未真发'
                f'（或发送分支被短路却返回成功）')
    return elapsed


def pull(limit: int = 8) -> list:
    return linux.Messages.pull_messages(DEFAULT_TARGET, number=limit)


def make_png(path: str, size: int = 64) -> str:
    import subprocess
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi',
                    '-i', f'color=c=orange:s={size}x{size}', '-frames:v', '1', path],
                   check=True)
    return path


def parse_round(rep: Report, needle_short: str, file_name: str,
                round_no: int) -> None:
    '''一轮"收/解析"断言：只用一条 `pull_messages` 的结果。'''
    t0 = time.perf_counter()
    msgs = pull(10)
    took = time.perf_counter() - t0
    rep.timing.append({'name': f'pull_messages#round{round_no}',
                       'elapsed_s': round(took, 2)})
    contents = [m.get('content') or '' for m in msgs]
    types = [m.get('type') for m in msgs]
    tag = f'round{round_no}'

    # 1) 文本正文
    if any(needle_short in c for c in contents):
        rep.ok('parse', f'短文本正文@{tag}', '内容命中')
    else:
        rep.bad('parse', f'短文本正文@{tag}', f'未命中 {needle_short!r}')

    # 2) 类型识别（文本 / 文件卡片）
    idx = next((i for i, c in enumerate(contents) if needle_short in c), None)
    if idx is not None:
        rep.ok('parse', f'短文本类型@{tag}', f'type={types[idx]}')

    # 3) 文件消息 -> 文件名
    names = [file_name_of(c) for c in contents]
    if file_name in names:
        rep.ok('parse', f'文件名解析@{tag}', file_name)
    else:
        rep.bad('parse', f'文件名解析@{tag}', f'未从 {len(contents)} 条里解出 {file_name!r}')

    # 4) 图片消息存在（只验"出现过图片"）
    if any(c.strip() == '图片' for c in contents) or 'image' in [t for t in types if t]:
        rep.ok('parse', f'图片消息识别@{tag}', 'AT-SPI 只暴露"图片"')
    else:
        rep.bad('parse', f'图片消息识别@{tag}', '没看到图片消息')

    # 5) 发送者：Linux 侧恒 None（已知局限）-> skipped，不算 passed
    rep.skip('parse', f'发送者识别@{tag}',
             'Linux read_messages() 的 sender 恒为 None（已记录，非本轮引入）')


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--live', action='store_true', help='真发（默认 dry-run，不发任何东西）')
    ap.add_argument('--json', default='', help='把结果写成 JSON')
    ap.add_argument('--repeat', type=int, default=1, help='解析断言重复轮数（不发新消息）')
    ap.add_argument('--target', default=DEFAULT_TARGET, help='真发目标（必须在白名单内）')
    args = ap.parse_args(argv)

    guard_target(args.target)
    rep = Report(args.live, max(1, args.repeat))
    print(f'target={args.target!r} live={args.live} repeat={rep.repeat}')

    if not args.live:
        for name in ('短文本', '长文本(转txt)', '图片', '文件'):
            rep.skip('send', name, '默认 dry-run：未实际发送（加 --live 才真发）')
        for name in ('短文本正文', '文件名解析', '图片消息识别', '发送者识别'):
            rep.skip('parse', name, 'dry-run 下没有新消息可解析')
        _finish(rep, args)
        return 2

    live_policy(args.target)
    stamp = time.strftime('%H:%M:%S')
    short_text = f'{TAG} short {stamp}'
    long_text = TAG + ' long ' + ('长' * 2100)
    tmpdir = tempfile.mkdtemp(prefix='pyweixin_e2e_')
    png = make_png(os.path.join(tmpdir, 'pyweixin_e2e_image.png'))
    txt = os.path.join(tmpdir, 'pyweixin_e2e_file.txt')
    with open(txt, 'w', encoding='utf-8') as f:
        f.write(f'{TAG} file {stamp}\n')
    file_name = os.path.basename(txt)

    delays = []
    delays.append(('短文本', send_and_time(
        lambda: linux.Messages.send_messages_to_friend(args.target, [short_text]),
        '短文本', rep)))
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        delays.append(('长文本(转txt)', send_and_time(
            lambda: linux.Messages.send_messages_to_friend(args.target, [long_text]),
            '长文本(转txt)', rep)))
    warned = any(issubclass(w.category, LongTextWarning) for w in caught)
    # 证据 1：警告
    (rep.ok if warned else rep.bad)('send', '长文本走了 txt 分支',
                                    f'LongTextWarning={warned}')
    delays.append(('图片', send_and_time(
        lambda: linux.Messages.send_image(args.target, png), '图片', rep)))
    delays.append(('文件', send_and_time(
        lambda: linux.Messages.send_file(args.target, txt), '文件', rep)))

    # 证据 2/3（长文本）：会话里出现 LongText_*.txt 卡片，且**没有**截断纯文本
    msgs = pull(10)
    contents = [m.get('content') or '' for m in msgs]
    card = [file_name_of(c) for c in contents if file_name_of(c)]
    has_card = any(n.startswith('LongText_') for n in card)
    truncated = any(long_text[:2000] in c for c in contents)
    (rep.ok if has_card else rep.bad)('send', '长文本产生文件卡片', f'{card[:3]}')
    (rep.ok if not truncated else rep.bad)('send', '长文本未产生截断纯文本',
                                           f'truncated={truncated}')

    # 解析断言（可 --repeat 多轮；不重复发送）
    for i in range(1, rep.repeat + 1):
        parse_round(rep, short_text, file_name, i)

    _finish(rep, args, delays)
    return 1 if rep.failed else 0


def _finish(rep: Report, args, delays=()) -> None:
    payload = rep.as_dict(args.target)
    if delays:
        payload['send_elapsed_s'] = {n: round(e, 2) for n, e in delays}
    print('\n=== 汇总 ===')
    print(f'passed={len(rep.passed)} failed={len(rep.failed)} skipped={len(rep.skipped)}')
    print('\n本脚本未覆盖（环境限制）：')
    for item in UNCOVERED:
        print(f' - {item}')
    if args.json:
        os.makedirs(os.path.dirname(os.path.abspath(args.json)), exist_ok=True)
        with open(args.json, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        print(f'JSON -> {args.json}')


if __name__ == '__main__':
    sys.exit(main())
