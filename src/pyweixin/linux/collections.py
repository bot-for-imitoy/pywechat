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

import os
import re
import time

from ..platform.base import Rect
from typing import Optional

from . import menu
from .system import SystemSettings

__all__ = ['CollectionsError', 'collection_rows', 'cardLink_to_url', 'save_files']


class CollectionsError(RuntimeError):
    """收藏流程失败（面板/条目/菜单项找不到）。"""


#: 收藏条目右侧的时间戳尾巴（Windows 用 Article_Timestamp_pattern 提取）
_TS_TAIL = re.compile(r'((?:\d{2,4}[年\-/])?\d{1,2}[月\-/]\d{1,2}日?(?:\s*\d{1,2}:\d{2})?)\s*$')


#: 左侧栏/列表栏固定 240 宽（会话列表、收藏分类列表）；内容区列表明显更宽。
#: 用宽度做判据：真机内容区 927、假件 800，240 宽的面板永不匹配。
_SIDE_PANEL_MAX_WIDTH = 300

#: 已知**非**收藏内容区的列表名（黑名单，2026-12-04 实测全集）：朋友圈
#: feed（独立窗 438 宽）与聊天消息列表（727–927 宽）都会以宽度漏过纯几何
#: 过滤；会话/通讯录/公众号列表同理。收藏内容区列表的名字**不稳定**
#: （''/'收藏'/选中分类名 都见过），故用排除法而非白名单。
_NON_COLLECTION_LIST_NAMES = ('朋友圈', 'Moments', '消息', '会话',
                              '通讯录', '公众号')


def collection_rows(rt) -> list:
    """收藏面板**内容区**的条目元素列表（`list` 的 children，带真实几何的行）。

    判据（2026-12-04 livepass 步骤3/4/5 缺陷修复，两轮实测定型）：
    可见 `list` + 宽列表（>300，排除左侧 240 宽的分类/会话面板）+ 非黑名单
    名（排除朋友圈 feed / 聊天消息等其它窗口列表）。缺陷史：误取分类行
    （row[0]='全部收藏'）→ 纯宽度会被 438 宽的 feed 列表漏过 → 内容列表
    名字又不稳定（''/'收藏'/分类名），白名单不可行。
    找不到收藏列表抛 CollectionsError（调用方先确保收藏面板已开，
    如 `Navigator.open_collections`）。"""
    els = [e for e in rt.app_elements() if e.is_visible()]
    for e in els:
        if (getattr(e, 'role', '') or '').lower() != 'list':
            continue
        if (e.window_text() or '').strip() in _NON_COLLECTION_LIST_NAMES:
            continue
        rr = e.rectangle()
        if rr.width <= 0 or rr.left <= 240:
            continue
        if rr.width <= _SIDE_PANEL_MAX_WIDTH:   # 左侧 240 宽面板（分类/会话）
            continue
        try:
            kids = e.children()
        except Exception:
            continue
        rows = [k for k in kids
                if (k.window_text() or '').strip() and k.rectangle().width > 0]
        if rows:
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


# --------------------------------------------------------------------------- #
# 笔记（对应 Windows `Collections.take_notes` / `save_notes`）
# --------------------------------------------------------------------------- #

class _XWindowHandle:
    """X 窗口句柄（xdotool 名字/几何）——AT-SPI frame 拿不到时的兜底。

    2026-12-04 follow-up 实测：笔记窗的 AT-SPI frame name 为空、extents
    惰性 0x0（坑#2 形态），只有 X 窗口名「笔记」可靠。"""

    def __init__(self, wid, name, rect):
        self.window_id = wid
        self._name = name
        self._rect = rect

    def window_text(self):
        return self._name

    def rectangle(self):
        return self._rect

    def is_visible(self):
        return True


def _note_window(rt):
    """当前可见的笔记窗（标题含「笔记」）。

    先走 AT-SPI frame；真机上该 frame 常为空名 0x0（坑#2），故兜底用
    xdotool 按 X 窗口名「笔记」查（700x640 编辑窗，>=500 宽过滤同名小窗）。"""
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() in ('frame', 'window') \
                and e.is_visible() and '笔记' in (e.window_text() or ''):
            return e
    return _x_note_window(rt)


def _x_note_window(rt):
    try:
        import subprocess
        out = subprocess.run(['xdotool', 'search', '--name', '笔记'],
                             capture_output=True, text=True, timeout=5)
        for wid in out.stdout.split():
            geo = subprocess.run(['xdotool', 'getwindowgeometry', wid],
                                 capture_output=True, text=True, timeout=5).stdout
            m = re.search(r'Position:\s*(\d+),(\d+).*?Geometry:\s*(\d+)x(\d+)',
                          geo, re.S)
            if m:
                x, y, w, h = map(int, m.groups())
                if w >= 500:
                    return _XWindowHandle(wid, '笔记', Rect(x, y, w, h))
    except Exception:
        pass
    return None


def _category_row(rt, name: str):
    """收藏页**左侧分类列表**里的分类行（240 宽面板内的 list item）。

    兼容两种形状：真机 `app_elements()` 是全节点平铺（行直接在其中）；
    假件只给顶层元素（行挂在 `list.children()` 下）。"""

    def _match(e):
        if (getattr(e, 'role', '') or '').lower() != 'list item':
            return False
        if (e.window_text() or '').strip() != name:
            return False
        try:
            rr = e.rectangle()
        except Exception:
            return False
        return e.is_visible() and rr.width > 0 and rr.left < 400 \
            and rr.width <= _SIDE_PANEL_MAX_WIDTH

    for e in rt.app_elements():
        if _match(e):
            return e
        try:
            for k in e.children():
                if _match(k):
                    return k
        except Exception:
            continue
    return None


def _new_note_window(rt, *, timeout: float = 10.0, poll: float = 0.3):
    """收藏页顶部「写笔记」-> **新建**笔记窗（空编辑器）。

    与 `open_note` 严格区分：open_note 打开**现存**笔记项（编辑器），而
    `take_notes` 是新建语义——用 open_note 会把老板的现存笔记覆盖掉
    （2026-12-04 gate #1 前安全修正，老板授权=create+delete 新笔记）。"""
    from . import contacts
    contacts._ensure_chat_view(rt)
    els = [e for e in rt.app_elements() if e.is_visible()]
    entry = None
    for e in els:
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() in ('收藏', 'Favorites',
                                                        '收藏夹'):
            entry = e
    if entry is None:
        raise CollectionsError('找不到侧边栏「收藏」入口')
    r = entry.rectangle()
    rt.x11.move(r.center.x, r.center.y)
    time.sleep(0.3)
    rt.x11.click(r.center.x, r.center.y)
    time.sleep(0.8)
    write_btn = None
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() == '写笔记' and e.is_visible():
            write_btn = e
    if write_btn is not None:
        wb = write_btn.rectangle()
        rt.x11.click(wb.center.x, wb.center.y)     # -> 新建笔记窗
    else:
        # 「写笔记」是 a11y 暗面（AT-SPI 无该节点，2026-12-04 实测）——
        # 真机截图坐标：左栏搜索框下方按钮 ≈ (355,155)
        rt.x11.click(355, 155)
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        win = _note_window(rt)
        if win is not None:
            return win
        time.sleep(poll)
    raise CollectionsError('点「写笔记」后新笔记窗未出现')


def open_note(rt, *, timeout: float = 8.0, poll: float = 0.3):
    """收藏 -> 「笔记」分类 -> 单击笔记项 -> 笔记窗（对应 Windows `Navigator.open_note`）。

    真机链路（2026-12-04 livepass 步骤3 取证、follow-up 批重映射）：
    侧边栏「收藏」-> 左分类列表**单击**「笔记」-> 内容区笔记项**单击** ->
    独立『笔记』编辑窗（700x640；标题栏 X 关闭 = 无保存丢弃）。
    旧映射（双击 collection_rows 首项）在 4.13.13.29 落在分类行/图片项上
    都不出窗——缺陷记录见 api-surface.json open_note 注。
    打开的是**笔记编辑窗**（现存笔记项）；“新建笔记”语义应走收藏页顶部
    「写笔记」按钮（本批未验证）。close-without-saving：点标题栏 X/取消，
    **不要** Ctrl+S。"""
    from . import contacts
    contacts._ensure_chat_view(rt)
    els = [e for e in rt.app_elements() if e.is_visible()]
    entry = None
    for e in els:
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() in ('收藏', 'Favorites',
                                                        '收藏夹') and e.is_visible():
            entry = e
    if entry is None:
        raise CollectionsError('找不到侧边栏「收藏」入口')
    r = entry.rectangle()
    rt.x11.move(r.center.x, r.center.y); time.sleep(0.3)
    rt.x11.click(r.center.x, r.center.y)
    time.sleep(0.8)
    # 点击-校验-重试：分类切换/行几何都可能慢半拍（坑#2），非笔记行绝不点
    # （点了链接卡会误开文章正文）。笔记项行名以「笔记」类型前缀开头（真机约定）。
    for _attempt in range(3):
        cat = _category_row(rt, '笔记')
        if cat is None:
            raise CollectionsError('收藏分类列表里找不到「笔记」分类')
        cr = cat.rectangle()
        rt.x11.click(cr.center.x, cr.center.y)      # 单击分类行（双击是旧映射的坑）
        time.sleep(0.8)
        rows = collection_rows(rt)
        t0 = time.monotonic()
        while rows and not (rows[0].window_text() or '').strip().startswith('笔记') \
                and time.monotonic() - t0 < 2.5:
            time.sleep(0.3)
            rows = collection_rows(rt)
        notes = [r for r in rows
                 if (r.window_text() or '').strip().startswith('笔记')]
        if not notes:
            continue                                # 分类没切过去：重试
        # 实测（2026-12-04）：个别笔记卡（长 URL/代码正文）单击/双击都不开窗
        # （3 个点击点全无响应），常规文本笔记 ~2s 开窗——故顺序试前 3 项
        row_wait = min(3.0, max(0.8, timeout / 2))
        for row in notes[:3]:
            fr = row.rectangle()
            rt.x11.click(fr.center.x, fr.center.y)  # 单击笔记项 -> 笔记窗
            t0 = time.monotonic()
            while time.monotonic() - t0 < row_wait:
                win = _note_window(rt)
                if win is not None:
                    return win
                time.sleep(poll)
    # 迟开兜底
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        win = _note_window(rt)
        if win is not None:
            return win
        time.sleep(poll)
    raise CollectionsError('单击笔记项后笔记窗口未出现')


def _save_notes_degraded(rt, target_folder: str = None) -> dict:
    """笔记导出——**Linux 降级实现（如实标注）**。

    Windows：清 favoriteTemp 缓存 -> 双击笔记行让客户端落 .htm -> Notes2MD 转
    全文 Markdown。Linux 4.13 无 .htm 缓存（笔记在 favorite.db(SQLite)，实测
    **加密**：`file is not a database`）；编辑器 a11y 文本在 Xfce 上**未能可靠
    验证**（开窗链路 2026-12-07 两次失败）。故本函数导出**行摘要降级版**：
    笔记列表行名（客户端给的首行摘要）逐条落 Markdown，供检索/索引用。
    显式 target_folder（防静默批处理，与 export_* 同一安全约定）。

    返回 `{'saved': [路径], 'count': n, 'degraded': True}`。"""
    from .exporter import ExportTargetError
    if not target_folder:
        raise ExportTargetError('[bad_target] 必须显式指定 target_folder（防静默批处理）')
    import os as _os
    if not _os.path.isdir(target_folder):
        raise ExportTargetError(f'[bad_target] 目标不是文件夹: {target_folder!r}')
    from . import contacts
    try:
        contacts._ensure_chat_view(rt)      # 视图复位（尽力而为）
    except Exception:
        pass
    entry = None
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() in ('收藏', 'Favorites', '收藏夹') \
                and e.is_visible():
            entry = e
    if entry is not None:
        r = entry.rectangle()
        rt.x11.click(r.center.x, r.center.y)
        time.sleep(0.8)
    if not _category_row(rt, '笔记'):
        raise CollectionsError('找不到「笔记」分类')
    rows = collection_rows(rt)
    import datetime
    now = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
    lines = ['# 笔记摘要导出（降级版）', '',
             '> Linux 4.13 无 .htm 缓存（favorite.db 加密），此处导出列表行的',
             '> 首行摘要（客户端渲染文本），**非全文**。生成: ' + now,
             '']
    for i, r in enumerate(rows, 1):
        lines.append(f'{i}. {(r.window_text() or "").strip()}')
    path = _os.path.join(target_folder, 'notes-summary.md')
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return {'saved': [path], 'count': len(rows), 'degraded': True}


def take_notes(rt, text: str = None, files: list = None,
               share_moments: bool = False, is_maximize=None,
               close_weixin=None, *, timeout: float = 10.0) -> dict:
    """新建微信笔记（对应 Windows `Collections.take_notes`）。

    流程与 Windows 一致：笔记窗编辑区写文本 -> 文件走剪贴板 Ctrl+V ->
    **Ctrl+S 保存**。`share_moments=True` = 发朋友圈（**破坏性**），按老板批示
    显式 NotImplementedError（不静默、不真机）。

    ⚠ 保存会在老板的笔记里**留下一条新笔记**（状态改变）——2026-12-04
    老板授权（"允许笔记"）：gate #1 = create + delete 新笔记全流程。
    """
    if share_moments:
        raise NotImplementedError(
            '[pyweixin.linux] take_notes(share_moments=True) = 发朋友圈（破坏性），'
            '按老板批示不做；需人工明确授权后再实现')
    from .system import SystemSettings as SS
    win = _new_note_window(rt, timeout=timeout)   # 新建语义：不碰现存笔记
    els = [e for e in rt.app_elements() if e.is_visible()]
    # 编辑区：笔记窗里最大的 text/entry（Windows 用 auto_id xeditorInputId）
    field = None
    best = 0
    wr = win.rectangle()
    for e in els:
        if (getattr(e, 'role', '') or '').lower() not in ('text', 'entry', 'document'):
            continue
        rr = e.rectangle()
        area = rr.width * rr.height
        inside = (wr.left <= rr.left and rr.right <= wr.right
                  and wr.top <= rr.top and rr.bottom <= wr.bottom)
        if inside and area > best:
            field, best = e, area
    if field is None:
        # 笔记编辑区是 a11y 暗面（AT-SPI 无 text 节点，2026-12-04 实测）——
        # 几何兜底：点工具栏下方的编辑区（700x640 窗内 ≈ (宽/3, 顶+200)）
        rt.x11.click(wr.left + wr.width // 3, wr.top + 200)
    else:
        fr = field.rectangle()
        rt.x11.click(fr.left + fr.width // 2, fr.top + fr.height // 2)
    time.sleep(0.3)
    if text:
        rt.paste_text(text)                 # CJK 走剪贴板（真机教训）
    for path in (files or []):
        SS.copy_file_to_clipboard(path, x11=rt.x11)   # 已验证原语
        time.sleep(0.2)
        rt.x11.key('ctrl+v')
        time.sleep(0.5)
    rt.x11.key('ctrl+s')                    # 保存（Windows 同）
    time.sleep(0.8)
    return {'ok': True, 'text': bool(text), 'files': len(files or []),
            'note': '已保存笔记（真机会在笔记列表留下新条目）'}


def save_notes(rt, number: int, target_folder: str = None,
               scroll_delay: float = 0.1, load_delay: float = 1.5,
               is_maximize=None, close_weixin=None, *, timeout: float = 12.0) -> list:
    """把收藏内的笔记导出为 Markdown（对应 Windows `Collections.save_notes`）。

    流程与 Windows 一致：清 favoriteTemp 缓存 -> 双击笔记行 -> 笔记窗缓存落盘 ->
    `Notes2MD.export_weixin_note` 转 md -> 关窗。返回 ``[时间戳, ...]``
    （Windows 同形）。
    """
    import os
    import shutil
    from .system import SystemSettings as SS

    if target_folder is not None and not os.path.isdir(target_folder):
        raise CollectionsError(f'所选路径不是文件夹: {target_folder}')
    if target_folder is None:
        target_folder = os.path.join(os.getcwd(), 'save_notes笔记导出')
    os.makedirs(target_folder, exist_ok=True)
    # favoriteTemp：where_favoriteTemp_folder 同语义（business/favorite/temp）
    fav = _favorite_temp(rt)
    saved = []
    taken = 0
    for row in collection_rows(rt):
        if taken >= int(number):
            break
        ts = _row_timestamp(row.window_text() or '')
        out_dir = os.path.join(target_folder, str(taken + 1))
        os.makedirs(out_dir, exist_ok=True)
        SS.clear_folder_with_powershell(out_dir)
        SS.clear_folder_with_powershell(fav)
        rr = row.rectangle()
        rt.x11.click(rr.center.x, rr.center.y, count=2)   # 双击开笔记
        t0 = time.monotonic()
        win = None
        while time.monotonic() - t0 < timeout:
            win = _note_window(rt)
            if win is not None:
                break
            time.sleep(0.3)
        if win is None:
            continue                      # 不是笔记行 -> 跳过
        time.sleep(max(0.2, load_delay))
        # 缓存 -> output_dir -> md
        for item in os.listdir(fav):
            src = os.path.join(fav, item)
            shutil.copy2(src, out_dir, follow_symlinks=False)
        md_name = (ts or f'note{taken + 1}') + '.md'
        try:
            _export_note(out_dir, md_name=md_name)
            saved.append(ts or f'note{taken + 1}')
            taken += 1
        except Exception as exc:
            saved.append(f'error: {type(exc).__name__}')
        # 关笔记窗
        _close_window(rt, win)
    ok = [x for x in saved if not str(x).startswith('error:')]
    if not ok:
        # Linux 4.13 无 .htm 缓存 -> Notes2MD 必空（favorite.db 加密、编辑器
        # 文本未可靠验证）；降级导出行摘要（如实标注 degraded=True）
        _save_notes_degraded(rt, target_folder)
        saved = ['degraded-summary']
    return saved


def _export_note(resource_dir: str, md_name: str = 'Notes.md') -> str:
    """Notes2MD 导出（需 bs4；缺依赖时错误清晰）。独立成函数便于测试注入。"""
    from ..Notes2MD import export_weixin_note
    return export_weixin_note(resource_dir, md_name=md_name)


def _favorite_temp(rt) -> str:
    """收藏预览缓存目录（对应 Tools.where_favoriteTemp_folder）：
    <账号>/business/favorite/temp。"""
    import os
    from . import paths as _paths
    acct = _paths.resolve()
    if acct is None:
        raise CollectionsError('找不到微信数据目录')
    base = getattr(acct, 'root', None) or getattr(acct, 'path', None)
    fav = os.path.join(str(base), 'business', 'favorite', 'temp')
    os.makedirs(fav, exist_ok=True)
    return fav


def _close_window(rt, win) -> None:
    """关窗（不保存语义的收尾）。优先级（2026-12-06 Xfce 真机教训重排）：
    1) 窗内「关闭」按钮（a11y 可见时最精准）；
    2) **WM_DELETE**：对具名 X 窗发 WM_DELETE（`xdotool windowclose`）——真
       窗口管理器下最可靠（xfwm4 装饰使标题栏 X 偏出客户端框 ~78px，坐标
       兜底失效，实测 windowclose 即时生效）。只动**具名**窗；无名 Qt 伴生
       窗绝不动（#28 触发源，老板批示）；
    3) 标题栏 X 坐标兜底（裸 Xvfb 无装饰时可用；有 WM 时脆弱）。"""
    wr = win.rectangle()
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() == '关闭' and e.is_visible():
            r = e.rectangle()
            if wr.left <= r.left < wr.right and wr.top <= r.top < wr.bottom:
                rt.x11.click(r.center.x, r.center.y)
                time.sleep(0.5)
                return
    if _wm_delete(win):
        time.sleep(0.5)
        return
    if wr.width >= 500 and wr.height >= 300:
        # 坐标兜底（仅裸 X 无装饰时可靠；真机验证坐标：宽-27、顶+20）
        rt.x11.click(wr.left + wr.width - 27, wr.top + 20)
        time.sleep(0.5)


def _wm_delete(win) -> bool:
    """对具名 X 窗发 WM_DELETE（优雅关窗）。无名伴生窗/查不到窗时返回 False。"""
    try:
        import subprocess
        wid = getattr(win, 'window_id', None)
        name = (win.window_text() or '').strip()
        env = {'DISPLAY': os.environ.get('DISPLAY', ':99'), 'PATH': '/usr/bin:/bin'}
        if not wid and name:
            out = subprocess.run(['xdotool', 'search', '--name', name],
                                 capture_output=True, text=True, timeout=5, env=env)
            for cand in out.stdout.split():
                # 只关与句柄同尺寸的具名窗（排除同名小窗/伴生窗）
                geo = subprocess.run(['xdotool', 'getwindowgeometry', cand],
                                     capture_output=True, text=True, timeout=5, env=env).stdout
                m = re.search(r'Geometry:\s*(\d+)x(\d+)', geo)
                if m and abs(int(m.group(1)) - win.rectangle().width) <= 4 \
                        and abs(int(m.group(2)) - win.rectangle().height) <= 4:
                    wid = cand
                    break
        if not wid or not name:
            return False          # 无名窗绝不动
        subprocess.run(['xdotool', 'windowclose', str(wid)],
                       capture_output=True, timeout=5, env=env)
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# 公众号文章链接（对应 Windows `Collections.collect_offAcc_articles`）
# --------------------------------------------------------------------------- #

def collect_article_links(rt, number: int = 5, delay: float = 1.5,
                          rows: list = None) -> dict:
    """对当前可见的文章卡片逐个右键「复制链接」-> 剪贴板读 url。

    与 `cardLink_to_url` 同一复制链接模式（真机验证过的菜单+剪贴板原语）。
    返回 ``{url: 标题}``。**只读**（不点收藏/关注/文章正文）。

    :param rows: 文章卡行来源；默认 `collection_rows`（收藏页保存的卡片）。
        公众号正文流传 `official_account_article_rows(rt)`。"""
    if rows is None:
        rows = collection_rows(rt)
    links: dict = {}
    copied = 0
    for row in rows:
        if copied >= int(number):
            break
        try:
            items = menu.open_message_menu(rt, row)
        except Exception:
            continue        # Web 卡片可能弹不出菜单：与"菜单自证跳过"同语义
        copy = next((i for i in items if i.name.strip() in ('复制链接', '拷贝链接',
                                                            '复制网址')), None)
        if copy is None:
            menu.dismiss(rt)
            time.sleep(0.2)
            continue
        menu.click(rt, copy, allow_safe_only=False)
        time.sleep(max(0.1, delay))
        url = (rt.x11.clipboard_text_or_none() or '').strip()
        if url:
            links[url] = _strip_timestamp(row.window_text() or '')
            copied += 1
    return links


def collect_offAcc_articles(rt, name: str, number: int = 5, delay: float = 1.5,
                            is_maximize=None, close_weixin=None) -> dict:
    """获取公众号文章链接（对应 Windows `Collections.collect_offAcc_articles`）。

    2026-12-04 follow-up：OA 打开=通讯录「公众号、服务号」名单（仅已关注，
    见 `open_official_account`）；文章面=OA「私信」聊天窗的消息流（文章卡=聊
    天消息行）；链接抽取=右键「复制链接」+剪贴板（真机验证过的原语）。
    **只读**：不发消息、不点文章正文、不关注、不收藏。"""
    open_official_account(rt, name, load_delay=delay)
    rows = _open_official_chat(rt, name, load_delay=delay)
    return collect_article_links(rt, number, delay, rows=rows)


# -- 公众号打开（列表模式路由，Windows `Navigator.search_official_account`）-- #




def official_account_article_rows(rt) -> list:
    """OA 文章消息行（`[list] '消息'`，OA「私信」聊天窗或正文流）。

    文章卡=消息行（Web 渲染，name 常为空/仅时间）；无「复制链接」菜单的行
    由 `collect_article_links` 自证跳过。"""
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() != 'list':
            continue
        if (e.window_text() or '').strip() != '消息':
            continue
        try:
            rr = e.rectangle()
        except Exception:
            continue
        if not (e.is_visible() and rr.width > 0):
            continue
        try:
            kids = e.children()
        except Exception:
            continue
        return [k for k in kids
                if (getattr(k, 'role', '') or '').lower() == 'list item'
                and k.is_visible() and k.rectangle().width > 0]
    return []


def _sidebar_button(rt, names):
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() in names and e.is_visible():
            return e
    return None


def _flat_items(rt):
    """list item 平铺（真机 app_elements 已平铺；假件行挂在 list.children()）。"""
    out = []
    for e in rt.app_elements():
        out.append(e)
        try:
            out.extend(e.children())
        except Exception:
            pass
    return out


def _contacts_rows(rt) -> list:
    """「通讯录」列表的行（scoped：只取该 list 的 children）。

    2026-12-07 教训：通讯录管理窗的行也在 x<481（440），混进全量平铺会毒化
    分组界限计算（'全部(273)' 被当组界 -> OA 组算出 0 行）。"""
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() != 'list':
            continue
        if (e.window_text() or '').strip() not in ('通讯录', 'Contacts'):
            continue
        try:
            rr = e.rectangle()
        except Exception:
            continue
        if e.is_visible() and rr.width > 0 and rr.left < 481:
            try:
                return list(e.children())
            except Exception:
                return []
    return _flat_items(rt)          # 假件/兜底


def _contacts_section_row(rt, prefix: str):
    """通讯录列表里的分组行（如「公众号、服务号36」，行文本=名称+数量）。"""
    pat = re.compile(r'^' + re.escape(prefix) + r'\d*\s*$')
    for e in _contacts_rows(rt):
        if (getattr(e, 'role', '') or '').lower() != 'list item':
            continue
        text = (e.window_text() or '').strip()
        if not pat.match(text):
            continue
        try:
            rr = e.rectangle()
        except Exception:
            continue
        if e.is_visible() and rr.width > 0 and rr.left < 481:
            return e
    return None


def official_account_rows(rt) -> list:
    """通讯录「公众号、服务号」分组展开后的 OA 行（行名=OA 名，无后缀）。

    只取该分组行**下方**的有名 54px 行（字母分组头是 36px 空名，排除；
    联系人等其它分组行不在其下方）。"""
    sec = _contacts_section_row(rt, '公众号、服务号')
    if sec is None:
        return []
    stop = sec.rectangle().top
    items = []
    for e in _contacts_rows(rt):
        if (getattr(e, 'role', '') or '').lower() != 'list item':
            continue
        text = (e.window_text() or '').strip()
        try:
            rr = e.rectangle()
        except Exception:
            continue
        if e.is_visible() and rr.width > 0 and rr.left < 481:
            items.append((e, text, rr))
    # 组的下界 = 下一个分组行（36px 高、有名）的位置：分组行之间才是本组
    # 的 OA 行。折叠态下联系人组的 54px 行紧随其后，必须排除（2026-12-04
    # 实测：联系人里也有「河北经贸大学」，曾被误当第二个同名 OA）。
    limit = float('inf')
    for _e, text, rr in items:
        if rr.top > stop and rr.height <= 40 and text:
            limit = min(limit, rr.top)
    out = []
    seen = set()
    for e, text, rr in items:
        if rr.top > stop and rr.top < limit and rr.height >= 50 and text:
            key = (text, rr.left, rr.top)   # 同名同矩形=虚拟列表渲染残影
            if key in seen:
                continue
            seen.add(key)
            out.append(e)
    return out


def open_official_account(rt, name: str, *, load_delay: float = 1.5,
                          subscribe: bool = False,
                          timeout: float = 10.0) -> dict:
    """按名称打开公众号资料页（对应 Windows `Navigator.search_official_account`）。

    Linux 路由（2026-12-04 follow-up v2，老板指定）：侧边栏「通讯录」->
    「公众号、服务号」分组行 -> OA 名单**精确名**单击 -> OA 资料页（含
    「查看历史消息」/「私信」入口）。

    与 Windows 的差异（如实入档）：
    * Windows 走搜索窗，可打开**未关注**公众号（subscribe=True 可顺手关注）；
      Linux 此路由**只覆盖已关注 OA**（通讯录分组名单=已关注），未关注的
      打不开——subscribe 仍显式 NotImplementedError（关注=账号状态改变）。
    * 匹配语义：**精确名**（行名无后缀）；同名多行 = 歧义 -> `CollectionsError`
      （列出候选）；查无 -> `NoResultsError('查无此公众号!')`（Windows 同形）。
    * 返回读取 dict（Windows 返回窗句柄）。

    行点击-校验-重试：名单行可能因分组折叠/展开换位（坑#2）。"""
    if subscribe:
        raise NotImplementedError(
            '[pyweixin.linux] search_official_account(subscribe=True) = 关注公众号'
            '（账号状态改变），按老板批示不做；需人工明确授权后再实现')
    from ..Errors import NoResultsError
    from . import contacts
    contacts._ensure_chat_view(rt)
    entry = _sidebar_button(rt, ('通讯录', 'Contacts', '通訊錄'))
    if entry is None:
        raise CollectionsError('找不到侧边栏「通讯录」入口')
    r = entry.rectangle()
    rt.x11.move(r.center.x, r.center.y)
    time.sleep(0.3)
    rt.x11.click(r.center.x, r.center.y)
    time.sleep(max(0.5, load_delay))
    entered = False
    for _attempt in range(3):
        if official_account_rows(rt):
            entered = True        # 组已展开：不再点分组行（再点会折叠）
            break
        sec = _contacts_section_row(rt, '公众号、服务号')
        if sec is None:
            time.sleep(0.6)
            continue
        sr = sec.rectangle()
        rt.x11.click(sr.center.x, sr.top + 12)      # 标题区单击展开
        time.sleep(max(0.5, load_delay))
    if not entered:
        raise CollectionsError('「公众号、服务号」分组展开后没有 OA 行（3 次重试）')
    from . import scrolling
    rows = official_account_rows(rt)
    matches = [k for k in rows
               if (k.window_text() or '').strip() == name]
    # 名单是虚拟列表（36 个 OA 只渲染首屏约 9 行）：没命中就向下滚几屏找
    scrolls = 0
    while not matches and scrolls < 6 and rows:
        try:
            scrolling.scroll_by(rt, rows[-1], -3)   # 向下翻
        except Exception:
            break
        time.sleep(0.5)
        scrolls += 1
        rows = official_account_rows(rt)
        matches = [k for k in rows
                   if (k.window_text() or '').strip() == name]
    if len(matches) > 1:
        cands = ', '.join(sorted({(k.window_text() or '').strip()
                                  for k in matches}))
        raise CollectionsError(f'公众号名不唯一（{len(matches)} 个同名行）: {cands}')
    if not matches:
        raise NoResultsError('查无此公众号!')
    hit = matches[0]
    hr = hit.rectangle()
    rt.x11.click(hr.center.x, hr.top + 12)          # 标题区单击 -> 资料页
    deadline = time.monotonic() + timeout
    opened = False
    while time.monotonic() < deadline:
        if _sidebar_button(rt, ('查看历史消息',)) is not None \
                or _official_chat_entry(rt) is not None:
            opened = True
            break
        time.sleep(0.4)
    return {'opened': opened, 'name': name,
            'oa_rows': len(rows), 'followed_only': True}


def _official_chat_entry(rt):
    """OA 资料页里的「私信」按钮（点击 -> OA 聊天窗，只读导航）。"""
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() == '私信' and e.is_visible():
            return e
    return None


def _history_entry(rt):
    """OA 资料页里的「查看历史消息」按钮（点击 -> OA 主页窗，其内有「私信」）。"""
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() == '查看历史消息' \
                and e.is_visible():
            return e
    return None


def _open_official_chat(rt, name: str, *, load_delay: float = 1.5,
                        timeout: float = 10.0) -> list:
    """OA 资料页 -> 「查看历史消息」（OA 主页窗）->「私信」-> OA 聊天窗
    （文章消息流）。只读（不发消息）。2026-12-04 实测：「私信」在主页窗里，
    不在内联资料页——先开主页窗再找。

    返回文章行（`official_account_article_rows`）。"""
    entry = None
    deadline = time.monotonic() + timeout
    hist_clicked = False
    while time.monotonic() < deadline:
        entry = _official_chat_entry(rt)
        if entry is not None:
            break
        hist = _history_entry(rt)
        if hist is not None and not hist_clicked:
            hr = hist.rectangle()
            rt.x11.click(hr.center.x, hr.center.y)   # -> OA 主页窗
            hist_clicked = True
            time.sleep(max(0.8, load_delay))
        elif hist_clicked and _click_sini_by_geometry(rt):
            time.sleep(max(0.8, load_delay))
        else:
            time.sleep(0.5)
    if entry is None and not _official_chat_rows_ready(rt):
        raise CollectionsError('找不到「私信」入口（资料页/主页窗均未出现）')
    if entry is not None:
        er = entry.rectangle()
        rt.x11.click(er.center.x, er.center.y)
    deadline = time.monotonic() + timeout
    rows = []
    while time.monotonic() < deadline:
        rows = official_account_article_rows(rt)
        if rows:
            break
        time.sleep(0.5)
    return rows


def _official_chat_rows_ready(rt) -> bool:
    return bool(official_account_article_rows(rt))


def _click_sini_by_geometry(rt) -> bool:
    """「私信」几何兜底点击（只读导航）。

    「私信」按钮在 OA 主页窗（WeChatAppEx webview）里，AT-SPI 完全不暴露
    （2026-12-04 实测：窗无 a11y frame 内容）。真机取证的模板坐标：主页窗
    922x892 时「私信」中心 ≈ 窗内 (395,253)；窗尺寸不同时按比例缩放。
    找不到目标窗返回 False。"""
    try:
        import subprocess
        env = {'DISPLAY': os.environ.get('DISPLAY', ':99'), 'PATH': '/usr/bin:/bin'}
        out = subprocess.run(['xdotool', 'search', '--name', ''],
                             capture_output=True, text=True, timeout=5,
                             env=env)
        for wid in out.stdout.split():
            geo = subprocess.run(['xdotool', 'getwindowgeometry', wid],
                                 capture_output=True, text=True, timeout=5,
                                 env=env).stdout
            name = subprocess.run(['xdotool', 'getwindowname', wid],
                                  capture_output=True, text=True, timeout=5,
                                  env=env).stdout.strip()
            m = re.search(r'Position:\s*(-?\d+),(-?\d+).*?Geometry:\s*(\d+)x(\d+)',
                          geo, re.S)
            if not m:
                continue
            x, y, w, h = map(int, m.groups())
            # OA 主页窗模板：922x892（主窗 1230x880、聊天窗 598x641 均不匹配）
            if abs(w - 922) < 40 and abs(h - 892) < 40 and name == '微信':
                sx = x + int(395 * w / 922)
                sy = y + int(253 * h / 892)
                rt.x11.click(sx, sy)
                return True
    except Exception:
        pass
    return False
