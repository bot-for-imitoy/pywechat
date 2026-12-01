# Linux 无法对齐清单（需要用户决策）

> 日期：2026-12-01；基线 `feat/linux-parity`。
> 口径：Windows 公开接口面 141 项，C 级 8 项、B 级 79 项、A 级 54 项。
> 当前 `implemented = 62 / 133`（可达分母）= **46.62%**。

**这份清单不是抱怨**，而是"我卡在这里 + 需要你哪个决定"。
每条都给出：卡点是什么、我试过什么、**需要你做什么**（含"你可以不管"这个选项）。

图例：🟥 需要你决定才能动 / 🟨 我能做但结果有已知差异，你可接受即可 / 🟩 你不用管（我自己能推进）

---

## 一、需要你拍板的（🟥）

### 1. 底部危险区与「更多」菜单冲突

| 项 | 内容 |
|---|---|
| **接口** | `Navigator.open_settings`、`Settings.*` 全部 6 项（换主题/语言/字号/自动下载/通知）、`Settings.Log_out` |
| **Windows 行为** | 点左下角「更多」→「设置」，进设置面板改配置 |
| **Linux 现状** | 「更多」按钮实测矩形 `(193,886,36,36)`，**中心 y=904**，落在我们自己定的危险区 `y>=900` 内 |
| **卡在哪** | 危险区规则是为了避开「退出登录/删除/清空聊天记录」。但「更多」按钮**本身就在 y=886–922**，和危险区重叠。我实测点了一次：弹出 `128x190+229+733` 的小菜单，**没有**弹退出框，再点一次同按钮可关掉（幂等）。但**继续往下就是「设置」和「退出登录」在同一列** |
| **我试过** | 点「更多」→ 弹窗不在 AT-SPI `menu item` 里（`menu.list_items()` 返回空），只能靠截图坐标。弹窗矩形 `+229+733` 高 190，底部到 y=923 |
| **需要你做什么** | **三选一**：<br>① 允许我把危险区改成"y>=900 **且** x>=241"（即只保护会话列表/聊天区的底部，放行侧边栏 y=886–922 的「更多」）；<br>② 你人工点一次「设置」并告诉我设置面板的 AT-SPI 结构，我照结构做（最稳）；<br>③ 直接放弃这 7 项，标记 `infeasible`（`Settings.Log_out` 尤其建议放弃——自动化退出登录价值低、风险高） |

### 2. 设置面板是自绘的，读了也是空

| 项 | 内容 |
|---|---|
| **接口** | `Settings.change_style` / `change_language` / `change_fontsize` / `auto_download_size` / `notification_alert` |
| **Windows 行为** | 通过 UIA 找到下拉框/开关，`select()` / `toggle()` |
| **Linux 现状** | 与 9.7 的聊天信息面板同源问题：微信 4.x 设置面板**自绘**，AT-SPI 只有 frame，没有下拉/开关节点 |
| **卡在哪** | 没有可枚举的控件 → 只能像素定位 → 每个选项的坐标随语言/主题/版本变化，无法稳定 |
| **需要你做什么** | 若第 1 条选了 ②，**顺便把设置面板打开时的 AT-SPI 树导一份给我**；否则建议这 5 项标 `infeasible`（理由：自绘 + 坐标易漂移） |

### 3. 群/好友资料页字段读不到

| 项 | 内容 |
|---|---|
| **接口** | `Contacts.get_groupMembers_info`、`Navigator.open_my_profile`、`Navigator.open_friend_profile`、`Contacts.get_friend_profile` 等资料页类 |
| **Windows 行为** | 打开资料页，读昵称/微信号/地区/备注/共同群聊/群成员列表 |
| **Linux 现状** | `open_chat_info` **能打开**面板，但字段**一个都读不到**（`_labels()` 只拿到主窗口的「搜索/发送/群聊(8)」） |
| **卡在哪** | 面板自绘；`tesseract` 只有 `afr`/`osd`，**无 `chi_sim`**，OCR 这条路已放弃 |
| **需要你做什么** | **三选一**：<br>① 接受"能打开、读不到"，标 `implemented(partial)` 并写明限制；<br>② 允许我装 `tesseract-ocr-chi-sim`（需要 root/apt，且你之前说 OCR 插件是另一个项目——这里指**系统包**，不是插件）；<br>③ 你给别的思路（比如从本地 DB 读？需你确认 DB 路径与加密方式） |

### 4. 群成员/群列表完整性

| 项 | 内容 |
|---|---|
| **接口** | `Contacts.get_groups_info`、`Contacts.get_groupMembers_info` |
| **Windows 行为** | 返回群成员全量列表 |
| **Linux 现状** | 群列表靠通讯录虚拟列表滚动收集，**同名去重**；成员列表完全读不到（见上条） |
| **卡在哪** | 列表虚拟化 + 成员面板自绘 |
| **需要你做什么** | 同第 3 条。另：**你是否接受"群成员读不到"这个终局**？若接受，我把相关 3 项标 `infeasible`，对齐率分母也会相应变化 |

---

## 二、我能做但有已知差异（🟨，你点头我就做）

| # | 接口 | Windows 行为 | Linux 现状/差异 | 需要你做什么 |
|---|---|---|---|---|
| 5 | `Monitor.listen_on_newMessages` 等监听类 | `SetWindowsHookEx` 全局钩子，**事件驱动、零延迟** | 无等价机制，**只能轮询**（默认 1s 间隔，可调）；漏检窗口内快速"来了又读"的消息 | **接受轮询延迟**即可；或指定可接受的间隔下限 |
| 6 | `Tools.is_my_bubble` 消息方向判定 | UIA 读控件布局 | 像素启发式（`BUBBLE_LEFT_WIDTH`），深色/浅色主题阈值不同 | 接受"可能需要按主题调参" |
| 7 | `ColorMatch.*` 朋友圈按钮识别 | Windows 自己也是像素识别 | 同样像素识别，但依赖截图分辨率 | 接受"仅 1600×1000@96dpi 校准过" |
| 8 | `Files.save_chatfiles` / `export_recent_files` | 右键另存 → 标准文件对话框 | GTK 文件对话框，路径输入行为不同；且**聊天文件窗口入口未确认** | 需要我先真机探一次入口（会打开窗口，不发消息） |
| 9 | `Messages.send_file` / `send_image` 大文件 | 直接走 UIA | 走剪贴板粘贴，**大文件可能超时**；已有 `verify` 回读 | 接受"大文件需调大超时" |
| 10 | `Collections.*`（收藏/笔记，5 项 B 级） | 完整读写 | 收藏面板能开，条目能读；**新建/编辑笔记未做** | 确认"笔记只读"是否够用 |
| 11 | `Moments.*`（朋友圈，6 项） | 完整 | 朋友圈列表可开，图片/点赞/评论读取受限 | 确认朋友圈做到哪一步算够 |

---

## 三、我不用你管（🟩，我自己推进）

| # | 项 | 说明 |
|---|---|---|
| 12 | `Tools.activate_chatHistoryList` / `select_chatHistoryList` / `activate_momentsList` | 纯焦点/选中操作，A 级，可确定性验证 |
| 13 | `Navigator.open_note` / `open_chatfiles` / `open_add_friend_panel` / `open_seperate_dialog_window` | 打开类，入口若可定位即可做；我会先探入口，探不到就进本清单 |
| 14 | 单实例锁（`flock`） | 上游 Windows 也没用互斥锁；我按 `$XDG_RUNTIME_DIR/pywechat.lock` 实现，纯本地文件操作，**可确定性验证** |
| 15 | `fix/whitelist-optional` 分支 | 已按你的指示作为普通工作项跟踪，不单开 PR |

---

## 四、C 级 8 项：确认放弃

这 8 项在无头服务器上**物理不可行**，已标 `infeasible`，不计入分母：

| 接口 | 原因 |
|---|---|
| `Call.voice_call` | 无麦克风/扬声器 |
| `Call.video_call` | 无摄像头 |
| `Messages.send_audios_to_friend` | 需录音设备 |
| `utils.process_audios` | 依赖 `sounddevice` 播放录制 |
| `Navigator.open_channels` | 视频号是重 Web 容器（WeChatAppEx），无头下 a11y 不可靠 |
| `Navigator.search_channels` | 同上 |
| `Navigator.open_miniprogram_pane` | 小程序重 Web 容器 |
| `Navigator.search_miniprogram` | 同上 |

**需要你做的**：确认这 8 项"永久放弃"。若你认为其中某项（如视频号）将来可能换部署形态，我把它从 `infeasible` 挪回 `planned`，分母变 141，对齐率会掉到 44%。

---

## 五、汇总：需要你决策的只有 4 个问题

1. **危险区规则**要不要为侧边栏「更多」开口子？（放行 → 解锁 7 项 Settings）
2. **设置/资料面板自绘**：接受"能开不能读"，还是允许装 `chi_sim` 系统包，还是给别的思路？
3. **群成员读不到**是否接受为终局？
4. **C 级 8 项**确认永久放弃？

其余 7 条（🟨）只要你点头"接受差异"，我可以直接做完。
