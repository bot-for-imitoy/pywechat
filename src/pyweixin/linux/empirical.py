'''
pyweixin.linux.empirical
========================
**经验常量集中地**。凡是"从真机观察出来的、不是从文档推出来的"东西都放这里，
并注明观测环境与样本量，方便以后微信改版时一处更新。

当前观测环境：wechat-bin 4.1.13.29 / Xvfb :99 1600x1000 `-dpi 96` / 简体中文，
样本：会话列表 27 行、消息列表 13 行（2026-11-28）。

不要把这些常量散落到各个实现里 —— 改版时只改这一个文件。
'''
from __future__ import annotations

import re
from typing import Optional

from .models import ChatRow

# --------------------------------------------------------------------------- #
# 会话列表
# --------------------------------------------------------------------------- #
#: "永远不回复/不监听"的会话标题。**逐字抄自 Windows**
#: `src/pyweixin/Uielements.py:923`（简体）：
#: ``['微信团队','微信支付','订阅号','腾讯新闻','服务通知','微信游戏','公众号','服务号']``
#: 英文见 :984、繁体见 :1043。Windows 在监听/扫描里用它过滤
#: （`WeChatAuto.py:236/257/266/4462/4499`），其中 :257/:266 是**按名字**比。
#: 注意：Windows 的监听分支（:4462）比的是 `automation_id`（Linux 没有），
#: 所以 Linux 按**会话标题**比 —— 与 :257/:266 同一语义，差异已记录。
NEVER_REPLY = ('微信团队', '微信支付', '订阅号', '腾讯新闻', '服务通知',
               '微信游戏', '公众号', '服务号')

#: 微信单条文本上限。**Windows 依据**：`src/pyweixin/WeChatAuto.py:3432-3440`
#: ``if 0<len(message)<2000: 直接发`` / ``elif len(message)>2000: 转 txt 发送``。
#: 超过 2000 字微信会**静默截断**，所以不能直接发。
LONG_TEXT_LIMIT = 2000

#: 未读标记。**注意**：Windows 侧正则找的是 ``N条新消息``（来自 UIA 的
#: automation_id 文本），Linux 侧实测是 ``[N条]``，出现在第二行预览区。
#: 样本：27 行里 ``[N条]`` 命中 3 行，``N条新消息`` 命中 0 行。
UNREAD_BRACKET = re.compile(r'\[(\d+)条\]')
UNREAD_TEXT = re.compile(r'(\d+)条新消息')

#: 免打扰标记（独立一行）。样本：27 行里命中 4 行。
MUTE_MARKERS = ('消息免打扰',)

#: 置顶标记。样本：命中 0 行（该账号无置顶会话），存在性待补测。
PIN_MARKERS = ('已置顶',)

#: 纯时间分割行（消息列表里混入，不是消息）
TIME_ONLY = re.compile(
    r'^(\d{1,2}:\d{2}'
    r'|昨天\s*\d{1,2}:\d{2}'
    r'|前天\s*\d{1,2}:\d{2}'
    r'|星期[一二三四五六日]\s*\d{1,2}:\d{2}'
    r'|\d{4}年\d{1,2}月\d{1,2}日(\s*\d{1,2}:\d{2})?'
    r'|\d{1,2}月\d{1,2}日(\s*\d{1,2}:\d{2})?)$')

#: 消息类型前缀 -> 语义。AT-SPI 没有 class_name，只能按文本推断。
#: 顺序有意义：长前缀优先匹配（'[聊天记录]' 比 '[聊天' 更具体）。
TYPE_PREFIXES: tuple[tuple[str, str], ...] = (
    ('[图片]', 'image'),
    ('[视频]', 'video'),
    ('[文件]', 'file'),
    ('[链接]', 'link'),
    ('[小程序]', 'miniprogram'),
    ('[动画表情]', 'emoji'),
    ('[表情]', 'emoji'),
    ('[语音]', 'voice'),
    ('[视频号]', 'channels'),
    ('[聊天记录]', 'chat_history'),
    ('[微信红包]', 'redpacket'),
    ('[微信转账]', 'transfer'),
    ('[位置]', 'location'),
    ('[名片]', 'card'),
)


def parse_chat_row(raw_name: str) -> ChatRow:
    '''把会话列表项的 ``name`` 解析成 `ChatRow`。

    输入形如::

        文件传输助手\\n\\n\\n
        某公众号\\n[5条] 某某直播间: ...\\n20:00\\n
        某测试群\\n\\n\\n消息免打扰\\n
    '''
    raw = raw_name or ''
    lines = [ln.strip() for ln in raw.split('\n')]
    while lines and lines[-1] == '':
        lines.pop()
    name = lines[0] if lines else ''
    preview = lines[1] if len(lines) > 1 else ''
    ts = lines[2] if len(lines) > 2 else ''
    # 免打扰/置顶标记必须**独立成行**才算。
    #
    # 不能写成 `marker in raw`：消息正文里完全可能出现"消息免打扰"这几个字
    # （比如群里有人在聊这个功能），那样会被误判成 muted=True。
    # 实测样本：'25级管理科学与工程\n宿管…: 好的\n@209 李畅…\n昨天 19:05\n消息免打扰\n'
    # 标记是末尾单独一行，所以按行精确匹配才安全。
    muted = any(ln in MUTE_MARKERS for ln in lines)
    pinned = any(ln in PIN_MARKERS for ln in lines)

    unread = 0
    for pattern, source in ((UNREAD_BRACKET, preview), (UNREAD_TEXT, preview)):
        m = pattern.search(source)
        if m:
            unread = int(m.group(1))
            break
    if unread == 0:
        m = UNREAD_BRACKET.search(raw) or UNREAD_TEXT.search(raw)
        if m:
            unread = int(m.group(1))
    return ChatRow(name=name, preview=preview, ts=ts, unread=unread,
                   muted=muted, pinned=pinned)


def classify_text(content: str) -> str:
    '''按文本前缀推断消息类型。返回 'text' 表示普通文本。'''
    text = (content or '').lstrip()
    for prefix, kind in TYPE_PREFIXES:
        if text.startswith(prefix):
            return kind
    return 'text'


# --------------------------------------------------------------------------- #
# 消息方向（对应 Windows 的 Tools.is_my_bubble）
# --------------------------------------------------------------------------- #
#: 左侧头像检测区宽度（像素）。Windows 默认 65，微信头像一般在最左 50-80px。
BUBBLE_LEFT_WIDTH = 65
#: 判定阈值：左侧区域"非背景"像素数超过它 → 认为有头像 → 对方发的。
BUBBLE_THRESHOLD = 120
#: 背景色（深色/浅色主题各一套）。
#:
#: **2026-12-01 修正**：原值 `(0x1E,0x1E,0x1F)` = (30,30,31) 是**推测**，
#: 真机实测深色主题背景是 **(37,37,38)**（差 7）。见 VERIFIED-ASSUMPTIONS §一。
BG_DARK = (37, 37, 38)
BG_LIGHT = (0xFA, 0xFA, 0xFA)

#: 「非背景」的颜色距离阈值。
#:
#: 原先复用 `BUBBLE_THRESHOLD`(120) 既当颜色距离又当像素计数，语义混用。
#: 实测：白色头像到 BG_LIGHT(250,250,250) 的距离只有 8.7，远小于 120 ——
#: 于是**浅色主题下白色头像永远被当成背景**，方向判断恒为"自己发的"。
#: 拆成独立常量，取 40（能区分 12 的背景噪声，又不会把近白当背景）。
BG_DISTANCE = 40
#: 自己气泡的绿色特征（用于超长消息 top<0 时的兜底判定）。
GREEN_MIN_G = 140
GREEN_DELTA = 30


def is_self_bubble_from_pixels(pixels, width: int, height: int,
                               left_width: int = BUBBLE_LEFT_WIDTH,
                               threshold: int = BUBBLE_THRESHOLD) -> Optional[bool]:
    '''纯逻辑版的 ``is_my_bubble``：给一批 RGB 像素判断是否自己发的。

    :param pixels: 可迭代的 ``(r, g, b)``，按行优先，长度 = width*height
    :return: True=自己 / False=对方 / None=证据不足

    与 Windows 的实现保持同一套启发式；真正的取像素由调用方完成
    （ffmpeg 截图或 Pillow），这样本函数可以离线单测。
    '''
    if width <= 0 or height <= 0:
        return None
    limit = min(left_width, width)
    non_bg = 0
    for y in range(height):
        row = y * width
        for x in range(limit):
            idx = row + x
            try:
                r, g, b = pixels[idx]
            except (IndexError, TypeError, ValueError):
                return None
            d1 = ((r - BG_DARK[0]) ** 2 + (g - BG_DARK[1]) ** 2 + (b - BG_DARK[2]) ** 2) ** 0.5
            d2 = ((r - BG_LIGHT[0]) ** 2 + (g - BG_LIGHT[1]) ** 2 + (b - BG_LIGHT[2]) ** 2) ** 0.5
            # 用独立的颜色距离阈值（不是像素计数阈值）
            if d1 > BG_DISTANCE and d2 > BG_DISTANCE:
                non_bg += 1
                if non_bg >= threshold * 2:
                    break
        if non_bg >= threshold * 2:
            break
    has_avatar_on_left = non_bg >= threshold
    return not has_avatar_on_left


# --------------------------------------------------------------------------- #
# 界面标识（判断群聊 / 会话窗口形态）
# --------------------------------------------------------------------------- #
#: 主窗口标题（多语言）。用于把"会话窗口"和主窗口区分开。
MAIN_WINDOW_TITLES = ('微信', 'Weixin', 'WeChat')

#: 消息列表的 AT-SPI 名称（多语言）。
MESSAGE_LIST_TITLES = ('消息', 'Messages', '訊息')

#: 会话列表的 AT-SPI 名称（多语言）。
SESSION_LIST_TITLES = ('会话', 'Chats', '對話')


# --------------------------------------------------------------------------- #
# 时间：时长解析与会话时间分类
# --------------------------------------------------------------------------- #
_DURATION_UNITS = (('min', 60.0), ('h', 3600.0), ('s', 1.0))


def parse_duration(duration) -> Optional[float]:
    '''把 ``'30s'`` / ``'2min'`` / ``'1h'`` 或数字转成秒。

    与 Windows `Tools.match_duration` 语义一致（单位 min/h/s），但：
    * 接受数字（直接当作秒）；
    * 非法输入返回 ``None`` 而不是静默变成别的值（Windows 会返回 None，保持一致）。
    '''
    if duration is None:
        return None
    if isinstance(duration, (int, float)):
        return float(duration)
    text = str(duration).strip().lower()
    if not text:
        return None
    for unit, factor in _DURATION_UNITS:      # 顺序重要：min 必须先于 h/s
        if text.endswith(unit):
            try:
                return float(text[:-len(unit)]) * factor
            except ValueError:
                return None
    try:
        return float(text)
    except ValueError:
        return None


#: 会话时间戳的分类口径
TS_BUCKETS = ('today', 'yesterday', 'week', 'month', 'year', 'older', 'unknown')

#: `dump_recent_sessions(recent=...)` 的窗口定义
RECENT_WINDOWS: dict[str, frozenset[str]] = {
    'Today': frozenset({'today'}),
    'Yesterday': frozenset({'yesterday'}),
    'Week': frozenset({'today', 'yesterday', 'week'}),
    'Month': frozenset({'today', 'yesterday', 'week', 'month'}),
    'Year': frozenset({'today', 'yesterday', 'week', 'month', 'year'}),
}

_WEEKDAY_TS = re.compile(r'^星期[一二三四五六日]\s*\d{1,2}:\d{2}$')
_MONTH_DAY_TS = re.compile(r'^(\d{1,2})月(\d{1,2})日(\s*\d{1,2}:\d{2})?$')
_FULL_DATE_TS = re.compile(r'^(\d{4})年(\d{1,2})月(\d{1,2})日(\s*\d{1,2}:\d{2})?$')


def classify_ts(ts: str, now=None) -> str:
    '''把一个会话时间戳归类到 `TS_BUCKETS` 之一。

    只做"粗粒度"归类（够 `dump_recent_sessions` 用），不追求精确到分钟：
    没有年份的 `M月D日` 一律按"今年"处理（跨年那一周会有误差，已记录在偏差里）。
    '''
    import datetime as _dt

    text = (ts or '').strip()
    if not text:
        return 'unknown'
    if re.fullmatch(r'\d{1,2}:\d{2}', text):
        return 'today'
    if text.startswith('昨天'):
        return 'yesterday'
    if text.startswith('前天'):
        return 'older'
    if _WEEKDAY_TS.match(text):
        return 'week'
    m = _FULL_DATE_TS.match(text)
    if m:
        year = int(m.group(1))
        this_year = (now or _dt.datetime.now()).year
        return 'year' if year == this_year else 'older'
    m = _MONTH_DAY_TS.match(text)
    if m:
        return 'month'
    return 'unknown'


# --------------------------------------------------------------------------- #
# 右键菜单 / 弹层文案（多语言）
# --------------------------------------------------------------------------- #
#: 引用回复的菜单项
MENU_QUOTE = ('引用', 'Quote', '引用')
#: 转发的菜单项
MENU_FORWARD = ('转发', 'Forward', '轉發')
#: 转发选择器里的确认按钮
MENU_SEND = ('发送', 'Send', '傳送')
#: @ 弹层里的"所有人"（群主/管理员才有）
MENTION_ALL = ('所有人', 'All', '所有人')
#: 工具栏"发送文件"按钮
BTN_SEND_FILE = ('发送文件', 'Send File', '傳送檔案')
#: 文件选择对话框里的"打开/选择"按钮
BTN_DIALOG_OPEN = ('打开', 'Open', '選擇', 'Select')


# --------------------------------------------------------------------------- #
# 侧边栏 / 通讯录（多语言）
# --------------------------------------------------------------------------- #
#: 侧边栏按钮：通讯录
SIDEBAR_CONTACTS = ('通讯录', 'Contacts', '通訊錄')
#: 通讯录列表的 AT-SPI 名称
CONTACTS_LIST = ('通讯录', 'Contacts', '通訊錄')
#: 通讯录分区头（正则里的分组名）
CONTACT_SECTIONS = ('群聊', '公众号、服务号', '企业微信联系人', '联系人')


#: 聊天记录里"嵌在正文末尾"的时间戳（对应 Windows 的 Message_Timestamp_pattern）。
#: 与 TIME_ONLY 的区别：TIME_ONLY 匹配"整行只有时间"，这里匹配"正文 + 时间"。
HISTORY_TIMESTAMP = re.compile(
    # 前置断言：不能紧跟在数字或冒号后面，否则 "…20:27:59" 会误匹配出 "27:59"
    r'(?<![\d:])(\d{4}年\d{1,2}月\d{1,2}日\s星期[一二三四五六日]\s\d{2}:\d{2}'
    r'|\d{1,2}月\d{1,2}日\s星期[一二三四五六日]\s\d{2}:\d{2}'
    r'|\d{1,2}月\d{1,2}日\s\d{2}:\d{2}'
    r'|昨天\s\d{2}:\d{2}'
    r'|星期[一二三四五六日]\s\d{2}:\d{2}'
    r'|\d{2}:\d{2})$')
