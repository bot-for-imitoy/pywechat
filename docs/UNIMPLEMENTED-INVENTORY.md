# 未实现清单（registry 脚本生成，非手抄）

> 生成时间：2026-12-05 11:27；数据源：docs/api-surface.json（registry）。
> 名词一句话：**AT-SPI** = Linux 的无障碍接口，自动化靠它读界面上的控件和文字；**WeChatAppEx** = 微信内嵌的网页内核，公众号/小程序/视频号这类网页内容都在它里面渲染。

## 总账（诚实口径）

- 基线：117 已实现 / **16 计划中 + 8 不可行 = 24 项未实现**。
- 本轮测试期间 **2 项落地**（`Navigator.search_official_account`、`Collections.collect_offAcc_articles`，见 registry 各自注记）→ **当前剩 22 项**（14 计划中 + 8 不可行）。
- 另有 1 项**已实现但被政策闸门**（`Tools.Log_out`）：不属于"未实现"，但按老板要求列进 ① 一起等逐项批准。

## 本轮落地的 2 项（原 24 之中）

| 函数 | 现状 | 一句话 | Windows 版本如何实现 |
|---|---|---|---|
| `Navigator.search_official_account` | implemented | （注解缺失）…（已真机跑通，细节见 registry 注记） | 搜索窗是 UIA Chrome 窗体：点「公众号」tab->Edit 输入->pyautogui 回车->结果按钮 click_input（WeChatTools.py:1592）；**Windows-only 前置**：搜索窗全局可搜未关注号 |
| `WeChatAuto.Collections.collect_offAcc_articles` | implemented | （注解缺失）…（已真机跑通，细节见 registry 注记） | **UIA 读 WebView DOM**：get_article_cards(doc) 直接解析公众号网页卡片（WeChatAuto.py:724）；**Windows-only 前置**：UIA 能暴露网页 DOM，Linux AT-SPI 读不到 -> 这正是 Linux 侧 0 链接的根因 |

## ① 需要老板逐项批准的 3 项（本轮跳过，只列清单）

| 函数 | 它做什么 | 为什么没做 | 需要什么才能做 | 要老板批准？ | Windows 版本如何实现 |
|---|---|---|---|---|---|
| `WeChatAuto.FriendSettings.add_new_friend` | 该方法用来添加新朋友,不建议频繁使用,会封号! | 加好友=账号可见动作，频繁会封号（Windows 注释原话） | 老板逐项批准 + 限频方案（建议一次≤1人） | **是** | UIA 点「添加朋友」搜索框输入微信号->「添加到通讯录」（WeChatTools）；**Windows 原注**：不建议频繁使用、会封号 |
| `WeChatAuto.Contacts.check_new_friends` | 该方法用来检查一遍通讯录中新的朋友的信息,可以通过验证被动添加好友 | 「通过验证」=真的接受陌生人好友申请（账号状态改变） | 老板逐项批准 + 指定要通过谁 | **是** | UIA 进「新的朋友」列表->逐条点「接受」（WeChatTools）；前置：有真人申请待处理 |
| `Tools.Log_out` | 登出登录（已实现但政策闸门） | 登出=清空登录态，之后要重新扫码（无人值守矛盾） | 老板逐项批准 + 之后扫码配合 | **是** | UIA 点头像菜单「退出登录」+确认框（WeChatTools）；前置：登出后需重新扫码 |

## ② 入口卡死（按钮缺失/吞点击，等客户端）

| 函数 | 它做什么 | 为什么没做 | 需要什么才能做 | 要老板批准？ | Windows 版本如何实现 |
|---|---|---|---|---|---|
| `Navigator.open_add_friend_panel` | 该方法用于打开添加好友窗口 | 入口卡死：搜索框旁「快捷操作」按钮 hover/单击/双击都没反应（和「更多」菜单同族的吞点击图标） | 客户端该入口恢复可点，或找到替代入口 | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatTools.py:1568 `open_add_friend_panel`） |
| `Navigator.open_chatfiles` | 该方法用来打开微信聊天文件。 | 入口不存在：4.13.13.29 的聊天头部/聊天信息面板都没有「聊天文件」按钮 | 客户端更新后按钮回归，再复验 | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+Win32 消息（WeChatTools.py:1259 `open_chatfiles`） |
| `Navigator.open_contacts_manage` | 该方法用于打开微信通讯录管理界面 | 入口未开放：通讯录管理窗口打不开（DEVIATIONS 6.15 取证） | 该入口开放后即可实现（读取类） | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+Win32 消息（WeChatTools.py:1237 `open_contacts_manage`） |
| `Tools.collapse_contact_manage` | 用来逐级收起通讯录管理界面中每个分区:包括"朋友权限","标签","最近群聊 | 代码就绪，但同样被通讯录管理入口挡住，没法真机验证 | 同上（入口开放） | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatTools.py:583 `collapse_contact_manage`） |
| `WeChatAuto.Contacts.get_recent_groups` | 该方法用来获取最近群聊信息(包括群聊名称与群聊人数) | 依赖通讯录管理窗口的「最近群聊」分区，入口未开放 | 同上（入口开放） | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatAuto.py:1682 `get_recent_groups`） |
| `WeChatAuto.Contacts.get_tags` | 该方法用来获取所有标签(包括标签名称与该标签下的人数) | 依赖通讯录管理窗口的「标签」分区，入口未开放 | 同上（入口开放） | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatAuto.py:1731 `get_tags`） |
| `WeChatAuto.Files.export_recent_files` | 该方法用来导出最近打开使用的文件,过期未下载的无法导出 | 同 save_chatfiles：依赖聊天文件/最近文件窗口，入口缺失 | 同上 | **否** | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:2607 `export_recent_files`） |
| `WeChatAuto.Files.save_chatfiles` | 该方法用来导出与某个好友的聊天文件,过期未下载的无法导出 | 依赖「聊天文件」窗口（和 open_chatfiles 同一个缺失入口） | open_chatfiles 可用后再做 | **否** | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:2494 `save_chatfiles`） |

## ③ 依赖/证据面受阻

| 函数 | 它做什么 | 为什么没做 | 需要什么才能做 | 要老板批准？ | Windows 版本如何实现 |
|---|---|---|---|---|---|
| `Navigator.open_search` | 该方法用于打开微信搜一搜 | 「搜一搜」是独立网页窗（WeChatAppEx），且顶部搜索框对合成输入不出结果 | 网页内容可读面（见 collect_offAcc 注） | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+双击（WeChatTools.py:1145 `open_search`） |

## ④ 没有可靠信号可判

| 函数 | 它做什么 | 为什么没做 | 需要什么才能做 | 要老板批准？ | Windows 版本如何实现 |
|---|---|---|---|---|---|
| `WeChatAuto.Monitor.listen_on_newMemberJoin` | 该方法用来在指定时间内监听群聊内的出入群消息 | 没有可靠信号：Linux 消息行没有 class_name，分不出「系统消息」（入群/退群提示）和普通消息 | 客户端消息行暴露类型标记，或 OCR/文本规则的可靠判据 | **否** | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:4394 `listen_on_newMemberJoin`） |

## ⑤ 没有平台对应物

| 函数 | 它做什么 | 为什么没做 | 需要什么才能做 | 要老板批准？ | Windows 版本如何实现 |
|---|---|---|---|---|---|
| `Tools.where_userlib_folder` | 通过weixin.exe的命令行参数获取微信userlib路径 | 没有平台对应：Windows 靠读进程命令行里的 --user-lib-dir 参数，Linux 的微信进程根本没有这个参数 | 无（Linux 有别的等价路径，如 wxid 目录，已由 paths 模块覆盖） | **否** | 读微信**进程 cmdline 的 --user-lib-dir 参数**（WeChatTools）；**Windows-only 前置**：Windows 客户端暴露该参数，Linux 二进制没有 -> 此法在 Linux 永远为空 |

## ⑥ 小活未排期

| 函数 | 它做什么 | 为什么没做 | 需要什么才能做 | 要老板批准？ | Windows 版本如何实现 |
|---|---|---|---|---|---|
| `Tools.about_weixin` | 获取关于微信的一些基本信息 | 小活没排期：要把「关于微信」页面的信息解析出来（版本号等） | 一次小改造+真机复验 | **否** | pywinauto UIA/Win32 控件树操作（WeChatTools.py:122 `about_weixin`） |

## ⑦ 环境不可行（无头/无设备/重网页容器）

| 函数 | 它做什么 | 为什么没做 | 需要什么才能做 | 要老板批准？ | Windows 版本如何实现 |
|---|---|---|---|---|---|
| `Navigator.open_channels` | 该方法用于打开微信视频号 | 视频号是重网页容器（WeChatAppEx），无头环境里渲染和无障碍树都不可靠 | 真机桌面环境 + 网页内容可读面 | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+双击（WeChatTools.py:1118 `open_channels`） |
| `Navigator.open_miniprogram_pane` | 该方法用来打开小程序面板 | 小程序面板是重网页容器，无头下渲染/控件树不可靠（点击还会误触小程序，见 livepass-6 事故） | 真机桌面环境 + 网页内容可读面 | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+双击（WeChatTools.py:1172 `open_miniprogram_pane`） |
| `Navigator.search_channels` | 该方法用于打开视频号并搜索指定内容 | 同视频号：重网页容器 + 搜索交互在无头下不可靠 | 同上 | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+剪贴板中转+pyautogui 键鼠注入（WeChatTools.py:1628 `search_channels`） |
| `Navigator.search_miniprogram` | 该方法用于搜索并打开指定小程序 | 同小程序面板：重网页容器 | 同上 | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:1662 `search_miniprogram`） |
| `WeChatAuto.Call.video_call` | 该方法用来给好友拨打视频电话 | 视频通话需要摄像头+音视频设备，无头环境没有 | 带音视频设备的真机环境 | **否（但通话=账号可见，届时仍要批准）** | UIA 点资料页「视频通话」->系统音视频设备（WeChatAuto.Call）；前置：摄像头+麦克风+对方接听 |
| `WeChatAuto.Call.voice_call` | 该方法用来给好友拨打语音电话 | 语音通话需要麦克风/扬声器设备 | 同上 | **否（同上）** | UIA 点资料页「语音通话」（WeChatAuto.Call）；前置：麦克风/扬声器+对方接听 |
| `WeChatAuto.Messages.send_audios_to_friend` | 该方法用于给单个好友或群聊发送语音 | 发语音=生成音轨+设备链，无头环境做不了 | 音频链工具 + 真机 | **否** | 语音文件作为附件走发送链（WeChatAuto.py）；前置：现成音频文件（Windows 也依赖音频源） |
| `utils.process_audios` | Args: | 音频处理链在无头环境没有输入源/设备 | 音频环境或离线音频样本 | **否** | utils.py 音频文件批处理（转码/切分类工具）；前置：本地音频文件 |

---

# 整合视图：一切「没做成/没跑成」的东西（老板 2026-12-05 追问补充）

> 生成：2026-12-05 11:27（脚本合并 registry + docs/probes/phase3-*-results.json）。
> 这一章把"没做完"的**所有类别**都列全：不只是 registry 的未实现项，还有真机点烟里没过的、等批准没跑的、不适合真机跑的。

## 计数总览

| 类别 | 数量 | 说明 |
|---|---|---|
| (a) registry 未实现（剩） | 22 | 原 24 减去本轮落地 2 项（见上文章节①-⑦） |
| (b) A 类等批准 | 12 | 其中 2 个在老板单项授权下有限跑过（take_notes=gate1 建/删一条测试笔记；change_language=gate2 半程+已知缺陷），其余 10 个一次没跑 |
| (c) X 类不适合真机跑 | 4 | 不强跑，写明原因 |
| (d) R/W 类真机没过（跨轮去重 61 条） | 61 | D1 驱动参数 12 / D1b 驱动映射未解析 17 / D2 前置态 23 / D3 守卫拒做 3（按设计）/ D4 发送链不稳 3 / D5 fail-closed 1 / D6 复跑已了结 2 |
| (e) 119 行表里非 PASS 的其余 | 已全部归入 (b)(c)(d) | 见文末对账 |

## (b) A 类：等老板逐项批准（12 个）

这 12 个都是**会改变账号状态或对外可见**的动作。老板的授权是逐项的（"加好友/验新友/登出"三项她单独点名过），未点名的一律没跑。

| 函数 | 做什么（白话） | 为什么必须批准 | 本轮状态 |
|---|---|---|---|
| `WeChatAuto.Collections.take_notes` | 该方法用来新建一个微信笔记 | 写笔记=在老板笔记里留新条目 | gate1 授权下跑过：建 `livepass-测试-可删除` -> 删除 -> gone；W8 又跑一次同样零留存 | UIA：收藏入口->笔记窗 set_text 正文、剪贴板 Ctrl+V 贴文件、Ctrl+S 保存（WeChatAuto.py:473） |
| `WeChatAuto.FriendSettings.change_privacy` | 该方法用来设置好友权限 | 状态改变/对外可见 | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:1990 `change_privacy`） |
| `WeChatAuto.FriendSettings.change_remark` | 该方法用来修改好友备注,描述,电话号码等内容 | 状态改变/对外可见 | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:2148 `change_remark`） |
| `WeChatAuto.Messages.accept_group_invitation` | 该方法用来从聊天记录链接中查找入群邀请并加入 | 接受入群邀请=真的进群 | **未跑**（等批准） | UIA 扫消息流找邀请卡->点「接受/加入」（WeChatAuto.py:4176，double_click）；前置：有未处理邀请 |
| `WeChatAuto.Moments.post_moments` | 该方法用来发布朋友圈 | 发朋友圈——所有好友可见 | **未跑**（等批准） | UIA 发表按钮右键->相册->文件对话框装媒体->set_text 文本->绿色发表键（WeChatAuto.py:2774） |
| `WeChatAuto.Moments.post_notes` | 该方法用来新建笔记然后将笔记发布到朋友圈 | 把笔记分享到朋友圈 | **未跑**（等批准） | 笔记窗「分享到朋友圈」链（WeChatAuto.py） |
| `WeChatAuto.Monitor.listen_on_chat` | 该方法用来在指定时间内监听会话窗口内的新消息(可以配合多线程使用,一次监听多个会话内的消 | 长监听会话（本身只读，但会挂住会话数小时，可能干扰正常使用） | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:4268 `listen_on_chat`） |
| `WeChatAuto.Settings.auto_download_size` | 该方法用来修改微信自动下载文件大小 | 改自动下载大小=写客户端设置 | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+剪贴板中转+pyautogui 键鼠注入（WeChatAuto.py:4736 `auto_download_size`） |
| `WeChatAuto.Settings.change_fontsize` | 该方法用来修改微信的字体大小 | 改字号=写客户端设置 | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:4770 `change_fontsize`） |
| `WeChatAuto.Settings.change_language` | 该方法用来修改微信的语言 | 改界面语言（gate2 单项授权下跑过半程） | gate2 授权下跑过半程：跟随系统->简体中文 ✓；回程命中已知缺陷（当前=跟随系统，已自愈） | 设置窗 UIA 下拉框选语言（WinSettings/WeChatAuto.py） |
| `WeChatAuto.Settings.change_style` | 该方法用来修改微信的主题样式 | 改样式=写客户端设置 | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:4656 `change_style`） |
| `WeChatAuto.Settings.notification_alert` | 该方法用于修改微信设置中的通知或声音标记 | 改通知设置=写客户端设置 | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:4796 `notification_alert`） |

## (c) X 类：不适合真机跑（4 个）

| 函数 | 做什么（白话） | 为什么真机跑不了 | Windows 版本如何实现 |
|---|---|---|---|
| `Tools.language_detector` | 通过WechatAppex的命令行参数判断语言版本 | 需设备/纯解析，不强跑 | pywinauto UIA/Win32 控件树操作（WeChatTools.py:340 `language_detector`） |
| `WeChatAuto.FriendSettings.mute_notification` | 该方法用来将好友消息设置为免打扰和折叠聊天,只有在免打扰开启的时候才可以设置折叠聊天 | 需设备/纯解析，不强跑 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:1901 `mute_notification`） |
| `utils.parse_chat_history` | 私聊聊天记录消息解析,不是对方发送就是个人发送 | 需设备/纯解析，不强跑 | pywinauto UIA/Win32 控件树操作（utils.py:322 `parse_chat_history`） |
| `utils.parse_messages` | 私聊解析聊天界面内的信息,不是自己发的就是对方发的 | 需设备/纯解析，不强跑 | pywinauto UIA/Win32 控件树操作（utils.py:374 `parse_messages`） |

## (d) R/W 类真机没过的（逐个说清）

先说一句：**下面第 1、2、5 类的"没过"多数不是客户端缺陷**——是本轮自动化驱动自己的参数/状态问题，或安全护栏按设计拒绝合成输入。真正指向客户端问题的是「发送链不稳」和「名称/行重排竞态」。

### D1 驱动参数/映射问题（自动化脚本侧）（12）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 |
|---|---|---|---|
| `AutoReply.auto_reply_to_friend` | 类名映射错（在 AutoReply 下），零副作用 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:92 `auto_reply_to_friend`） |
| `Navigator.search_official_account` | 参数给了「文件传输助手」（非公众号）——正确参数已在 17:xx 三验全通 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | 搜索窗是 UIA Chrome 窗体：点「公众号」tab->Edit 输入->pyautogui 回车->结果按钮 click_input（WeChatTools.py:1592）；**Windows-only 前置**：搜索窗全局可搜未关注号 |
| `Tools.activate_chatHistoryList` | 需要元素参数（列表对象），非独立入口 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatTools.py:507 `activate_chatHistoryList`） |
| `Tools.get_next_item` | 需要元素参数，非独立入口 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（WeChatTools.py:538 `get_next_item`） |
| `Tools.is_scrollable` | 需要元素参数，非独立入口 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatTools.py:401 `is_scrollable`） |
| `WeChatAuto.Files.export_videos` | 安全设计：必须显式 target_folder（防静默批处理） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:2705 `export_videos`） |
| `WeChatAuto.Files.export_wxfiles` | 同上（显式 target_folder） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:2739 `export_wxfiles`） |
| `WeChatAuto.Files.send_files_to_friend` | files 参数未映射（NoneType 迭代） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作+剪贴板中转+pyautogui 键鼠注入（WeChatAuto.py:2292 `send_files_to_friend`） |
| `WeChatAuto.Files.send_files_to_friends` | 文件路径参数未映射 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:2369 `send_files_to_friends`） |
| `WeChatAuto.Messages.send_messages_to_friends` | messages 参数形状错（必须列表） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）+pyautogui 键鼠注入（WeChatAuto.py:3607 `send_messages_to_friends`） |
| `utils.ColorMatch.click_gray_ellipsis_button` | 内部原语（行矩形参数）；livepass-6 真机用过 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | Windows 同款：ColorMatch 按矩形偏移直点灰省略号（utils.py:126）——UIA 取不到该按钮时的坐标补丁 |
| `utils.ColorMatch.click_green_send_button` | 内部原语（ColorMatch） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | Windows 同款：ColorMatch 绿色发表键坐标点击（utils.py） |

### D1b 驱动 facade 映射没解析（脚本侧，未真正调用）（17）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 |
|---|---|---|---|
| `Collections.open_collections` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:954 `open_collections`） |
| `Collections.open_note` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:967 `open_note`） |
| `Messages.read_messages` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | **Windows 版无此功能（未核实上游其它版本）**——本仓库三主文件无实现体，仅 __init__ 出现导出名 |
| `Monitor.listen_on_newMessage` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | Windows 对应 **listen_on_newMessages（复数）**（WeChatAuto.py:4541）：UIA 轮询会话列表未读数 |
| `Navigator.open_note` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | UIA：SideBar.Collections -> fav_category_list 首项 click_input -> FavNoteWnd 笔记窗（WeChatTools.py:968）；前置：Windows 的「左列表首项」直接拉起新建笔记窗 |
| `Tools.get_all_chats_names` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | **Windows 版无此功能**（本仓库上游查无；Linux 侧新增只读工具） |
| `Tools.get_chat_members` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | **Windows 版无此功能**（同上；Linux 侧新增） |
| `Tools.get_current_dialog_info` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | **Windows 版无此功能**（同上；Linux 侧新增） |
| `Tools.get_current_dialog_name` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | **Windows 版无此功能**（同上；Linux 侧新增） |
| `utils.At` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（utils.py:155 `At`） |
| `utils.At_all` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）+pyautogui 键鼠注入（utils.py:196 `At_all`） |
| `utils.NativeChooseFolder` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+剪贴板中转+pyautogui 键鼠注入（utils.py:236 `NativeChooseFolder`） |
| `utils.get_focused_element` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（utils.py:150 `get_focused_element`） |
| `utils.get_new_message_num` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作+剪贴板中转（utils.py:211 `get_new_message_num`） |
| `utils.scan_for_new_messages` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（utils.py:255 `scan_for_new_messages`） |
| `utils.traverse_chatHistoryList` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作+pyautogui 键鼠注入（utils.py:420 `traverse_chatHistoryList`） |
| `utils.traverse_chatList` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作+pyautogui 键鼠注入（utils.py:457 `traverse_chatList`） |

### D2 需要前置状态（先开会话/资料页）（23）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 |
|---|---|---|---|
| `Messages.pull_messages` | open_chat 竞态未切入目标会话 | open_chat 名称规范化（表头「群聊(8)」vs 行名「群聊」）+行重排竞态修复 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:3937 `pull_messages`） |
| `Navigator.capture_Login_QRCode` | 当前是「进入微信」恢复形态，无扫码窗可截 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:859 `capture_Login_QRCode`） |
| `Navigator.open_chatSearch_window` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatTools.py:1465 `open_chatSearch_window`） |
| `Navigator.open_chatinfo` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:987 `open_chatinfo`） |
| `Navigator.open_dialog_window` | 会话列表节点瞬时不可见（AT-SPI 走查竞态） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatTools.py:1340 `open_dialog_window`） |
| `Navigator.open_friend_moments` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用（同上） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:1066 `open_friend_moments`） |
| `Navigator.open_friend_profile` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用（另有「群聊(8)」名称竞态） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:1034 `open_friend_profile`） |
| `Navigator.open_seperate_dialog_window` | 会话列表找不到「群聊(8)」（名称规范化） | open_chat 名称规范化（表头「群聊(8)」vs 行名「群聊」）+行重排竞态修复 | pywinauto UIA/Win32 控件树操作（WeChatTools.py:1376 `open_seperate_dialog_window`） |
| `WeChatAuto.Contacts.get_common_groups` | 资料页未开（「共同群聊」区块在资料页里） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:1531 `get_common_groups`） |
| `WeChatAuto.Contacts.get_friend_profile` | 资料页未开 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:1606 `get_friend_profile`） |
| `WeChatAuto.Contacts.get_groupMembers_info` | 聊天信息面板未开 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+Win32 消息（WeChatAuto.py:839 `get_groupMembers_info`） |
| `WeChatAuto.FriendSettings.block_friend` | 资料页「更多」按钮未在右半屏找到（资料页未开） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:2112 `block_friend`） |
| `WeChatAuto.FriendSettings.clear_chat_history` | 聊天信息面板未开（入口语义按钮未找到） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:1968 `clear_chat_history`） |
| `WeChatAuto.FriendSettings.delete_friend` | 同 block_friend（资料页未开） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:2082 `delete_friend`） |
| `WeChatAuto.FriendSettings.get_common_groups` | 资料页未开（「共同群聊」区块在资料页里） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:1531 `get_common_groups`） |
| `WeChatAuto.FriendSettings.pin_chat` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:1939 `pin_chat`） |
| `WeChatAuto.FriendSettings.star_friend` | 同 block_friend（资料页未开） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:2048 `star_friend`） |
| `WeChatAuto.Messages.check_new_messages` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:3658 `check_new_messages`） |
| `WeChatAuto.Messages.dump_recent_sessions` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:3748 `dump_recent_sessions`） |
| `WeChatAuto.Messages.dump_sessions` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:3855 `dump_sessions`） |
| `WeChatAuto.Messages.save_media` | 右键菜单未弹出（目标消息行坐标未落在气泡上） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:4089 `save_media`） |
| `WeChatAuto.Monitor.listen_on_newMessages` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:4540 `listen_on_newMessages`） |
| `WeChatAuto.Monitor.listen_on_sessionList` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:4447 `listen_on_sessionList`） |

### D3 安全守卫拒绝（**按设计，不是缺陷**）（3）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 |
|---|---|---|---|
| `Navigator.search_friend` | 安全守卫拒绝合成输入（按设计的护栏，不是缺陷） | 无需修复；真人工输入场景下功能可用 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatTools.py:1285 `search_friend`） |
| `WeChatAuto.Messages.search_chat_history` | 安全守卫拒绝合成输入（按设计的护栏，不是缺陷） | 无需修复；真人工输入场景下功能可用 | pywinauto UIA/Win32 控件树操作+pyautogui 键鼠注入（WeChatAuto.py:4018 `search_chat_history`） |
| `WeChatAuto.Settings.Log_out` | 政策守卫 NotImplementedError 拦截（fail-closed，零副作用）；本就属待批准项 | 老板逐项批准后才放行 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:4639 `Log_out`） |

### D4 文本发送链不稳定（真问题，已定位方向）（3）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 |
|---|---|---|---|
| `Messages.forward_message` | 文本发送链不稳定：回读两不见=未发出（preflight 21:29 同调用真发过一次）（依赖文本发送） | 发送链的输入焦点/回读稳定性排查（疑输入框焦点未命中） | **Windows 版无此功能**——上游 WeChatAuto.py:3692 是注释掉的草稿（`# def forward_message`），从未实现；Linux 侧扩展补上 |
| `Messages.reply_with_quote` | 文本发送链不稳定：回读两不见=未发出（preflight 21:29 同调用真发过一次）（依赖文本发送） | 发送链的输入焦点/回读稳定性排查（疑输入框焦点未命中） | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatAuto.py:3446 `reply_with_quote`） |
| `Messages.send_messages_to_friend` | 文本发送链不稳定：回读两不见=未发出（preflight 21:29 同调用真发过一次） | 发送链的输入焦点/回读稳定性排查（疑输入框焦点未命中） | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:3395 `send_messages_to_friend`） |

### D5 fail-closed（安全契约保持）（1）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 |
|---|---|---|---|
| `Messages.message_chain(commit=False)` | fail-closed：会话未打开就中止，安全契约保持（未点「发起接龙」） | open_chat 名称规范化（表头「群聊(8)」vs 行名「群聊」）+行重排竞态修复 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）+pyautogui 键鼠注入（WeChatAuto.py:3551 `message_chain(commit=False)`） |

### D6 复跑已了结（2）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 |
|---|---|---|---|
| `WeChatAuto.Contacts.get_friends_detail` | R1 超时 45s；R2 用 120s **PASS** | 已了结 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatAuto.py:1070 `get_friends_detail`） |
| `WeChatAuto.Contacts.get_wecom_friends_detail` | R1 超时 45s；R2 用 120s **PASS** | 已了结 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatAuto.py:1175 `get_wecom_friends_detail`） |

## (e) 对账（119 行表全部非 PASS 去哪了）

- 表内 119 行折叠口径：PASS 46 / FAIL 41 / SKIP 10 / 未发起尝试 6 / X 4 / A 12 = 119。（PHASE3-FUNCTION-TABLE 生成时对 W 批已证项做过一次回填，故表内 PASS 显示 53——以本章 (d) 逐条说明为准。）
- A 12 -> (b) 章；X 4 -> (c) 章；其余非 PASS（折叠 57 行，跨轮去重 61 条）全部在 (d) 章逐条落位（含 W 批的 4 条 FAIL）。
- 两个 TIMEOUT（get_friends_detail / get_wecom_friends_detail）已在复跑里 **PASS**（D6）。
- 8 个 SKIP = 驱动 facade 映射没解析到（不是客户端问题）；其中 open_note/open_collections 等在别的轮次有真机记录（open_collections 在 R1 PASS；open_note 链路在 gate 前多次验证）。
- W 批 PASS 的 4 个（send_file/send_image/send_files/take_notes）全部做了删除清理并核对零残留；文本发送 3 个失败后做了一次全量扫尾，**零残留**（docs/probes/phase3-w-sweep.json）。
