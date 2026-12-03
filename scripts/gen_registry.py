#!/usr/bin/env python3
"""生成 `src/pyweixin/linux/_registry.py`（Linux 对齐注册表）。

为什么要生成：Windows 侧公开接口有 140+ 个，手抄容易漏、且难以保证与源码同步。
这里用 AST 扫 Windows 源码得到"全部公开名"，再用"按类默认 + 逐项覆盖"的规则
给出 Linux 分级，最后落成一个纯数据模块（运行时不依赖 AST）。

分级定义（与 docs/CAPABILITY-MATRIX.md 一致）：

* **A**：用现有 AT-SPI + XTest 就能对齐，行为可与 Windows 一致
* **B**：能实现，但需要额外手段（截图/OCR/剪贴板/滚动/WebView），行为有已知偏差
* **C**：不可行或不划算（无头环境缺设备、重 Web 容器），调用抛 NotImplementedError

状态：

* `implemented`：S0 起已经能用
* `planned`：可行但尚未实现（抛 NotImplementedError，带计划阶段）
* `infeasible`：C 级

用法::

    python3 scripts/gen_registry.py            # 写入 src/pyweixin/linux/_registry.py
    python3 scripts/gen_registry.py --check    # 只校验，不写文件
"""
from __future__ import annotations

import argparse
import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / 'src' / 'pyweixin'
TARGET = SRC / 'linux' / '_registry.py'

WINDOWS_MODULES = {
    'WeChatAuto': SRC / 'WeChatAuto.py',
    'WeChatTools': SRC / 'WeChatTools.py',
    'utils': SRC / 'utils.py',
}

#: 每个类的默认分级
CLASS_DEFAULT_GRADE = {
    'AutoReply': 'B', 'Call': 'C', 'Collections': 'B', 'Contacts': 'B',
    'FriendSettings': 'B', 'Files': 'B', 'Moments': 'B', 'Messages': 'A',
    'Monitor': 'B', 'Settings': 'A', 'Tools': 'A', 'Navigator': 'A',
}

#: 每个类的默认阶段
CLASS_DEFAULT_PHASE = {
    'Messages': 'S1', 'Navigator': 'S1', 'Files': 'S2', 'Monitor': 'S2',
    'AutoReply': 'S2', 'Contacts': 'S3', 'FriendSettings': 'S3',
    'Collections': 'S4', 'Moments': 'S4', 'Settings': 'S4', 'Call': 'S4',
    'Tools': 'S2', 'utils': 'S2',
}

#: 逐项覆盖：full_name -> (grade, phase, note)
OVERRIDES = {
    # ---- C 级：不可行 ----
    'WeChatAuto.Call.voice_call': ('C', 'S4', '无头服务器无麦克风/扬声器，通话无意义'),
    'WeChatAuto.Call.video_call': ('C', 'S4', '无头服务器无摄像头，通话无意义'),
    'WeChatAuto.Messages.send_audios_to_friend': ('C', 'S2', '发送语音需要录音设备，无头环境不可行'),
    'Navigator.open_channels': ('C', 'S4', '视频号是重 Web 容器（WeChatAppEx），无头下渲染与 a11y 树不可靠'),
    'Navigator.search_channels': ('C', 'S4', '同上'),
    'Navigator.open_miniprogram_pane': ('C', 'S4', '小程序是重 Web 容器，无头下不可靠'),
    'Navigator.search_miniprogram': ('C', 'S4', '同上'),
    'utils.process_audios': ('C', 'S2', '依赖 sounddevice 播放音频以录制语音，无头环境不可行'),

    # ---- B 级：需要额外手段 ----
    'WeChatAuto.Messages.pull_messages': ('B', 'S3', '列表虚拟化，需滚动 + 等待重绘'),
    'WeChatAuto.Messages.dump_chat_history': ('B', 'S3', '同上；长历史需反复滚动'),
    'WeChatAuto.Messages.search_chat_history': ('B', 'S3', '搜索窗口结构需按版本适配'),
    'WeChatAuto.Messages.check_new_messages': ('B', 'S1', '无 UIA 私有属性，未读只能按 [N条] 文本推断'),
    'WeChatAuto.Messages.save_media': ('B', 'S2', '已实现并真机验证（2026-12-03）：右键另存为 + dialogs.choose_folder；保留原始文件名；只处理可见区媒体行；真机保存微信图片成功'),
    'WeChatAuto.Messages.accept_group_invitation': ('B', 'S3', '邀请卡片为自绘控件，靠文本定位'),
    'WeChatAuto.Messages.message_chain': ('B', 'S2', '接龙面板控件结构需实测'),
    'WeChatAuto.Messages.send_messages_to_friends': ('A', 'S1', '多会话循环发送'),
    'WeChatAuto.Files.send_files_to_friend': ('B', 'S2', '已真机验证：剪贴板 text/uri-list 可发 txt；图片走 image/png 也可'),
    'WeChatAuto.Files.send_files_to_friends': ('B', 'S2', '同上'),
    'WeChatAuto.Files.save_chatfiles': ('B', 'S3', '聊天文件窗口遍历 + 另存'),
    'WeChatAuto.Files.export_recent_files': ('B', 'S3', '同上'),
    'WeChatAuto.Files.export_videos': ('A', 'S4', '纯文件系统操作，直接读 ~/.xwechat 与 ~/Documents/xwechat_files'),
    'WeChatAuto.Files.export_wxfiles': ('A', 'S4', '纯文件系统操作'),
    'WeChatAuto.AutoReply.auto_reply_to_friend': ('B', 'S2', '依赖监听 diff + 消息方向判定'),
    'WeChatAuto.AutoReply.auto_reply_messages': ('B', 'S2', '依赖未读识别，精度低于 Windows'),
    'WeChatAuto.Monitor.listen_on_chat': ('B', 'S2', '用「列表项 name 序列 diff」替代 runtime_id'),
    'WeChatAuto.Monitor.listen_on_newMemberJoin': ('B', 'S3', '无 class_name，退化为文本前缀匹配'),
    'WeChatAuto.Contacts.get_friends_detail': ('B', 'S3', '资料页多为自绘标签，字段完整性需实测'),
    'WeChatAuto.Contacts.get_wecom_friends_detail': ('B', 'S3', '同上'),
    'WeChatAuto.Contacts.get_serAcc_detail': ('B', 'S3', '同上'),
    'WeChatAuto.Contacts.get_offAcc_detail': ('B', 'S3', '同上'),
    'WeChatAuto.Contacts.get_groups_info': ('B', 'S3', '依赖搜索结果面板结构'),
    'WeChatAuto.Contacts.get_common_groups': ('B', 'S3', '已实现并真机验证（2026-12-03）：点「共同群聊」行的**数值标签**弹浮层读群名（点行本身 NOOP）；郭柄谦实测 3/3'),
    'WeChatAuto.Contacts.get_friend_profile': ('B', 'S3', '已实现并真机验证（2026-12-03）：资料页 8 字段全读（显示名/昵称/微信号/地区/备注/共同群聊/来源/添加时间）；head_image 头像导出未移植（显式报错）'),
    'WeChatAuto.Contacts.get_tags': ('B', 'S3', '通讯录管理界面分区遍历'),
    'WeChatAuto.Contacts.check_new_friends': ('B', 'S3', '有账号风险，不建议自动化'),
    'WeChatAuto.FriendSettings.add_new_friend': ('B', 'S3', '可行但有封号风险'),
    'WeChatAuto.FriendSettings.delete_friend': ('B', 'S3', '不可逆操作，需 dry_run 保护'),
    'WeChatAuto.FriendSettings.block_friend': ('B', 'S3', '同上'),
    'WeChatAuto.FriendSettings.change_privacy': ('B', 'S3', '权限面板需逐项适配'),
    'WeChatAuto.FriendSettings.get_common_groups': ('B', 'S3', '同 Contacts.get_common_groups'),
    'WeChatAuto.Collections.take_notes': ('B', 'S4', '笔记编辑器控件需实测'),
    'WeChatAuto.Collections.save_notes': ('B', 'S4', 'Markdown 导出需转换'),
    'WeChatAuto.Collections.save_files': ('B', 'S4', '收藏文件另存'),
    'WeChatAuto.Collections.cardLink_to_url': ('B', 'S4', '卡片链接需解析'),
    'WeChatAuto.Collections.collect_offAcc_articles': ('B', 'S4', '文章列表在 Web 容器内'),
    'WeChatAuto.Moments.post_moments': ('B', 'S4', '选图走文件对话框；发布面板自绘'),
    'WeChatAuto.Moments.post_notes': ('B', 'S4', '同上'),
    'WeChatAuto.Moments.dump_recent_posts': ('B', 'S4', '朋友圈是内嵌 Chromium，文本可能拿不全，需 OCR 兜底'),
    'WeChatAuto.Moments.dump_friend_posts': ('B', 'S4', '同上'),
    'WeChatAuto.Moments.like_posts': ('B', 'S4', 'Windows 本身就用像素识别按钮，Linux 可照做'),
    'WeChatAuto.Moments.like_friend_posts': ('B', 'S4', '同上'),
    'Navigator.open_moments': ('B', 'S4', '需 --force-renderer-accessibility 才有 a11y 树'),
    'Navigator.open_friend_moments': ('B', 'S4', '同上'),
    'Navigator.open_search': ('B', 'S4', '搜一搜为独立 Web 窗口'),
    'Navigator.open_chatSearch_window': ('B', 'S3', '搜索窗口结构需适配'),
    'Navigator.open_chat_history': ('B', 'S3', '已实现并真机验证（2026-12-03）：语义按钮「聊天记录」hover+点击开窗；分区=page tab 语义点击；差异：无「群成员」分区（Linux 7 个 tab）、音乐与音频->音乐；幂等（已开不重开）'),
    'Navigator.search_official_account': ('B', 'S4', '文章内容在 Web 容器内'),
    'Tools.about_weixin': ('B', 'S4', '关于页信息需解析'),
    'Tools.where_userlib_folder': ('B', 'S4', '路径需从进程参数推导'),
    'Tools.is_my_bubble': ('B', 'S0', '截图 + 像素判定（与 Windows 同一套启发式）'),
    'Tools.is_group_chat': ('B', 'S1', '已实现并真机验证（2026-12-03）：标题成员数标签「(8)」存在性判据（等价 Windows current_chat_count_label）；群聊(8)=True / 文件传输助手=False'),
    'Navigator.find_friend_in_SessionList': ('B', 'S1', '第二项返回 ChatRow 而非窗口对象（更有用，但不完全同形）'),
    'Navigator.search_friend': ('B', 'S1', '只搜索不打开会话（Windows 会切换到该聊天）'),
    'Navigator.open_chatinfo': ('B', 'S1', '已实现并真机验证（2026-12-03）：语义按钮 hover+点击开面板；群聊(8) 成员列表 8/8 可读；返回只读 dump；面板顶部字段仍无文本节点（GROUP-MEMBER-LIST.md）'),
    'WeChatAuto.Contacts.get_groupMembers_info': ('B', 'S3', '面板成员昵称未进 AT-SPI（截图可见、树里没有），按"不 OCR 猜"原则未实现'),
    'WeChatAuto.FriendSettings.pin_chat': ('A', 'S3', '已真机验证：置顶↔取消置顶，含恢复（文件传输助手）'),
    'WeChatAuto.FriendSettings.mute_notification': ('A', 'S3', '已真机验证：消息免打扰↔允许消息通知，含恢复（文件传输助手）'),
    'Tools.is_sns_at_bottom': ('B', 'S4', '朋友圈列表底部判定'),
    'Tools.collapse_contact_manage': ('A', 'S3', '实现已就绪，但通讯录管理窗口入口未开放（DEVIATIONS 6.15），无法真机验证'),
    'WeChatAuto.Settings.Log_out': ('A', 'S4', '实现就绪；**未真机验证**——验证即退出登录，与无人值守策略冲突，需人工授权后验证'),
    'WeChatAuto.Settings.change_language': ('A', 'S4', 'partial（实现就绪）：跟随系统->简体中文真机验证过一次（2026-12-01）；二次打开下拉会留 282x177 无节点弹层，可能无法切回（MENU-MAP 9.11.4c）'),
    'WeChatAuto.Settings.auto_download_size': ('A', 'S4', 'partial（实现就绪）：Linux 设置页无「自动下载大小」输入框，size 参数不生效，仅切开关'),
    'Tools.cancel_pin': ('A', 'S3', '裸 Xvfb 无窗口管理器时返回 False（不报错）'),
    'utils.At': ('B', 'S2', '@ 弹层需逐字输入触发；本轮按授权只做 dry_run，未在群里真发'),
    'WeChatAuto.Messages.reply_with_quote': ('B', 'S2', '已真机验证：右键气泡→AT-SPI 找“引用”→点击→粘贴→回车（原先判定为不可用是坐标打偏所致）'),
    'utils.At_all': ('B', 'S2', '同上'),
    'utils.get_new_message_num': ('B', 'S1', '无 FullDescription(30159)，只能逐项累加'),
    'utils.NativeChooseFolder': ('B', 'S2', '已实现：linux/dialogs.py 驱动系统选择文件夹/另存为对话框（多语言标题语义定位、名称框前缀插入保留默认文件名、确认后判对话框消失）；2026-12-03 真机验证（文件消息右键另存为 -> 存入指定目录且不改名）'),
    'utils.scan_for_new_messages': ('B', 'S1', '无 automation_id，靠名称正则'),
    'utils.parse_messages': ('B', 'S1', '无 class_name，按文本前缀推断类型'),
    'utils.parse_chat_history': ('B', 'S3', '同上'),
    'utils.traverse_chatList': ('B', 'S3', '无焦点元素接口，改列表枚举 + 滚动'),
    'utils.traverse_chatHistoryList': ('B', 'S3', '已实现并真机验证（2026-12-03）：滚动采集（与 pull_messages 同内核）；返回 (文本, None, 类型)（历史项 kids=0 无发送者子控件）；媒体分区走缩略图网格（文件/图片分区实测 5 文件名/4 缩略图）'),
    'utils.get_focused_element': ('A', 'S3', 'AT-SPI 的 FOCUSED 状态，已实现'),
    'WeChatAuto.Contacts.get_offAcc_info': ('B', 'S3', 'Linux 客户端把公众号与服务号合并为一个分区，两个方法返回同一份列表'),
    'WeChatAuto.Contacts.get_serAcc_info': ('B', 'S3', '同上：与 get_offAcc_info 共用「公众号、服务号」分区'),
    'utils.ColorMatch.click_green_send_button': ('B', 'S4', 'ffmpeg 截图 + RGB 判定'),
    'utils.ColorMatch.click_gray_ellipsis_button': ('B', 'S4', '同上'),

    # ---- S0 已实现 ----
    'Navigator.open_weixin': ('A', 'S0', '已实现：启动/附着主窗口'),
    'Navigator.connect_weixin': ('A', 'S0', '已实现：附着已运行的主窗口'),
    'Navigator.capture_Login_QRCode': ('A', 'S0', '已实现：登录二维码截图'),
    'Navigator.open_dialog_window': ('A', 'S0', '已实现：按名字打开会话（幂等）'),
    'WeChatAuto.Messages.send_messages_to_friend': ('A', 'S0', '已实现并真机验证：发文本 + 回读校验；支持 at_members/at_all'),
    'Tools.is_weixin_running': ('A', 'S0', '已实现：扫描 /proc'),
    'Tools.where_weixin': ('A', 'S0', '已实现：固定路径探测'),
    'Tools.get_weixin_version': ('A', 'S0', '已实现：扫二进制版本号'),
    'Tools.language_detector': ('A', 'S0', '已实现：读 WeChatAppEx --lang='),
    'Tools.get_weixin_hwnd': ('B', 'S0', '返回 X11 window id 而非 HWND（语义等价）'),
    'Tools.move_window_to_center': ('A', 'S0', '已实现：xdotool 摆位'),
}

#: S0 起已经可用的方法（其余一律 planned / infeasible）
IMPLEMENTED = frozenset({
    'Navigator.open_weixin',
    'Navigator.connect_weixin',
    'Navigator.capture_Login_QRCode',
    'Navigator.open_dialog_window',
    'WeChatAuto.Messages.send_messages_to_friend',
    'Tools.is_weixin_running',
    'Tools.where_weixin',
    'Tools.get_weixin_version',
    'Tools.language_detector',
    'Tools.get_weixin_hwnd',
    'Tools.move_window_to_center',
    # ---- S1 ----
    'WeChatAuto.Messages.dump_sessions',
    'WeChatAuto.Messages.dump_recent_sessions',
    'WeChatAuto.Messages.send_messages_to_friends',
    'WeChatAuto.Messages.check_new_messages',
    'Navigator.find_friend_in_SessionList',
    'Tools.is_my_bubble',
    'WeChatAuto.Monitor.listen_on_sessionList',
    'WeChatAuto.Monitor.listen_on_newMessages',
    'WeChatAuto.Monitor.listen_on_chat',
    'utils.get_new_message_num',
    'utils.scan_for_new_messages',
    'utils.parse_messages',
    'utils.NativeChooseFolder',
    'Navigator.open_chatinfo',
    'WeChatAuto.Settings.Log_out',
    'WeChatAuto.Settings.change_language',
    'WeChatAuto.Settings.auto_download_size',
    'Tools.is_group_chat',
    'WeChatAuto.Messages.save_media',
    # ---- S2 ----
    'WeChatAuto.Files.send_files_to_friend',
    'WeChatAuto.Files.send_files_to_friends',
    'utils.At',
    'utils.At_all',
    # ---- S3 ----
    'Tools.where_wxid_folder',
    'Tools.where_msg_folder',
    'Tools.where_favoriteTemp_folder',
    'Tools.where_db_folder',
    'Tools.where_chatfiles_folder',
    'Tools.where_video_folder',
    'Tools.get_current_wxid',
    'Tools.match_duration',
    'Tools.is_scrollable',
    'Tools.get_next_item',
    'Navigator.open_contacts',
    'WeChatAuto.Contacts.get_friends_info',
    'WeChatAuto.Contacts.get_groups_info',
    'WeChatAuto.Messages.pull_messages',
    'WeChatAuto.Messages.dump_chat_history',
    # ---- S3-A 组 ----
    'WeChatAuto.Contacts.get_wecom_friends_info',
    'WeChatAuto.Contacts.get_offAcc_info',
    'WeChatAuto.Contacts.get_serAcc_info',
    'utils.get_focused_element',
    # ---- S3 免许可组 ----
    'WeChatAuto.Messages.search_chat_history',
    'utils.parse_chat_history',
    'utils.traverse_chatList',
    # ---- S3 零许可组 2 ----
    'WeChatAuto.Files.export_wxfiles',
    'WeChatAuto.Files.export_videos',
    'Tools.find_Popover',
    'Tools.collapse_contacts',
    'Tools.cancel_pin',
    'Tools.activate_chatList',
    'Tools.select_chatList',
    'Tools.get_search_result',
    # ---- S3 打开窗口（只读，已授权） ----
    'Navigator.open_collections',
    'Navigator.search_friend',
    # ---- 菜单修正后恢复 ----
    'WeChatAuto.Messages.reply_with_quote',
    # ---- 会话菜单（真机验证） ----
    'WeChatAuto.FriendSettings.pin_chat',
    'WeChatAuto.FriendSettings.mute_notification',

    'Navigator.open_chat_history',
    'Tools.activate_chatHistoryList',
    'Tools.select_chatHistoryList',
    'utils.traverse_chatHistoryList',
    'Navigator.open_friend_profile',
    'WeChatAuto.Contacts.get_friend_profile',
    'WeChatAuto.Contacts.get_common_groups',
    'WeChatAuto.Contacts.get_friends_detail',
    'Navigator.open_my_profile',
    'WeChatAuto.Contacts.check_my_info',
    'WeChatAuto.FriendSettings.star_friend',
    'WeChatAuto.FriendSettings.change_remark',
    'WeChatAuto.FriendSettings.clear_chat_history',
    'WeChatAuto.FriendSettings.delete_friend',
    'WeChatAuto.FriendSettings.block_friend',
    'WeChatAuto.FriendSettings.change_privacy',
    'WeChatAuto.FriendSettings.get_common_groups',
    'WeChatAuto.Messages.message_chain',
    'WeChatAuto.Messages.accept_group_invitation',
    'WeChatAuto.Collections.cardLink_to_url',
    'WeChatAuto.Collections.save_files',
    'Navigator.open_note',
    'WeChatAuto.Collections.take_notes',
    'WeChatAuto.Collections.save_notes',
    'WeChatAuto.AutoReply.auto_reply_to_friend',
    'WeChatAuto.AutoReply.auto_reply_messages',
    'utils.ColorMatch.click_green_send_button',
    'utils.ColorMatch.click_gray_ellipsis_button',
    'WeChatAuto.Moments.post_moments',
    'WeChatAuto.Moments.dump_recent_posts',
    'WeChatAuto.Moments.like_posts',
    'WeChatAuto.Moments.dump_friend_posts',
    'WeChatAuto.Moments.like_friend_posts',
    'WeChatAuto.Moments.post_notes',
    'Navigator.open_settings',
    'Navigator.open_friend_moments',
    'Navigator.open_seperate_dialog_window',
    'Tools.activate_momentsList',
    'Tools.is_sns_at_bottom',
    'WeChatAuto.Contacts.get_wecom_friends_detail',
    'WeChatAuto.Contacts.get_serAcc_detail',
    'WeChatAuto.Contacts.get_offAcc_detail',
    'Navigator.open_moments',
    'Navigator.open_chatSearch_window',})

#: 别名：Windows 名 -> 额外暴露的名字（Linux 侧习惯叫法）
ALIASES = {
    'Navigator.open_dialog_window': ['Navigator.open_chat'],
    'Navigator.capture_Login_QRCode': ['Navigator.capture_login_qrcode'],
    'Tools.get_weixin_hwnd': ['Tools.get_window_id'],
    'utils.get_focused_element': ['utils.get_focused'],
}


def _qualify(module, class_name, member):
    """统一成对外暴露的名字：WeChatAuto.<Cls>.<m> / Tools.<m> / Navigator.<m> / utils.<f>"""
    if module == 'utils':
        return f'utils.{class_name}.{member}' if class_name else f'utils.{member}'
    if module == 'WeChatTools':
        return f'{class_name}.{member}'          # Tools / Navigator
    return f'{module}.{class_name}.{member}'      # WeChatAuto.<Cls>


def scan_windows():
    '''返回 [(full_name, class_name, member, kind, params, doc), ...]'''
    out = []
    for module, path in WINDOWS_MODULES.items():
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for sub in node.body:
                    if not isinstance(sub, ast.FunctionDef) or sub.name.startswith('_'):
                        continue
                    params = [a.arg for a in sub.args.args]
                    full = _qualify(module, node.name, sub.name)
                    out.append((full, node.name, sub.name, 'method', params,
                                (ast.get_docstring(sub) or '').strip().split('\n')[0][:80]))
            elif isinstance(node, ast.FunctionDef) and not node.name.startswith('_'):
                params = [a.arg for a in node.args.args]
                out.append((_qualify(module, None, node.name), module, node.name,
                            'function', params,
                            (ast.get_docstring(node) or '').strip().split('\n')[0][:80]))
    return out


def grade_for(full_name, class_name):
    if full_name in OVERRIDES:
        grade, phase, note = OVERRIDES[full_name]
        return grade, phase, note
    grade = CLASS_DEFAULT_GRADE.get(class_name, 'B')
    phase = CLASS_DEFAULT_PHASE.get(class_name, 'S3')
    return grade, phase, ''


def build():
    entries = []
    for full, cls, member, kind, params, doc in scan_windows():
        grade, phase, note = grade_for(full, cls)
        entries.append({
            'name': full, 'class': cls, 'member': member, 'kind': kind,
            'params': params, 'doc': doc,
            'grade': grade, 'phase': phase, 'note': note,
            'status': ('implemented' if full in IMPLEMENTED
                       else 'infeasible' if grade == 'C' else 'planned'),
        })
    return entries


def render(entries):
    lines = [
        "'''Linux 对齐注册表（自动生成，请勿手改）。",
        '',
        '生成脚本：`scripts/gen_registry.py`；覆盖测试：`tests/test_linux_parity.py`。',
        '',
        '每条记录描述一个 Windows 公开名在 Linux 侧的分级与状态：',
        '',
        '* grade: A=可对齐 / B=有偏差 / C=不可行',
        '* status: implemented / planned / infeasible',
        '* phase: 计划阶段 S0-S4',
        "'''",
        '',
        'from __future__ import annotations',
        '',
        'SPECS: list[dict] = [',
    ]
    for e in entries:
        lines.append('    ' + json.dumps(e, ensure_ascii=False) + ',')
    lines += [']', '', '', 'def by_name() -> dict:',
              "    return {s['name']: s for s in SPECS}", '']
    return '\n'.join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--check', action='store_true')
    args = ap.parse_args()
    entries = build()
    text = render(entries)
    if args.check:
        current = TARGET.read_text(encoding='utf-8') if TARGET.exists() else ''
        if current != text:
            print('registry 与源码不同步，请运行 scripts/gen_registry.py', file=sys.stderr)
            return 1
        print(f'registry ok: {len(entries)} 条')
        return 0
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(text, encoding='utf-8')
    from collections import Counter
    print(f'wrote {TARGET} ({len(entries)} entries)')
    print('grade:', dict(Counter(e['grade'] for e in entries)))
    print('status:', dict(Counter(e['status'] for e in entries)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
