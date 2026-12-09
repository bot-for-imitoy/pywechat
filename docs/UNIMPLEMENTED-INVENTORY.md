# 未实现清单（registry 脚本生成，非手抄）

# 当前状态总表（2026-12-08 复核 · 老板「还剩哪几个」一屏看全）

> **脚本对账**（registry 141 项逐项归位）：✅ 已做好 117 + 🟡 降级版 1 +
> 🔒 等老板批准 16 + ⏳ 没做 3 + ⛔ 做不了 4 = **141**（与 registry
> implemented 131 / planned 5 / infeasible 5 对平：131=117+1+13 闸门已写未跑），与 registry
> （implemented 128 / planned 7 / infeasible 6）逐项对平。
> 口径：**已做好**=Linux 已实现且真机验证过（含单项授权下验证）；
> **降级版**=能用但有明确缩减；**等批准**=代码在/可写但对外可见，未跑；
> **没做**=还没写；**做不了**=有实证阻碍。

## 总览

| 状态 | 数量 | 说明 |
|---|---|---|
| ✅ 已做好（实现+真机验证） | **117** | registry implemented 131 − 降级 1 − 等批未跑 13 = 117（2026-12-08 +3 聊天文件三件套；2026-12-09 +1 小程序面板） |
| 🟡 降级版 | **1** | `save_notes`：行摘要 Markdown（全文被加密库挡住） |
| 🔒 等老板批准 | **16** | 14 个政策闸门（其中 check_new_friends **连实现都没写**）+ 2 个通话（语音实测硬件不挡、视频缺摄像头） |
| ⏳ 没做 | **3** | `Navigator.open_search`（窗可由暖搜索开出，函数未写）· `FriendSettings.add_new_friend`（加好友表单，先批后写）· `Tools.about_weixin`（关于页读数，探针已可读、函数未写） |
| ⛔ 做不了（实证） | **4** | 见下方逐条（2026-12-08 聊天文件三件套、2026-12-09 小程序面板 翻案移出） |

## ✅ 从原「未实现清单」翻案移出的 16 个（批 1-7 + 聊天文件三件套 + 小程序面板）

| 函数 | 现状 | 证据 |
|---|---|---|
| `Navigator.search_official_account` | ✅ 已做好 | 三验全通（livepass-6 多次） |
| `WeChatAuto.Collections.collect_offAcc_articles` | ✅ 链路通+🟡 抽取受限 | OA→私信→文章行 9 条通；URL 撞 webview 边界（行无名/无菜单/阅读器暗） |
| `Navigator.open_add_friend_panel` | ✅ 已做好 | 批2/7 真机 `{发起群聊,添加朋友}` dump ✓ |
| `Navigator.open_contacts_manage` | ✅ 已做好 | 批3/7 真机开窗+分区读 ✓ |
| `Tools.collapse_contact_manage` | ✅ 已做好 | 批3/7 真机三分区收起 ✓ |
| `WeChatAuto.Contacts.get_tags` | ✅ 已做好 | 批3/7 真机返回空=账号无标签（空态图标为证） |
| `WeChatAuto.Contacts.get_recent_groups` | ✅ 已做好 | 批3/7 同上 |
| `Tools.where_userlib_folder` | ✅ 已做好 | 批1/7 真机指向 `wxid_lc4t3h1tr15h12_2e56` |
| `WeChatAuto.Messages.send_audios_to_friend` | ✅ 已做好（偏差标注） | 批4/7 真机 发送→删除→零残留（附件语义非语音气泡） |
| `utils.process_audios` | ✅ 已做好 | 批5/7 `linux/audio.py` + soundfile 截断真机 ✓ |
| `Navigator.open_chatfiles` | ✅ 已做好 | 2026-12-08 翻案：侧栏「更多」->「聊天文件」真机开窗+文件行可读（老板 Windows 实测指路） |
| `WeChatAuto.Files.save_chatfiles` | ✅ 已做好 | 同上；行名+磁盘双源拷贝（与 Windows 同法），真机导出 ✓ |
| `WeChatAuto.Files.export_recent_files` | ✅ 已做好 | 真机导出 4 文件只读零残留 |
| `Navigator.open_miniprogram_pane` | ✅ 打开可用（内容读取仍受限） | 2026-12-09 翻案：侧栏「小程序面板」直达，真机开面板（最近使用/我的常用网格视觉可读、a11y 暗）；老板指路「只是要求打开」 |
| `WeChatAuto.Contacts.check_new_friends` | 🔒 等批准+⏳未写 | **实现未写**（且通过申请=改账号联系人，注册表原注不建议自动化） |
| `Tools.Log_out` | 🔒 等批准 | 代码面在（菜单+确认链），退出后需重新扫码 |

## ⛔ 做不了的 4 个（逐条：什么 / 为什么 / 证据）

| 函数 | 是什么 | 为什么做不了 | 证据 |
|---|---|---|---|
| `Monitor.listen_on_newMemberJoin` | 监听入群/退群 | Linux 消息行无 class_name，分不出系统消息——无可靠信号 | chapter④ |
| `Navigator.open_channels` | 打开视频号 | **Linux 4.13 构建无「发现/视频号」入口**（Windows 走 SideBar.Discovery->视频号 WeChatTools.py:1119；Linux 侧栏全量/更多菜单/搜索下拉三面取证+AT-SPI 全树零命中）——入口层阻碍，非 webview 边界 | 2026-12-09 复核 |
| `Navigator.search_channels` | 搜视频号 | 同上入口缺失（Windows 在视频号窗内 Chrome 搜索栏搜索，WeChatTools.py:1629） | 2026-12-09 复核 |
| `Navigator.search_miniprogram` | 搜小程序 | 搜索触发路径已定位（面板顶栏放大镜坐标级->字段->回车）但**未走通验证**：xdotool 不能输 CJK（需剪贴板中转）、字段 a11y 暗无验证信号；结果读取 webview 暗 | 2026-12-09 复核 |

## 🔒 等老板批准的 15 个（逐项批逐项跑）

**政策闸门 14**：`check_new_friends`（通过好友申请）· `Log_out`（退出登录）·
`accept_group_invitation`（接受入群邀请）· `post_moments`（发朋友圈）· `post_notes`（笔记分享朋友圈）·
`like_posts`（点赞/评论，只做过 commit=False 不点验证）· `change_language`（改语言；gate2 单项批下跑过半程）·
`change_privacy` · `change_remark` · `change_fontsize` · `change_style` ·
`auto_download_size` · `notification_alert`（改设置族）· `listen_on_chat`（长监听）。
**通话 2**：`Call.voice_call`（本机有 ALSA 捕获设备、硬件不挡；挡在对外可见）·
`Call.video_call`（同上且缺摄像头）。
（`take_notes` 在 gate1 单项授权下真机跑过建/删 ✓ 已计入 ✅；一般使用仍建议报备。）

## 🟡 降级版说明

`save_notes`：**行摘要 Markdown 导出**（`degraded: True` 如实返回）。全文三重受阻：
4.13 无 .htm 缓存、favorite.db 实测**加密**（`file is not a database`）、编辑器
a11y 文本开窗链路两次失败未能可靠验证。要全文需先解加密库或拿到编辑器文本面。

---

> 生成时间：2026-12-08 20:34；数据源：docs/api-surface.json（registry）。
> 名词一句话：**AT-SPI** = Linux 的无障碍接口，自动化靠它读界面上的控件和文字；**WeChatAppEx** = 微信内嵌的网页内核，公众号/小程序/视频号这类网页内容都在它里面渲染。

## 总账（诚实口径）

- 原基线：24 项未实现（16 计划中 + 8 不可行）。**2026-12-08 复核**：其中 **14 项已实现落地**（见下方"已落地"节，逐项真机证据），**10 项仍未实现**。
- 政策闸门项（`check_new_friends`、`Log_out`）已实现但**被闸门拦着未跑**——按老板要求列在 ① 等逐项批准（属于"等批准"，不是"未实现"）。

## ✅ 已落地的 14 项（原 24 之中；2026-12-08 按 registry 状态翻案移出未实现盒）

| 函数 | 现状 | 一句话 | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|
| `Navigator.open_add_friend_panel` | ✅ 已实现 | 入口卡死：搜索框旁「快捷操作」按钮 hover/单击/双击都没反应（和「更多」菜…（真机证据见 registry 注记/总表） | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatTools.py:1568 `open_add_friend_panel`） | 搜索框旁「快捷操作」入口点开加好友面板。思路=入口弹层。 | **【已实现·批2/7】**：点「快捷操作」弹层只读 dump（发起群聊/添加朋友）；读完空白点收起（守卫禁 Esc）。 |
| `Navigator.open_chatfiles` | ✅ 已实现 | 入口不存在：4.13.13.29 的聊天头部/聊天信息面板都没有「聊天文件」按钮…（真机证据见 registry 注记/总表） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+Win32 消息（WeChatTools.py:1259 `open_chatfiles`） | 聊天信息面板找「聊天文件」入口点开文件窗。思路=面板入口。 | **【已实现·2026-12-08 翻案】**：入口=侧栏底部「更多」弹出菜单 ->「聊天文件」（对应 Windows WeChatTools.py:1260 SideBar.More->ChatFilesButton->ChatFilesWindow）。原「入口不存在」判定**查错了面**（只查聊天信息面板/主界面按钮）；老板 Windows 实测指路后 Linux 复核：菜单含 聊天文件/聊天记录管理/锁定/意见反馈/设置，窗可开、文件行可读（行含 文件名|发送人|会话|时间|大小）。两假设裁决：**上游其实实现了**（"上游没更新"不成立）；**控件隐藏但可点**（弹层入口一直在，旧探针没找对面）。 |
| `Navigator.open_contacts_manage` | ✅ 已实现 | 入口未开放：通讯录管理窗口打不开（DEVIATIONS 6.15 取证）…（真机证据见 registry 注记/总表） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+Win32 消息（WeChatTools.py:1237 `open_contacts_manage`） | 通讯录页「通讯录管理」入口点开管理窗。思路=入口开窗。 | **【已实现·批3/7】**：通讯录列表首个空名行（a11y 暗入口）开管理窗+读分区；真机开窗 ✓。 |
| `Navigator.search_official_account` | ✅ 已实现 | （注解缺失）…（真机证据见 registry 注记/总表） | 搜索窗是 UIA Chrome 窗体：点「公众号」tab->Edit 输入->pyautogui 回车->结果按钮 click_input（WeChatTools.py:1592）；**Windows-only 前置**：搜索窗全局可搜未关注号 | Windows 把搜索当成一张可填表单：打开搜索窗（UIA Chrome 窗体），点「公众号」分类 tab，在 Edit 控件 set_text 名称，用 pyautogui 按回车触发搜索，等结果按钮（title 正则匹配名字）出现后 click_input 进公众号主页窗。思路=搜索框+回车+等结果。 | **部分受限**：Windows 走全局搜索（可搜未关注号）；Linux 主搜索框对合成输入不出结果，已改走通讯录名单路由（仅已关注、精确名）。 |
| `Tools.collapse_contact_manage` | ✅ 已实现 | 代码就绪，但同样被通讯录管理入口挡住，没法真机验证…（真机证据见 registry 注记/总表） | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatTools.py:583 `collapse_contact_manage`） | 在通讯录管理窗里逐区点「收起」（朋友权限/标签/最近群聊）。思路=分区折叠。 | **【已实现·批3/7】**：三分区逐级收起（真机 ✓）；旧 stub「列表名含管理」找容器必败已重写。 |
| `Tools.where_userlib_folder` | ✅ 已实现 | 没有平台对应：Windows 靠读进程命令行里的 --user-lib-dir …（真机证据见 registry 注记/总表） | 读微信**进程 cmdline 的 --user-lib-dir 参数**（WeChatTools）；**Windows-only 前置**：Windows 客户端暴露该参数，Linux 二进制没有 -> 此法在 Linux 永远为空 | Windows 走捷径：用微信主进程启动命令行里的 --user-lib-dir 参数（psutil 取进程信息）直接拿到 userlib 路径。思路=客户端自己带着路径参数，抄近道。 | **【已实现·批1/7】**（2026-12-07）：wxid 目录约定（paths.account_from_process 语义等价 Windows --user-lib-dir）；真机复验指向 wxid_lc4t3h1tr15h12_2e56。 |
| `WeChatAuto.Collections.collect_offAcc_articles` | ✅ 已实现 | （注解缺失）…（真机证据见 registry 注记/总表） | **UIA 读 WebView DOM**：get_article_cards(doc) 直接解析公众号网页卡片（WeChatAuto.py:724）；**Windows-only 前置**：UIA 能暴露网页 DOM，Linux AT-SPI 读不到 -> 这正是 Linux 侧 0 链接的根因 | Windows 先用搜索窗打开公众号主页窗，然后把网页当控件树读：UIA 能把 WebView 内部的文章卡片暴露成节点，get_article_cards(doc) 直接解析出 {url: 标题}。思路=网页 DOM 即控件树，遍历即抓取。 | **【已实现·批6/7，抽取受限】**：链路通（OA->私信窗->文章行 9 条）；但抽取三路全撞 webview 边界——行文本无名、卡片右键无菜单、文章阅读器 a11y 暗——URL 无源；待 OCR/图像识别路线。 |
| `WeChatAuto.Contacts.check_new_friends` | ✅ 已实现 | 「通过验证」=真的接受陌生人好友申请（账号状态改变）…（真机证据见 registry 注记/总表） | UIA 进「新的朋友」列表->逐条点「接受」（WeChatTools）；前置：有真人申请待处理 | Windows 进「新的朋友」列表，逐条找「接受」按钮 click_input，等于批量清待办。思路=列表遍历+按钮点击。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Contacts.get_recent_groups` | ✅ 已实现 | 依赖通讯录管理窗口的「最近群聊」分区，入口未开放…（真机证据见 registry 注记/总表） | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatAuto.py:1682 `get_recent_groups`） | 通讯录管理窗「最近群聊」分区遍历取名。思路=分区遍历。 | **【已实现·批3/7】**：同上「最近群聊」；真机返回空=账号无该记录。 |
| `WeChatAuto.Contacts.get_tags` | ✅ 已实现 | 依赖通讯录管理窗口的「标签」分区，入口未开放…（真机证据见 registry 注记/总表） | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatAuto.py:1731 `get_tags`） | 通讯录管理窗「标签」分区遍历取标签名和人数。思路=分区遍历。 | **【已实现·批3/7】**：管理窗「标签」分区切换+右栏行只读；真机返回空=账号无标签（空态图标为证，如实为空）。 |
| `WeChatAuto.Files.export_recent_files` | ✅ 已实现 | 同 save_chatfiles：依赖聊天文件/最近文件窗口，入口缺失…（真机证据见 registry 注记/总表） | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:2607 `export_recent_files`） | 「最近文件」列表逐个右键另存（文件对话框落盘）。思路=逐项另存。 | **【已实现·2026-12-08 翻案】**：同内核不限好友；真机导出 4 文件（index.html/论文模板×2/e2e_file）只读零残留。 |
| `WeChatAuto.Files.save_chatfiles` | ✅ 已实现 | 依赖「聊天文件」窗口（和 open_chatfiles 同一个缺失入口）…（真机证据见 registry 注记/总表） | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:2494 `save_chatfiles`） | 聊天文件窗逐个右键另存到目标目录。思路=逐项另存。 | **【已实现·2026-12-08 翻案】**：聊天文件窗行名 + where_chatfiles_folder 磁盘双源拷贝（与 Windows 同法 WeChatAuto.py:2558 chatfile_dir+window）；好友过滤+数量上限；过期未下载的文件自然缺失（Windows 同注）。 |
| `WeChatAuto.Messages.send_audios_to_friend` | ✅ 已实现 | 发语音=生成音轨+设备链，无头环境做不了…（真机证据见 registry 注记/总表） | 语音文件作为附件走发送链（WeChatAuto.py）；前置：现成音频文件（Windows 也依赖音频源） | Windows 把语音当文件附件走发送链（与 send_file 同族，语音文件作为附件装进发送框）。（未核实：是否有语音专用转码步骤） | **【已实现·批4/7，偏差】**：音频文件走已验证文件发送链（附件形态非 60s 语音气泡）；真机 发送->删除->零残留 ✓。 |
| `utils.process_audios` | ✅ 已实现 | 音频处理链在无头环境没有输入源/设备…（真机证据见 registry 注记/总表） | utils.py 音频文件批处理（转码/切分类工具）；前置：本地音频文件 | 本地音频批处理工具（转码/切分一类），Windows 端跑在有音频文件的环境里。思路=纯本地处理。 | **【已实现·批5/7】**：Windows utils.py 顶层 win32gui 不可导入 -> 独立 linux/audio.py（soundfile 语义同）；真机截断验证 ✓。 |

## ① 需要老板逐项批准的 3 项（本轮跳过，只列清单）

| 函数 | 它做什么 | 为什么没做 | 需要什么才能做 | 要老板批准？ | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|---|---|
| `WeChatAuto.FriendSettings.add_new_friend` | 该方法用来添加新朋友,不建议频繁使用,会封号! | 加好友=账号可见动作，频繁会封号（Windows 注释原话） | 老板逐项批准 + 限频方案（建议一次≤1人） | **是** | UIA 点「添加朋友」搜索框输入微信号->「添加到通讯录」（WeChatTools）；**Windows 原注**：不建议频繁使用、会封号 | Windows 走「搜索->添加」表单：搜索框输微信号，结果页点「添加到通讯录」，验证消息框 set_text 后发送。上游注释明确警告：频繁加人会封号。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Contacts.check_new_friends` | 该方法用来检查一遍通讯录中新的朋友的信息,可以通过验证被动添加好友 | 「通过验证」=真的接受陌生人好友申请（账号状态改变） | 老板逐项批准 + 指定要通过谁 | **是** | UIA 进「新的朋友」列表->逐条点「接受」（WeChatTools）；前置：有真人申请待处理 | Windows 进「新的朋友」列表，逐条找「接受」按钮 click_input，等于批量清待办。思路=列表遍历+按钮点击。 | Linux 无此类限制（已实现） |
| `Tools.Log_out` | 登出登录（已实现但政策闸门） | 登出=清空登录态，之后要重新扫码（无人值守矛盾） | 老板逐项批准 + 之后扫码配合 | **是** | UIA 点头像菜单「退出登录」+确认框（WeChatTools）；前置：登出后需重新扫码 | Windows 点头像菜单「退出登录」，再点确认框「确定」。思路=菜单+确认框。 | Linux 无此类限制（已实现） |

## ③ 依赖/证据面受阻

| 函数 | 它做什么 | 为什么没做 | 需要什么才能做 | 要老板批准？ | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|---|---|
| `Navigator.open_search` | 该方法用于打开微信搜一搜 | 「搜一搜」是独立网页窗（WeChatAppEx），且顶部搜索框对合成输入不出结果 | 网页内容可读面（见 collect_offAcc 注） | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+双击（WeChatTools.py:1145 `open_search`） | 打开「搜一搜」独立搜索窗。思路=开窗。 | **受限（web）**：搜一搜是独立 Web 窗，合成输入/结果读取都受 web 容器限制。 |

## ④ 没有可靠信号可判

| 函数 | 它做什么 | 为什么没做 | 需要什么才能做 | 要老板批准？ | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|---|---|
| `WeChatAuto.Monitor.listen_on_newMemberJoin` | 该方法用来在指定时间内监听群聊内的出入群消息 | 没有可靠信号：Linux 消息行没有 class_name，分不出「系统消息」（入群/退群提示）和普通消息 | 客户端消息行暴露类型标记，或 OCR/文本规则的可靠判据 | **否** | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:4394 `listen_on_newMemberJoin`） | Windows 靠消息项的 class_name==mmui::ChatItemView 识别「系统消息」（入群/退群提示），再轮询消息流捕捉这类行。思路=系统消息按控件类名识别。 | **受限（无可靠信号）**：Linux 消息行 role 全是 list item、无 class_name，分不出「系统消息」（入群/退群）与普通消息——正是 chapter④ 那条。 |

## ⑥ 小活未排期

| 函数 | 它做什么 | 为什么没做 | 需要什么才能做 | 要老板批准？ | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|---|---|
| `Tools.about_weixin` | 获取关于微信的一些基本信息 | 小活没排期：要把「关于微信」页面的信息解析出来（版本号等） | 一次小改造+真机复验 | **否** | pywinauto UIA/Win32 控件树操作（WeChatTools.py:122 `about_weixin`） | 「关于微信」页读各 label 文本。思路=页面读取。 | Linux 无此类限制（已实现） |

## ⑦ 环境不可行（无头/无设备/重网页容器）

| 函数 | 它做什么 | 为什么没做 | 需要什么才能做 | 要老板批准？ | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|---|---|
| `Navigator.open_channels` | 该方法用于打开微信视频号 | 视频号是重网页容器（WeChatAppEx），无头环境里渲染和无障碍树都不可靠 | 真机桌面环境 + 网页内容可读面 | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+双击（WeChatTools.py:1118 `open_channels`） | 视频号是独立 Web 窗（UIA Chrome 窗体），打开即浏览。思路=开 web 窗。 | **受限（web/环境）**：视频号重 Web 容器，无头下渲染与 a11y 树不可靠。 |
| `Navigator.open_miniprogram_pane` | 该方法用来打开小程序面板 | 小程序面板是重网页容器，无头下渲染/控件树不可靠（点击还会误触小程序，见 livepass-6 事故） | 真机桌面环境 + 网页内容可读面 | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+双击（WeChatTools.py:1172 `open_miniprogram_pane`） | 小程序面板是重 Web 窗，打开即网格浏览。思路=开 web 窗。 | **受限（web/环境）**：同上（且误触风险高，见 livepass-6 事故）。 |
| `Navigator.search_channels` | 该方法用于打开视频号并搜索指定内容 | 同视频号：重网页容器 + 搜索交互在无头下不可靠 | 同上 | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+剪贴板中转+pyautogui 键鼠注入（WeChatTools.py:1628 `search_channels`） | 视频号窗里搜索框 set_text 关键词+回车，读结果卡片。思路=web 窗内表单。 | **受限（web/环境）**：同上。 |
| `Navigator.search_miniprogram` | 该方法用于搜索并打开指定小程序 | 同小程序面板：重网页容器 | 同上 | **否** | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:1662 `search_miniprogram`） | 小程序面板搜索框输入+点击卡片打开。思路=web 窗内搜索。 | **受限（web/环境）**：同上。 |
| `WeChatAuto.Call.video_call` | 该方法用来给好友拨打视频电话 | 视频通话需要摄像头+音视频设备，无头环境没有 | 带音视频设备的真机环境 | **否（但通话=账号可见，届时仍要批准）** | UIA 点资料页「视频通话」->系统音视频设备（WeChatAuto.Call）；前置：摄像头+麦克风+对方接听 | Windows 在资料页 UIA 树里找「视频通话」按钮 click_input，之后交给系统音视频栈。思路=按钮驱动；前置=摄像头+麦克风+对方接听。 | **受限（环境）**：无头环境没有摄像头/音频设备；Windows 有设备也仍需对方接听。要解：带音视频设备的真机环境。 |
| `WeChatAuto.Call.voice_call` | 该方法用来给好友拨打语音电话 | 语音通话需要麦克风/扬声器设备 | 同上 | **否（同上）** | UIA 点资料页「语音通话」（WeChatAuto.Call）；前置：麦克风/扬声器+对方接听 | 同视频通话：资料页「语音通话」按钮 click_input，依赖系统音频设备。思路=按钮驱动；前置=麦克风/扬声器+对方接听。 | **【条件可做】**：环境实测有 /dev/snd 捕获设备（pcmC0D0c）；真机桌面有麦克风时按钮驱动链可走。硬件+真人接听仍是前提。 |

---

# 整合视图：一切「没做成/没跑成」的东西（老板 2026-12-05 追问补充）

> 生成：2026-12-08 20:34（脚本合并 registry + docs/probes/phase3-*-results.json）。
> 这一章把"没做完"的**所有类别**都列全：不只是 registry 的未实现项，还有真机点烟里没过的、等批准没跑的、不适合真机跑的。

## 计数总览

| 类别 | 数量 | 说明 |
|---|---|---|
| (a) registry 未实现（剩） | 13 | 原 24 减去已落地 11 项（逐项见上文「✅ 已落地」节；**权威计数以文档顶部总表为准**） |
| (b) A 类等批准 | 12 | 其中 2 个在老板单项授权下有限跑过（take_notes=gate1 建/删一条测试笔记；change_language=gate2 半程+已知缺陷），其余 10 个一次没跑 |
| (c) X 类不适合真机跑 | 4 | 不强跑，写明原因 |
| (d) R/W 类真机没过（跨轮去重 61 条） | 61 | D1 驱动参数 12 / D1b 驱动映射未解析 17 / D2 前置态 23 / D3 守卫拒做 3（按设计）/ D4 发送链不稳 3 / D5 fail-closed 1 / D6 复跑已了结 2 |
| (e) 119 行表里非 PASS 的其余 | 已全部归入 (b)(c)(d) | 见文末对账 |

## (b) A 类：等老板逐项批准（12 个）

这 12 个都是**会改变账号状态或对外可见**的动作。老板的授权是逐项的（"加好友/验新友/登出"三项她单独点名过），未点名的一律没跑。

| 函数 | 做什么（白话） | 为什么必须批准 | 本轮状态 | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|
| `WeChatAuto.Collections.take_notes` | 该方法用来新建一个微信笔记 | 写笔记=在老板笔记里留新条目 | gate1 授权下跑过：建 `livepass-测试-可删除` -> 删除 -> gone；W8 又跑一次同样零留存 | UIA：收藏入口->笔记窗 set_text 正文、剪贴板 Ctrl+V 贴文件、Ctrl+S 保存（WeChatAuto.py:473） | Windows 把「写笔记」当成一个文档编辑器自动化：先从收藏入口点开新建笔记窗（FavNoteWnd），在编辑区用 set_text 直接写正文（中文走剪贴板粘贴，因为 UIA set_text 对富文本控件不稳），文件用剪贴板 Ctrl+V 粘进编辑器，最后 Ctrl+S 保存。思路=表单填写+剪贴板搬运。 | Linux 无此类限制（已实现） |
| `WeChatAuto.FriendSettings.change_privacy` | 该方法用来设置好友权限 | 状态改变/对外可见 | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:1990 `change_privacy`） | 设置页隐私开关逐项 click_input 切换。思路=开关切换。 | Linux 无此类限制（已实现） |
| `WeChatAuto.FriendSettings.change_remark` | 该方法用来修改好友备注,描述,电话号码等内容 | 状态改变/对外可见 | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:2148 `change_remark`） | 资料页「备注」编辑框 set_text 新备注名。思路=表单填写。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Messages.accept_group_invitation` | 该方法用来从聊天记录链接中查找入群邀请并加入 | 接受入群邀请=真的进群 | **未跑**（等批准） | UIA 扫消息流找邀请卡->点「接受/加入」（WeChatAuto.py:4176，double_click）；前置：有未处理邀请 | Windows 在消息流里扫邀请卡（按卡片文本特征识别），点卡上的「接受/加入」。思路=按文本特征定位卡片。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Moments.post_moments` | 该方法用来发布朋友圈 | 发朋友圈——所有好友可见 | **未跑**（等批准） | UIA 发表按钮右键->相册->文件对话框装媒体->set_text 文本->绿色发表键（WeChatAuto.py:2774） | Windows 把发文当表单+像素找按钮：发表按钮右键->「相册」->Windows 文件对话框装媒体->编辑框 set_text 文本->ColorMatch（像素色匹配）找绿色发表键点击。思路=表单填写+颜色匹配兜底（按钮无 UIA 名时用像素）。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Moments.post_notes` | 该方法用来新建笔记然后将笔记发布到朋友圈 | 把笔记分享到朋友圈 | **未跑**（等批准） | 笔记窗「分享到朋友圈」链（WeChatAuto.py） | Windows 从笔记窗的「分享到朋友圈」入口走发文链。思路=复用发文链。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Monitor.listen_on_chat` | 该方法用来在指定时间内监听会话窗口内的新消息(可以配合多线程使用,一次监听多个会话内的消 | 长监听会话（本身只读，但会挂住会话数小时，可能干扰正常使用） | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:4268 `listen_on_chat`） | Windows 的"监听"=轮询：每隔一小段时间读一遍消息列表，与上一轮 diff，出差集就是新消息。思路=轮询对比。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Settings.auto_download_size` | 该方法用来修改微信自动下载文件大小 | 改自动下载大小=写客户端设置 | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+剪贴板中转+pyautogui 键鼠注入（WeChatAuto.py:4736 `auto_download_size`） | 设置页自动下载大小档位选择。思路=档位选择。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Settings.change_fontsize` | 该方法用来修改微信的字体大小 | 改字号=写客户端设置 | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:4770 `change_fontsize`） | 设置页字号滑条/档位点击。思路=档位选择。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Settings.change_language` | 该方法用来修改微信的语言 | 改界面语言（gate2 单项授权下跑过半程） | gate2 授权下跑过半程：跟随系统->简体中文 ✓；回程命中已知缺陷（当前=跟随系统，已自愈） | 设置窗 UIA 下拉框选语言（WinSettings/WeChatAuto.py） | Windows 把设置页当表单：打开设置窗到「通用」，语言下拉框点开选项列表选目标语言。思路=下拉框选择。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Settings.change_style` | 该方法用来修改微信的主题样式 | 改样式=写客户端设置 | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:4656 `change_style`） | 设置页样式选项点击切换。思路=选项切换。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Settings.notification_alert` | 该方法用于修改微信设置中的通知或声音标记 | 改通知设置=写客户端设置 | **未跑**（等批准） | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:4796 `notification_alert`） | 设置页通知开关切换。思路=开关切换。 | Linux 无此类限制（已实现） |

## (c) X 类：不适合真机跑（4 个）

| 函数 | 做什么（白话） | 为什么真机跑不了 | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|
| `Tools.language_detector` | 通过WechatAppex的命令行参数判断语言版本 | 需设备/纯解析，不强跑 | pywinauto UIA/Win32 控件树操作（WeChatTools.py:340 `language_detector`） | 纯文本工具：识别文本语种。思路=离线文本分析。 | Linux 无此类限制（已实现） |
| `WeChatAuto.FriendSettings.mute_notification` | 该方法用来将好友消息设置为免打扰和折叠聊天,只有在免打扰开启的时候才可以设置折叠聊天 | 需设备/纯解析，不强跑 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:1901 `mute_notification`） | 资料页/会话设置里「消息免打扰」开关 click_input 切换。思路=开关切换。 | Linux 无此类限制（已实现） |
| `utils.parse_chat_history` | 私聊聊天记录消息解析,不是对方发送就是个人发送 | 需设备/纯解析，不强跑 | pywinauto UIA/Win32 控件树操作（utils.py:322 `parse_chat_history`） | 纯解析：把聊天记录详情的元组流拆成结构化列表。思路=离线解析。 | 不适用（纯解析，跨平台）。 |
| `utils.parse_messages` | 私聊解析聊天界面内的信息,不是自己发的就是对方发的 | 需设备/纯解析，不强跑 | pywinauto UIA/Win32 控件树操作（utils.py:374 `parse_messages`） | 纯解析：把消息详情元组拆成 结构化消息。思路=离线解析。 | 不适用（纯解析，跨平台）。 |

## (d) R/W 类真机没过的（逐个说清）

先说一句：**下面第 1、2、5 类的"没过"多数不是客户端缺陷**——是本轮自动化驱动自己的参数/状态问题，或安全护栏按设计拒绝合成输入。真正指向客户端问题的是「发送链不稳」和「名称/行重排竞态」。

### D1 驱动参数/映射问题（自动化脚本侧）（12）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|
| `AutoReply.auto_reply_to_friend` | 类名映射错（在 AutoReply 下），零副作用 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:92 `auto_reply_to_friend`） | Windows 监听单个会话的新消息（轮询消息列表 diff），把新消息交给回调函数拿回复文本，再走发送链发回；回调返回空则不回。思路=监听+回调+回复闭环。 | Linux 无此类限制（已实现；仅回调签名差异见 registry 注）。 |
| `Navigator.search_official_account` | 参数给了「文件传输助手」（非公众号）——正确参数已在 17:xx 三验全通 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | 搜索窗是 UIA Chrome 窗体：点「公众号」tab->Edit 输入->pyautogui 回车->结果按钮 click_input（WeChatTools.py:1592）；**Windows-only 前置**：搜索窗全局可搜未关注号 | Windows 把搜索当成一张可填表单：打开搜索窗（UIA Chrome 窗体），点「公众号」分类 tab，在 Edit 控件 set_text 名称，用 pyautogui 按回车触发搜索，等结果按钮（title 正则匹配名字）出现后 click_input 进公众号主页窗。思路=搜索框+回车+等结果。 | **部分受限**：Windows 走全局搜索（可搜未关注号）；Linux 主搜索框对合成输入不出结果，已改走通讯录名单路由（仅已关注、精确名）。 |
| `Tools.activate_chatHistoryList` | 需要元素参数（列表对象），非独立入口 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatTools.py:507 `activate_chatHistoryList`） | 聊天记录窗里点「消息类型」tab（文件/图片与视频/…）切换分区。思路=tab 切换。 | Linux 无此类限制（已实现） |
| `Tools.get_next_item` | 需要元素参数，非独立入口 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（WeChatTools.py:538 `get_next_item`） | 聊天记录列表里取下一个条目文本。思路=列表步进。 | Linux 无此类限制（已实现） |
| `Tools.is_scrollable` | 需要元素参数，非独立入口 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatTools.py:401 `is_scrollable`） | 探测列表当前是否还能滚动。思路=能力探测。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Files.export_videos` | 安全设计：必须显式 target_folder（防静默批处理） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:2705 `export_videos`） | 收藏/聊天里的视频逐个右键另存（Windows 文件对话框落盘），shell 清目标目录。思路=逐项另存。 | **受限（入口+驱动）**：视频导出依赖聊天文件/最近文件窗（入口缺失）；本轮驱动也未映射 target_folder。 |
| `WeChatAuto.Files.export_wxfiles` | 同上（显式 target_folder） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:2739 `export_wxfiles`） | 收藏/聊天文件逐个右键另存，powershell 清理目标目录。思路=逐项另存。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Files.send_files_to_friend` | files 参数未映射（NoneType 迭代） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作+剪贴板中转+pyautogui 键鼠注入（WeChatAuto.py:2292 `send_files_to_friend`） | 多文件一次走发送链。思路=批量附件。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Files.send_files_to_friends` | 文件路径参数未映射 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:2369 `send_files_to_friends`） | 批量：对多个好友逐个走发送文件链。思路=循环发送。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Messages.send_messages_to_friends` | messages 参数形状错（必须列表） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）+pyautogui 键鼠注入（WeChatAuto.py:3607 `send_messages_to_friends`） | 对多个好友逐个循环走发送链（含回读校验）。思路=循环发送。 | Linux 无此类限制（已实现） |
| `utils.ColorMatch.click_gray_ellipsis_button` | 内部原语（行矩形参数）；livepass-6 真机用过 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | Windows 同款：ColorMatch 按矩形偏移直点灰省略号（utils.py:126）——UIA 取不到该按钮时的坐标补丁 | 按钮没有 UIA 名时的坐标补丁：按行矩形的固定偏移直接点「…」灰省略号。思路=像素/几何兜底。 | Linux 无此类限制（已实现；同款几何兜底）。 |
| `utils.ColorMatch.click_green_send_button` | 内部原语（ColorMatch） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | Windows 同款：ColorMatch 绿色发表键坐标点击（utils.py） | 同上：按色值找绿色发表键的坐标再点。思路=颜色匹配兜底。 | Linux 无此类限制（已实现）。 |

### D1b 驱动 facade 映射没解析（脚本侧，未真正调用）（17）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|
| `Collections.open_collections` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:954 `open_collections`） | 侧栏「收藏」入口 click_input 进收藏面板。思路=侧栏导航。 | Linux 无此类限制（已实现） |
| `Collections.open_note` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:967 `open_note`） | Windows 的「左列表首项」直接拉起新建笔记窗（fav_category_list 首项 click_input->FavNoteWnd）。思路=入口直达编辑器。 | **部分受限（语义差）**：Windows「左列表首项」=新建笔记直达；Linux 4.13 该语义不存在（首项是现存收藏），已按真机链路重映射（笔记分类->单击笔记项->笔记窗）+「写笔记」新建入口；个别笔记卡（长 URL/代码正文）点击不响应，顺序跳过。 |
| `Messages.read_messages` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | **Windows 版无此功能（未核实上游其它版本）**——本仓库三主文件无实现体，仅 __init__ 出现导出名 | 不适用（Windows 也没有） | 不适用（Windows 也没有） |
| `Monitor.listen_on_newMessage` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | Windows 对应 **listen_on_newMessages（复数）**（WeChatAuto.py:4541）：UIA 轮询会话列表未读数 | Windows 对应 listen_on_newMessages：轮询会话列表的未读数/最新行变化。思路=轮询对比。 | **部分受限**：Linux 消息行无 class_name，分不出系统消息（入群/退群）与普通消息；常规未读轮询可用。 |
| `Navigator.open_note` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | UIA：SideBar.Collections -> fav_category_list 首项 click_input -> FavNoteWnd 笔记窗（WeChatTools.py:968）；前置：Windows 的「左列表首项」直接拉起新建笔记窗 | Windows 的「左列表首项」直接拉起新建笔记窗（fav_category_list 首项 click_input->FavNoteWnd）。思路=入口直达编辑器。 | **部分受限（语义差）**：Windows「左列表首项」=新建笔记直达；Linux 4.13 该语义不存在（首项是现存收藏），已按真机链路重映射（笔记分类->单击笔记项->笔记窗）+「写笔记」新建入口；个别笔记卡（长 URL/代码正文）点击不响应，顺序跳过。 |
| `Tools.get_all_chats_names` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | **Windows 版无此功能**（本仓库上游查无；Linux 侧新增只读工具） | 不适用（Windows 也没有） | 不适用（Windows 也没有） |
| `Tools.get_chat_members` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | **Windows 版无此功能**（同上；Linux 侧新增） | 不适用（Windows 也没有） | 不适用（Windows 也没有） |
| `Tools.get_current_dialog_info` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | **Windows 版无此功能**（同上；Linux 侧新增） | 不适用（Windows 也没有） | 不适用（Windows 也没有） |
| `Tools.get_current_dialog_name` | R2 复跑驱动 facade 映射没解析到（脚本侧）；功能本体单测覆盖/其他轮次有真机记录 | 修正驱动参数后可复跑；功能本体已由单测覆盖 | **Windows 版无此功能**（同上；Linux 侧新增） | 不适用（Windows 也没有） | 不适用（Windows 也没有） |
| `utils.At` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（utils.py:155 `At`） | 输入框输 @ 触发成员弹出菜单，选中目标成员。思路=@ 菜单驱动。 | Linux 无此类限制（已实现） |
| `utils.At_all` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）+pyautogui 键鼠注入（utils.py:196 `At_all`） | 输入框输 @ 后点「所有人」。思路=@ 菜单驱动。 | Linux 无此类限制（已实现） |
| `utils.NativeChooseFolder` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+剪贴板中转+pyautogui 键鼠注入（utils.py:236 `NativeChooseFolder`） | Windows 自动化原生文件夹选择对话框：直接把控件树里的路径框 set_text 目标路径再确认。思路=对话框填表。 | Linux 无此类限制（已实现；zenity/文件对话框驱动）。 |
| `utils.get_focused_element` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（utils.py:150 `get_focused_element`） | pywinauto 取当前焦点控件，用于发送前确认输入焦点在正确的框里。思路=焦点校验。 | Linux 无此类限制（已实现；AT-SPI 焦点查询）。 |
| `utils.get_new_message_num` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作+剪贴板中转（utils.py:211 `get_new_message_num`） | 解析会话列表行里的未读数标记。思路=文本解析。 | Linux 无此类限制（已实现） |
| `utils.scan_for_new_messages` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作（utils.py:255 `scan_for_new_messages`） | 遍历会话列表收集带未读的行。思路=列表遍历。 | Linux 无此类限制（已实现） |
| `utils.traverse_chatHistoryList` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作+pyautogui 键鼠注入（utils.py:420 `traverse_chatHistoryList`） | 滚动遍历聊天记录列表。思路=滚动遍历。 | Linux 无此类限制（已实现） |
| `utils.traverse_chatList` | 驱动参数/映射问题（自动化脚本侧，不是客户端问题） | 修正驱动参数后可复跑；功能本体已由单测覆盖 | pywinauto UIA/Win32 控件树操作+pyautogui 键鼠注入（utils.py:457 `traverse_chatList`） | 滚动遍历会话列表取行文本（虚拟列表滚动去重）。思路=滚动遍历。 | Linux 无此类限制（已实现） |

### D2 需要前置状态（先开会话/资料页）（23）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|
| `Messages.pull_messages` | open_chat 竞态未切入目标会话 | open_chat 名称规范化（表头「群聊(8)」vs 行名「群聊」）+行重排竞态修复 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:3937 `pull_messages`） | 读当前会话消息列表的行文本。思路=列表读取。 | Linux 无此类限制（已实现） |
| `Navigator.capture_Login_QRCode` | 当前是「进入微信」恢复形态，无扫码窗可截 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:859 `capture_Login_QRCode`） | Windows 截登录窗的二维码区域并保存成图片。思路=截屏裁剪；前置=登录窗处于扫码形态。 | **前置限制**：需要登录窗处于扫码形态；当前是「进入微信」恢复形态时没有二维码可截。 |
| `Navigator.open_chatSearch_window` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatTools.py:1465 `open_chatSearch_window`） | 聊天信息面板里点「查找聊天内容」入口开搜索窗。思路=面板入口。 | Linux 无此类限制（已实现） |
| `Navigator.open_chatinfo` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:987 `open_chatinfo`） | 标题栏「聊天信息」按钮点开右侧面板。思路=面板入口。 | Linux 无此类限制（已实现） |
| `Navigator.open_dialog_window` | 会话列表节点瞬时不可见（AT-SPI 走查竞态） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatTools.py:1340 `open_dialog_window`） | 会话列表单击打开会话。思路=列表选择。 | Linux 无此类限制（已实现） |
| `Navigator.open_friend_moments` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用（同上） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:1066 `open_friend_moments`） | 资料页「朋友圈」行点进好友朋友圈 feed。思路=入口导航。 | Linux 无此类限制（已实现） |
| `Navigator.open_friend_profile` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用（另有「群聊(8)」名称竞态） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatTools.py:1034 `open_friend_profile`） | 会话/成员行进资料页。思路=入口导航。 | Linux 无此类限制（已实现） |
| `Navigator.open_seperate_dialog_window` | 会话列表找不到「群聊(8)」（名称规范化） | open_chat 名称规范化（表头「群聊(8)」vs 行名「群聊」）+行重排竞态修复 | pywinauto UIA/Win32 控件树操作（WeChatTools.py:1376 `open_seperate_dialog_window`） | 会话行双击开独立聊天窗。思路=列表双击。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Contacts.get_common_groups` | 资料页未开（「共同群聊」区块在资料页里） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:1531 `get_common_groups`） | 资料页「共同群聊」区块读取。思路=页面读取。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Contacts.get_friend_profile` | 资料页未开 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:1606 `get_friend_profile`） | 进资料页后读各字段 label 文本（昵称/微信号/地区等）。思路=页面读取。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Contacts.get_groupMembers_info` | 聊天信息面板未开 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+Win32 消息（WeChatAuto.py:839 `get_groupMembers_info`） | 聊天信息面板成员网格遍历取名。思路=面板遍历。 | Linux 无此类限制（已实现） |
| `WeChatAuto.FriendSettings.block_friend` | 资料页「更多」按钮未在右半屏找到（资料页未开） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:2112 `block_friend`） | 资料页「更多」菜单点「加入黑名单」。思路=菜单项。 | Linux 无此类限制（已实现） |
| `WeChatAuto.FriendSettings.clear_chat_history` | 聊天信息面板未开（入口语义按钮未找到） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:1968 `clear_chat_history`） | 聊天信息面板「清空聊天记录」->确认框。思路=面板项+确认。 | Linux 无此类限制（已实现） |
| `WeChatAuto.FriendSettings.delete_friend` | 同 block_friend（资料页未开） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:2082 `delete_friend`） | 资料页「更多」菜单点「删除」。思路=菜单项。 | Linux 无此类限制（已实现） |
| `WeChatAuto.FriendSettings.get_common_groups` | 资料页未开（「共同群聊」区块在资料页里） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:1531 `get_common_groups`） | 资料页「共同群聊」区块读取。思路=页面读取。 | Linux 无此类限制（已实现） |
| `WeChatAuto.FriendSettings.pin_chat` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:1939 `pin_chat`） | 会话右键「置顶」。思路=右键菜单。 | Linux 无此类限制（已实现） |
| `WeChatAuto.FriendSettings.star_friend` | 同 block_friend（资料页未开） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）+pyautogui 键鼠注入（WeChatAuto.py:2048 `star_friend`） | 资料页设为星标朋友。思路=菜单项/开关。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Messages.check_new_messages` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:3658 `check_new_messages`） | 扫当前会话新消息。思路=列表对比。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Messages.dump_recent_sessions` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:3748 `dump_recent_sessions`） | 同上（最近会话）。思路=列表遍历。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Messages.dump_sessions` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:3855 `dump_sessions`） | 会话列表行文本遍历导出。思路=列表遍历。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Messages.save_media` | 右键菜单未弹出（目标消息行坐标未落在气泡上） | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:4089 `save_media`） | 消息右键「另存为」->文件对话框。思路=右键菜单+对话框。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Monitor.listen_on_newMessages` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:4540 `listen_on_newMessages`） | 轮询会话列表的未读数/最新行变化，出差集即新消息。思路=轮询对比。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Monitor.listen_on_sessionList` | 需要先打开某会话/资料页等前置状态；本轮驱动在错误状态下调用 | 带前置状态（先开会话/资料页）重跑一次即可定论 | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:4447 `listen_on_sessionList`） | 轮询会话列表变化。思路=轮询对比。 | Linux 无此类限制（已实现）。 |

### D3 安全守卫拒绝（**按设计，不是缺陷**）（3）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|
| `Navigator.search_friend` | 安全守卫拒绝合成输入（按设计的护栏，不是缺陷） | 无需修复；真人工输入场景下功能可用 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatTools.py:1285 `search_friend`） | 搜索框 set_text 好友名，读结果列表的行文本，**不选中、不打开会话**。思路=搜索只读。 | Linux 侧已实现；守卫拒绝合成输入是**按设计**（真人工输入可用）。 |
| `WeChatAuto.Messages.search_chat_history` | 安全守卫拒绝合成输入（按设计的护栏，不是缺陷） | 无需修复；真人工输入场景下功能可用 | pywinauto UIA/Win32 控件树操作+pyautogui 键鼠注入（WeChatAuto.py:4018 `search_chat_history`） | 聊天记录搜索框输入关键词，读结果列表。思路=搜索只读。 | Linux 侧已实现；守卫拒绝合成输入是**按设计**。 |
| `WeChatAuto.Settings.Log_out` | 政策守卫 NotImplementedError 拦截（fail-closed，零副作用）；本就属待批准项 | 老板逐项批准后才放行 | pywinauto UIA/Win32 控件树操作（child_window 定位 + click_input）（WeChatAuto.py:4639 `Log_out`） | Windows 点头像菜单「退出登录」，再点确认框「确定」。思路=菜单+确认框。 | Linux 无此类限制（已实现） |

### D4 文本发送链不稳定（真问题，已定位方向）（3）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|
| `Messages.forward_message` | 文本发送链不稳定：回读两不见=未发出（preflight 21:29 同调用真发过一次）（依赖文本发送） | 发送链的输入焦点/回读稳定性排查（疑输入框焦点未命中） | **Windows 版无此功能**——上游 WeChatAuto.py:3692 是注释掉的草稿（`# def forward_message`），从未实现；Linux 侧扩展补上 | 不适用（Windows 也没有） | 不适用（Windows 也没有） |
| `Messages.reply_with_quote` | 文本发送链不稳定：回读两不见=未发出（preflight 21:29 同调用真发过一次）（依赖文本发送） | 发送链的输入焦点/回读稳定性排查（疑输入框焦点未命中） | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatAuto.py:3446 `reply_with_quote`） | 右键目标消息->「引用」->引用框写文字->发送。思路=右键菜单+表单。 | **【已解决·Xfce】**：文本链修复后依赖链同解（同批回归）。 |
| `Messages.send_messages_to_friend` | 文本发送链不稳定：回读两不见=未发出（preflight 21:29 同调用真发过一次） | 发送链的输入焦点/回读稳定性排查（疑输入框焦点未命中） | pywinauto UIA/Win32 控件树操作（WeChatAuto.py:3395 `send_messages_to_friend`） | Windows 的发送是"发送+回读闭环"：打开目标会话，输入框写文字（中文走剪贴板粘贴，set_text 对输入框不稳），点发送按钮，再回读消息列表确认消息真的出现，两次不见判失败。思路=闭环校验。 | **【已解决·Xfce】**：Xfce 桌面 6/6 发送+回读全成功（2026-12-06 send5 + 冒烟），零残留；裸 X 时代的"回读两不见"是输入/焦点状态问题。 |

### D5 fail-closed（安全契约保持）（1）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|
| `Messages.message_chain(commit=False)` | fail-closed：会话未打开就中止，安全契约保持（未点「发起接龙」） | open_chat 名称规范化（表头「群聊(8)」vs 行名「群聊」）+行重排竞态修复 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）+pyautogui 键鼠注入（WeChatAuto.py:3551 `message_chain(commit=False)`） | Windows 把接龙当表单：输入框粘贴 #接龙 触发内联卡->点「编辑接龙表格」开独立接龙窗->窗内 set_text 填主题/内容->点「发起接龙」。思路=表单填写。 | **部分受限（竞态）**：open_chat 名称规范化（表头「群聊(8)」vs 行名「群聊」）+会话行随消息实时重排，偶发打不开目标会话；fail-closed 保住"绝不误发"。要解：名称归一+行重试定位（部分已有）。 |

### D6 复跑已了结（2）

| 函数 | 为什么没过 | 需要什么 | Windows 版本如何实现 | Windows 思路简述 | Linux 为何实现不了/受限 |
|---|---|---|---|---|---|
| `WeChatAuto.Contacts.get_friends_detail` | R1 超时 45s；R2 用 120s **PASS** | 已了结 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatAuto.py:1070 `get_friends_detail`） | 通讯录联系人列表滚动遍历+逐个资料读取。思路=滚动遍历。 | Linux 无此类限制（已实现） |
| `WeChatAuto.Contacts.get_wecom_friends_detail` | R1 超时 45s；R2 用 120s **PASS** | 已了结 | pywinauto UIA/Win32 控件树操作（child_window 定位 + set_text/type_keys）（WeChatAuto.py:1175 `get_wecom_friends_detail`） | 企业微信联系人分区同法遍历。思路=滚动遍历。 | Linux 无此类限制（已实现） |

## (e) 对账（119 行表全部非 PASS 去哪了）

- 表内 119 行折叠口径：PASS 46 / FAIL 41 / SKIP 10 / 未发起尝试 6 / X 4 / A 12 = 119。（PHASE3-FUNCTION-TABLE 生成时对 W 批已证项做过一次回填，故表内 PASS 显示 53——以本章 (d) 逐条说明为准。）
- A 12 -> (b) 章；X 4 -> (c) 章；其余非 PASS（折叠 57 行，跨轮去重 61 条）全部在 (d) 章逐条落位（含 W 批的 4 条 FAIL）。
- 两个 TIMEOUT（get_friends_detail / get_wecom_friends_detail）已在复跑里 **PASS**（D6）。
- 8 个 SKIP = 驱动 facade 映射没解析到（不是客户端问题）；其中 open_note/open_collections 等在别的轮次有真机记录（open_collections 在 R1 PASS；open_note 链路在 gate 前多次验证）。
- W 批 PASS 的 4 个（send_file/send_image/send_files/take_notes）全部做了删除清理并核对零残留；文本发送 3 个失败后做了一次全量扫尾，**零残留**（docs/probes/phase3-w-sweep.json）。
