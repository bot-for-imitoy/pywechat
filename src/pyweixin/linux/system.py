'''
pyweixin.linux.system
=====================
`WinSettings.SystemSettings` 的 Linux 移植 —— **与 Windows 同名同签名**
(见 `src/pyweixin/WinSettings.py`),上层调用代码零改动。

移植原则(2026-12-03 重定范围):只做 Windows 已有的函数;微信客户端两侧都是 Qt,
UI 流程一致,真正不同的只有平台原生层。本模块对应的 Windows 原语:

===============================  ===========================
Windows 原语                     Linux 对应
===============================  ===========================
win32clipboard CF_UNICODETEXT    X11 CLIPBOARD (UTF8_STRING)
win32clipboard CF_HDROP          X11 `text/uri-list`
GetClipboardData(CF_BITMAP)      X11 `image/png`(超集兜底)
pycaw IAudioEndpointVolume       `pactl`(PulseAudio/PipeWire)
sounddevice 默认输出设备          `pactl get-default-sink`
SetThreadExecutionState          `xset -dpms -s off`(退回 systemd-inhibit)
PowerShell 清目录                纯 Python 递归删除
===============================  ===========================

与 Windows 的已知行为差异(均为记录在案的偏离,不是遗漏):

* `save_pasted_image`:Windows 只认 CF_HDROP(文件);Linux 先试 `text/uri-list`,
  再退回 `image/png` 原始位图 —— 超集,Windows 能存的 Linux 都能存。
* `open_listening_mode`/`close_listening_mode`:Windows 的 SetThreadExecutionState
  是**按进程**、进程死亡自动还原;Linux 的 `xset` 是**全局**的,`close_...` 负责
  还原(`+dpms` / `s default`);没有 xset 时退回 `systemd-inhibit` 子进程
  (进程级持有,kill 即释放,语义反而更接近 Windows)。
* `get_default_output`:Windows 返回 sounddevice 设备序号;"cable input" 偏好在
  Linux 上隐式成立(默认 sink 就是当前输出),仍保留同名匹配以对齐语义。
* `clear_folder_with_powershell`:名字保留(接口对齐),Linux 不经过 PowerShell。
'''
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Optional, Sequence

__all__ = ['SystemSettings']

#: pactl 静默/音量命令的默认执行器(测试注入 `_run` 覆盖)
def _run_cmd(cmd: Sequence[str], timeout: float = 5.0) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(list(cmd), capture_output=True, text=True,
                              timeout=timeout, check=False)
    except FileNotFoundError as exc:
        # 命令不存在:返回 rc=127 的假结果,让调用方走兜底/报错分支,
        # 而不是在底层炸出 FileNotFoundError(真机自检抓到过这个坑)
        return subprocess.CompletedProcess(list(cmd), 127, '', str(exc))
    except OSError as exc:
        return subprocess.CompletedProcess(list(cmd), 126, '', str(exc))


def _default_x11():
    from ..platform.linux.x11 import X11
    return X11()


class _PowerHold:
    '''BL-5:`SetThreadExecutionState(ES_CONTINUOUS|ES_DISPLAY_REQUIRED)` 的对应。

    机制优先级:xset(X11 屏保/DPMS) > systemd-inhibit 子进程。两者都不行则
    抛 RuntimeError —— "存在≠正确",不静默假装成功。'''

    def __init__(self) -> None:
        self.mechanism: Optional[str] = None
        self._popen: Optional[subprocess.Popen] = None

    def acquire(self, *, run: Callable = _run_cmd,
                popen: Callable = subprocess.Popen) -> str:
        if self.mechanism:
            return self.mechanism
        # 1) xset:关 DPMS 与屏保(全局;close 时还原)
        probe = run(['xset', 'q'])
        if getattr(probe, 'returncode', 1) == 0:
            run(['xset', '-dpms'])
            run(['xset', 's', 'off'])
            self.mechanism = 'xset'
            return self.mechanism
        # 2) systemd-inhibit:开一个常驻子进程持有抑制(进程级,kill 即释放)
        try:
            self._popen = popen(
                ['systemd-inhibit', '--what=sleep:idle', '--who=pyweixin',
                 '--why=pyweixin listening mode', 'sleep', 'infinity'],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                start_new_session=True)
            self.mechanism = 'systemd-inhibit'
            return self.mechanism
        except (FileNotFoundError, OSError) as exc:
            raise RuntimeError(
                '无法开启监听模式防息屏:xset 与 systemd-inhibit 都不可用'
                f'({exc})。请安装 xorg-xset 或 systemd。') from exc

    def release(self, *, run: Callable = _run_cmd) -> None:
        if self.mechanism == 'xset':
            run(['xset', '+dpms'])
            run(['xset', 's', 'default'])
        elif self.mechanism == 'systemd-inhibit' and self._popen is not None:
            try:
                self._popen.kill()
            except Exception:
                pass
        self.mechanism = None
        self._popen = None


#: 模块级持有(与 Windows 的线程级 SetThreadExecutionState 对应:同一进程内有效)
_POWER_HOLD = _PowerHold()


class SystemSettings:
    '''修改和查询 Linux 系统设置的一些方法(接口与 Windows `SystemSettings` 一致)。'''

    # -- 音量(BL-4:pycaw -> pactl) ---------------------------------------- #
    @staticmethod
    def set_system_volume(volume_level: float = 100.0, *,
                          _run: Callable = _run_cmd) -> None:
        '''设置系统主音量(与 Windows 同:`0..100`,静音时先解除静音)。

        Args:
            volume_level:音量级别,范围为0.0到100.0
        '''
        if not (0 <= volume_level <= 100):
            raise ValueError("音量级别必须在0到100之间")
        mute = _run(['pactl', 'get-sink-mute', '@DEFAULT_SINK@'])
        muted = 'yes' in ((mute.stdout or '') + (mute.stderr or '')).lower()
        if muted:  # 静音时不解除,设置了音量也还是静音 —— 与 Windows 一致
            _run(['pactl', 'set-sink-mute', '@DEFAULT_SINK@', '0'])
        level = f'{volume_level:g}%'
        res = _run(['pactl', 'set-sink-volume', '@DEFAULT_SINK@', level])
        if getattr(res, 'returncode', 1) != 0:
            raise RuntimeError('pactl 设置音量失败:'
                               f' {(res.stderr or res.stdout or "").strip()}')

    @staticmethod
    def get_default_output(*, _run: Callable = _run_cmd) -> int:
        '''返回当前默认音频输出设备的序号(对齐 Windows 的 sounddevice 序号)。

        Windows 侧的 "cable input" 虚拟线偏好在 Linux 上隐式成立:默认 sink
        就是当前输出;仍保留同名匹配以对齐语义。
        '''
        name = ''
        res = _run(['pactl', 'get-default-sink'])
        if getattr(res, 'returncode', 1) == 0:
            name = (res.stdout or '').strip()
        if not name:  # 老版 pactl 没有 get-default-sink,从 info 解析
            info = _run(['pactl', 'info'])
            for line in (info.stdout or '').splitlines():
                if line.lower().startswith('default sink:'):
                    name = line.split(':', 1)[1].strip()
                    break
        if not name:
            raise RuntimeError('无法获取默认音频输出设备(pactl 不可用?)')
        short = _run(['pactl', 'list', 'short', 'sinks'])
        for line in (short.stdout or '').splitlines():
            parts = line.split('\t')
            if len(parts) >= 2 and parts[1] == name:
                return int(parts[0])
        raise RuntimeError(f'默认输出设备 {name!r} 不在 pactl list short sinks 里')

    # -- 监听模式(BL-5:SetThreadExecutionState -> xset / systemd-inhibit) - #
    @staticmethod
    def open_listening_mode(volume: bool = True, *,
                            _run: Callable = _run_cmd,
                            popen: Callable = subprocess.Popen) -> None:
        '''运行后电脑将不会息屏且电脑音量设置为100,除非断电否则屏幕保持常亮。
        关闭时运行close_listening_mode方法即可'''
        if volume:
            SystemSettings.set_system_volume(_run=_run)
        _POWER_HOLD.acquire(run=_run, popen=popen)

    @staticmethod
    def close_listening_mode(*, _run: Callable = _run_cmd) -> None:
        '''需要与open_listening_mode方法结合使用,单独使用无意义'''
        _POWER_HOLD.release(run=_run)

    # -- 剪贴板写(BL-3 写侧:CF_HDROP/CF_UNICODETEXT -> X11 selections) --- #
    @staticmethod
    def copy_files_to_clipboard(filepaths_list: list[str], *,
                                x11=None) -> None:
        '''该方法将给定绝对路径的路径列表内所有文件复制到系统剪贴板(text/uri-list)。
        Args:
            filepaths_list:文件路径列表
        '''
        x11 = x11 or _default_x11()
        try:
            x11.set_clipboard_uris(filepaths_list)
        except Exception as e:  # 与 Windows 一致:打印但不抛
            print(f"复制文件到剪贴板时出错！{e}")

    @staticmethod
    def copy_file_to_clipboard(file_path: str, *, x11=None) -> None:
        '''该方法将给定绝对路径的文件复制到系统剪贴板(text/uri-list)。
        Args:
            file_path:文件的绝对路径
        '''
        x11 = x11 or _default_x11()
        try:
            x11.set_clipboard_uris([file_path])
        except Exception:  # 与 Windows 一致:打印但不抛
            print("复制文件到剪贴板时出错！")

    @staticmethod
    def copy_text_to_clipboard(text: str, *, x11=None) -> None:
        '''该方法复制文本到系统剪贴板(与 Windows 同:失败直接抛)。
        Args:
            text:字符串
        '''
        x11 = x11 or _default_x11()
        x11.set_clipboard_text(text)

    @staticmethod
    def get_copied_text(*, x11=None) -> str:
        '''从剪贴板获取粘贴的文本
        Returns:
            copied_text:粘贴到剪贴板的文本,如果没有返回空字符串
        '''
        x11 = x11 or _default_x11()
        return x11.clipboard_text_or_none() or ''

    # -- 纯文本/文件(无平台差异,逐行对齐 Windows) ------------------------ #
    @staticmethod
    def convert_long_text_to_txt(LongText: str, *, x11=None) -> None:
        '''该方法将长字符串转换为txt文件,并将该文件复制到系统剪贴板
        Args:
            Longtext:长字符串
        '''
        f = open("LongText.txt", 'w', encoding="utf-8")
        f.write(LongText)
        path = os.path.join(os.getcwd(), "LongText.txt")
        f.close()
        SystemSettings.copy_file_to_clipboard(path, x11=x11)

    @staticmethod
    def copy_files(file_paths: list[str], target_folder: str) -> int:
        '''该方法用来将文件路径列表中的所有文件到复制到目标文件夹
        Args:
            file_paths: 文件路径列表，例如 ['/path/to/file1.txt','/path/to/file2.jpg']
            target_folder: 目标文件夹路径，例如 '/path/to/destination/'
        Returns:
            copied_num:实际复制的文件数量
        '''
        copied_num = 0
        os.makedirs(target_folder, exist_ok=True)
        for file_path in file_paths:
            #目标文件夹中没有该文件时再复制
            if not os.path.exists(os.path.join(target_folder,
                                              os.path.basename(file_path))):
                try:
                    shutil.copy2(file_path, target_folder)
                    copied_num += 1
                except Exception:
                    pass
        return copied_num

    @staticmethod
    def copy_file(file_path: str, target_folder: str) -> None:
        '''将给定file_path下的文件到复制到目标文件夹
        Args:
            file_path: 文件绝对路径:'/path/to/file2.jpg'
            target_folder: 目标文件夹路径，例如 '/path/to/destination/'
        '''
        os.makedirs(target_folder, exist_ok=True)
        if not os.path.exists(os.path.join(target_folder,
                                          os.path.basename(file_path))):
            try:
                shutil.copy2(file_path, target_folder)
            except Exception:
                pass

    # -- 剪贴板读(BL-3 读侧:GetClipboardData/CF_HDROP -> uri-list/位图) -- #
    @staticmethod
    def save_pasted_image(image_path: str, *, x11=None) -> bool:
        '''从剪贴板保存微信图片文件。
        Windows 只认 CF_HDROP(文件);Linux 先读 text/uri-list,再退回
        image/png 原始位图(超集,详见模块 docstring 的差异表)。
        Args:
            image_path:输出的图片文件路径,xxx.png
        Returns:
            is_saved:是否保存到了指定路径
        '''
        x11 = x11 or _default_x11()
        is_saved = False
        files = x11.get_clipboard_uris()
        file_path = files[0] if files else ''
        if file_path:
            try:
                shutil.copy2(file_path, image_path)
                is_saved = True
            except Exception:
                pass
        if not is_saved:
            data = x11.get_clipboard_image()
            if data:
                try:
                    with open(image_path, 'wb') as f:
                        f.write(data)
                    is_saved = True
                except Exception:
                    pass
        return is_saved

    @staticmethod
    def save_pasted_video(video_path: str, *, x11=None) -> bool:
        '''从剪贴板保存微信视频文件
        Args:
            video_path:输出的mp4文件路径,xxx.mp4
        Returns:
            is_saved:是否保存到了指定路径
        '''
        x11 = x11 or _default_x11()
        is_saved = False
        files = x11.get_clipboard_uris()
        file_path = files[0] if files else ''
        if file_path.endswith('.mp4'):  # 与 Windows 同:只收 .mp4
            try:
                shutil.copy2(file_path, video_path)
                is_saved = True
            except Exception:
                pass
        return is_saved

    @staticmethod
    def save_pasted_file(target_folder: str, *, x11=None) -> str:
        '''从剪贴板保存微信文件
        Args:
            target_folder:保存文件导出的文件夹
        Returns:
            filename:保存的文件名(无文件时返回空字符串,与 Windows 一致)
        '''
        x11 = x11 or _default_x11()
        files = x11.get_clipboard_uris()
        file_path = files[0] if files else ''
        filename = os.path.basename(file_path)
        try:
            output = os.path.join(target_folder, filename)
            shutil.copy2(file_path, output)
        except Exception:
            pass
        return filename

    @staticmethod
    def clear_folder_with_powershell(folder: str) -> None:
        '''清空文件夹内容(子文件与子目录都删,保留文件夹本身)。
        名字保留以对齐 Windows 接口;Linux 不经过 PowerShell,纯 Python 实现。
        Args:
            folder:文件夹
        '''
        folder = Path(folder).resolve()
        if not folder.is_dir():
            return
        for child in folder.iterdir():
            try:
                if child.is_dir() and not child.is_symlink():
                    shutil.rmtree(child)
                else:
                    child.unlink()
            except Exception:
                pass
