'''
pyweixin.linux.paths
====================
Windows 上 `Tools.where_*_folder` 靠注册表 + 内存映射定位数据目录；
Linux 上没有注册表，只能按微信自己的目录约定推导。

实测目录结构（wechat-bin 4.1.13.29）::

    ~/Documents/xwechat_files/                  <- root（微信 AppEx 的 --wechat-files-path）
        wxid_xxxxxxxx_abcd/                     <- 账号（后缀是 4 位哈希）
            db_storage/                         <- 数据库（只读，不解析）
                favorite/                       <- 收藏缓存
            msg/
                file/                           <- 聊天文件
                attach/                         <- 图片/语音等附件
                video/                          <- 视频

"当前账号"的判定：账号目录下若干"热点文件"的 mtime 谁最新就是谁
（实测登录中的账号 `config/login_configv2.crc` 会持续被写）。比读进程参数可靠，
也不依赖 `~/.xwechat` 的内部结构。
'''
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

DEFAULT_ROOTS = (
    '~/Documents/xwechat_files',
    '~/文档/xwechat_files',
    '~/xwechat_files',
)

#: 账号目录名：wxid_xxx_abcd（后缀是 4 位哈希）
ACCOUNT_RE = re.compile(r'^(wxid_[A-Za-z0-9]+)_([0-9a-f]{4})$')

#: 判断"哪个账号是当前登录"用到的热点文件（相对账号目录）
HOT_FILES = (
    'config/login_configv2.crc',
    'db_storage/general/general.db',
    'msg',
)


def discover_root() -> Optional[str]:
    env = os.environ.get('PYWEIXIN_FILES_ROOT')
    if env:
        # 显式指定了就不回退到默认路径：否则"指错了"会静默用别的账号数据
        p = Path(env).expanduser()
        return str(p) if p.is_dir() else None
    for cand in DEFAULT_ROOTS:
        p = Path(cand).expanduser()
        if p.is_dir():
            return str(p)
    return None


def list_accounts(root: str) -> list[str]:
    try:
        return sorted(p.name for p in Path(root).iterdir()
                      if p.is_dir() and ACCOUNT_RE.match(p.name))
    except OSError:
        return []


def account_mtime(root: str, account: str) -> float:
    '''账号目录的"活跃时间"：热点文件里最新的 mtime。'''
    base = Path(root) / account
    best = 0.0
    for rel in HOT_FILES:
        p = base / rel
        try:
            best = max(best, p.stat().st_mtime)
        except OSError:
            continue
    if best == 0.0:
        try:
            best = base.stat().st_mtime
        except OSError:
            best = 0.0
    return best


def current_account(root: str) -> Optional[str]:
    env = os.environ.get('PYWEIXIN_ACCOUNT')
    if env and (Path(root) / env).is_dir():
        return env
    accounts = list_accounts(root)
    if not accounts:
        return None
    return max(accounts, key=lambda a: account_mtime(root, a))


def wxid_of(account: str) -> str:
    '''把目录名 `wxid_xxx_abcd` 还原成 wxid `wxid_xxx`。'''
    m = ACCOUNT_RE.match(account or '')
    return m.group(1) if m else (account or '')


@dataclass(frozen=True)
class WeChatPaths:
    '''当前账号的各类数据目录。'''

    root: str
    account: str

    @property
    def wxid(self) -> str:
        return wxid_of(self.account)

    @property
    def wxid_folder(self) -> str:
        return os.path.join(self.root, self.account)

    @property
    def db_folder(self) -> str:
        return os.path.join(self.wxid_folder, 'db_storage')

    @property
    def msg_folder(self) -> str:
        return os.path.join(self.wxid_folder, 'msg')

    @property
    def chatfiles_folder(self) -> str:
        return os.path.join(self.msg_folder, 'file')

    @property
    def video_folder(self) -> str:
        return os.path.join(self.msg_folder, 'video')

    @property
    def attach_folder(self) -> str:
        return os.path.join(self.msg_folder, 'attach')

    @property
    def favorite_temp_folder(self) -> str:
        return os.path.join(self.db_folder, 'favorite')

    def to_dict(self) -> dict:
        return {'root': self.root, 'account': self.account, 'wxid': self.wxid,
                'wxid_folder': self.wxid_folder, 'db_folder': self.db_folder,
                'msg_folder': self.msg_folder,
                'chatfiles_folder': self.chatfiles_folder,
                'video_folder': self.video_folder,
                'favorite_temp_folder': self.favorite_temp_folder}


_resolver_cache: dict[tuple, Optional[WeChatPaths]] = {}


def resolve(root: Optional[str] = None,
            account: Optional[str] = None) -> Optional[WeChatPaths]:
    '''解析当前账号目录；解析不到返回 None（不抛异常）。'''
    root = root or discover_root()
    if not root:
        return None
    key = (root, account)
    if key in _resolver_cache:
        return _resolver_cache[key]
    acct = account or current_account(root)
    result = WeChatPaths(root=root, account=acct) if acct else None
    _resolver_cache[key] = result
    return result


def clear_cache() -> None:
    _resolver_cache.clear()
