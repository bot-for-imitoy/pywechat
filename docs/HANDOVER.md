# 交接文档（2026-12-02，第 36 轮后）

> 一页看完：能做什么、不能做什么、环境怎么起、最容易踩的坑、测试怎么跑、先看哪三个文件。

## 1. 现在能做什么

| 能力 | 入口 | 已知限制 |
|---|---|---|
| 读会话列表 | `linux_auto.session_rows()` / `LinuxWeChat.session_rows()` | 走子树快照快路径：**中位 15–20ms**（整树重扫 2.5–3.4s）；失效自动 fallback 并计数（`session_list_stats()`） |
| 读消息 | `read_messages(count)` / `Messages.pull_messages()` | 只读**可见**行；`type` 靠文本启发；**`sender` 恒 `None`**（结构决定，见 §2） |
| 发文本 | `Messages.send_messages_to_friend(friend, msgs)` | live 需 `SafetyPolicy.live(names=...)`；**>2000 字自动转 txt 发文件**；发送后回读校验，两次不出现才判失败 |
| 发文件/图片 | `Messages.send_file` / `send_image` | 走剪贴板 uri-list；可 `strategy='dialog'` 兜底 |
| 监听会话列表 | `monitor.listen_on_session_list(...)` | 单轮 poll **10.5ms**（实测）；列表暂时消失会跳过并计数；未登录有 2 轮宽限；连续 60 轮/5 分钟放弃 |

### 1.1 监听延迟（到达→发现）：**未取得实测分布**

> **监听延迟（到达→发现）：未取得实测分布。**
> 理论窗口 ≈ `interval + 单轮 poll`（0.5s + 10.5ms）；三次长跑（300s / 2400s / 10800s）
> 合计 **0 个有效样本**，因监控期间无外部消息到达（`events: []`、`rounds` 正常：
> 20042 轮、`skipped=0`、`stop_reason=duration`）。
> **获取方法**：在有真实流量的时段（白天群消息约 2 分钟/条）跑
> `scripts/latency_dual.py --duration 10800`；需要 ≥3 样本才出分布。
> **尺子刻度（已测得，可用）**：探针自身间隔 median **0.1347s** / p95 **0.1496s**
> （max 0.36s，n=**79,472**，比早前 0.116s / n=20,336 那次更可信）——即任何延迟
> 估计的误差下限。

**为什么三次都拿不到**：本机没有第二个活跃账号，且长跑落在夜间，群聊无流量。
=> 要拿到样本，必须选"白天群活跃"的时段重跑，**不是脚本的问题**。

**不要把"没测到"写成"窗口约 1 秒"**——那会把理论值当实测值。
| 异常处理 | 同上 | 切页→跳过计数；未登录→`ListenAbandoned`；其它异常原样抛 |

## 2. 明确**不能**做什么（每条一句话原因）

| 项 | 原因（取证位置） |
|---|---|
| 消息级 `sender` | 群聊消息项 `name` 只有正文、**无子节点**，`class_name()/automation_id()` 恒 `''`；Windows 靠消息项内 Button 子控件（WIN32-PARITY §8） |
| 群设置项（群公告/转让/解散） | 4.13.13.29 下 `聊天信息` 面板首屏与"管理模式"两层**只观察到 `添加`/`移出`**；**限定**：关键词集合由我们拟定，未覆盖其它可能叫法（§9.13.7–9.13.9） |
| `Tools.where_userlib_folder` | Linux 主进程 cmdline 只有 `/opt/wechat/wechat`，全机无 `--user-lib-dir`（WIN32-PARITY §6.5） |
| `Monitor.listen_on_newMemberJoin` | 需 `class_name()=='mmui::ChatItemView'` 区分系统消息；Linux 无 class_name，可见区无系统消息样本 |
| `Settings.change_language` | 语言下拉有缺陷（MENU-MAP 9.7），真机不可用 |
| `close_weixin=True` | **策略性不做**：关掉需重新扫码，与无人值守矛盾；确需关闭用显式 `close()` |
| 「更多」菜单 | 点击落在内部匿名 24×24 图标按钮上，菜单不弹；矩形在 881/886 之间漂 → **fail-closed**，签名制拒绝点击 |

## 3. 环境怎么起（**每次开工必做**）

```bash
cd /home/bot-for-imitoy/workspace/pywechat-linux
bash scripts/session_up.sh     # Xvfb :99(1600x1000@dpi96) + 私有 dbus + AT-SPI
bash scripts/wechat_up.sh      # /opt/wechat/wechat
source scripts/env.sh          # DISPLAY/DBUS_SESSION_BUS_ADDRESS/QT_LINUX_ACCESSIBILITY_ALWAYS_ON
python3 -c "import sys;sys.path.insert(0,'src');from pyweixin import platform;print(platform.backend().desktop().app_name())"  # 必须是 wechat
```

登录窗两形态：**有 `button '进入微信'`**（当前登录用户 XX）→ 点它；
**二维码**（80×80 墨迹、无「进入微信」）→ **停手，请人类扫码**。

## 4. 最容易踩的 5 个坑（按危险程度）

1. **`ok=True` + 0.0s 的"发送成功"是 dry-run 假象**（#22）。E2E 必须同时验"耗时合理 + 回读命中"。
2. **失效的 AT-SPI 代理不报错**：控件销毁后 `get_name()` 仍返回旧值、`get_child_count()` 仍是旧数，只有 `SHOWING=False` 与 `get_extents()=0x0` 能识别（#20）。
3. **"存在"≠"正确"**（#21）：`where_favoriteTemp_folder` 指错目录但 `exists=True` 通过验收。验证基准必须来自上游语义。
4. **节点存在性是状态相关的**（#24 三次互相矛盾的 dump）：dump 必须带上下文（当前会话/是否登录）。
5. **测量脚本的 bug 会伪装成被测对象的 bug**（#23）：出现物理上不可能的数字（延迟 51s 而理论上界 0.51s）先怀疑测量代码。

附加：**会话行要点"标题区"不是行中心**（中心落在预览区，不切换，9/9 验证）；**「聊天信息」面板需要 hover 0.3s 再点**。

## 5. 测试怎么跑

```bash
source scripts/env.sh
python3 -m unittest discover -s tests -p "test_*.py"     # 462 个，约 53s
```

* **不需要**真实微信：绝大多数用假快照/假 driver；无 `DBUS_SESSION_BUS_ADDRESS` 或 AT-SPI 不可用时**skip 而不是崩溃**。
* 真机相关：`scripts/session_subtree_check.py`（会话列表快路径六项验收）、`scripts/e2e_live.py`（真发，默认 dry-run，`--live` 才发且只允许「文件传输助手」）、`scripts/latency_dual.py`（延迟双频对拍）。

## 6. 接手先看这三个文件

1. `docs/VERIFIED-ASSUMPTIONS.md` —— 26 条"我们以为知道但错了"的清单，含方法论；
2. `docs/WIN32-PARITY.md` —— 逐行对齐记录 + **无法对齐清单** + 缺口表；
3. `src/pyweixin/platform/linux/subtree.py` —— 会话列表快路径与失效校验（最常改的地方）。
