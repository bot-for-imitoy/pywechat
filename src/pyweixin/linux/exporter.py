'''
pyweixin.linux.exporter
=======================
本地文件导出（`Files.export_wxfiles` / `export_videos`）。

**纯粹的文件系统操作，完全不碰 UI** —— 这两个接口在 Windows 上也是直接读磁盘，
所以是 Linux 侧最容易对齐的一类。

三条硬规则：

1. **必须显式给目标目录**。没有默认目录，避免"以为只是看看，结果拷了一堆出去"。
2. **先做清单，再复制**。清单阶段就校验数量/字节上限，超限直接报错，**一个文件都不拷**。
3. **拒绝把目标目录设在微信数据目录里**（否则会自我复制/污染数据），也拒绝目标
   与源重叠。

返回结构（可直接 json.dumps）::

    {'target': ..., 'planned': {'files': n, 'bytes': n},
     'copied': [名字...], 'skipped': [{'name':..., 'reason':...}],
     'dry_run': bool}
'''
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from typing import Iterable, Optional

#: 单次导出的默认上限（超过就报错，不做"分批偷偷拷"）
DEFAULT_MAX_FILES = 2000
DEFAULT_MAX_BYTES = 2 * 1024 ** 3      # 2 GiB


class ExportError(RuntimeError):
    kind = 'export_error'

    def __init__(self, message: str):
        super().__init__(f'[{self.kind}] {message}')


class ExportTargetError(ExportError, ValueError):
    kind = 'bad_target'


class ExportLimitError(ExportError, ValueError):
    kind = 'limit_exceeded'


@dataclass(frozen=True)
class ExportPlan:
    items: tuple
    total_files: int
    total_bytes: int

    def to_dict(self) -> dict:
        return {'files': self.total_files, 'bytes': self.total_bytes}


def _month_of(entry) -> str:
    """从路径里取 `YYYY-MM`（微信按年月分目录）；取不到用 mtime 推。"""
    for part in entry.path.split(os.sep):
        if len(part) == 7 and part[4] == '-' and part[:4].isdigit() and part[5:].isdigit():
            return part
    import datetime as _dt
    return _dt.datetime.fromtimestamp(entry.mtime).strftime('%Y-%m')


def plan(library, *, year: Optional[str] = None, month: Optional[str] = None,
         kinds: Optional[Iterable[str]] = None,
         max_files: int = DEFAULT_MAX_FILES,
         max_bytes: int = DEFAULT_MAX_BYTES) -> ExportPlan:
    '''生成导出计划（不复制任何文件）。超限直接抛 `ExportLimitError`。'''
    ym = None
    if year:
        y = str(year).strip()
        m = str(month).strip().zfill(2) if month else None
        ym = f'{y}-{m}' if m else y
    wanted_kinds = set(kinds) if kinds else None

    items = []
    total = 0
    for entry in library.iter_files():
        if ym and not _month_of(entry).startswith(ym):
            continue
        if wanted_kinds and entry.kind not in wanted_kinds:
            continue
        items.append(entry)
        total += entry.size
        if len(items) > max_files:
            raise ExportLimitError(
                f'匹配文件数超过上限 {max_files}（已统计 {len(items)}），'
                f'请缩小 year/month 范围或调大 max_files')
        if total > max_bytes:
            raise ExportLimitError(
                f'匹配文件总字节超过上限 {max_bytes}（已统计 {total}），'
                f'请缩小范围或调大 max_bytes')
    return ExportPlan(tuple(items), len(items), total)


def _check_target(library, target_folder: str) -> str:
    if not target_folder or not str(target_folder).strip():
        raise ExportTargetError(
            '必须显式指定 target_folder（本模块不做默认导出目录，避免静默批量拷贝）')
    target = os.path.abspath(os.path.expanduser(str(target_folder)))
    root = os.path.abspath(str(library.root)) if library.root else None
    if root and (target == root or target.startswith(root + os.sep)):
        raise ExportTargetError(
            f'目标目录不能位于微信数据目录内：{target}（会污染/自我复制）')
    if root and (root.startswith(target + os.sep)):
        raise ExportTargetError(f'目标目录不能是微信数据目录的上级：{target}')
    return target


def export(library, target_folder: str, *, year: Optional[str] = None,
           month: Optional[str] = None, kinds: Optional[Iterable[str]] = None,
           max_files: int = DEFAULT_MAX_FILES,
           max_bytes: int = DEFAULT_MAX_BYTES,
           dry_run: bool = True, overwrite: bool = False) -> dict:
    '''按计划导出。``dry_run=True``（默认）只返回清单，不复制。'''
    target = _check_target(library, target_folder)
    p = plan(library, year=year, month=month, kinds=kinds,
             max_files=max_files, max_bytes=max_bytes)
    result = {'target': target, 'planned': p.to_dict(),
              'copied': [], 'skipped': [], 'dry_run': bool(dry_run)}
    if dry_run:
        result['names'] = [e.name for e in p.items]
        return result

    os.makedirs(target, exist_ok=True)
    for entry in p.items:
        dest = os.path.join(target, entry.name)
        if os.path.exists(dest) and not overwrite:
            result['skipped'].append({'name': entry.name, 'reason': 'exists'})
            continue
        try:
            shutil.copy2(entry.path, dest)
            result['copied'].append(entry.name)
        except OSError as exc:
            result['skipped'].append({'name': entry.name,
                                      'reason': type(exc).__name__})
    return result
