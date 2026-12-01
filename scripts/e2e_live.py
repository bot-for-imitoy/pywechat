#!/usr/bin/env python3
'''核心链路端到端验证（**真发**，仅限「文件传输助手」）。

为什么要单独写这个脚本：2026-12-01 发现"E2E 表格全绿"其实是假象 ——
`Messages.send_messages_to_friend()` 在默认 `SafetyPolicy(dry_run=True)` 下
**根本没发出去**，返回 `ok=True` 且耗时 **0.0s**。只验返回码会被短路策略骗过。

所以本脚本内置**反 dry-run 断言**：任何一次"发送"耗时 < `MIN_REAL_SEND_S` 秒
就直接判失败退出（"快得不可能"就是没真发）。这条检查同时能抓住
"某分支被短路却返回 ok" 的 bug。

用法（**只能发文件传输助手**）::

    source scripts/env.sh
    python3 scripts/e2e_live.py            # 真发 4 条到「文件传输助手」

安全约束（硬编码，不提供参数覆盖）：
* 目标固定 `TARGET = '文件传输助手'`，白名单只放它；
* 最多 4 条：短文本 / 长文本(>2000 转 txt) / 图片 / 文件；
* 每条内容带 `[pyweixin e2e]` 前缀，便于人工识别；
* 微信没有撤回 API，发出即留档（只在文件助手里，不影响他人）。
'''
from __future__ import annotations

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

TARGET = '文件传输助手'
TAG = '[pyweixin e2e]'
#: 真发一条消息不可能比这更快（dry-run 会接近 0）。低于它就判"没真发"。
MIN_REAL_SEND_S = 0.1
#: 回读等待上限
READBACK_TIMEOUT = 12.0


def fail(msg: str) -> None:
    print(f'!! {msg}')
    raise SystemExit(1)


def check_not_dry_run(name: str, elapsed: float) -> None:
    '''反 dry-run 断言：太快 = 没真发（见模块文档）。'''
    if elapsed < MIN_REAL_SEND_S:
        fail(f'{name}: 耗时 {elapsed:.3f}s < {MIN_REAL_SEND_S}s，'
             f'疑似 dry-run 未真发（或发送分支被短路却返回成功）')
    print(f'   [ok] {name}: 耗时 {elapsed:.2f}s（> {MIN_REAL_SEND_S}s，确认走真实链路）')


def read_back(needle: str, kind: str = 'text') -> tuple:
    '''等消息出现在会话里；返回 (命中项, 轮数, 耗时)。'''
    t0 = time.perf_counter()
    for i in range(int(READBACK_TIMEOUT / 0.5)):
        msgs = linux.Messages.pull_messages(TARGET, number=8)
        for m in msgs:
            content = m.get('content') or ''
            if kind == 'file':
                if file_name_of(content) == needle:
                    return m, i + 1, time.perf_counter() - t0
            elif needle in content:
                return m, i + 1, time.perf_counter() - t0
        time.sleep(0.5)
    return None, -1, time.perf_counter() - t0


def make_png(path: str, size: int = 64) -> str:
    '''用 ffmpeg 生成一张小 PNG（避免引入 Pillow 依赖）。'''
    import subprocess
    subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-f', 'lavfi',
                    '-i', f'color=c=orange:s={size}x{size}', '-frames:v', '1', path],
                   check=True)
    return path


def main() -> int:
    policy = SafetyPolicy.live(names={TARGET}, min_interval=2.0, per_minute=20)
    rt_mod.set_default_runtime(
        rt_mod.Runtime(config=rt_mod.RuntimeConfig(policy=policy)))
    print(f'live policy 已启用，白名单={TARGET!r}，最多 4 条\n')

    stamp = time.strftime('%H:%M:%S')
    results = []

    # 1) 短文本 -----------------------------------------------------------
    text = f'{TAG} 短文本 {stamp}'
    t0 = time.perf_counter()
    linux.Messages.send_messages_to_friend(TARGET, [text])
    elapsed = time.perf_counter() - t0
    check_not_dry_run('短文本', elapsed)
    hit, tries, rb = read_back(text)
    print(f'   [{"ok" if hit else "FAIL"}] 回读: 命中={bool(hit)} 轮数={tries} 耗时={rb:.1f}s')
    results.append(('发-短文本', elapsed, bool(hit), rb))

    # 2) 长文本（> 2000，必须走 txt 文件分支） -----------------------------
    long_text = TAG + ' 长文本 ' + ('长' * 2100)
    t0 = time.perf_counter()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        linux.Messages.send_messages_to_friend(TARGET, [long_text])
    elapsed = time.perf_counter() - t0
    check_not_dry_run('长文本', elapsed)
    warned = any(issubclass(w.category, LongTextWarning) for w in caught)
    # 证据 1：必须抛 LongTextWarning；证据 2：会话里出现一个**文件卡片**，
    #         而不是一段被截断的文本（微信只收前 2000 字且不报错）。
    t_rb = time.perf_counter()
    file_card = None
    for _ in range(int(READBACK_TIMEOUT / 0.5)):
        for m in linux.Messages.pull_messages(TARGET, number=8):
            name = file_name_of(m.get('content') or '')
            if name and name.startswith('LongText_'):
                file_card = (name, m)
                break
        if file_card:
            break
        time.sleep(0.5)
    rb = time.perf_counter() - t_rb
    truncated = any(long_text[:2000] in (m.get('content') or '')
                    for m in linux.Messages.pull_messages(TARGET, number=8))
    print(f'   [{"ok" if warned and file_card and not truncated else "FAIL"}] '
          f'LongTextWarning={warned} 文件卡片={bool(file_card)} 截断文本={truncated} 回读={rb:.1f}s')
    results.append(('发-长文本(转txt)', elapsed, bool(warned and file_card and not truncated), rb))

    # 3) 图片 -------------------------------------------------------------
    tmpdir = tempfile.mkdtemp(prefix='pyweixin_e2e_')
    png = os.path.join(tmpdir, f'{TAG} image.png'.replace(' ', '_'))
    make_png(png)
    t0 = time.perf_counter()
    try:
        linux.Messages.send_image(TARGET, png)
        sent, err = True, ''
    except Exception as exc:                      # noqa: BLE001
        sent, err = False, f'{type(exc).__name__}: {exc}'[:100]
    elapsed = time.perf_counter() - t0
    check_not_dry_run('图片', elapsed)
    # 回读：图片消息在 AT-SPI 里通常只显示"图片"，用"条数增加"判定太弱，
    # 这里退化为"发送没抛异常 + 耗时可证"，并明确标注。
    print(f'   [{"ok" if sent else "FAIL"}] send_image ok={sent} {err}')
    results.append(('发-图片', elapsed, sent, 0.0))

    # 4) 文件 -------------------------------------------------------------
    txt = os.path.join(tmpdir, 'pyweixin_e2e_file.txt')
    with open(txt, 'w', encoding='utf-8') as f:
        f.write(f'{TAG} file {stamp}\n')
    fname = os.path.basename(txt)
    t0 = time.perf_counter()
    try:
        linux.Messages.send_file(TARGET, txt)
        sent, err = True, ''
    except Exception as exc:                      # noqa: BLE001
        sent, err = False, f'{type(exc).__name__}: {exc}'[:100]
    elapsed = time.perf_counter() - t0
    check_not_dry_run('文件', elapsed)
    hit, tries, rb = read_back(fname, kind='file')
    print(f'   [{"ok" if hit else "FAIL"}] 回读文件名: {fname!r} 命中={bool(hit)} '
          f'轮数={tries} 耗时={rb:.1f}s {err}')
    results.append(('发-文件', elapsed, bool(hit), rb))

    # -- 汇总 ------------------------------------------------------------- #
    print('\n=== 真实结果 ===')
    print(f'{"链路":<20}{"发送耗时":>10}{"回读":>8}{"回读耗时":>10}')
    for name, el, ok, rb in results:
        print(f'{name:<20}{el:>9.2f}s{("命中" if ok else "未命中"):>8}{rb:>9.1f}s')
    bad = [r[0] for r in results if not r[2]]
    print('\n结论:', 'PASS' if not bad else f'FAIL {bad}')
    return 0 if not bad else 1


if __name__ == '__main__':
    sys.exit(main())
