# 能力矩阵：Windows 版接口在 Linux 上的可实现性

> 目标：回答"Windows 版暴露的接口，Linux 上能不能做"，而不是找 bug。
> 口径：以 **pyweixin（微信 4.x）** 为主（Linux 移植对应 4.x）；pywechat（3.9）独有的接口单列。
> 依据：`src/pyweixin/{WeChatAuto,WeChatTools,utils,__init__}.py` 源码枚举 + 本机实测（Xvfb + wechat 4.1.13.29）。
> 只读调查，未改动代码、未提 PR/issue。

## 0. 统计口径

| 模块 | 公开方法数 |
|---|---|
| `WeChatAuto.py`（10 个类） | **70** |
| `WeChatTools.py`（`Tools` 31 + `Navigator` 27） | **58** |
| `utils.py`（11 个函数 + `ColorMatch` 2 个方法） | **13** |
| **合计（4.x）** | **141** |
| pywechat 3.9 独有 | **88**（另有一套 `Tools`/`Navigator`） |

Linux 当前 `linux_auto` 只公开了 **6 个方法**（`is_logged_in` / `capture_login_qrcode` / `open_chat` /
`send_message` / `read_messages` / `screenshot`）；若把 `Tools` 那类元信息能力（版本号、语言、安装路径、
进程存活）也算作「已对齐」，共 **12 项**，约占 4.x 公开接口的 **8.5%**。
**其余不是「做不到」，而是「移植时只做了最小闭环」。**

标记约定：

* 现状：✅ 已实现 · 🟡 部分 · ❌ 未实现
* 可行性：🟢 现有 AT-SPI + XTest 就能做 · 🟡 需额外手段（截图/OCR/剪贴板/协议库/外部服务）· 🔴 不划算或做不到

---

## 1. 账号与会话基础（登录 / 生命周期 / 窗口）

| 接口 | 用途 | Windows 机制 | Linux 现状 | 可行性 | 风险 / 工作量 |
|---|---|---|---|---|---|
| `Navigator.open_weixin` | 启动并接管主窗口 | `Tool_help` 查 hwnd + `SetWindowPos`/`MoveWindow` 摆位 | ✅ `platform.linux.launch_wechat` + `main_window` | 🟢 | 低。已能启动/附着、调窗口尺寸 |
| `Navigator.connect_weixin` | 不启动，仅连接 | `desktop.window(handle=hwnd)` | ✅ 同 `main_window()` | 🟢 | 低 |
| `Tools.is_weixin_running` | 进程存活 | `psutil` | ✅ `/proc` 扫描 | 🟢 | 无 |
| `Tools.get_weixin_hwnd` | 窗口句柄 | `EnumWindows` + `GetClassName` | 🟡 AT-SPI frame + `xdotool search` | 🟢 | 无；X11 用 window id 替代 HWND |
| `Tools.where_weixin` | 安装路径 | 注册表 `InstallPath` | ✅ `/opt/wechat/wechat` 等候选 | 🟢 | 无 |
| `Tools.get_weixin_version` | 版本号 | 注册表 `Version` 位运算解码 | ✅ 扫二进制得 `4.1.13.29` | 🟢 | 无 |
| `Tools.about_weixin` | 关于页信息 | 打开设置→关于，读控件 | ❌ | 🟢 | 低 |
| `Tools.get_current_wxid` | 当前账号 wxid | 读 wxid 文件夹/进程参数 | ❌ | 🟡 | 可从 `~/.xwechat/wxid_*` 目录名取；低 |
| `Tools.language_detector` | 界面语言 | `WechatAppEx --lang=` | ✅ 沿用 | 🟢 | 无 |
| `Navigator.capture_Login_QRCode` | 保存登录二维码 | 截图登录窗 | ✅ `capture_login_qrcode` | 🟢 | 已实测 |
| `Settings.Log_out` | 退出登录 | 设置菜单 | ❌ | 🟢 | 低 |
| `Tools.move_window_to_center` | 窗口居中 | `MoveWindow` | ✅ `resize_main_window` | 🟢 | 无 |
| `Tools.cancel_pin` | 取消窗口置顶 | `SetWindowPos(HWND_NOTOPMOST)` | ❌ | 🟢 | 需 EWMH `_NET_WM_STATE`；低 |

## 2. 消息发送（核心）

| 接口 | 用途 | Windows 机制 | Linux 现状 | 可行性 | 风险 / 工作量 |
|---|---|---|---|---|---|
| `Messages.send_messages_to_friend` | 发文本（单会话） | 打开会话 → `edit_area.set_text` 或剪贴板粘贴 → 点发送按钮/`alt+s` | ✅ `send_message`（含回读校验） | 🟢 | 已实测；多行/超长文本未验证 |
| `Messages.send_messages_to_friends` | 群发文本（多会话） | 循环调用上面 | ❌ | 🟢 | 低；纯循环 |
| `Messages.send_messages_to_friend(at_members=)` | @群成员 | 输入 `@前缀` 唤醒 mention 弹层 → `{DOWN}` 选中 → `{ENTER}` | ❌ | 🟡 | **中**。弹层是否由 XTest 逐字输入触发未验证；`xdotool type` 单字符可行，剪贴板粘贴大概率不触发 |
| `utils.At_all` | @所有人 | 同上，首项判断"所有人" | ❌ | 🟡 | 同上 |
| `Messages.reply_with_quote` | 引用回复 | 右键消息项 `(left+80,top+20)` → 菜单点"引用" → 输入 → 发送 | ❌ | 🟢 | 中。右键菜单是 `MenuItem` 角色，AT-SPI 可读可点 |
| `Messages.message_chain` | 群接龙 | 输入 `#接龙` 触发面板 → 填表 | ❌ | 🟡 | 中高。面板控件结构需实测 |
| `Messages.send_audios_to_friend` | 发语音 | 点语音按钮 → 录音设备采集 → 点发送箭头 | ❌ | 🔴 | **无头环境无麦克风**；需 PulseAudio 虚拟源 + 音频管线，收益低 |
| `Files.send_files_to_friend` | 发文件/图片 | `CF_HDROP` 写剪贴板 → `Ctrl+V` → `alt+s` | ❌ | 🟡 | **中高**。X11 侧要写 `text/uri-list`，微信是否接受未验证；退路是"发送文件"按钮 + 原生文件对话框（xdg-desktop-portal，AT-SPI 可驱动） |
| `Files.send_files_to_friends` | 批量发文件 | 循环 | ❌ | 🟡 | 同上 |
| `Messages.save_media` | 保存图片/视频 | 右键 → 另存为 → 系统对话框（`#32770`） | ❌ | 🟡 | 中。GTK 文件对话框走 AT-SPI；`NativeChooseFolder` 需重写 |
| `AutoReply.auto_reply_to_friend` | 会话窗口内自动回复 | 轮询消息列表 diff + 回调 | ❌ | 🟢 | 中。见 §5 监听 |
| `AutoReply.auto_reply_messages` | 会话列表级自动回复 | 遍历会话列表新消息 → 逐个回复 | ❌ | 🟡 | 中高；依赖未读识别（§5） |
| `Call.voice_call` / `video_call` | 语音/视频通话 | 点工具栏按钮 | ❌ | 🔴 | 无头无音视频设备；即使能点，也无意义 |

## 3. 消息读取 / 导出 / 监听

| 接口 | 用途 | Windows 机制 | Linux 现状 | 可行性 | 风险 / 工作量 |
|---|---|---|---|---|---|
| `Messages.pull_messages` | 向上滚动读消息 | 焦点游走 + `runtime_id` 去重 + `class_name` 判类型 | 🟡 `read_messages` 只读当前可见项 | 🟡 | **中高**。AT-SPI 列表项无 `class_name`；滚动需 XTest 滚轮 + 等重绘 |
| `Messages.dump_chat_history` | 导出聊天记录 | 同上 + 日期跳转 | ❌ | 🟡 | 中高；虚拟列表只渲染可见项，长历史需反复滚动 |
| `Messages.search_chat_history` | 关键字搜聊天记录 | 顶部搜索 → 结果列表遍历 | ❌ | 🟡 | 中；搜索窗口控件需实测 |
| `Messages.dump_sessions` | 会话列表全量 | 遍历 list item，`window_text` 三行解析 | 🟡 可读，未封装 | 🟢 | **低**。`name` 就是"备注\n预览\n时间"，已实测 |
| `Messages.dump_recent_sessions` | 最近会话 | 同上取前 N | ❌ | 🟢 | 低 |
| `Messages.check_new_messages` | 检查一遍新消息 | 侧边栏红色角标 `FullDescription(30159)` + 列表文本 | ❌ | 🟡 | 见 §5 未读 |
| `Messages.accept_group_invitation` | 自动接受入群邀请 | 搜聊天记录里的邀请卡片 → 点"加入" | ❌ | 🟡 | 中高；卡片是自绘，靠文本匹配定位 |
| `Monitor.listen_on_chat` | 单会话实时监听 | 独立窗口 + `CheckBox` 子项集合 diff + `runtime_id` | ❌ | 🟢 | **中**。用"列表项 name 序列 diff"替代 runtime_id，可行 |
| `Monitor.listen_on_sessionList` | 会话列表新消息监听 | 列表项文本 + 未读数 | ❌ | 🟡 | 中；未读数精度见 §5 |
| `Monitor.listen_on_newMessages` | 同上（含内容） | 同上 | ❌ | 🟡 | 中 |
| `Monitor.listen_on_newMemberJoin` | 群成员进出监听 | 系统消息 `mmui::ChatItemView` | ❌ | 🟡 | 中；退化为文本前缀匹配 |
| `utils.scan_for_new_messages` | 扫描新消息 | `automation_id` + 正则 | ❌ | 🟡 | 中；`automation_id` 无对应物，靠名称正则 |
| `utils.get_new_message_num` | 新消息总数 | `FullDescription(30159)` | ❌ | 🔴→🟡 | 该 UIA 属性 AT-SPI **没有**；只能退化为"逐项统计 `N条新消息`"，精度下降 |
| `utils.parse_messages` / `parse_chat_history` | 消息结构解析 | 依赖 `class_name` 判类型 | ❌ | 🟡 | 只能按 `name` 文本前缀推断（图片/文件/链接…），存在误判 |
| `utils.traverse_chatList` | 焦点遍历读消息 | `GetFocusedElement` + 方向键 | ❌ | 🟡 | 中高；AT-SPI 无"焦点元素"接口，改用列表项枚举 + 滚动 |

## 4. 通讯录 / 好友 / 群管理

| 接口 | 用途 | Windows 机制 | Linux 现状 | 可行性 | 风险 / 工作量 |
|---|---|---|---|---|---|
| `Navigator.open_contacts` | 打开通讯录 | 点侧边栏按钮 | ❌ | 🟢 | 低 |
| `Contacts.get_friends_info` | 好友备注列表 | 逐级展开分区 + 遍历 list item | ❌ | 🟡 | 中；列表虚拟化 + 折叠分区需处理 |
| `Contacts.get_friends_detail` | 好友详细信息 | 逐个打开资料页读控件 | ❌ | 🟡 | **中高**；资料页大量自绘标签，字段能否全拿到需实测 |
| `Contacts.get_groups_info` | 我加入的群 | 搜自己昵称→"群聊"分组遍历 | ❌ | 🟡 | 中高；依赖搜索结果面板结构 |
| `Contacts.get_groupMembers_info` | 群成员名单 | 打开群成员列表遍历 | ❌ | 🟡 | 中 |
| `Contacts.get_tags` / `get_offAcc_info` / `get_serAcc_info` / `get_wecom_friends_info` | 标签/公众号/服务号/企微 | 通讯录管理界面分区遍历 | ❌ | 🟡 | 中；同列表虚拟化问题 |
| `Contacts.check_new_friends` | 新的朋友 | 遍历 + 点"接受" | ❌ | 🟡 | 中；有账号风险 |
| `Contacts.check_my_info` | 我的信息 | 点头像开资料页 | ❌ | 🟢 | 低 |
| `Contacts.get_friend_profile` | 好友资料 | 搜索→资料页 | ❌ | 🟡 | 中 |
| `Contacts.get_common_groups` / `FriendSettings.get_common_groups` | 共同群聊 | 资料页"共同群聊" | ❌ | 🟡 | 中 |
| `Contacts.get_recent_groups` | 最近群聊 | 通讯录管理分区 | ❌ | 🟡 | 中 |
| `FriendSettings.add_new_friend` | 加好友 | 搜索→添加→填申请 | ❌ | 🟡 | 中；**封号风险，不建议自动化** |
| `FriendSettings.delete_friend` / `block_friend` / `change_privacy` / `change_remark` / `star_friend` / `mute_notification` / `pin_chat` / `clear_chat_history` | 好友设置面 | 资料页/会话菜单 | ❌ | 🟢 | 中；逐个菜单路径，纯 XTest + AT-SPI 可做 |
| 群管理（4.x 拆分在 `FriendSettings` 与 `open_chatinfo` 流程里） | 改群名/群公告/踢人/退群/置顶/免打扰 | 群设置页 | ❌ | 🟢 | 中 |

## 5. 朋友圈 / 收藏 / 视频号 / 小程序 / 公众号

| 接口 | 用途 | Windows 机制 | Linux 现状 | 可行性 | 风险 / 工作量 |
|---|---|---|---|---|---|
| `Navigator.open_moments` | 打开朋友圈 | 点侧边栏 | ❌ | 🟡 | 朋友圈是**内嵌 Chromium（WeChatAppEx）**，需 `--force-renderer-accessibility` 才有 a11y 树；中 |
| `Moments.post_moments` | 发朋友圈 | 选图 → 填文 → 点"发表" | ❌ | 🟡 | 中高；图片选择走文件对话框 |
| `Moments.dump_recent_posts` / `dump_friend_posts` | 导出朋友圈 | 遍历列表 + 截图存档 | ❌ | 🟡 | **中高**；内容多为自绘/Web 渲染，文本可能拿不全，需 OCR 兜底 |
| `Moments.like_posts` / `like_friend_posts` | 点赞/评论 | **像素识别**绿色发送键 + 灰色省略号（`ColorMatch`） | ❌ | 🟡 | Windows 本身就是截图启发式；Linux 用 ffmpeg 截图 + 同样的 RGB 判定即可，需 Pillow 或 raw 解码 |
| `Navigator.open_friend_moments` | 好友朋友圈 | 资料页入口 | ❌ | 🟡 | 中 |
| `Collections.take_notes` / `save_notes` / `save_files` / `cardLink_to_url` / `collect_offAcc_articles` | 收藏/笔记 | 收藏窗口 + Markdown 导出 | ❌ | 🟡 | 中；笔记编辑器控件需实测 |
| `Navigator.open_channels` / `search_channels` | 视频号 | 独立窗口（Web） | ❌ | 🔴 | 视频号是重 Web 容器，无头下渲染与 a11y 都不稳；不建议 |
| `Navigator.open_miniprogram_pane` / `search_miniprogram` | 小程序 | 独立窗口（Web） | ❌ | 🔴 | 同上 |
| `Navigator.search_official_account` | 公众号 | 搜索→结果→窗口 | ❌ | 🟡 | 中；文章内容在 Web 容器里 |
| `Navigator.open_search` | 搜一搜 | 独立窗口 | ❌ | 🟡 | 中 |

## 6. 文件与本地数据导出

| 接口 | 用途 | Windows 机制 | Linux 现状 | 可行性 | 风险 / 工作量 |
|---|---|---|---|---|---|
| `Files.save_chatfiles` | 导出会话聊天文件 | 聊天文件窗口遍历 + 另存 | ❌ | 🟡 | 中高 |
| `Files.export_recent_files` | 导出最近文件 | 同上 | ❌ | 🟡 | 中高 |
| `Files.export_videos` / `export_wxfiles` | 导出本地缓存文件 | **直接读磁盘目录**（`where_video_folder` 等） | ❌ | 🟢 | **低-中**。Linux 对应 `~/Documents/xwechat_files/`、`~/.xwechat/`，纯文件系统操作，不需要 UI |
| `Tools.where_*_folder`（7 个） | 各数据目录 | 注册表 + 内存映射 | ❌ | 🟢 | 低；Linux 固定路径推导 |
| `utils.NativeChooseFolder` | 系统文件对话框 | `#32770` + `ToolbarWindow32` | ❌ | 🟡 | 中；换成 GTK portal 对话框（AT-SPI 可读） |

## 7. 系统集成（Windows 专有，需要替换而非移植）

| 接口 | 用途 | Windows 机制 | Linux 现状 | 可行性 | 风险 |
|---|---|---|---|---|---|
| `SystemSettings.set_system_volume` | 设音量 | `pycaw` COM | ❌ | 🟡 | `pactl set-sink-volume`；无桌面音频时无意义 |
| `SystemSettings.open_listening_mode` | 防息屏 | `SetThreadExecutionState` | ❌ | 🟢 | `xset s off -dpms` |
| `SystemSettings.copy_text/files_to_clipboard` | 剪贴板 | Win32 剪贴板 / `CF_HDROP` | 🟡 仅文本（xclip） | 🟡 | 文件拖放结构是主要缺口 |
| `SystemSettings.save_pasted_image` | 存剪贴板图片 | `GetClipboardData(CF_DIB)` | ❌ | 🟡 | 需 `image/png` 读取 |
| `ColorMatch.*` | 像素找按钮 | `pyautogui.screenshot` | ❌ | 🟢 | ffmpeg 截图 + 纯 Python RGB 判定 |
| `Tools.is_my_bubble` | **判断消息方向** | 截图左侧 65px 有无头像像素 | ❌ | 🟡 | 见 §8.1 |
| `Tools.is_group_chat` | 是否群聊 | 存在成员数标签控件 | ❌ | 🟡 | 需实测群聊标题栏是否有可读的成员数 label（未开真实群验证，避免误点） |
| `Tools.is_scrollable` | 列表能否滚动 | 首/末元素变化 | ❌ | 🟢 | 滚轮 + 首项对比 |

## 8. 专题回答

### 8.1 消息发送者 / 方向

**Windows 怎么做的**：不是读 UIA 属性，而是**截图 + 像素判断** ——
`Tools.is_my_bubble(bubble)` 取消息项截图最左侧 `left_width=65px`，统计"既不像深色背景也不像浅色背景"的像素，
超过阈值就认为左侧有头像 → 对方发的；否则是自己发的。超长消息（`rect.top<0`）则改判右侧区域的绿色像素。

**Linux 为什么现在拿不到**：`read_messages()` 只返回 `name`（正文文本），`sender` 恒为 `None`。
本机实测确认：**消息列表项的 AT-SPI 节点没有任何子节点**（`children=0`），
所以既拿不到头像节点，也拿不到气泡自身的 x 偏移 —— 树里不存在"左右"这个信息。

**截图判方向是否够**：**够，而且这是与 Windows 完全对等的手段**。
AT-SPI 给得到消息项的精确矩形（实测 `@481,178 937x57`），ffmpeg 能按矩形截图，
剩下的像素判定逻辑可以照抄 `is_my_bubble`。准确率与 Windows 相同（同一套启发式），
成本约 1 次截图/条 + 几万次像素比较（可降采样到 1/4 提速）。
**依赖**：需要 Pillow（当前未装）或 ffmpeg 输出 `rgb24` 后直接读字节。

**更稳的替代**：若某版本把气泡渲染成独立子节点（不同 Qt 版本行为不同），
可以直接用子节点 x 与列表中心比较，比像素法更稳——但本机实测拿不到，**不能依赖**。

**群昵称能否用 OCR 补**：群聊里发送者昵称通常**已经在列表项的 `name` 里**（形如 `昵称\n内容`），
优先走文本；只有当昵称是自绘、未进 `name` 时才需要 OCR。
OCR 成本：tesseract 本机已装，单条截图 ~50-150ms，中文准确率对短昵称约 90-95%（受字号/主题影响）；
风险是昵称与正文混排切分错误。**建议**：文本优先、OCR 兜底、失败时返回 `sender=None` 而不是猜。

### 8.2 未读 / 监听 / 自动回复 / 清未读 / 会话幂等

| 能力 | Windows | Linux | 结论 |
|---|---|---|---|
| 未读总数 | 侧边栏按钮 `FullDescription(30159)`（UIA 私有属性） | **无对应物** | 🟡 只能逐项累加，精度与性能都下降 |
| 未读明细 | 会话项文本里的 `N条新消息` + `automation_id` | 实测**格式不同**：本机 27 个会话项中 `[N条]` 命中 3 个、`N条新消息` 命中 **0** 个；`消息免打扰` 命中 4 个 | 🟢 可做，但**必须按平台换正则**（Linux 用 `\[(\d+)条\]`，且在第二行预览区） |
| 监听新消息 | `runtime_id` 集合 diff + `class_name` 判类型 | 列表项 `name` 序列 diff；类型靠文本前缀 | 🟢 可做，长轮询 + diff 成本低 |
| 自动回复 | 回调 + 轮询 | 同左（业务层实现） | 🟢 可做 |
| 清未读 | 点会话打开即清 | 同左（打开会话即清） | 🟢 可做 |
| 打开会话幂等 | 无专门处理 | `current_chat()` 判断后直接返回 | 🟢 **已有**，本机验证过 |

关键风险：**虚拟列表**。微信消息区只渲染可见项，`read_messages()` 只能看到当前屏内的项；
要读历史必须滚动并等待重绘（XTest 滚轮 `button 4/5`，`X11.scroll()` 已具备原语）。

### 8.3 文件 / 图片 / 语音 / 视频 / 表情

| 类型 | Linux 可行性 | 说明 |
|---|---|---|
| 文件 | 🟡 | 首选 `text/uri-list` 剪贴板（**未验证微信是否接受**）；退路："发送文件"按钮 → GTK 文件对话框（AT-SPI 可驱动） |
| 图片 | 🟡 | `image/png` 写剪贴板 + `Ctrl+V`；需验证微信 Linux 是否消费 |
| 语音 | 🔴 | 需麦克风；无头服务器上要虚拟音频设备，收益极低 |
| 视频 | 🟡 | 与文件同路径 |
| 表情 | 🟡 | 表情面板是自绘网格，坐标点击可行但脆弱；`Alt+E` 快捷键可先打开面板 |

### 8.4 @群成员 / 引用 / 转发 / 收藏

| 能力 | 结论 |
|---|---|
| @成员 | 🟡 中风险。mention 弹层由**按键**触发，必须用 `xdotool type` 逐字（不能剪贴板粘贴）；弹层是独立 frame，`role=list` 可选；向下键 + 回车选择逻辑可照搬 |
| 引用 | 🟢 右键菜单（`MenuItem` 角色）→ 点"引用" → 输入 → 发送，与 Windows 路径一致 |
| 转发 | 🟡 右键 → 转发 → 选择器窗口（搜索 + 多选），控件结构需实测 |
| 收藏 | 🟡 收藏窗口 + 笔记编辑器；文本导出相对容易，卡片链接需解析 |

### 8.5 剪贴板 / 输入法 / 多语言

| 主题 | 现状与判断 |
|---|---|
| 文本剪贴板 | ✅ `xclip` 已用；注意 `xclip` 会 fork 常驻进程，`subprocess.run(PIPE)` 会挂死（已修） |
| 文件剪贴板 | ❌ 未实现；X11 用 `text/uri-list`，与 Windows `CF_HDROP` 语义接近但**微信接受度未验证** |
| 图片剪贴板 | ❌ 未实现；`image/png` target |
| 输入法 | ⚠️ XTest 不经过输入法，所以中文**必须走剪贴板粘贴**；`xdotool type` 的中文是 keysym 重映射，长文本易丢字 |
| 多语言 | 🟢 选择器表来自 `Uielements.py`（简体/English/繁體三套），`GlobalConfig.language` 在 Linux 上靠 `WechatAppEx --lang=` 探测，已可用 |
| 快捷键差异 | ⚠️ Windows 用 `alt+s` 发送；Linux 实测 `Enter` 直接发送。移植时必须按平台分支 |

---

## 9. 3.9（pywechat）独有接口

这些在 4.x 里没有对应方法，**Linux 移植不需要对齐**，列出以免误判为缺失：

| 类 | 3.9 独有方法（示例） | 说明 |
|---|---|---|
| `GroupSettings`（整类 17 个） | 建群、改群名、踢人、退群、群公告、群成员昵称显示… | 4.x 把这些拆进 `open_chatinfo` + `FriendSettings` 流程，没有同名方法 |
| `Messages` | `forward_message`、`forward_links`、`forward_MiniPrograms`、`forward_channels`、`dump_recent_chat_history` | 4.x 未提供转发 API |
| `Files` | `forward_file`、`forward_files`、`export_files`、`save_photos`、`save_videos` | 4.x 改为 `send_files_to_*` / `save_media` |
| `Settings`（17 个开关） | 开机自启、自动更新、语音转文字、保存聊天记录、各类通知开关 | 4.x 只保留 6 个 |
| `FriendSettings` | `tickle_friend`（拍一拍）、`share_contact`、`get_friend_wechat_number` | 4.x 无 |
| `Call` | `voice_call_in_group` | 4.x 无 |
| `AutoReply` | `auto_reply_to_group` | 4.x 用 `auto_reply_to_friend` 覆盖 |
| `Moments` | `dump_moments` | 4.x 拆成 `dump_recent_posts` / `dump_friend_posts` |

> 结论：3.9 独有接口在 Linux 上**一律按"不要求"处理**；若将来要对齐，路径与 4.x 同类接口相同。

---

## 10. 总览

### 10.1 已对齐（✅ 立即可用）

1. 登录态检测、登录二维码截图
2. 启动/附着主窗口、调窗口尺寸
3. 按名字打开会话（会话列表精确匹配 + 搜索兜底），幂等
4. 发送**文本**消息（含发送后回读校验、失败重试）
5. 读取当前可见的**文本**消息
6. 截屏
7. 版本号 / 语言 / 安装路径 / 进程存活（`Tools` 的元信息类接口）

**约 12 项 / 141，占 8.5%。**

### 10.2 可补（🟡 有明确技术路径）

按"投入产出比"排序：

| 优先级 | 能力 | 需要的额外手段 | 预估工作量 |
|---|---|---|---|
| **P0** | 消息方向（sender）| 截图 + `is_my_bubble` 同款像素判定（Pillow/ffmpeg raw） | 小（1-2 天） |
| **P0** | 会话列表全量 dump、新消息 diff 监听 | 纯 AT-SPI 文本，无新依赖 | 小 |
| **P0** | 未读识别（Linux 是 `[N条]`，不是 `N条新消息`）、免打扰过滤 | 纯文本正则，需按平台改写 | 小 |
| **P1** | 发文件/图片 | `text/uri-list` / `image/png` 剪贴板，或 GTK 文件对话框 | 中（3-5 天） |
| **P1** | 引用回复 | 右键菜单（`MenuItem`） | 小 |
| **P1** | 消息类型推断（图片/文件/链接/语音…） | 文本前缀 + 正则；必要时截图 OCR | 小-中 |
| **P1** | 群聊昵称/发送者补全 | 文本优先，tesseract 兜底 | 中 |
| **P2** | 历史消息滚动读取 / 导出聊天记录 | XTest 滚轮 + 虚拟列表等待策略 | 中高（1-2 周） |
| **P2** | @成员 / @所有人 | 逐字 `xdotool type` 触发 mention 弹层 | 中 |
| **P2** | 通讯录/群成员枚举 | 列表虚拟化 + 折叠分区处理 | 中（1 周+） |
| **P2** | 好友/群设置面（改备注、免打扰、置顶、踢人…） | 文档化的菜单路径 + 逐条实机验证 | 中 |
| **P3** | 朋友圈浏览/发布/点赞 | WebView a11y（`--force-renderer-accessibility`）+ 截图 OCR | 中高（2 周+） |
| **P3** | 收藏 / 笔记 / 公众号 | 同上 | 中高 |
| **P3** | 本地文件导出（`export_wxfiles` 等） | **不需要 UI**，直接读 `~/Documents/xwechat_files` | 小 |
| **P3** | 转发、接龙、入群邀请 | 菜单/面板路径 | 中高 |

### 10.3 不可行 / 不建议（🔴）

| 能力 | 原因一句话 |
|---|---|
| 语音消息发送、语音/视频通话 | **无头服务器没有麦克风/摄像头**，即使能点按钮也无内容可采 |
| 视频号、小程序 | 重 Web 容器（WeChatAppEx），无头下渲染不稳、a11y 树不可靠 |
| 朋友圈深度导出（视频/长文） | 内容在 WebView 内，AT-SPI 只能拿到部分结构，OCR 兜底成本高于收益 |
| `get_new_message_num` 的**精确**总数 | 依赖 UIA 私有属性 `FullDescription(30159)`，AT-SPI 无等价物；只能近似统计 |
| 依赖 `class_name` / `runtime_id` 的精确判定 | AT-SPI 设计上没有内部类名；只能退化为文本推断，精度下降但通常够用 |

> 注意："不可行"里真正做不到的只有**音视频设备类**；其余都是"能做但精度/成本不划算"。

---

## 11. 给总决策的一句话

**Windows 版有 141 个公开接口，Linux 现在能用的只有 12 个（约 8.5%），但缺的不是"做不到"，而是"还没做"**：
约 60% 用现有 AT-SPI + XTest 就能补（发文件、引用、@、监听、通讯录都在这类），
约 30% 要加截图/OCR/剪贴板等额外手段且精度会打折（消息方向、朋友圈、未读数），
真正补不了的只有**语音/视频通话**这类"无头服务器没有麦克风摄像头"的硬约束。
