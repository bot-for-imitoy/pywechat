'''
pyweixin.linux.collections
==========================
收藏面板操作（对应 Windows `Collections.*`）。

Windows 流程（Qt UI 两侧一致，照搬）：

* `cardLink_to_url`：收藏里逐条**右键 -> 「复制链接」-> 读剪贴板**；
  `delete=True` 再右键删除（**破坏性**：删收藏卡）。
* `save_files`：收藏文件条目**右键 -> 「复制」-> `save_pasted_file`**（已真机
  验证过的剪贴板文件读取）落盘到目标目录。

实现复用已验证原语：右键菜单驱动（`menu.open_message_menu`/`click`）、
`SystemSettings.save_pasted_file`（BL-3 真机验证过）。

安全（老板批示 2026-12-03）：`delete=True` 删除收藏卡 = 破坏性 —— **真机只用
delete=False**；删除分支由单测覆盖，真机执行需人工明确授权。

**live-deferred**：收藏面板当晚无法打开（UI 输入层故障，PORTING-INVENTORY
Round log 10）；实现按 Windows 源 + 已验证原语组合，整链真机验证顺延。
'''
from __future__ import annotations

import re
import time
from typing import Optional

from . import menu
from .system import SystemSettings

__all__ = ['CollectionsError', 'collection_rows', 'cardLink_to_url', 'save_files']


class CollectionsError(RuntimeError):
    """收藏流程失败（面板/条目/菜单项找不到）。"""


#: 收藏条目右侧的时间戳尾巴（Windows 用 Article_Timestamp_pattern 提取）
_TS_TAIL = re.compile(r'((?:\d{2,4}[年\-/])?\d{1,2}[月\-/]\d{1,2}日?(?:\s*\d{1,2}:\d{2})?)\s*$')


def collection_rows(rt) -> list:
    """收藏面板里的条目元素列表（`list` 的 children，带真实几何的行）。

    找不到收藏列表抛 CollectionsError（调用方先确保收藏面板已开，
    如 `Navigator.open_collections`）。"""
    els = [e for e in rt.app_elements() if e.is_visible()]
    for e in els:
        if (getattr(e, 'role', '') or '').lower() != 'list':
            continue
        rr = e.rectangle()
        if rr.width <= 0:
            continue
        try:
            kids = e.children()
        except Exception:
            continue
        rows = [k for k in kids
                if (k.window_text() or '').strip() and k.rectangle().width > 0]
        if rows and rr.left > 240:        # 收藏内容区（不是会话列表）
            return rows
    raise CollectionsError('找不到收藏列表（面板是否已打开？）')


def _row_timestamp(name: str) -> str:
    m = _TS_TAIL.search(name or '')
    return m.group(1) if m else ''


def cardLink_to_url(rt, number: int = 5, delete: bool = False,
                    scroll_delay: float = 0.15, load_delay: float = 0.5,
                    is_maximize=None, close_weixin=None) -> dict:
    """获取收藏里卡片链接的 url（对应 Windows `Collections.cardLink_to_url`）。

    逐行右键 -> 「复制链接」（菜单里没有该项的行自动跳过）-> 读剪贴板。
    返回 ``{url: 标题}``（Windows 同形：url 为 key）。

    `delete=True` 会**真删收藏卡**（破坏性，真机禁用；分支由单测覆盖）。
    """
    rows = collection_rows(rt)
    links: dict = {}
    copied = 0
    for row in rows:
        if copied >= int(number):
            break
        items = menu.open_message_menu(rt, row)
        names = [i.name.strip() for i in items]
        copy = next((i for i in items if i.name.strip() in ('复制链接', '拷贝链接',
                                                            '复制网址')), None)
        if copy is None:
            menu.dismiss(rt)          # 不是链接卡：关菜单换下一行
            time.sleep(0.2)
            continue
        menu.click(rt, copy, allow_safe_only=False)
        time.sleep(max(0.1, load_delay))
        url = (rt.x11.clipboard_text_or_none() or '').strip()
        if delete:
            # 破坏性分支：右键 -> 删除 -> 确认（真机禁用，单测覆盖）
            items2 = menu.open_message_menu(rt, row)
            del_item = next((i for i in items2 if i.name.strip() in ('删除',
                                                                     '移除')), None)
            if del_item is not None:
                menu.click(rt, del_item, allow_safe_only=False)
                time.sleep(0.3)
                els = [e for e in rt.app_elements() if e.is_visible()]
                for e in els:
                    if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                            and (e.window_text() or '').strip() in ('确定', '删除', '移除'):
                        r = e.rectangle()
                        rt.x11.click(r.center.x, r.center.y)
                        break
                time.sleep(0.3)
        if url:
            title = _strip_timestamp(row.window_text() or '')
            links[url] = title
            copied += 1
    return links


def _strip_timestamp(text: str) -> str:
    return _TS_TAIL.sub('', (text or '')).strip()


def save_files(rt, number: int, target_folder: str = None,
               scroll_delay: float = 0.15, load_delay: float = 0.5,
               is_maximize=None, close_weixin=None) -> list:
    """保存收藏里的文件（对应 Windows `Collections.save_files`）。

    逐行右键 -> 「复制」-> `SystemSettings.save_pasted_file`（已验证的剪贴板
    文件读取）落盘。返回 ``[(时间戳, 文件名), ...]``（Windows 同形）。
    """
    import os
    if target_folder is not None and not os.path.isdir(target_folder):
        raise CollectionsError(f'所选路径不是文件夹: {target_folder}')
    if target_folder is None:
        target_folder = os.path.join(os.getcwd(), 'save_files收藏文件保存')
        os.makedirs(target_folder, exist_ok=True)
    rows = collection_rows(rt)
    saved = []
    taken = 0
    for row in rows:
        if taken >= int(number):
            break
        items = menu.open_message_menu(rt, row)
        copy = next((i for i in items if i.name.strip() == '复制'), None)
        if copy is None:
            menu.dismiss(rt)
            time.sleep(0.2)
            continue
        menu.click(rt, copy, allow_safe_only=False)
        time.sleep(max(0.1, load_delay))
        filename = SystemSettings.save_pasted_file(target_folder, x11=rt.x11)
        if filename:
            saved.append((_row_timestamp(row.window_text() or ''), filename))
            taken += 1
    return saved
