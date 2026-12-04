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
    """关窗（不保存语义的收尾）。先找窗内「关闭」按钮；找不到（如笔记窗的
    AT-SPI 为空名 0x0）则点标题栏右上角 X（2026-12-04 真机验证的坐标：
    右边缘 -17、顶 +20，仅当落在 win 矩形内才点）。"""
    wr = win.rectangle()
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() == '关闭' and e.is_visible():
            r = e.rectangle()
            if wr.left <= r.left < wr.right and wr.top <= r.top < wr.bottom:
                rt.x11.click(r.center.x, r.center.y)
                time.sleep(0.5)
                return
    if wr.width >= 500 and wr.height >= 300:
        # 标题栏 X：真机验证坐标（700x640 窗上 = 宽-27、顶+20；2026-12-04）
        rt.x11.click(wr.left + wr.width - 27, wr.top + 20)
        time.sleep(0.5)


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

    2026-12-04 follow-up 批补全 OA 打开步（`open_official_account` 列表模式
    列表导航——livepass 步骤7 取证路由）；链接抽取=右键「复制链接」+剪贴板
    （真机验证过的原语）。**只读**：不点文章正文、不关注、不收藏。"""
    open_official_account(rt, name, load_delay=delay)
    return collect_article_links(rt, number, delay,
                                 rows=official_account_article_rows(rt))


# -- 公众号打开（列表模式路由，Windows `Navigator.search_official_account`）-- #

def _session_folder_row(rt, title: str):
    """会话列表里的聚合行（如「公众号」文件夹行）。

    行文本形如 `公众号 [3条] …` / `公众号\n…`；精确前缀+分隔符匹配，
    「公众号交流群」这类会话不误配。"""
    pat = re.compile(r'^' + re.escape(title) + r'(\s|\[|$)')
    for e in rt.app_elements():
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


def _mode_button(rt):
    """公众号文件夹视图的列表/卡片切换按钮 -> (元素, 标签) 或 None。

    真机（2026-12-04 复验）：卡片态下标签是「列表模式」（点了进列表态）；
    列表态下标签变成「卡片模式」——**不能**再点（点了会退回卡片态）。"""
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button'):
            t = (e.window_text() or '').strip()
            if t in ('列表模式', '卡片模式') and e.is_visible():
                return e, t
    return None


def _oa_list(rt):
    """公众号文件夹视图里的 OA 列表（`[list] '公众号'`，「列表模式」下出现）。"""
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() != 'list':
            continue
        if (e.window_text() or '').strip() != '公众号':
            continue
        try:
            rr = e.rectangle()
        except Exception:
            continue
        if e.is_visible() and rr.width > 0:
            return e
    return None


def official_account_article_rows(rt) -> list:
    """公众号正文流（`[list] '消息'`）里的文章卡行（带真实几何）。

    卡片正文是 Web 渲染（name 常为空/仅时间）；无「复制链接」的行由
    `collect_article_links` 的菜单自证跳过。"""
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


def open_official_account(rt, name: str, *, load_delay: float = 1.5,
                          subscribe: bool = False,
                          timeout: float = 10.0) -> dict:
    """按名称打开公众号正文流（对应 Windows `Navigator.search_official_account`）。

    真机路由（2026-12-04 livepass 步骤7 取证）：会话列表「公众号」聚合行 ->
    公众号文件夹视图 -> 「列表模式」-> `[list] '公众号'` 的 OA 行**单击** ->
    右侧 `[list] '消息'` 文章流。Windows 走搜索窗；Linux 主搜索框对合成输入
    不出结果（livepass-7 取证），故走列表导航（B 级偏差，见注册表注）。

    :param subscribe: True=关注（账号状态改变）——按老板批示显式
        `NotImplementedError`，不静默执行。
    :return: ``{'opened': True, 'name': 命中行文本, 'oa_rows': n,
        'article_rows': m}``；找不到抛 `NoResultsError('查无此公众号!')`（Windows 同形）。
    """
    if subscribe:
        raise NotImplementedError(
            '[pyweixin.linux] search_official_account(subscribe=True) = 关注公众号'
            '（账号状态改变），按老板批示不做；需人工明确授权后再实现')
    from ..Errors import NoResultsError
    from . import contacts
    contacts._ensure_chat_view(rt)      # 聚合行只在「微信」会话视图里
    # 1) 「公众号」聚合行——会话行随新消息实时重排（坑#2）：点击-校验-重试
    folder = None
    entered = False
    for _attempt in range(3):
        folder = _session_folder_row(rt, '公众号')
        if folder is None:
            time.sleep(0.6)             # 行可能正在重排
            continue
        fr = folder.rectangle()
        rt.x11.click(fr.center.x, fr.top + 12)      # 标题区（行中心落预览区不切换）
        time.sleep(max(0.5, load_delay))
        if _mode_button(rt) is not None or _oa_list(rt) is not None:
            entered = True
            break
    if not entered:
        if folder is None:
            raise CollectionsError('会话列表里找不到「公众号」聚合行')
        raise CollectionsError('点「公众号」聚合行后未进入文件夹视图（3 次点击-校验重试）')
    # 2) 列表模式（按钮两种标签：「列表模式」=待切入；「卡片模式」=已在列表态）
    oa_list = _oa_list(rt)
    if oa_list is None:
        mb = _mode_button(rt)
        if mb is None:
            raise CollectionsError('公众号文件夹视图里找不到列表模式入口')
        btn, label = mb
        if label != '列表模式':
            raise CollectionsError('标签已是「卡片模式」（列表态）但没识别到 OA 列表')
        b = btn.rectangle()
        rt.x11.click(b.center.x, b.center.y)
        time.sleep(max(0.5, load_delay))
        oa_list = _oa_list(rt)
        if oa_list is None:
            raise CollectionsError('「列表模式」下没有出现 OA 列表')
    # 3) 命中 OA 行（精确名前缀+分隔符）——点击-校验-重试
    target = re.compile(r'^' + re.escape(name) + r'(\s|\[|$)')
    hit = None
    rows = []
    articles = []
    for _attempt in range(2):
        hit = None
        rows = []
        try:
            kids = oa_list.children()
        except Exception:
            kids = []
        for k in kids:
            text = (k.window_text() or '').strip()
            try:
                rr = k.rectangle()
            except Exception:
                continue
            if (getattr(k, 'role', '') or '').lower() != 'list item' \
                    or not text or rr.width <= 0:
                continue
            rows.append(k)
            if hit is None and target.match(text):
                hit = k
        if hit is None:
            break
        hr = hit.rectangle()
        rt.x11.click(hr.center.x, hr.top + 12)      # 标题区单击 -> 正文流
        deadline = time.monotonic() + min(timeout, 5.0)
        while time.monotonic() < deadline:
            articles = official_account_article_rows(rt)
            if articles:
                break
            time.sleep(0.4)
        if articles:
            break
    if hit is None:
        raise NoResultsError('查无此公众号!')
    return {'opened': True, 'name': (hit.window_text() or '')[:80],
            'oa_rows': len(rows), 'article_rows': len(articles)}
