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
* **真机修正(2026-12-03,Qt `另存为...` 对话框)**:① 标题带省略号,匹配要
  忽略结尾 `...`;② 路径栏是**不可编辑** combo box(点开是下拉列表),粘贴进
  不去 -> 必须复核导航,失败走名称框前缀插入兜底;③ 名称框**没有 Text
  接口**,默认文件名读不到 -> 用 `Home` + 粘贴「目录/」前缀保留原文件名;
  ④ 名称框若填整条目录路径,确认按钮会变成「打开」(导航语义)而非保存。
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
    'match_title', 'same_path', 'pick_path_target', 'find_confirm', 'find_name_field',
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
    '''对话框/按钮标题匹配(去空白、大小写不敏感、**忽略结尾省略号**)。

    2026-12-03 真机取证:菜单项「另存为...」弹出的对话框标题就是 `另存为...`
    (带省略号);UI 惯例是菜单项的省略号表示"会弹对话框",标题常原样带过来。
    '''
    def norm(s: str) -> str:
        return (s or '').strip().lower().rstrip('.…').strip()
    t = norm(title)
    return any(t == norm(c) for c in candidates)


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
    '''在对话框范围内挑路径栏。

    优先级(2026-12-03 真机修正):**当前文本像路径**的控件(如 Qt 保存对话框顶部
    `combo box '/home/x/Desktop'`)最优先 —— 不能先按 role 挑 `text`,那会命中
    "文件名称"输入框而不是路径栏;其次是可编辑 text/GTK 位置栏;最后 tool bar。
    '''
    best = None
    best_tier = 9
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
        if role not in PATH_ROLES:
            continue
        text = ''
        try:
            text = el.window_text() or ''
        except Exception:
            pass
        if '/' in text.strip():        # 当前文本是路径 -> 就是它
            return el
        tier = 1 if role in ('text', 'entry', 'editable text') else 2
        if tier < best_tier:
            best, best_tier = el, tier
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


def find_name_field(elements: Iterable[Any], dialog_rect=None) -> Optional[Any]:
    '''找"文件名"输入框(保存型对话框)。排除路径形态文本,优先带名称标签的。'''
    fallback = None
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
        if (getattr(el, 'role', '') or '').lower() not in ('text', 'entry', 'editable text'):
            continue
        name = (el.window_text() or '')
        if '/' in name.strip():
            continue
        if any(tag in name for tag in ('文件名称', '文件名', 'Name', '名称')):
            return el
        if fallback is None:
            fallback = el
    return fallback


def _dialog_scope(rt, dialog, dialog_rect) -> list:
    '''对话框内部元素。优先取**子树**(2026-12-03 真机:保存对话框 rect 在
    (0,0,608,418) 与主窗口左上区域重叠,只按 rect 过滤会误收主窗口侧边栏按钮);
    子树不可用时退回 rect 过滤。'''
    try:
        # 裸 descendants() 必抛 UnsupportedSelector；用 children() 递归
        from ..platform.base import iter_depth_first
        els = [el for _d, el in iter_depth_first([dialog])][1:]
        if els:
            return els
    except Exception:
        pass
    out = []
    for el in rt.app_elements():
        try:
            if not el.is_visible():
                continue
            rect = el.rectangle()
            if (dialog_rect.left <= rect.left and rect.right <= dialog_rect.right
                    and dialog_rect.top <= rect.top and rect.bottom <= dialog_rect.bottom):
                out.append(el)
        except Exception:
            continue
    return out


def choose_folder(rt, folder: str, *, filename: Optional[str] = None,
                  timeout: float = 8.0, close_timeout: Optional[float] = None,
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
    elements = _dialog_scope(rt, dialog, dialog_rect)
    bar = pick_path_target(elements, dialog_rect)
    edited = False
    routed_via = None
    # 3) 路径栏不一致才编辑(与 Windows 的条件判断同义)
    if bar is not None and not same_path(bar.window_text() or '', folder):
        r = bar.rectangle()
        cx = r.left + min(80, max(10, r.width // 3))   # 点左侧文本区,避开下拉箭头
        cy = r.center.y
        x11.click(cx, cy)
        time.sleep(0.15)
        x11.key('ctrl+a')          # 差异:Windows 是 BackSpace;全选替换更稳
        x11.key('ctrl+v')
        time.sleep(0.15)
        x11.key('Return')
        time.sleep(0.35)
        edited = True

    # 3b) **复核**导航是否生效(真机教训:Qt 保存对话框的路径栏是 combo box,
    #     点击/粘贴可能没进编辑态,静默失败 -> 文件存回原目录)。失败时走
    #     「文件名框写目标全路径」兜底:QFileDialog 对绝对路径直接存到目标目录。
    elements = _dialog_scope(rt, dialog, dialog_rect)
    bar2 = pick_path_target(elements, dialog_rect)
    if bar2 is not None and same_path(bar2.window_text() or '', folder):
        routed_via = 'pathbar'
    else:
        name_field = find_name_field(elements, dialog_rect)
        if name_field is not None:
            nr = name_field.rectangle()
            if filename:
                # 显式文件名:全选替换为 目录/文件名
                SystemSettings.copy_text_to_clipboard(
                    folder.rstrip('/') + '/' + filename, x11=x11)
                x11.click(nr.center.x, nr.center.y)
                time.sleep(0.15)
                x11.key('ctrl+a')
                x11.key('ctrl+v')
            else:
                # 前缀插入(真机教训):Qt 保存对话框的名称框**没有 Text 接口**,
                # 读不到默认文件名;点进框后按 Home 再粘贴「目录/」前缀,把默认
                # 文件名原样留在后面 -> 保存即落到目标目录且不改名。
                SystemSettings.copy_text_to_clipboard(folder.rstrip('/') + '/',
                                                      x11=x11)
                x11.click(nr.center.x, nr.center.y)
                time.sleep(0.15)
                x11.key('Home')
                x11.key('ctrl+v')
            time.sleep(0.15)
            routed_via = 'filename'
    if routed_via is None:
        raise DialogNotConfirmed('路径栏/文件名框都无法送入目标目录,拒绝确认(免得存错地方)')

    # 4) 确认按钮(对应 choose_folder_button.click_input())
    elements = _dialog_scope(rt, dialog, dialog_rect)
    confirm = find_confirm(elements, dialog_rect)
    if confirm is None:
        raise DialogNotConfirmed('对话框里找不到确认按钮(语义名不在 CONFIRM_TITLES)')
    confirm.click_input()

    # 5) 判据:对话框消失(可见语义判据,不数节点)。
    #    **单独计时**(真机教训:app_elements 一次 2–3s,发现阶段会吃掉共享
    #    超时预算,导致"其实关了但被判没关")。
    t_close = time.monotonic()
    close_timeout = close_timeout if close_timeout is not None else timeout
    while time.monotonic() - t_close < close_timeout:
        still = any(
            (getattr(el, 'role', '') or '').lower() in ('frame', 'dialog', 'window')
            and match_title(el.window_text() or '', DIALOG_TITLES)
            for el in rt.app_elements())
        if not still:
            return {'ok': True, 'edited': edited, 'routed_via': routed_via,
                    'folder': folder,
                    'elapsed': round(time.monotonic() - t0, 2)}
        time.sleep(poll)
    raise DialogNotConfirmed('确认按钮点击后对话框仍未关闭')
