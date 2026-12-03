'''
pyweixin.linux.media
====================
文件 / 图片发送。

两条路径：

1. **剪贴板**（默认）：文件走 ``text/uri-list``，图片走 ``image/png``，再 ``Ctrl+V``。
   这是与 Windows ``CF_HDROP`` 最接近的做法。
2. **文件对话框**（备选）：点工具栏「发送文件」→ GTK portal 选择器 → 输入路径 → 回车。
   剪贴板路径失败（微信不认 ``text/uri-list``）时使用。

不管走哪条，都必须：

* 经过 `SafetyPolicy`（白名单 / 限速 / dry_run / 审计）；
* 发送前确认当前会话标题 == 目标（防开错人）；
* 借剪贴板前保存、发送后恢复；
* 发完**回读校验**（消息列表里出现对应文件名或 `[文件]`/`[图片]` 标记），
  没有出现就抛错，而不是"以为发出去了"。

失败语义（都对上层可读）：

===================== ============================================
异常                  场景
===================== ============================================
`MediaPathError`      路径不存在 / 是目录 / 不可读
`MediaTooLargeError`  超过微信单文件上限（默认 1 GiB）
`UnsupportedMediaError` 扩展名与调用的方法不匹配
`MediaStrategyError`  指定策略不可用（例如缺 xclip）
`MediaSendError`      粘贴/回车后回读不到，或微信弹「发送失败」
===================== ============================================
'''
from __future__ import annotations

import hashlib
import os
import time
from dataclasses import dataclass, field
from typing import Iterable, Optional, Sequence

from .clipboard import ClipboardGuard
from . import dialogs, menu

#: 微信单文件上限（官方 1 GiB）
MAX_FILE_BYTES = 1024 ** 3

IMAGE_EXTS = frozenset({'.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp'})
#: 免安装解码：图片统一按 PNG 之外的格式也走 uri-list（微信能识别扩展名）
PNG_EXTS = frozenset({'.png'})

#: 回读时用来判断"文件已发出"的标记
#: 文件卡片正文以 `文件\n<name>` 开头
FILE_MARKERS = ('文件', 'File', '[文件]', '[File]')
#: 图片卡片的正文（实测是**裸的 `图片`**，不是 `[图片]`）
IMAGE_MARKERS = ('图片', 'Image', 'Photo', '[图片]', '[Image]', '[Photo]')


class MediaError(RuntimeError):
    '''媒体发送相关错误的基类，`kind` 便于上层分支处理。'''

    kind = 'media_error'

    def __init__(self, message: str):
        super().__init__(f'[{self.kind}] {message}')

    def to_dict(self) -> dict:
        return {'kind': self.kind, 'message': str(self)}


class MediaPathError(MediaError, FileNotFoundError):
    kind = 'path'


class MediaTooLargeError(MediaError, ValueError):
    kind = 'too_large'


class UnsupportedMediaError(MediaError, ValueError):
    kind = 'unsupported'


class MediaStrategyError(MediaError, RuntimeError):
    kind = 'strategy'


class MediaSendError(MediaError, RuntimeError):
    kind = 'send_failed'


@dataclass(frozen=True)
class MediaItem:
    '''一个待发送的文件。'''

    path: str
    name: str
    size: int
    kind: str          # image / video / doc / archive / other
    ext: str

    def to_dict(self) -> dict:
        return {'name': self.name, 'size': self.size, 'kind': self.kind, 'ext': self.ext}


@dataclass(frozen=True)
class SendResult:
    '''一次媒体发送的结果。dry_run 时 `sent=False`。'''

    friend: str
    items: tuple[MediaItem, ...]
    strategy: str
    sent: bool
    verified: bool
    dry_run: bool
    note: str = ''

    def to_dict(self) -> dict:
        return {'friend': self.friend, 'strategy': self.strategy,
                'sent': self.sent, 'verified': self.verified,
                'dry_run': self.dry_run, 'note': self.note,
                'items': [i.to_dict() for i in self.items]}


def _kind_of(ext: str) -> str:
    from .files import KIND_BY_EXT
    return KIND_BY_EXT.get(ext, 'other')


def validate_paths(paths: Iterable[str], *, max_bytes: int = MAX_FILE_BYTES,
                   image_only: bool = False) -> list[MediaItem]:
    '''校验并规范化待发送文件。任何一项不合法立即抛错（不做部分发送）。'''
    items: list[MediaItem] = []
    seen: set[str] = set()
    for raw in paths:
        if not isinstance(raw, (str, os.PathLike)):
            raise MediaPathError(f'路径类型不支持：{type(raw)!r}')
        path = os.path.abspath(os.path.expanduser(str(raw)))
        if path in seen:
            continue
        seen.add(path)
        if not os.path.exists(path):
            raise MediaPathError(f'文件不存在：{path}')
        if os.path.isdir(path):
            raise MediaPathError(f'这是目录不是文件：{path}')
        if not os.access(path, os.R_OK):
            raise MediaPathError(f'文件不可读（权限）：{path}')
        size = os.path.getsize(path)
        if size == 0:
            raise MediaPathError(f'空文件无法发送：{path}')
        if size > max_bytes:
            raise MediaTooLargeError(
                f'文件超过微信上限 {max_bytes / 1024 ** 3:.1f} GiB：{os.path.basename(path)}')
        ext = os.path.splitext(path)[1].lower()
        if image_only and ext not in IMAGE_EXTS:
            raise UnsupportedMediaError(
                f'不是支持的图片格式（{", ".join(sorted(IMAGE_EXTS))}）：{os.path.basename(path)}')
        items.append(MediaItem(path=path, name=os.path.basename(path), size=size,
                               kind=_kind_of(ext), ext=ext))
    if not items:
        raise MediaPathError('没有可发送的文件')
    return items


def _looks_sent(messages: Sequence[dict], items: Sequence[MediaItem]) -> bool:
    """回读判定。

    实测（wechat 4.1.13.29）：
    * 文件卡片正文是 ``文件\n<文件名>\n<大小>\n微信电脑版``
    * 图片卡片正文是 **裸的 ``图片``**（没有方括号！）

    所以不能只按 ``[图片]`` 匹配，否则明明发出去了也会被判失败。
    """
    texts = [str(m.get('content', '') if isinstance(m, dict) else
                 getattr(m, 'content', '')).strip() for m in messages]
    names = [i.name for i in items]

    if any(n and any(n in t for t in texts) for n in names):
        return True
    if any(i.kind == 'image' for i in items):
        for t in texts:
            if t in IMAGE_MARKERS or t.startswith('[图片]') or t.startswith('[Image]'):
                return True
    for t in texts:
        if t.startswith('文件\n') or t in FILE_MARKERS or t.startswith('[文件]'):
            return True
    return False


def send(rt, friend: str, paths: Sequence[str], *, strategy: str = 'auto',
         image: bool = False, verify: bool = True,
         max_bytes: int = MAX_FILE_BYTES,
         settle: float = 1.2) -> SendResult:
    '''发送文件/图片的统一入口（媒体发送都走这里）。

    :param strategy: ``auto`` / ``clipboard`` / ``dialog``
    :param image: 是否按图片处理（决定用 image/png 还是 text/uri-list）
    '''
    policy = rt.config.policy
    # 白名单先拦：比文件校验更便宜，也避免"先读盘再拒绝"的噪音
    try:
        name = policy.allow.check(friend)
    except PermissionError as exc:
        policy.audit.record('send_media', friend, text='|'.join(str(p) for p in paths),
                            dry_run=policy.dry_run, ok=False, note=str(exc))
        raise
    items = validate_paths(paths, max_bytes=max_bytes, image_only=image)
    if not policy.dry_run:
        policy.rate.acquire()

    if policy.dry_run:
        policy.audit.record('send_media', name,
                            text='|'.join(i.path for i in items),
                            dry_run=True, ok=True, note=strategy)
        return SendResult(friend=name, items=tuple(items), strategy=strategy,
                          sent=False, verified=False, dry_run=True)

    rt.require_login()
    rt.open_chat(name)
    current = rt.current_chat()
    if current and current.strip() != name:
        raise MediaSendError(f'当前会话是 {current!r}，与目标 {name!r} 不一致，拒绝发送')

    policy.audit.record('send_media', name,
                        text='|'.join(i.path for i in items),
                        dry_run=False, ok=True, note=strategy)
    chosen = _choose_strategy(rt, strategy, items, image)
    with ClipboardGuard(rt.x11) as clip:
        try:
            if chosen == 'clipboard':
                _paste_via_clipboard(rt, items, image)
            else:
                _paste_via_dialog(rt, items)
            rt.key('Return')
            time.sleep(settle)
            rt.dismiss_error_dialog()
        finally:
            # 恢复剪贴板（只有原本是文本时才可能成功）
            if clip.restorable:
                rt.x11.restore_clipboard_text(clip.text)

    verified = False
    if verify:
        recent = rt.read_messages(10)
        verified = _looks_sent([m.__dict__ if hasattr(m, '__dict__') else m for m in recent],
                               items)
        if not verified:
            raise MediaSendError(
                f'粘贴并回车后没有在会话里看到 {[i.name for i in items]}，'
                f'可能是微信不接受 {strategy} 路径；可改用 strategy="dialog"')
    return SendResult(friend=name, items=tuple(items), strategy=chosen,
                      sent=True, verified=verified, dry_run=False)


def _choose_strategy(rt, requested: str, items, image: bool) -> str:
    if requested not in ('auto', 'clipboard', 'dialog'):
        raise MediaStrategyError(f'未知策略 {requested!r}（auto/clipboard/dialog）')
    if requested == 'dialog':
        return 'dialog'
    x11 = rt.x11
    if not callable(getattr(x11, 'set_clipboard_uris', None)):
        if requested == 'clipboard':
            raise MediaStrategyError('x11 没有剪贴板能力，无法走 clipboard 策略')
        return 'dialog'
    return 'clipboard'


def _paste_via_clipboard(rt, items, image: bool) -> None:
    if image and len(items) == 1 and items[0].ext in PNG_EXTS:
        with open(items[0].path, 'rb') as fh:
            rt.x11.set_clipboard_png(fh.read())
    else:
        rt.x11.set_clipboard_uris([i.path for i in items])
    rt.focus_input()
    time.sleep(0.15)
    rt.key('ctrl+v')


def _paste_via_dialog(rt, items) -> None:
    '''备选路径：走"发送文件"按钮 + GTK 选择器。需要真实微信窗口，未在无头环境验证。'''
    x11 = rt.x11
    paths = [i.path for i in items]
    rt.open_file_dialog()
    time.sleep(0.8)
    x11.type_text(paths[0])
    time.sleep(0.3)
    x11.key('Return')
    time.sleep(0.8)


def sha8(path: str) -> str:
    '''文件路径的短哈希（审计用，避免记录完整路径）。'''
    return hashlib.sha256(os.path.abspath(path).encode()).hexdigest()[:8]


# --------------------------------------------------------------------------- #
# Messages.save_media 移植（2026-12-03）
# --------------------------------------------------------------------------- #

#: 会话消息列表里的媒体行名（可见区；与 read_messages 的可见性限制一致）
MEDIA_ROW_NAMES = ('图片', '视频')

#: 右键菜单里的「另存为」类条目（跨语言/版本形态）
SAVE_MENU_ITEMS = ('另存为...', '另存为', '保存', '保存为...')


def _rows_in_viewport(rt, rows):
    '''过滤"点击点(行中心)落在消息列表容器内"的行。

    真机教训(2026-12-03,#20 家族):滚动过的行会留残影 rect(如 y=19,在窗口
    外),右键点空 -> `no_menu`。行中心必须落在 `list '消息'` 容器矩形内。
    找不到容器时不过滤(降级为旧行为)。
    '''
    container = None
    try:
        for el in rt.app_elements():
            if ((getattr(el, 'role', '') or '').lower() == 'list'
                    and (el.window_text() or '').strip() == '消息'):
                container = el.rectangle()
                break
    except Exception:
        return rows
    if container is None:
        return rows
    out = []
    for el in rows:
        try:
            r = el.rectangle()
        except Exception:
            continue
        cx, cy = r.center
        if (container.left <= cx < container.right
                and container.top <= cy < container.bottom):
            out.append(el)
    return out


def save_media(rt, friend: str, number: int,
               target_folder: Optional[str] = None, *,
               is_maximize=None, close_weixin=None, search_pages=None,
               timeout: float = 25.0) -> int:
    '''保存与某个好友或群聊的图片和视频到指定文件夹（对应 Windows
    `Messages.save_media`），返回**实际保存条数**（Windows 返回 None；
    返回值是向后兼容的 Linux 扩展）。

    与 Windows 的实现差异（记录在案）：

    * Windows 走「聊天记录窗口 -> 图片与视频 -> 预览窗逐张截图/右键存视频」；
      Linux 走**右键气泡 -> 另存为 -> 系统对话框**（即注册表原定方案，
      复用 2026-12-03 真机验证过的 `dialogs.choose_folder` 驱动），
      文件保留微信给出的原始文件名（Windows 是
      ``与{friend}的聊天图片{N}.png`` 重命名）。
    * 只处理**可见区**内的媒体行（虚拟化列表，与 `read_messages` 同限制）；
      顺序与 Windows 一致：从最新一条往回保存。
    * `is_maximize` / `close_weixin` / `search_pages` 仅为签名对齐接受；
      `close_weixin` 按策略忽略（无人值守不关窗）。
    '''
    from ..Errors import NotFolderError

    if target_folder is not None and not os.path.isdir(target_folder):
        raise NotFolderError(f'所选路径不是文件夹!无法保存聊天记录,请重新选择!')
    if target_folder is None:
        target_folder = os.path.join(os.getcwd(),
                                     'Messages.save_media聊天图片保存', friend)
        os.makedirs(target_folder, exist_ok=True)

    number = int(number or 0)
    if number <= 0:
        return 0

    rt.open_chat(friend)
    time.sleep(0.6)
    rows = [el for el in rt.message_elements()
            if (el.window_text() or '').strip() in MEDIA_ROW_NAMES]
    rows = _rows_in_viewport(rt, rows)
    if not rows:
        raise ValueError(f'你还未与{friend}聊天或可见区没有图片视频,无法保存聊天图片!')
    rows = rows[-number:]          # 最新的 number 条
    saved = 0
    for row in reversed(rows):     # 与 Windows 同:从最新一条往回
        items = menu.open_message_menu(rt, row)
        item = next((i for i in items if i.name.strip() in SAVE_MENU_ITEMS), None)
        if item is None:
            menu.dismiss(rt)
            raise MediaStrategyError(
                f'右键菜单里没有「另存为」类条目，实际菜单：'
                f'{[i.name for i in items]}')
        menu.click(rt, item, allow_dialog=True)   # 预期弹「另存为」对话框
        time.sleep(0.5)
        dialogs.choose_folder(rt, target_folder, timeout=timeout)
        saved += 1
    return saved
