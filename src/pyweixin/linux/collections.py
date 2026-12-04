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

def _note_window(rt):
    """当前可见的笔记窗口 frame（标题含「笔记」）。"""
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() in ('frame', 'window') \
                and e.is_visible() and '笔记' in (e.window_text() or ''):
            return e
    return None


def open_note(rt, *, timeout: float = 8.0, poll: float = 0.3):
    """收藏 -> 左列表首项 -> 笔记窗口（对应 Windows `Navigator.open_note`）。

    真机链路未验证（当晚 UI 输入层故障）；结构按 Windows 源映射。"""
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
    rows = collection_rows(rt)
    if not rows:
        raise CollectionsError('收藏列表为空，无法新建笔记')
    first = rows[0]
    fr = first.rectangle()
    rt.x11.click(fr.center.x, fr.center.y, count=2)   # Windows: 首项 click
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        win = _note_window(rt)
        if win is not None:
            return win
        time.sleep(poll)
    raise CollectionsError('点收藏首项后笔记窗口未出现')


def take_notes(rt, text: str = None, files: list = None,
               share_moments: bool = False, is_maximize=None,
               close_weixin=None, *, timeout: float = 10.0) -> dict:
    """新建微信笔记（对应 Windows `Collections.take_notes`）。

    流程与 Windows 一致：笔记窗编辑区写文本 -> 文件走剪贴板 Ctrl+V ->
    **Ctrl+S 保存**。`share_moments=True` = 发朋友圈（**破坏性**），按老板批示
    显式 NotImplementedError（不静默、不真机）。

    ⚠ 真机验证注意事项：保存会在老板的笔记里**留下一条新笔记**（状态改变），
    演练需人工授权；live-deferred。
    """
    if share_moments:
        raise NotImplementedError(
            '[pyweixin.linux] take_notes(share_moments=True) = 发朋友圈（破坏性），'
            '按老板批示不做；需人工明确授权后再实现')
    from .system import SystemSettings as SS
    win = open_note(rt, timeout=timeout)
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
        raise CollectionsError('笔记窗口里找不到编辑区')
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
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() == '关闭' and e.is_visible():
            r = e.rectangle()
            wr = win.rectangle()
            if wr.left <= r.left < wr.right and wr.top <= r.top < wr.bottom:
                rt.x11.click(r.center.x, r.center.y)
                time.sleep(0.5)
                return


# --------------------------------------------------------------------------- #
# 公众号文章链接（对应 Windows `Collections.collect_offAcc_articles`）
# --------------------------------------------------------------------------- #

def collect_article_links(rt, number: int = 5, delay: float = 1.5) -> dict:
    """对当前可见的文章卡片逐个右键「复制链接」-> 剪贴板读 url。

    与 `cardLink_to_url` 同一复制链接模式（真机验证过的菜单+剪贴板原语）。
    返回 ``{url: 标题}``。**只读**（不点收藏/关注）。"""
    rows = collection_rows(rt)
    links: dict = {}
    copied = 0
    for row in rows:
        if copied >= int(number):
            break
        items = menu.open_message_menu(rt, row)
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

    ⚠ **部分实现**：文章链接采集（`collect_article_links`）已按复制链接模式
    实现并单测；**打开公众号主页**那一步依赖 `Navigator.search_official_account`
    （planned：文章列表在 WeChatAppEx Web 容器内，需真机取证）——该步调用会
    抛出带可读原因的 NotImplementedError。注册表保持 planned。
    """
    from .auto import Navigator
    Navigator.search_official_account(name, load_delay=delay)   # planned: 会抛可读错误
    return collect_article_links(rt, number, delay)
