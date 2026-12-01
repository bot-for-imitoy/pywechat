# Linux 支持

> 上游 issue：[Hello-Mr-Crab/pywechat#303 是否考虑 Linux 支持](https://github.com/Hello-Mr-Crab/pywechat/issues/303)
>
> 本文描述 pyweixin 的 Linux 后端：**读 UI 树走 AT-SPI2，写操作走 XTest，截图走 ffmpeg**，
> 不注入微信进程、不改注册表、不逆向闭源二进制。

## 1. 现状

| 能力 | Windows | Linux |
|---|---|---|
| 启动/附着主窗口 | ✅ | ✅ |
| 登录态检测 | ✅ | ✅ |
| 登录二维码截图 | ✅ | ✅ |
| 按名字打开会话（会话列表） | ✅ | ✅ |
| 按搜索打开会话（兜底） | ✅ | ⚠️ 已实现未实测 |
| 发送文本消息 | ✅ | ✅ |
| 读取最近 N 条消息（文本/类型推断） | ✅ | ✅ |
| 发送文件 / 图片 / 语音 | ✅ | ❌ 未实现 |
| 朋友圈 / 收藏 / 小程序 / 视频号 | ✅ | ❌ 未实现 |
| 通讯录增删好友、群管理 | ✅ | ❌ 未实现 |
| 监听新消息（轮询） | ✅ | ❌ 未实现 |
| @群成员 | ✅ | ❌ 未实现 |
| 修改系统音量 / 防息屏 | ✅ | ❌ 未实现（非核心） |

**结论**：Linux 侧目前是**最小可用闭环**（登录 → 打开会话 → 发文本 → 读消息），
不是功能对齐。`WeChatAuto` / `WeChatTools` / `utils` 仍然是 Windows 专用，
在 Linux 上导入它们会得到一条明确的 `NotImplementedError`，而不是莫名其妙地崩在 `win32gui`。

## 2. 为什么 Linux 能拿到 UI 树

Windows 上 pyweixin 走 UIAutomation，Linux 上走 AT-SPI2。两者拿到的其实是**同一棵树**：

* 微信 4.x 两端都是 **Qt**（Windows 的窗口类是 `Qt51514QWindowIcon`，UIA 里 `framework_id='Qt'`）；
* Qt 的 `QAccessible` 抽象层在 Windows 上桥接到 UIA，在 Linux 上桥接到 AT-SPI2；
* 所以控件角色/名称/坐标一一对应，差别只在**没有 `class_name`**。

AT-SPI 在一条独立于会话总线的 D-Bus 上：

```bash
busctl --user call org.a11y.Bus /org/a11y/bus org.a11y.Bus.GetAddress
# → s "unix:path=/run/user/1000/at-spi/bus_1"
```

## 3. 架构分层

```
pyweixin/
├── platform/                 ← 新增：平台抽象层
│   ├── base.py               Rect / Point / UIElement 协议 / PlatformNotSupported
│   ├── selector.py           UIA 选择器 → AT-SPI 判据（control_type→role、class_name 兼容表）
│   ├── windows.py            透传 pywinauto，Windows 行为零改动
│   └── linux/
│       ├── atspi.py          会话 + 全量快照（Node/Snapshot/find）
│       ├── subtree.py        「子树快照」快速路径（缓存容器节点 + 失效校验/回退计数）
│       ├── element.py        LinuxElement + LinuxWindowSpecification（惰性定位）
│       ├── x11.py            xdotool / xclip / ffmpeg
│       └── driver.py         找应用、启动、主窗口、调窗口尺寸
├── linux_auto.py             ← 新增：Linux 最小闭环 API（含可选收件人白名单）
├── Config.py                 ← 改：版本号/语言在 Linux 上也能探测
├── Uielements.py             ← 改：选择器表在 Linux 上可复用（仅 1 处 import 兜底）
└── __init__.py               ← 改：非 Windows 平台不再 import pywinauto 系模块
```

### 3.1 惰性定位器

`LinuxWindowSpecification` 刻意做成 pywinauto `WindowSpecification` 的**同形替身**：

```python
win.child_window(control_type='List', title='会话')   # 只记"怎么找"
   .children()[0].click_input()                        # 用时才解析
```

每次解析都重新遍历一次无障碍树（AT-SPI 的对象路径会随 UI 重建而失效，不能缓存）。
一次全量遍历 1124 个节点实测 **2.1–3.4 秒**（2026-12-01 本机复测；冷进程里第一个全量
快照要 9–12 秒），会话内有 300 ms 快照缓存。**所以"只要读会话列表"的场景不能走整树重扫**
—— 那条路走 `subtree.py` 的「子树快照」，见 3.3。

**收益**：`Uielements.py` 里 900 多行选择器表（纯 dict）可以直接复用，
`control_type='List' / title='会话'` 在 AT-SPI 上就是 `role='list' / name='会话'`。

### 3.2 选择器翻译

| pywinauto | AT-SPI | 说明 |
|---|---|---|
| `control_type='List'` | `role='list'` | 一一对应 |
| `control_type='Edit'` | `role ∈ {text, entry, password text}` | Qt 的 QLineEdit/QTextEdit |
| `control_type='Button'` | `role ∈ {push button, button, toggle button}` | |
| `title='会话'` | `name='会话'` | 一一对应 |
| `title=''` | `name=''` | pywinauto 的 `''` 表示"名字为空"，不是通配 |
| `title='^会.*$'` | 正则匹配 `name` | |
| `class_name='mmui::ChatInputField'` | 人工标定的角色集合 | **启发式**，见 `CLASS_NAME_ROLES` |
| `auto_id='chat_input_field'` | ❌ 无对应物 | 会被忽略并记录 |
| `class_name`（未收录） | ❌ 直接抛 `UnsupportedSelector` | 宁可报错，不猜 |

### 3.3 「子树快照」快速路径（只读会话列表）

`session_rows()` 是 `Monitor` 的轮询入口，**每次都整树重扫是致命的**：1176 个节点
要 2.1–3.4 秒，于是监听的真实漏检窗口变成 3 秒量级。`platform/linux/subtree.py`
提供了一个"只读一个容器节点直接子节点"的路径：

| 阶段 | 做什么 | 实测 |
|---|---|---|
| 首次 | 整树遍历定位 `role=list, name=会话`，缓存**节点对象 + role/name/坐标** | 2256 ms |
| 之后 | 直接读该节点的 `get_child_count()` / `get_child_at_index(i).get_name()` | **14.8 ms**（n=5 中位数） |
| 每次读之前 | 低成本校验（见下），失败就清缓存 + 回退整树重扫一次 | ~1 ms |

**校验为什么必须包含 SHOWING 和坐标**：真机实测发现，控件被销毁后 Qt **不抛异常、
不置 `DEFUNCT`**，`get_name()`/`get_role_name()`/`get_child_count()` 全都还返回旧值，
子项名字还是过期文本；只有 `get_extents()` 变 `0x0`、`SHOWING/VISIBLE` 变 False。
只查 `get_name()` 的实现会**永久静默返回过期数据**。完整对照表见 `subtree.py`
模块文档与 `docs/VERIFIED-ASSUMPTIONS.md` #20。

**回退计数（可观测）**：没有计数，"永久失效"就会表现成"永远慢"而无人发现。

```python
from pyweixin import linux_auto as wx
wx.session_list_stats()
# {'fast_hits': 120, 'rescans': 2, 'fallbacks': 1,
#  'fallback_reasons': {'not_showing': 1}, 'last_fallback_reason': 'not_showing', ...}
wx.reset_session_list_stats()
```

同时每次回退都会在 logger `pyweixin.linux.subtree` 上留一行 INFO。

**边界**（写清楚，别当成 bug）：

* `session_items()`（要每个元素的坐标）**仍然整树重扫** —— 它返回的是和快照绑定的
  元素，快路径给不了；高频路径用 `session_rows()`。
* 会话列表为空（0 行）时，快路径会**故意判失效**并回退重扫（登录态下"0 行"只可能是
  节点坏了）；重扫结果不判空 —— 那是权威读数。
* 冷启动第一轮仍是 2–3 秒（首个整树快照），这是一次性成本。
* **没有做"整进程重启"的现场失效测试**：`kill` 微信后要**重新扫码登录**
  （见 `MENU-MAP` 9.11.4b），会把环境弄成"未登录"从而卡住后续验证。
  已覆盖的失效形态是：① 控件被销毁/重建（切页，真机实测）；
  ② 11 种合成失效（proxy 抛异常、路径被回收成别的控件、坐标漂移/退化、
  子节点变空/变类型 —— 见 `tests/test_linux_subtree.py`）。
  这两组共同覆盖了"重扫拿到新对象后仍能正确读数"这条路径。

现场验收脚本：`scripts/session_subtree_check.py`（耗时/一致性/滚动/窗口几何/
失效恢复/计数，结果写 `evidence/session-subtree-check.json`）。

### 3.4 监听器：跳过、放弃、可观测（`linux/monitor.py`）

前置事实：用户点侧边栏「通讯录」时微信**销毁**会话列表控件（`MENU-MAP` 9.12），
`session_rows()` 抛 `NotFoundError`。修复前 `Listener.run()` 没有人接，
**监听循环直接终止** —— 用户以为还在监听，实际已经死了，而且不报错。

现在 `poll()` 分三条路（`tests/test_linux_monitor_resilience.py` 30 例锁死）：

| 情况 | 行为 |
|---|---|
| 已登录 + 列表暂时不可见 | **跳过本轮**（`return None`），计数 +1；**不动 diff 基线**，所以 UI 回来仍能算出这期间的真实变化 |
| 未登录 / 确认不了登录态 | **`ListenAbandoned` 立刻抛**（`is_logged_in()` 缺失或抛异常也按这条走） |
| 其它异常（`ValueError`、`not_started`…） | **原样抛**，不许被"跳过"吞掉 |

**跳过不是无限的**（否则就是第二种静默死亡），两个上限取先到者：

* 连续 **60 轮**（`max_consecutive_unavailable`）；
* 连续 **5 分钟**（`max_unavailable_seconds`，用注入的 clock 算，可测）。

到上限 → `ListenAbandoned` + WARNING 日志。注意每轮真实成本：列表找不到时
每轮都要整树重扫（实测 ~3s），所以 60 轮在那种状态下约 2–4 分钟，
真正的"多久算太久"由 5 分钟那条封顶。

**查登录态只在两种场合发生**（别的地方一律不查）：

| 场合 | 是否查 `is_logged_in()` | 实测成本 |
|---|---|---|
| "读不到"的**第 1 轮** | **必查**（不查的话"未登录"永远发现不了） | ~5–10 ms |
| "读不到"期间每 `LOGIN_PROBE_INTERVAL_ROUNDS`=**3** 轮 | 查一次（**最多间隔 3 轮，不做指数退避**） | ~5–10 ms |
| **可疑成功**：读到列表但 **0 行** | 补查一次 | ~5–10 ms（快照通常是热的） |
| **可疑成功**：这一轮走了**整树重扫**（缓存失效过） | 补查一次 | ~5–10 ms |
| 正常快路径（缓存直读 + 有行） | **不查** | 0 |
| 到 60 轮 / 5 分钟 | 放弃（两条上限与退避无关，照常兜底） | — |

**为什么"恢复当轮"不查**（2026-12-01 定稿）：会话列表能读出来本身就证明已登录
（数据来源就是登录后的 UI 树）；而恢复当轮的探测要自建一次整树快照（**~2.8 s**），
会把刚做到的 15 ms 打回 2.8 s —— 代价落在"用户切回微信"这个**最常见**的恢复动作上。
改用"可疑成功才探测"：0 行 / 走了重扫这两种情形**罕见且本来就慢**，
多花 5–10 ms 无感，却能挡住"树状态错乱读出一份假数据"这种最难查的情况。

故意不用指数退避：1/2/4/8… 会退到"几分钟才查一次"，等于把"未登录必停"废掉。

**成本是诚实的（2026-12-01 实测，n=5）**：跳过轮里的探测只要 5–10ms —— 它紧跟在
失败的整树重扫之后，快照缓存（0.3s TTL）还是热的；失败的 `session_rows()` 本身
要 2.8–3.6s，那才是每轮的大头。所以**退避省下的其实很少**，它真正的价值是
"不依赖'探测一定便宜'"，以及给将来更贵的探针留余量。

同理，**恢复当轮要是查了就得花 ~2.8s**（快路径不建快照，探测得自己建一次）——
这正是砍掉"恢复当轮必查"的直接原因：它惩罚的是最常见的热路径。
这些场景只在用户主动切到「通讯录」时发生，**不值得**为此改 AT-SPI 快照架构。

**状态可查**：

```python
panel = {}
wx.Monitor.listen_on_sessionList(duration='60s', panel=panel)   # 门面也支持
# 或 monitor.listen_on_session_list(client, ..., panel=panel)
panel   # {'rounds':.., 'skipped_rounds':.., 'consecutive_skipped':..,
        #  'gap_seconds':.., 'skip_limit':60, 'skip_limit_seconds':300.0,
        #  'login_probes':.., 'login_probe_skipped':..,   # 登录态查了几次 / 退避省了几次
        #  'last_skip_reason':.., 'last_ok_elapsed':.., 'last_ok_at':..,
        #  'stop_reason':..}
```

`panel` 在**正常返回和抛异常时都会填**（`try/finally`），所以监听被放弃后
仍然查得到现场。真机实测（2026-12-01）：

```
[跳过] 切到通讯录 9s：rounds 19 skipped 2，线程仍活着；切回后 consecutive=0、stop_reason=duration
[退避] 连续跳 20 轮：login_probes=7 / login_probe_skipped=13（不是 20 次，也不是指数退避）
[放弃] max_consecutive_unavailable=2：抛 ListenAbandoned（连续 2 轮），panel skipped 2/2
```

## 4. 快速开始

### 4.1 依赖

```bash
# Arch
sudo pacman -S python-gobject at-spi2-core xdotool xclip ffmpeg xorg-server-xvfb
# Debian/Ubuntu
sudo apt install python3-gi gir1.2-atspi-2.0 at-spi2-core xdotool xclip ffmpeg xvfb
```

都是普通用户权限可用的组件，**不需要 root 常驻**。

### 4.2 启动环境

无头服务器上需要一个 X 显示。**必须加 `-dpi 96`**（见 §7.1）：

```bash
Xvfb :99 -screen 0 1600x1000x24 -dpi 96 &
export DISPLAY=:99
```

还需要一个 D-Bus 会话总线 + AT-SPI 总线：

```bash
export XDG_RUNTIME_DIR=/tmp/xdg-wx
mkdir -p "$XDG_RUNTIME_DIR" && chmod 700 "$XDG_RUNTIME_DIR"
dbus-daemon --session --address="unix:path=$XDG_RUNTIME_DIR/bus" --fork
export DBUS_SESSION_BUS_ADDRESS="unix:path=$XDG_RUNTIME_DIR/bus"
/usr/lib/at-spi-bus-launcher &
```

然后带无障碍开关启动微信：

```bash
export QT_QPA_PLATFORM=xcb
export QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1     # 关键：无头环境下没有 gsettings
/opt/wechat/wechat &
```

> `QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1` 是 Qt 官方开关。桌面环境下也可以改用
> `gsettings set org.gnome.desktop.interface toolkit-accessibility true`。
> 没有这个开关，微信进程根本不会注册到 a11y 总线，`Atspi.get_desktop()` 里看不到它。

一键复现脚本见 `scripts/session_up.sh`、`scripts/wechat_up.sh`、`scripts/env.sh`。

### 4.3 用法

```python
from pyweixin import linux_auto as wx

wx.is_logged_in()                       # True / False
wx.capture_login_qrcode('qr.png')       # 没登录时保存二维码，人工扫码
wx.open_chat('文件传输助手')             # 幂等
wx.send_message('文件传输助手', 'hello') # 发送 + 回读校验，失败自动重试一次
wx.read_messages(5)                     # [{'content','type','sender','role'}, ...]
wx.screenshot('shot.png')
```

也可以直接用平台层做更细的操作：

```python
from pyweixin import platform

be = platform.backend()                 # LinuxBackend
win = be.main_window()
chat = win.child_window(control_type='List', title='会话')
print([c.window_text().split('\n')[0] for c in chat.children()])
```

### 4.4 收件人白名单（可选，默认不限制）

**默认行为与 Windows 一致：可以发给任意会话。** 需要收敛范围时，显式传
`allowed_recipients`：

```python
from pyweixin import linux_auto as wx

wx.LinuxWeChat()                                   # 不限制（默认）
wx.LinuxWeChat(allowed_recipients={'文件传输助手'})  # 只允许这一个

bot = wx.LinuxWeChat(allowed_recipients={'文件传输助手', '某个群'})
bot.send_message('某个群', 'ok')       # 放行
bot.send_message('别人', 'hi')         # -> RecipientNotAllowed
```

语义：

| 传参 | 行为 |
|---|---|
| `None`（默认） | 不限制收件人 |
| 空集合 `set()` / `[]` / `{'  '}` | 同样视为**不限制** |
| 非空集合 | 只允许这些名字，`strip()` 后**精确匹配**（`'好友A'` 不会命中 `'好友A（备注）'`）|

三个设计细节：

1. **`open_chat()` 不受白名单约束。** 打开会话只是导航/读取，Windows 端也不拦；
   白名单只约束"真正发出去"的动作。所以做只读监控时不需要放行任何发送权限。
2. **校验下沉到 `_compose_and_send()`（按回车之前的最后一步）。** 绕过 `send_message`
   直接调私有方法同样会被挡住；而且用的是**当前实际打开的会话名**，不是调用方传入的
   名字——会话开错了人也会拒绝。
3. **fail closed**：开了白名单却拿不到当前会话名时，直接拒绝而不是盲发。

> 为什么改过：PR #306 最初把这里硬编码成 `{'文件传输助手', '<某位联系人>'}`。那是移植期
> 为避免自动化误发而临时加的自保护栏，不属于上游产品行为，还与 Windows 端不一致，
> 并且只挡住了公开接口（私有路径可绕过）。现已按 Windows 行为对齐，白名单改为可选。
> 排查过程见 `docs/WHITELIST-INVESTIGATION.md`。

## 5. 与 Windows 实现的差异

| 能力 | Windows 做法 | Linux 做法 | 风险 |
|---|---|---|---|
| 定位控件 | `child_window(control_type, title, class_name, auto_id)` | 只有 `role` + `name` | 依赖 `class_name` 的代码不可移植 |
| 点击 | `click_input()`（UIA 层） | XTest（`xdotool`） | 需要控件在屏幕上真实可见、未被遮挡 |
| 输入文本 | `type_keys` / `set_text` | 剪贴板 + `Ctrl+V` | 依赖 X 剪贴板所有者存活 |
| 判断消息类型 | `class_name`（`mmui::ChatTextItemView`…） | `name` 文本前缀推断 | 见 §6 |
| 判断列表到底/到顶 | `runtime_id` 重复 | 列表项 `name` 序列重复 | 同名消息相邻时可能误判 |
| 未读数 | `GetCurrentPropertyValue(30159)`（FullDescription） | ❌ 无对应物 | 需改用会话项文本里的"N条新消息" |
| 打开会话 | 点会话项 / 顶部搜索 | 同（会话项名字首行精确匹配） | 会话项 name 含换行，需 split |
| 最大化 | `SendMessage(WM_SYSCOMMAND)` | `xdotool windowsize` | 裸 Xvfb 无窗口管理器，需手动摆位 |
| 剪贴板发文件 | `CF_HDROP` | X11 `text/uri-list` | **未实现、未验证** |

## 6. 消息类型只有文本推断

Windows 上靠 `class_name` 精确区分文本/图片/语音/链接。Linux 侧 AT-SPI **没有类名**，
只能按 `name` 的文本前缀推断：

```python
('[图片]', '图片'), ('[文件]', '文件'), ('[链接]', '链接'), ('[语音]', '语音'), ...
```

这是有意的取舍：不依赖内部类名意味着**跨微信版本更稳**，但对"看起来像前缀"的
普通文本会误判（例如用户真的发了一条以 `[图片]` 开头的文字）。

另外，**无法从树里区分消息的发送者**（自己 vs 对方），`read_messages()` 统一返回
`sender=None`。判断"是不是我发的"需要上层按业务逻辑处理。

## 7. 已知坑（都踩过）

### 7.1 AT-SPI 坐标是 96 DPI 的逻辑像素

AT-SPI 的 `Component.GetExtents` 以 96 DPI 为基准，而 Xvfb 不给 `-dpi` 时按屏幕
毫米数算出 100 DPI，于是出现 **1.0417 的比例误差**：

```
物理窗口 200,150 / 292x396   →   AT-SPI 上报 192,144 / 280x380
```

按 AT-SPI 坐标直接点击会系统性偏左上。两种解法：

* 启动 Xvfb 时加 `-dpi 96`（推荐，坐标 1:1）；
* 或设 `PYWEIXIN_ATSPI_SCALE=1.0417` 让后端换算。

### 7.2 `Action.DoAction` 会让微信 SIGSEGV

微信的侧边栏、会话列表项是 Qt 自绘控件：只有 role，没有实现
`QAccessibleActionInterface`。对它们调 `DoAction` 会让 Qt 的 Action adaptor
解引用空指针，**主进程直接 core dump**。

所以本后端**只读 AT-SPI**，所有"写"操作走 XTest。`platform/linux/` 里没有任何
`DoAction` 调用。

### 7.3 聊天区是独立的顶层 frame

微信 4.x 在 Linux 上把每个已打开的会话渲染成一个**独立的顶层 frame**，名字就是会话标题：

```
[application] 'wechat'
  [frame] '微信'                 ← 主窗口
    [list] '会话' ...
  [frame] '文件传输助手'          ← 会话窗口(与主窗口平级!)
    [list] '消息'
    [text] '输入'
```

因此**从主窗口 `child_window` 往下找消息列表永远找不到**——必须从会话 frame 定位。
`linux_auto._chat_spec()` 就是干这个的。当前打开的是哪个会话，也靠这些 frame 的名字判断。

### 7.4 模态弹窗会让整棵树"不可见"

微信弹出「发送失败 / 我知道了」时，其余所有节点都会丢掉 `SHOWING` 状态。
此时任何 `visible_only=True` 的查找都会失败。所以发送后必须**先关弹窗、再回读**。

### 7.5 输入框的 `name` 不固定

聊天输入框的 AT-SPI `name` 可能是会话标题（`文件传输助手`），也可能是占位符
（`输入`）。不能靠 `name` 定位，只能靠"下半屏 + 面积最大的 text 角色"。

### 7.6 `xclip` 会挂死 `subprocess.run`

`xclip -selection clipboard -in` 会 fork 一个常驻子进程持有剪贴板。子进程继承了
父进程的 stdout/stderr，用 `subprocess.run(..., stdout=PIPE)` 会一直等 EOF →
**永久挂起**。必须用 `Popen` + `DEVNULL`，且不能 `wait()`。

### 7.7 中文必须走剪贴板

`xdotool type` 对 Unicode 是"临时映射 keysym"，不经过输入法；在中文环境下容易
变成候选词或丢字。本后端统一用 `xclip` + `Ctrl+V`。

### 7.8 消息列表会混入时间行

`[list] '消息'` 的子项里混着 `20:20` / `昨天 08:08` / `2026年11月26日` 这类时间分割行，
不是消息。`read_messages()` 用正则把它们滤掉。

## 8. 实测记录

环境：

| 项 | 值 |
|---|---|
| 发行版 | Arch Linux |
| 微信 | `wechat-bin 4.1.13.29`，`/opt/wechat/wechat` |
| 显示 | Xvfb `:99` 1600×1000×24，`-dpi 96` |
| 会话总线 | 私有 `dbus-daemon` + `/usr/lib/at-spi-bus-launcher` |
| 微信环境 | `QT_QPA_PLATFORM=xcb`、`QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1` |
| UI 框架 | Qt 5.15.14（静态链接），AT-SPI2 原生注册 |

测量：

| 指标 | 值 |
|---|---|
| 登录窗口节点数 | 169（可见 20，全部带坐标） |
| 主窗口节点数 | 1120–1124 |
| 全量遍历耗时 | 0.06 s（登录窗）/ **2.1–3.4 s**（主窗口 1176 节点；2026-12-01 复测，早先记的 0.3–0.5 s 是错的） |
| 会话列表单次读取 | **14.8 ms**（子树快照快路径，中位数 n=5）/ 2256 ms（整树重扫） |
| 角色分布（主窗口） | `filler 580 / button 297 / label 185 / list item 13 / list 5 / text 4 / frame 1` |
| 会话列表项 name 格式 | `备注\n最后一条消息\n时间`（免打扰多一行 `消息免打扰`） |
| 本地 IPC | **无**：无监听 TCP 端口、无 D-Bus 服务名、无 unix socket |

闭环测试（`scripts/linux_closed_loop.py`，2026-11-26 20:27）：

```
[OK] 登录态检测: {"is_logged_in": true}
[OK] 白名单拦截: {"rejected": "<非白名单会话>", "error": "RecipientNotAllowed"}  # 当时显式传了白名单
[OK] 打开会话: {"friend": "文件传输助手"}
[OK] 发送并回读: {"sent": "[pyweixin][linux] 闭环测试 2026-11-26 20:27:59",
                 "read_back": "[pyweixin][linux] 闭环测试 2026-11-26 20:27:59", "type": "文本"}
[OK] 读取最近消息: {"count": 3}
RESULT: PASS
```

证据：`evidence/linux_01_chat_open.png`、`evidence/linux_02_after_send.png`、
`evidence/linux_closed_loop.json`。

单元测试：`python3 -m unittest discover -s tests` → **57 项通过**
（选择器翻译 21 + 快照/定位/动作 26 + 收件人白名单 24）。

## 9. Windows 侧怎么保证没被改坏

改动都发生在平台边界上，Windows 路径**行为不变**：

* `platform/windows.py` 只是把 pywinauto 包了一层，`attach()` 返回的仍然是原生
  `WindowSpecification`，`WeChatAuto` 里 300+ 处 `child_window` / `click_input` 不用改；
* `__init__.py` 在 Windows 上走的还是原来的 `from pyweixin.WeChatAuto import ...`；
* `Config.py` 的注册表分支保留，只在 `IS_WINDOWS` 为假时才走 Linux 分支；
* `Uielements.py` 只把 `ListItemWrapper` 的 import 变成可选（它本来只用于类型标注）。

没有 Windows 机器，所以回归靠 **mock 单测**（`tests/test_linux_tree.py` 里的
`FakeSession` / `FakeX11` 就是为此设计的）+ 接口一致性检查，而不是实机跑。

## 10. 下一步

1. 发送文件/图片（X11 `text/uri-list` 是否被微信接受，待验证）；
2. 轮询监听新消息（会话列表项 name 变化 + 未读数解析）；
3. 把 `WeChatAuto` 里真正平台无关的部分（消息解析、时间戳正则、`ColorMatch`）
   抽到 `platform` 之上，逐步扩大 Linux 可复用面；
4. Wayland 支持（`ydotool` / `wl-clipboard`，且需要 `QT_QPA_PLATFORM=wayland` 下的
   AT-SPI 行为验证）；
5. CI：用 `xvfb-run` + 假微信窗口跑一遍 `platform` 层集成测试。

## 9. 运维纪律（2026-12-01 增补：环境被回收 + kill 规范）

### 9.1 Xvfb / 微信是**会话子进程**，会被一起回收

已发生 **3 次**：会话结束时 `Xvfb :99` 与 `wechat` 一起消失（不是测试脚本误杀）。
症状：`pgrep -a Xvfb` / `pgrep -a wechat` 皆空，AT-SPI 里只剩桌面服务
（`xembedsniproxy` / `gmenudbusmenuproxy` / `kaccess` …）。

**每次开工前固定两步 + 一次断言**：

```bash
bash scripts/session_up.sh      # Xvfb :99(1600x1000@dpi96) + 私有 dbus + AT-SPI
bash scripts/wechat_up.sh       # 启动 /opt/wechat/wechat
python3 -c "import sys;sys.path.insert(0,'src');from pyweixin import platform;print(platform.backend().desktop().app_name())"
# 必须打印 wechat；否则后面所有 AT-SPI 操作都会抛 AtspiUnavailable
```

`session_up.sh` 末尾已加**前置自检**：没有 wechat 时直接打印
`!! AT-SPI 上还没有微信 -> 请先运行: bash scripts/wechat_up.sh`。

登录窗有两种形态，**必须先看再点**：

| 形态 | 判据 | 动作 |
|---|---|---|
| 「进入微信」（当前登录用户 XX） | `button '进入微信'` 存在 | 点它（具名节点，别用坐标） |
| 二维码 | 出现大尺寸 `''` 按钮（约 80x80 墨迹）+ 无「进入微信」 | **停手**，请人类扫码 |

### 9.2 `kill` / `pkill` 规范（血的教训）

1. 先 `pgrep -af <pattern>` **列出 PID + 完整命令行**；
2. 确认列表里**没有** `wechat`、`Xvfb :99`、`dsh`、或任何不该停的东西；
3. 优先 `kill -TERM <具体PID>`，**不要** `pkill -f <模糊串>`；
4. 用 `[l]atency` 这类技巧避免自匹配，但**仍要打印命中列表**。
