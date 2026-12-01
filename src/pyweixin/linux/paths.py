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

"当前账号"的判定（**两路信号，进程优先**）：

1. **运行中的微信进程在用哪个账号** —— 读 `/proc/<pid>/maps`。这是 Windows
   `Tools.where_wxid_folder` 的等价物：`src/pyweixin/WeChatTools.py:186-192`
   扫 `process.memory_maps()` 里带 `MMKV` 的路径、再往上取账号目录。Linux 没有
   `memory_maps`，但微信照样把当前账号的 `db_storage/**.db` 内存映射进来
   （实测当前账号 44 条），所以 `/proc/<pid>/maps` 就是同一件事的等价物 ——
   而且它是**进程亲口说的**，不是靠 mtime 猜。
2. **回退**：进程不在 / 读不到 maps 时，才用"热点文件 mtime 最新"（见 `HOT_FILES`）。

第 2 路为什么危险：账号 A 正在登录（config 最新），但账号 B 的目录被外部工具/
旧会话碰了一下 mtime 更新 -> 选错账号 -> 操作到别人的微信数据（隐私事故，
见 docs/VERIFIED-ASSUMPTIONS.md §一 #16/#17）。所以进程信号优先。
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
#: 判断"哪个账号正在被使用"的信号文件。
#:
#: **2026-12-01 修正**：原先包含 `msg` 目录，导致**选错账号**。
#: 实测：账号 A 正在登录（config 最新），但账号 B 的 `msg` 目录被外部工具/
#: 旧会话碰了一下 mtime 更新 -> `current_account()` 返回 B。
#: **选错账号 = 操作到别人的微信数据**，属隐私事故。
#:
#: 所以只保留"登录态强相关"的文件：
#:   - `config/login_configv2.crc`：登录配置，只有真正登录才会写；
#:   - `db_storage/general/general.db`：会话数据库，登录后活跃。
#: 目录（msg/file/video 等）一律不参与，因为它们的 mtime 会被读写操作污染。
HOT_FILES = (
    'config/login_configv2.crc',
    'db_storage/general/general.db',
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


#: 多账号时，若"最新"与"次新"的 mtime 差距小于这个秒数，视为**无法判定**。
#: 实测：两个账号可能几乎同时活跃（切换登录），此时按 mtime 选就是抛硬币。
AMBIGUOUS_WINDOW = 60.0


class AccountAmbiguous(RuntimeError):
    """多账号无法可靠判定，且没有显式指定。"""

    kind = 'account_ambiguous'


#: 微信主进程名（Linux 的 `comm`）。子进程（WeChatAppEx / renderer …）不参与判定。
MAIN_PROCESS_NAMES = ('wechat', 'weixin')


def _main_process_pids(names=MAIN_PROCESS_NAMES):
    """枚举微信**主**进程 pid（只看 `comm`，不解析 cmdline）。"""
    try:
        entries = os.listdir('/proc')
    except OSError:
        return
    allowed = {n.lower() for n in names}
    for entry in entries:
        if not entry.isdigit():
            continue
        try:
            with open(f'/proc/{entry}/comm', 'r', errors='replace') as f:
                comm = f.read().strip().lower()
        except OSError:
            continue
        if comm in allowed:
            yield entry


def _read_maps(pid) -> str:
    """/proc/<pid>/maps 的内容（单独抽出来是为了可测）。"""
    with open(f'/proc/{pid}/maps', 'r', errors='replace') as f:
        return f.read()


def accounts_in_maps(maps_text: str, prefix: str) -> dict:
    """从 `maps` 文本里统计"这个前缀下出现过哪些账号目录"。

    `prefix` 必须是带结尾分隔符的绝对路径（如 `/home/u/Documents/xwechat_files/`）。
    返回 ``{账号目录名: 出现次数}``；只认 `wxid_xxx_abcd` 形状的目录名。
    """
    counts: dict = {}
    for line in maps_text.splitlines():
        idx = line.find(prefix)
        if idx < 0:
            continue
        rest = line[idx + len(prefix):]
        account = rest.split('/', 1)[0]
        if ACCOUNT_RE.match(account):
            counts[account] = counts.get(account, 0) + 1
    return counts


def account_from_process(root: Optional[str] = None) -> Optional[str]:
    """从**运行中的微信进程**反查当前账号目录；拿不到返回 None。

    等价于 Windows `Tools.where_wxid_folder` 扫 `memory_maps()` 找 MMKV
    （`src/pyweixin/WeChatTools.py:186-192`）。多个账号都有映射时取**映射条目
    最多**的那个（登录中的账号会持续映射自己的 sqlite）。
    """
    if root is None:            # 只有"没传"才去自动发现；显式传空 = 没有根目录
        root = discover_root()
    if not root:
        return None
    prefix = os.path.join(os.path.realpath(root), '')
    counts: dict = {}
    for pid in _main_process_pids():
        try:
            found = accounts_in_maps(_read_maps(pid), prefix)
        except OSError:
            continue
        for account, n in found.items():
            counts[account] = counts.get(account, 0) + n
    if not counts:
        return None
    return max(counts.items(), key=lambda kv: (kv[1], kv[0]))[0]


def current_account(root: str, *, strict: bool = False) -> Optional[str]:
    """判定"当前正在使用的账号目录"。

    判定顺序（与 Windows `where_wxid_folder` 的语义对齐：**以进程为准**）：

    1. **显式指定**：环境变量 `PYWEIXIN_ACCOUNT`（目录名）。指定了就用它，
       不存在则抛错 —— 不静默回退到猜测。
    2. **运行中的微信进程正在用哪个账号**（`/proc/<pid>/maps`，见
       `account_from_process`）—— 等价于 Windows 扫 `memory_maps()` 找 MMKV。
       进程亲口说的，比 mtime 可靠。
    3. 只有一个账号目录：直接用。
    4. 多个账号且拿不到进程信号：取"登录信号文件"最新的那个（见 `HOT_FILES`）。
       但若最新与次新的 mtime 差距 < `AMBIGUOUS_WINDOW`，**视为无法判定**：
       `strict=True` 抛 :class:`AccountAmbiguous`，否则返回最新那个并附警告。

    :param strict: True 时遇到无法判定就抛错，而不是猜一个。
    :raises AccountAmbiguous: `strict=True` 且多账号无法可靠区分。
    """
    env = os.environ.get('PYWEIXIN_ACCOUNT')
    if env:
        if (Path(root) / env).is_dir():
            return env
        raise AccountAmbiguous(
            f'PYWEIXIN_ACCOUNT={env!r} 指定的目录不存在于 {root}，'
            f'当前有 {list_accounts(root)!r}')

    accounts = list_accounts(root)
    if not accounts:
        return None

    live = account_from_process(root)
    if live:
        return live

    if len(accounts) == 1:
        return accounts[0]

    scored = sorted(((account_mtime(root, a), a) for a in accounts), reverse=True)
    best_mtime, best = scored[0]
    if len(scored) > 1:
        second_mtime = scored[1][0]
        if best_mtime - second_mtime < AMBIGUOUS_WINDOW:
            if strict:
                raise AccountAmbiguous(
                    f'有 {len(accounts)} 个账号目录且活跃时间过于接近'
                    f'（{best!r}={best_mtime:.0f} vs {scored[1][1]!r}={second_mtime:.0f}，'
                    f'差 {best_mtime - second_mtime:.0f}s < {AMBIGUOUS_WINDOW:.0f}s），'
                    f'无法可靠判定当前账号。请设置 PYWEIXIN_ACCOUNT 显式指定。')
    return best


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
        # Windows（`src/pyweixin/WeChatTools.py` `Tools.where_favoriteTemp_folder`）
        # 用的是 `<wxid>/business/favorite/temp`；`db_storage/favorite` 是收藏的
        # **数据库**（favorite.db），不是"预览缓存"。实测两者都存在，别混。
        return os.path.join(self.wxid_folder, 'business', 'favorite', 'temp')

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
