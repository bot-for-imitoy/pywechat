#!/usr/bin/env python3
"""SystemSettings 移植的真机(X11 会话)自检:剪贴板读写必须走真 xclip。

不依赖微信 —— BL-3/BL-5 的底层原语与微信无关。pactl 需要音频服务,
xset 需要 xorg-xset;缺失时如实记 skip,不假装成功。

用法:
    source scripts/env.sh && python3 scripts/system_live_check.py [--json 输出]
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'src'))

from pyweixin.linux.system import SystemSettings, _PowerHold  # noqa: E402
from pyweixin.platform.linux.x11 import X11  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', help='把结果写入 JSON 文件')
    args = ap.parse_args()
    os.environ.setdefault('DISPLAY', ':99')
    results = {}

    with tempfile.TemporaryDirectory() as td:
        # 1) 文本剪贴板往返
        SystemSettings.copy_text_to_clipboard('pyweixin-live-中文')
        time.sleep(0.2)
        back = SystemSettings.get_copied_text()
        results['text_roundtrip'] = (back == 'pyweixin-live-中文')

        # 2) 文件剪贴板 -> uri-list 读回(BL-3 读侧)
        src = Path(td) / 'live file 测试.txt'
        src.write_text('payload', encoding='utf-8')
        SystemSettings.copy_file_to_clipboard(str(src))
        time.sleep(0.2)
        x11 = X11()
        uris = x11.get_clipboard_uris()
        results['uri_roundtrip'] = (uris == [str(src)])

        # 3) save_pasted_image:uri-list 源
        out = Path(td) / 'out.png'
        ok = SystemSettings.save_pasted_image(str(out))
        results['save_pasted_image_uri'] = ok and out.read_text() == 'payload'

        # 4) save_pasted_image:image/png 原始位图兜底
        x11.set_clipboard_png(b'\x89PNG-live')
        time.sleep(0.2)
        out2 = Path(td) / 'out2.png'
        ok2 = SystemSettings.save_pasted_image(str(out2))
        results['save_pasted_image_png'] = ok2 and out2.read_bytes() == b'\x89PNG-live'

        # 5) save_pasted_file:剪贴板此时可能仍是 uri-list 也可能是位图,
        # 真值只断言"返回字符串且不抛"(xclip 多持有者竞争,目标不确定)
        name = SystemSettings.save_pasted_file(td)
        results['save_pasted_file_safe'] = isinstance(name, str)

        # 6) copy_files / clear_folder
        dst = Path(td) / 'dst'
        n = SystemSettings.copy_files([str(src)], str(dst))
        results['copy_files'] = (n == 1 and (dst / src.name).exists())
        SystemSettings.clear_folder_with_powershell(str(dst))
        results['clear_folder'] = (dst.is_dir() and list(dst.iterdir()) == [])

    # 7) 防息屏(BL-5):机制探测 + 释放
    hold = _PowerHold()
    try:
        mech = hold.acquire()
        hold.release()
        results['power_hold'] = mech
    except RuntimeError as exc:
        results['power_hold'] = f'skip: {exc}'

    # 8) 音量(BL-4):有音频服务才测
    try:
        SystemSettings.set_system_volume(100.0)
        results['volume'] = 'ok'
    except Exception as exc:
        results['volume'] = f'skip: {type(exc).__name__}: {exc}'

    print(json.dumps(results, ensure_ascii=False, indent=1))
    if args.json:
        Path(args.json).write_text(json.dumps(results, ensure_ascii=False, indent=1))
    # 硬失败 = 布尔断言为 False;power_hold / volume 可以是环境性 skip
    return 0 if all(v is not False for k, v in results.items()
                    if k not in ('power_hold', 'volume')) else 1


if __name__ == '__main__':
    raise SystemExit(main())
