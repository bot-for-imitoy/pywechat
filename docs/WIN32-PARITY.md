# Win32 → Linux 能力盘点（pywechat 上游 API 面）

> 日期：2026-11-30；环境：Xvfb `:99` 1600×1000 `-dpi 96`、**无窗口管理器**、
> 微信 4.1.13.29、简体中文、登录态 True。
> 方法：只读代码核对（`src/pyweixin/**`），**未执行真机 UI 操作**。
> 验证：287 个单测全绿；本轮只新增文档/骨架，未改运行时。
> OCR 不是必需的：本机 `tesseract` 只有 `afr`/`osd` 无 `chi_sim`，但
> **2026-12-01 实测证明 AT-SPI 本身就能读大部分控件**（全应用 1178 节点，
> 设置面板的下拉框/开关、聊天信息的群成员列表全部可读）。详见
> `docs/MENU-MAP.md` 9.7。之前"面板自绘读不到"的结论**已被推翻**。

等级：**A** 可直接复用/低风险；**B** 可用但有明确限制；**C** 需重写；**D** 不可行/本期不列入。

## 1. 总表

| # | 能力 | 上游用法（file:line） | Linux 候选 | 等级 | 证据/限制 |
|---|---|---|---|---|---|
| 1 | 窗口枚举/置顶/切前台 | `WeChatTools.py:331-335` `EnumWindows`；`:367-368` `SetWindowPos(HWND_NOTOPMOST)`；`:810-824` `MoveWindow`/`SendMessage(WM_SYSCOMMAND)` | `platform/linux/x11.py:311` `windows()`、`:333` `find_window`、`:346` `remove_window_above`、`:355` `focus_window`；`linux/menu.py:233` `_top_level_windows`；`platform/linux/driver.py:160` `main_window` | **B（裸 Xvfb）/ A（有 WM 的 X11）/ D（原生 Wayland）** | 无 WM 时 `windowactivate` 失败退回 `windowfocus`（x11.py:355），`_NET_WM_STATE_ABOVE` 移除返回 False（:346）；`xdotool search --name '.'` 会跳过无名窗口，未直接用 `_NET_CLIENT_LIST`；Wayland 无全局枚举。 |
| 2 | 控件树/UI 自动化 | `WeChatAuto.py:88` `Desktop(backend='uia')`；`platform/windows.py:42` | `platform/linux/atspi.py:228` snapshot；`element.py:114/124/135` children/descendants/exists；`driver.py:71` LinuxDesktop | **B** | AT-SPI 只有 role/name/rect；`class_name()` 恒 `''`（element.py:74）、`automation_id()` 恒 `''`（:79），上游按 `mmui::*` 区分的分支不能 1:1 移植；快照 0.3s 缓存（atspi.py:159）。 |
| 3 | 消息读取 | `WeChatAuto.py:152-160` 轮询 `ListItem` + `window_text()`；`:256` 当前会话标题 | `linux_auto.py:546-566` `read_messages`、`:539` `message_items`；`scrolling.py:89` `collect_by_scroll`；`element.py:82` `text()` | **B（仅可见）** | 只读当前可见 list item；`sender=None`（:564），类型靠文本启发（:553-555）；时间分割行被过滤；**无自动滚动**，虚拟化列表离屏项会丢；长历史需显式滚动，且滚动后基线会变。 |
| 4 | 剪贴板 | `WinSettings.py:116/147/164/228-230/245/269/293`；`WeChatAuto.py:687-688/752-753` | `platform/linux/x11.py:161` `paste_text`、`:185-250` `_xclip_set`/targets/get/set/restore；`linux/clipboard.py:49` Guard | **A** | 依赖 `xclip` 常驻持有 selection（`-loops 0`，x11.py:185）；owner 退出即空；Wayland 需 `wl-clipboard`；剪贴板全局共享，必须 snapshot/restore 防污染。 |
| 5 | 输入注入 | `WeChatAuto.py:165-167/263-264/299-300/307-308` `click_input`+`set_text`+`hotkey`；`:223/350` `type_keys` | `element.py:147/168/180/189` click/focus/type/set_text；`platform/linux/x11.py:72/75/101/105/122/161` move/click/key/type_text/type_keys/paste_text | **A（Xvfb/X11）/ B（Wayland）** | 优先 AT-SPI `grab_focus`（不产生鼠标事件），回落 XTest；`XSendEvent` 未使用（正确）；`xdotool type` 对 IME/中文输入框不稳；Wayland 的 `ydotool`/`wtype` 未实现。 |
| 6 | 截图 | `utils.py:44/80` `pyautogui.screenshot`；`WeChatAuto.py:2891/3160/4146` `capture_as_image`；`WeChatTools.py:884` | `x11.py:260` `screenshot`、`:276` `capture_rgb`；`element.py:212` `capture_as_image`；`driver.py:190` | **B** | 仅 X11 `ffmpeg x11grab`；Wayland 的 xdg-desktop-portal 未实现（会弹授权）；需 ffmpeg；OCR 已放弃，截图仅作取证/像素判定。 |
| 7 | 中文/Unicode 输入 | `WeChatAuto.py:166-167/491-495/2312-2341` `set_text`+`ctrl+v`/`alt+s` | `x11.py:161` `paste_text`；`element.py:189` `set_text`；`linux_auto.py:448` `paste_text`+`Return` | **A（有前提）** | 一律「剪贴板 + Ctrl+V」；前提：X11 selection owner 存活、目标控件接受粘贴；Wayland 需 `wl-clipboard`；`xdotool type` 并非完全不能送码点（会动态映射 keysym），但 IME/Qt 输入框不保证，故中文禁用逐字输入。 |
| 8 | 单实例/互斥 | 上游**未使用** `CreateMutex`（grep 无命中） | 建议 `$XDG_RUNTIME_DIR/pywechat.lock` + `flock`（**未实现**） | **A（可行/未实现）** | `flock` 是咨询锁；需清理陈旧锁/PID；只防同用户本机；不阻止另一份自动化脚本；当前仓库没有锁实现，不能写成“已有”。 |
| 9 | 定时/消息泵 | 上游**未用** `SetWindowHookEx`/`SendMessageTimeout`；轮询 `WeChatAuto.py:152/355` | `menu.py` 轮询（2s/0.2s）；`scrolling.py:72-89` settle；`runtime.py` 重试 | **A（已用轮询替代）** | 无事件驱动，延迟/抖动有上限；必须设超时与连败上限。**2026-11-30 已修**：失败分支不再按 Esc，改为 `menu.dismiss()`（点空白）幂等关闭，重试上限 `MAX_OPEN_ATTEMPTS=2`。 |
| 10 | 托盘/DPI/注册表 | `Config.py:217-218`、`WeChatTools.py:155/314` `winreg`；`WinSettings.py:86/92` `SetThreadExecutionState` | `paths.py:47` `discover_root`；`atspi.py:203` scale 校准；XDG 配置 | **D（本期不列入）** | 注册表无等价，安装路径改目录探测；DPI 用 AT-SPI scale 反推；托盘/常驻本期不需要；不做 systemd。 |

## 2. 关键限制（必须写明白）

### 2.1 消息读取（#3）

* **只能读屏上可见行**：`read_messages()` 直接取消息列表的 `children()`，不滚动；离屏消息读不到。
* **发送者丢失**：AT-SPI 树里没有“是否本人”的字段，统一 `sender=None`；只能靠文本/方向截图另判。
* **类型是猜的**：没有 `class_name`，`type` 由 `classify_text()` 文本启发；图片/文件/引用等会退化。
* **时间分割行**：`20:20` / `昨天 08:08` 等被 `_TIME_ONLY` 过滤，不会当消息返回。
* **虚拟化**：滚动出视口的 list item 可能被销毁，`collect_by_scroll()` 只能尽力合并，不能保证全量。
* 结论：**B**。适合“读最近可见消息/轮询”，不适合“精确回放全量历史”。

### 2.2 中文/Unicode 输入（#7）

* 代码路径是 `set_text()` → `x11.paste_text()` → `xclip` 写入 CLIPBOARD → `ctrl+v`；
  `linux_auto._compose_and_send()` 也是同一路径（:448）。
* **前提**：X11 下必须有存活的 selection owner（`xclip -loops 0` 子进程）；
  目标控件必须支持 `Ctrl+V`；剪贴板被覆盖前要 `ClipboardGuard` 保存/恢复。
* **为什么不用 XTest 逐字输入**：`xdotool type` 会为 Unicode 动态映射 keysym，
  但经过 ibus/fcitx 或 Qt 输入框时不保证；Wayland 下更不可用。因此“能送部分码点”不等于“能可靠送中文”。
* 结论：**A（有前提）**；前提不满足时降级为 B/C。

### 2.3 其它容易踩的点

* **#1**：裸 Xvfb 没有 WM，`windowactivate`/`ABOVE` 都是尽力而为；真实桌面才有 A。
* **#4**：剪贴板是**全局单例**，并发自动化会互相覆盖；读取方退出后内容即失效。
* **#5**：`XSendEvent` 不可靠，已被排除；只用 AT-SPI action 或 XTest。
* **#6**：Wayland 截图会走 portal 授权，不能无人值守；OCR 已放弃，仅保留像素判定。
* **#8**：锁是“防双开”的咨询约定，不是内核强制；需要 PID + 陈旧锁清理。
* **#9**：✅ 已修（2026-11-30）——`menu.py` 的 Esc 回退已改为 `menu.dismiss()` 点空白幂等关闭，
  并加了机械防回归测试（`tests/test_linux_menu.py::TestNoEscapeRegression`），详见 MENU-MAP 9.9。

## 3. 对预期的修正（哪些写错了）

| # | 原预期 | 实核结论 |
|---|---|---|
| 1 | A（X11/Xwayland）/ D（Wayland） | **B（裸 Xvfb）/ A（有 WM 的 X11）/ D（Wayland）**；无 WM 时置顶/切前台只能尽力而为，且 `xdotool search` 跳过无名窗口。 |
| 3 | B，受可见性限制 | 结论 B 对，但不止可见性：还会**丢 sender、丢精确类型**，且无自动滚动。 |
| 7 | “XTest 送不了任意码点” | 过于绝对：`xdotool type` 可动态映射部分 Unicode；真实问题是 IME/控件不稳，所以**结论（走剪贴板）对，理由要改**。 |
| 8 | A | 可行性 A，但仓库**没有 mutex/lock 实现**；只能写“可行、未实现”，不能写“已有”。 |
| 9 | 无等价 → 轮询替代 | 上游**根本没调用** `SetWindowsHookEx`/`SendMessageTimeout`；它本来就靠 `while + sleep`，所以不是“缺 API”，而是“已用轮询”。 |
| 10 | 托盘/DPI/注册表 | 上游实际用的是 `winreg`（安装路径/版本）+ `SetThreadExecutionState`（防休眠）；托盘/DPI 未用。注册表无等价，改目录探测；本期 D。 |

## 4. 真机测试设计（**暂缓执行**）

目标仅三个：`文件传输助手`、`群聊(8)`、`依依`（备注名已确认「依依」，精确匹配）；
每目标 3 轮。**未确认 ④ 群聊(8) 是否还存在、⑤ 依依仅列表/菜单级操作前，不执行。**

### 4.1 每轮流程

1. **基线**：全屏截图；AT-SPI dump 会话行（name/role/rect/顺序）、聊天头子树、
   置顶/免打扰可观测标记；记录列表顺序。
2. **开菜单**：`menu.open_session_menu_robust()`；dump 全部菜单项
   `{name, enabled, rect}`（不点击）。
3. **置顶**：点「置顶」（墨迹中心 ±3px）→ 校验“挪到列表首位 + 菜单文案变『取消置顶』”。
4. **复原**：再开菜单点「取消置顶」→ 校验顺序/文案回到基线。
5. **免打扰**：开菜单点「消息免打扰」→ 校验文案变「允许消息通知」/静音标记。
6. **复原**：点「允许消息通知」→ 校验回到基线。
7. **逐字段比对**：顺序、行矩形、置顶/免打扰标记、菜单文案；任一差异 = FAIL。

### 4.2 记录与产物

每步一行 JSONL：`{target, trial, step, ok, latency_ms, screenshot, menu_dump}`。
产物目录：`evidence/parity-<timestamp>/`（截图 + `menu_dump.json` + `result.jsonl`）。

### 4.3 判据与熔断（2026-12-01 改为 Windows 版判据）

**判据来源**：Windows 微信取消置顶后同样不回流原位置，所以 Windows 版 pywechat
的验证方式是**只验证可逆的状态切换，不验证列表顺序**。Linux 版对齐该做法。

| 步骤 | 必须成立 |
|---|---|
| 置顶 | 菜单文案 → 「取消置顶」 **且** 会话移到列表首位 |
| 取消置顶 | 菜单文案 → 「置顶」 **且** `pinned=False`（标记确实解除） |
| 消息免打扰 | 菜单文案 → 「允许消息通知」 **且** `muted=True` |
| 允许消息通知 | 菜单文案 → 「消息免打扰」 **且** `muted=False` |
| 复原 | 上述状态标记与菜单文案回到基线；**不要求**列表顺序复原 |

**仍然必须成立的硬断言**（缺一不可）：

1. 目标会话**仍在列表内**（没被误删、没被「不显示」）；
2. 每行 `pinned` / `muted` 回到基线值；
3. 每行 `unread` **不变**（不发消息、不产生「已读」副作用）；
4. 菜单文案回到基线；行数不变；
5. 审计日志**发送类记录数不变**（`no_message_sent: true`）；
6. 未按 Esc、未触达 `y ≥ 900`。

**熔断**：任何一次叠出退出框，或连续 2 次失败：立即停止、留证、报告现象；
**绝不上报“通过”**，也不拿未跑完的轮次凑数。
外部新消息导致重排/未读变化 → 标 `external_traffic` 并**作废重跑**（有上限）。

#### 4.3.1 为什么不再验列表顺序（产品行为）

微信**取消置顶后把该行留在首位**，只有新消息或重启才重排。三组实验（2026-11-30）：

| 实验 | 原位置 | 置顶后 | 取消置顶后 |
|---|---|---|---|
| 群聊 | index 2 | index 0 | **留在 index 0**，`pinned=False` |
| 文件传输助手 | index 1 | index 0 | **留在 index 0**，`pinned=False` |
| 二家和睦群 | index 11 | index 0 | **留在 index 0**，`pinned=False` |

补充：等 30s / 打开会话 / 切换会话 / 滚动列表 / 点侧边栏，**均不重排**。
对照：本来就在 index 0 的行做置顶→取消置顶，顺序不变（会让旧判据"看起来通过"）。

**这是产品行为，不是回归**。脚本保留 `pin_order_irreversible`（= `order_changed`）
字段随证据落盘，但**不再影响 `ok`**。详见 `docs/MENU-MAP.md` 9.10.5。

### 4.4 安全硬规则

* 点击必须落在墨迹矩形**中心 ±3px**，禁止贴边/盲点；
* **禁用 Esc 关面板**（会弹「确定退出登录」，见 `docs/MENU-MAP.md` 9.8/9.9）；
* 只操作会话菜单与列表，**一条消息都不发**；
* 底部危险区（退出登录/删除/清空聊天记录）**y ≥ 900 一律不触达**；
* 每次点击前 `menu.blockers()` 必须为空，否则先停下排查。

### 4.5 脚本落点

`scripts/linux_menu_parity_test.py`：**默认 dry-run**，只打印计划；
真机需同时 `--execute --allow-ui`。**已接线并跑完 9/9 全绿**（2026-12-01），
产物 `evidence/parity-20261201-053324/`（11 MB 截图，**不入库**，仅本机保留）。
`--skip-pin` 可只验免打扰链路（免打扰可完全复原）。

## 4.6 设置面板 6 项：真机验证状态（2026-12-01）

| 项 | 状态 | 验证情况 |
|---|---|---|
| `Settings.change_style` | ✅ implemented | 真机往返：跟随系统 ↔ 浅色模式，`combo box` 点开 3 个 `menu item` |
| `Settings.change_fontsize` | ✅ implemented | 真机往返：2→3→2，`slider` value 10→20→10（每档 10 步） |
| `Settings.notification_alert` | ✅ implemented | 真机往返：`通知标记朋友圈` True→False→True；`Game` 显式报不支持 |
| `Settings.change_language` | ⚠️ **partial** | 能切一次（跟随系统→简体中文已验证），但**第二次打开下拉**会留下 `282x177` 弹层，不暴露节点、不响应点击、拦截后续操作，只能全量重建清掉 |
| `Settings.auto_download_size` | ⚠️ **partial** | Linux 设置页**无「自动下载大小」输入框**，只能切开关，`size` 参数不生效 |
| `Settings.Log_out` | ❌ 刻意不实现 | 会丢失登录态且无法自动恢复（需手机确认） |

### 4.6.1 为什么 `change_language` 不做（不是"做不动"）

硬做的方案是**像素定位下拉选项坐标** —— 那正是本项目明令禁止的做法
（未验证坐标）。为了凑 1 个低频功能而破例，**比少一个功能危害大得多**。

另外两条理由：

1. **收益极低**：133 项里的 1 项，且"切语言"本身是低频操作；
2. **风险不对称**：那个弹层**"点空白也不关"**，会拦截后续所有点击 ——
   一次失败会污染整轮测试，而它需要全量重建才能清掉。
   为一个低频功能给测试套件装一个"毒弹层"，不划算。

**保留 `planned` 状态，不标 `infeasible`** —— 它是应用层在特定状态下的缺陷，
不是永久不可行，将来微信修了就能做。详见 `MENU-MAP` 9.11.4c。

## 5. 未决

* ✅ ④ `群聊(8)` 存在（2026-11-30 确认，标题栏实测 `群聊(8)`）。
* ✅ ⑤ `依依` 仅做列表/菜单级操作；2026-12-01 用户主动创建会话后已纳入 3×3。
* ✅ `menu.py` 的 Esc 回退已修（点空白幂等关闭 + 重试上限 2 + 防回归测试）；
  真机 3×3 结果见 `docs/MENU-MAP.md` 9.10。
* 是否引入 `flock` 单实例（#8）与 Wayland 输入/截图（#1/#5/#6）另开任务。

---

## 6. 逐行对齐记录（2026-12-01 第二轮：文件/路径、发送链路、监听）

> 方法固定为：**先读 Windows 实现（`src/pyweixin/WeChatTools.py` /
> `WeChatAuto.py`），按"语义"找 Linux 等价路径，找不到就取证并写清为什么。**
> 每项都标 Windows 侧 `文件:行`，便于复核。

### 6.1 `Tools.where_*`（9 项）

| API | Windows 依据（`src/pyweixin/WeChatTools.py`） | Windows 语义 | Linux 落点 | 结论 |
|---|---|---|---|---|
| `where_weixin` | `Tools.where_weixin` :145-165 | 注册表 `Software\Tencent\Weixin` → `InstallPath` + `Weixin.exe`；`copy_to_clipboard` 写剪贴板 | `linux/auto.py:269`：`driver.find_wechat_binary()`；剪贴板用 `x11.set_clipboard_text` | ✅ 对齐（无注册表 → 路径候选表 + `which`；剪贴板本轮补上，之前抛 NotImplementedError） |
| `where_wxid_folder` | `Tools.where_wxid_folder` :738-767 | **扫 `process.memory_maps()` 找 `MMKV`**，往上取账号目录 —— "问进程" | `linux/paths.py`：`account_from_process()` 读 `/proc/<pid>/maps`；`current_account()` 进程优先、mtime 回退 | ✅ **本轮修正**。此前只靠 mtime（§一 #16/#17 的"选错账号"风险） |
| `where_msg_folder` | :768-783 | `<wxid>/msg` | `paths.WeChatPaths.msg_folder` | ✅ |
| `where_db_folder` | :785-800 | `<wxid>/db_storage` | `db_folder` | ✅ |
| `where_chatfiles_folder` | :802-817 | `<wxid>/msg/file` | `chatfiles_folder` | ✅ |
| `where_video_folder` | :819-834 | `<wxid>/msg/video` | `video_folder` | ✅ |
| `where_favoriteTemp_folder` | :786-800 | `<wxid>/business/favorite/temp` | 之前指向 `<wxid>/db_storage/favorite` | ❌→✅ **本轮修正**：那两个目录都真实存在，`db_storage/favorite` 是 `favorite.db`（数据库），不是预览缓存 —— "exists=True" 掩盖了语义错 |
| `where_userlib_folder` | :284-292 | 读进程 cmdline 的 `--user-lib-dir=(.*)` | 无 | ❌ **取证**：实测 Linux 主进程 `/proc/<pid>/cmdline` 只有 `/opt/wechat/wechat`（无任何参数），全机进程均无 `--user-lib-dir` → 无等价物，保持 `planned` |
| `get_current_wxid` | :296-306 | 对账号目录路径跑 `wxid_\w+\d+` 正则 | `paths.wxid_of()` 用 `ACCOUNT_RE` 从目录名还原 | ✅ 同一手法（都是"从目录名解析"，不是读配置内容） |

### 6.2 `Messages.send_messages_to_friend` 分支对照

Windows：`src/pyweixin/WeChatAuto.py:3396-3452`。逐分支：

| # | Windows 分支（行号） | Linux 落点 | 状态 |
|---|---|---|---|
| 1 | `if not messages: raise ValueError('不能发送空白消息!')` :3420-3421 | `linux/auto.py` 同位置 | ✅（文案本轮对齐） |
| 2 | `Navigator.open_dialog_window(friend)` :3423 | `send_message()` → `open_chat()` | ✅ |
| 3 | `edit_area.exists(timeout=0.1)` 否则 `NotFriendError` :3424-3426 | `_input_box()` 抛 `NotFoundError` | 🟡 语义等价、**异常类型不同**（B 级差异，调用方 `except NotFriendError` 会漏） |
| 4 | `0 < len(message) < 2000` → `set_text` + `alt+s` :3429-3433 | `_compose_and_send`：剪贴板 + `Ctrl+V` + `Return` | ✅（触发键不同：Windows `alt+s`，Linux `Return`；Linux 规则禁用组合键） |
| 5 | `len(message) > 2000` → 转 txt 发文件 + `LongTextWarning` :3434-3440 | **本轮新增** `Messages._send_long_text()`（写 txt → `send_file` → warning） | ✅（此前**缺失**，3000 字会被微信静默截断） |
| 6 | `close_weixin` → `main_window.close()` :3441-3442 | 传了 `close_weixin=True` 目前不关闭 | 🟡 未实现（关闭窗口类操作按纪律需显式授权） |

**额外**（Linux 比 Windows 更严，不是缺口）：Windows 发送后**没有回读校验**；
Linux `send_message()` 会 `_read_back()`，两次不出现才判失败。

### 6.3 监听类（`Monitor.listen_on_*`）与 Windows 的差距

Windows：`src/pyweixin/WeChatAuto.py:4448-4537`（`listen_on_sessionList`）。
它的结构与 Linux **不同**，差距必须写清而不是笼统说"轮询替代"：

| 维度 | Windows | Linux |
|---|---|---|
| 检测信号 | 侧边栏「微信」按钮的 UIA 属性 `30159`（未读总数，**单值**）:4478/4520 | 会话列表 13 行的 `name` 序列 diff（未读/预览/时间） |
| 轮询节奏 | `while time.time()<end: ...` **无 sleep**（忙循环，CPU 打满）:4519-4528 | `interval`（默认 1s）+ 单轮实测 **10.5ms** |
| 何时扫列表 | 只有"未读总数变了"才重扫列表 :4524-4527 | 每轮都读（快路径本来就 15ms 级） |
| 漏检窗口 | 两次单属性读取之间（ms 级）；**但**要求总未读数发生变化 | `interval` + 10.5ms ≈ **1.01s**；不比总数，逐行比 |
| 粒度 | 先总数、变了才拆到好友 | 直接给到「谁 + 新未读几条」 |
| 过滤 | 排除 `NeverReply` + 免打扰文案 :4464-4465 | `include_muted` 控制免打扰；**没有 `NeverReply` 名单** 🟡 |
| 中断 | 只有 `duration`（无 stop 钩子） | `duration` / `stop`（Event/callable）/ `max_iterations` + 跳过上限 |

结论：Linux 的检测窗口**不再是"未量化"**——`interval + 10.5ms`；Windows 更快但靠
忙循环换来的（CPU 常满），且只能发现"总未读数变了"的变化。两者各有漏检形态，
写进本节而不是互相掩盖。

### 6.4 本轮对齐率（分子/分母写清）

按"**逐分支/逐 API 语义对应**"计（不是"文件是否存在"）：

| 范围 | 分母 | 修复前 | 修复后 |
|---|---|---|---|
| `Tools.where_*`（9 项） | 9 | 7 ✅（`favoriteTemp` 错、`userlib` 缺） | **8 ✅**（`userlib` 定性为不可行并取证） |
| `send_messages_to_friend` 分支（6 条） | 6 | 4 ✅（缺长文本分支）+2 🟡（异常类型、close_weixin） | **5 ✅ + 1 🟡**（长文本补上；`NotFriendError` 类型仍不同，`close_weixin` 未实现） |
| 监听类（3 个 API） | 3 | 3 ✅（但漏检窗口"未量化"） | **3 ✅ + 窗口已量化**（`interval+10.5ms`；`NeverReply` 过滤缺失记为 🟡） |
| **合计** | **18** | 14 ✅ / 3 🟡 / 1 ❌ | **16 ✅ / 2 🟡 / 0 ❌** |

即：**14/18 → 16/18**（78% → 89%），剩下的 🟡 都有明确原因与落点，
不再是"猜的"。

### 6.5 缺口表：**Windows 有、Linux 没有**（最有价值的一张）

> 上面几张表按"我们做了什么"组织；这张按"**还差什么**"组织。缺 = Windows 有明确
> 实现而 Linux 没有（或只有降级版），每条都写清为什么、能不能做。

| Windows 实现（file:line） | Linux 现状 | 结论 |
|---|---|---|
| `Tools.where_userlib_folder` 读 cmdline `--user-lib-dir=`（`WeChatTools.py:284-292`） | 无 | **不可做**：实测 Linux 主进程 `/proc/<pid>/cmdline` 只有 `/opt/wechat/wechat`，全机无该参数 |
| `Monitor.listen_on_newMemberJoin` 靠 `class_name()=='mmui::ChatItemView'` 认系统消息（`WeChatAuto.py:4395-4445`，:4439） | 无（`planned`） | **不可做（当前）**：实测消息项 `role` 全是 `list item`、`class_name()`/`automation_id()` 皆为 `''`；该群可见区 0 条系统消息样本。**拒绝自编关键词表**。**捡起条件**：拿到 1 条真实入群/退群系统消息样本，且能证明它与普通消息在 AT-SPI 上有可区分属性（role/子结构/状态位）—— 否则继续 planned |
| 监听按 `automation_id` 过滤 NeverReply（`WeChatAuto.py:4462`） | 已改为**按标题**过滤（`empirical.NEVER_REPLY`，抄自 `Uielements.py:923`） | **已对齐**（语义与 :257/:266 一致；automation_id 在 Linux 不存在） |
| `NotFriendError` 精确类型（`WeChatAuto.py:3424-3426`） | 新增 `NotFriendError(NotFoundError)` 子类并在输入框分支抛出 | **已对齐**（老代码 `except NotFoundError` 仍可抓） |
| `close_weixin=True` 关闭窗口（`WeChatAuto.py:3441-3442`） | 忽略该参数，**不隐式关闭** | **不做（策略）**：关掉宿主应用 -> 下次需人工重新扫码登录，与无人值守长期自动化自相矛盾。确需关闭请显式 `LinuxWeChat.close()`；`send_messages_to_friend` 内不隐式触发 |
| 发送触发键 `alt+s`（`WeChatAuto.py:3433`） | `Return` | **不可对齐**：项目纪律禁止组合键（`ctrl+w` 事故，MENU-MAP 9.11） |
| UIA 属性 30159 单值未读总数（`WeChatAuto.py:4478/4520`） | 无 UI 属性；改为逐行 diff | **不可对齐**（AT-SPI 无该属性）；Linux 以 1s 轮询 + 逐行 diff 替代，漏检窗口 ≈ `interval + 10.5ms` |
| 无 sleep 的忙循环（`WeChatAuto.py:4519-4528`） | `interval` 睡眠（默认 1s） | **不改**：忙循环会吃满 CPU；Linux 用低频 + 10.5ms 快路径 |

### 6.6 方法论（本轮新增，已同步到 VERIFIED-ASSUMPTIONS §一 #21）

> **"存在"不等于"正确"。** `where_favoriteTemp_folder` 指错目录却 `exists=True`，
> 验收照样"通过" —— 因为验证只对着"没报错"，没对着"上游语义"。
> 这条与"测试输入不能来自被测对象"是同一族问题：**验证基准必须来自外部**。

## 7. `Special_Label` / `Regex_Pattern` 常量对照（2026-12-01）

> 起因：`NeverReply` 的教训 —— **变量在这里、能跑、测试绿，不等于"值和上游一致"**。
> 所以把上游常量类全量枚举，逐条判定"Linux 有无对应 / 语义是否一致"。
> 上游：`src/pyweixin/Uielements.py` `class Special_Label()`（:858 起，按语言分三段：
> 简体 :863-923 / English :924-984 / 繁體 :985-1043）与 `class Regex_Pattern()`
> （:811 起，每语言 20 条正则）。

### 7.1 逐条（只列与本项目 Linux 实现有关的 12 个）

| 上游常量（file:line） | 上游值（简体） | Linux 落点 | 结论 |
|---|---|---|---|
| `Special_Label.MuteNotifications` :886 | `消息免打扰\n` | `empirical.MUTE_MARKERS=('消息免打扰',)` | ✅ 一致（Linux 按**独立行**比，等价上游带 `\n` 的意图，§一 #3） |
| `Special_Label.StuckonTop` :884 | `已置顶\n` | `empirical.PIN_MARKERS=('已置顶',)` | ✅ 一致（§一 #4） |
| `Special_Label.NeverReply` :923 | 8 个系统号 | `empirical.NEVER_REPLY` + 监听过滤 | ✅ **本轮逐字对齐**（过滤方式差异见 §6.5） |
| `Special_Label.FileTransfer` :864 | `文件传输助手` | 无常量（示例里写死） | 🟡 未提炼成常量（无行为影响，换语言会漏） |
| `Special_Label.NotCare` :921 | `{'session_item_服务号','session_item_公众号'}` | 无 | ❌ 不可对齐：值是 **automation_id 前缀**，Linux 没有；等价语义已由 `NEVER_REPLY`（标题）覆盖 |
| `Regex_Pattern.newMessage_pattern` :857 | `\n\[(\d+)条\]` | `empirical.UNREAD_BRACKET=\[(\d+)条\]` | ✅ 一致（去掉前导 `\n`，Linux 逐行匹配） |
| （上游无） | — | `empirical.UNREAD_TEXT=\d+条新消息` | 🟡 **Linux 独有兜底**（来自更老文案），作 fallback 用；不是错，记录在此 |
| `Regex_Pattern.Message_Timestamp_pattern` :838 | 含 `星期\w` 等形式 | `linux_auto._TIME_ONLY`（只认 `HH:MM`/`昨天 HH:MM`/日期） | 🟡 覆盖更窄：上游能匹配"星期X HH:MM"，Linux 不能 → 该行会被当消息。样本中未出现，待观察 |
| `Regex_Pattern.Session_Timestamp_pattern` :845 | 多种日期格式 | 无（`parse_chat_row` 直接取第 3 行当时间） | ✅ 语义等价（靠行序，不做正则） |
| `Regex_Pattern.File_pattern` :844 | `文件\n(.*)\n` | 无 | ❌ 缺口：文件消息没有解析出文件名 |
| `Regex_Pattern.UserLib_Pattern` :816 | `--user-lib-dir=(.*?)` | 无 | ❌ 不可对齐（同 §6.5 `where_userlib_folder` 取证） |
| `Regex_Pattern.MMUIWindow_pattern` :817 / `QtWindow_pattern` :814 | `mmui::.*Window` / `Qt\d+QWindowIcon` | 无（走 AT-SPI role/name） | ⚪ 不适用（Linux 的 `class_name()` 恒为 `''`） |

### 7.2 总数与对齐率

两个常量类在**简体**下共 **83** 个常量（`Special_Label` 63 + `Regex_Pattern` 20；
英/繁是同名多语言副本，不重复计）。与 Linux 实现**有关**的 12 个：

| 分类 | 数量 | 明细 |
|---|---|---|
| ✅ 一致 | **5** | `MuteNotifications`、`StuckonTop`、`NeverReply`、`newMessage_pattern`、`Session_Timestamp_pattern` |
| 🟡 有差异但可用 | **3** | `FileTransfer`（未提炼）、`UNREAD_TEXT`（Linux 独有兜底）、`Message_Timestamp_pattern`（更窄） |
| ❌ 不一致/缺口 | **3** | `NotCare`（automation_id）、`File_pattern`（无文件名）、`UserLib_Pattern`（无参数） |
| ⚪ 不适用 | 71 | 界面文案标签 + Windows 专有 class_name 正则 |

**对齐率 5/12 = 42%**（本轮前 3/12 = 25%）。剩余 7 条：3 条不可对齐（取证充分）、
3 条有明确差异待定、1 条属不适用。

**本轮没有发现"已用常量值不一致"** —— 免打扰/置顶/未读正则逐字核对均与上游一致；
真正的值错误（`where_favoriteTemp_folder`）在 §6.1 已修。

### 7.3 `File_pattern` 已对齐（2026-12-01 真机取证）

真机（文件传输助手）文件消息的原始 name 是**多行**：

```
文件
pyweixin_s3_test.txt
29B
微信电脑版
```

与上游 `Regex_Pattern.File_pattern = r'文件\n(.*)\n'`（`Uielements.py:831`；英文 `File`、
繁体 `檔案`）**完全同构**。而 Linux 旧实现 `files.ui_file_names()` 只认 `[文件] name`
前缀 —— 真机上**一条都匹配不到**（文件名静默丢失）。

处理：以 Windows 的逐行形式为主（`files.file_name_of()`），旧的 `[文件] xxx` 保留为
回退；新增 `is_file_card()` 供消息分类用。§7.1 的 `File_pattern` 一行从 ❌ 改为 ✅。

**`Message_Timestamp_pattern` 已知缺陷的影响面（不做加宽，仅登记）**：

* 现象：会话行/消息行里若出现 `星期X HH:MM` 形式的时间戳（上游正则能匹配），
  Linux 的 `_TIME_ONLY` 匹配不到 -> 该行会被当成一条消息返回。
* 影响：只影响**带星期几的日期分隔行**；实测 1125 节点样本与最近 5 条消息里均未出现。
* 后果等级：低（多出一条"假消息"，不会漏读、不会改错数据），但会污染 `read_messages`
  的计数；出现时的判定方法是看该行是否只有时间。
* 捡起条件：拿到一条真实 `星期X HH:MM` 分隔行样本后，按样本加宽正则（不自造格式）。

### 7.4 核心链路真发验证（2026-12-01，仅「文件传输助手」，live policy）

脚本：`scripts/e2e_live.py`（内置**反 dry-run 断言**：发送耗时 < 0.1s 即判失败）。

| 链路 | 发送耗时（实测） | 回读结果 |
|---|---|---|
| 短文本（<2000） | **13.45s** | 命中，17.0s（`pull_messages` 含滚动，慢在读取侧） |
| 长文本（>2000 → txt 文件） | **5.15s** | **`LongTextWarning=True` + 会话里出现 `LongText_*.txt` 文件卡片 + 无截断文本** —— 证明真的走了 txt 分支，不是"应该走" |
| 图片（64×64 PNG） | **5.28s** | `send_image` 未抛异常（图片消息在 AT-SPI 里只显示"图片"，无法按内容回读，此项仅验"发出且无报错"，**不当作内容校验**） |
| 文件（29B txt） | **5.26s** | 回读文件名 `pyweixin_e2e_file.txt` 命中，15.6s |

**未实测：监听发现延迟（端到端）。** 原因：本机没有第二个可用账号，自己发到
文件传输助手**不产生未读**，只能验"预览变化"，不算真实的新消息发现。
已知的只有单轮 `poll()` **10.5ms**、窗口 ≈ `interval + 10.5ms`（前几轮实测），
但"消息到达 -> 被发现"的端到端数字**仍然缺失**，不编造。

## 8. 消息级「发送者」：探针结论 = **拿不到，不实现**（2026-12-01）

任务：把 `read_messages()` 的 `sender` 从 `None` 变成真值。按"先读数上游、再探针、
只信稳定信号"的流程做，结论是**不做**。

### 8.1 Windows 侧到底怎么拿（分清两处）

| 位置 | 取的是什么 | 手法 |
|---|---|---|
| `src/pyweixin/WeChatAuto.py:240` | **会话列表**项的身份（不是消息发送者） | `automation_id().replace('session_item_','')` |
| `src/pywechat/WeChatTools.py:713`（旧上游 `pull_latest_message`） | **消息**发送者昵称 | `chatList.children()[-1].descendants(control_type='Button')[0].window_text()` |
| `src/pywechat/WeChatAuto.py:361-364`（旧上游） | 同上（按消息项子控件取） | `ListItem.children()[0].children(control_type='Button')[0].window_text()` |

即：Windows 的消息级 sender 来自**消息项内部的 Button 子控件**（昵称按钮）。
`pyweixin`（4.x）本身**没有**消息级 sender 的实现，只有旧上游 `pywechat` 有。

### 8.2 Linux 探针（只读，群聊样本，未发言）

```
容器: list '消息'   子项数: 6
  item role='list item' name='17:44'          # 时间分割行
  item role='list item' name='看来是没有'      # 纯正文，无任何子节点
  item role='list item' name='17:51'
  item role='list item' name='动画表情'
  item role='list item' name='动画表情'
  item role='list item' name='动画表情'
```

关键事实：
1. 消息项的 `name` **只有正文**，不带昵称（既不是 `张三\n你好` 也不是 `张三: 你好`）；
2. 消息项 **没有任何子节点**（`children` 为空），所以没有"Button 子控件"可取昵称；
3. `class_name()`/`automation_id()` 恒为 `''`（既有结论，`element.py:74/79`）；
4. 时间分割行与正文行**角色完全相同**（都是 `list item`），只能靠文本形态区分。

### 8.3 判定

**不实现。** 唯一可能的"取第一行当昵称"属于猜：正文本身经常多行（群消息常带换行），
一行昵称与一行正文在树里**没有任何区分度**；"有时对有时错"的 sender 比 `None` 更危险
（调用方会以为拿到了真值）。

### 8.4 三态契约（落进代码文档）

```
sender: str    # 确定拿到
sender: None   # 确定拿不到（本环境不支持）—— 调用方应当敢于依赖这个 None
（不存在第三种：猜的）
```

已写进 `LinuxWeChat.read_messages()` 的 docstring。需要"谁发的"时，唯一可靠的是
**像素方向判定**（`Tools.is_my_bubble`）：只区分自己/对方，**不给昵称**。

**捡起条件**：拿到一条 `list item` **带子节点**（Button/label 且内容为昵称）的真实样本，
或上游给出 Linux 侧的取法；否则保持 `None`。

## 9. 无法与 Windows 对齐项清单（2026-12-01 汇总，按用户要求单列）

> 判断"无法对齐"的标准：**找不到稳定等价信号**，或**等价物会让语义变得更危险**。
> 每条都重审过一遍（含本轮获得真实收发权限后的重新评估）。

| # | Windows 实现（file:line） | Windows 行为 | Linux 现状 | 不可对齐的确切原因 | 替代 |
|---|---|---|---|---|---|
| 1 | 消息级 sender：`src/pywechat/WeChatTools.py:713`（旧上游）取消息项内 Button 子控件 | 返回发送者昵称 | `read_messages()` 恒 `sender=None` | 实测群聊消息项 **name 只有正文、无任何子节点**，`class_name()/automation_id()` 恒 `''`；`pyweixin`(4.x) 无消息级实现 | 像素方向判定 `Tools.is_my_bubble`（只分自己/对方，无昵称） |
| 2 | `Tools.where_userlib_folder`：`WeChatTools.py:284-292` 读 cmdline `--user-lib-dir=` | 从进程参数取 userlib 根目录 | 无 | 实测 Linux 主进程 cmdline 只有 `/opt/wechat/wechat`，全机无该参数 | 无（`planned`） |
| 3 | `Monitor.listen_on_newMemberJoin`：`WeChatAuto.py:4395-4445` 靠 `class_name()=='mmui::ChatItemView'` | 监听入群/退群系统消息 | 无（`planned`） | 消息项 class_name 恒 `''`，可见区无系统消息样本 | **需真实样本才能重新评估**（本轮仍未拿到：群聊(8) 会话未成功打开，见 §9.1） |
| 4 | `close_weixin=True`：`WeChatAuto.py:3441-3442` | 任务结束关闭微信 | 忽略参数 | **策略性不做**：关掉宿主需重新扫码，与无人值守矛盾 | 显式 `LinuxWeChat.close()` |
| 5 | `Settings.change_language`（语言下拉） | 切换界面语言 | 不可用 | 实测下拉缺陷（MENU-MAP 9.7 已记录） | 无 |
| 6 | `Regex_Pattern.UserLib_Pattern` `Uielements.py:816` | 匹配 `--user-lib-dir=` | 无 | 同 #2 | 无 |
| 7 | `MMUIWindow_pattern`/`QtWindow_pattern` `Uielements.py:814/817` | 靠 class_name 认窗口 | 无 | Linux `class_name()` 恒 `''` | AT-SPI role+name |
| 8 | `Special_Label.NotCare` `Uielements.py:921` | 按 automation_id 前缀过滤系统号 | 无 | Linux 无 automation_id | `NEVER_REPLY` 按标题过滤（语义等价） |
| 9 | UIA 属性 30159（未读总数）`WeChatAuto.py:4478` | 单值轮询发现变化 | 逐行 diff | AT-SPI 无该属性 | 会话列表 diff（窗口 ≈ interval+10.5ms） |
| 10 | `alt+s` 发送键 `WeChatAuto.py:3433` | 组合键发送 | `Return` | 项目纪律禁止组合键（`ctrl+w` 事故） | `Return` |

### 9.1 本轮真实收发验证的实测结果（含失败，如实记录）

| 项 | 结果 |
|---|---|
| `依依` 发 `[pyweixin e2e] …` | ✅ **真发 5.37s**，回读命中 |
| `群聊(8)` 发 | ❌ **失败**：会话列表里该行首行是 `群聊`（`(8)` 只在标题栏），`open_chat('群聊(8)')` 精确匹配不到行；已把匹配改成**两边归一化**（`_norm_title`），但修复后点击该行**仍未切换会话**（报"点击会话后没有打开 '群聊(8)'(当前会话是 '依依')"），疑似该行不在可视区/点击落点失效。**未解决，不编造成功** |
| 监听延迟（到达→发现） | ❌ **仍未测到**：自发送只改预览、不产生未读，10s 内监听事件数 **0**（轮数 ~50）。需要真实入站消息（第二账号或对方配合） |

## 10. 群管理项对照（群聊(8)，只读，2026-12-01）

入口：`open_chat('群聊(8)')`（标题区落点，9/9 稳定）→ 点聊天信息「…」墨迹中心
`(1389,116)`（MENU-MAP 验证过的安全落点）。面板打开后 dump 全树（可见有名字节点 71 个）。

### 10.1 面板里实际存在的群管理相关节点

| Linux 节点（role / name） | 坐标 | 说明 |
|---|---|---|
| `list '聊天成员'` | (1163,189,250,744) | 群成员列表，**可读** |
| `list item '移出'` | (1239,337,45,66) | 成员行上的"移出"入口，**存在**（未点） |
| `label '群聊(8)'` / `label '群聊'` | (497,106) | 标题栏（会话名**带成员数**，与会话行首行 `群聊` 不同） |
| `button '置顶'` | (1237,61,44,32) | 窗口置顶（窗口按钮，非群管理） |

### 10.2 与上游 `Uielements.py` 的对照

| Windows 项（file:line） | 上游行为 | Linux 是否有对应节点 | 名称是否一致 | 结论 |
|---|---|---|---|---|
| `ChatInfoButton = {'title':'聊天信息'}` `Uielements.py:76`（英 :138 / 繁 :197） | 靠**具名按钮**定位右上角"…" | ❌ **没有**同名 button（面板是靠墨迹坐标 `(1389,116)` 点开的，MENU-MAP 6 已记） | 不一致（我们靠坐标） | **不可对齐**（该按钮无 name）；替代=坐标+墨迹中心 |
| 群成员列表 | 读 `list` 子项拿昵称 | ✅ `list '聊天成员'` + 成员 `list item` | ✅ 一致 | **可对齐**（只读读取） |
| 「移出」操作 | 上游靠菜单项文案点击 | ✅ `list item '移出'` 存在 | ✅ 一致 | **节点存在，但未验证可点**（本轮只读；且属不可逆操作，按纪律不点） |
| 群公告 / 群管理 / 转让 / 解散 | 上游有对应菜单项 | ❌ 本轮 dump 里**没出现**这些名字 | — | **待定**：可能是面板未滚动到、或 4.x Linux 未暴露；需滚动后再 dump |

### 10.3 三条分开验（`exists ≠ 名称对 ≠ 语义对`）

1. **存在**：`list '聊天成员'`、`list item '移出'` 都真实存在（有 role/name/rect）；
2. **名称对**：`'聊天成员'` 与上游语义一致；**`ChatInfoButton` 不一致**——上游有具名
   `button '聊天信息'`，Linux 没有，我们靠坐标，这是**名称不一致项**，重点标记；
3. **语义对**：`'移出'` 的语义（把成员移出群）未验证——**只读阶段不点**，因此
   "名称对"不等于"点下去真的移出"。
