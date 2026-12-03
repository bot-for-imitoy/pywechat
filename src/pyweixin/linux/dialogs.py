'''
pyweixin.linux.dialogs
======================
系统文件/目录选择对话框的驱动 —— `utils.NativeChooseFolder` 的 Linux 移植。

Windows 实现(`utils.py:237`):剪贴板放路径 -> `FindWindow('#32770')` 找系统
"选择文件夹"对话框 -> 路径栏文本与目标不一致时:点路径栏、退格、Ctrl+V、回车
-> 点「选择文件夹」按钮。Linux 对应:同一套流程,定位改为 **AT-SPI 语义定位**
(对话框 frame 标题、按钮名、text/tool bar role),输入走 XTest。

与 Windows 的记录差异:

* Windows 路径栏按一次 BackSpace 后粘贴;Linux 用 **Ctrl+A 全选再粘贴**,
  避免路径栏残留旧字符(GTK/Qt 路径栏点击行为不保证全选)。
* 对话框标题/按钮按多语言集合匹配(`Uielements.Special_Labels.SelectFolder`
  的 zh/en/zh-TW 各形态 + 常见确认按钮),因为 Linux 版微信界面语言由
  `language_detector` 决定,不能硬编码单一语言。
* 纯函数(`match_title` / `same_path` / `pick_path_target` / `find_confirm`)与
  驱动流程分离,前者不需要 DISPLAY 即可单测。
'''
from __future__ import annotations

import re
import time
from typing import Any, Iterable, Optional, Sequence

__all__ = [
    'DIALOG_TITLES', 'CONFIRM_TITLES', 'PATH_ROLES',
    'DialogNotFound', 'DialogNotConfirmed',
    'match_title', 'same_path', 'pick_path_target', 'find_confirm',
    'choose_folder',
]

#: 系统"选择文件夹/保存"对话框标题(对应 Windows `Special_Labels.SelectFolder`)
DIALOG_TITLES = ('选择文件夹', 'Select folder', 'Select Folder', 'Select Folder...',
                 '選擇資料夾', '另存为', '另存爲', 'Save As', '保存文件', '保存文件夹')

#: 确认按钮(Windows 用 `title='选择文件夹'`,其余为跨语言/跨工具箱兜底)
CONFIRM_TITLES = ('选择文件夹', 'Select folder', 'Select Folder', '選擇資料夾',
                  '打开', '打開', 'Open', '选择', '選擇', '保存', '儲存', 'Save',
                  '确定', '確定', 'OK')

#: 路径栏候选 role(AT-SPI;Windows 是 ToolbarWindow32/Edit)
PATH_ROLES = ('text', 'entry', 'editable text', 'combo box', 'tool bar')


class DialogNotFound(LookupError):
    '''系统选择文件夹对话框在超时内没有出现。'''


class DialogNotConfirmed(RuntimeError):
    '''确认按钮点击后对话框没有关闭(路径可能没被接受)。'''


def match_title(title: str, candidates: Sequence[str] = DIALOG_TITLES) -> bool:
    '''对话框/按钮标题匹配(去空白、大小写不敏感)。'''
    t = (title or '').strip().lower()
    return any(t == c.strip().lower() for c in candidates)


def same_path(bar_text: str, folder: str) -> bool:
    '''路径栏文本是否已经指向 `folder`(对齐 Windows 的 `: ` 后缀比较)。

    Windows:`re.search(r':\\s*(.*)', path_bar.window_text()).group(1) != folder`。
    Linux 兼容三种形态:`地址: /abs`、纯 `/abs`、面包屑 `home / x`。
    '''
    text = (bar_text or '').strip()
    target = folder.strip().rstrip('/')
    if not target:
        return False
    m = re.search(r':\s*(.*)', text)
    tail = (m.group(1) if m else text).strip().rstrip('/')
    if tail == target:
        return True
    # 面包屑:比较最后一段(允许 `home / x` 这类分隔符带空格)
    return tail.split('/')[-1].strip() == target.split('/')[-1] and tail != ''


def pick_path_target(elements: Iterable[Any], dialog_rect=None) -> Optional[Any]:
    '''在对话框范围内挑路径栏:优先可编辑 text,其次 tool bar;没有返回 None。

    `elements` 元素需有 `.role` / `.rectangle()` / `.is_visible()`;
    `dialog_rect` 有 `.left/.top/.right/.bottom`(或 `__contains__`)。
    '''
    best = None
    for el in elements:
        try:
            if not el.is_visible():
                continue
            rect = el.rectangle()
        except Exception:
            continue
        if dialog_rect is not None:
            try:
                if not (dialog_rect.left <= rect.left and rect.right <= dialog_rect.right
                        and dialog_rect.top <= rect.top and rect.bottom <= dialog_rect.bottom):
                    continue
            except Exception:
                continue
        role = (getattr(el, 'role', '') or '').lower()
        if role in ('text', 'entry', 'editable text') :
            return el                      # 可编辑栏最优先
        if role in ('combo box', 'tool bar') and best is None:
            best = el
    return best


def find_confirm(elements: Iterable[Any], dialog_rect=None) -> Optional[Any]:
    '''找对话框里的确认按钮(按 `CONFIRM_TITLES` 语义名)。'''
    for el in elements:
        try:
            if not el.is_visible():
                continue
            rect = el.rectangle()
        except Exception:
            continue
        if dialog_rect is not None:
            try:
                if not (dialog_rect.left <= rect.left and rect.right <= dialog_rect.right
                        and dialog_rect.top <= rect.top and rect.bottom <= dialog_rect.bottom):
                    continue
            except Exception:
                continue
        role = (getattr(el, 'role', '') or '').lower()
        if role not in ('button', 'push button'):
            continue
        if match_title(el.window_text() or '', CONFIRM_TITLES):
            return el
    return None


def choose_folder(rt, folder: str, *, timeout: float = 8.0,
                  poll: float = 0.3) -> dict:
    '''系统"选择文件夹"对话框:把 `folder` 写进路径栏并点确认。

    流程与 Windows `utils.NativeChooseFolder` 一一对应;成功返回报告 dict
    (Windows 返回 None,门面 `_utils_NativeChooseFolder` 保持 None)。
    '''
    if not folder or not str(folder).strip():
        raise ValueError('folder 不能为空')
    folder = str(folder)
    x11 = rt.x11
    t0 = time.monotonic()
    dialog = None
    # 1) 等对话框出现(标题语义定位,对应 FindWindow('#32770', SelectFolder))
    while time.monotonic() - t0 < timeout:
        for el in rt.app_elements():
            role = (getattr(el, 'role', '') or '').lower()
            if role in ('frame', 'dialog', 'window'):
                if match_title(el.window_text() or '', DIALOG_TITLES):
                    dialog = el
                    break
        if dialog is not None:
            break
        time.sleep(poll)
    if dialog is None:
        raise DialogNotFound(
            f'{timeout:.0f}s 内没有出现系统选择文件夹对话框'
            f'(标题集合 {DIALOG_TITLES[:3]}...)')

    # 2) 路径放剪贴板(与 Windows 同:后面 Ctrl+V 粘贴)
    from .system import SystemSettings
    SystemSettings.copy_text_to_clipboard(folder, x11=x11)

    dialog_rect = dialog.rectangle()
    elements = rt.app_elements()
    bar = pick_path_target(elements, dialog_rect)
    edited = False
    # 3) 路径栏不一致才编辑(与 Windows 的条件判断同义)
    if bar is not None and not same_path(bar.window_text() or '', folder):
        cx, cy = bar.rectangle().center
        x11.click(cx, cy)
        time.sleep(0.15)
        x11.key('ctrl+a')          # 差异:Windows 是 BackSpace;全选替换更稳
        x11.key('ctrl+v')
        time.sleep(0.15)
        x11.key('Return')
        time.sleep(0.25)
        edited = True

    # 4) 确认按钮(对应 choose_folder_button.click_input())
    elements = rt.app_elements()
    confirm = find_confirm(elements, dialog_rect)
    if confirm is None:
        raise DialogNotConfirmed('对话框里找不到确认按钮(语义名不在 CONFIRM_TITLES)')
    confirm.click_input()

    # 5) 判据:对话框消失(可见语义判据,不数节点)
    while time.monotonic() - t0 < timeout:
        still = any(
            (getattr(el, 'role', '') or '').lower() in ('frame', 'dialog', 'window')
            and match_title(el.window_text() or '', DIALOG_TITLES)
            for el in rt.app_elements())
        if not still:
            return {'ok': True, 'edited': edited, 'folder': folder,
                    'elapsed': round(time.monotonic() - t0, 2)}
        time.sleep(poll)
    raise DialogNotConfirmed('确认按钮点击后对话框仍未关闭')
