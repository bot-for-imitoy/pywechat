# 插件消费面 · Windows↔Linux 逐方法对照（2026-12-11）

> 背景：dsh 微信插件（独立项目）依赖本库。老板令：逐方法对照 Windows 实现，
> Linux 是"勉强适配"处**直接搬 Windows**（只在平台真的挡路时适配）。
> 本表=插件消费的六个面；结论：2 处直搬、2 处已本就同源、2 处平台强制作适配（有据）。

| 方法面 | Windows 实现 | Linux 现状 | 本轮动作 |
|---|---|---|---|
| **open_chat（含搜索兜底）** | `Navigator.open_dialog_window`：会话列表精确名命中（automation_id `session_item_<name>`）；搜不到走顶部搜索 `SearchEdit.set_text` -> `SearchListItems` **精确标题**取行 | 行名精确匹配 + `_norm_title` 归一（去 (N) 尾缀）；搜索兜底按「段落（功能/联系人）+精确名」挑行 | **已修**（12-10）：建议行会静默吞点击——改为实体段优先+精确名次序+点后真校验；测试隔离（用窗注入 x11）。段落启发式=**平台强制作适配**（Linux 搜索下拉混着"建议行/实体行"，Windows 的 SearchListView 无此分裂），已注释说明 |
| **read_chat 行解析** | `traverse_chatList`+`parse_messages`：时间行走 `Message_Timestamp_pattern`（Uielements）；系统消息靠 class_name（`mmui::ChatItemView` 等）；`Special_Labels`（已置顶/消息免打扰）文本剥离 | **本轮直搬**：`LinuxWeChat.read_messages` 改用 Windows 同源正则（WIN_MSG_TIME 全量模式）+ WIN_LABELS 剥离；class_name 无 -> 文本兜底 `_TIME_ONLY`（保留） | ✅ 直搬正则/标签；class_name 判定=平台强制无（AT-SPI 无 class_name） |
| **方向/发送者信号** | 两条腿：①`traverse_chatList` 头像按钮名（Button+ListItem 成对）取**发送者**；②`Tools.is_my_bubble` **像素**判 self/other | ①头像按钮在 Linux AT-SPI **不存在**（WIN32-PARITY §8，实测行无子节点）-> sender 恒 None（三态契约）；②`Tools.is_my_bubble` **两侧同源**（Windows 也是像素启发式） | ✅ 新增 `read_messages(with_direction=True)` 干净信号（self/other/unknown，走 is_my_bubble）；发送者=平台强制无，契约不变 |
| **unread 徽标解析** | `new_message_pattern`=`\n\[(\d+)条\]`；`dump_sessions`/`listen_on_sessionList` 用它 | `empirical.parse_chat_row`：`UNREAD_BRACKET`=`\[(\d+)条\]`（同款+行级更稳）+`UNREAD_TEXT` 扩展变体 | ✅ 本就同源（对照确认） |
| **会话标题匹配** | `find_friend_in_SessionList`：automation_id `session_item_<name>` **精确名** | 无 automation_id（AT-SPI）-> `_norm_title` 归一精确匹配（(N) 尾缀是 Linux 表头特有） | ✅ 平台强制作适配（已注释）；归一后与 Windows 语义一致 |
| **send_text** | `_compose_and_send`：`set_text`/粘贴 -> `pyautogui alt+s` -> **回读校验** | `_compose_and_send`：剪贴板粘贴 -> 合成键 -> **回读校验**（同一闭环） | ✅ 本就同源（21:57 后 6/6 回读实证） |

## 平台强制项（无法直搬，均有据）
1. **发送者不可得**：Windows 靠头像 Button；Linux AT-SPI 消息行无子节点（探针+WIN32-PARITY §8）。
   契约：`sender=None`（确定拿不到，不是未实现）。
2. **class_name 判型**：AT-SPI 无 class_name -> 文本前缀推断（`_classify`/empirical）。
3. **搜索下拉的段落分裂**：Windows SearchListView 无"建议行"，Linux 有 -> 实体段优先。

## 插件组移交优先级（2026-12-11 HANDOFF §4）→ 落点

| # | 移交项 | 问题 | 本轮落点（pywechat） |
|---|---|---|---|
| H1 | open_chat 无界阻塞 | sleep(1.0)+_wait(8s) 叠加；幂等/校验不足 | **已改**：单一总时限 8s 贯通全流程；入口幂等保留；打开后硬校验（标题 frame 归一化相等，不符抛 NotFoundError）；搜索兜底改轮询不再裸睡。Windows 参照 auto_reply_to_friend 的「打开+确定性元素校验」形状 |
| H2 | list_chats/snapshot >15s | 全树走查 | **已改**：`message_list_view()` 接入 `CachedSubtreeChildren` 子树快路径（同 session_list_view 的 15ms 级机制，min_items=0 空会话合法）；新增 `rows()`（名字+坐标）读取面 |
| H3 | menu 静默失败 | 清理脚本溯源于此 | **已改**：`open_message_menu` 失败必带上下文（尝试落点/消息矩形/消息文本/当前会话） |
| H4 | 方向/发送者 | Windows 头像按钮法**不可直搬**（Linux 行 children=0，移交组探针证实） | **已改**：`read_messages(with_direction=True)` 暴露 self/other/unknown（与 Windows `Tools.is_my_bubble` **同一像素启发式**，他们的门 20/20 实证）。**⚠️ 对老板「直接搬 Windows」的一处偏离，待她裁定**：Windows 的按钮名取发送者在 Linux AT-SPI 无对应物 |
| H5 | 解析缺口 | 裸星期行/纯 emoji 名 | **已改**：时间行过滤补齐裸星期/昨天/今天；emoji 标题原样保留（_norm_title 只裁 (N) 数字尾缀）；测试钉死 |
| H6 | 切窗后陈旧快照 | 0.3s TTL 坑 | **已改**：`open_chat` 入口 `session.invalidate()` 强制刷新（与 _wait 内部刷新双保险） |
