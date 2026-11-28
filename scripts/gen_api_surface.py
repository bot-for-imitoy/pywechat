#!/usr/bin/env python3
"""生成 `docs/api-surface.json`（Windows 公开接口面 + Linux 分级）。

数据源是 `src/pyweixin/linux/_registry.py`（由 `gen_registry.py` 从 Windows 源码
AST 生成）。本脚本只负责把它 + 对齐率汇总导出成机器可读的 JSON，供文档与
`tests/test_linux_parity.py` 交叉校验。

用法::

    python3 scripts/gen_api_surface.py            # 写文件
    python3 scripts/gen_api_surface.py --check    # 只比对是否最新
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux import compat  # noqa: E402

TARGET = ROOT / 'docs' / 'api-surface.json'

GRADING = {
    'A': '可对齐：现有 AT-SPI + XTest 即可，行为可与 Windows 一致',
    'B': '有偏差：可实现，但需截图/OCR/滚动/剪贴板/WebView 等额外手段，行为有已知差异',
    'C': '不可行：无头环境缺设备，或重 Web 容器不可靠；调用抛 NotImplementedError',
}
STATUS = {
    'implemented': 'S0 起已可用',
    'planned': '可行，尚未实现（抛 NotImplementedError 并提示阶段）',
    'infeasible': '不可行（抛 NotImplementedError 并说明原因）',
}


def git_head() -> str:
    try:
        return subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=ROOT,
                              capture_output=True, text=True, timeout=5).stdout.strip()
    except Exception:
        return ''


def build() -> dict:
    entries = []
    for s in compat.all_specs():
        entries.append({
            'name': s.name,
            'class': s.cls,
            'member': s.member,
            'kind': s.kind,
            'params': list(s.params),
            'doc': s.doc,
            'linux': {
                'grade': s.grade,
                'grade_label': compat.GRADE_LABEL.get(s.grade, s.grade),
                'status': s.status,
                'status_label': compat.STATUS_LABEL.get(s.status, s.status),
                'phase': s.phase,
                'note': s.note,
            },
        })
    entries.sort(key=lambda e: e['name'])
    return {
        'generated_by': 'scripts/gen_api_surface.py',
        'git_head': git_head(),
        'source_modules': ['pyweixin/WeChatAuto.py', 'pyweixin/WeChatTools.py',
                           'pyweixin/utils.py'],
        'grading': GRADING,
        'status': STATUS,
        'summary': compat.summary(),
        'entries': entries,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()
    data = build()
    text = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    if args.check:
        current = TARGET.read_text(encoding='utf-8') if TARGET.exists() else ''
        if current != text:
            print('api-surface.json 不是最新的，请运行 scripts/gen_api_surface.py',
                  file=sys.stderr)
            return 1
        print(f'api-surface.json ok: {len(data["entries"])} 条')
        return 0
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(text, encoding='utf-8')
    s = data['summary']
    print(f'wrote {TARGET} ({len(data["entries"])} entries)')
    print(f'grades={{A:{s["grades"]["A"]}, B:{s["grades"]["B"]}, C:{s["grades"]["C"]}}} '
          f'implemented={s["implemented"]} reachable={s["reachable"]} '
          f'alignment={s["alignment_rate"]:.2%}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
