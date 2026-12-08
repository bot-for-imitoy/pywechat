'''
pyweixin.linux.files
====================
**本地文件库直读**（不碰 UI）。对应 Windows 的
`Files.export_wxfiles` / `export_videos` / `Tools.where_*_folder` ——
这些在 Windows 上也是直接读磁盘，所以 Linux 侧反而最容易对齐（A 级）。

目录结构（微信 4.x Linux 实测）::

    ~/Documents/xwechat_files/
        wxid_xxxxxxxx_abcd/           <- 账号
            msg/
                file/<conversation>/   <- 聊天文件
                attach/<conversation>/ <- 图片/语音等附件
                video/<conversation>/  <- 视频
            db_storage/                <- 数据库（本模块**只读不解析**）

约束：
* 只读，不写、不删、不改 mtime；
* 不跟随指向根目录之外的符号链接；
* 不解析 db_storage 里的 SQLite（那属于协议层，S4 之后的事）。
'''
from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional

#: 扩展名 -> 类别
KIND_BY_EXT = {
    '.jpg': 'image', '.jpeg': 'image', '.png': 'image', '.gif': 'image',
    '.webp': 'image', '.bmp': 'image', '.heic': 'image',
    '.mp4': 'video', '.mov': 'video', '.mkv': 'video', '.avi': 'video',
    '.amr': 'voice', '.silk': 'voice', '.mp3': 'voice', '.wav': 'voice',
    '.m4a': 'voice', '.ogg': 'voice',
    '.pdf': 'doc', '.doc': 'doc', '.docx': 'doc', '.xls': 'doc',
    '.xlsx': 'doc', '.ppt': 'doc', '.pptx': 'doc', '.txt': 'doc',
    '.md': 'doc', '.csv': 'doc', '.zip': 'archive', '.rar': 'archive',
    '.7z': 'archive', '.tar': 'archive', '.gz': 'archive',
}

#: 微信根目录候选（按顺序探测，取第一个存在的）
DEFAULT_ROOTS = (
    '~/Documents/xwechat_files',
    '~/文档/xwechat_files',
    '~/xwechat_files',
)

#: 附件子目录名
ATTACH_DIRS = ('file', 'attach', 'video')


@dataclass(frozen=True)
class FileEntry:
    '''一个本地文件。'''

    path: str
    name: str
    ext: str
    kind: str
    size: int
    mtime: float
    account: str = ''
    conversation: str = ''

    def to_dict(self) -> dict:
        return asdict(self)


def kind_of(path: str) -> str:
    return KIND_BY_EXT.get(Path(path).suffix.lower(), 'other')


class FileLibrary:
    '''只读索引 `~/Documents/xwechat_files`。'''

    def __init__(self, root: Optional[str] = None, max_files: int = 200_000):
        self.root = Path(root).expanduser() if root else self._discover_root()
        self.max_files = int(max_files)

    # -- 探测 ------------------------------------------------------------- #
    @staticmethod
    def _discover_root() -> Optional[Path]:
        env = os.environ.get('PYWEIXIN_FILES_ROOT')
        if env and os.path.isdir(os.path.expanduser(env)):
            return Path(env).expanduser()
        for cand in DEFAULT_ROOTS:
            p = Path(cand).expanduser()
            if p.is_dir():
                return p
        return None

    @property
    def available(self) -> bool:
        return self.root is not None and self.root.is_dir()

    # -- 枚举 ------------------------------------------------------------- #
    def accounts(self) -> list[str]:
        '''账号目录名（形如 `wxid_xxx_abcd`）。'''
        if not self.available:
            return []
        return sorted(p.name for p in self.root.iterdir()
                      if p.is_dir() and p.name.startswith('wxid_'))

    def conversations(self, account: Optional[str] = None) -> list[str]:
        '''会话目录名（父目录是 file/attach/video）。'''
        if not self.available:
            return []
        out: set[str] = set()
        for acc in ([account] if account else self.accounts()):
            for sub in ATTACH_DIRS:
                base = self.root / acc / 'msg' / sub
                if not base.is_dir():
                    continue
                for child in base.iterdir():
                    if child.is_dir():
                        out.add(child.name)
        return sorted(out)

    def _iter_candidates(self, account: Optional[str],
                         conversation: Optional[str]) -> Iterator[Path]:
        for acc in ([account] if account else self.accounts()):
            for sub in ATTACH_DIRS:
                base = self.root / acc / 'msg' / sub
                if not base.is_dir():
                    continue
                if conversation:
                    yield from self._walk(base / conversation)
                else:
                    yield from self._walk(base)

    def _walk(self, base: Path) -> Iterator[Path]:
        if not base.is_dir():
            return
        real_root = (self.root or base).resolve()
        count = 0
        for dirpath, dirnames, filenames in os.walk(base, followlinks=False):
            p = Path(dirpath)
            # 防符号链接逃逸
            try:
                p.resolve().relative_to(real_root)
            except ValueError:
                dirnames[:] = []
                continue
            for fn in filenames:
                if count >= self.max_files:
                    return
                count += 1
                yield p / fn

    def iter_files(self, conversation: Optional[str] = None,
                   account: Optional[str] = None,
                   kind: Optional[str] = None,
                   limit: Optional[int] = None) -> Iterator[FileEntry]:
        '''按 mtime 倒序产出文件条目。'''
        entries: list[FileEntry] = []
        for path in self._iter_candidates(account, conversation):
            try:
                st = path.stat()
            except OSError:
                continue
            k = kind_of(path.name)
            if kind and k != kind:
                continue
            entries.append(FileEntry(
                path=str(path), name=path.name, ext=path.suffix.lower(), kind=k,
                size=st.st_size, mtime=st.st_mtime,
                account=path.relative_to(self.root).parts[0] if self.root else '',
                conversation=path.parent.name,
            ))
        entries.sort(key=lambda e: e.mtime, reverse=True)
        if limit is not None:
            entries = entries[:int(limit)]
        yield from entries

    def stats(self) -> dict:
        '''统计各类型文件数量与总大小（只读扫描）。'''
        counts: dict[str, int] = {}
        sizes: dict[str, int] = {}
        total = 0
        for e in self.iter_files():
            counts[e.kind] = counts.get(e.kind, 0) + 1
            sizes[e.kind] = sizes.get(e.kind, 0) + e.size
            total += e.size
        return {'root': str(self.root) if self.root else None,
                'accounts': self.accounts(), 'counts': counts,
                'sizes': sizes, 'total_bytes': total, 'total_files': sum(counts.values())}


def default_library() -> FileLibrary:
    '''按默认根目录创建索引器（不做扫描，扫描发生在调用时）。'''
    return FileLibrary()


# --------------------------------------------------------------------------- #
# 索引 / 清单 / 对账（纯本地，完全不需要 UI）
# --------------------------------------------------------------------------- #
def index_by_conversation(entries: Iterable[FileEntry]) -> dict[str, dict]:
    """按会话聚合：``{会话: {'count': n, 'bytes': n, 'kinds': {...}}}``。"""
    out: dict[str, dict] = {}
    for e in entries:
        slot = out.setdefault(e.conversation or '<unknown>',
                              {'count': 0, 'bytes': 0, 'kinds': {}})
        slot['count'] += 1
        slot['bytes'] += e.size
        slot['kinds'][e.kind] = slot['kinds'].get(e.kind, 0) + 1
    return out


def index_by_kind(entries: Iterable[FileEntry]) -> dict[str, dict]:
    """按类型聚合：``{kind: {'count': n, 'bytes': n, 'conversations': n}}``。"""
    out: dict[str, dict] = {}
    convs: dict[str, set] = {}
    for e in entries:
        slot = out.setdefault(e.kind, {'count': 0, 'bytes': 0, 'conversations': 0})
        slot['count'] += 1
        slot['bytes'] += e.size
        convs.setdefault(e.kind, set()).add(e.conversation)
    for kind, names in convs.items():
        out[kind]['conversations'] = len(names)
    return out


def manifest(library: 'FileLibrary', *, limit: Optional[int] = None) -> dict:
    """导出一份"清单"（可 json.dumps）：路径用相对路径，不写文件内容。

    :param limit: 只取最近 N 个（按 mtime 倒序）
    """
    entries = list(library.iter_files(limit=limit))
    return {
        'root': str(library.root) if library.root else None,
        'accounts': library.accounts(),
        'total_files': len(entries),
        'total_bytes': sum(e.size for e in entries),
        'by_conversation': index_by_conversation(entries),
        'by_kind': index_by_kind(entries),
        'files': [
            {'path': os.path.relpath(e.path, library.root) if library.root else e.path,
             'name': e.name, 'kind': e.kind, 'size': e.size,
             'mtime': round(e.mtime, 3), 'conversation': e.conversation}
            for e in entries
        ],
    }


#: 文件卡片的标题行。**Windows 依据**：`src/pyweixin/Uielements.py:831`
#: ``Regex_Pattern.File_pattern = r'文件\n(.*)\n'``（英文 `File`、繁体 `檔案`）。
FILE_CARD_MARKERS = ('文件', 'File', '檔案')


def file_name_of(text: str):
    """从一条消息的原始 name 里取"文件名"；不是文件卡片就返回 None。

    实测（2026-12-01，文件传输助手）文件消息的 name 是**多行**：

        文件\npyweixin_s3_test.txt\n29B\n微信电脑版

    即"标题行 + 文件名 + 大小 + 来源"，与 Windows 的 `文件\n(.*)\n` 完全同构。
    早期实现只认 ``[文件] name`` 前缀，那条在真机上**一条都匹配不到**（会静默丢
    文件名），所以这里以 Windows 的逐行形式为主，旧的 ``[文件] xxx`` 保留为回退
    （不同版本/不同卡片的兜底）。
    """
    raw = (text or '').strip()
    if not raw:
        return None
    lines = raw.split('\n')
    # 主判据：首行就是"文件"/"File"/"檔案"，第二行是文件名
    if len(lines) >= 2 and lines[0].strip() in FILE_CARD_MARKERS:
        name = lines[1].strip()
        return name or None
    # 回退：单行 "[文件] name"（旧版本/其它卡片形态）
    for marker in ('[文件]', '[File]', '[檔案]'):
        if raw.startswith(marker):
            rest = raw[len(marker):].strip()
            return rest or None
    return None


def is_file_card(text: str) -> bool:
    """这条消息是不是文件卡片（用于给消息分类，而不是当普通文本）。"""
    return file_name_of(text) is not None


def ui_file_names(messages: Iterable) -> list[str]:
    """从聊天消息里挑出"文件卡片"的文件名（见 `file_name_of`）。"""
    names: list[str] = []
    for m in messages:
        text = (m.get('content', '') if isinstance(m, dict)
                else getattr(m, 'content', '') or '')
        name = file_name_of(text)
        if name:
            names.append(name)
    return names


def reconcile(library: 'FileLibrary', names: Iterable[str]) -> dict:
    """把"聊天里看到的文件名"与"本地库里的文件"对账。

    :return: ``{'matched': [...], 'missing_locally': [...], 'unlisted_locally': [...]}``
        * ``matched``：两边都有
        * ``missing_locally``：聊天里出现但本地没有（未下载/已过期）
        * ``unlisted_locally``：本地有但当前聊天里没提到（其它会话的）
    """
    local = {}
    for e in library.iter_files():
        local.setdefault(e.name, e)
    wanted = [n for n in (str(x).strip() for x in names) if n]
    matched = [n for n in wanted if n in local]
    missing = [n for n in wanted if n not in local]
    unlisted = sorted(set(local) - set(wanted))
    return {'matched': matched, 'missing_locally': missing,
            'unlisted_locally': unlisted}

def _copy_chatfiles(rt, target_folder: str, friend: str = None,
                    number: int = None) -> list:
    """聊天文件窗（侧栏「更多」->「聊天文件」）行名 -> 从 where_chatfiles_folder
    目录树里按文件名拷贝落盘（对应 Windows save_chatfiles/export_recent_files
    的 chatfile_dir+window 双源做法）。只读拷贝，不改客户端状态。"""
    import os
    import shutil
    from . import panels
    from .paths import resolve as _resolve
    info = panels.open_chatfiles(rt)
    rows = info.get('rows') or []
    names = []
    for r in rows:
        first = (r or '').strip().split('\n')[0].split(' ')[0].strip()
        if not first or '设置' in first or '管理' in first:
            continue
        if friend and friend not in r:
            continue
        if first not in names:
            names.append(first)
    if number:
        names = names[:int(number)]
    p = _resolve()
    if p is None:
        from .errors import ExportTargetError
        raise ExportTargetError('[not_found] 解析不到当前账号的聊天文件目录')
    root = p.chatfiles_folder
    os.makedirs(target_folder, exist_ok=True)
    saved = []
    for nm in names:
        for dirpath, _dirs, files in os.walk(root):
            if nm in files:
                dst = os.path.join(target_folder, nm)
                shutil.copy2(os.path.join(dirpath, nm), dst, follow_symlinks=False)
                saved.append(dst)
                break
    return saved


def save_chatfiles(rt, friend: str, number: int, target_folder: str = None) -> list:
    """导出与某好友/群聊的聊天文件（对应 Windows `Files.save_chatfiles`）。

    文件直接来自磁盘聊天文件目录（按窗内行名对齐），过期未下载的自然缺失。
    target_folder 缺省时按 Windows 行为落 cwd 子目录。"""
    import os
    if target_folder is None:
        target_folder = os.path.join(os.getcwd(), 'save_chatfiles聊天文件保存')
    return _copy_chatfiles(rt, target_folder, friend=friend, number=number)


def export_recent_files(rt, target_folder: str = None) -> list:
    """导出最近聊天文件（对应 Windows `Files.export_recent_files`）。

    同 save_chatfiles 内核，不限定好友。"""
    import os
    if target_folder is None:
        target_folder = os.path.join(os.getcwd(), 'export_recent_files最近聊天文件保存')
    return _copy_chatfiles(rt, target_folder)
