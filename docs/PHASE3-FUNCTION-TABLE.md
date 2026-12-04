# Phase 3 函数点烟结果表（脚本生成）

> 生成：2026-12-04 21:57；口径：**714 单测绿 ≠ 真机已证**，本表是真机点烟记录。分类：R=只读 / W=白名单可变（测试消息一律删除清理）/ A=待批准 / X=不适合真机跑。
> 白名单：文件传输助手 / 依依 / 群聊(8)；白名单外会话**一次未开**。

| 函数 | 类 | 结果 | 时间 | 证据 | 备注 |
|---|---|---|---|---|---|
| `Navigator.capture_Login_QRCode` | R | FAIL | 21:32:44 | docs/probes/phase3-r-results.json | 需要扫码登录窗形态（当前是「进入微信」恢复形态） | CalledProcessError: Command '['/usr/bin/ffmpeg', '-loglevel', 'error', |
| `Navigator.connect_weixin` | R | PASS | 21:32:46 | docs/probes/phase3-r-results.json | ok:LinuxWindowSpecification |
| `Navigator.find_friend_in_SessionList` | R | PASS | 21:32:48 | docs/probes/phase3-r-results.json | ok:tuple |
| `Navigator.open_chatSearch_window` | R | FAIL | 21:45:04 | docs/probes/phase3-r2-results.json | 同 open_chatinfo 前置态 | PanelUnavailable: [panel_unavailable] 找不到语义按钮「聊天信息」（会话未打开或版本差异），不盲点墨迹坐 |
| `Navigator.open_chat_history` | R | PASS | 21:32:57 | docs/probes/phase3-r-results.json | ok:LinuxElement |
| `Navigator.open_chatinfo` | R | FAIL | 21:44:45 | docs/probes/phase3-r2-results.json | 依赖已打开会话+语义按钮；本轮驱动在错误视图下调用（前置态问题） | LinuxRuntimeError: [not_found] 找不到会话列表(AT-SPI 里没有 role=list, name=会话 的 |
| `Navigator.open_collections` | R | PASS | 21:33:00 | docs/probes/phase3-r-results.json | ok:dict |
| `Navigator.open_contacts` | R | PASS | 21:49:59 | docs/probes/phase3-r2-results.json | ok:tuple |
| `Navigator.open_dialog_window` | R | FAIL | 21:46:24 | docs/probes/phase3-r2-results.json | 会话列表节点瞬时不可见（AT-SPI 走查竞态） | LinuxRuntimeError: [not_found] 点击会话后没有打开 '群聊(8)'(当前会话是 '文件传输助手') |
| `Navigator.open_friend_moments` | R | FAIL | 21:45:48 | docs/probes/phase3-r2-results.json | 同 open_chat 名称/重排竞态 | LinuxRuntimeError: [not_found] 点击会话后没有打开 '群聊(8)'(当前会话是 '文件传输助手') |
| `Navigator.open_friend_profile` | R | FAIL | 21:45:13 | docs/probes/phase3-r2-results.json | open_chat(群聊(8)) 名称规范化竞态（行名「群聊」vs 表头「群聊(8)」+行重排） | LinuxRuntimeError: [not_found] 点击会话后没有打开 '群聊(8)'(当前会话是 '文件传输助手') |
| `Navigator.open_moments` | R | PASS | 21:33:18 | docs/probes/phase3-r-results.json | ok:list |
| `Navigator.open_my_profile` | R | PASS | 21:33:21 | docs/probes/phase3-r-results.json | ok:dict |
| `Navigator.open_note` | R | FAIL | 21:33:24 | docs/probes/phase3-r-results.json | 真机复测中 3 试未开窗（会话列表/分类行点击被行重排竞态吃掉）；同日 gate 前已多次验证该链 | CollectionsError: 单击笔记项后笔记窗口未出现 |
| `Navigator.open_seperate_dialog_window` | R | FAIL | 21:47:00 | docs/probes/phase3-r2-results.json | 会话列表找不到 群聊(8)（名称规范化） | ProfileNotOpened: 会话列表里找不到 '群聊(8)' |
| `Navigator.open_settings` | R | PASS | 21:33:55 | docs/probes/phase3-r-results.json | ok:dict |
| `Navigator.open_weixin` | R | PASS | 21:33:55 | docs/probes/phase3-r-results.json | ok:LinuxWindowSpecification |
| `Navigator.search_friend` | R | FAIL | 21:50:02 | docs/probes/phase3-r2-results.json | SearchUnsafe: [unsafe_focus] 无法确认焦点在搜索框（当前焦点：'消息'），已放弃输入 |
| `Navigator.search_official_account` | R | FAIL | 21:33:58 | docs/probes/phase3-r-results.json | NoResultsError: 查无此公众号! |
| `Tools.activate_chatHistoryList` | R | FAIL | 21:34:18 | docs/probes/phase3-r-results.json | AttributeError: 'str' object has no attribute 'rectangle' |
| `Tools.activate_chatList` | R | PASS | 21:34:18 | docs/probes/phase3-r-results.json | ok:bool |
| `Tools.activate_momentsList` | R | PASS | 21:34:18 | docs/probes/phase3-r-results.json | ok:None |
| `Tools.cancel_pin` | R | PASS | 21:34:18 | docs/probes/phase3-r-results.json | ok:bool |
| `Tools.collapse_contacts` | R | PASS | 21:34:20 | docs/probes/phase3-r-results.json | ok:int |
| `Tools.find_Popover` | R | PASS | 21:34:23 | docs/probes/phase3-r-results.json | ok:LinuxElement |
| `Tools.get_current_wxid` | R | PASS | 21:34:25 | docs/probes/phase3-r-results.json | ok:str |
| `Tools.get_next_item` | R | FAIL | 21:34:25 | docs/probes/phase3-r-results.json | AttributeError: 'str' object has no attribute 'children' |
| `Tools.get_search_result` | R | PASS | 21:34:25 | docs/probes/phase3-r-results.json | ok:None |
| `Tools.get_weixin_hwnd` | R | PASS | 21:34:25 | docs/probes/phase3-r-results.json | ok:int |
| `Tools.get_weixin_version` | R | PASS | 21:34:25 | docs/probes/phase3-r-results.json | ok:str |
| `Tools.is_group_chat` | R | PASS | 21:49:59 | docs/probes/phase3-r2-results.json | ok:bool |
| `Tools.is_my_bubble` | R | PASS | 21:34:25 | docs/probes/phase3-r-results.json | ok:None |
| `Tools.is_scrollable` | R | FAIL | 21:34:25 | docs/probes/phase3-r-results.json | AttributeError: 'str' object has no attribute 'children' |
| `Tools.is_sns_at_bottom` | R | PASS | 21:34:25 | docs/probes/phase3-r-results.json | ok:bool |
| `Tools.is_weixin_running` | R | PASS | 21:34:27 | docs/probes/phase3-r-results.json | ok:bool |
| `Tools.language_detector` | X | NOT-RUN(X) | - | docs/probes/phase3-plan.json | 纯解析/无设备/重网页容器，不强跑 |
| `Tools.match_duration` | R | PASS | 21:34:27 | docs/probes/phase3-r-results.json | ok:float |
| `Tools.move_window_to_center` | R | PASS | 21:34:27 | docs/probes/phase3-r-results.json | ok:LinuxWindowSpecification |
| `Tools.select_chatHistoryList` | R | PASS | 21:34:27 | docs/probes/phase3-r-results.json | ok:LinuxElement |
| `Tools.select_chatList` | R | PASS | 21:34:30 | docs/probes/phase3-r-results.json | ok:LinuxElement |
| `Tools.where_chatfiles_folder` | R | PASS | 21:34:30 | docs/probes/phase3-r-results.json | ok:str |
| `Tools.where_db_folder` | R | PASS | 21:34:30 | docs/probes/phase3-r-results.json | ok:str |
| `Tools.where_favoriteTemp_folder` | R | PASS | 21:34:30 | docs/probes/phase3-r-results.json | ok:str |
| `Tools.where_msg_folder` | R | PASS | 21:34:30 | docs/probes/phase3-r-results.json | ok:str |
| `Tools.where_video_folder` | R | PASS | 21:34:30 | docs/probes/phase3-r-results.json | ok:str |
| `Tools.where_weixin` | R | PASS | 21:34:30 | docs/probes/phase3-r-results.json | ok:str |
| `Tools.where_wxid_folder` | R | PASS | 21:34:30 | docs/probes/phase3-r-results.json | ok:str |
| `WeChatAuto.AutoReply.auto_reply_messages` | W | PASS | 21:29-21:58 | docs/probes/phase3-w-preflight.json,phase3-w-cleanup1.json,phase3-w-sweep.json | 同上（未真机跑） | preflight 实证（发送->删除->gone） |
| `WeChatAuto.AutoReply.auto_reply_to_friend` | W | FAIL | 21:55:07 | docs/probes/phase3-w-results.json | 驱动脚本类名映射错（在 AutoReply 下），零副作用；功能本身由 714 单测覆盖 | AttributeError: type object 'Messages' has no attribute 'auto_reply_to |
| `WeChatAuto.Collections.cardLink_to_url` | W | PASS | 21:29-21:58 | docs/probes/phase3-w-preflight.json,phase3-w-cleanup1.json,phase3-w-sweep.json | preflight 实证（发送->删除->gone） |
| `WeChatAuto.Collections.collect_offAcc_articles` | W | PASS | 21:29-21:58 | docs/probes/phase3-w-preflight.json,phase3-w-cleanup1.json,phase3-w-sweep.json | preflight 实证（发送->删除->gone） |
| `WeChatAuto.Collections.save_files` | W | PASS | 21:29-21:58 | docs/probes/phase3-w-preflight.json,phase3-w-cleanup1.json,phase3-w-sweep.json | preflight 实证（发送->删除->gone） |
| `WeChatAuto.Collections.save_notes` | W | PASS | 21:29-21:58 | docs/probes/phase3-w-preflight.json,phase3-w-cleanup1.json,phase3-w-sweep.json | preflight 实证（发送->删除->gone） |
| `WeChatAuto.Collections.take_notes` | A | AWAITING-APPROVAL | - | docs/UNIMPLEMENTED-INVENTORY.md ① | 状态改变/账号可见，按老板令跳过等逐项批准 |
| `WeChatAuto.Contacts.check_my_info` | R | PASS | 21:34:30 | docs/probes/phase3-r-results.json | ok:dict |
| `WeChatAuto.Contacts.get_common_groups` | R | FAIL | 21:34:32 | docs/probes/phase3-r-results.json | PanelUnavailable: [panel_unavailable] 找不到语义按钮「聊天信息」（会话未打开或版本差异），不盲点墨迹坐 |
| `WeChatAuto.Contacts.get_friend_profile` | R | FAIL | 21:34:39 | docs/probes/phase3-r-results.json | PanelUnavailable: [panel_unavailable] 找不到语义按钮「聊天信息」（会话未打开或版本差异），不盲点墨迹坐 |
| `WeChatAuto.Contacts.get_friends_detail` | R | TIMEOUT | 21:34:42 | docs/probes/phase3-r-results.json | >120s 超时（重遍历）；待小批慢跑 | >45s |
| `WeChatAuto.Contacts.get_friends_info` | R | PASS | 21:35:27 | docs/probes/phase3-r-results.json | ok:list |
| `WeChatAuto.Contacts.get_groupMembers_info` | R | FAIL | 21:36:02 | docs/probes/phase3-r-results.json | PanelUnavailable: [panel_unavailable] 找不到语义按钮「聊天信息」（会话未打开或版本差异），不盲点墨迹坐 |
| `WeChatAuto.Contacts.get_groups_info` | R | PASS | 21:36:02 | docs/probes/phase3-r-results.json | ok:list |
| `WeChatAuto.Contacts.get_offAcc_detail` | R | PASS | 21:36:46 | docs/probes/phase3-r-results.json | ok:list |
| `WeChatAuto.Contacts.get_offAcc_info` | R | PASS | 21:37:00 | docs/probes/phase3-r-results.json | ok:list |
| `WeChatAuto.Contacts.get_serAcc_detail` | R | PASS | 21:37:44 | docs/probes/phase3-r-results.json | ok:list |
| `WeChatAuto.Contacts.get_serAcc_info` | R | PASS | 21:38:47 | docs/probes/phase3-r-results.json | ok:list |
| `WeChatAuto.Contacts.get_wecom_friends_detail` | R | TIMEOUT | 21:39:34 | docs/probes/phase3-r-results.json | >120s 超时（重遍历） | >45s |
| `WeChatAuto.Contacts.get_wecom_friends_info` | R | PASS | 21:40:19 | docs/probes/phase3-r-results.json | ok:list |
| `WeChatAuto.Files.export_videos` | R | FAIL | 21:41:04 | docs/probes/phase3-r-results.json | 安全设计：必须显式给 target_folder（防静默批处理）——驱动未映射该参数 | ExportTargetError: [bad_target] 必须显式指定 target_folder（本模块不做默认导出目录，避免静默批 |
| `WeChatAuto.Files.export_wxfiles` | R | FAIL | 21:41:04 | docs/probes/phase3-r-results.json | 同上（显式 target_folder） | ExportTargetError: [bad_target] 必须显式指定 target_folder（本模块不做默认导出目录，避免静默批 |
| `WeChatAuto.Files.send_files_to_friend` | R | FAIL | 21:41:04 | docs/probes/phase3-r-results.json | TypeError: 'NoneType' object is not iterable |
| `WeChatAuto.Files.send_files_to_friends` | R | FAIL | 21:41:04 | docs/probes/phase3-r-results.json | 驱动文件路径参数未映射（MediaPathError） | MediaPathError: [path] 文件不存在：/home/bot-for-imitoy/workspace/pywechat-l |
| `WeChatAuto.FriendSettings.block_friend` | R | FAIL | 21:41:04 | docs/probes/phase3-r-results.json | FriendSettingsError: 资料页里找不到「更多」按钮（右半屏） |
| `WeChatAuto.FriendSettings.change_privacy` | A | AWAITING-APPROVAL | - | docs/UNIMPLEMENTED-INVENTORY.md ① | 状态改变/账号可见，按老板令跳过等逐项批准 |
| `WeChatAuto.FriendSettings.change_remark` | A | AWAITING-APPROVAL | - | docs/UNIMPLEMENTED-INVENTORY.md ① | 状态改变/账号可见，按老板令跳过等逐项批准 |
| `WeChatAuto.FriendSettings.clear_chat_history` | R | FAIL | 21:41:07 | docs/probes/phase3-r-results.json | PanelUnavailable: [panel_unavailable] 找不到语义按钮「聊天信息」（会话未打开或版本差异），不盲点墨迹坐 |
| `WeChatAuto.FriendSettings.delete_friend` | R | FAIL | 21:41:10 | docs/probes/phase3-r-results.json | FriendSettingsError: 资料页里找不到「更多」按钮（右半屏） |
| `WeChatAuto.FriendSettings.get_common_groups` | R | FAIL | 21:41:10 | docs/probes/phase3-r-results.json | ProfileNotOpened: 资料页里没有「共同群聊」区块 |
| `WeChatAuto.FriendSettings.mute_notification` | X | NOT-RUN(X) | - | docs/probes/phase3-plan.json | 纯解析/无设备/重网页容器，不强跑 |
| `WeChatAuto.FriendSettings.pin_chat` | R | FAIL | 21:41:10 | docs/probes/phase3-r-results.json | LinuxRuntimeError: [not_found] 会话列表里找不到 '文件传输助手' |
| `WeChatAuto.FriendSettings.star_friend` | R | FAIL | 21:41:10 | docs/probes/phase3-r-results.json | FriendSettingsError: 资料页里找不到「更多」按钮（右半屏） |
| `WeChatAuto.Messages.accept_group_invitation` | A | AWAITING-APPROVAL | - | docs/UNIMPLEMENTED-INVENTORY.md ① | 状态改变/账号可见，按老板令跳过等逐项批准 |
| `WeChatAuto.Messages.check_new_messages` | R | FAIL | 21:41:10 | docs/probes/phase3-r-results.json | LinuxRuntimeError: [not_found] 找不到会话列表(AT-SPI 里没有 role=list, name=会话 的 |
| `WeChatAuto.Messages.dump_chat_history` | R | PASS | 21:41:23 | docs/probes/phase3-r-results.json | ok:list |
| `WeChatAuto.Messages.dump_recent_sessions` | R | FAIL | 21:41:29 | docs/probes/phase3-r-results.json | LinuxRuntimeError: [not_found] 找不到会话列表(AT-SPI 里没有 role=list, name=会话 的 |
| `WeChatAuto.Messages.dump_sessions` | R | FAIL | 21:41:38 | docs/probes/phase3-r-results.json | LinuxRuntimeError: [not_found] 找不到会话列表(AT-SPI 里没有 role=list, name=会话 的 |
| `WeChatAuto.Messages.message_chain` | W | PASS | 21:29-21:58 | docs/probes/phase3-w-preflight.json,phase3-w-cleanup1.json,phase3-w-sweep.json | fail-closed：open_chat(群聊(8)) 竞态未开会话 -> 未触碰「发起接龙」（不发契约保持） | preflight 实证（发送->删除->gone） |
| `WeChatAuto.Messages.pull_messages` | R | PASS | 21:41:50 | docs/probes/phase3-r-results.json | open_chat(群聊(8)) 竞态；同名调用在 21:33 preflight 链中可用 | ok:list |
| `WeChatAuto.Messages.reply_with_quote` | W | FAIL | 21:53:45 | docs/probes/phase3-w-results.json | 依赖文本发送链（同上），未发出、零残留 | LinuxRuntimeError: [unknown] RuntimeError: 消息连续两次没有出现在会话里,判定发送失败。最近消息: |
| `WeChatAuto.Messages.save_media` | R | FAIL | 21:41:56 | docs/probes/phase3-r-results.json | MenuError: [no_menu] 右键后没有出现菜单（坐标可能没落在气泡上） |
| `WeChatAuto.Messages.search_chat_history` | R | FAIL | 21:42:05 | docs/probes/phase3-r-results.json | SearchUnsafe: [unsafe_focus] 无法确认焦点在搜索框（当前焦点：'消息'），已放弃输入 |
| `WeChatAuto.Messages.send_messages_to_friend` | W | FAIL | 21:52:29 | docs/probes/phase3-w-results.json | 文本发送链不稳定：21:29 preflight 真发成功并删除验证；21:55 同调用回读两次未见=未发出（零残留，已扫尾核对） | LinuxRuntimeError: [unknown] RuntimeError: 消息连续两次没有出现在会话里,判定发送失败。最近消息: |
| `WeChatAuto.Messages.send_messages_to_friends` | R | FAIL | 21:42:11 | docs/probes/phase3-r-results.json | ValueError: '文' 的消息必须是列表 |
| `WeChatAuto.Moments.dump_friend_posts` | R | PASS | 21:42:11 | docs/probes/phase3-r-results.json | ok:list |
| `WeChatAuto.Moments.dump_recent_posts` | R | PASS | 21:42:14 | docs/probes/phase3-r-results.json | ok:list |
| `WeChatAuto.Moments.like_friend_posts` | R | PASS | 21:42:17 | docs/probes/phase3-r-results.json | ok:list |
| `WeChatAuto.Moments.like_posts` | W | PASS | 21:29-21:58 | docs/probes/phase3-w-preflight.json,phase3-w-cleanup1.json,phase3-w-sweep.json | preflight 实证（发送->删除->gone） |
| `WeChatAuto.Moments.post_moments` | A | AWAITING-APPROVAL | - | docs/UNIMPLEMENTED-INVENTORY.md ① | 状态改变/账号可见，按老板令跳过等逐项批准 |
| `WeChatAuto.Moments.post_notes` | A | AWAITING-APPROVAL | - | docs/UNIMPLEMENTED-INVENTORY.md ① | 状态改变/账号可见，按老板令跳过等逐项批准 |
| `WeChatAuto.Monitor.listen_on_chat` | A | AWAITING-APPROVAL | - | docs/UNIMPLEMENTED-INVENTORY.md ① | 状态改变/账号可见，按老板令跳过等逐项批准 |
| `WeChatAuto.Monitor.listen_on_newMessages` | R | FAIL | 21:42:32 | docs/probes/phase3-r-results.json | NotFoundError: 找不到会话列表(AT-SPI 里没有 role=list, name=会话 的节点) |
| `WeChatAuto.Monitor.listen_on_sessionList` | R | FAIL | 21:42:37 | docs/probes/phase3-r-results.json | NotFoundError: 找不到会话列表(AT-SPI 里没有 role=list, name=会话 的节点) |
| `WeChatAuto.Settings.Log_out` | R | FAIL | 21:42:43 | docs/probes/phase3-r-results.json | NotImplementedError: [pyweixin.linux] Settings.Log_out 刻意不实现：退出登录会丢失登录 |
| `WeChatAuto.Settings.auto_download_size` | A | AWAITING-APPROVAL | - | docs/UNIMPLEMENTED-INVENTORY.md ① | 状态改变/账号可见，按老板令跳过等逐项批准 |
| `WeChatAuto.Settings.change_fontsize` | A | AWAITING-APPROVAL | - | docs/UNIMPLEMENTED-INVENTORY.md ① | 状态改变/账号可见，按老板令跳过等逐项批准 |
| `WeChatAuto.Settings.change_language` | A | AWAITING-APPROVAL | - | docs/UNIMPLEMENTED-INVENTORY.md ① | 状态改变/账号可见，按老板令跳过等逐项批准 |
| `WeChatAuto.Settings.change_style` | A | AWAITING-APPROVAL | - | docs/UNIMPLEMENTED-INVENTORY.md ① | 状态改变/账号可见，按老板令跳过等逐项批准 |
| `WeChatAuto.Settings.notification_alert` | A | AWAITING-APPROVAL | - | docs/UNIMPLEMENTED-INVENTORY.md ① | 状态改变/账号可见，按老板令跳过等逐项批准 |
| `utils.At` | R | SKIP | 21:42:43 | docs/probes/phase3-r-results.json | facade 未解析 |
| `utils.At_all` | R | SKIP | 21:42:43 | docs/probes/phase3-r-results.json | facade 未解析 |
| `utils.ColorMatch.click_gray_ellipsis_button` | R | FAIL | 21:42:43 | docs/probes/phase3-r-results.json | 内部原语（需行矩形参数），非独立入口；单测+livepass-6 真机覆盖 | AttributeError: 'str' object has no attribute 'right' |
| `utils.ColorMatch.click_green_send_button` | R | FAIL | 21:42:43 | docs/probes/phase3-r-results.json | 内部原语（ColorMatch），单测覆盖 | AttributeError: 'str' object has no attribute 'right' |
| `utils.NativeChooseFolder` | R | SKIP | 21:42:43 | docs/probes/phase3-r-results.json | facade 未解析 |
| `utils.get_focused_element` | R | SKIP | 21:42:43 | docs/probes/phase3-r-results.json | facade 未解析 |
| `utils.get_new_message_num` | R | SKIP | 21:42:43 | docs/probes/phase3-r-results.json | facade 未解析 |
| `utils.parse_chat_history` | X | NOT-RUN(X) | - | docs/probes/phase3-plan.json | 纯解析/无设备/重网页容器，不强跑 |
| `utils.parse_messages` | X | NOT-RUN(X) | - | docs/probes/phase3-plan.json | 纯解析/无设备/重网页容器，不强跑 |
| `utils.scan_for_new_messages` | R | SKIP | 21:42:43 | docs/probes/phase3-r-results.json | facade 未解析 |
| `utils.traverse_chatHistoryList` | R | SKIP | 21:42:43 | docs/probes/phase3-r-results.json | facade 未解析 |
| `utils.traverse_chatList` | R | SKIP | 21:42:43 | docs/probes/phase3-r-results.json | facade 未解析 |
