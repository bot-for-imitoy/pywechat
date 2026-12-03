'''
platform.linux.x11
==================
X11 输入/截图。全部通过外部命令(`xdotool` / `xclip` / `ffmpeg`)实现,
不依赖任何需要 root 的组件,也不需要注入微信进程。

为什么用 XTest 点击而不是 AT-SPI 的 `Action.DoAction`
----------------------------------------------------
微信的侧边栏、会话列表项等都是 Qt 自绘控件:它们在无障碍树里只有 role 和
name,没有实现 `QAccessibleActionInterface`。对它们调用 `DoAction` 会让 Qt 的
Action adaptor 解引用空指针,微信主进程直接 SIGSEGV。XTest 是内核输入层,
对应用完全透明,是唯一安全的"写"通道。

坐标系
------
所有坐标都是**物理屏幕像素**。窗口在 X11 上没有窗口管理器时(裸 Xvfb)也可以
直接用绝对坐标点击。
'''
from __future__ import annotations

import os
import shutil
import subprocess
import time
from typing import Optional, Sequence

#: pywinauto `type_keys` 的 `{TOKEN}` -> X keysym
KEY_TOKENS = {
    'ENTER': 'Return', 'RETURN': 'Return', 'TAB': 'Tab', 'ESC': 'Escape',
    'ESCAPE': 'Escape', 'BACKSPACE': 'BackSpace', 'BKSP': 'BackSpace',
    'DELETE': 'Delete', 'DEL': 'Delete', 'INSERT': 'Insert', 'INS': 'Insert',
    'UP': 'Up', 'DOWN': 'Down', 'LEFT': 'Left', 'RIGHT': 'Right',
    'HOME': 'Home', 'END': 'End', 'PGUP': 'Prior', 'PGDN': 'Next',
    'PAGEUP': 'Prior', 'PAGEDOWN': 'Next', 'SPACE': 'space',
    'WIN': 'Super_L', 'CTRL': 'ctrl', 'SHIFT': 'shift', 'ALT': 'alt',
}

MODIFIER_PREFIX = {'^': 'ctrl', '%': 'alt', '+': 'shift'}


def parse_uri_list(data: bytes | str) -> list[str]:
    """解析 X11 `text/uri-list`(RFC 2483),返回本地文件绝对路径列表。

    规则:逐行,CRLF 或 LF 均可;`#` 开头是注释;只收 `file://` URI
    (百分号解码,`file://host/path` 的 host 忽略);结尾的 NUL 字节忽略。
    其它 scheme(http 等)跳过 —— 与 Windows CF_HDROP 只含文件路径语义一致。
    """
    if isinstance(data, bytes):
        text = data.decode('utf-8', 'ignore')
    else:
        text = data
    text = text.replace('\r\n', '\n').replace('\r', '\n').strip('\x00')
    out: list[str] = []
    from urllib.parse import unquote as _unquote
    for line in text.split('\n'):
        line = line.strip().strip('\x00')
        if not line or line.startswith('#'):
            continue
        if not line.startswith('file://'):
            continue
        rest = line[len('file://'):]
        # file://host/path -> 只取 path;file:///abs -> /abs
        slash = rest.find('/')
        path = rest[slash:] if slash >= 0 else ''
        path = _unquote(path)
        if path:
            out.append(path)
    return out


class X11Unavailable(RuntimeError):
    def __init__(self, detail: str):
        super().__init__(detail + '\n需要 xdotool / xclip / ffmpeg,请先安装:'
                         ' pacman -S xdotool xclip ffmpeg')


class X11:
    '''一个 X display 上的输入与截图能力。'''

    def __init__(self, display: Optional[str] = None, dry_run: bool = False):
        self.display = display or os.environ.get('DISPLAY', ':0')
        self.dry_run = dry_run
        self._env = dict(os.environ)
        self._env['DISPLAY'] = self.display

    # -- 基础 ------------------------------------------------------------- #
    def _which(self, name: str) -> str:
        path = shutil.which(name)
        if not path:
            raise X11Unavailable(f'找不到 {name}')
        return path

    def _run(self, cmd: Sequence[str], input_bytes: Optional[bytes] = None,
             check: bool = True, timeout: float = 10.0) -> subprocess.CompletedProcess:
        if self.dry_run:
            return subprocess.CompletedProcess(cmd, 0, b'', b'')
        return subprocess.run(cmd, input=input_bytes, env=self._env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              check=check, timeout=timeout)

    # -- 指针 ------------------------------------------------------------- #
    def move(self, x: int, y: int) -> None:
        self._run([self._which('xdotool'), 'mousemove', '--sync', str(int(x)), str(int(y))])

    def click(self, x: int, y: int, button: int = 1, count: int = 1,
              move: bool = True) -> None:
        """点击。

        `move=False` 用于"已经悬停好、不能再移动"的场景：微信的会话行右键要求
        指针先悬停约 0.45s，若点击前再 mousemove 一次会把悬停状态重置，菜单就不弹了。
        """
        if move:
            self.move(x, y)
            time.sleep(0.03)
        args = [self._which('xdotool'), 'click', '--repeat', str(int(count)),
                '--delay', '40', str(int(button))]
        self._run(args)

    def double_click(self, x: int, y: int, button: int = 1) -> None:
        self.click(x, y, button=button, count=2)

    def scroll(self, x: int, y: int, clicks: int) -> None:
        '''clicks > 0 向上滚, < 0 向下滚(X11 button 4/5)。'''
        self.move(x, y)
        button = 4 if clicks > 0 else 5
        for _ in range(abs(int(clicks))):
            self._run([self._which('xdotool'), 'click', str(button)])
            time.sleep(0.02)

    # -- 键盘 ------------------------------------------------------------- #
    def key(self, spec: str) -> None:
        '''发一个 keysym 组合,如 `Return` / `ctrl+a`。'''
        self._run([self._which('xdotool'), 'key', '--clearmodifiers', spec])

    def type_text(self, text: str, delay_ms: int = 12) -> None:
        '''用 XTEST 逐字输入。

        `xdotool type` 会为 Unicode 字符临时映射 keysym,因此中文/emoji 也能输入;
        但输入法(ibus/fcitx)路径不经过 XTEST 时会失效。中文更稳的做法是
        `paste_text`(走剪贴板)。
        '''
        if not text:
            return
        xdotool = self._which('xdotool')
        for line_no, line in enumerate(text.split('\n')):
            if line_no:
                self._run([xdotool, 'key', 'Return'])
            if not line:
                continue
            self._run([xdotool, 'type', '--delay', str(int(delay_ms)), '--', line])

    def type_keys(self, keys: str, pause: float = 0.0) -> None:
        '''pywinauto `type_keys` 语法的子集:`{TOKEN}`、`^a`/`%a`/`+a`、普通文本。'''
        i = 0
        buf = []

        def flush():
            if buf:
                self.type_text(''.join(buf))
                buf.clear()

        while i < len(keys):
            ch = keys[i]
            if ch == '{':
                j = keys.find('}', i)
                if j == -1:
                    buf.append(ch)
                    i += 1
                    continue
                flush()
                token = keys[i + 1:j].strip().upper()
                if token in KEY_TOKENS:
                    self.key(KEY_TOKENS[token])
                elif token.startswith('VK_') or token.isdigit():
                    pass  # 虚拟键码在 Linux 无意义,忽略
                else:
                    self.key(token.lower())
                i = j + 1
                if pause:
                    time.sleep(pause)
                continue
            if ch in MODIFIER_PREFIX and i + 1 < len(keys):
                flush()
                self.key(f'{MODIFIER_PREFIX[ch]}+{keys[i + 1]}')
                i += 2
                continue
            buf.append(ch)
            i += 1
        flush()

    def paste_text(self, text: str) -> None:
        '''把文本放进 X 剪贴板再按 Ctrl+V —— 中文最可靠的输入方式。

        xclip 会 fork 一个常驻子进程来"持有"剪贴板(否则粘贴瞬间内容就没了),
        子进程继承了父进程的 stdout/stderr,用 `subprocess.run` + PIPE 会一直等
        EOF 从而挂死。所以这里必须用 DEVNULL + Popen,不等待它退出。
        '''
        if self.dry_run:
            return
        xclip = self._which('xclip')
        proc = subprocess.Popen([xclip, '-selection', 'clipboard', '-in', '-loops', '0'],
                                stdin=subprocess.PIPE, env=self._env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        try:
            proc.stdin.write(text.encode('utf-8'))
            proc.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        time.sleep(0.12)
        self.key('ctrl+v')
        time.sleep(0.05)

    # -- 剪贴板 ----------------------------------------------------------- #
    def _xclip_set(self, payload: bytes, target: Optional[str] = None) -> None:
        """把字节写进 CLIPBOARD。xclip 会 fork 常驻持有选区，不能用 PIPE 等待。"""
        xclip = self._which('xclip')
        cmd = [xclip, '-selection', 'clipboard']
        if target:
            cmd += ['-t', target]
        cmd += ['-in', '-loops', '0']
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, env=self._env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        try:
            proc.stdin.write(payload)
            proc.stdin.close()
        except (BrokenPipeError, OSError):
            pass
        time.sleep(0.08)

    def clipboard_targets(self) -> list[str]:
        """当前剪贴板支持的 MIME/目标列表（xclip -o -t TARGETS）。"""
        xclip = self._which('xclip')
        try:
            out = self._run([xclip, '-selection', 'clipboard', '-o', '-t', 'TARGETS'],
                            check=False, timeout=3)
        except Exception:
            return []
        text = (out.stdout or b'').decode('utf-8', 'ignore')
        return [ln.strip() for ln in text.splitlines() if ln.strip()]

    def get_clipboard(self, target: str = 'UTF8_STRING') -> bytes:
        """读剪贴板的某个目标；不存在返回 b''。"""
        xclip = self._which('xclip')
        try:
            out = self._run([xclip, '-selection', 'clipboard', '-o', '-t', target],
                            check=False, timeout=3)
        except Exception:
            return b''
        return out.stdout or b''

    def set_clipboard_text(self, text: str) -> None:
        self._xclip_set(text.encode('utf-8'), target='UTF8_STRING')

    def set_clipboard_uris(self, paths) -> None:
        """按 X11 惯例写入 text/uri-list（`file:///abs/path`，CRLF 分隔）。"""
        from urllib.parse import quote as _quote
        lines = []
        for p in paths:
            p = os.path.abspath(str(p))
            lines.append('file://' + _quote(p))
        self._xclip_set(('\r\n'.join(lines) + '\r\n').encode('utf-8'),
                        target='text/uri-list')

    def set_clipboard_png(self, data: bytes) -> None:
        self._xclip_set(data, target='image/png')

    # -- 剪贴板读取（BL-3：对齐 WinSettings 的 GetClipboardData/CF_HDROP） --- #
    def get_clipboard_uris(self) -> list[str]:
        """读 `text/uri-list`,返回本地文件绝对路径列表(解码 `file://` URI)。

        Windows 对应:`win32clipboard.GetClipboardData(CF_HDROP)`。解析规则见
        模块级 `parse_uri_list`(纯函数,可单测)。读不到返回 `[]`。
        """
        return parse_uri_list(self.get_clipboard('text/uri-list'))

    def get_clipboard_image(self) -> Optional[bytes]:
        """读剪贴板位图数据(`image/png` 优先,其次 jpeg/bmp);没有返回 `None`。

        Windows 上微信"复制图片"走的是 CF_HDROP 文件,但部分来源只提供位图,
        这里是 Linux 侧的超集兜底。"""
        for target in ('image/png', 'image/jpeg', 'image/bmp'):
            data = self.get_clipboard(target)
            if data:
                return data
        return None


    def clipboard_text_or_none(self) -> Optional[str]:
        """尽力读取文本剪贴板；读不到返回 None（不抛异常）。"""
        for target in ('UTF8_STRING', 'text/plain;charset=utf-8', 'STRING'):
            data = self.get_clipboard(target)
            if data:
                try:
                    return data.decode('utf-8')
                except UnicodeDecodeError:
                    continue
        return None

    def restore_clipboard_text(self, text: Optional[str]) -> None:
        """把文本写回剪贴板；None 表示原本不是文本，只能尽力不破坏。"""
        if text is None:
            return
        try:
            self.set_clipboard_text(text)
        except Exception:
            pass

    # -- 截图 ------------------------------------------------------------- #
    def screenshot(self, path: str, region: Optional[tuple[int, int, int, int]] = None) -> str:
        '''截图到 `path`(PNG)。`region` 为 (x, y, w, h),None 表示整屏。'''
        ffmpeg = self._which('ffmpeg')
        if region is None:
            w, h = self.screen_size()
            x = y = 0
        else:
            x, y, w, h = (int(v) for v in region)
        w, h = max(int(w), 1), max(int(h), 1)
        cmd = [ffmpeg, '-loglevel', 'error', '-y', '-f', 'x11grab',
               '-video_size', f'{w}x{h}', '-i', f'{self.display}+{x},{y}',
               '-frames:v', '1', path]
        os.makedirs(os.path.dirname(os.path.abspath(path)) or '.', exist_ok=True)
        self._run(cmd)
        return path

    def capture_rgb(self, region: tuple[int, int, int, int],
                    scale: int = 1) -> tuple[int, int, bytes]:
        """按区域抓图并直接解码成 RGB24 字节流（不落地 PNG、不依赖 Pillow）。

        :param region: (x, y, w, h)，物理像素
        :param scale: 整数降采样倍数（1=原始）。方向判定不需要高分辨率，
            降到 2 或 4 能把像素比较量降一个数量级。
        :return: (width, height, bytes)，bytes 长度为 width*height*3

        实现上让 ffmpeg 输出 ``-f rawvideo -pix_fmt rgb24 -`` 到 stdout，
        避免 PNG 编解码与临时文件。
        """
        ffmpeg = self._which('ffmpeg')
        x, y, w, h = (int(v) for v in region)
        w, h = max(w, 1), max(h, 1)
        scale = max(int(scale), 1)
        cmd = [ffmpeg, '-loglevel', 'error', '-f', 'x11grab',
               '-video_size', f'{w}x{h}', '-i', f'{self.display}+{x},{y}',
               '-frames:v', '1']
        if scale > 1:
            cmd += ['-vf', f'scale=iw/{scale}:ih/{scale}:flags=neighbor']
            w, h = max(w // scale, 1), max(h // scale, 1)
        cmd += ['-pix_fmt', 'rgb24', '-f', 'rawvideo', '-']
        out = self._run(cmd).stdout
        need = w * h * 3
        if len(out) < need:
            return 0, 0, b''
        return w, h, out[:need]

    # -- 窗口 ------------------------------------------------------------- #
    def screen_size(self) -> tuple[int, int]:
        out = self._run([self._which('xdotool'), 'getdisplaygeometry']).stdout.decode()
        parts = out.split()
        return int(parts[0]), int(parts[1])

    def windows(self) -> list[dict]:
        '''列出当前所有可见顶层窗口。'''
        xdotool = self._which('xdotool')
        try:
            ids = self._run([xdotool, 'search', '--onlyvisible', '--name', '.']).stdout.decode().split()
        except subprocess.CalledProcessError:
            return []
        out = []
        for wid in ids:
            try:
                name = self._run([xdotool, 'getwindowname', wid]).stdout.decode().strip()
                geo = self._run([xdotool, 'getwindowgeometry', '--shell', wid]).stdout.decode()
            except subprocess.CalledProcessError:
                continue
            info = {'id': wid, 'name': name}
            for line in geo.splitlines():
                if '=' in line:
                    k, v = line.split('=', 1)
                    info[k.strip().lower()] = int(v) if v.strip().lstrip('-').isdigit() else v
            out.append(info)
        return out

    def find_window(self, name: str, exact: bool = False) -> Optional[dict]:
        for w in self.windows():
            if (w['name'] == name) if exact else (name in w['name']):
                return w
        return None

    def resize_window(self, wid: str, width: int, height: int,
                      x: Optional[int] = None, y: Optional[int] = None) -> None:
        xdotool = self._which('xdotool')
        self._run([xdotool, 'windowsize', str(wid), str(int(width)), str(int(height))])
        if x is not None and y is not None:
            self._run([xdotool, 'windowmove', str(wid), str(int(x)), str(int(y))])

    def remove_window_above(self, wid) -> bool:
        """取消窗口置顶（EWMH `_NET_WM_STATE_ABOVE`）。裸 Xvfb 无 WM 时会失败。"""
        xdotool = self._which('xdotool')
        try:
            self._run([xdotool, 'windowstate', '--remove', 'ABOVE', str(wid)])
            return True
        except subprocess.CalledProcessError:
            return False

    def focus_window(self, wid: str) -> None:
        '''尽力而为:没有窗口管理器时 windowactivate 会失败,退回 windowfocus。'''
        xdotool = self._which('xdotool')
        for cmd in ('windowactivate', 'windowfocus'):
            try:
                self._run([xdotool, cmd, str(wid)])
                return
            except subprocess.CalledProcessError:
                continue
