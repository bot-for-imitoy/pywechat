'''
pyweixin.linux.moments
======================
朋友圈（对应 Windows `Moments.*`）。**编排层**：组合已验证原语
（文件对话框驱动 BL-2、剪贴板粘贴、`ColorMatch` 像素层、右键菜单驱动）。

Windows 流程照搬：

* `post_moments`：侧边栏「朋友圈」-> 发表按钮右键 -> 相册选择 -> 文件对话框
  （BL-2 已验证驱动）-> 发布面板粘贴文本 -> **ColorMatch 绿色发表键**。
* `like_posts`：滚动朋友圈 feed -> 解析帖子行 -> **ColorMatch 灰色省略号** ->
  菜单「赞」/评论。
* `dump_recent_posts`：只读滚动采集帖子行（名称/正文/时间启发式拆分）。

安全（老板批示）：**发表/点赞/评论 = 账号可见动作** —— `commit` 门：
`commit=False` 在最终「发表」/「赞」**之前**收手（单测钉死该坐标绝不被点）；
默认 `commit=True`（Windows 真发语义）。**live-deferred**（:99 归命名线）。
'''
from __future__ import annotations

import re
import time
from typing import Callable, Optional

from . import colormatch, menu
from .system import SystemSettings

__all__ = ['MomentsError', 'open_moments', 'post_moments', 'dump_recent_posts',
           'like_posts', 'parse_post_row']


class MomentsError(RuntimeError):
    """朋友圈流程失败（入口/面板找不到）。"""


#: 帖子行的启发式拆分：首行=昵称，尾行=时间，中间=正文（与 Windows parse_post 同思路）
_TIME_RE = re.compile(
    r'((?:今天|昨天|前天|\d{1,2}月\d{1,2}日|\d{4}年\d{1,2}月\d{1,2}日)'
    r'(?:\s*\d{1,2}:\d{2})?)\s*$')


def parse_post_row(text: str) -> dict:
    """帖子行文本 -> {name, content, time}（纯函数，可单测）。"""
    raw = (text or '').strip()
    m = _TIME_RE.search(raw)
    post_time = m.group(1) if m else ''
    body = _TIME_RE.sub('', raw).strip()
    lines = [ln for ln in body.split('\n') if ln.strip()]
    name = lines[0] if lines else ''
    content = '\n'.join(lines[1:]) if len(lines) > 1 else ''
    return {'name': name, 'content': content, 'time': post_time}


def open_moments(rt, *, timeout: float = 8.0, poll: float = 0.3):
    """打开朋友圈（对应 Windows `Navigator.open_moments` 的入口）。

    侧边栏「朋友圈」按钮（真机侧栏导航序列第 4 位，AT-SPI 名 '朋友圈'）。
    """
    from . import contacts
    contacts._ensure_chat_view(rt)
    els = [e for e in rt.app_elements() if e.is_visible()]
    entry = None
    for e in els:
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() == '朋友圈' and e.is_visible() \
                and e.rectangle().left < 250:
            entry = e
    if entry is None:
        raise MomentsError('找不到侧边栏「朋友圈」入口')
    r = entry.rectangle()
    rt.x11.move(r.center.x, r.center.y); time.sleep(0.3)
    rt.x11.click(r.center.x, r.center.y)
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        els = [e for e in rt.app_elements() if e.is_visible()]
        # 朋友圈视图判据：出现「发表」类按钮或 feed 容器（语义标记）
        for e in els:
            n = (e.window_text() or '').strip()
            if n in ('发表', '拍照', '这一刻...', '朋友圈') and e.is_visible() \
                    and e.rectangle().left > 240:
                return els
        time.sleep(poll)
    raise MomentsError('点「朋友圈」后视图未切换（无发表/拍照标记）')


def post_moments(rt, text: str = '', medias: list = None, *,
                 commit: bool = True, timeout: float = 10.0) -> dict:
    """发表朋友圈（对应 Windows `Moments.post_moments`）。

    链：发表按钮右键（Windows 的相册入口）-> 文件对话框装媒体（BL-2 驱动）->
    发布面板粘贴文本 -> ColorMatch 绿色发表键。**commit=False 在最终发表前
    收手**（单测钉死发表坐标绝不被点）。
    """
    els = open_moments(rt, timeout=timeout)
    post_btn = None
    for e in els:
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() in ('发表', '拍照这一刻...',
                                                        '这一刻...') and e.is_visible():
            post_btn = e
            break
    if post_btn is None:
        raise MomentsError('朋友圈视图里找不到发表/拍照按钮')
    # Windows：发表按钮右键 -> 菜单(相册选择) -> 文件对话框
    r = post_btn.rectangle()
    rt.x11.move(r.center.x, r.center.y); time.sleep(0.3)
    rt.x11.click(r.center.x, r.center.y, button=3)
    time.sleep(0.8)
    attached = 0
    for path in (medias or []):
        items = menu.list_items(timeout=1.5)
        pick = next((i for i in items if '相册' in i.name or '照片' in i.name
                     or '文件' in i.name), None)
        if pick is None:
            raise MomentsError(f'发表菜单里没有相册/照片入口：{[i.name for i in items]}')
        menu.click(rt, pick, allow_safe_only=False)
        time.sleep(0.8)
        from . import dialogs
        dialogs.choose_folder(rt, folder_of(path), filename=basename_of(path),
                              timeout=timeout)
        attached += 1
        # 重新打开菜单装下一个
        rt.x11.move(r.center.x, r.center.y); time.sleep(0.2)
        rt.x11.click(r.center.x, r.center.y, button=3)
        time.sleep(0.5)
    menu.dismiss(rt)          # 最后一轮菜单收掉
    time.sleep(0.4)
    # 发布面板：粘贴文本（CJK 必须剪贴板）
    if text:
        els = [e for e in rt.app_elements() if e.is_visible()]
        field = _find_publish_edit(els)
        if field is None:
            raise MomentsError('发布面板里找不到文本编辑区')
        fr = field.rectangle()
        rt.x11.click(fr.left + fr.width // 2, fr.top + fr.height // 2)
        time.sleep(0.3)
        rt.paste_text(text)
        time.sleep(0.3)
    if not commit:
        # 收手：关发布面板（取消/关闭），绝不点绿色发表键
        _cancel_publish(rt)
        return {'ok': True, 'committed': False, 'attached': attached,
                'note': '草稿已丢弃（未发表）'}
    rect = _publish_item_rect(rt)
    ok = colormatch.click_green_send_button(rt, rect)
    time.sleep(0.8)
    return {'ok': True, 'committed': True, 'attached': attached,
            'green_matched': ok, 'note': '已发表（真发）'}


def folder_of(path: str) -> str:
    import os
    return os.path.dirname(os.path.abspath(path)) or '/'


def basename_of(path: str) -> str:
    import os
    return os.path.basename(path)


def _find_publish_edit(els):
    best = None
    area = 0
    for e in els:
        if (getattr(e, 'role', '') or '').lower() not in ('text', 'entry',
                                                          'document'):
            continue
        rr = e.rectangle()
        a = rr.width * rr.height
        if a > area and rr.left > 240:
            best, area = e, a
    return best


def _publish_item_rect(rt):
    """发表按钮的矩形（ColorMatch 的探测锚点；Windows 用列表项矩形）。"""
    els = [e for e in rt.app_elements() if e.is_visible()]
    for e in els:
        n = (e.window_text() or '').strip()
        if n in ('发表', '发送') and (getattr(e, 'role', '') or '').lower() \
                in ('button', 'push button') and e.is_visible():
            return e.rectangle()
    from .platform.base import Rect
    return Rect(1200, 800, 200, 60)


def _cancel_publish(rt):
    els = [e for e in rt.app_elements() if e.is_visible()]
    for e in els:
        n = (e.window_text() or '').strip()
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and n in ('取消', '关闭', '收起') and e.is_visible():
            r = e.rectangle()
            rt.x11.click(r.center.x, r.center.y)
            time.sleep(0.5)
            return


#: 评论区占位行（帖子下挂的区块行，不是帖子）
_COMMENT_BLOCK_RE = re.compile(r'^(评论区|余下\d+条)$')

#: 朋友圈 feed 列表的 AT-SPI 名（独立『朋友圈』窗口内的 list 节点）
FEED_LIST_NAMES = ('朋友圈', 'Moments')


def _feed_list(rt):
    """『朋友圈』窗内的 feed 列表（list 节点——滚动/采集容器）。

    2026-12-04 livepass 步骤6 重导的选择器：feed 帖子行确实是 AT-SPI
    list items，但只存在于独立『朋友圈』窗口的 `list '朋友圈'` 之下。
    按 role='list' + 名字匹配取容器；主窗的会话/收藏(分类)/消息/公众号列表
    永不匹配。找不到返回 None。"""
    for e in rt.app_elements():
        if (getattr(e, 'role', '') or '').lower() != 'list':
            continue
        if (e.window_text() or '').strip() not in FEED_LIST_NAMES:
            continue
        if e.is_visible() and e.rectangle().width > 0:
            return e
    return None


def _feed_rows(rt) -> list:
    """feed 里的帖子行（list item，带真实几何、有名文本的行）。

    限定 `_feed_list` 容器的 children；无名封面横幅与其它窗口/面板的
    行（分类列表、会话列表等）永不混入。"""
    container = _feed_list(rt)
    if container is None:
        return []
    try:
        kids = container.children()
    except Exception:
        return []
    out = []
    for k in kids:
        try:
            if (getattr(k, 'role', '') or '').lower() != 'list item':
                continue
            if k.is_visible() and k.rectangle().width > 0 \
                    and (k.window_text() or '').strip():
                out.append(k)
        except Exception:
            continue
    return out


def dump_recent_posts(rt, recent: str = 'Today', number: int = None,
                      with_name: bool = False, save_detail: bool = False,
                      target_folder: str = None, is_maximize=None,
                      close_weixin=None) -> list:
    """只读采集朋友圈帖子（对应 Windows `Moments.dump_recent_posts`）。

    滚动采集可见帖（`history.collect_history` 同内核）；`save_detail` 存图
    需图片预览链路，未移植（显式报错）。"""
    if save_detail:
        raise NotImplementedError(
            '[pyweixin.linux] dump_recent_posts(save_detail=True) 需图片预览'
            '另存链路，未移植')
    from . import history as _h
    # 容器 = feed 的 list 节点（collect_history 读 children()、滚该矩形）。
    # 旧行为传 els[0]（一个行，无 children）-> 恒收集到空 -> 返回 []。
    container = _feed_list(rt)
    if container is None:
        return []
    names, _stats = _h.collect_history(rt, container,
                                       max_screens=max(1, (number or 10) // 3 + 1))
    # 滤掉「评论区」「余下N条」这类区块行（帖子的评论区占位，不是帖子）。
    # 注意真机行文本是单行拼接（'昵称 正文 时间'），parse 的 content/time
    # 可能为空——不能用 content/time 非空做判据（2026-12-04 复验实测教训）。
    parsed = [r for r in (parse_post_row(n) for n in names)
              if r['name'] and not _COMMENT_BLOCK_RE.match(r['name'].strip())]
    rows = parsed[-int(number):] if number else parsed
    return rows


def like_posts(rt, recent: str = 'Today', with_name: bool = False,
               number: int = None, callback: Callable = None,
               is_maximize=None, close_weixin=None, *,
               commit: bool = True) -> list:
    """给朋友圈点赞/评论（对应 Windows `Moments.like_posts`）。

    链：ColorMatch 灰省略号 -> 菜单「赞」；`callback(帖子文本)` 返回评论文本
    时走「评论」。**commit=False 在点「赞」之前收手**（单测钉死）。
    """
    results = []
    for row in _feed_rows(rt)[:int(number) if number else len(_feed_rows(rt))]:
        rect = row.rectangle()
        opened = colormatch.click_gray_ellipsis_button(rt, rect)
        time.sleep(0.6)
        items = menu.list_items(timeout=1.5)
        like_item = next((i for i in items if i.name.strip() in ('赞', '赞一下',
                                                                 'Like')), None)
        comment_text = (callback(row.window_text()) if callback else '') or ''
        comment_item = next((i for i in items if '评论' in i.name), None)
        if not commit:
            menu.dismiss(rt)
            results.append({'row': parse_post_row(row.window_text()),
                            'committed': False, 'gray_matched': opened})
            continue
        acted = {}
        if like_item is not None:
            menu.click(rt, like_item, allow_safe_only=False)
            acted['liked'] = True
            time.sleep(0.5)
        if comment_text and comment_item is not None:
            menu.click(rt, comment_item, allow_safe_only=False)
            time.sleep(0.5)
            rt.paste_text(comment_text)
            rt.x11.key('Return')
            acted['commented'] = True
        results.append({'row': parse_post_row(row.window_text()),
                        'committed': True, 'gray_matched': opened, **acted})
    return results


# --------------------------------------------------------------------------- #
# 好友朋友圈 / 笔记分享（对应 Windows `Moments.dump_friend_posts` /
# `like_friend_posts` / `post_notes`）
# --------------------------------------------------------------------------- #

def open_friend_moments(rt, friend: str, *, timeout: float = 10.0):
    """打开好友朋友圈（对应 Windows `Navigator.open_friend_moments`）。

    链：资料页（已验证）-> 「朋友圈」行 -> 好友 feed。"""
    from . import contacts
    els = contacts.open_profile_pane(rt, friend, timeout=timeout)
    row = None
    for e in els:
        if (e.window_text() or '').strip() == '朋友圈' and e.is_visible():
            row = e
    if row is None:
        raise MomentsError('资料页里找不到「朋友圈」入口行')
    r = row.rectangle()
    rt.x11.click(r.center.x, r.center.y)
    time.sleep(1.0)
    return _feed_rows(rt)


def _like_rows(rt, rows, callback, commit: bool) -> list:
    """对一组帖子行走灰省略号 -> 赞/评论（like_posts/like_friend_posts 共用）。"""
    results = []
    for row in rows:
        rect = row.rectangle()
        opened = colormatch.click_gray_ellipsis_button(rt, rect)
        time.sleep(0.6)
        items = menu.list_items(timeout=1.5)
        like_item = next((i for i in items if i.name.strip() in ('赞', '赞一下',
                                                                 'Like')), None)
        comment_text = (callback(row.window_text()) if callback else '') or ''
        comment_item = next((i for i in items if '评论' in i.name), None)
        if not commit:
            menu.dismiss(rt)
            results.append({'row': parse_post_row(row.window_text()),
                            'committed': False, 'gray_matched': opened})
            continue
        acted = {}
        if like_item is not None:
            menu.click(rt, like_item, allow_safe_only=False)
            acted['liked'] = True
            time.sleep(0.5)
        if comment_text and comment_item is not None:
            menu.click(rt, comment_item, allow_safe_only=False)
            time.sleep(0.5)
            rt.paste_text(comment_text)
            rt.x11.key('Return')
            acted['commented'] = True
        results.append({'row': parse_post_row(row.window_text()),
                        'committed': True, 'gray_matched': opened, **acted})
    return results


def dump_friend_posts(rt, friend: str, number: int, save_detail: bool = False,
                      target_folder: str = None, search_pages: int = None,
                      is_maximize=None, close_weixin=None) -> list:
    """采集好友朋友圈（对应 Windows `Moments.dump_friend_posts`）。

    返回 ``[{'内容','图片数量','视频数量','发布时间'}]``（Windows 同形；
    图/视频数量按行文本标记启发式计数，计不到为 0 —— 与 Windows 数子控件
    的差异已记录）。`save_detail` 需图片/视频预览另存链路，未移植（显式报错）。
    """
    if save_detail:
        raise NotImplementedError(
            '[pyweixin.linux] dump_friend_posts(save_detail=True) 需预览另存链路，未移植')
    rows = open_friend_moments(rt, friend)
    texts = [(r.window_text() or '') for r in rows][:int(number) if number else None]
    out = []
    for t in texts:
        p = parse_post_row(t)
        out.append({'内容': p['content'] or p['name'],
                    '图片数量': len(_IMG_MARK.findall(t)),
                    '视频数量': len(_VID_MARK.findall(t)),
                    '发布时间': p['time']})
    return out


_IMG_MARK = re.compile(r'\[?图片\]?')
_VID_MARK = re.compile(r'\[?视频\]?')


def like_friend_posts(rt, friend: str, number: int = None, callback=None,
                      search_pages: int = None, is_maximize=None,
                      close_weixin=None, *, commit: bool = True) -> list:
    """给好友朋友圈点赞/评论（对应 Windows `Moments.like_friend_posts`）。

    **点赞=账号可见动作**：commit=False 在点「赞」前收手（单测钉死）。"""
    rows = open_friend_moments(rt, friend)
    sel = rows[:int(number)] if number else rows
    return _like_rows(rt, sel, callback, commit)


def post_notes(rt, content: str = None, files: list = None, text: str = None,
               is_maximize=None, close_weixin=None, *,
               commit: bool = True, timeout: float = 12.0) -> dict:
    """新建笔记并分享到朋友圈（对应 Windows `Moments.post_notes`）。

    链：`take_notes`（已实现）-> 笔记窗「更多」->「分享到朋友圈」-> 发布面板
    -> ColorMatch 绿色发表。**分享=发朋友圈（账号可见动作）**：
    commit=False 在最终发表前收手（单测钉死）。"""
    from . import collections as _c
    made = _c.take_notes(rt, content, files)
    els = [e for e in rt.app_elements() if e.is_visible()]
    more = None
    for e in els:
        if (getattr(e, 'role', '') or '').lower() in ('button', 'push button') \
                and (e.window_text() or '').strip() in ('更多', 'More') and e.is_visible():
            more = e
    if more is None:
        raise MomentsError('笔记窗里找不到「更多」按钮')
    r = more.rectangle()
    rt.x11.move(r.center.x, r.center.y); time.sleep(0.3)
    rt.x11.click(r.center.x, r.center.y)
    time.sleep(0.8)
    items = menu.list_items(timeout=1.5)
    share = next((i for i in items if '朋友圈' in i.name or '分享' in i.name), None)
    if share is None:
        menu.dismiss(rt)
        raise MomentsError(f'「更多」菜单里没有分享到朋友圈：{[i.name for i in items]}')
    if not commit:
        menu.dismiss(rt)          # 不点分享 —— 发表链的第一步都不到达
        return {'ok': True, 'committed': False, 'note_saved': made.get('ok'),
                'note': '草稿已存笔记，未分享朋友圈'}
    menu.click(rt, share, allow_safe_only=False)
    time.sleep(1.0)
    if text:
        els = [e for e in rt.app_elements() if e.is_visible()]
        field = _find_publish_edit(els)
        if field is not None:
            fr = field.rectangle()
            rt.x11.click(fr.left + fr.width // 2, fr.top + fr.height // 2)
            time.sleep(0.3)
            rt.paste_text(text)
    rect = _publish_item_rect(rt)
    ok = colormatch.click_green_send_button(rt, rect)
    time.sleep(0.8)
    return {'ok': True, 'committed': True, 'green_matched': ok,
            'note': '已分享到朋友圈（真发）'}


def activate_moments_list(rt, moments_list=None) -> None:
    """激活朋友圈列表以便按键遍历（对应 Windows `Tools.activate_momentsList`）。

    与 activate_chatHistoryList 同款：点列表置焦 + Home。"""
    rows = moments_list if moments_list is not None else _feed_rows(rt)
    if not rows:
        raise MomentsError('朋友圈列表为空（feed 未加载？）')
    r = rows[0].rectangle()
    rt.x11.click(r.center.x, r.center.y)
    time.sleep(0.2)
    rt.x11.key('Home')


def is_sns_at_bottom(rt, listview=None, listitem=None) -> bool:
    """朋友圈是否滚到底（对应 Windows `Tools.is_sns_at_bottom`）。

    Windows：下一项是空文本的 `AlbumBaseCell` 即到底。Linux 无 class_name，
    语义等价：滚动一步后**首项不变**（与 `Tools.is_scrollable` 同判据）。
    """
    rows = _feed_rows(rt)
    if not rows:
        return True
    first_before = (rows[0].window_text() or '')
    rr = rows[0].rectangle()
    rt.x11.scroll(rr.center.x, rr.center.y, -3)      # 向下滚
    time.sleep(0.6)
    rows2 = _feed_rows(rt)
    if not rows2:
        return True
    first_after = (rows2[0].window_text() or '')
    return first_after == first_before
