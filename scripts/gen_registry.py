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
    'WeChatAuto.AutoReply.auto_reply_to_friend': ('B', 'S2', '已实现（2026-12-03，单测）：编排已验证原语（listen_on_chat diff 监听 + 发送链 + open_listening_mode 防息屏）；callback(消息,contexts)->回复，空返回不发；save_file/save_media 与 Windows 同为监听器参数、Linux 监听器未实现该两项（显式报错）；live-deferred（:99 输入层故障）'),
    'WeChatAuto.AutoReply.auto_reply_messages': ('B', 'S2', '已实现（2026-12-03，单测）：scan_for_new_messages 未读扫描 + 逐个回复；chatOnly 跳群聊、never_reply 黑名单（含 empirical.NEVER_REPLY）、maxPages=0 置顶区安全模式；live-deferred（同上）'),
    'WeChatAuto.Call.voice_call': ('C', 'S4', '无头服务器无麦克风/扬声器，通话无意义'),
    'WeChatAuto.Call.video_call': ('C', 'S4', '无头服务器无摄像头，通话无意义'),
    'WeChatAuto.Collections.take_notes': ('B', 'S4', '已实现（2026-12-03，单测）：笔记窗编辑区写文本（CJK 走剪贴板）-> 文件剪贴板 Ctrl+V -> Ctrl+S 保存；share_moments=True=发朋友圈（破坏性）显式 NotImplementedError；⚠ 保存会留新笔记（状态改变），真机演练需人工授权 -> live-deferred'),
    'WeChatAuto.Collections.save_files': ('B', 'S4', '已实现（2026-12-03，单测）：右键「复制」-> save_pasted_file（BL-3 真机验证过的剪贴板文件读取）落盘；返回 (时间戳, 文件名)（时间戳正则已对齐无年形态 6月2日）；**live-deferred**（同上）'),
    'WeChatAuto.Collections.save_notes': ('B', 'S4', '已实现（2026-12-03，单测）：清 favoriteTemp -> 双击笔记行 -> 缓存落盘 -> Notes2MD 转 md -> 关窗；返回 [时间戳]（Windows 同形）；Notes2MD 需 bs4（缺时错误清晰）；**live-deferred**'),
    'WeChatAuto.Collections.cardLink_to_url': ('B', 'S4', '已实现（2026-12-03，单测 8 项含删除分支）：右键「复制链接」-> 剪贴板读 url（复用已验证原语）；非链接行菜单自证跳过；delete=True 删收藏卡=**破坏性**，真机只用 False、删除分支单测覆盖；**live-deferred**（收藏面板当晚打不开，UI 输入层故障）'),
    'WeChatAuto.Collections.collect_offAcc_articles': ('B', 'S4', '部分实现（2026-12-04）：文章链接采集 collect_article_links 已按「复制链接」模式实现并单测（cardLink_to_url 同款已验证原语，只读）；**打开公众号主页**依赖 Navigator.search_official_account（planned：文章列表在 WeChatAppEx Web 容器，需真机取证），调用在该步抛可读 NotImplementedError -> 整体保持 planned'),
    'WeChatAuto.Contacts.check_my_info': ('B', 'S3', '已实现并真机验证（2026-12-03）：返回 {昵称,微信号,wxid,地区}（Windows 同键集）；昵称/微信号与设置页交叉校验一致（天枰座/Xiao_874216562）；wxid 账号目录推导；head_image 未移植（显式报错）'),
    'WeChatAuto.Contacts.get_groupMembers_info': ('B', 'S3', '已实现：list 聊天成员 下的 list item 直接枚举（实测群聊(8) 读到 8 个昵称）；此前 面板成员未进 AT-SPI 的结论是错的'),
    'WeChatAuto.Contacts.get_friends_info': ('B', 'S3', '通讯录联系人分区枚举，同名去重（与 Windows 一致）；note 由 VERIFIED-ASSUMPTIONS 追踪'),
    'WeChatAuto.Contacts.get_wecom_friends_info': ('B', 'S3', '企业微信联系人分区枚举；同上去重'),
    'WeChatAuto.Contacts.get_serAcc_info': ('B', 'S3', '同上：与 get_offAcc_info 共用「公众号、服务号」分区'),
    'WeChatAuto.Contacts.get_offAcc_info': ('B', 'S3', 'Linux 客户端把公众号与服务号合并为一个分区，两个方法返回同一份列表'),
    'WeChatAuto.Contacts.get_friends_detail': ('B', 'S3', '已实现并真机验证（2026-12-03）：通讯录逐行点开资料页采集（残影判据+连续两次一致的稳定性判据）；真机连续两人正确区分；字段完整性随人而异（通讯录路由下显示名偶缺）；limit 为 Linux 扩展'),
    'WeChatAuto.Contacts.get_wecom_friends_detail': ('B', 'S3', '已实现（2026-12-04，单测）：「企业微信联系人」分区逐行采集（get_friends_detail 同内核：残影+稳定性双判据）；live-deferred'),
    'WeChatAuto.Contacts.get_serAcc_detail': ('B', 'S3', '已实现（2026-12-04，单测）：「公众号、服务号」分区逐行采集；⚠ 已记录差异：Linux 公众号/服务号同一分区（与 get_serAcc_info 同分区事实一致），与 get_offAcc_detail 返回同一切片；live-deferred'),
    'WeChatAuto.Contacts.get_offAcc_detail': ('B', 'S3', '已实现（2026-12-04，单测）：同 get_serAcc_detail（同分区同切片，差异已记录）；live-deferred'),
    'WeChatAuto.Contacts.get_groups_info': ('B', 'S3', '依赖搜索结果面板结构'),
    'WeChatAuto.Contacts.get_common_groups': ('B', 'S3', '已实现并真机验证（2026-12-03）：点「共同群聊」行的**数值标签**弹浮层读群名（点行本身 NOOP）；郭柄谦实测 3/3'),
    'WeChatAuto.Contacts.get_friend_profile': ('B', 'S3', '已实现并真机验证（2026-12-03）：资料页 8 字段全读（显示名/昵称/微信号/地区/备注/共同群聊/来源/添加时间）；head_image 头像导出未移植（显式报错）'),
    'WeChatAuto.Contacts.get_recent_groups': ('B', 'S3', '已实现（2026-12-07 批3）：通讯录管理窗「最近群聊」分区只读；真机返回空=账号无记录（空态图标为证）。原「入口未开放」系输入损坏时代误判，入口 2026-12-06 Xfce 翻案可开'),
    'WeChatAuto.Contacts.get_tags': ('B', 'S3', '已实现（2026-12-07 批3）：管理窗「标签」分区只读；真机返回空=账号无标签。入口翻案同上'),
    'WeChatAuto.Contacts.check_new_friends': ('B', 'S3', '未写实现且**等老板逐项批准**：通过好友申请=改账号联系人（注册表原注：不建议自动化）。守卫测试钉死 planned'),
    'WeChatAuto.FriendSettings.add_new_friend': ('B', 'S3', '可行但有封号风险'),
    'WeChatAuto.FriendSettings.mute_notification': ('A', 'S3', '已真机验证：消息免打扰↔允许消息通知，含恢复（文件传输助手）'),
    'WeChatAuto.FriendSettings.pin_chat': ('A', 'S3', '已真机验证：置顶↔取消置顶，含恢复（文件传输助手）'),
    'WeChatAuto.FriendSettings.clear_chat_history': ('B', 'S3', '已实现并真机验证（2026-12-03）：聊天信息「清空聊天记录」-> 确认框（真机按钮文案=清空/取消）；**默认 confirm=False 只点「取消」**（老板批示 reach-confirm-then-cancel，单测钉死确认键绝不被点）；真机门面往返验证：到达确认框->取消->历史无损；真删需显式 confirm=True'),
    'WeChatAuto.FriendSettings.change_privacy': ('B', 'S3', '已实现（2026-12-03，单测覆盖）：菜单「设置朋友权限」入口可点；逐项开关控件语义未取证，返回面板现状；**不真机演练**'),
    'WeChatAuto.FriendSettings.star_friend': ('B', 'S3', '已实现并真机验证（2026-12-03）：资料页「更多」菜单设为/不再设为星标朋友（真机文案是「不再设为星标朋友」非「取消星标朋友」）；星标->取消星标往返验证并还原'),
    'WeChatAuto.FriendSettings.delete_friend': ('B', 'S3', '已实现（2026-12-03，单测覆盖）：菜单「删除联系人」；**不可逆，按政策不真机演练**；调用即授权'),
    'WeChatAuto.FriendSettings.block_friend': ('B', 'S3', '已实现（2026-12-03，单测覆盖）：菜单 加入黑名单/移出黑名单；**不真机演练**；调用即授权'),
    'WeChatAuto.FriendSettings.change_remark': ('B', 'S3', '已实现并真机验证（2026-12-03）：菜单「设置备注和标签」-> 备注名/描述输入 -> 完成；设->验->还原往返（zz-test-remark -> 清空还原）；注意备注会替换显示名（会话行/搜索均变），还原需按新显示名定位；电话字段未移植（显式报错）'),
    'WeChatAuto.FriendSettings.get_common_groups': ('B', 'S3', '已实现并真机验证（2026-12-03）：与 Contacts.get_common_groups 同一实现（3/3 实测）'),
    'WeChatAuto.Files.send_files_to_friend': ('B', 'S2', '已真机验证：剪贴板 text/uri-list 可发 txt；图片走 image/png 也可'),
    'WeChatAuto.Files.send_files_to_friends': ('B', 'S2', '同上'),
    'WeChatAuto.Files.save_chatfiles': ('B', 'S3', '聊天文件窗口遍历 + 另存'),
    'WeChatAuto.Files.export_recent_files': ('B', 'S3', '同上'),
    'WeChatAuto.Files.export_videos': ('A', 'S4', '纯文件系统操作，直接读 ~/.xwechat 与 ~/Documents/xwechat_files'),
    'WeChatAuto.Files.export_wxfiles': ('A', 'S4', '纯文件系统操作'),
    'WeChatAuto.Moments.post_moments': ('B', 'S4', '已实现（2026-12-04，单测）：发表右键->相册->文件对话框装媒体（BL-2 驱动）->粘贴文本->ColorMatch 绿色发表键；**发表=账号可见动作**：commit=False 在最终发表前收手（单测钉死发表坐标绝不被点），默认 True（Windows 真发）；live-deferred（:99 归命名线）'),
    'WeChatAuto.Moments.post_notes': ('B', 'S4', '已实现（2026-12-04，单测）：take_notes -> 笔记「更多」->「分享到朋友圈」-> 发布面板 -> ColorMatch 绿发表；**分享=发朋友圈**：commit=False 连分享项都不点（单测钉死）；live-deferred'),
    'WeChatAuto.Moments.dump_recent_posts': ('B', 'S4', '已实现（2026-12-04，单测）：只读滚动采集帖子行，parse_post_row 拆 name/content/time（Windows parse_post 同思路）；save_detail 存图链路未移植（显式报错）；live-deferred'),
    'WeChatAuto.Moments.like_posts': ('B', 'S4', '已实现（2026-12-04，单测）：ColorMatch 灰省略号->菜单「赞」/评论；**点赞/评论=账号可见动作**：commit=False 在点「赞」前收手（单测钉死）；live-deferred'),
    'WeChatAuto.Moments.dump_friend_posts': ('B', 'S4', '已实现（2026-12-04，单测）：资料页「朋友圈」行->好友 feed 采集；返回 {内容,图片数量,视频数量,发布时间}（Windows 同形；图/视频数按行文本标记启发式计数，与 Windows 数子控件的差异已记录）；save_detail 未移植（显式报错）；live-deferred'),
    'WeChatAuto.Moments.like_friend_posts': ('B', 'S4', '已实现（2026-12-04，单测）：与 like_posts 共用灰省略号->赞/评论链；**点赞=账号可见动作**：commit=False 在点「赞」前收手（单测钉死）；live-deferred'),
    'WeChatAuto.Messages.send_messages_to_friend': ('A', 'S0', '已实现并真机验证：发文本 + 回读校验；支持 at_members/at_all'),
    'WeChatAuto.Messages.reply_with_quote': ('B', 'S2', '已真机验证：右键气泡→AT-SPI 找“引用”→点击→粘贴→回车（原先判定为不可用是坐标打偏所致）'),
    'WeChatAuto.Messages.send_audios_to_friend': ('B', 'S2', '发送语音需要录音设备，无头环境不可行'),
    'WeChatAuto.Messages.message_chain': ('B', 'S2', '已实现（2026-12-03，单测 9 项）：链路按真机探明映射（粘贴 #接龙 -> 编辑接龙表格 -> 独立窗字段填充 -> 发起/取消->退出）；commit 默认 True（Windows 真发语义），验证用 commit=False（单测钉死「发起接龙」绝不被点）；**真机整链未验**：当晚 X 输入层故障（悬停有效、点击/键盘失效，见 PORTING-INVENTORY Round log 10）'),
    'WeChatAuto.Messages.send_messages_to_friends': ('A', 'S1', '多会话循环发送'),
    'WeChatAuto.Messages.check_new_messages': ('B', 'S1', '无 UIA 私有属性，未读只能按 [N条] 文本推断'),
    'WeChatAuto.Messages.dump_recent_sessions': ('A', 'S1', '同上，按时间过滤'),
    'WeChatAuto.Messages.dump_sessions': ('A', 'S1', '真机验证：3x3 每轮 baseline 均读到 13 个会话'),
    'WeChatAuto.Messages.pull_messages': ('B', 'S3', '列表虚拟化，需滚动 + 等待重绘'),
    'WeChatAuto.Messages.dump_chat_history': ('B', 'S3', '同上；长历史需反复滚动'),
    'WeChatAuto.Messages.search_chat_history': ('B', 'S3', '搜索窗口结构需按版本适配'),
    'WeChatAuto.Messages.save_media': ('B', 'S2', '已实现并真机验证（2026-12-03）：右键另存为 + dialogs.choose_folder（复用 BL-2 真机验证过的驱动）；保留原始文件名（Windows 重命名 与{friend}的聊天图片N）；只处理可见区媒体行（虚拟化）；真机保存微信图片成功'),
    'WeChatAuto.Messages.accept_group_invitation': ('B', 'S3', '已实现（2026-12-03，单测）：find_invite_cards 只读扫描 + 接受点击链路；**接受=真进群（账号状态改变）**，按老板批示真机只做只读扫描、不点接受；整链真机验证待人工授权'),
    'WeChatAuto.Monitor.listen_on_chat': ('B', 'S2', '用「列表项 name 序列 diff」替代 runtime_id'),
    'WeChatAuto.Monitor.listen_on_newMemberJoin': ('B', 'S3', "取证(2026-12-01)：Windows 靠 class_name==mmui::ChatItemView 区分系统消息；Linux 实测消息项 role 全是 list item、class_name()/automation_id() 皆为 ''、可见区无系统消息样本 -> 无可靠信号，不编关键词表。捡起条件：拿到 1 条真实入群/退群系统消息，且能证明它与普通消息在 AT-SPI 有可区分属性"),
    'WeChatAuto.Monitor.listen_on_sessionList': ('B', 'S2', '轮询实现；漏检窗口已量化=interval+10.5ms（Windows 是 UIA 属性 30159 忙循环）；无 NeverReply 过滤，见 WIN32-PARITY 6.3'),
    'WeChatAuto.Monitor.listen_on_newMessages': ('B', 'S2', '轮询实现；同上'),
    'WeChatAuto.Settings.Log_out': ('A', 'S4', '实现就绪；**未真机验证**——验证即退出登录，与无人值守策略冲突，需人工授权后验证'),
    'WeChatAuto.Settings.change_style': ('A', 'S4', '已真机验证：跟随系统<->浅色模式往返，combo box 点开 3 个 menu item'),
    'WeChatAuto.Settings.change_language': ('A', 'S4', 'partial（实现就绪）：2026-12-03 结构复验——「通用」页语言 combo 存在（当前值 跟随系统）；**不执行切换**：二次打开下拉会留 282x177 无节点弹层、可能无法切回（MENU-MAP 9.11.4c），不安全故只读'),
    'WeChatAuto.Settings.auto_download_size': ('A', 'S4', '已实现并真机验证（2026-12-03 复验更正）：设置在「账号与存储」页，**有**数字输入框（旧结论找错页）；size 经输入框设置并回读（30->30，还原 20->20）；state 无名开关不盲点'),
    'WeChatAuto.Settings.change_fontsize': ('A', 'S4', '已真机验证：2->3->2，slider value 10->20->10（每档 10 步）'),
    'WeChatAuto.Settings.notification_alert': ('A', 'S4', '已真机验证：通知标记朋友圈 True->False->True；Game 在 Linux 无对应开关，显式报不支持'),
    'Tools.about_weixin': ('B', 'S4', '关于页信息需解析'),
    'Tools.is_weixin_running': ('A', 'S0', '已实现：扫描 /proc'),
    'Tools.where_weixin': ('A', 'S0', '已实现：固定路径探测'),
    'Tools.where_wxid_folder': ('A', 'S2', '2026-12-01 改用进程信号（/proc/<pid>/maps，等价 Windows memory_maps/MMKV），mtime 仅作回退'),
    'Tools.where_msg_folder': ('A', 'S2', '2026-12-01 实测 exists=True'),
    'Tools.where_favoriteTemp_folder': ('A', 'S2', '2026-12-01 修正：对齐 Windows 指向 <wxid>/business/favorite/temp（此前误指向 db_storage/favorite，那是收藏数据库）'),
    'Tools.where_db_folder': ('A', 'S2', '2026-12-01 实测 exists=True'),
    'Tools.where_chatfiles_folder': ('A', 'S2', '2026-12-01 实测 exists=True'),
    'Tools.where_video_folder': ('A', 'S2', '2026-12-01 实测 exists=True'),
    'Tools.where_userlib_folder': ('B', 'S4', '取证(2026-12-01)：Windows 读进程 cmdline 的 --user-lib-dir；Linux 主进程 /proc/<pid>/cmdline 只有 /opt/wechat/wechat、无任何参数，且全机无 --user-lib-dir -> 无等价物'),
    'Tools.get_current_wxid': ('A', 'S2', '2026-12-01 实测与账号目录名一致；仅作目录解读，非身份凭据'),
    'Tools.get_weixin_version': ('A', 'S0', '已实现：扫二进制版本号'),
    'Tools.get_weixin_hwnd': ('B', 'S0', '返回 X11 window id 而非 HWND（语义等价）'),
    'Tools.language_detector': ('A', 'S0', '已实现：读 WeChatAppEx --lang='),
    'Tools.cancel_pin': ('A', 'S3', '裸 Xvfb 无窗口管理器时返回 False（不报错）'),
    'Tools.move_window_to_center': ('A', 'S0', '已实现：xdotool 摆位'),
    'Tools.is_scrollable': ('A', 'S2', '滚动比较首末项；真机未复验，见 VERIFIED-ASSUMPTIONS 二'),
    'Tools.is_my_bubble': ('B', 'S0', '截图 + 像素判定（与 Windows 同一套启发式）'),
    'Tools.is_group_chat': ('B', 'S1', '已实现并真机验证（2026-12-03）：标题成员数标签「(8)」存在性判据（等价 Windows current_chat_count_label）；群聊(8)=True / 文件传输助手=False'),
    'Tools.is_sns_at_bottom': ('B', 'S4', '已实现（2026-12-04，单测）：滚一步后首项不变即到底（Linux 无 class_name，is_scrollable 同判据；Windows 数 AlbumBaseCell 子控件）'),
    'Tools.activate_chatList': ('A', 'S2', '点列表中部置焦，只读'),
    'Tools.activate_chatHistoryList': ('A', 'S2', '已实现并真机验证（2026-12-03）：点列表置焦 + Home×2（Windows 同为置焦+Home×2）'),
    'Tools.activate_momentsList': ('A', 'S2', '已实现（2026-12-04，单测）：点 feed 置焦 + Home（activate_chatHistoryList 同款）'),
    'Tools.get_next_item': ('A', 'S2', '列表下一项；真机未复验'),
    'Tools.get_search_result': ('A', 'S2', '搜索结果按名字查找，只读不点击'),
    'Tools.collapse_contact_manage': ('A', 'S3', '实现已就绪，但通讯录管理窗口入口未开放（DEVIATIONS 6.15），无法真机验证'),
    'Tools.collapse_contacts': ('A', 'S2', '通讯录分区逐个收起，纯导航'),
    'Tools.select_chatList': ('A', 'S2', '选中最新非系统消息，只读'),
    'Tools.select_chatHistoryList': ('A', 'S2', '已实现并真机验证（2026-12-03）：End 后返回列表末项（最新）；真机 is_selected 恒 False、无 has_keyboard_focus 对应物；系统消息不做跳过（无 class_name）'),
    'Tools.find_Popover': ('A', 'S2', '找可见浮层，不点击'),
    'Tools.match_duration': ('A', 'S2', '纯字符串解析 30s/2min/1h'),
    'Navigator.open_weixin': ('A', 'S0', '已实现：启动/附着主窗口'),
    'Navigator.connect_weixin': ('A', 'S0', '已实现：附着已运行的主窗口'),
    'Navigator.capture_Login_QRCode': ('A', 'S0', '已实现：登录二维码截图'),
    'Navigator.find_friend_in_SessionList': ('B', 'S1', '第二项返回 ChatRow 而非窗口对象（更有用，但不完全同形）'),
    'Navigator.open_collections': ('A', 'S1', '能打开收藏面板；条目读取受限'),
    'Navigator.open_note': ('A', 'S1', '已实现（2026-12-03，单测）：收藏->左列表首项->笔记窗（Windows 同链）；**live-deferred**（当晚 :99 UI 输入层故障，收藏面板打不开）；结构按 Windows 源映射'),
    'Navigator.open_chatinfo': ('B', 'S1', '已实现并真机验证（2026-12-03）：语义按钮 hover+点击开面板；群聊(8) 成员列表 8/8 可读（evidence/group-members-20261203.json）；返回只读 dump；面板顶部字段仍无文本节点（GROUP-MEMBER-LIST.md）'),
    'Navigator.open_my_profile': ('A', 'S1', '已实现并真机验证（2026-12-03）：侧边栏「微信」按钮上方头像位（导航工具栏顶与按钮顶中点，真机 (211,110)）弹「我」资料浮层；幂等；返回字段 dict'),
    'Navigator.open_friend_profile': ('A', 'S1', '已实现并真机验证（2026-12-03）：聊天信息面板->点名字按钮->右侧资料页；返回字段 dict（Windows 返回 (pane,main_window)）；郭柄谦实测字段全读'),
    'Navigator.open_friend_moments': ('B', 'S4', '已实现（2026-12-04，单测）：资料页「朋友圈」行 -> 好友 feed；dump/like_friend_posts 同链'),
    'Navigator.open_moments': ('B', 'S4', '已实现（2026-12-04，接线）：侧边栏「朋友圈」入口（post_moments/dump_recent_posts 同链）；⚠ 帖子内 Web 内容（图片/链接卡）可读性受 Web 容器限制（旧注 a11y 标记保留）；live-deferred'),
'Navigator.open_channels': ('C', 'S4', '仍不可行（2026-12-09 复核）：Windows 走 SideBar.Discovery->视频号（WeChatTools.py:1119）；Linux 4.13 构建无「发现/视频号」入口（侧栏全量/更多菜单/搜索下拉三面取证 + AT-SPI 全树零命中）——入口层阻碍，非 webview 边界'),
    'Navigator.open_search': ('B', 'S4', '搜一搜为独立 Web 窗口'),
'Navigator.open_miniprogram_pane': ('B', 'S4', '已实现（2026-12-09 翻案）：侧栏「小程序面板」直达（无需「发现」中转），实测点开面板内嵌主窗（最近使用/我的常用网格）；内容读取 a11y 暗仍受限。老板指路「只是要求打开」'),
    'Navigator.open_settings': ('A', 'S1', '已实现（2026-12-04，接线）：复用已真机验证的 settings.open_settings（六大分类全可读，change_style/change_fontsize 等即此路径）'),
    'Navigator.open_contacts': ('A', 'S1', '能打开通讯录列表（只读导航）'),
    'Navigator.open_chatfiles': ('A', 'S1', "已实现（2026-12-08 翻案）：入口=侧栏底部「更多」弹出菜单->「聊天文件」（老板 Windows 实测指路；对应 WeChatTools.py:1260 SideBar.More->ChatFilesButton）。原「入口不存在」系查错面（只查聊天信息面板/主界面）。真机开窗+文件行可读"),
    'Navigator.search_friend': ('B', 'S1', '只搜索不打开会话（Windows 会切换到该聊天）'),
    'Navigator.open_dialog_window': ('A', 'S0', '已实现：按名字打开会话（幂等）'),
    'Navigator.open_seperate_dialog_window': ('A', 'S1', '已实现（2026-12-04，单测）：会话行双击 -> 独立聊天窗（2026-12-03 真机取证 922x892 独立微信窗）；基线差分判新窗（内嵌聊天 frame 同名陷阱）'),
    'Navigator.open_chatSearch_window': ('B', 'S3', '已实现（2026-12-04，单测）：⚠ 入口差异已记录——Windows 走顶部搜索框，Linux 走**真机确认过**的聊天信息面板「查找聊天内容」(1172,247) -> 聊天记录/搜索窗；keyword 只粘贴不回车（纯浏览，search.search 同安全约定）；对当前会话操作；live-deferred'),
    'Navigator.open_chat_history': ('B', 'S3', '已实现并真机验证（2026-12-03）：语义按钮「聊天记录」hover+点击开窗；分区=page tab 语义点击；差异：无「群成员」分区（Linux 7 个 tab）、音乐与音频->音乐；幂等（已开不重开）'),
    'Navigator.open_add_friend_panel': ('A', 'S1', "已实现（2026-12-07 批2）：「快捷操作」弹层只读 dump（发起群聊/添加朋友），读完空白点收起。原「吞点击」=输入层损坏时代误判，2026-12-06 Xfce 复测入口可开"),
    'Navigator.search_official_account': ('B', 'S4', '文章内容在 Web 容器内'),
'Navigator.search_channels': ('C', 'S4', '仍不可行（2026-12-09 复核）：同 open_channels 入口缺失；Windows 的搜索在视频号窗内 Chrome 搜索栏（WeChatTools.py:1629），Linux 无窗可入'),
'Navigator.search_miniprogram': ('C', 'S4', '仍受限（2026-12-09 复核）：搜索触发路径已定位（面板顶栏放大镜坐标级->字段->输词->回车），未走通验证——xdotool 不能输 CJK（需剪贴板中转）且字段 a11y 暗无验证信号；结果读取 webview 暗'),
    'utils.ColorMatch.click_green_send_button': ('B', 'S4', '已实现（2026-12-03，合成像素单测）：RGB 绿色启发式与 Windows _is_green_pixel 逐行一致；区域公式同款（双区域探测）；识别失败回退原坐标点击（Windows 同语义）；捕获走已验证的 x11.capture_rgb'),
    'utils.ColorMatch.click_gray_ellipsis_button': ('B', 'S4', '已实现（2026-12-03，合成像素单测）：近白/浅灰块扫描（r/g/b>220、两两差<15、命中>=5）与 Windows 一致；失败回退原坐标'),
    'utils.get_focused_element': ('A', 'S3', 'AT-SPI 的 FOCUSED 状态，已实现'),
    'utils.At': ('B', 'S2', '@ 弹层需逐字输入触发；本轮按授权只做 dry_run，未在群里真发'),
    'utils.At_all': ('B', 'S2', '同上'),
    'utils.get_new_message_num': ('B', 'S1', '无 FullDescription(30159)，只能逐项累加'),
    'utils.NativeChooseFolder': ('B', 'S2', '已实现：linux/dialogs.py 驱动系统选择文件夹/另存为对话框（多语言标题语义定位、名称框前缀插入保留默认文件名、确认后判对话框消失）；2026-12-03 真机验证（文件消息右键另存为 -> 存入指定目录且不改名）'),
    'utils.scan_for_new_messages': ('B', 'S1', '无 automation_id，靠名称正则'),
    'utils.parse_chat_history': ('B', 'S3', '同上'),
    'utils.parse_messages': ('B', 'S1', '无 class_name，按文本前缀推断类型'),
    'utils.traverse_chatHistoryList': ('B', 'S3', '已实现并真机验证（2026-12-03）：滚动采集（与 pull_messages 同内核）；返回 (文本, None, 类型)（历史项 kids=0 无发送者子控件）；媒体分区走缩略图网格（文件/图片分区实测 5 文件名/4 缩略图）'),
    'utils.traverse_chatList': ('B', 'S3', '无焦点元素接口，改列表枚举 + 滚动'),
    'utils.process_audios': ('B', 'S2', '依赖 sounddevice 播放音频以录制语音，无头环境不可行'),
}



#: S0 起已经可用的方法（其余一律 planned / infeasible）
IMPLEMENTED = frozenset({
    'Navigator.open_miniprogram_pane',
    'Navigator.capture_Login_QRCode',
    'Navigator.connect_weixin',
    'Navigator.find_friend_in_SessionList',
    'Navigator.open_add_friend_panel',
    'Navigator.open_chatSearch_window',
    'Navigator.open_chat_history',
    'Navigator.open_chatfiles',
    'Navigator.open_chatinfo',
    'Navigator.open_collections',
    'Navigator.open_contacts',
    'Navigator.open_contacts_manage',
    'Navigator.open_dialog_window',
    'Navigator.open_friend_moments',
    'Navigator.open_friend_profile',
    'Navigator.open_moments',
    'Navigator.open_my_profile',
    'Navigator.open_note',
    'Navigator.open_seperate_dialog_window',
    'Navigator.open_settings',
    'Navigator.open_weixin',
    'Navigator.search_friend',
    'Navigator.search_official_account',
    'Tools.activate_chatHistoryList',
    'Tools.activate_chatList',
    'Tools.activate_momentsList',
    'Tools.cancel_pin',
    'Tools.collapse_contact_manage',
    'Tools.collapse_contacts',
    'Tools.find_Popover',
    'Tools.get_current_wxid',
    'Tools.get_next_item',
    'Tools.get_search_result',
    'Tools.get_weixin_hwnd',
    'Tools.get_weixin_version',
    'Tools.is_group_chat',
    'Tools.is_my_bubble',
    'Tools.is_scrollable',
    'Tools.is_sns_at_bottom',
    'Tools.is_weixin_running',
    'Tools.language_detector',
    'Tools.match_duration',
    'Tools.move_window_to_center',
    'Tools.select_chatHistoryList',
    'Tools.select_chatList',
    'Tools.where_chatfiles_folder',
    'Tools.where_db_folder',
    'Tools.where_favoriteTemp_folder',
    'Tools.where_msg_folder',
    'Tools.where_userlib_folder',
    'Tools.where_video_folder',
    'Tools.where_weixin',
    'Tools.where_wxid_folder',
    'WeChatAuto.AutoReply.auto_reply_messages',
    'WeChatAuto.AutoReply.auto_reply_to_friend',
    'WeChatAuto.Collections.cardLink_to_url',
    'WeChatAuto.Collections.collect_offAcc_articles',
    'WeChatAuto.Collections.save_files',
    'WeChatAuto.Collections.save_notes',
    'WeChatAuto.Collections.take_notes',
    'WeChatAuto.Contacts.check_my_info',
    'WeChatAuto.Contacts.get_common_groups',
    'WeChatAuto.Contacts.get_friend_profile',
    'WeChatAuto.Contacts.get_friends_detail',
    'WeChatAuto.Contacts.get_friends_info',
    'WeChatAuto.Contacts.get_groupMembers_info',
    'WeChatAuto.Contacts.get_groups_info',
    'WeChatAuto.Contacts.get_offAcc_detail',
    'WeChatAuto.Contacts.get_offAcc_info',
    'WeChatAuto.Contacts.get_recent_groups',
    'WeChatAuto.Contacts.get_serAcc_detail',
    'WeChatAuto.Contacts.get_serAcc_info',
    'WeChatAuto.Contacts.get_tags',
    'WeChatAuto.Contacts.get_wecom_friends_detail',
    'WeChatAuto.Contacts.get_wecom_friends_info',
    'WeChatAuto.Files.export_recent_files',
    'WeChatAuto.Files.export_videos',
    'WeChatAuto.Files.export_wxfiles',
    'WeChatAuto.Files.save_chatfiles',
    'WeChatAuto.Files.send_files_to_friend',
    'WeChatAuto.Files.send_files_to_friends',
    'WeChatAuto.FriendSettings.block_friend',
    'WeChatAuto.FriendSettings.change_privacy',
    'WeChatAuto.FriendSettings.change_remark',
    'WeChatAuto.FriendSettings.clear_chat_history',
    'WeChatAuto.FriendSettings.delete_friend',
    'WeChatAuto.FriendSettings.get_common_groups',
    'WeChatAuto.FriendSettings.mute_notification',
    'WeChatAuto.FriendSettings.pin_chat',
    'WeChatAuto.FriendSettings.star_friend',
    'WeChatAuto.Messages.accept_group_invitation',
    'WeChatAuto.Messages.check_new_messages',
    'WeChatAuto.Messages.dump_chat_history',
    'WeChatAuto.Messages.dump_recent_sessions',
    'WeChatAuto.Messages.dump_sessions',
    'WeChatAuto.Messages.message_chain',
    'WeChatAuto.Messages.pull_messages',
    'WeChatAuto.Messages.reply_with_quote',
    'WeChatAuto.Messages.save_media',
    'WeChatAuto.Messages.search_chat_history',
    'WeChatAuto.Messages.send_audios_to_friend',
    'WeChatAuto.Messages.send_messages_to_friend',
    'WeChatAuto.Messages.send_messages_to_friends',
    'WeChatAuto.Moments.dump_friend_posts',
    'WeChatAuto.Moments.dump_recent_posts',
    'WeChatAuto.Moments.like_friend_posts',
    'WeChatAuto.Moments.like_posts',
    'WeChatAuto.Moments.post_moments',
    'WeChatAuto.Moments.post_notes',
    'WeChatAuto.Monitor.listen_on_chat',
    'WeChatAuto.Monitor.listen_on_newMessages',
    'WeChatAuto.Monitor.listen_on_sessionList',
    'WeChatAuto.Settings.Log_out',
    'WeChatAuto.Settings.auto_download_size',
    'WeChatAuto.Settings.change_fontsize',
    'WeChatAuto.Settings.change_language',
    'WeChatAuto.Settings.change_style',
    'WeChatAuto.Settings.notification_alert',
    'utils.At',
    'utils.At_all',
    'utils.ColorMatch.click_gray_ellipsis_button',
    'utils.ColorMatch.click_green_send_button',
    'utils.NativeChooseFolder',
    'utils.get_focused_element',
    'utils.get_new_message_num',
    'utils.parse_chat_history',
    'utils.parse_messages',
    'utils.process_audios',
    'utils.scan_for_new_messages',
    'utils.traverse_chatHistoryList',
    'utils.traverse_chatList',
})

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
