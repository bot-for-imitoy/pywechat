# B 级偏差登记（Linux vs Windows）

> B 级的含义：**能实现，但做不到和 Windows 一模一样**。
> 每一条都必须写清楚"差在哪、影响多大、怎么缓解"，避免以后把偏差当成 bug 反复排查。
>
> 对应分级见 [`LINUX-PARITY.md`](LINUX-PARITY.md)；机器可读版本见 [`api-surface.json`](api-surface.json)。

## 0. 汇总

B 级共 **77 项**，根因只有 6 类：

| 根因 | 涉及接口数（约） | 本质 |
|---|---|---|
| 1. 没有 `class_name` / UIA 私有属性 | 22 | AT-SPI 不暴露控件内部类名 |
| 2. 列表虚拟化 | 12 | 只渲染可见项，历史要滚 |
| 3. 像素/截图启发式 | 14 | 与 Windows 同源，但依赖主题与 DPI |
| 4. 文件与对话框 | 10 | `CF_HDROP` → `text/uri-list`；`#32770` → GTK portal |
| 5. WebView 容器 | 12 | 朋友圈/公众号/小程序在 Chromium 里 |
| 6. 输入法/快捷键差异 | 7 | XTest 不过输入法；`alt+s` vs `Enter` |

---

## 1. 控件标识能力缺失

### 1.1 `class_name` 不存在

* **Windows**：`mmui::ChatTextItemView` / `mmui::ChatBubbleItemView` 精确区分消息类型。
* **Linux**：AT-SPI 的 `Accessible.GetAttributes()` 返回空字典，**没有类名**。
* **影响**：消息类型只能按 `name` 文本前缀推断（`[图片]`/`[文件]`/`[链接]`…）。
* **偏差**：用户真的发一条以 `[图片]` 开头的纯文本，会被误判为图片。
* **缓解**：`empirical.TYPE_PREFIXES` 集中管理；`Message.raw` 保留原始 name 供回溯；
  误判只影响 `kind` 字段，**不影响正文**。
* **可接受性**：高。跨版本反而更稳（不依赖内部类名）。

### 1.2 `runtime_id` 不存在

* **Windows**：`element_info.runtime_id` 用于列表去重、判断到底/到顶。
* **Linux**：没有该属性，节点只在单次快照内有效。
* **影响**：`pull_messages` / `listen_on_chat` 改按"列表项 name 序列"做 diff。
* **偏差**：连续两条内容完全相同的消息，diff 可能漏计。
* **缓解**：diff 时带序号与位置；必要时加 `ts` 行辅助。
* **可接受性**：中高。

### 1.3 `FullDescription(30159)` 不存在

* **Windows**：侧边栏按钮的 UIA 属性里直接带"`N` 条新消息"。
* **Linux**：AT-SPI 无等价物。
* **影响**：`utils.get_new_message_num` 只能逐项累加。
* **偏差**：折叠会话、免打扰会话的计数口径与 Windows 不同；性能 O(会话数)。
* **缓解**：`empirical.parse_chat_row` 统一解析 `[N条]`；明确排除 `消息免打扰`。
* **可接受性**：中。

---

## 2. 列表虚拟化

* **涉及**：`Messages.pull_messages`、`dump_chat_history`、`Contacts.*`、`Files.save_chatfiles`。
* **Windows**：UIA 的 `runtime_id` + 焦点游走可以直接遍历整个列表。
* **Linux**：只渲染可见项，必须滚动 + 等重绘。
* **偏差**：读长历史需要多次滚动，速度慢；滚动步长与微信版本相关。
* **缓解**：`X11.scroll()` + 固定等待 + 首项/末项变化检测；对调用方暴露 `max_scroll`。
* **可接受性**：中。功能可达，性能差。

---

## 3. 像素/截图启发式

### 3.1 消息方向（`Tools.is_my_bubble`）

* **Windows**：截消息左侧 65px，统计"非背景"像素判断有没有头像。
* **Linux**：同一套逻辑（`empirical.is_self_bubble_from_pixels`），但：
  * 需要 Pillow 或 ffmpeg `rgb24` 解码（当前环境未装 Pillow）；
  * 深色/浅色主题背景色写死在 `BG_DARK` / `BG_LIGHT`；
  * 1600×1000 下一条消息约 937×57，逐像素比较需降采样。
* **偏差**：换主题/换 DPI 后阈值可能需要重标定。
* **缓解**：阈值集中在 `empirical.py`；提供 `PYWEIXIN_BUBBLE_*` 环境覆盖；
  降采样到 1/2 或 1/4 再判定。
* **可接受性**：高（与 Windows 同级精度）。

### 3.2 朋友圈按钮识别（`ColorMatch.*`）

* 同样是像素法，Windows 用 `pyautogui.screenshot`，Linux 用 `ffmpeg x11grab`。
* **偏差**：截图延迟略高；深浅色主题下"绿色"判据需微调。

---

## 4. 文件与文件对话框

### 4.1 发文件

* **Windows**：`CF_HDROP` 写剪贴板 → `Ctrl+V` → `alt+s`。
* **Linux**：X11 对应 `text/uri-list`，但**微信 Linux 是否接受尚未验证**。
* **退路**：点"发送文件" → GTK 文件对话框（xdg-desktop-portal）→ 输入路径 → 回车。
* **偏差**：退路更慢，且依赖 portal 的 a11y 树。
* **可接受性**：中高（有待实测）。

### 4.2 保存文件

* **Windows**：`#32770` 原生对话框 + `ToolbarWindow32` 路径栏。
* **Linux**：GTK portal 对话框，控件结构完全不同。
* **偏差**：`utils.NativeChooseFolder` 必须重写，不能复用坐标。

---

## 5. WebView 容器

* **涉及**：朋友圈、公众号、搜一搜、视频号、小程序、收藏里的文章。
* **本质**：内容由 `WeChatAppEx`（内嵌 Chromium）渲染。
* **偏差**：
  * 不加 `--force-renderer-accessibility` 时几乎拿不到 a11y 树；
  * 加了之后树也偏"网页语义"，与 Qt 控件语义不一致；
  * 无头下视频/大图渲染慢。
* **缓解**：朋友圈走"列表项文本 + 截图 + OCR 兜底"；视频号/小程序判为 C 级。
* **可接受性**：朋友圈中；视频号/小程序不可接受，已列 C。

---

## 6. 输入法、快捷键、多语言

### 6.1 输入法

* XTest 注入的按键**不经过输入法**（ibus/fcitx），因此：
  * 中文必须走剪贴板粘贴；
  * `xdotool type` 的中文是 keysym 重映射，长文本易丢字。
* **偏差**：无法触发输入法的联想/候选，`@` mention 只能靠逐字输入。

### 6.2 快捷键

| 动作 | Windows | Linux（实测） |
|---|---|---|
| 发送 | `alt+s` | `Enter` |
| 换行 | `shift+enter` | 待测 |
| 搜索 | `ctrl+f` | 待测 |

* **偏差**：所有依赖快捷键的地方必须按平台分支，不能共用常量。
* **缓解**：快捷键集中在 `empirical.py`（TODO：S1 补 `SHORTCUTS` 表）。

### 6.3 多语言

* `GlobalConfig.language` 依赖 `WeChatAppEx --lang=`，与 Windows 同源，通常可用。
* **偏差**：登录窗口期 `WeChatAppEx` 的 renderer 未起，探测会失败并回退"简体中文"。
* **缓解**：`Uielements` 的三套选择器表已按语言区分；回退时打 warning。

---

## 6.4 `check_new_messages` 默认不打开会话

* **Windows**：逐会话打开、拉取正文，返回 ``{好友: pull_messages 结果}``。
* **Linux**：`open_chat=False` 是默认值，返回 ``{会话名: 未读数}``，**不点击任何会话**；
  传 `open_chat=True` 才逐个打开，且受 AllowList 约束（名单外跳过并写审计）。
* **理由**：默认行为必须"只读"。打开会话会切换 UI、可能触发已读回执，
  在无人值守场景下属于副作用。
* **可接受性**：高（需要正文时显式打开即可）。

## 6.5 `find_friend_in_SessionList` 返回值

* **Windows**：`(is_find, main_window)`，第二项是窗口对象。
* **Linux**：`(is_find, ChatRow | None)`，第二项是该会话的解析结果（含未读数/预览）。
* **理由**：Linux 侧"窗口对象"没有额外信息，而 `ChatRow` 对调用方更有用。
* **影响**：按 Windows 写法解包第二项并当窗口用的代码需要调整。
* **可接受性**：中（因此从 A 级下调为 B 级）。

## 6.6 媒体发送：剪贴板路径未经真机验证

* **Windows**：`CF_HDROP`（文件）/ `CF_DIB`（图片）写剪贴板 → `Ctrl+V` → `alt+s`。
* **Linux**：文件写 `text/uri-list`、PNG 写 `image/png` → `Ctrl+V` → `Enter`。
* **偏差**：**微信 Linux 是否接受 `text/uri-list` 尚未真机验证**。
  不接受时的现象是"粘贴后聊天框里什么都没有"，代码会在回读阶段抛
  `MediaSendError` 并提示改用 `strategy="dialog"`。
* **备选**：`strategy="dialog"` 走工具栏「发送文件」按钮 + GTK portal 对话框，
  这条路径同样未真机验证，且依赖 portal 的 a11y 树。
* **剪贴板副作用**：借剪贴板前后会保存/恢复；**只有原本是文本才能完整恢复**，
  原本是图片/文件时只能记录 TARGETS，无法复原（`ClipboardSnapshot.restorable=False`）。
* **可接受性**：中（等真机许可后确认）。

## 6.7 右键菜单与弹层依赖文案

* 引用/转发/@ 都要在弹层里按**文案**找条目：
  `empirical.MENU_QUOTE` / `MENU_FORWARD` / `MENU_SEND` / `MENTION_ALL`。
* **偏差**：微信改文案（尤其小版本）会让匹配失败；失败时抛
  `ActionError(kind="menu_missing")` / `MentionNotFound`，不会误点。
* **缓解**：文案集中在 `empirical.py`；匹配采用"精确 → 前缀"两级。
* **可接受性**：中高。

## 6.8 @ 弹层依赖逐字输入

* 微信的 mention 弹层由**按键**触发，剪贴板粘贴不弹。
* 因此 `send_at` 用 `xdotool type` 逐字输入成员名前缀；输入法不会介入（XTest 层）。
* **偏差**：名字里有空格/emoji 时只能匹配第一个空格前的部分
  （与 Windows `utils.At` 的限制相同）。
* **失败保护**：弹层里找不到成员时，按 `BackSpace` 撤回已输入内容再抛
  `MentionNotFound`，**不会把半截 `@xxx` 发出去**。

## 6.9 转发只支持文本

* `forward_message` 是基于右键菜单 + 选择器的 Linux 扩展（Windows 4.x 本来没有转发 API）。
* **偏差**：只转发文本消息；图片/文件转发未实现。
* **可接受性**：中（按需再扩展）。

## 6.10 虚拟列表：只能"滚动采集"，且必须每次重新解析

* **Windows**：UIA 的 `runtime_id` + 焦点游走，可以直接遍历。
* **Linux**：只能滚动 + 重绘后重读；而且**不能持有元素**——`LinuxElement`
  绑定的是当时那份快照，滚动后读到的还是旧一屏。必须持有**定位器**
  （`LinuxWindowSpecification`）并在每次读取时 `resolve()`。
* **偏差**：
  * 通讯录按"名称"去重，**同名联系人会被合并**（Windows 也这样，文档里明说
    "同名的好友只保留一个"）；
  * 每屏行数受窗口高度影响；步长（滚轮格数）需要按窗口大小调；
  * 采到的是"当前渲染过"的条目，极快滚动可能跳过（靠 `no_new` 判定兜底）。
* **实测**：1600×1000、窗口 1240×880 时，通讯录每屏 16-17 行，滚 3 格约翻一屏。

## 6.11 通讯录分区需要点击展开

* 分区头（`群聊2` / `联系人275`）是可点击的折叠头，收起时后面直接跟下一个分区头。
* **偏差**：`get_groups_info` 会**点击分区头**展开——这是导航动作，不是发送；
  但仍会改变 UI 状态。已在该方法 docstring 注明。

## 6.12 登录判定不能只看「会话」列表

* 切到通讯录/朋友圈后「会话」列表会消失，早期实现会误判"未登录"。
* **修正**：现在判定为"主窗口存在 且（有会话列表 或 有侧边栏通讯录按钮）"。
* 这条不是偏差而是 bug 修复，记录在此避免以后又改回去。

## 6.13 公众号与服务号在 Linux 上是同一个分区

* **Windows**：通讯录里「公众号」「服务号」是两个独立分区，两个方法各取其一。
* **Linux**：客户端把两者合并成一个表头 `公众号、服务号36`。
* **偏差**：`get_offAcc_info()` 与 `get_serAcc_info()` **返回同一份列表**，
  无法区分某个条目是公众号还是服务号。
* **可接受性**：中（这是客户端设计差异，不是实现缺陷）。

## 6.14 分区采集受"同名去重"与屏数限制

* 通讯录按名称去重（与 Windows 一致，"同名的好友只保留一个"），所以
  实采数可能少于表头声明数：实测 13 → 11、36 → 32。
* `联系人` 分区有 275 条，原型默认只滚 6 屏（约 17-50 条），**不是全量**。
* 需要全量时把 `max_screens` 调大，并接受耗时线性增长。

## 6.15 通讯录管理窗口的入口不可读

* `get_recent_groups` / `get_tags` 需要打开「通讯录管理」窗口。
* **实测**：通讯录页头部那个按钮的 AT-SPI 名称是空字符串，点击后没有出现可读的
  菜单或新窗口 —— 无法在不硬猜坐标的前提下稳定进入。
* **结论**：这两项暂不实现，等有明确授权（例如允许点击无标签按钮 / 允许截图定位）。

## 6.16 搜索只搜不点

* **Windows**：`search_chat_history` 会遍历搜索结果并打开对应聊天记录。
* **Linux**：只返回**可见结果列表**，**不点开任何结果**（点开等于擅自打开会话）。
* **偏差**：调用方拿到的是"结果条目"，不是"聊天记录详情"。
* **安全**：输入前校验焦点（名字 + 矩形包含），确认不了就放弃；不按回车。

## 6.17 历史时间戳解析偏保守

* 只认"正文末尾的完整时间戳"（`20:20` / `昨天 08:08` / `11月20日 10:00` 等），
  且要求时间戳前不是数字或冒号。
* **偏差**：`… 20:27:59`（带秒）这类格式不会被识别，返回 `'未知'`。
* **理由**：宁可标"未知"，也不要把 `20:27:59` 截成 `27:59` 这种假时间戳。

## 6.18 本地导出：先清单、后复制、必须给目标

* **Windows**：`export_wxfiles(year, month, target_folder)` 也是读磁盘，但默认会直接拷。
* **Linux**：默认 `dry_run=True`（只出清单）；`target_folder` 必填；
  清单阶段校验 `max_files`（默认 2000）/ `max_bytes`（默认 2 GiB），**超限不拷任何文件**；
  拒绝目标位于微信数据目录内或其上级。
* **偏差**：默认不拷，调用方必须显式 `dry_run=False` 才会落盘。

## 6.19 `find_Popover` 是启发式

* 没有"浮层"这个 AT-SPI 角色，只能按"可见 + 角色 ∈ {list, menu, frame, dialog}
  + 面积小于主窗口一半 + 不是主界面的常驻列表"来猜。
* **实测踩坑**：第一版把「会话」列表当成了浮层 —— 所以现在显式排除
  会话/消息/通讯录三个常驻列表名。
* **可接受性**：中（找不到时返回 None，不会误点）。

## 7. 其它

| 项 | 偏差 |
|---|---|
| `Tools.get_weixin_hwnd` | 返回 X11 window id，不是 Win32 HWND；语义等价但类型不同，不能喂给 win32 API |
| `Tools.move_window_to_center` | 裸 Xvfb 无窗口管理器，只能 `xdotool` 摆位，无"居中"语义保证 |
| `Navigator.open_weixin` 的 `is_maximize` | 依赖 EWMH，裸 Xvfb 下去窗口管理器时无效（S1 补） |
| 波特率/音量 | `pactl` 替代 `pycaw`；无桌面音频时无意义 |

---

## 8. 维护约定

新增 B 级实现时，**必须**同步做三件事：

1. 在 `docs/DEVIATIONS.md` 加一节，写清"差在哪、影响、缓解"；
2. 在 `scripts/gen_registry.py` 的 `OVERRIDES` 里补 `note`（会进 `api-surface.json`）；
3. 在 `tests/` 里补一条能证明"偏差可接受"的测试（例如像素判定的固定样本）。
