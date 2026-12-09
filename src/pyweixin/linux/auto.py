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

import os
import tempfile
import time
import warnings
from typing import Optional

from . import (actions, autoreply, chain, colormatch, collections, compat,
               contacts, dismiss, empirical, friend_settings,
               history, media, mention, moments, monitor, panels, parsing,
               pixels, search, sessions, settings, single_instance)
from .runtime import LinuxRuntimeError, Runtime, default_runtime
from ..Errors import NoFilesToSendError
from .safety import DryRunResult

__all__ = [
    'AutoReply', 'Call', 'Collections', 'Contacts', 'Files', 'FriendSettings',
    'Messages', 'Moments', 'Monitor', 'Settings', 'Tools', 'Navigator',
    'utils', 'ColorMatch',
]


def _rt() -> Runtime:
    return default_runtime()


def _center_of(element) -> tuple[int, int]:
    rect = element.rectangle()
    return rect.left + rect.width // 2, rect.top + rect.height // 2


# --------------------------------------------------------------------------- #
# 消息
# --------------------------------------------------------------------------- #
LONG_TEXT_LIMIT = empirical.LONG_TEXT_LIMIT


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
        if not messages:
            raise ValueError('不能发送空白消息！')
        rt = _rt()
        results = []
        pending = list(messages)
        if at_members or at_all:
            head = pending.pop(0)
            if at_all:
                results.append(mention.send_at_all(rt, friend, head))
            else:
                results.append(mention.send_at(rt, friend, at_members, head))
        for text in pending:
            if len(text) > LONG_TEXT_LIMIT:
                results.append(Messages._send_long_text(rt, friend, text))
            else:
                results.append(rt.send_text(friend, text))
        return results[-1] if len(results) == 1 else results

    @staticmethod
    def _send_long_text(rt, friend: str, text: str):
        """超过上限的长文本：转成 txt 文件发送（Windows 同款行为）。

        Windows 依据：`src/pyweixin/WeChatAuto.py:3434-3440`
        ``elif len(message)>2000: SystemSettings.convert_long_text_to_txt(message);
        ctrl+v; alt+s; warn(LongTextWarning)`` —— 也就是**发文件**而不是截断发送。

        Linux 侧用 ``Messages.send_file``（剪贴板 uri-list）实现；失败会抛异常，
        不会退化成"静默只发前 2000 字"。
        """
        from ..Warnings import LongTextWarning

        fd, path = tempfile.mkstemp(prefix='LongText_', suffix='.txt')
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(text)
        warnings.warn(
            f'微信消息字数上限为 {LONG_TEXT_LIMIT}，超过部分会被省略；'
            f'该条长文本已转为 txt 发送：{path}', LongTextWarning, stacklevel=3)
        return Messages.send_file(friend, path)

    # ---- 以下是 Linux 侧新增的便捷入口（Windows 没有同名方法） ---------- #
    @staticmethod
    def search_chat_history(keyword: str, number: int = 10,
                            with_content: bool = True,
                            is_maximize: Optional[bool] = None,
                            close_weixin: Optional[bool] = None):
        """在顶部搜索框里搜聊天记录，返回可见结果。

        **只搜索、不点结果**：点结果会打开会话，属于需要授权的动作。
        输入前会确认焦点真的在搜索框（AT-SPI FOCUSED），否则放弃输入并抛
        `SearchUnsafe`；全程不按回车。
        """
        return search.search(_rt(), keyword, number=number,
                             with_content=with_content)

    @staticmethod
    def pull_messages(friend: str, number: int = 20, is_json: bool = False,
                      search_pages: Optional[int] = None,
                      is_maximize: Optional[bool] = None,
                      close_weixin: Optional[bool] = None, *,
                      max_screens: int = 5, step: int = 3):
        """向上滚动读取当前会话的历史消息（**原型**：滚动 + 重叠合并）。

        只读：只滚动，不点击任何消息。返回 ``[{content,type,sender,role}]``。
        """
        rt = _rt()
        rt.require_login()
        rt.open_chat(friend)
        container = rt.client.message_list()
        names, stats = history.collect_history(rt, container, max_screens=max_screens,
                                               step=step)
        rows = history.to_messages(names, limit=number)
        if is_json:
            return {'messages': rows, 'stats': stats.to_dict()}
        return rows

    @staticmethod
    def dump_chat_history(friend: str, number: int = 20, search_content: str = '',
                          is_json: bool = False, search_pages: Optional[int] = None,
                          is_maximize: Optional[bool] = None,
                          close_weixin: Optional[bool] = None, *,
                          max_screens: int = 5, step: int = 3):
        """导出历史消息（原型）；`search_content` 为空时等价于 pull_messages。"""
        rows = Messages.pull_messages(friend, number=number, is_json=False,
                                      max_screens=max_screens, step=step)
        if search_content:
            rows = [r for r in rows if search_content in r['content']]
        return rows

    @staticmethod
    def send_file(friend: str, file: str, *, verify: bool = True,
                  strategy: str = 'auto'):
        """发单个文件（剪贴板 text/uri-list 优先，失败可改 strategy="dialog"）。"""
        return media.send(_rt(), friend, [file], strategy=strategy, verify=verify)

    @staticmethod
    def send_image(friend: str, image: str, *, verify: bool = True,
                   strategy: str = 'auto'):
        """发单张图片（PNG 走 image/png，其它格式走 uri-list）。"""
        return media.send(_rt(), friend, [image], strategy=strategy,
                          image=True, verify=verify)

    @staticmethod
    def send_files(friend: str, files: list, *, verify: bool = True,
                   strategy: str = 'auto'):
        """一次发多个文件（一个 uri-list 里带多个 path）。"""
        return media.send(_rt(), friend, list(files), strategy=strategy,
                          verify=verify)

    @staticmethod
    def reply_with_quote(friend: str, quote_text: str, reply_messages: list,
                         at_members: list = None, at_all: bool = False,
                         search_pages=None, clear=None, send_delay=None,
                         is_maximize=None, close_weixin=None):
        """引用回复。`at_members` / `at_all` 暂不支持（会抛 NotImplementedError）。"""
        if at_members or at_all:
            raise NotImplementedError(
                '[pyweixin.linux] 引用 + @ 的组合尚未实现（阶段 S2 后续）')
        return actions.reply_with_quote(_rt(), friend, quote_text, reply_messages)

    @staticmethod
    def save_media(friend: str, number: int, target_folder: str = None,
                   is_maximize=None, close_weixin=None, search_pages=None):
        """保存与某个好友或群聊的图片和视频到指定文件夹（对应 Windows `Messages.save_media`）。

        返回实际保存条数（Windows 返回 None，返回值为向后兼容扩展）。
        与 Windows 的实现差异见 `linux.media.save_media` docstring
        （右键另存为 + 系统对话框；保留原始文件名；只处理可见区）。
        """
        return media.save_media(_rt(), friend, number, target_folder)

    @staticmethod
    def send_audios_to_friend(friend: str, audios: list, audio_length: int = None,
                              send_delay: int = None, search_pages=None,
                              is_maximize=None, close_weixin=None, *,
                              verify: bool = True):
        """给好友/群聊发送语音（对应 Windows `Messages.send_audios_to_friend`）。

        Linux 偏差（如实入档）：4.13 无语音消息合成入口，音频**文件**（wav/
        mp3/ogg）走已验证的文件发送链（附件形态，非 60s 语音气泡）；
        `audio_length` 仅做 1~60 校验（Windows 语义）。文件不存在时显式报错。"""
        import os as _os
        files = list(audios or [])
        if not files:
            raise NoFilesToSendError('audios 为空：没有要发送的音频文件')
        for a in files:
            if not _os.path.isfile(a):
                raise NoFilesToSendError(f'音频文件不存在: {a!r}')
        if audio_length is not None and not (1 <= int(audio_length) <= 60):
            raise ValueError('audio_length 必须在 1~60 之间（微信语音限制）')
        return media.send(_rt(), friend, files, verify=verify)

    @staticmethod
    def message_chain(group: str, content: str = None, theme: str = None,
                      example: str = None, description: str = None,
                      search_pages=None, is_maximize=None, close_weixin=None, *,
                      commit: bool = True):
        """在群聊中发起接龙（对应 Windows `Messages.message_chain`）。

        `commit=False` 填完走「取消->退出」丢草稿（真机验证用）；默认 True
        与 Windows 同为真发。"""
        return chain.message_chain(_rt(), group, content, theme, example,
                                   description, commit=commit)

    @staticmethod
    def accept_group_invitation(friend: str, number: int = 1, max_num: int = 10,
                                is_maximize=None, close_weixin=None, *,
                                commit: bool = True):
        """从消息里接受入群邀请（对应 Windows `Messages.accept_group_invitation`）。

        **接受=真进群**：真机只做只读扫描（`commit=False`）；点击链路由单测覆盖。"""
        return chain.accept_group_invitation(_rt(), friend, number, max_num,
                                             commit=commit)

    @staticmethod
    def forward_message(source: str, target: str, quote_text: str, **kwargs):
        """转发一条文本消息（Linux 扩展入口；Windows 4.x 没有转发 API）。"""
        return actions.forward_message(_rt(), source, target, quote_text,
                                       **{k: v for k, v in kwargs.items()
                                          if k in ('timeout', 'verify')})

    @staticmethod
    def send_at(friend: str, members: list, message: str = '', **kwargs):
        """在群里 @ 指定成员（Linux 扩展入口）。"""
        return mention.send_at(_rt(), friend, members, message, **kwargs)

    @staticmethod
    def send_at_all(friend: str, message: str = '', **kwargs):
        """@所有人（Linux 扩展入口；需要群主/管理员）。"""
        return mention.send_at_all(_rt(), friend, message, **kwargs)


    @staticmethod
    def dump_sessions(chat_only: bool = False, is_maximize: Optional[bool] = None,
                      close_weixin: Optional[bool] = None):
        """会话列表全量：``[(名称, 最后聊天时间, 最后聊天内容)]``。

        与 Windows 返回结构一致。只读，不点击任何会话。
        注：Linux 侧会话列表目前不做分页（实测 27 个会话一次性可见）。
        """
        rt = _rt()
        return sessions.dump_sessions(rt.session_rows(), chat_only=chat_only)

    @staticmethod
    def dump_recent_sessions(recent: str = 'Today', chat_only: bool = False,
                             is_maximize: Optional[bool] = None,
                             close_weixin: Optional[bool] = None):
        """按时间窗口取会话：``Today`` / ``Yesterday`` / ``Week`` / ``Month`` / ``Year``。"""
        rt = _rt()
        return sessions.dump_recent_sessions(rt.session_rows(), recent=recent,
                                             chat_only=chat_only)

    @staticmethod
    def send_messages_to_friends(friends: list[str], messages: list[list[str]],
                                 send_delay: Optional[float] = None,
                                 is_maximize: Optional[bool] = None,
                                 close_weixin: Optional[bool] = None):
        """给多个会话各发一批消息。

        **批量不等于绕过安全闸**：每一条都走 `Runtime.send_text` ——
        白名单、限速、dry_run、以及"当前会话标题必须等于目标"的复核，
        与单发完全一致。任何一条被拦，整批立即中止（不做静默跳过）。
        """
        if not friends or not messages:
            raise ValueError('friends / messages 不能为空')
        if len(friends) != len(messages):
            raise ValueError(f'friends({len(friends)}) 与 messages({len(messages)}) 长度必须一致')
        rt = _rt()
        results = []
        for friend, batch in zip(friends, messages):
            if isinstance(batch, str) or not hasattr(batch, '__iter__'):
                raise ValueError(f'{friend!r} 的消息必须是列表')
            for text in batch:
                results.append(rt.send_text(friend, text))   # 逐条过闸
        return results

    @staticmethod
    def check_new_messages(is_maximize: Optional[bool] = None,
                           search_pages: Optional[int] = None,
                           close_weixin: Optional[bool] = None,
                           *, open_chat: bool = False):
        """检查会话列表里的新消息。

        :param open_chat: 是否真的打开会话去取正文。
            **Linux 默认 False**（与 Windows 的差异，见 docs/DEVIATIONS.md）：
            默认只返回 ``{会话名: 未读数}``，不点击任何会话；传 True 时才逐个打开，
            且仍然受 AllowList 约束（不在名单里的会话会被跳过并写审计）。
        """
        rt = _rt()
        rows = rt.session_rows()
        summary = sessions.unread_summary(rows)
        if not open_chat:
            return summary
        out = {}
        for name, count in summary.items():
            try:
                rt.config.policy.allow.check(name)
            except Exception:
                rt.config.policy.audit.record('check_new_messages', name,
                                              dry_run=rt.config.policy.dry_run,
                                              ok=False, note='not_in_allowlist')
                continue
            rt.open_chat(name)
            out[name] = rt.read_messages(max(count, 1))
        return out

# --------------------------------------------------------------------------- #
# 工具
# --------------------------------------------------------------------------- #
#: Linux 独有的扩展（Windows 上游没有这些名字）。
#: 它们**不写进** `_registry.py` —— 注册表由 AST 从 Windows 源码生成，
#: 对齐率分母必须是 Windows 公开接口面（141 项），混进扩展会虚增对齐率。
LINUX_ONLY_TOOLS = ('acquire_single_instance', 'is_single_instance_held')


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
        r'''微信可执行文件路径（可选复制到剪贴板）。

        Windows：`src/pyweixin/WeChatTools.py` `Tools.where_weixin` 从注册表
        `Software\Tencent\Weixin` 的 `InstallPath` 拼 `Weixin.exe`，
        `copy_to_clipboard=True` 时写系统剪贴板。
        Linux：没有注册表，改为"路径候选表 + `which`"；剪贴板用 X11 selection。
        '''
        from ..platform.linux.driver import find_wechat_binary
        path = find_wechat_binary()
        if path and copy_to_clipboard:
            from ..platform.linux.x11 import X11
            X11().set_clipboard_text(path)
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

    # ---- 数据目录（纯文件系统，不需要 UI） ---------------------------- #
    @staticmethod
    def _paths():
        from . import paths
        p = paths.resolve()
        if p is None:
            raise LinuxRuntimeError('not_found', '找不到微信数据目录（~/Documents/xwechat_files）')
        return p

    @staticmethod
    def where_wxid_folder(open_folder: bool = False) -> str:
        """当前账号目录 `<root>/<wxid>`。"""
        path = Tools._paths().wxid_folder
        if open_folder:
            raise NotImplementedError('[pyweixin.linux] open_folder=True 需要文件管理器，暂不支持')
        return path

    @staticmethod
    def where_msg_folder(open_folder: bool = False) -> str:
        """`<账号>/msg`。"""
        return Tools._paths().msg_folder

    @staticmethod
    def where_db_folder(open_folder: bool = False) -> str:
        """`<账号>/db_storage`（只读，不解析）。"""
        return Tools._paths().db_folder

    @staticmethod
    def process_audios(audios: list, audio_length: int = 60):
        """读音频文件并按语音上限截断（对应 Windows `utils.process_audios`）。

        Windows 版在共享 utils.py 顶层 import win32gui（Linux 导入即炸），
        Linux 版独立为 `linux/audio.py`；语义同（返回 [(sr, samples)]）。"""
        from . import audio as _audio
        return _audio.process_audios(audios, audio_length)

    @staticmethod
    def where_userlib_folder(open_folder: bool = False) -> str:
        """当前账号的用户库目录（`~/Documents/xwechat_files/<wxid_xxx_abcd>`）。

        Windows 读进程 cmdline 的 `--user-lib-dir`（WeChatTools.py）——Linux
        二进制无该参数（2026-12-01 全机取证）。改为**目录约定 + 进程映射反查**：
        `paths.account_from_process()`（/proc/<pid>/maps 里映射最多的账号目录，
        与 Windows 语义等价），失败退化到 mtime 最新账号（current_account）。"""
        return Tools._paths().wxid_folder

    @staticmethod
    def where_chatfiles_folder(open_folder: bool = False) -> str:
        """`<账号>/msg/file` 聊天文件目录。"""
        return Tools._paths().chatfiles_folder

    @staticmethod
    def where_video_folder(open_folder: bool = False) -> str:
        """`<账号>/msg/video`。"""
        return Tools._paths().video_folder

    @staticmethod
    def where_favoriteTemp_folder(open_folder: bool = False) -> str:
        """`<账号>/db_storage/favorite` 收藏缓存。"""
        return Tools._paths().favorite_temp_folder

    @staticmethod
    def get_current_wxid() -> str:
        """当前登录账号的 wxid（由"热点文件 mtime 最新"的账号目录推导）。"""
        return Tools._paths().wxid

    # ---- 只查不点 / 纯导航 --------------------------------------------- #
    @staticmethod
    def find_Popover():
        """找当前可见的浮层（弹层/菜单）。找不到返回 None，**不点击**。"""
        rt = _rt()
        try:
            win = rt.client.main_window().resolve()
            win_rect = win.rectangle()
        except Exception:
            win_rect = None
        # 主界面那几个常驻列表不是浮层，必须排除，否则会误报
        main_lists = set(empirical.SESSION_LIST_TITLES) | set(empirical.MESSAGE_LIST_TITLES) \
            | set(empirical.CONTACTS_LIST)
        for el in rt.app_elements():
            if el.role not in ('list', 'menu', 'frame', 'dialog'):
                continue
            if not el.is_visible():
                continue
            if el.role == 'list' and (el.window_text() or '').strip() in main_lists:
                continue
            try:
                rect = el.rectangle()
            except Exception:
                continue
            if win_rect and rect.width * rect.height > 0.5 * win_rect.width * win_rect.height:
                continue
            if el.role in ('frame', 'dialog') and (el.window_text() or '') in empirical.MAIN_WINDOW_TITLES:
                continue
            return el
        return None

    @staticmethod
    def collapse_contacts(main_window=None, contact_list=None):
        """把通讯录里已展开的分区逐个收起（纯导航）。返回收起的个数。"""
        rt = _rt()
        if contact_list is None:
            try:
                contact_list, _ = Navigator.open_contacts()
            except Exception:
                return 0
        count = 0
        for el in list(contact_list.children()):
            name = (el.window_text() or '').strip()
            if not contacts.is_section_header(name):
                continue
            if contacts.is_collapsed(contact_list, el):
                continue
            rt.click_element(el)
            time.sleep(0.25)
            count += 1
        return count

    @staticmethod
    def collapse_contact_manage(contacts_manage=None):
        """通讯录管理窗口的分区收起（纯导航，只点分区行）。

        2026-12-07 重写：旧实现按「列表名含'管理'」找容器（4.13 管理窗的列表
        无此名 -> 必抛 not_found）；现走 panels.open_contacts_manage 开窗 +
        panels.collapse_contact_manage 逐级收起（2026-12-06 Xfce 复测入口可开）。
        `contacts_manage` 参数保留兼容（忽略，按当前实测窗为准）。"""
        from . import panels as _p
        _p.open_contacts_manage(_rt())
        return _p.collapse_contact_manage(_rt())

    @staticmethod
    def cancel_pin(main_window=None):
        """取消主窗口置顶。裸 Xvfb 无窗口管理器时返回 False（不报错）。"""
        rt = _rt()
        hwnd = Tools.get_weixin_hwnd()
        if hwnd is None:
            return False
        try:
            return bool(rt.x11.remove_window_above(hwnd))
        except Exception:
            return False

    @staticmethod
    def acquire_single_instance(name: str = 'wechat'):
        """获取单实例锁（`flock`），防止两个脚本同时驱动同一个微信窗口。

        上游 Windows 版没有互斥锁（未用 `CreateMutex`），这是 Linux 侧补的护栏。

        :return: `InstanceGuard`，支持 `with`；进程退出时内核自动释放。
        :raises SingleInstanceError: 已有另一个实例持有锁（`kind='already_running'`）。
        """
        return single_instance.acquire(name)

    @staticmethod
    def is_single_instance_held(name: str = 'wechat') -> bool:
        """只探测锁是否被别人持有，**不抢占**。"""
        return single_instance.is_held(name)

    @staticmethod
    def activate_chatList(chatList=None):
        """把焦点放到消息列表上（点一下列表中部，只读）。"""
        rt = _rt()
        el = chatList if chatList is not None else rt.client.message_list()
        target = el.resolve() if hasattr(el, 'resolve') else el
        target.click_input()
        return True

    @staticmethod
    def select_chatList(main_window=None):
        """选中消息列表里最新的一条非系统消息（只读，不打开任何会话）。"""
        rt = _rt()
        container = rt.client.message_list()
        items = [el for el in container.children()
                 if (el.window_text() or '').strip()
                 and not empirical.TIME_ONLY.match((el.window_text() or '').strip())]
        if not items:
            return None
        last = items[-1]
        last.click_input()
        return last

    @staticmethod
    def get_search_result(friend: str, search_result=None):
        """在已展开的搜索结果列表里按名字查找（**只读，不点击**）。"""
        rt = _rt()
        target = (friend or '').strip()
        if not target:
            return None
        container = search_result
        if container is None:
            for el in rt.app_elements():
                if el.role == 'list' and el.is_visible():
                    container = el
                    break
        if container is None:
            return None
        for el in container.children():
            if target in (el.window_text() or ''):
                return el
        return None

    # ---- 纯函数工具 ---------------------------------------------------- #
    @staticmethod
    def match_duration(duration: str):
        """`'30s'` / `'2min'` / `'1h'` → 秒；非法返回 None。"""
        return empirical.parse_duration(duration)

    @staticmethod
    def is_group_chat(main_window=None) -> bool:
        """判断当前聊天界面是否是群聊（对应 Windows `Tools.is_group_chat`）。

        Windows 靠 `current_chat_count_label`（auto_id）控件**存在**判断；Linux
        无 automation_id，语义等价物是标题栏里的成员数标签「(8)」——可见
        label、文本形如 ``(N)``、位于顶部标题行。与 Windows 同为"存在性判据"。
        """
        import re as _re
        for el in _rt().app_elements():
            if (getattr(el, 'role', '') or '').lower() not in ('label', 'text'):
                continue
            try:
                if not el.is_visible():
                    continue
                rect = el.rectangle()
            except Exception:
                continue
            # 标题行区域(主窗口顶部) + 小标签,避免命中消息/列表里的 "(N)" 文本
            if rect.top > 150 or rect.width > 80:
                continue
            if _re.fullmatch(r'\(\d+\)', (el.window_text() or '').strip()):
                return True
        return False

    @staticmethod
    def activate_chatHistoryList(chat_history_list):
        """激活聊天记录列表（对应 Windows `Tools.activate_chatHistoryList`）。"""
        return history.activate_chatHistoryList(_rt(), chat_history_list)

    @staticmethod
    def activate_momentsList(moments_list=None):
        """激活朋友圈列表（对应 Windows `Tools.activate_momentsList`）。"""
        return moments.activate_moments_list(_rt(), moments_list)

    @staticmethod
    def is_sns_at_bottom(listview=None, listitem=None) -> bool:
        """朋友圈是否滚到底（对应 Windows `Tools.is_sns_at_bottom`）。

        Linux 无 class_name，语义等价：滚一步后首项不变（is_scrollable 同判据）。
        """
        return moments.is_sns_at_bottom(_rt(), listview, listitem)

    @staticmethod
    def select_chatHistoryList(chat_history_window):
        """选中聊天记录窗口内最新一条（对应 Windows `Tools.select_chatHistoryList`）。"""
        return history.select_chatHistoryList(_rt(), chat_history_window)

    @staticmethod
    def _fresh_rows(rt, list_control):
        """重新取列表行文本。

        **不能直接用 `list_control.children()`**：那个方法读的是绑定时捕获的
        快照（`_snap`），快照有 0.3s 缓存且不会自动刷新。实测（2026-12-01）
        滚动后列表首项明明从「25级管理科学与工程」变成了「赵天」，
        但 `children()` 返回的仍是旧内容 —— 于是 `is_scrollable()` **恒返回
        False**（"列表滚不动"），实际是读到了残影。

        这里强制重取快照（`force=True`），保证读到滚动后的真实状态。
        """
        rect = list_control.rectangle()
        # 用新快照重新解析同名同位置的 list 元素
        try:
            snap = rt.client.backend.session.snapshot(
                rt.client.main_window().resolve()._snap.app_name, force=True)
        except Exception:
            return [(el.window_text() or '') for el in list_control.children()]
        name = (list_control.window_text() or '').strip()
        for node in snap.nodes:
            if node.role == 'list' and (node.name or '').strip() == name \
                    and node.x == rect.left and node.y == rect.top:
                from ..platform.linux.element import LinuxElement
                el = LinuxElement(node, snap, rt.client.backend.session,
                                  rt.client.backend.x11)
                return [(c.window_text() or '') for c in el.children()]
        return [(el.window_text() or '') for el in list_control.children()]

    @staticmethod
    def is_scrollable(list_control, back: str = 'top') -> bool:
        """列表能否竖直滚动：滚一下看首/末项是否变化，然后恢复。

        注意：比较前后内容时必须**重取快照**，否则读到的是滚动前的残影
        （见 `_fresh_rows` 的说明）。
        """
        rt = _rt()
        rows = list_control.children()
        if not rows:
            return False
        before = Tools._fresh_rows(rt, list_control)
        try:
            rt.x11.scroll(*_center_of(list_control), 3)
            time.sleep(0.6)
            after = Tools._fresh_rows(rt, list_control)
        finally:
            try:
                rt.x11.scroll(*_center_of(list_control), -6 if back == 'top' else 6)
                time.sleep(0.4)
            except Exception:
                pass
        return before != after

    @staticmethod
    def get_next_item(listview, listitem):
        """取列表中某个条目的下一个；已是最后一个或不在列表里返回 None。"""
        rows = listview.children()
        for i, el in enumerate(rows):
            if el.window_text() == listitem.window_text() and \
                    el.rectangle() == listitem.rectangle():
                return rows[i + 1] if i + 1 < len(rows) else None
        return None

    @staticmethod
    def is_my_bubble(bubble, left_width: int = empirical.BUBBLE_LEFT_WIDTH,
                     threshold: int = empirical.BUBBLE_THRESHOLD):
        """判断一条消息是否自己发的。

        **Windows 也是这么做的**：`Tools.is_my_bubble` 不读 UIA 属性，而是截图后
        统计消息左侧 65px 里"非背景"的像素数，有头像就是对方发的；超长消息
        （top<0）改判右侧绿色像素。Linux 侧沿用同一套启发式，只是截图换成
        ffmpeg 的 RGB24 直出（不引入 Pillow）。

        :param bubble: `LinuxElement` / `(x, y, w, h)` / 带 `rectangle()` 的对象
        :return: True=自己 / False=对方 / None=无法判定（矩形空、截图失败）
        """
        rt = _rt()
        return pixels.is_my_bubble(rt.x11, bubble, left_width=left_width,
                                   threshold=threshold)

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
    def find_friend_in_SessionList(friend: str,
                                   is_maximize: Optional[bool] = None,
                                   search_pages: Optional[int] = None):
        """在会话列表里查找好友（**只读，不点击**）。

        :return: ``(is_find, row)``。与 Windows 的差异：第二项返回 `ChatRow`
            而不是主窗口对象（见 docs/DEVIATIONS.md）。
        """
        rt = _rt()
        row = sessions.find_session_row(rt.session_rows(), friend)
        return (row is not None, row)

    @staticmethod
    def open_chat_history(friend: str, TabItem: str = None,
                          search_pages=None, is_maximize=None,
                          close_weixin=None):
        """打开好友/群聊的聊天记录窗口（对应 Windows `Navigator.open_chat_history`）。

        返回聊天记录 frame 元素（Windows 返回 WindowSpecification；语义等价，
        可直接传给 `utils.traverse_chatHistoryList`）。分区名差异见
        `linux.history.open_chat_history` docstring（无「群成员」分区）。
        """
        return history.open_chat_history(_rt(), friend, TabItem)

    @staticmethod
    def open_friend_profile(friend: str, is_maximize: Optional[bool] = None,
                            search_pages: Optional[int] = None):
        """打开好友资料页（对应 Windows `Navigator.open_friend_profile`）。

        返回资料页字段 dict（Windows 返回 (pane, main_window) 元组；Linux 同
        `open_chatinfo` 约定返回只读 dump）。
        """
        els = contacts.open_profile_pane(_rt(), friend)
        return contacts.parse_profile(els)

    @staticmethod
    def open_my_profile(is_maximize: Optional[bool] = None):
        """打开「我」的资料浮层（对应 Windows `Navigator.open_my_profile`）。

        返回浮层字段 dict（Windows 返回 (pane, main_window)；同 open_chatinfo
        约定）。真机：侧边栏「微信」按钮上方头像位 (211,110) 命中。
        """
        els = contacts.open_my_profile(_rt())
        return contacts.parse_my_profile(els)

    @staticmethod
    def open_settings(is_maximize: Optional[bool] = None,
                      close_weixin: Optional[bool] = None):
        """打开微信设置界面（对应 Windows `Navigator.open_settings`）。

        复用已真机验证的 `settings.open_settings`（六大分类、复选框/下拉框
        全可读 —— change_style/change_fontsize 等就是这么验的）。
        """
        return settings.open_settings(_rt())

    @staticmethod
    def open_moments(is_maximize: Optional[bool] = None,
                     close_weixin: Optional[bool] = None):
        """打开朋友圈（对应 Windows `Navigator.open_moments`）。

        侧边栏「朋友圈」入口（post_moments/dump_recent_posts 同链）。⚠ 帖子
        内的 Web 内容（图片/链接卡）可读性受 Web 容器限制（旧注 a11y 标记）。
        """
        return moments.open_moments(_rt())

    @staticmethod
    def open_chatSearch_window(keyword: str = None,
                               window_maximize: Optional[bool] = None,
                               is_maximize: Optional[bool] = None,
                               close_weixin: Optional[bool] = None):
        """打开聊天记录搜索窗口（对应 Windows `Navigator.open_chatSearch_window`）。

        ⚠ 入口差异（已记录）：Windows 走顶部搜索框；Linux 走**已真机确认的**
        聊天信息面板「查找聊天内容」按钮（1172,247）。对当前会话操作；
        `keyword` 只粘贴不回车（纯浏览，search.search 同安全约定）。
        """
        rt = _rt()
        friend = rt.current_chat()
        if not friend:
            raise LinuxRuntimeError('not_found', '当前没有打开的会话')
        return history.open_chat_search(rt, friend, keyword)

    @staticmethod
    def open_friend_moments(friend: str, search_pages: Optional[int] = None,
                            is_maximize: Optional[bool] = None,
                            close_weixin: Optional[bool] = None):
        """打开好友朋友圈（对应 Windows `Navigator.open_friend_moments`）。

        资料页「朋友圈」行 -> 好友 feed；返回 feed 行元素集。
        """
        return moments.open_friend_moments(_rt(), friend)

    @staticmethod
    def open_seperate_dialog_window(friend: str, select: bool = True,
                                    is_maximize: Optional[bool] = None,
                                    window_minimize: Optional[bool] = None,
                                    close_weixin: Optional[bool] = None):
        """单独打开某好友的聊天窗口（对应 Windows 同名）。

        会话行双击 -> 独立聊天窗（2026-12-03 真机取证：922x892 独立微信窗）。
        """
        return contacts.open_seperate_dialog_window(_rt(), friend, select,
                                                    bool(window_minimize))

    @staticmethod
    def open_note(is_maximize=None, close_weixin=None):
        """打开笔记编辑窗（对应 Windows `Navigator.open_note`）。

        收藏 -> 「笔记」分类 -> 单击笔记项 -> 笔记窗（2026-12-04 真机链路
        重映射并复验；旧双击映射为缺陷，见 api-surface 注）。"""
        return collections.open_note(_rt())

    @staticmethod
    def search_official_account(name: str, load_delay: float = None,
                                subscribe: bool = False, is_maximize=None,
                                close_weixin=None):
        """按名称打开公众号正文流（对应 Windows `Navigator.search_official_account`）。

        Linux 路由=通讯录「公众号、服务号」名单（2026-12-04 follow-up v2；
        **仅已关注 OA**，Windows 搜索窗可开未关注——差异见 api-surface 注）。
        精确名匹配；同名歧义抛 CollectionsError；查无抛
        NoResultsError('查无此公众号!')（Windows 同形）；`subscribe=True`=
        关注（账号状态改变）显式 NotImplementedError。返回读取 dict。"""
        return collections.open_official_account(
            _rt(), name, load_delay=1.5 if load_delay is None else load_delay,
            subscribe=subscribe)

    @staticmethod
    def open_chatinfo(friend: str, is_maximize: Optional[bool] = None,
                      search_pages: Optional[int] = None):
        """打开某个会话的「聊天信息」面板并只读 dump。

        :return: ``{'name','notice','member_count','members':[{'index','name','bbox'}]}``
        """
        rt = _rt()
        rt.require_login()
        rt.open_chat(friend)
        info = panels.open_chat_info(rt)
        try:
            # 关面板：点「关闭」按钮，不按 Esc（会叠出退出登录框）
            dismiss.close_panel(rt)
            time.sleep(0.2)
        except Exception:
            pass
        return info

    @staticmethod
    def open_collections(is_maximize: Optional[bool] = None):
        """打开收藏面板并读取条目（**只读，不点任何条目**）。"""
        return panels.open_collections(_rt())

    @staticmethod
    def open_add_friend_panel(is_maximize=None, close_weixin=None):
        """打开「快捷操作」弹层并只读 dump 条目（不点条目）。

        2026-12-06 Xfce 复测翻案：入口实测可开。返回 `{'opened', 'items'}`。"""
        return panels.open_add_friend_panel(_rt())

    @staticmethod
    def open_miniprogram_pane(is_maximize=None, window_maximize=None, close_weixin=None):
        """打开小程序面板（2026-12-09 翻案：侧栏「小程序面板」直达，实测可开）。

        「只是要求打开」——面板内嵌主窗（最近使用/我的常用网格视觉可读、
        a11y 暗，内容读取仍受限）。返回 `{'opened', 'surface'}`。"""
        return panels.open_miniprogram_pane(_rt())

    @staticmethod
    def open_chatfiles(is_maximize=None, window_maximize=None, close_weixin=None):
        """打开「聊天文件」窗并读文件行（对应 Windows WeChatTools.py:1260）。

        2026-12-08 老板 Windows 实测指路后翻案：入口在侧栏底部「更多」弹出
        菜单的「聊天文件」（不在聊天信息面板）。返回 `{'opened', 'rows'}`。"""
        return panels.open_chatfiles(_rt())

    @staticmethod
    def open_contacts_manage(is_maximize=None, close_weixin=None):
        """打开「通讯录管理」窗并只读读分区（2026-12-06 翻案：入口可开）。"""
        return panels.open_contacts_manage(_rt())

    @staticmethod
    def search_friend(friend: str, is_maximize: Optional[bool] = None):
        """搜索好友：**只输入关键字并返回结果，不选中、不回车、不打开会话**。"""
        return panels.search_friend(_rt(), friend)

    @staticmethod
    def open_contacts(is_maximize: Optional[bool] = None):
        """打开通讯录，返回 `(通讯录列表, 主窗口)`（只读导航）。"""
        rt = _rt()
        for el in rt.app_elements():
            if el.role in ('push button', 'button') and el.is_visible() \
                    and (el.window_text() or '').strip() in empirical.SIDEBAR_CONTACTS:
                rt.click_element(el)
                time.sleep(0.8)
                break
        # 返回**定位器**而不是元素：滚动后要能重新解析，否则一直读旧快照
        for title in empirical.CONTACTS_LIST:
            spec = rt.driver.desktop().window(role='list', title=title)
            if spec.exists():
                return spec, rt.client.main_window()
        raise LinuxRuntimeError('not_found', '没有找到通讯录列表')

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

    @staticmethod
    def auto_reply_to_friend(dialog_window, duration: str, callback,
                             contexts: list = None, save_file: bool = False,
                             save_media: bool = False, target_folder: str = None,
                             close_dialog_window: bool = True, *,
                             on_reply=None):
        """对单个会话自动回复（对应 Windows `AutoReply.auto_reply_to_friend`）。

        `callback(消息, contexts) -> 回复文本`；空返回 = 不回复。
        `save_file`/`save_media` 与 Windows 同为监听器参数，Linux 监听器未实现
        该两项（显式报错）。`on_reply` 为测试注入的发送器。
        """
        return autoreply.auto_reply_to_friend(
            _rt(), dialog_window, duration, callback, contexts,
            save_file, save_media, target_folder, close_dialog_window,
            on_reply=on_reply)

    @staticmethod
    def auto_reply_messages(callback, duration: str, chatOnly: bool = False,
                            maxPages: int = 1, never_reply: list = None,
                            scroll_delay: float = 0.5,
                            is_maximize=None, close_weixin=None, *,
                            on_reply=None):
        """扫描会话未读并自动回复（对应 Windows `AutoReply.auto_reply_messages`）。

        `callback(好友, 消息) -> 回复文本`；`chatOnly` 跳过群聊；`never_reply`
        黑名单；`maxPages=0` 只处理置顶区（Windows 官方安全模式）。
        """
        return autoreply.auto_reply_messages(
            _rt(), callback, duration, chatOnly, maxPages, never_reply,
            scroll_delay, on_reply=on_reply)


@compat.finalize
class Call:
    '''语音/视频通话（C 级：无头环境无音视频设备）。'''


@compat.finalize
class Collections:
    '''收藏与笔记。'''

    @staticmethod
    def cardLink_to_url(number: int = 5, delete: bool = False,
                        scroll_delay: float = 0.15, load_delay: float = 0.5,
                        is_maximize=None, close_weixin=None):
        """获取收藏卡片链接的 url（对应 Windows `Collections.cardLink_to_url`）。

        返回 ``{url: 标题}``。`delete=True` **真删收藏卡（破坏性）**——真机
        只用 False；删除分支单测覆盖，真机执行需人工明确授权。
        """
        return collections.cardLink_to_url(_rt(), number, delete, scroll_delay,
                                           load_delay)

    @staticmethod
    def save_files(number: int, target_folder: str = None,
                   scroll_delay: float = 0.15, load_delay: float = 0.5,
                   is_maximize=None, close_weixin=None):
        """保存收藏里的文件（对应 Windows `Collections.save_files`）。

        右键「复制」-> `save_pasted_file` 落盘；返回 ``[(时间戳, 文件名)]``。
        """
        return collections.save_files(_rt(), number, target_folder,
                                      scroll_delay, load_delay)

    @staticmethod
    def take_notes(text: str = None, files: list = None,
                   share_moments: bool = False, is_maximize=None,
                   close_weixin=None):
        """新建微信笔记（对应 Windows `Collections.take_notes`）。

        `share_moments=True` = 发朋友圈（破坏性）：显式 NotImplementedError。
        ⚠ 保存会在笔记列表留下新条目（状态改变），真机演练需人工授权。
        """
        return collections.take_notes(_rt(), text, files, share_moments)

    @staticmethod
    def save_notes(number: int, target_folder: str = None,
                   scroll_delay: float = 0.1, load_delay: float = 1.5,
                   is_maximize=None, close_weixin=None):
        """收藏笔记导出为 Markdown（对应 Windows `Collections.save_notes`）。

        返回 ``[时间戳, ...]``（Windows 同形）。
        """
        return collections.save_notes(_rt(), number, target_folder,
                                      scroll_delay, load_delay)

    @staticmethod
    def collect_offAcc_articles(name: str, number: int, delay: float = 1.5,
                                is_maximize=None, close_weixin=None):
        """获取公众号文章链接（对应 Windows `Collections.collect_offAcc_articles`）。

        OA 打开=列表模式列表导航（`search_official_account` 同路由）；链接
        抽取=右键「复制链接」+剪贴板。**只读**：不点文章正文/关注/收藏。"""
        return collections.collect_offAcc_articles(_rt(), name, number, delay)


@compat.finalize
class Contacts:
    """通讯录、联系人、群成员（只读枚举）。"""

    @staticmethod
    def get_tags(is_maximize: Optional[bool] = None, close_weixin=None):
        """通讯录管理窗「标签」分区条目（标签名+人数行）。只读导航。"""
        from . import panels as _p
        _p.open_contacts_manage(_rt())
        return _p.manage_section_items(_rt(), '标签')

    @staticmethod
    def get_recent_groups(is_maximize: Optional[bool] = None, close_weixin=None):
        """通讯录管理窗「最近群聊」分区条目（群名+人数行）。只读导航。"""
        from . import panels as _p
        _p.open_contacts_manage(_rt())
        return _p.manage_section_items(_rt(), '最近群聊')

    @staticmethod
    def get_friends_info(is_maximize: Optional[bool] = None,
                         close_weixin: Optional[bool] = None):
        """通讯录里「联系人」分区的备注名列表（``list[str]``）。

        与 Windows 一致：**同名好友只保留一个**（虚拟列表滚动去重导致）。
        需要滚动统计请用 `get_friends_rows()`。
        """
        names, _ = Contacts.get_friends_rows()
        return names

    @staticmethod
    def get_friends_rows(is_maximize: Optional[bool] = None,
                         max_screens: int = 5, step: int = 3,
                         close_weixin: Optional[bool] = None):
        """返回 `(名称列表, ScrollStats)`，带滚动统计便于调参。"""
        rt = _rt()
        container, _ = Navigator.open_contacts()
        return contacts.collect_section(rt, container, '联系人',
                                        max_screens=max_screens, step=step)

    @staticmethod
    def get_groups_info(is_maximize: Optional[bool] = None,
                        close_weixin: Optional[bool] = None):
        """通讯录里「群聊」分区的名称列表。"""
        rt = _rt()
        container, _ = Navigator.open_contacts()
        names, stats = contacts.collect_section(rt, container, '群聊',
                                                max_screens=8, step=3)
        return names

    @staticmethod
    def get_friend_profile(friend: str, head_image: str = None,
                           search_pages: Optional[int] = None,
                           is_maximize: Optional[bool] = None,
                           close_weixin: Optional[bool] = None):
        """获取好友资料（对应 Windows `Contacts.get_friend_profile`）。

        返回资料页可读字段 dict（显示名/昵称/微信号/地区/备注/共同群聊/来源/
        添加时间）。`head_image` 头像导出未移植（显式报错，不静默忽略）。
        """
        return contacts.get_friend_profile(_rt(), friend, head_image)

    @staticmethod
    def get_friends_detail(interval: float = 0.1, is_maximize: Optional[bool] = None,
                           close_weixin: Optional[bool] = None,
                           is_json: bool = False):
        """获取通讯录内好友信息（对应 Windows `Contacts.get_friends_detail`）。

        逐行点通讯录联系人 -> 资料页 -> 字段 dict；`is_json=True` 返回 json
        串。Linux 扩展：可传 `limit` 限前 N 个（经 contacts.get_friends_detail）。
        """
        return contacts.get_friends_detail(_rt(), interval, is_maximize,
                                           close_weixin, is_json)

    @staticmethod
    def get_wecom_friends_detail(interval: float = 0.1,
                                 is_maximize: Optional[bool] = None,
                                 close_weixin: Optional[bool] = None,
                                 is_json: bool = False):
        """企业微信联系人详情（对应 Windows 同名）。「企业微信联系人」分区
        逐行采集（get_friends_detail 同内核）。"""
        return contacts.get_wecom_friends_detail(_rt(), interval, is_maximize,
                                                 close_weixin, is_json)

    @staticmethod
    def get_serAcc_detail(interval: float = 0.1,
                          is_maximize: Optional[bool] = None,
                          close_weixin: Optional[bool] = None,
                          is_json: bool = False):
        """服务号详情（对应 Windows 同名）。⚠ Linux 公众号/服务号同一分区
        （已记录差异），与 get_offAcc_detail 返回同一切片。"""
        return contacts.get_serAcc_detail(_rt(), interval, is_maximize,
                                          close_weixin, is_json)

    @staticmethod
    def get_offAcc_detail(interval: float = 0.1,
                          is_maximize: Optional[bool] = None,
                          close_weixin: Optional[bool] = None,
                          is_json: bool = False):
        """公众号详情（对应 Windows 同名）。与 get_serAcc_detail 同分区
        同切片（已记录差异）。"""
        return contacts.get_offAcc_detail(_rt(), interval, is_maximize,
                                          close_weixin, is_json)

    @staticmethod
    def check_my_info(head_image: str = None, is_maximize: Optional[bool] = None,
                      close_weixin: Optional[bool] = None):
        """查看个人信息（对应 Windows `Contacts.check_my_info`）。

        返回 ``{'昵称','微信号','wxid','地区'}``（Windows 同键集）；
        `head_image` 头像导出未移植（显式报错）。
        """
        return contacts.check_my_info(_rt(), head_image)

    @staticmethod
    def get_common_groups(friend: str, is_maximize: Optional[bool] = None,
                          search_pages: Optional[int] = None,
                          close_weixin: Optional[bool] = None):
        """获取我与某好友的共同群聊名称（对应 Windows `Contacts.get_common_groups`）。"""
        return contacts.get_common_groups(_rt(), friend)

    @staticmethod
    def get_wecom_friends_info(is_maximize: Optional[bool] = None,
                               close_weixin: Optional[bool] = None):
        """通讯录里「企业微信联系人」分区的名称列表。"""
        rt = _rt()
        container, _ = Navigator.open_contacts()
        try:
            names, _ = contacts.collect_section(rt, container, '企业微信联系人',
                                                max_screens=4, step=3)
        except Exception:
            names = []
        return names

    @staticmethod
    def get_offAcc_info(is_maximize: Optional[bool] = None,
                        close_weixin: Optional[bool] = None):
        """通讯录里「公众号」分区的名称列表。

        注意：Linux 客户端把公众号与服务号合并成 `公众号、服务号N` 一个分区，
        所以本方法与 `get_serAcc_info` 返回的是**同一份列表**（见 DEVIATIONS）。
        """
        return Contacts._combined_official(close_weixin=close_weixin)

    @staticmethod
    def get_serAcc_info(is_maximize: Optional[bool] = None,
                        close_weixin: Optional[bool] = None):
        """「服务号」名称列表；同上，与 `get_offAcc_info` 共用合并分区。"""
        return Contacts._combined_official(close_weixin=close_weixin)

    @staticmethod
    def _combined_official(close_weixin: Optional[bool] = None):
        rt = _rt()
        container, _ = Navigator.open_contacts()
        try:
            names, _ = contacts.collect_section(rt, container, '公众号、服务号',
                                                max_screens=8, step=3)
        except Exception:
            names = []
        return names

    @staticmethod
    def get_groupMembers_info(is_maximize: Optional[bool] = None,
                              search_pages: Optional[int] = None,
                              close_weixin: Optional[bool] = None):
        """读取**当前会话**的群成员昵称列表（``list[str]``）。

        Windows 同名接口也是"读当前打开群聊的成员"。昵称缺失时该位置为空串，
        需要带坐标的明细请用 `get_groupMembers_rows()`。
        """
        rows = Contacts.get_groupMembers_rows(is_maximize=is_maximize,
                                              search_pages=search_pages,
                                              close_weixin=close_weixin)
        return [r['name'] for r in rows]

    @staticmethod
    def get_groupMembers_rows(is_maximize: Optional[bool] = None,
                              search_pages: Optional[int] = None,
                              close_weixin: Optional[bool] = None):
        """群成员明细：``[{'index','name','bbox'}]``（Linux 扩展，含坐标）。"""
        rt = _rt()
        rt.require_login()
        info = panels.open_chat_info(rt)
        try:
            dismiss.close_panel(rt)
            time.sleep(0.2)
        except Exception:
            pass
        return list(info.get('members', []))


@compat.finalize
class Files:
    """文件发送与导出。"""

    @staticmethod
    def save_chatfiles(friend: str, number: int, target_folder: str = None,
                       is_maximize=None, close_weixin=None):
        """导出与某好友/群聊的聊天文件（2026-12-08 翻案实现：入口=侧栏「更多」）。"""
        from . import files as _f
        return _f.save_chatfiles(_rt(), friend, number, target_folder)

    @staticmethod
    def export_recent_files(target_folder: str = None,
                            is_maximize=None, close_weixin=None):
        """导出最近聊天文件（同上入口；只读拷贝）。"""
        from . import files as _f
        return _f.export_recent_files(_rt(), target_folder)

    @staticmethod
    def export_wxfiles(year=None, month=None, target_folder: str = '',
                       *, dry_run: bool = True, kinds=None,
                       max_files: int = 2000, max_bytes: int = 2 * 1024 ** 3):
        """导出本地聊天文件（纯文件系统，不碰 UI）。

        **必须显式给 target_folder**；默认 ``dry_run=True`` 只返回清单。
        """
        from . import exporter, files
        lib = files.FileLibrary()
        return exporter.export(lib, target_folder, year=year, month=month,
                               kinds=kinds, max_files=max_files,
                               max_bytes=max_bytes, dry_run=dry_run)

    @staticmethod
    def export_videos(year=None, month=None, target_folder: str = '',
                      *, dry_run: bool = True, max_files: int = 2000,
                      max_bytes: int = 2 * 1024 ** 3):
        """导出本地聊天视频（同上，只取 video 类）。"""
        return Files.export_wxfiles(year=year, month=month,
                                    target_folder=target_folder, dry_run=dry_run,
                                    kinds={'video'}, max_files=max_files,
                                    max_bytes=max_bytes)

    @staticmethod
    def send_files_to_friend(friend: str, files: list,
                             with_messages: bool = False,
                             messages: list = None, messages_first: bool = False,
                             send_delay=None, is_maximize=None, close_weixin=None,
                             *, strategy: str = 'auto', verify: bool = True):
        """给单个会话发文件；可选先/后附文本。"""
        rt = _rt()
        result = media.send(rt, friend, list(files), strategy=strategy,
                            verify=verify)
        if with_messages and messages:
            if messages_first:
                # 先发文本需要重排：这里退化为"文本在前"的两次调用
                for text in messages:
                    rt.send_text(friend, text)
                return result
            for text in messages:
                rt.send_text(friend, text)
        return result

    @staticmethod
    def send_files_to_friends(friends: list, files_list: list,
                              with_messages: bool = False,
                              messages_list: list = None,
                              messages_first: bool = False, send_delay=None,
                              is_maximize=None, close_weixin=None,
                              *, strategy: str = 'auto', verify: bool = True):
        """给多个会话各发一批文件。"""
        if len(friends) != len(files_list):
            raise ValueError('friends 与 files_list 长度必须一致')
        rt = _rt()
        out = []
        for idx, (friend, files) in enumerate(zip(friends, files_list)):
            msgs = (messages_list[idx] if messages_list and idx < len(messages_list)
                    else None)
            out.append(Files.send_files_to_friend(
                friend, files, with_messages=with_messages, messages=msgs,
                messages_first=messages_first, strategy=strategy, verify=verify))
        return out


@compat.finalize
class FriendSettings:
    """好友设置。目前只做**可逆**的会话级开关：置顶、免打扰。

    删除/拉黑/改备注需要进入好友资料页，当前未打通（见 DEVIATIONS）。
    """

    @staticmethod
    def _session_row(rt, friend: str):
        for el in rt.app_elements():
            if el.role == 'list item' and el.is_visible() \
                    and (el.window_text() or '').startswith(friend) \
                    and el.rectangle().left < 500:
                return el
        raise LinuxRuntimeError('not_found', f'会话列表里找不到 {friend!r}')

    @staticmethod
    def _toggle(rt, friend: str, on_label: str, off_label: str,
                want_on: bool, *, verify: bool = True) -> dict:
        """打开会话菜单 → 点配对项 →（可选）重开菜单验证。"""
        from . import menu as menu_mod
        policy = rt.config.policy
        row = FriendSettings._session_row(rt, friend)
        items = menu_mod.open_session_menu(rt, row)
        names = [i.name for i in items]
        target = on_label if want_on else off_label
        if target not in names:
            menu_mod.close(rt)
            return {'friend': friend, 'changed': False,
                    'state': 'already', 'menu': names}
        if policy.dry_run:
            menu_mod.close(rt)
            policy.audit.record('session_toggle', friend, dry_run=True, ok=True,
                                note=target)
            return {'friend': friend, 'changed': False, 'dry_run': True,
                    'would_click': target}
        policy.rate.acquire()
        menu_mod.click_session_item(rt, items, target)
        time.sleep(1.0)
        state = None
        if verify:
            row2 = FriendSettings._session_row(rt, friend)
            names2 = [i.name for i in menu_mod.open_session_menu(rt, row2)]
            menu_mod.close(rt)
            state = 'on' if on_label in names2 else ('off' if off_label in names2 else None)
            policy.audit.record('session_toggle', friend, dry_run=False, ok=True,
                                note=f'{target} -> {state}')
        return {'friend': friend, 'changed': True, 'clicked': target, 'state': state}

    @staticmethod
    def pin_chat(friend: str, state: bool = True, search_pages=None,
                 is_maximize=None, close_weixin=None):
        """置顶/取消置顶（会话菜单「置顶 ↔ 取消置顶」）。"""
        return FriendSettings._toggle(_rt(), friend, '置顶', '取消置顶', bool(state))

    @staticmethod
    def mute_notification(friend: str, mute: bool = True, fold_chat: bool = False,
                          search_pages=None, is_maximize=None, close_weixin=None):
        """消息免打扰/允许消息通知（会话菜单「消息免打扰 ↔ 允许消息通知」）。

        `fold_chat=True` 需要先开免打扰，本函数暂不实现折叠（会抛错）。
        """
        if fold_chat:
            raise NotImplementedError(
                '[pyweixin.linux] fold_chat 尚未实现（需先免打扰再点"收进折叠的聊天"）')
        return FriendSettings._toggle(_rt(), friend, '消息免打扰',
                                      '允许消息通知', bool(mute))

    @staticmethod
    def star_friend(friend: str, state: int = 1, search_pages=None,
                    is_maximize=None, close_weixin=None):
        """设为/取消星标朋友（对应 Windows `FriendSettings.star_friend`）。"""
        return friend_settings.star_friend(_rt(), friend, state)

    @staticmethod
    def change_remark(friend: str, remark: str, description: str = None,
                      phoneNum: str = None, clear_phoneNum: bool = False,
                      search_pages=None, is_maximize=None, close_weixin=None):
        """修改备注/描述（对应 Windows `FriendSettings.change_remark`）。

        电话字段需「添加电话」二级流程，未移植（显式报错）。
        """
        return friend_settings.change_remark(_rt(), friend, remark, description,
                                             phoneNum, clear_phoneNum)

    @staticmethod
    def clear_chat_history(friend: str, search_pages=None,
                           is_maximize=None, close_weixin=None, *,
                           confirm: bool = False):
        """清空聊天记录（对应 Windows `FriendSettings.clear_chat_history`）。

        **默认只走到确认框然后点「取消」**（老板批示的 reach-confirm-then-cancel）；
        真删需显式 `confirm=True`。
        """
        return friend_settings.clear_chat_history(_rt(), friend, confirm=confirm)

    @staticmethod
    def delete_friend(friend: str, clear_chat_history: bool = False,
                      search_pages=None, is_maximize=None, close_weixin=None):
        """删除联系人（**不可逆**；只实现未真机演练，调用即授权）。"""
        return friend_settings.delete_friend(_rt(), friend,
                                             clear_chat_history=clear_chat_history)

    @staticmethod
    def block_friend(friend: str, state: int = 1, search_pages=None,
                     is_maximize=None, close_weixin=None):
        """加入/移出黑名单（**只实现未真机演练**，调用即授权）。"""
        return friend_settings.block_friend(_rt(), friend, state)

    @staticmethod
    def change_privacy(friend: str, chat_privacy=None, sns_privacy=None,
                      search_pages=None, is_maximize=None, close_weixin=None):
        """设置朋友权限（入口可点；逐项开关未取证，返回面板现状）。"""
        return friend_settings.change_privacy(_rt(), friend, chat_privacy,
                                              sns_privacy)

    @staticmethod
    def get_common_groups(friend: str, search_pages=None,
                          is_maximize=None, close_weixin=None):
        """共同群聊（与 `Contacts.get_common_groups` 同一实现）。"""
        return contacts.get_common_groups(_rt(), friend)


@compat.finalize
class Moments:
    '''朋友圈。'''

    @staticmethod
    def post_moments(text: str = '', medias: list = None, *,
                     commit: bool = True):
        """发表朋友圈（对应 Windows `Moments.post_moments`）。

        链：发表右键 -> 相册 -> 文件对话框装媒体（BL-2 驱动）-> 粘贴文本 ->
        ColorMatch 绿色发表键。**发表=账号可见动作**：`commit=False` 在最终
        发表前收手（单测钉死发表坐标绝不被点）。默认 True（Windows 真发）。
        """
        return moments.post_moments(_rt(), text, medias, commit=commit)

    @staticmethod
    def dump_recent_posts(recent: str = 'Today', number: int = None,
                          with_name: bool = False, save_detail: bool = False,
                          target_folder: str = None,
                          is_maximize=None, close_weixin=None):
        """只读采集朋友圈帖子（对应 Windows `Moments.dump_recent_posts`）。

        返回 ``[{name, content, time}]``；`save_detail` 存图链路未移植（显式报错）。
        """
        return moments.dump_recent_posts(_rt(), recent, number, with_name,
                                         save_detail, target_folder)

    @staticmethod
    def like_posts(recent: str = 'Today', with_name: bool = False,
                   number: int = None, callback=None,
                   is_maximize=None, close_weixin=None, *, commit: bool = True):
        """朋友圈点赞/评论（对应 Windows `Moments.like_posts`）。

        **点赞/评论=账号可见动作**：`commit=False` 在点「赞」之前收手。
        """
        return moments.like_posts(_rt(), recent, with_name, number, callback,
                                  commit=commit)

    @staticmethod
    def dump_friend_posts(friend: str, number: int, save_detail: bool = False,
                          target_folder: str = None, search_pages: int = None,
                          is_maximize=None, close_weixin=None):
        """采集好友朋友圈（对应 Windows `Moments.dump_friend_posts`）。

        返回 ``[{'内容','图片数量','视频数量','发布时间'}]``；`save_detail`
        未移植（显式报错）。
        """
        return moments.dump_friend_posts(_rt(), friend, number, save_detail,
                                         target_folder)

    @staticmethod
    def like_friend_posts(friend: str, number: int = None, callback=None,
                          search_pages: int = None, is_maximize=None,
                          close_weixin=None, *, commit: bool = True):
        """给好友朋友圈点赞/评论（对应 Windows `Moments.like_friend_posts`）。

        **点赞=账号可见动作**：commit=False 在点「赞」前收手。
        """
        return moments.like_friend_posts(_rt(), friend, number, callback,
                                         commit=commit)

    @staticmethod
    def post_notes(content: str = None, files: list = None, text: str = None,
                   is_maximize=None, close_weixin=None, *, commit: bool = True):
        """新建笔记并分享到朋友圈（对应 Windows `Moments.post_notes`）。

        **分享=发朋友圈（账号可见动作）**：commit=False 不点分享/发表。
        """
        return moments.post_notes(_rt(), content, files, text, commit=commit)


@compat.finalize
class Monitor:
    """消息监听。全部支持 `stop` / `duration` 双重中断，不会死循环。"""

    @staticmethod
    def listen_on_sessionList(duration: str = '30s', maxPages: Optional[int] = None,
                              scroll_delay: Optional[float] = None,
                              is_maximize: Optional[bool] = None,
                              close_weixin: Optional[bool] = None, *,
                              stop=None, interval: Optional[float] = None,
                              on_event=None, panel: Optional[dict] = None):
        """监听会话列表，返回 ``{会话名: 新增未读数}``（不打开会话）。

        Linux 附加：`panel`（可选 dict）会被填上监听现场 —— 跳过了几轮、
        最后成功在第几秒、停止原因。UI 暂时不可见（用户切到「通讯录」）时会
        跳过并计数；未登录或连续超上限会抛 `ListenAbandoned`（见 LINUX.md §3.4）。
        """
        rt = _rt()
        return monitor.listen_on_session_list(
            rt.client, duration=duration, interval=interval or scroll_delay or 1.0,
            stop=stop, on_event=on_event, panel=panel)

    @staticmethod
    def listen_on_newMessages(duration: str = '30s', maxPages: Optional[int] = None,
                              scroll_delay: Optional[float] = None,
                              is_maximize: Optional[bool] = None,
                              close_weixin: Optional[bool] = None, *,
                              stop=None, interval: Optional[float] = None,
                              on_event=None, panel: Optional[dict] = None):
        """监听会话列表，返回 ``{会话名: [{'unread','preview','ts'}]}``。

        `panel` 的含义同 `listen_on_sessionList`。
        """
        rt = _rt()
        return monitor.listen_on_new_messages(
            rt.client, duration=duration, interval=interval or scroll_delay or 1.0,
            stop=stop, on_event=on_event, panel=panel)

    @staticmethod
    def listen_on_chat(dialog_window=None, duration: str = '30s',
                       groupMembers: Optional[list] = None,
                       save_file: bool = False, save_media: bool = False,
                       target_folder: Optional[str] = None,
                       close_dialog_window: bool = False, *,
                       stop=None, interval: float = 1.0, on_event=None):
        """监听**当前已打开**会话里的新消息。

        `groupMembers` / `save_file` / `save_media` / `target_folder` 尚未实现，
        传了会抛 NotImplementedError（不静默忽略）。
        """
        if groupMembers or save_file or save_media or target_folder:
            raise NotImplementedError(
                '[pyweixin.linux] listen_on_chat 的 groupMembers/save_file/'
                'save_media/target_folder 尚未实现（等级 B，阶段 S2）')
        rt = _rt()
        return monitor.listen_on_chat(rt.client, dialog_window, duration=duration,
                                      interval=interval, stop=stop, on_event=on_event)


@compat.finalize
class Settings:
    """微信设置项。

    实测（2026-12-01）：设置面板**不是自绘**，AT-SPI 有完整节点 ——
    `frame '设置'` + 6 个分类按钮 + `combo box`（外观/语言/翻译）
    + `slider`（字体大小）+ 多个 `check box`。详见 docs/MENU-MAP.md 9.7。

    所有方法都**按节点身份**点击（role + name），不盲点坐标。
    """

    @staticmethod
    def open_settings(is_maximize: Optional[bool] = None,
                      close_weixin: Optional[bool] = None):
        """打开设置面板（侧边栏「更多」→「设置」），返回面板 dump。"""
        rt = _rt()
        rt.require_login()
        settings.open_settings(rt)
        return settings.dump_current_page(rt)

    @staticmethod
    def dump_settings(is_maximize: Optional[bool] = None):
        """只读 dump 当前设置页（不点任何开关）。"""
        rt = _rt()
        return settings.dump_current_page(rt)

    @staticmethod
    def change_style(style: int, is_maximize: Optional[bool] = None,
                     close_weixin: Optional[bool] = None):
        """修改主题样式。

        :param style: 0=跟随系统, 1=浅色模式, 2=深色模式（与 Windows 一致）
        """
        if style not in settings.STYLE_OPTIONS:
            raise LinuxRuntimeError('bad_arg', f'style 只能是 0/1/2，收到 {style!r}')
        label = settings.STYLE_OPTIONS[style]
        rt = _rt()
        rt.require_login()
        settings.open_settings(rt)
        settings.open_category(rt, '通用')
        combo = _settings_combo(rt, '外观')
        before = combo['value']
        settings.open_combo(rt, combo['center'])
        settings.choose_option(rt, label)
        after = _settings_combo(rt, '外观')['value']
        return {'style': style, 'label': label, 'before': before, 'after': after,
                'ok': after == label}

    @staticmethod
    def change_language(language: int, is_maximize: Optional[bool] = None,
                        close_weixin: Optional[bool] = None):
        """修改语言。

        :param language: 0=跟随系统, 1=简体中文, 2=English, 3=繁體中文
        """
        if language not in settings.LANGUAGE_OPTIONS:
            raise LinuxRuntimeError('bad_arg',
                                    f'language 只能是 0/1/2/3，收到 {language!r}')
        label = settings.LANGUAGE_OPTIONS[language]
        rt = _rt()
        rt.require_login()
        settings.open_settings(rt)
        settings.open_category(rt, '通用')
        combo = _settings_combo(rt, '语言')
        before = combo['value']
        settings.open_combo(rt, combo['center'])
        settings.choose_option(rt, label)
        after = _settings_combo(rt, '语言')['value']
        return {'language': language, 'label': label, 'before': before,
                'after': after, 'ok': after == label}

    @staticmethod
    def change_fontsize(value: int = 2, is_maximize: Optional[bool] = None,
                        close_weixin: Optional[bool] = None):
        """修改字体大小。

        :param value: 1–9，2 为标准（与 Windows 一致）。Linux 侧用 slider
            的 `Increase`/`Decrease` action 步进，返回最终 value。
        """
        if not 1 <= int(value) <= 9:
            raise LinuxRuntimeError('bad_arg', f'value 只能是 1-9，收到 {value!r}')
        rt = _rt()
        rt.require_login()
        settings.open_settings(rt)
        settings.open_category(rt, '通用')
        return settings.set_fontsize(rt, int(value))

    @staticmethod
    def auto_download_size(size: int = 1024, state: bool = True,
                           is_maximize: Optional[bool] = None,
                           close_weixin: Optional[bool] = None):
        """自动下载文件大小。

        :param size: 1–1024（MB）
        :param state: 是否开启自动下载
        """
        if not 1 <= int(size) <= 1024:
            raise LinuxRuntimeError('bad_arg', f'size 只能是 1-1024，收到 {size!r}')
        rt = _rt()
        rt.require_login()
        settings.open_settings(rt)
        settings.open_category(rt, '账号与存储')   # 2026-12-03 真机更正：不在「通用」
        return settings.set_auto_download(rt, int(size), bool(state))

    @staticmethod
    def notification_alert(
            alert_map: dict = None,
            is_maximize: Optional[bool] = None,
            close_weixin: Optional[bool] = None):
        """通知开关（「通知」页的复选框）。

        :param alert_map: 与 Windows 同形
            ``{'newMessage':bool,'Call':bool,'Moments':bool,
               'Game':bool,'Interaction_only':bool}``；
            只处理传入的键，未传的键保持不动。
        """
        alert_map = dict(alert_map or {})
        rt = _rt()
        rt.require_login()
        settings.open_settings(rt)
        settings.open_category(rt, '通知')
        results = {}
        for key, want in alert_map.items():
            if key in settings.NOTIFICATION_UNSUPPORTED:
                results[key] = {'ok': False, 'supported': False,
                                'reason': f'Linux 设置页无对应开关（Windows 有）'}
                continue
            label = settings.NOTIFICATION_KEYS.get(key)
            if label is None:
                results[key] = {'ok': False, 'supported': False,
                                'reason': f'未知通知键 {key!r}，'
                                          f'可用：{sorted(settings.NOTIFICATION_KEYS)}'}
                continue
            try:
                results[key] = dict(settings.set_check(rt, label, bool(want)),
                                    supported=True)
            except Exception as exc:
                results[key] = {'ok': False, 'supported': True,
                                'reason': str(exc)[:120]}
        return results

    @staticmethod
    def Log_out(is_maximize: Optional[bool] = None,
                close_weixin: Optional[bool] = None):
        """退出登录 —— **刻意不实现**。

        原因：退出登录会让自动化环境失去登录态（本仓库的会话依赖已保存的
        登录凭据），且该操作不可自动恢复（需要手机确认）。价值低、风险高。
        需要退出时请人工操作。
        """
        raise NotImplementedError(
            '[pyweixin.linux] Settings.Log_out 刻意不实现：退出登录会丢失登录态且'
            '无法自动恢复（需手机确认）。请人工操作。')


def _settings_combo(rt, which: str):
    """按位置取「外观」/「语言」/「翻译」下拉框。

    `which` 为中文标签；靠该标签的 y 坐标匹配同排的 combo box。
    """
    labels = {name: (x, y) for name, x, y, w, h in
              settings._walk_named(rt, {'label'}, which)}
    if which not in labels:
        raise LinuxRuntimeError('not_found', f'设置页里找不到 {which!r}')
    _lx, ly = labels[which]
    best = None
    for combo in settings.combo_boxes(rt):
        if abs(combo['y'] - ly) <= 24:
            if best is None or abs(combo['y'] - ly) < abs(best['y'] - ly):
                best = combo
    if best is None:
        raise LinuxRuntimeError('not_found', f'{which!r} 旁边没有下拉框')
    return best


# --------------------------------------------------------------------------- #
# utils：Windows 的模块级函数在 Linux 上用同名命名空间暴露
# --------------------------------------------------------------------------- #
@compat.finalize
class ColorMatch:
    '''像素识别（绿色发送键 / 灰色省略号）。B 级：依赖截图。'''

    @staticmethod
    def click_green_send_button(rectangle, x_offset: int = 70,
                                y_offset: int = 42) -> bool:
        """识别并点击评论区绿色发送按钮（对应 Windows `utils.ColorMatch`）。

        颜色识别失败回退原坐标点击（Windows 同语义）。
        """
        return colormatch.click_green_send_button(_rt(), rectangle, x_offset,
                                                  y_offset)

    @staticmethod
    def click_gray_ellipsis_button(rectangle, x_offset: int = 70,
                                   y_offset: int = 33) -> bool:
        """识别并点击灰色省略号按钮（对应 Windows 同名）。失败回退原坐标。"""
        return colormatch.click_gray_ellipsis_button(_rt(), rectangle, x_offset,
                                                     y_offset)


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


# --------------------------------------------------------------------------- #
# utils：真实实现（覆盖 compat 挂上的桩）
# --------------------------------------------------------------------------- #
def _utils_get_new_message_num(main_window=None, is_maximize: Optional[bool] = None,
                               close_weixin: Optional[bool] = None) -> int:
    """未读总数。**没有未读返回 0，不是 None**；默认排除"消息免打扰"会话。"""
    return sessions.total_unread(_rt().session_rows())


def _utils_scan_for_new_messages(main_window=None, delay: float = 0.3,
                                 is_maximize: Optional[bool] = None,
                                 close_weixin: Optional[bool] = None) -> dict:
    """扫一遍会话列表，返回 ``{会话名: 未读数}``（不含免打扰）。"""
    return sessions.unread_summary(_rt().session_rows())


def _utils_get_focused_element():
    """当前拥有键盘焦点的元素（AT-SPI 的 FOCUSED 状态）；没有返回 None。"""
    rt = _rt()
    from ..platform.linux.element import LinuxElement
    try:
        snap = rt.client.main_window().resolve()._snap
    except Exception:
        return None
    node = snap.focused()
    if node is None:
        return None
    try:
        session = rt.client.backend.session
    except Exception:
        session = None
    return LinuxElement(node, snap, session, rt.x11)


def _utils_parse_chat_history(details):
    """带时间戳的聊天记录解析 → (contents, senders, timestamps, types)。"""
    return parsing.parse_chat_history(details)


def _utils_traverse_chatList(main_window=None, number: int = 20):
    """遍历当前已打开会话的消息（只读，**不打开任何会话**）。

    返回 ``[(正文, 发送者, 类型)]``，对应 Windows 的 (content, sender, class_name)。
    """
    rt = _rt()
    if main_window is None and rt.current_chat() is None:
        raise LinuxRuntimeError('not_found', '当前没有打开的会话，traverse 需要已有会话')
    return parsing.traverse_chat_list(rt.read_messages(number))


def _utils_parse_messages(details):
    """``(contents, senders, message_types)``；发送者拿不到就是 None。"""
    return parsing.parse_messages(details)


def _utils_NativeChooseFolder(folder: str, *, filename: str = None,
                              timeout: float = 8.0):
    """系统"选择文件夹/另存为"对话框：写入路径并确认（对应 Windows `utils.NativeChooseFolder`）。

    Windows 返回 None，这里保持一致（诊断信息在异常里）。`filename` 是 Linux
    扩展（可选）：已知要保存的文件名时显式给定，比前缀插入更确定。
    """
    from . import dialogs
    dialogs.choose_folder(_rt(), folder, filename=filename, timeout=timeout)


def _friend_from(window) -> Optional[str]:
    """从 Windows 风格的 main_window 参数推导会话名（Linux 侧可能不传）。"""
    if window is None:
        return _rt().current_chat()
    if isinstance(window, str):
        return window
    try:
        return window.window_text()
    except Exception:
        return _rt().current_chat()


def _utils_At(main_window=None, at_members: list = None):
    """在群里 @ 指定成员（对应 Windows utils.At）。"""
    rt = _rt()
    return mention.send_at(rt, _friend_from(main_window), at_members or [])


def _utils_At_all(main_window=None):
    """@所有人（对应 Windows utils.At_all）。"""
    rt = _rt()
    return mention.send_at_all(rt, _friend_from(main_window))


from .audio import process_audios as _utils_process_audios
utils.process_audios = _utils_process_audios   # 真身（Windows utils.py win32gui 不可导入 -> linux/audio.py）
utils.get_focused_element = _utils_get_focused_element
utils.At = _utils_At
utils.At_all = _utils_At_all
utils.get_new_message_num = _utils_get_new_message_num
utils.scan_for_new_messages = _utils_scan_for_new_messages
utils.parse_messages = _utils_parse_messages
utils.parse_chat_history = _utils_parse_chat_history
utils.traverse_chatList = _utils_traverse_chatList
utils.NativeChooseFolder = _utils_NativeChooseFolder


def _utils_traverse_chatHistoryList(chat_history_window, number: int = 20):
    """遍历聊天记录列表（对应 Windows `utils.traverse_chatHistoryList`）。

    返回 ``[(文本, 发送者, 类型)]``；发送者拿不到就是 None。
    """
    return history.traverse_chatHistoryList(_rt(), chat_history_window, number)


utils.traverse_chatHistoryList = _utils_traverse_chatHistoryList
