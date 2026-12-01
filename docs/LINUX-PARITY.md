# Linux 对齐计划与基线（S0）

> 目标：把 `pyweixin` 在 Linux 上**按 Windows 的公开接口面**补齐，而不是另起一套 API。
> 口径：以 pyweixin（微信 4.x）的 141 个公开名为分母；pywechat 3.9 独有的 88 个接口不计入。
>
> 机器可读版本：[`api-surface.json`](api-surface.json)（每次改注册表后重新生成）。
> 偏差登记：[`DEVIATIONS.md`](DEVIATIONS.md)；真发规程：[`LIVE-TEST.md`](LIVE-TEST.md)。

## 1. 对齐率基线（真机验证轮之后）

| 指标 | S0 | S1 | S2 | S3-1 | S3-A | **S4** |
|---|---|---|---|---|---|---|
| Windows 公开名总数 | 141 | 141 | 141 | 141 | 141 | **141** |
| A 级（可对齐） | 56 | 55 | 55 | 55 | 55 | **54** |
| B 级（有偏差） | 77 | 78 | 78 | 78 | 78 | **79** |
| C 级（不可行） | 8 | 8 | 8 | 8 | 8 | **8** |
| 可达分母（141 − C） | 133 | 133 | 133 | 133 | 133 | **133** |
| 已实现 | 11 | 23 | 28 | 43 | 62 | **62** |
| **对齐率（已实现 / 可达）** | 8.27% | 17.29% | 21.05% | 32.33% | 46.62% | **46.62%** |
| 对齐率（已实现 / 全部） | 7.80% | 16.31% | 19.86% | 30.50% | 44.0% | **44.0%** |

> **S4 说明（2026-12-01）**：本轮**没有提升对齐率**，这是有意的。做了两件事：
> ① 新增 Linux 独有扩展 `Tools.acquire_single_instance` / `is_single_instance_held`
> （`flock` 单实例锁，12 项单测含跨进程互斥）—— 但**刻意不写进注册表**，
> 因为注册表是 Windows 公开接口面，混进扩展会虚增对齐率（见 §3.1）；
> ② 把剩余 71 项 planned 逐条摸底，产出 [`UNALIGNED.md`](UNALIGNED.md)
> ——「无法对齐清单」，其中 **4 个问题需要用户决策**，7 条只需点头接受差异。
>
> 也就是说：**对齐率卡在 46.62% 不是因为我做不动，而是因为剩下的项要么卡在
> 需要用户决策的入口（危险区规则、自绘面板），要么是 B 级已知偏差需要用户接受。**

> `Messages.reply_with_quote` 已**恢复 implemented**：之前的"菜单不可见"是坐标打偏导致的，
> 点在气泡上后菜单 10 项全部可读（`docs/MENU-MAP.md`），真机引用回复已验证通过。

> A 级从 56 降到 55、B 级从 77 升到 78，是因为 `Navigator.find_friend_in_SessionList`
> 的第二项返回值改成了 `ChatRow`（信息更多，但不完全同形），据此从 A 调到 B。

> 分母排除 C 级是刻意的：把"不可能"算进分母会让对齐率永远上不去，也不反映真实进度。

### 3.1 Linux 独有扩展不计入对齐率

`Tools.acquire_single_instance` / `Tools.is_single_instance_held` 是 Linux 侧补的
护栏（上游 Windows 连 `CreateMutex` 都没用），**不进 `_registry.py`**。

原因：`_registry.py` 由 `scripts/gen_registry.py` 用 AST 扫 Windows 源码生成，
它的 `len(SPECS)` 必须恒等于 141。混进 Linux 扩展会让分母变大、已实现数变多，
**对齐率被虚增**。已有单测锁死这个不变式：
`tests/test_linux_single_instance.py::TestExtensionNotInRegistry`
（断言 `len(SPECS)==141` 且扩展名不在注册表内，同时扩展在 `Tools` 门面上可用）。

目标：**可达项对齐率 ≥ 85%**，即 `implemented ≥ 113 / 133`。

## 2. 分级定义

| 级别 | 含义 | 判定标准 | 典型手段 |
|---|---|---|---|
| **A** | 可对齐 | 用现有 AT-SPI + XTest 能做出与 Windows 一致的行为 | 树查询、点击、键盘、剪贴板、窗口操作 |
| **B** | 有偏差 | 能实现，但需要额外手段，行为有可记录的差异 | 截图+像素、OCR、滚动重绘、GTK 文件对话框、WebView a11y |
| **C** | 不可行 | 无头环境缺硬件，或重 Web 容器不可靠 | —— |

C 级目前只有 8 项（见 §6），全部是音视频设备类与重 Web 容器类。
**"不可行"不等于"做不到"，而是"在这个部署形态下不划算"**。

## 3. 状态机

每个名字只有三种状态，迁移规则如下：

```
                  ┌──────────────┐
   注册表登记 ──▶ │   planned    │ ──实现并测试──▶ implemented
                  └──────┬───────┘
                         │
                         │ 评估后判定不可行（需在 DEVIATIONS/LINUX-PARITY 说明）
                         ▼
                  ┌──────────────┐
                  │  infeasible  │ ◀── C 级唯一合法状态
                  └──────────────┘
```

约束（由 `tests/test_linux_parity.py` 强制）：

1. `grade == 'C'` **当且仅当** `status == 'infeasible'`；
2. `status` 只允许 `implemented / planned / infeasible`；
3. `implemented` 的成员必须是真实实现，**不能是桩**（测试会检查 `_linux_spec` 标记）；
4. 任何 `planned` / `infeasible` 成员**必须存在且可调用**，抛 `NotImplementedError`
   并带上等级、状态、阶段、原因 —— **绝不允许 AttributeError**。

### 为什么不用 AttributeError

上层（尤其是自动生成的调用方）无法区分"这个接口不存在"和"我们还没做"。
`hasattr()` 探测会得到错误结论，`getattr(..., default)` 会静默降级。
保留名字 + 抛带原因的 `NotImplementedError`，能让问题在第一次调用时就暴露清楚。

## 4. 目录结构

```
src/pyweixin/linux/
├── __init__.py     # WeChatAuto / Tools / Navigator 门面 + summary/describe/surface
├── auto.py         # 与 Windows 同名的类（薄委托，无 AT-SPI 细节）
├── compat.py       # 注册表、A/B/C 分级、别名、桩生成、finalize
├── _registry.py    # 自动生成的 141 条数据（勿手改）
├── runtime.py      # 驱动注入、懒连接、重连、异常归一化、安全策略接线
├── safety.py       # AllowList / RateLimiter / AuditLog / dry_run
├── models.py       # ChatRow / Message / Contact / GroupMember（frozen + to_dict）
├── empirical.py    # 经验常量（未读正则、气泡方向阈值、类型前缀…）
└── files.py        # 本地文件库直读（不碰 UI）
```

分层原则：**越往下越"脏"**。
`auto.py` 只做签名与委托 → `runtime.py` 管生命周期与错误 → `linux_auto.py` 管具体动作
→ `platform/linux/*` 才碰 AT-SPI / XTest。

## 5. 按类汇总

| 类 | 总数 | A | B | C | 已实现 |
|---|---|---|---|---|---|
| Tools | 31 | 25 | 6 | 0 | 6 |
| Navigator | 27 | 17 | 6 | 4 | 4 |
| Contacts | 16 | 0 | 16 | 0 | 0 |
| Messages | 13 | 5 | 7 | 1 | 1 |
| utils | 11 | 1 | 9 | 1 | 0 |
| FriendSettings | 10 | 0 | 10 | 0 | 0 |
| Files | 6 | 2 | 4 | 0 | 0 |
| Moments | 6 | 0 | 6 | 0 | 0 |
| Settings | 6 | 6 | 0 | 0 | 0 |
| Collections | 5 | 0 | 5 | 0 | 0 |
| Monitor | 4 | 0 | 4 | 0 | 0 |
| AutoReply | 2 | 0 | 2 | 0 | 0 |
| Call | 2 | 0 | 0 | 2 | 0 |
| ColorMatch | 2 | 0 | 2 | 0 | 0 |

## 6. 已实现的 59 项

### S0（11 项）

| 名字 | 说明 |
|---|---|
| `Navigator.open_weixin` | 启动（未运行）或附着主窗口 |
| `Navigator.connect_weixin` | 仅附着 |
| `Navigator.capture_Login_QRCode` | 登录二维码截图 |
| `Navigator.open_dialog_window` | 按名字打开会话（幂等） |
| `Messages.send_messages_to_friend` | 发文本（受 dry_run 策略约束，默认不真发） |
| `Tools.is_weixin_running` | `/proc` 扫描 |
| `Tools.where_weixin` | 可执行文件路径 |
| `Tools.get_weixin_version` | 扫二进制得版本号 |
| `Tools.language_detector` | 读 `WeChatAppEx --lang=` |
| `Tools.get_weixin_hwnd` | 返回 X11 window id（B 级：语义等价非等同） |
| `Tools.move_window_to_center` | `xdotool` 摆位 |

### S1（12 项新增）

| 名字 | 说明 |
|---|---|
| `Messages.dump_sessions` | 会话列表全量 dump（名称/时间/预览） |
| `Messages.dump_recent_sessions` | 按 Today/Yesterday/Week/Month/Year 过滤 |
| `Messages.send_messages_to_friends` | 批量发送，逐条过安全闸 |
| `Messages.check_new_messages` | 未读汇总；默认**不打开**会话 |
| `Navigator.find_friend_in_SessionList` | 只读查找，返回 (bool, ChatRow) |
| `Tools.is_my_bubble` | 截图看头像判方向（与 Windows 同一套启发式） |
| `Monitor.listen_on_sessionList` | 会话列表监听（可中断） |
| `Monitor.listen_on_newMessages` | 同上，带变化明细 |
| `Monitor.listen_on_chat` | 当前会话内新消息监听（可中断） |
| `utils.get_new_message_num` | 未读总数，**无未读返回 0** |
| `utils.scan_for_new_messages` | 扫一遍返回 {会话: 未读数} |
| `utils.parse_messages` | 正文/发送者/类型三元组 |

### S2（5 项新增）

| 名字 | 说明 | 真机状态 |
|---|---|---|
| `Files.send_files_to_friend` | 单会话发文件（剪贴板 uri-list / 对话框两条路） | 待许可 |
| `Files.send_files_to_friends` | 多会话发文件 | 待许可 |
| `Messages.reply_with_quote` | 右键气泡 → AT-SPI 找「引用」→ 回复 | ✅ 真机通过 |
| `utils.At` | 群里 @ 成员（逐字触发弹层） | 待测试群 |
| `utils.At_all` | @所有人 | 待测试群 |

### S3 第一批（15 项新增）

| 名字 | 说明 | 备注 |
|---|---|---|
| `Tools.where_wxid_folder` 等 5 个 `where_*` | 账号目录 / db / msg / 聊天文件 / video / 收藏缓存 | 纯文件系统 |
| `Tools.get_current_wxid` | 由"热点文件 mtime 最新"的账号目录推导 | 不读进程参数 |
| `Tools.match_duration` | `'30s'/'2min'/'1h'` → 秒 | 复用 `empirical.parse_duration` |
| `Tools.is_scrollable` | 滚一下看首末项是否变化，然后恢复 | 有副作用（滚动），只读 |
| `Tools.get_next_item` | 取列表项的下一个 | 纯函数 |
| `Navigator.open_contacts` | 打开通讯录（只读导航） | 返回**定位器**而非元素 |
| `Contacts.get_friends_info` | 联系人分区名称列表 | 虚拟列表滚动 + 去重 |
| `Contacts.get_groups_info` | 群聊分区名称列表 | 先点分区头展开 |
| `Messages.pull_messages` | 向上滚动读历史（原型） | 重叠合并，不做名字去重 |
| `Messages.dump_chat_history` | 同上 + 关键字过滤（原型） | —— |

> 原型指标（真机 L1）：通讯录滚 3 屏 → 每屏 17/16/16/17 行、去重后 23 个名字、重复命中 34；
> 文件传输助手滚 5 屏 → 12 条消息，时间正序、无丢失。

### S3-A 组（4 项新增）

| 名字 | 说明 | 备注 |
|---|---|---|
| `Contacts.get_wecom_friends_info` | 「企业微信联系人」分区 | 展开分区 + 滚动采集 |
| `Contacts.get_offAcc_info` | 「公众号」分区 | Linux 上公众号/服务号合并为一个分区 |
| `Contacts.get_serAcc_info` | 「服务号」分区 | 同上，与 `get_offAcc_info` 返回同一份 |
| `utils.get_focused_element` | 当前键盘焦点元素 | AT-SPI 的 `FOCUSED` 状态 |

真机 L1（1600×1000，窗口 1240×880）：

| 分区 | 表头声明 | 实采 | 说明 |
|---|---|---|---|
| 企业微信联系人 | 13 | 11 | 差 2，同名条目被去重 |
| 公众号、服务号 | 36 | 32 | 两个方法结果一致（合并分区） |
| 联系人 | 275 | 17 | 原型只取前几屏，未做全量 |
| 焦点元素 | —— | `tool bar/导航` | 可用 |

> **"A 组 12 项"实际只有 4 项可做**：其余 `get_recent_groups` / `get_tags` 在「通讯录管理」
> 窗口里，该窗口的入口按钮**没有可读标签**（实测点了也不弹菜单）；`get_*_detail` 系列
> 需要打开具体联系人的资料页（属 B 组）；`check_new_friends` 需要「新的朋友」页面。
> 这些都需要额外授权或进一步探测，没有硬做。

### S3 免许可组（3 项新增）

| 名字 | 说明 | 真机 |
|---|---|---|
| `utils.parse_chat_history` | 解析"正文 + 时间戳"，返回四元组 | 纯函数，单测覆盖 |
| `utils.traverse_chatList` | 读**当前已打开**会话的消息为 `(正文, 发送者, 类型)` | L1 通过（5 条） |
| `Messages.search_chat_history` | 顶部搜索框搜索，**只搜不点结果** | L1 通过（3 条结果，会话未切换） |

> 搜索的安全设计：输入前用"名字 + 矩形包含"双重校验焦点是否真的在搜索框
> （实测点击后 FOCUSED 落在它的容器 filler 上、名字为空）；确认不了就抛
> `SearchUnsafe` 放弃输入；**全程不按回车**（回车会选中第一个结果并打开会话）。

### S3 零许可组 2（8 项新增）

| 名字 | 说明 | 真机 |
|---|---|---|
| `Files.export_wxfiles` | 本地聊天文件导出（纯文件系统） | ✅ 清单预览 18 个 / 2.7 MB |
| `Files.export_videos` | 同上，只取 video | ✅ 同机制 |
| `Tools.find_Popover` | 找可见浮层，**不点** | ✅ 无误报（返回 None） |
| `Tools.collapse_contacts` | 收起已展开的通讯录分区 | ✅ 收起 1 个 |
| `Tools.cancel_pin` | 取消窗口置顶（EWMH） | ✅ 返回 True |
| `Tools.activate_chatList` | 聚焦消息列表 | ✅ |
| `Tools.select_chatList` | 选中最新一条非系统消息 | ✅ 命中最后一条 |
| `Tools.get_search_result` | 在已展开的搜索结果里查名字，**不点** | ✅ 无列表时返回 None |

> `Tools.collapse_contact_manage` **仍是 planned**：代码已就绪，但通讯录管理窗口入口未开放
> （DEVIATIONS 6.15），无法真机验证，不冒充完成。

**导出的三条硬规则**（见 `linux/exporter.py`）：

1. **必须显式传 `target_folder`**，没有默认目录（避免静默批量拷贝）；
2. **先清单后复制**：清单阶段就校验 `max_files` / `max_bytes`，超限直接报错，**一个文件都不拷**；
3. **拒绝把目标设在微信数据目录内**（或其上级），防止自我复制/污染。

默认 `dry_run=True`：只返回清单（文件名/数量/字节），不复制。

### S3 打开窗口组（2 项）

| 名字 | 说明 | 真机 |
|---|---|---|
| `Navigator.open_collections` | 打开收藏面板并读取条目，**不点条目** | ⚠️ 读到 16 条，但期间出现过一次模态框（已取消并复原，见 DEVIATIONS 6.20） |
| `Navigator.search_friend` | 搜索好友：只输入、**不选中不回车**，返回结果 | ⚠️ 焦点校验在"收藏视图残留"时会安全拒绝（`SearchUnsafe`） |

**其余"打开窗口"类仍是 planned**，原因是入口不可靠定位（实测结论）：

| 入口 | 实测结果 |
|---|---|
| 侧边栏「更多」 | 点了没有出现可读菜单项（AT-SPI 里读不到） |
| 聊天工具栏「聊天记录」 | 该按钮只在特定视图出现，本次未复现 |
| 「设置 / 笔记 / 聊天文件 / 通讯录管理 / 添加朋友 / 我的资料」 | 入口都在「更多」菜单或图标按钮里，菜单不可读 |
| 「聊天信息」「独立窗口」 | 需要点聊天标题栏/拖拽，入口未确认 |

按授权里的规矩：**入口不能可靠定位就不硬猜坐标**，所以这些保持 planned 而不是标成已完成。

### 本地文件库（`linux/files.py`，不计入 141 项）

| 能力 | 说明 |
|---|---|
| `index_by_conversation` | 按会话聚合数量/字节/类型分布 |
| `index_by_kind` | 按类型聚合，含涉及多少个会话 |
| `manifest` | 导出清单（相对路径 + 大小 + mtime + 会话），可 `json.dumps` |
| `ui_file_names` | 从消息里抽 `[文件] xxx` 的文件名 |
| `reconcile` | 聊天可见文件 ↔ 本地库对账（matched / missing_locally / unlisted） |

真机：18 个文件（17 other + 1 doc），按会话聚合正常；当前会话无文件卡片，
对账结果 `unlisted_locally=18`（符合预期）。

### Linux 扩展接口（不在 141 项里）

这些是 Linux 侧为了好用额外提供的，Windows 没有同名方法：

| 名字 | 说明 |
|---|---|
| `Messages.send_file(friend, file)` | 发单个文件 |
| `Messages.send_image(friend, image)` | 发单张图片 |
| `Messages.send_files(friend, files)` | 一次发多个文件 |
| `Messages.send_at(friend, members, message)` | @ 成员的便捷入口 |
| `Messages.send_at_all(friend, message)` | @所有人 |
| `Messages.forward_message(source, target, quote_text)` | 转发文本（Windows 4.x 无转发 API） |

C 级 8 项：`Call.voice_call`、`Call.video_call`、`Messages.send_audios_to_friend`、
`utils.process_audios`、`Navigator.open_channels`、`Navigator.search_channels`、
`Navigator.open_miniprogram_pane`、`Navigator.search_miniprogram`。

## 7. 阶段路线

| 阶段 | 范围 | 可达项 | 累计对齐率 | 备注 |
|---|---|---|---|---|
| **S0**（本次） | 骨架、注册表、门面、安全、基线 | 12（已实现 11） | **8.3%** | 115 项测试 |
| **S1**（已完成） | 消息与会话：会话 dump、未读、监听 diff、方向判定、引用 | +12（余 10 项：`reply_with_quote`、`open_*` 系列窗口） | **17.29%** | 12/22 完成 |
| **S2**（已完成 5/32） | 媒体发送、引用、@、转发 | +5 | **21.05%** | 其余（自动回复、save_media、监听封装）留待后续 |
| **S3**（进行中 31/39） | 上述 + 打开窗口（收藏/搜索好友） | +31 | **45.11%** | 剩余：资料页/群成员/设置类，均需授权 |
| **S4** | 生态：朋友圈、收藏、设置、本地文件导出 | +28 | **100%** | 另有 6 项 C（视频号/小程序/通话） |

> "累计对齐率" = 该阶段结束时已可达项 / 133。目标是 **≥85%**，即做到 S3 收尾
> 或 S4 完成一半即可达成；剩余部分留作精度打磨。

## 8. 工程约定

**改注册表**：分级与备注写在 `scripts/gen_registry.py` 的 `OVERRIDES` / `IMPLEMENTED`
里，然后：

```bash
python3 scripts/gen_registry.py          # 重新生成 src/pyweixin/linux/_registry.py
python3 scripts/gen_api_surface.py       # 重新生成 docs/api-surface.json
python3 -m unittest discover -s tests    # 全绿
```

**不要**手改 `_registry.py`（文件头已标注自动生成），否则 `--check` 会失败。

**新增实现**：在 `auto.py` 对应类上写同名方法，把 `scripts/gen_registry.py` 里的
`IMPLEMENTED` 加上该名字并重新生成 —— 注册表状态会自动从 `planned` 变 `implemented`。

**安全默认**：`SafetyPolicy.dry_run = True`。任何真发都必须显式
`SafetyPolicy.live(...)`，并按 [`LIVE-TEST.md`](LIVE-TEST.md) 的规程执行。

## 附录 A：全量清单（141 条）

> 由 `scripts/gen_api_surface.py` 同源数据生成。

| 名字 | 等级 | 状态 | 阶段 | 备注 |
|---|---|---|---|---|
| `Navigator.capture_Login_QRCode` | A | implemented | S0 | 已实现：登录二维码截图 |
| `Navigator.connect_weixin` | A | implemented | S0 | 已实现：附着已运行的主窗口 |
| `Navigator.open_add_friend_panel` | A | planned | S1 |  |
| `Navigator.open_chatfiles` | A | planned | S1 |  |
| `Navigator.open_chatinfo` | A | planned | S1 |  |
| `Navigator.open_collections` | A | implemented | S1 |  |
| `Navigator.open_contacts` | A | implemented | S1 |  |
| `Navigator.open_contacts_manage` | A | planned | S1 |  |
| `Navigator.open_dialog_window` | A | implemented | S0 | 已实现：按名字打开会话（幂等） |
| `Navigator.open_friend_profile` | A | planned | S1 |  |
| `Navigator.open_my_profile` | A | planned | S1 |  |
| `Navigator.open_note` | A | planned | S1 |  |
| `Navigator.open_seperate_dialog_window` | A | planned | S1 |  |
| `Navigator.open_settings` | A | planned | S1 |  |
| `Navigator.open_weixin` | A | implemented | S0 | 已实现：启动/附着主窗口 |
| `Tools.activate_chatHistoryList` | A | planned | S2 |  |
| `Tools.activate_chatList` | A | implemented | S2 |  |
| `Tools.activate_momentsList` | A | planned | S2 |  |
| `Tools.cancel_pin` | A | implemented | S3 | 裸 Xvfb 无窗口管理器时返回 False（不报错） |
| `Tools.collapse_contact_manage` | A | planned | S3 | 实现已就绪，但通讯录管理窗口入口未开放（DEVIATIONS 6.15），无法真机验证 |
| `Tools.collapse_contacts` | A | implemented | S2 |  |
| `Tools.find_Popover` | A | implemented | S2 |  |
| `Tools.get_current_wxid` | A | implemented | S2 |  |
| `Tools.get_next_item` | A | implemented | S2 |  |
| `Tools.get_search_result` | A | implemented | S2 |  |
| `Tools.get_weixin_version` | A | implemented | S0 | 已实现：扫二进制版本号 |
| `Tools.is_scrollable` | A | implemented | S2 |  |
| `Tools.is_weixin_running` | A | implemented | S0 | 已实现：扫描 /proc |
| `Tools.language_detector` | A | implemented | S0 | 已实现：读 WeChatAppEx --lang= |
| `Tools.match_duration` | A | implemented | S2 |  |
| `Tools.move_window_to_center` | A | implemented | S0 | 已实现：xdotool 摆位 |
| `Tools.select_chatHistoryList` | A | planned | S2 |  |
| `Tools.select_chatList` | A | implemented | S2 |  |
| `Tools.where_chatfiles_folder` | A | implemented | S2 |  |
| `Tools.where_db_folder` | A | implemented | S2 |  |
| `Tools.where_favoriteTemp_folder` | A | implemented | S2 |  |
| `Tools.where_msg_folder` | A | implemented | S2 |  |
| `Tools.where_video_folder` | A | implemented | S2 |  |
| `Tools.where_weixin` | A | implemented | S0 | 已实现：固定路径探测 |
| `Tools.where_wxid_folder` | A | implemented | S2 |  |
| `WeChatAuto.Files.export_videos` | A | implemented | S4 | 纯文件系统操作，直接读 ~/.xwechat 与 ~/Documents/xwechat_files |
| `WeChatAuto.Files.export_wxfiles` | A | implemented | S4 | 纯文件系统操作 |
| `WeChatAuto.Messages.dump_recent_sessions` | A | implemented | S1 |  |
| `WeChatAuto.Messages.dump_sessions` | A | implemented | S1 |  |
| `WeChatAuto.Messages.send_messages_to_friend` | A | implemented | S0 | 已实现并真机验证：发文本 + 回读校验；支持 at_members/at_all |
| `WeChatAuto.Messages.send_messages_to_friends` | A | implemented | S1 | 多会话循环发送 |
| `WeChatAuto.Settings.Log_out` | A | planned | S4 |  |
| `WeChatAuto.Settings.auto_download_size` | A | planned | S4 |  |
| `WeChatAuto.Settings.change_fontsize` | A | planned | S4 |  |
| `WeChatAuto.Settings.change_language` | A | planned | S4 |  |
| `WeChatAuto.Settings.change_style` | A | planned | S4 |  |
| `WeChatAuto.Settings.notification_alert` | A | planned | S4 |  |
| `utils.get_focused_element` | A | implemented | S3 | AT-SPI 的 FOCUSED 状态，已实现 |
| `Navigator.find_friend_in_SessionList` | B | implemented | S1 | 第二项返回 ChatRow 而非窗口对象（更有用，但不完全同形） |
| `Navigator.open_chatSearch_window` | B | planned | S3 | 搜索窗口结构需适配 |
| `Navigator.open_chat_history` | B | planned | S3 | 聊天记录窗口 + 虚拟列表 |
| `Navigator.open_friend_moments` | B | planned | S4 | 同上 |
| `Navigator.open_moments` | B | planned | S4 | 需 --force-renderer-accessibility 才有 a11y 树 |
| `Navigator.open_search` | B | planned | S4 | 搜一搜为独立 Web 窗口 |
| `Navigator.search_friend` | B | implemented | S1 | 只搜索不打开会话（Windows 会切换到该聊天） |
| `Navigator.search_official_account` | B | planned | S4 | 文章内容在 Web 容器内 |
| `Tools.about_weixin` | B | planned | S4 | 关于页信息需解析 |
| `Tools.get_weixin_hwnd` | B | implemented | S0 | 返回 X11 window id 而非 HWND（语义等价） |
| `Tools.is_group_chat` | B | planned | S1 | 群聊标题栏是否有可读成员数 label 待实测 |
| `Tools.is_my_bubble` | B | implemented | S0 | 截图 + 像素判定（与 Windows 同一套启发式） |
| `Tools.is_sns_at_bottom` | B | planned | S4 | 朋友圈列表底部判定 |
| `Tools.where_userlib_folder` | B | planned | S4 | 路径需从进程参数推导 |
| `WeChatAuto.AutoReply.auto_reply_messages` | B | planned | S2 | 依赖未读识别，精度低于 Windows |
| `WeChatAuto.AutoReply.auto_reply_to_friend` | B | planned | S2 | 依赖监听 diff + 消息方向判定 |
| `WeChatAuto.Collections.cardLink_to_url` | B | planned | S4 | 卡片链接需解析 |
| `WeChatAuto.Collections.collect_offAcc_articles` | B | planned | S4 | 文章列表在 Web 容器内 |
| `WeChatAuto.Collections.save_files` | B | planned | S4 | 收藏文件另存 |
| `WeChatAuto.Collections.save_notes` | B | planned | S4 | Markdown 导出需转换 |
| `WeChatAuto.Collections.take_notes` | B | planned | S4 | 笔记编辑器控件需实测 |
| `WeChatAuto.Contacts.check_my_info` | B | planned | S3 |  |
| `WeChatAuto.Contacts.check_new_friends` | B | planned | S3 | 有账号风险，不建议自动化 |
| `WeChatAuto.Contacts.get_common_groups` | B | planned | S3 | 资料页「共同群聊」区块 |
| `WeChatAuto.Contacts.get_friend_profile` | B | planned | S3 | 资料页自绘内容 |
| `WeChatAuto.Contacts.get_friends_detail` | B | planned | S3 | 资料页多为自绘标签，字段完整性需实测 |
| `WeChatAuto.Contacts.get_friends_info` | B | implemented | S3 |  |
| `WeChatAuto.Contacts.get_groupMembers_info` | B | planned | S3 |  |
| `WeChatAuto.Contacts.get_groups_info` | B | implemented | S3 | 依赖搜索结果面板结构 |
| `WeChatAuto.Contacts.get_offAcc_detail` | B | planned | S3 | 同上 |
| `WeChatAuto.Contacts.get_offAcc_info` | B | implemented | S3 | Linux 客户端把公众号与服务号合并为一个分区，两个方法返回同一份列表 |
| `WeChatAuto.Contacts.get_recent_groups` | B | planned | S3 |  |
| `WeChatAuto.Contacts.get_serAcc_detail` | B | planned | S3 | 同上 |
| `WeChatAuto.Contacts.get_serAcc_info` | B | implemented | S3 | 同上：与 get_offAcc_info 共用「公众号、服务号」分区 |
| `WeChatAuto.Contacts.get_tags` | B | planned | S3 | 通讯录管理界面分区遍历 |
| `WeChatAuto.Contacts.get_wecom_friends_detail` | B | planned | S3 | 同上 |
| `WeChatAuto.Contacts.get_wecom_friends_info` | B | implemented | S3 |  |
| `WeChatAuto.Files.export_recent_files` | B | planned | S3 | 同上 |
| `WeChatAuto.Files.save_chatfiles` | B | planned | S3 | 聊天文件窗口遍历 + 另存 |
| `WeChatAuto.Files.send_files_to_friend` | B | implemented | S2 | 已真机验证：剪贴板 text/uri-list 可发 txt；图片走 image/png 也可 |
| `WeChatAuto.Files.send_files_to_friends` | B | implemented | S2 | 同上 |
| `WeChatAuto.FriendSettings.add_new_friend` | B | planned | S3 | 可行但有封号风险 |
| `WeChatAuto.FriendSettings.block_friend` | B | planned | S3 | 同上 |
| `WeChatAuto.FriendSettings.change_privacy` | B | planned | S3 | 权限面板需逐项适配 |
| `WeChatAuto.FriendSettings.change_remark` | B | planned | S3 |  |
| `WeChatAuto.FriendSettings.clear_chat_history` | B | planned | S3 |  |
| `WeChatAuto.FriendSettings.delete_friend` | B | planned | S3 | 不可逆操作，需 dry_run 保护 |
| `WeChatAuto.FriendSettings.get_common_groups` | B | planned | S3 | 同 Contacts.get_common_groups |
| `WeChatAuto.FriendSettings.mute_notification` | B | planned | S3 |  |
| `WeChatAuto.FriendSettings.pin_chat` | B | planned | S3 |  |
| `WeChatAuto.FriendSettings.star_friend` | B | planned | S3 |  |
| `WeChatAuto.Messages.accept_group_invitation` | B | planned | S3 | 邀请卡片为自绘控件，靠文本定位 |
| `WeChatAuto.Messages.check_new_messages` | B | implemented | S1 | 无 UIA 私有属性，未读只能按 [N条] 文本推断 |
| `WeChatAuto.Messages.dump_chat_history` | B | implemented | S3 | 同上；长历史需反复滚动 |
| `WeChatAuto.Messages.message_chain` | B | planned | S2 | 接龙面板控件结构需实测 |
| `WeChatAuto.Messages.pull_messages` | B | implemented | S3 | 列表虚拟化，需滚动 + 等待重绘 |
| `WeChatAuto.Messages.reply_with_quote` | B | planned | S2 | 右键上下文菜单未在 AT-SPI 暴露（实测无 menu 元素、X 窗口无新增），无法安全定位 |
| `WeChatAuto.Messages.save_media` | B | planned | S2 | 右键另存为 + GTK 文件对话框 |
| `WeChatAuto.Messages.search_chat_history` | B | implemented | S3 | 搜索窗口结构需按版本适配 |
| `WeChatAuto.Moments.dump_friend_posts` | B | planned | S4 | 同上 |
| `WeChatAuto.Moments.dump_recent_posts` | B | planned | S4 | 朋友圈是内嵌 Chromium，文本可能拿不全，需 OCR 兜底 |
| `WeChatAuto.Moments.like_friend_posts` | B | planned | S4 | 同上 |
| `WeChatAuto.Moments.like_posts` | B | planned | S4 | Windows 本身就用像素识别按钮，Linux 可照做 |
| `WeChatAuto.Moments.post_moments` | B | planned | S4 | 选图走文件对话框；发布面板自绘 |
| `WeChatAuto.Moments.post_notes` | B | planned | S4 | 同上 |
| `WeChatAuto.Monitor.listen_on_chat` | B | implemented | S2 | 用「列表项 name 序列 diff」替代 runtime_id |
| `WeChatAuto.Monitor.listen_on_newMemberJoin` | B | planned | S3 | 无 class_name，退化为文本前缀匹配 |
| `WeChatAuto.Monitor.listen_on_newMessages` | B | implemented | S2 |  |
| `WeChatAuto.Monitor.listen_on_sessionList` | B | implemented | S2 |  |
| `utils.At` | B | implemented | S2 | @ 弹层需逐字输入触发；本轮按授权只做 dry_run，未在群里真发 |
| `utils.At_all` | B | implemented | S2 | 同上 |
| `utils.ColorMatch.click_gray_ellipsis_button` | B | planned | S4 | 同上 |
| `utils.ColorMatch.click_green_send_button` | B | planned | S4 | ffmpeg 截图 + RGB 判定 |
| `utils.NativeChooseFolder` | B | planned | S2 | 换成 GTK portal 文件对话框 |
| `utils.get_new_message_num` | B | implemented | S1 | 无 FullDescription(30159)，只能逐项累加 |
| `utils.parse_chat_history` | B | implemented | S3 | 同上 |
| `utils.parse_messages` | B | implemented | S1 | 无 class_name，按文本前缀推断类型 |
| `utils.scan_for_new_messages` | B | implemented | S1 | 无 automation_id，靠名称正则 |
| `utils.traverse_chatHistoryList` | B | planned | S3 | 同上 |
| `utils.traverse_chatList` | B | implemented | S3 | 无焦点元素接口，改列表枚举 + 滚动 |
| `Navigator.open_channels` | C | infeasible | S4 | 视频号是重 Web 容器（WeChatAppEx），无头下渲染与 a11y 树不可靠 |
| `Navigator.open_miniprogram_pane` | C | infeasible | S4 | 小程序是重 Web 容器，无头下不可靠 |
| `Navigator.search_channels` | C | infeasible | S4 | 同上 |
| `Navigator.search_miniprogram` | C | infeasible | S4 | 同上 |
| `WeChatAuto.Call.video_call` | C | infeasible | S4 | 无头服务器无摄像头，通话无意义 |
| `WeChatAuto.Call.voice_call` | C | infeasible | S4 | 无头服务器无麦克风/扬声器，通话无意义 |
| `WeChatAuto.Messages.send_audios_to_friend` | C | infeasible | S2 | 发送语音需要录音设备，无头环境不可行 |
| `utils.process_audios` | C | infeasible | S2 | 依赖 sounddevice 播放音频以录制语音，无头环境不可行 |
