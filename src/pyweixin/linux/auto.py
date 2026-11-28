'''
pyweixin.linux.auto
===================
Linux 门面：与 Windows 同名的类，**薄委托**，不含任何 AT-SPI 细节。

分工：

* `auto.py`（本文件）：签名对齐 Windows、参数校验、委托给 `Runtime`
* `runtime.py`：驱动注入、重连、异常归一化、安全策略
* `../linux_auto.py`：具体动作（开会话、发消息、读消息）
* `../platform/linux/*`：AT-SPI / XTest 原语

**所有类都经过 `compat.finalize()`**：Windows 有而 Linux 没有实现的成员会被补成桩，
调用时抛带分级与原因的 `NotImplementedError` —— 不会出现 AttributeError。
'''
from __future__ import annotations

from typing import Optional

from . import compat
from .runtime import LinuxRuntimeError, Runtime, default_runtime
from .safety import DryRunResult

__all__ = [
    'AutoReply', 'Call', 'Collections', 'Contacts', 'Files', 'FriendSettings',
    'Messages', 'Moments', 'Monitor', 'Settings', 'Tools', 'Navigator',
    'utils', 'ColorMatch',
]


def _rt() -> Runtime:
    return default_runtime()


# --------------------------------------------------------------------------- #
# 消息
# --------------------------------------------------------------------------- #
@compat.finalize
class Messages:
    '''消息收发。S0 只实现了文本发送，其余见注册表分级。'''

    @staticmethod
    def send_messages_to_friend(friend: str, messages: list[str],
                                at_members: list[str] = None, at_all: bool = False,
                                search_pages: Optional[int] = None,
                                send_delay: Optional[float] = None,
                                is_maximize: Optional[bool] = None,
                                close_weixin: Optional[bool] = None):
        '''给单个好友或群聊发送一条或多条文本消息。

        与 Windows 的差异：`at_members` / `at_all` 尚未实现（B 级，S2），
        传了会抛 NotImplementedError 而不是静默忽略。
        '''
        if at_members or at_all:
            raise NotImplementedError(
                '[pyweixin.linux] @群成员 尚未实现（等级 B，阶段 S2）：'
                'mention 弹层需要逐字输入触发，见 docs/DEVIATIONS.md')
        if not messages:
            raise ValueError('messages 不能为空')
        rt = _rt()
        results = []
        for text in messages:
            results.append(rt.send_text(friend, text))
        return results[-1] if len(results) == 1 else results


# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
@compat.finalize
class Tools:
    '''微信进程/窗口/路径/版本的元信息。'''

    @staticmethod
    def is_weixin_running() -> bool:
        '''微信进程是否在运行（只看进程，不看 UI）。'''
        from ..platform.linux.driver import is_wechat_running
        return bool(is_wechat_running())

    @staticmethod
    def where_weixin(copy_to_clipboard: bool = False) -> Optional[str]:
        '''微信可执行文件路径。'''
        from ..platform.linux.driver import find_wechat_binary
        path = find_wechat_binary()
        if path and copy_to_clipboard:
            raise NotImplementedError(
                '[pyweixin.linux] copy_to_clipboard=True 尚未实现（等级 A，阶段 S2）：'
                '需要 X 剪贴板写入封装')
        return path

    @staticmethod
    def get_weixin_version() -> Optional[str]:
        '''微信版本号，取不到返回 None。'''
        from ..Config import GlobalConfig
        return GlobalConfig.Version

    @staticmethod
    def language_detector() -> Optional[str]:
        '''界面语言（简体中文 / English / 繁體中文）。'''
        from ..Config import GlobalConfig
        return GlobalConfig.language

    @staticmethod
    def get_weixin_hwnd() -> Optional[int]:
        '''主窗口的 X11 window id。

        与 Windows 的差异：返回的是 X11 window id，不是 Win32 HWND（B 级偏差）。
        '''
        rt = _rt()
        win = rt.driver.main_window(timeout=2)
        if win is None:
            return None
        found = rt.driver.x11.find_window(win.window_text())
        if not found:
            return None
        wid = found.get('id')
        try:
            return int(wid, 16) if isinstance(wid, str) else int(wid)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def move_window_to_center(Window: dict = None, Window_handle: int = 0):
        '''把主窗口挪到屏幕中央并返回窗口对象。'''
        rt = _rt()
        rt.driver.resize_main_window()
        return rt.client.main_window()


# --------------------------------------------------------------------------- #
# 导航
# --------------------------------------------------------------------------- #
@compat.finalize
class Navigator:
    '''打开/附着窗口、打开会话。'''

    @staticmethod
    def open_weixin(is_maximize: Optional[bool] = None,
                    window_size: Optional[tuple] = None):
        '''启动微信（未运行）或附着已运行的主窗口。'''
        rt = _rt()
        win = rt.driver.main_window(timeout=3) or rt.driver.launch()
        if win is None:
            raise LinuxRuntimeError('not_started', '微信未启动，且启动后没有出现主窗口')
        if window_size:
            try:
                rt.driver.x11.resize_window(
                    rt.driver.x11.find_window(win.window_text())['id'],
                    int(window_size[0]), int(window_size[1]))
            except Exception:
                pass
        return win

    @staticmethod
    def connect_weixin():
        '''不启动微信，直接附着到已运行的主窗口。'''
        rt = _rt()
        win = rt.driver.main_window(timeout=2)
        if win is None:
            raise LinuxRuntimeError('not_started', '没有找到微信主窗口')
        return win

    @staticmethod
    def capture_Login_QRCode(img_path: str) -> bool:
        '''保存登录二维码到 `img_path`；成功返回 True。'''
        rt = _rt()
        path = rt.client.capture_login_qrcode(img_path)
        return bool(path)

    @staticmethod
    def open_dialog_window(friend: str, select: bool = False,
                           is_maximize: Optional[bool] = None,
                           search_pages: Optional[int] = None):
        '''按名字打开会话（幂等：已打开则直接返回）。

        `select` 语义与 Windows 一致（是否在会话列表中"选中"），Linux 侧打开即选中。
        '''
        rt = _rt()
        rt.require_login()
        return rt._call(rt.client.open_chat, friend)


# --------------------------------------------------------------------------- #
# 其余类：S0 只保留名字与桩，实现按阶段补齐
# --------------------------------------------------------------------------- #
@compat.finalize
class AutoReply:
    '''自动回复。'''


@compat.finalize
class Call:
    '''语音/视频通话（C 级：无头环境无音视频设备）。'''


@compat.finalize
class Collections:
    '''收藏与笔记。'''


@compat.finalize
class Contacts:
    '''通讯录、联系人、群成员。'''


@compat.finalize
class Files:
    '''文件发送与导出。'''


@compat.finalize
class FriendSettings:
    '''好友设置（备注、免打扰、置顶、删除/拉黑…）。'''


@compat.finalize
class Moments:
    '''朋友圈。'''


@compat.finalize
class Monitor:
    '''消息监听。'''


@compat.finalize
class Settings:
    '''微信设置项。'''


# --------------------------------------------------------------------------- #
# utils：Windows 的模块级函数在 Linux 上用同名命名空间暴露
# --------------------------------------------------------------------------- #
@compat.finalize
class ColorMatch:
    '''像素识别（绿色发送键 / 灰色省略号）。B 级：依赖截图。'''


class _UtilsNamespace:
    '''`pyweixin.linux.utils` 的替身：函数名与 Windows `utils.py` 一致。'''

    ColorMatch = ColorMatch

    def __repr__(self) -> str:
        return '<pyweixin.linux.utils (Windows utils.py 的同名命名空间)>'


utils = _UtilsNamespace()

# 把 utils.* 的桩挂到命名空间上（函数级，不是类）
for _spec in compat.specs_for_class('utils'):
    if _spec.kind == 'function' and not hasattr(utils, _spec.member):
        setattr(utils, _spec.member, compat.make_stub(_spec))


#: 便捷：把 `linux_auto` 的 6 个方法名也挂到门面上，方便迁移
def _attach_flat_helpers() -> None:
    '''`pyweixin.linux.send_message(...)` 这类扁平调用。'''
    global send_message, read_messages, open_chat, is_logged_in
    send_message = Messages.send_messages_to_friend
    open_chat = Navigator.open_dialog_window
    is_logged_in = lambda: _rt().is_logged_in()          # noqa: E731
    read_messages = lambda count=10: _rt().read_messages(count)  # noqa: E731


_attach_flat_helpers()
