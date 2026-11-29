# 右键菜单测绘报告（结论已更正）

> **重要更正**：上一版报告说"菜单在 AT-SPI 不可见、截图也没有"——**那是错的**。
> 真实原因是**右键坐标没点在气泡上**：消息行宽 937px，气泡只占最右侧一小块。
> 点在气泡上之后，菜单**完整暴露在 AT-SPI 里**，还带着坐标。
>
> 环境：wechat-bin 4.1.13.29 / Xvfb `:99` 1600×1000 `-dpi 96` / 简体中文
> 时间：2026-11-29 08:47–09:00

## 1. 为什么之前点不到

| 消息项矩形 | 试过的右键 x | 气泡实际范围 | 结果 |
|---|---|---|---|
| `(481,176,937,57)` | `left+300` = 781 | `1285..1345` | 落在空白区 → 无菜单 |
| 同上 | `right-150` = 1268 | 同上 | 差 17px，仍落在气泡外 → 无菜单 |
| 同上 | **`right-100` = 1318** | 同上 | ✅ 命中气泡 |

自己发的消息气泡**右对齐**、对方消息**左对齐**，所以 `menu.open_message_menu()` 两种都试
（`right-100` 与 `left+100`），命中即返回。

## 2. 菜单在 AT-SPI 里的样子

右键后 `xwininfo -root -tree` 新增一个顶层窗口：

```
0x20005c "wechat": ("wechat" "wechat")  162x360+1315+192  +1315+192
```

AT-SPI 里它是 `wechat` 应用下的一个独立窗口，10 个 `menu item` 全部可读、带屏幕坐标：

| # | 菜单项 | 坐标 | 尺寸 |
|---|---|---|---|
| 1 | 复制 | (1319,197) | 152×33 |
| 2 | 放大阅读 | (1319,230) | 152×33 |
| 3 | 翻译 | (1319,263) | 152×34 |
| 4 | 搜一搜 | (1319,297) | 152×33 |
| 5 | 转发... | (1319,339) | 152×33 |
| 6 | 收藏 | (1319,372) | 152×33 |
| 7 | 多选 | (1319,405) | 152×33 |
| 8 | 提醒 | (1319,438) | 152×34 |
| 9 | 引用 | (1319,472) | 152×33 |
| 10 | 删除 | (1319,514) | 152×33 |

证据：`evidence/menu-bubble.json`、`evidence/menu-items.json`、`evidence/menu-open-items.png`。

## 3. 键盘路径

`Shift+F10` / `Menu` / `Ctrl+Shift+F10` 三种都**没有**让消息菜单出现
（AT-SPI 无 `menu item`、X 窗口无新增、截图无菜单）。原因很可能是：
点击消息后焦点落在**聊天 frame**（实测 `get_focused_element()` 返回 `文件传输助手`），
没有落在消息项上，所以键盘上下文菜单无从唤起。

**结论：必须走右键气泡 + 坐标**，但菜单项本身用 AT-SPI 定位（不需要盲点）。

## 4. Windows 版对照

Windows 的 `WeChatTools` 里右键菜单用的是
`descendants(control_type='MenuItem')` 再按 `title` 匹配（如 `reply_with_quote`
里 `for m in main_window.descendants(control_type='MenuItem')`）。
Linux 侧完全一样：`role='menu item'` + `name` 匹配，**语义一一对应**，
只是菜单挂在独立顶层窗口下、而不是主窗口子树里。

## 5. 已实现的受控菜单层

`src/pyweixin/linux/menu.py`：

* `open_message_menu()`：右键气泡（左右各试一次）→ 等菜单元件出现；
* `find(items, name)`：**必须唯一命中**，0 个或多个都报错；
* `click()`：默认只允许 `引用/复制/收藏/多选/提醒/放大阅读`（`ALLOWED_SAFE_ITEMS`），
  `删除`/`转发` 等一律 `MenuItemBlocked`；点击前截图、点击后检查模态框。

真机验证（2026-11-29）：

```
菜单项: ['复制','放大阅读','翻译','搜一搜','转发...','收藏','多选','提醒','引用','删除']
删除被拦截: MenuItemBlocked
点击 引用 -> 输入框出现引用预览
引用回复真发 -> 回读: "... 引用回复验证 v2\n引用 天枰座 的消息 : hii..."
```

## 6. 聊天信息面板入口：**未能可靠定位**

按授权尝试用 AT-SPI 定位「聊天信息」入口（禁止盲坐标），逐个排除：

| 入口 | 实测结果 |
|---|---|
| 点聊天标题文字 `label[文件传输助手]` (497,106) | **无反应**（无面板、无开关、无新帧） |
| 标题栏无标签按钮 `(1356,106) 20×?` | 打开的是**「与"文件传输助手"的聊天记录」**（聊天记录窗口，不是聊天信息） |
| 标题栏无标签按钮 `(1380,106) 10×?` | **弹确认框**（判定为“清空/退出”类，已取消，不点确定） |
| 具名按钮「聊天记录」(1352,102) | **弹确认框**（已取消） |
| 侧边栏「更多」 | 无菜单可读 |

**结论**：微信 4.1.13.29 Linux 的「聊天信息」入口没有可读标签，位置也不在
标题栏常见的 ⋯ 上；继续试只能盲点，而盲点已经触发过两次「退出登录」和若干
「确定/取消」确认框。**因此本轮停止，没有打开聊天信息面板，也没有读/改任何开关。**

## 7. 仍未解决：会话列表右键菜单

对会话列表项右键**没有**出现菜单（AT-SPI 与截图都没有）。
期间还两次出现 **「确定退出登录？」模态框**（AT-SPI 也看不到它，只能靠截图发现），
均已点「取消」、登录态完好。

**结论**：会话级菜单（置顶/免打扰/改备注/删除好友）**不能用右键路径**，
需要改走「聊天信息面板」（点聊天标题栏的 ⋯）。该入口尚未验证，
且存在"看不见的模态框"风险，**暂停**，等进一步授权或人工确认入口位置。

## 8. 复现

```bash
PYTHONPATH=src python3 - <<'PY'
from pyweixin import linux
from pyweixin.linux import menu
from pyweixin.linux.runtime import Runtime, RuntimeConfig, set_default_runtime
from pyweixin.linux.safety import SafetyPolicy, AllowList
rt = Runtime(config=RuntimeConfig(policy=SafetyPolicy(dry_run=True,
             allow=AllowList({'文件传输助手'}))))
set_default_runtime(rt)
msg = [e for e in rt.message_elements() if 'hii' in e.window_text()][0]
items = menu.open_message_menu(rt, msg)
print([i.name for i in items])
menu.close(rt)
PY
```
