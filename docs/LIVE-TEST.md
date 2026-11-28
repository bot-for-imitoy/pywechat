# 真机发送规程（LIVE-TEST）

> 适用范围：任何会**真正发出去**的验证（文本、文件、图片、@、引用…）。
> 默认 `SafetyPolicy.dry_run = True`，所以"忘记关掉"的后果是**什么都不发**，
> 而不是发错人。下面这套规程是"确实要验证"时才执行的最小动作集。

## 0. 铁律

1. **只允许发给白名单会话**：`文件传输助手`，以及事先约定的测试群。
   白名单外的任何会话都不得打开、不得发送。
2. **每轮 ≤ 3 条**，同一会话内两次发送间隔 **≥ 2 秒**，每分钟全局 **≤ 10 条**。
3. **不得发给真实联系人**（包括群里的真人）。测试群必须是自建群。
4. **日志不得记录消息正文**，只记长度与 `sha256[:8]`（`AuditLog` 已强制）。
5. 出现以下任一情况**立即熔断并停止**：
   * 连续 2 次发送失败 / 回读不一致；
   * 当前会话意外变成非白名单会话；
   * 微信弹出任何非"发送失败"的对话框；
   * 进程崩溃或 a11y 树消失。

## 1. 四步流程

### 第 1 步：dry-run 演练（不碰 UI）

```python
from pyweixin.linux import runtime
from pyweixin.linux.safety import SafetyPolicy, AllowList

policy = SafetyPolicy(dry_run=True, allow=AllowList({'文件传输助手'}))
runtime.set_default_runtime(runtime.Runtime(config=runtime.RuntimeConfig(policy=policy)))

from pyweixin import WeChatAuto
WeChatAuto.Messages.send_messages_to_friend('文件传输助手', ['dry-run 演练'])
# -> DryRunResult(would_send=True, friend='文件传输助手', length=..., digest=...)
```

检查点：

- [ ] 返回 `DryRunResult`，**没有**任何 UI 动作；
- [ ] `~/.cache/pyweixin/linux-audit.jsonl` 里出现一条 `dry_run=true` 记录；
- [ ] 记录里**没有正文**（只有 `length` 与 `digest`）。

### 第 2 步：只读确认（不发送）

```python
from pyweixin import linux
print(linux.default_runtime().is_logged_in())        # True
print([r.name for r in linux.default_runtime().session_rows()][:10])
print(linux.default_runtime().current_chat())
```

检查点：

- [ ] 已登录；
- [ ] 会话列表里能看到白名单目标；
- [ ] 没有打开任何非白名单会话。

### 第 3 步：单条真发 + 回读

```python
policy = SafetyPolicy.live(names={'文件传输助手'}, min_interval=2.0, per_minute=10)
runtime.set_default_runtime(runtime.Runtime(config=runtime.RuntimeConfig(policy=policy)))

WeChatAuto.Messages.send_messages_to_friend('文件传输助手', ['[pyweixin] live-test 1/1'])
```

检查点：

- [ ] 发送成功且**回读内容一致**（`send_message` 内部已做后置校验）；
- [ ] 会话标题仍是白名单目标；
- [ ] 审计里 `dry_run=false` 一条、`ok=true`。

### 第 4 步：收尾

```python
runtime.set_default_runtime(None)   # 丢掉 live 运行时
```

- [ ] 记录当次 `audit` 的 `tail(10)` 摘要（**不要贴正文**）；
- [ ] 截图存 `evidence/`（如需），文件名带时间戳；
- [ ] 在 `docs/LINUX-PARITY.md` 对应条目上把状态从 `planned` 改 `implemented`。

## 2. 熔断后的处理

| 情况 | 动作 |
|---|---|
| 发送失败但消息已进列表 | 记为"部分成功"，不重试（避免重复消息） |
| 回读不一致 | 停止本轮，人工检查微信状态 |
| 会话被切到非白名单 | 立即停止，`runtime.set_default_runtime(None)` |
| 出现未知弹窗 | 停止，截图后人工处理 |

**不要**用"再发一条试试"来排查问题 —— 那正是误发的来源。

## 3. 各阶段的真发范围

| 阶段 | 允许真发的对象 | 说明 |
|---|---|---|
| S0 | **不需要真发** | 只有只读能力 + dry_run，验收不需要发送 |
| S1 | 文件传输助手 | 会话/未读/监听，先只读，最后单条验证 |
| S2 | 文件传输助手 + 自建测试群 | 文件/图片/@/引用 |
| S3 | 同上 | 通讯录/群成员是只读；好友设置**不在真机验证**（不可逆） |
| S4 | 同上 | 朋友圈发布需单独书面确认 |

## 4. 禁止事项

- ❌ 向真实联系人/真实群成员发送任何内容；
- ❌ 在真机上执行删除好友、拉黑、退群、清空聊天记录（不可逆）；
- ❌ 把消息正文、账号、二维码写进日志或提交到仓库；
- ❌ 在没有 dry-run 演练记录的情况下直接真发；
- ❌ 用 `while True` 循环做发送重试。

## 5. 相关代码

| 关注点 | 位置 |
|---|---|
| 白名单 / 限速 / 审计 / dry_run | `src/pyweixin/linux/safety.py` |
| 发送入口（唯一） | `src/pyweixin/linux/runtime.py` → `Runtime.send_text` |
| 底层发送 + 回读校验 | `src/pyweixin/linux_auto.py` → `LinuxWeChat.send_message` |
| 日志路径 | `~/.cache/pyweixin/linux-audit.jsonl`（可用 `XDG_CACHE_HOME` 覆盖） |
