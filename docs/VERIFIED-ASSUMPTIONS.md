# 已验证假设清单（VERIFIED-ASSUMPTIONS）

> 目的：**标出"我们以为知道、但其实不知道"的地方。**
>
> 项目做到这个阶段，最大的风险不是"功能没做"，而是**"以为做了"** ——
> 注册表里显示 `implemented` 的项，可能建立在一个**从未验证过的假设**上。
> 这类"实现完整但参数全错"的代码比没实现更危险，因为它看起来是 done。

记录规则：凡是**靠推测写下、后来被实测修正**的参数，都必须登记在这里。

---

## 一、已修正的错误假设

| # | 项 | 原推测 | 实测真相 | 修正日期 | 影响 |
|---|---|---|---|---|---|
| 1 | `Settings.notification_alert` 的 5 个键 | `新消息` / `语音和视频通话` / `朋友圈` / `游戏` / `仅互动消息` | `新消息通知声音` / `语音和视频通话通知声音` / `通知标记朋友圈` / `仅提醒朋友与我的互动`；**`游戏` 在 Linux 不存在** | 2026-12-01 | **5 个键一个都对不上**，调用必抛 `ambiguous_check`。修正后真机往返验证通过 |
| 2 | 「更多」按钮点击坐标 | AT-SPI 矩形中心 `(211,904)` | 安全带 `(211,902)`；`904` 是矩形中心但**未单独验证**；`886/890/894/898/910` 实测弹退出登录框 | 2026-12-01 | 直接点中心会**随机弹出退出登录确认框**。见 `MENU-MAP` 9.11.4b |
| 3 | 免打扰标记解析 | `marker in raw`（整段子串匹配） | 必须**独立成行**才算（`ln in MUTE_MARKERS`） | 2026-12-01 | 消息正文出现"消息免打扰"四个字会**误判为 muted=True** |
| 4 | 置顶标记解析 | 同上（子串匹配） | 同上（独立成行） | 2026-12-01 | 正文提到"已置顶"会误判 |
| 5 | 聊天信息面板成员 | "面板成员昵称未进 AT-SPI（截图可见、树里没有），按不 OCR 猜原则未实现" | 成员是 `list '聊天成员'` 下的 `list item`，8 个全名可读 | 2026-12-01 | 白白把一个**能做的功能**标成 planned |
| 6 | 设置面板 | "面板自绘，AT-SPI 读不到" | 完全可读：`combo box` / `check box` / `slider` / `label` 全有名字和坐标 | 2026-12-01 | 差点把 5 个 `Settings.*` 判为 infeasible |
| 7 | 聊天信息面板上部开关 | "读不到"（原因未知） | 确实读不到，但**根因是应用层没为这几个控件实现无障碍桥**（同应用设置面板的 `check box` 有节点，这里连无名 filler 都没有） | 2026-12-01 | 区分了"接口局限"与"应用缺桥"——应对方式完全不同 |
| 8 | `open_chat_info` 触发退出框 | "点击入口会叠出退出框" | 真因是**坐标打偏**（点 `(1396,113)` 落在墨迹右上角外 1px）；点墨迹中心 `(1389,116)` 4/4 干净 | 2026-11-30 | 一度以为入口本身有风险 |
| 9 | 右键菜单失效 | "右键落点系统性偏移" | 真因是**残留退出框累积**吃掉右键；重建前后对比：4 个框→0 个框，失败→成功 | 2026-12-01 | 见 `MENU-MAP` 9.11.3b |
| 10 | `menu.py` 的 Esc 回退 | "失败时按 Esc 关菜单是安全的" | Esc 不关面板，反而叠出退出框；`ctrl+w` 更是直接退出登录 | 2026-11-30 / 12-01 | 已全库清除，加 AST 机械测试 |
| 11 | AT-SPI Action 接口可用 | "优先走 `do_action()`，不依赖坐标" | 微信（Qt）**只暴露 `SetFocus`**，28 个 button 里仅 2 个有 action，`list item` 0 个 | 2026-12-01 | 方案作废，坐标点击是唯一路径 |
| 12 | 会话"消失"= 被删除 | 复原比对把任何消失的会话判失败 | 会话列表只渲染可见行（恒 13 行），外部新消息会**把某行挤出可视区** | 2026-12-01 | 误判为失败；改为只对**目标会话**判失败 |
| 13 | `empirical.BG_DARK` 背景色 | `(0x1E,0x1E,0x1F)` = (30,30,31) | 真机实测深色主题背景是 **(37,37,38)**（差 7） | 2026-12-01 | 单独看影响小（距离 12 远小于阈值），但说明这个常量是**猜的** |
| 14 | 消息方向判定阈值 | 颜色距离与像素计数**共用** `BUBBLE_THRESHOLD=120` | 白色头像到 `BG_LIGHT(250,250,250)` 距离仅 **8.7** → 浅色主题下**白色头像永远判成背景**，方向恒为"自己发的" | 2026-12-01 | 拆出独立 `BG_DISTANCE=40`；肤色/彩色头像现在正确判"对方" |
| 15 | `test_bubble_direction_logic` 的构造 | 用 `BG_DARK` 自身当测试背景色 | **循环论证**：用代码常量验证代码常量，永远通过 | 2026-12-01 | 新增 `TestBubbleRealColors` 用真机实测色，才暴露 #13 #14 |
| 16 | `paths.HOT_FILES` 含 `msg` 目录 | 用 config + general.db + **msg** 的 mtime 判当前账号 | 账号 A 正在登录（config 最新），但账号 B 的 `msg` 被外部工具碰过 → **`current_account()` 返回 B（选错账号）** | 2026-12-01 | **选错账号 = 操作到别人的微信数据**，隐私事故。已把 `msg` 从 HOT_FILES 移除，只保留登录态强相关的 config + general.db |
| 17 | 多账号时的判定 | mtime 最新者胜 | 两账号活跃时间接近时（切换登录），按 mtime 选等于**抛硬币** | 2026-12-01 | 新增 `AMBIGUOUS_WINDOW=60s`；`strict=True` 时差距过小抛 `AccountAmbiguous` 而不是猜 |
| 18 | `Tools.is_scrollable` | 滚一下比较 `children()` 前后文本 | `children()` 读的是**绑定时捕获的快照**（0.3s 缓存、不自动刷新）→ 滚动后仍是旧内容 → **恒返回 False**（"列表滚不动"） | 2026-12-01 | 新增 `_fresh_rows()` 强制重取快照。后果：判断错会"以为到底了其实没到底" → **消息漏读** |
| 19 | `Monitor` 漏检窗口 | 文档写"轮询间隔默认 1s" | `session_rows()` 每轮触发**整树重扫**（1176 节点），实测单次 **0.01s（缓存命中）～10.85s（冷进程首扫）**，典型 2.1–3.4s。**漏检窗口实际是 3 秒量级，不是 1 秒** | 2026-12-01 | **已修**：会话列表改走「子树快照」快路径（见 `src/pyweixin/platform/linux/subtree.py` 与 `evidence/session-subtree-check.json`）。修复后 `session_rows()` 中位数 **14.8ms**、Monitor 单轮 poll **10.5ms**，漏检窗口 ≈ `interval` |
| 25 | 安全带用绝对坐标 | 命中区固定写成 `(211,902)`，只要「更多」矩形不动就一直有效 | **矩形会漂**：实测 `更多` 从 `(193,886,36,36)` 变 `(193,881,36,36)`（上移 5px）。绝对 902 相对新矩形变成 `top+21`，已不在"已验证"的语义里 | 2026-12-01 | 改为**矩形签名制 + fail-closed**：`safe_zones.belt_point()` 按 (name, rect, 分辨率, dpi, 主题, 版本) 查表；**签名未登记就抛 `UnsafeZoneError` 拒绝点击**，错误文案提示运行 `scripts/scan_safe_zone.py` 重扫；`force=True` 才退化为中心并写 WARNING/审计 |
| 24 | 「聊天信息」按钮有 AT-SPI 名称 | 早前一轮记录：`button '聊天信息' @(1374,102,28,28)` 存在 | **不存在**。2026-12-01 两方各自独立 dump：×62 只有两条 `button '更多' (193,881,36,36)`（嵌套层级各一），name/description 里**没有任何含「聊天信息」的节点**。当时那条结论**无法回溯**（没留 dump） | 2026-12-01 | **教训**：这类"我读到了某节点"的结论**必须附当时的完整 dump**（或至少 role+name+rect+快照时间）；**单条 name 不能当证据**。与 #21「存在≠正确」同族，但这次错的是"取证方式"本身：读到的节点可能随状态变化，也可能根本没读到。另注：`更多` 矩形已从 (193,886) 漂到 (193,881) —— 见 #25 |
| 23 | 测量脚本的 bug 会伪装成被测对象的 bug | 双频对拍跑出延迟 51s/70s，看着像"轮询很慢" | **是测量代码的 bug**：`arrival[name]` 只写不清，后续事件全拿第一次到达时刻去减。理论上界 `interval+单轮 ≈ 0.51s`，51s 在物理上不可能 | 2026-12-01 | **方法论**：出现"物理上不可能"的数字（远超理论上界/负值/0 耗时）时，**先怀疑测量代码**，再怀疑被测对象。修复后有效样本 n=1 = 0.315s（含探针盲区 ±0.116s）|
| 22 | "返回 ok=True" = "发送成功"（E2E 验证方法） | `send_messages_to_friend()` 返回即成功，E2E 表格看 ok 列 | **0.0s + ok=True 是 dry-run 假象**：`SafetyPolicy` 默认 `dry_run=True`，整条发送链被短路，回读自然也不命中。2026-12-01 首次跑 E2E 时表格"全绿"，实际一条都没发出去 | 2026-12-01 | **方法论**：E2E 必须同时验「**耗时合理** + **回读命中**」，只验返回码会被短路策略骗过。已在 `scripts/e2e_live.py` 内置反 dry-run 断言（发送耗时 < 0.1s 直接判失败并提示"疑似 dry-run 未真发"），这条断言同时能抓"某分支被短路却返回 ok" |
 "路径存在" = "路径正确"（验收方法） | `where_favoriteTemp_folder` 返回的目录存在即可（实测 `exists=True` 就判通过） | 它指向的是 `<wxid>/db_storage/favorite`（收藏**数据库** favorite.db），而 Windows 是 `<wxid>/business/favorite/temp`（**预览缓存**）。两个目录都真实存在，所以 `exists=True` 的验收**掩盖了语义错** | 2026-12-01 | **方法论**：验证基准必须取自**上游语义**（此处 `src/pyweixin/WeChatTools.py` 的 `where_favoriteTemp_folder`），不能只对着"没报错/存在"。与 #15「测试输入不能来自被测对象」同族。已修并加断言（`test_points_at_business_favorite_temp`） |
| 20 | 失效的 AT-SPI proxy 会"报错" | 控件销毁后调用 `get_name()` 会抛 `GLib.Error`（"对象不存在"），所以只要 try/except 就能发现缓存失效 | **全都不抛**：切到「通讯录」销毁会话列表控件后，旧 proxy 的 `get_name()` 仍返回 `'会话'`、`get_role_name()` 仍返回 `'list'`、`get_child_count()` 仍是 `13`、子项名字仍是**旧文本**；`DEFUNCT` 状态位**一直是 False**。唯一变化是 `get_extents()` 变 `0x0`、`SHOWING/VISIBLE` 变 False | 2026-12-01 | 只查 `get_name()` 的缓存实现会**永久返回过期数据且不报错**（Monitor 从此再也发现不了新消息）。已把 SHOWING + 坐标作为必查项，见 `platform/linux/subtree.py` 的对照表与 `test_hidden_widget_is_invalid` |

---

## 二、仍然存疑（已知风险，尚未验证）

| # | 项 | 当前假设 | 风险 | 建议 |
|---|---|---|---|---|
| A | `paths.current_account()` | ~~按 mtime 最新选~~ → **已修正**（见 §一 #16 #17） | 现在：显式 `PYWEIXIN_ACCOUNT` 优先；多账号时只比登录态强相关文件；差距 <60s 时 `strict` 抛错不猜 | 已修复。多账号场景仍**建议显式指定** `PYWEIXIN_ACCOUNT` |
| B | `Tools.where_*` 6 个路径 | 目录结构 `<root>/<wxid>/msg`、`/db_storage`、`/msg/file`、`/msg/video`、`/db_storage/favorite` | 本次实测 6 个**全部 exists=True**，但只验证了 1 个账号、1 个微信版本 | 换版本/换账号需复验 |
| C | `Tools.get_current_wxid()` | 从目录名 `wxid_xxx_abcd` 正则还原 | 实测与登录态一致，但**未验证与微信内部记录一致** | 只作目录名解读，不应当作身份凭据 |
| D | `Tools.match_duration()` | `'30s'/'2min'/'1h'` 解析 | 纯字符串解析，逻辑简单；未穷举边界 | 可加参数化测试 |
| E | ~~`Tools.is_scrollable()`~~ | ~~滚动后比较首末项~~ | **已修正**（见 §一 #18）：原实现读快照残影恒返回 False | 已修复；`get_next_item()` 仍待复验 |
| F | `Contacts.get_friends_info()` | 通讯录「联系人」分区枚举，同名去重 | 去重会**丢失同名好友**（Windows 也这样） | 已记录为已知行为 |
| I | ~~**`Monitor` 的真实漏检窗口**~~ | 轮询 `session_rows()`，间隔 1s | **已修**（2026-12-01）：会话列表走子树快照快路径，单轮 **10.5ms**；漏检窗口回到 `interval` 量级（默认 1s）。冷启动首轮仍要 2–3s（首个整树快照） | 已修，无需动作。要更低延迟可调小 `interval`（每轮只花 ~15ms，调到 0.2s 亦可），但仍**没有事件源** |
| G | 像素判定开关状态 | 微信绿 `(0,160,96)` 占比 >15% 判为开 | 只在**深色主题 + 1600×1000@96dpi** 成立 | 换主题/分辨率必须重校准；**只能读状态，不能用来决定危险操作** |
| H | 消息方向（`is_my_bubble`） | 左侧 65px 区域非背景像素 ≥120 → 有头像 → 对方发的 | **纯白头像与浅色背景同色，启发式无法区分**（已知局限，非 bug）；深色/肤色/彩色头像均正确 | 已是启发式的固有边界；需要精确判定时应改用布局/树结构，而非像素 |
| J | ~~`Monitor` 在"会话列表消失"时的行为~~ | 轮询 `session_rows()` 只在有变化时返回 | 用户点侧边栏「通讯录」时会话列表控件**被销毁**（见 MENU-MAP 9.12），`session_rows()` 抛 `NotFoundError` → `Listener.run()` 没有 try/except → **监听循环直接终止**（不是漏检，是不报了）。这是修复前就有的行为，与本次快路径无关 | **已修（2026-12-01）**：见 LINUX.md §3.4。`_SessionListener.poll` 现在区分三种情况：① 已登录 + 列表暂时不可见 → 跳过本轮并计数（不动 diff 基线，回来仍能算出期间变化）；② 未登录/确认不了登录态 → `ListenAbandoned` 立刻抛；③ 其它异常 → 原样抛。**跳过也有边界**：连续 60 轮 **或** 5 分钟（`panel()` 可查 `skipped_rounds`/`gap_seconds`/`stop_reason`）。"读不到"期间查登录态**退避**（第 1 轮必查、之后最多间隔 3 轮，**不做指数退避**）；**恢复当轮不查**（列表可读即已登录），只在"0 行"或"这一轮走了整树重扫"这两种**可疑成功**时补查（5–10ms）。`panel()` 里 `login_probes`/`login_probe_skipped` 可查。测试 `tests/test_linux_monitor_resilience.py` 34 例 |

---

## 三、注册表里 `implemented` 但 note 为空（23 项）

这些项**没有写明验证方式**，不等于没验证，但**无法从注册表判断是否验证过**。
按风险从高到低：

| 类别 | 项 | 说明 |
|---|---|---|
| **路径类** | `Tools.where_wxid_folder` / `where_msg_folder` / `where_db_folder` / `where_chatfiles_folder` / `where_video_folder` / `where_favoriteTemp_folder` | ✅ **本轮已实测 6 个全部 exists=True**（见 §二 B） |
| **身份类** | `Tools.get_current_wxid` | ✅ 本轮验证与目录名一致（见 §二 C） |
| **会话读取** | `Messages.dump_sessions` / `dump_recent_sessions` | 有 3×3 与真机读取支撑，但 note 未写 |
| **监听类** | `Monitor.listen_on_sessionList` / `listen_on_newMessages` | 轮询实现；**漏检窗口**未量化 |
| **导航类** | `Navigator.open_collections` / `open_contacts` | 能打开，内容读取受限 |
| **工具类** | `Tools.activate_chatList` / `select_chatList` / `get_search_result` / `collapse_contacts` / `find_Popover` / `match_duration` / `is_scrollable` / `get_next_item` | 逻辑简单但缺真机证据 |

**建议**：后续每项至少补一条"验证方式"到 note，避免"看起来 done"。

---

## 四、维护规则

1. 任何**靠推测写的参数**（控件名、坐标、路径、正则），实现后**必须尽快实测**；
2. 实测修正后，**必须**登记到本文件 §一，写清"原推测 → 实测 → 日期 → 影响"；
3. 无法立即验证的，登记到 §二 并写明风险与建议；
4. **`implemented` 状态的 note 应写明验证方式**（真机 / 单测 / 未验证）。
| 24 | 「聊天信息」按钮有 AT-SPI 名称 | 早前一轮记录：`button '聊天信息' @(1374,102,28,28)` 存在 | **不存在**。2026-12-01 两方各自独立 dump：×62 只有两条 `button '更多' (193,881,36,36)`（嵌套层级各一），name/description 里**没有任何含「聊天信息」的节点**。当时那条结论**无法回溯**（没留 dump） | 2026-12-01 | **教训**：这类"我读到了某节点"的结论**必须附当时的完整 dump**（或至少 role+name+rect+快照时间）；**单条 name 不能当证据**。与 #21「存在≠正确」同族，但这次错的是"取证方式"本身：读到的节点可能随状态变化，也可能根本没读到。另注：`更多` 矩形已从 (193,886) 漂到 (193,881) —— 见 #25 |

| 26 | `is_logged_in()` 与 `session_rows()` 必定一致 | 会话列表能读 = 已登录，两者应当同时为真 | 点「进入微信」后**立刻**采样：`session_rows()` 已能读到 13 行，而 `is_logged_in()` 仍返回 **False**（登录窗尚未消散）。约 2s 后稳定为 True（5/5 采样） | 2026-12-01 | 影响监听：`_SessionListener` 在 `NotFoundError` 时会问 `is_logged_in()`，**瞬时假阴性会把"跳过"升级成 `ListenAbandoned`（长跑监听被误杀）**。修法（未实现，见 LINUX.md §9.3）：返回 False 时等 2 轮复核，仍 False 才放弃 |

## 二十七、"探错状态/探错位置"一日四例（2026-12-03，合并注记）

同一天里四次推翻旧结论，全部源于**探测时的状态/位置不对**而不是实现变了：

1. `children()` 读的是**绑定时快照**：滚动/切分区后返回残影行（Tools._fresh_rows 同族，今天又中两次）；
2. **面板状态相关**：聊天信息/资料页的可见控件随点击切换，dump 必须带状态上下文（#24 的延续）；
3. **设置页探错分类**：「自动下载大小」在「账号与存储」页，旧结论在「通用」页找，误记"无输入框"；
4. **字段渐进渲染**：资料页先出一半字段，读快照会把半成品当最终值（用"连续两次解析一致"兜底）。

方法论：**凡"没有 X"的结论，必须写明探测时的状态/位置**；**凡写入操作，必须读回校验**；
**读不到语义的控件一律 fail-closed**；对旧结论复用前先复测。

## 二十八、:99 输入层故障——机制已定位，持有者未定（2026-12-04 03:5x）

**行为签名（已用独立客户双重确认）**：XWarpPointer 运动事件正常分发（悬停高亮
可见），但 **ButtonPress/Release 与 KeyPress/Release 从不被分发给任何 X 客户**
（WeChat 与 xmessage 均无响应，xmessage OK 键是纯 X 层探针）。

**X 层证据链**：
* `xinput test-xi2` 根级监听：**Raw**ButtonPress/RawButtonRelease/RawKeyPress/
  RawKeyRelease **全部到达**（XTEST 注入本身完好），但**常规（非 Raw）Button/Key
  事件缺席** —— 在"原始->常规"分发转换处被消费；
* 这正是**根作用域被动抓取（XI2 XIGrabButton/XIGrabKey on root）或等价的服务端
  消费**的签名：截走 press/key、放过 motion；
* 卡键排除（强制 mouseup 1/2/3 无效）；设备树正常（XTEST+Xvfb slaves 均挂在
  master 上）；进程清单干净（DISPLAY=:99 全员为基线：WeChat 家族/门户/a11y 总线）。

**排除清单（逐一实测无效）**：Firefox 残窗（已关，无变化）；
xdg-desktop-portal-gnome/-gtk（重启，无变化）；WeChatAppEx/RadiumWMPF
webview 助手（重启，无变化）；窗口堆叠（raise/lower 均无效）；卡键（无）。

**未定**：持有者进程不可见（xlclients/xtrace 均不可用）。剩余两条路：
(a) 装 xtrace 类工具做 X 协议级抓取者定位；(b) remedy #2 重启 Xvfb :99
（代价：微信需重登扫码，需协调人/老板决定）。**起始时刻 2026-12-03 21:47**
（恰在并行线 Firefox 落到 :99 之后），机制层根因已明，持有者待定。

### #28 补完（2026-12-04 04:1x）——持有者结论：**不是客户持抓，是 X 服务端设备状态损坏**

xtrace 已在机（/usr/bin/xtrace，无需安装）。追加实验结论：

1. **XI1 面损坏实证**：`xinput get-button-map`/`set-button-map`（XI1 XOpenDevice
   路径）对任一设备均报 **XI_BadDevice，且请求里出现从未指定的 device id 0x17**
   —— XInput 扩展的设备注册表状态不一致；
2. XI2 面完好（`xinput list --id-only` = 2 4 6 3 5 7；`test-xi2` 收 Raw 事件）；
3. 全部客户侧嫌疑清空：门户三件套（xdg-desktop-portal/-gnome/-gtk +
   document/permission）、WeChatAppEx/RadiumWMPF 助手、Firefox 残窗——逐一
   重启/关闭无效；`DISPLAY=:99` 进程清单全员为基线，**没有任何客户持有可清的
   抓取**；xmessage（纯 X 层探针）复测依旧无响应；
4. **定性**：raw->core 分发损坏 + XI1 设备表损坏 = **Xvfb 内部 XInput 状态损坏**
   （起点 2026-12-03 21:47，并行线输入工具活动期）。客户侧无可清对象——
   这不是"抓取"模型，是服务端状态；**唯一修复 = 重启 Xvfb :99（remedy #2）**，
   代价：微信需重登扫码（老板授权中）。
5. 若重启后复现，下一嫌疑是并行线的输入注入工具触发 Xvfb XInput 扩展竞态
   （xtrace 代理注入客户端可抓现行，留作复发时的取证路径）。
