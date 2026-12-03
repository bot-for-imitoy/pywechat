# Porting inventory — Windows side → Linux side

> **Scope (per re-scope 2026-12-03):** the Linux side must implement **only features that
> already exist on the Windows side**. Both WeChat clients are Qt-based, so the client's
> UI structure and the automation approach (UI tree walk / click / read text) are the same;
> **only the platform-native bottom layer differs** (UIA→AT-SPI, win32 clipboard→X11
> selections, winreg→filesystem/proc, win32gui→X11/EWMH, pycaw/sounddevice→ALSA/PulseAudio).
> This inventory therefore (a) enumerates every Windows-side public function, (b) marks its
> Linux status, and (c) for each missing item states the **exact bottom-layer difference**
> that must be implemented.
>
> **Status as of 2026-12-03** (commit `9202516` + this round). Sources of truth:
> `src/pyweixin/linux/_registry.py` (AST-generated from the Windows source), 
> `docs/WIN32-PARITY.md`, `docs/MENU-MAP.md`, `docs/windows-only-inventory.md`, and
> fresh empirical probes against real WeChat (wechat-bin 4.13.x on Xvfb :99).
>
> **Round log (2026-12-03):** bottom-layer gaps BL-2/BL-3/BL-4/BL-5 are **ported and
> tested** (commits `b81104b` `feat(system)`, `d5638f6` `feat(dialogs)`): full
> `WinSettings.SystemSettings` (15/15) + `utils.NativeChooseFolder`; tests 462 → **516**.
> BL-1 stays substituted (no bus data, §0.1) and BL-9 stays mechanical UI-flow work.
>
> **Round log 2 (2026-12-03 evening, after boss login):** real-client verification of
> BL-2/BL-4/成员列表 passed twice (commit `e9e5789` + fresh re-run). Porting batch 1:
> `Tools.is_group_chat` and `Messages.save_media` implemented + live-verified
> (`save_media` reuses the BL-2 dialog driver;3 real-driver bugs found & fixed en
> route: menu modal interlock cancelling the save dialog, shared timeout budget,
> stale ghost-rect rows); registry drift fixed — 5 functions were **already
> implemented but registered planned**; 4 moved to `implemented` with honest
> caveats (`open_chatinfo`, `Settings.Log_out`, `change_language`,
> `auto_download_size`) while `Tools.collapse_contact_manage` **deliberately stays
> `planned`** (its guard test `test_manage_still_planned`: no entry point →
> don't claim done). Registry 67 → **73 implemented**, 60 planned; tests **516 → 539**.
>
> **Round log 3 (2026-12-03 night, batch 2 — chat-history chain):**
> `Navigator.open_chat_history` + `Tools.activate_chatHistoryList` /
> `select_chatHistoryList` + `utils.traverse_chatHistoryList` implemented and
> **live-verified** (private chat: 5 history rows; media tabs are thumbnail grids —
> 4 thumbs on 图片与视频, 5 filenames on 文件). Real-client bugs found & fixed:
> history-window title leaked into `current_chat()` (broke re-entry), stale-snapshot
> reads across tab switches (`children()` binds old snapshots — same family as
> Tools._fresh_rows), media tabs have no `list '聊天记录'` container (grid
> fallback), `is_selected` never fires (select returns End-last item). Also fixed:
> bare `descendants()` **requires selectors** on real elements (walk `children()`
> recursively instead — `dialogs._dialog_scope` was silently falling back to the
> buggy rect path). Registry 73 → **77 implemented**; tests 539 → **558**.
>
> **Round log 4 (2026-12-03 late, batch 3 — Contacts profile family):**
> `Navigator.open_friend_profile`, `Contacts.get_friend_profile`,
> `Contacts.get_common_groups` implemented and **live-verified** (郭柄谦: 8/8
> profile fields read incl. 微信号/地区/添加时间; common groups 3/3 by clicking
> the **value label** — clicking the row itself is a NOOP). Notable fix:
> `panels.open_chat_info` still drove the **retired ink coordinate** (1396,113)
> which is exactly the click that pops the 确定退出登录 confirm (MENU-MAP 9.8);
> the modal interlock caught it live and now the semantic `button '聊天信息'`
> path (9.13.8) is back-ported into it. `get_friend_profile(head_image=...)`
> raises NotImplementedError (avatar export chain not ported). Registry 77 →
> **80 implemented** (alignment **60.2%**); tests 558 → **568**.
>
> **Round log 5 (2026-12-03 night 2 — Settings partials re-verification, ordered):**
> `auto_download_size` **refuted the old "size 不生效" note** — the setting is on
> the **账号与存储** page (the earlier probe looked in 通用) and *does* have a
> numeric input (`text ''` beside 自动下载小于/MB的文件): live round-trip 30→30,
> restored 20→20 with readback. The nameless toggle is deliberately not clicked
> (unreadable semantics). `change_language` verified **structurally only**
> (language combo exists, value 跟随系统) — no switch performed, because the
> documented defect (2nd dropdown open leaves a node-less popup, may not switch
> back) makes it unsafe mid-session. Counts unchanged (both were already
> `implemented`); notes corrected. Suite 568 → **574**.
>
> **Round log 6 (2026-12-03 night 3, batch 4b — Contacts loop + guards):**
> `Contacts.get_friends_detail` implemented and **live-verified** (contacts-row
> click opens the same profile pane; loop reads distinct people correctly after
> adding two freshness guards: stale-pane rejection (`previous` must change) and
> a stability check (two identical consecutive parses) — the single stale-state
> bug made two iterations read the *same* person before the fix). `get_tags` /
> `get_recent_groups` / `check_new_friends` **stay `planned` by guard test**
> (`TestPlannedGuards`): they depend on the 通讯录管理 window whose entry is
> unreachable (DEVIATIONS 6.15), and check_new_friends additionally carries an
> account-ban risk. Registry 80 → **81 implemented**; tests 574 → **581**.
>
> **Decision (2026-12-03, provisional, pending boss): `change_language` stays
> structural-only (option b).** No live language switch on the boss's client —
> the documented defect (2nd dropdown open leaves a node-less 282×177 popup, may
> not switch back) makes it unsafe without her explicit opt-in. **Option (a) is
> recorded here as an available verification she may authorize later**: attempt
> 跟随系统 → 简体中文 → back with careful rollback and screenshot evidence at
> each step. `Log_out` remains untouchable (verification = logging her out).
>
> **Evidence-discipline consolidated note (2026-12-03):** this session hit *four*
> instances of "an earlier conclusion was probed in the wrong state/spot" —
> (1) `children()` reads bind-time snapshots (stale rows across scroll/tab
> switches), (2) panel state-dependence (chat-info/profile panes toggle with
> clicks), (3) the settings auto-download note probed the wrong category page,
> (4) progressive pane rendering (half-loaded profile fields read as final).
> The counters that caught them: readback verification, change/stability
> detectors (`previous` + double-parse), fail-closed on unreadable controls, and
> re-probing before trusting any note. See `docs/VERIFIED-ASSUMPTIONS.md` #27.
>
> **Round log 7 (2026-12-03 night 4, batch 4 — my-profile openers):**
> `Navigator.open_my_profile` + `Contacts.check_my_info` implemented and
> **live-verified** (avatar slot above sidebar 微信 button, (211,110); fields
> cross-checked against the settings-page account block — 天枰座 /
> Xiao_874216562 / wxid_lc4t3h1tr15h12). Two more wrong-spot bugs caught live
> and pinned with decoy tests: the own-profile marker `微信号：` exists in
> *friend* profiles too (region-scoped now), and the nickname heuristic picked
> the title-bar `置顶` (y-band tightened). Remaining batch-4 openers
> (`open_chatfiles`, `open_add_friend_panel`, `open_note`) queued next.
> Registry 81 → **83 implemented**; tests 581 → **588**.
>
> **Round log 8 (2026-12-03 night 5, batch 5 — FriendSettings):**
> `star_friend` (star/unstar round-trip verified live; real label is
> **不再设为星标朋友**, not 取消星标朋友), `change_remark` (set → verify →
> restore round-trip; **remark replaces the display name everywhere** — session
> rows/search retarget — and the original remark 郭柄谦 had to be restored by
> its transient name; final state byte-checked back to original), and
> `clear_chat_history` (cancel-only policy **pinned by unit test** — the 确定
> coordinate can never be clicked with confirm=False; live reach-and-cancel did
> not reach the confirm this session — click NOOP, history verified intact —
> reported plainly and deferred). `delete_friend` / `block_friend` /
> `change_privacy` implemented with unit coverage only, **live deliberately not
> exercised** (destructive, per boss policy). Live debugging caught two more:
> a **detached 922×892 WeChat window covered the panel** (clicks silently
> missed; xdotool window list found it) and ghost `dialog` nodes tripping the
> modal interlock (real-geometry requirement added). Registry 83 → **90
> implemented** (alignment **67.7%**); tests 588 → **604**.
>
> **Round log 9 (2026-12-03 night 6, batch-4 tail probes):** the three remaining
> openers were probed against the live client with honest outcomes —
> `open_chatfiles`: 「聊天文件」button **not present** in the probed states
> (group header shows only 聊天记录/语音通话/聊天信息/从手机导入; MENU-MAP 9.13.8
> saw it once → state-dependent); `open_add_friend_panel`: the Linux equivalent
> entry `快捷操作` (441,103, next to the search box = Windows's QuickActionsButton)
> exists but is the same **fail-closed inner-icon trap** as「更多」(hover/click/
> dblclick all NOOP); `open_note`: blocked tonight by `open_collections` flaking
> on accumulated panel state (previously verified — clean-state retest next).
> All three stay `planned`, pinned in `TestPlannedGuards` — **no fake
> completion**. Suite 604 ✅ unchanged.
>
> **Round log 10 (2026-12-03 night 7, batch 6 code + live-input anomaly):**
> `message_chain` + `accept_group_invitation` **implemented with 9 unit tests**
> (probe-map flow: paste-`#接龙` → 编辑接龙表格 → separate chain window →
> fields → 发起 / 取消→退出; `commit=False` paths pin that 发起接龙 / 接受 are
> **never clicked** — the boss's destructive policy encoded in the tests).
> **Live verification blocked by a UI input-layer anomaly**: since the parallel
> work line's Firefox window appeared on :99, WeChat shows hover highlights but
> **clicks and keyboard events don't activate** (ground-truthed by screenshots;
> stacking raise/lower cycles don't help; pointer contention ruled out — stable
> cursor). The leftover `#接龙` input card is inert (never auto-sends). Registry
> 90 → **92 implemented** (alignment 69.2%); tests 604 → **613**.
>
> **Round log 11 (2026-12-03 night 8, batch 7 — Collections code):**
> `Collections.cardLink_to_url` + `Collections.save_files` **implemented with 8
> unit tests**, composed entirely from previously verified primitives
> (right-click menu driver + clipboard read + the live-verified
> `save_pasted_file`). The delete-collections-card branch is destructive →
> **unit-tested only, live forbidden without explicit human authorization**
> (policy encoded). Live-verified `message_chain`/openers remain blocked by the
> :99 input anomaly (long-press test included — activation events dead while
> motion works; Firefox bisect inconclusive after its window content closed).
> Registry 92 → **94 implemented** (alignment **70.7%**); tests 613 → **621**.
>
> **Round log 12 (2026-12-03 night 9, batch 8 — Collections notes):**
> `Navigator.open_note` + `Collections.take_notes` + `Collections.save_notes`
> **implemented with 12 unit tests total in the collections suite** (Windows
> chains composed: collections→first-item→note window; CJK via clipboard;
> files via the verified clipboard-file paste; Ctrl+S save; note export via
> `Notes2MD` + favoriteTemp cache diffing — `where_favoriteTemp_folder`
> semantics). Policy encoded: `share_moments=True` (posts to Moments =
> destructive) raises NotImplementedError; saving a note leaves a visible note
> (state change) → live exercise needs human authorization → **live-deferred**
> (also still blocked by the :99 input anomaly). The old `TestPlannedGuards`
> pin on `open_note` was consciously flipped when it became real — the guard
> doing its job. Registry 94 → **97 implemented** (alignment **72.9%**);
> tests 621 → **625**.
>
> **Round log 13 (2026-12-04 00:1x, batch 9 — AutoReply):**
> `AutoReply.auto_reply_to_friend` + `auto_reply_messages` **implemented with 9
> unit tests** — pure orchestration over already-live-verified primitives
> (`monitor.listen_on_chat` diff, `scan_for_new_messages`, the send chain,
> `open_listening_mode` prevent-sleep). Callback contract matches Windows
> (empty reply = no send); `never_reply` folds in `empirical.NEVER_REPLY`;
> `save_file/save_media` listener flags raise explicitly (same gap as the
> listener itself). Live-deferred (the :99 input anomaly persists at 00:1x).
> Process note: two careless throwaway replace-scripts this round — one broke
> `auto.py`'s import block (restored + verified), one failed harmlessly at
> compile; lesson recorded: **use the edit tool only**. Registry 97 → **99
> implemented** (alignment **74.4%**); tests 625 → **634**.
>
> **Round log 14 (2026-12-04 00:3x, batch 10 — ColorMatch):**
> `utils.ColorMatch.click_green_send_button` + `click_gray_ellipsis_button` **implemented with 8 synthetic-pixel unit tests** — the RGB heuristics (`_is_green_pixel` thresholds, near-white block scan, step-2 sampling, bbox gates) copied **line-for-line** from Windows; capture goes through the verified `x11.capture_rgb`; fail-to-fallback-coordinate semantics preserved. This is the pixel layer Moments flows will build on. Live-deferred per the :99 scheduling decision (naming line owns exclusive input). Registry 99 → **101 implemented** (alignment **75.9%**); tests 634 → **642**.
>
> **Round log 15 (2026-12-04 00:5x, batch 11 — Moments core):**
> `post_moments` + `dump_recent_posts` + `like_posts` **implemented with 9
> unit tests**, composed from the verified layers (BL-2 dialog driver for media
> attach, clipboard paste for CJK, the batch-10 ColorMatch pixel layer for
> 发表/灰省略号). **Commit gates pinned in tests**: `commit=False` paths assert
> the 发表-key and 赞 coordinates never enter the click sequence (account-visible
> actions = the same policy class as 接龙 posting). `dump_friend_posts` /
> `like_friend_posts` / `post_notes` remain as thin compositions for the next
> batch. Live-deferred per the :99 scheduling. Registry 101 → **104
> implemented** (alignment **78.2%**); tests 642 → **651**.
>
> **Round log 16 (2026-12-04 01:2x, batch 12 — Moments tail):**
> `dump_friend_posts` + `like_friend_posts` + `post_notes` **implemented with
> the full suites (28 tests across moments+collections)** — friend-feed
> variants share the like/dump loops; `post_notes` chains the implemented
> `take_notes` → 更多 → 分享到朋友圈 → ColorMatch green key. **Commit gates
> pinned**: `commit=False` never clicks 分享到朋友圈 / 赞. `dump_friend_posts`
> returns Windows's dict shape (图片/视频数量 by text-marker heuristic — the
> Windows-vs-Linux counting difference is documented). `collect_offAcc_articles`:
> the article-link core (`collect_article_links`, the verified 复制链接
> pattern) is in and tested, but the OA-page open depends on the planned
> `search_official_account` (Web container) — it raises with a readable reason,
> and the function **stays `planned`** end-to-end. Alignment **crosses 80%**:
> registry 104 → **107 implemented** (80.5%); tests 651 → **658**.
>
> **Round log 17 (2026-12-04 01:5x, batch 13 — wiring + small ports):**
> Five planned names flipped: `Navigator.open_settings` (**wiring drift caught
> by audit** — the verified `settings.open_settings` sat behind a stub facade),
> `Navigator.open_friend_moments` (same class — implemented helper, unwired
> facade), `Navigator.open_seperate_dialog_window` (double-click session row →
> separate window, evidence-backed by the 922×892 detached window from
> 2026-12-03; baseline-diff avoids the embedded-frame same-name trap),
> `Tools.activate_momentsList`, `Tools.is_sns_at_bottom` (scroll-delta bottom
> judgment — the is_scrollable semantics, since class_name doesn't exist).
> 5 unit tests added. Registry 107 → **112 implemented** (alignment **84.2%**);
> tests 658 → **663**.
>
> **Round log 18 (2026-12-04 02:0x, batch 14 — contacts detail variants):**
> `get_wecom_friends_detail` / `get_serAcc_detail` / `get_offAcc_detail`
> **implemented (3 unit tests)** — one shared `_section_details` kernel over
> the verified `read_contact_profile` (stale-pane + stability guards inherited);
> `get_friends_detail` refactored onto the same kernel. Documented divergence:
> Linux merges 公众号/服务号 into one contacts section (same fact as
> `get_serAcc_info`/`get_offAcc_info`), so ser/offAcc detail return the same
> slice — noted, not hidden. Registry 112 → **115 implemented** (alignment
> **86.5%**); tests 663 → **666**.
>
> **Round log 19 (2026-12-04 02:3x, batch 15 — final wiring + chat-search):**
> Final drift sweep found one more unwired helper (`moments.open_moments`
> behind a stub — same class as `open_settings`); wired + flipped with the
> Web-content caveat preserved. `Navigator.open_chatSearch_window` implemented
> via the **live-confirmed** chat-info `查找聊天内容` entry (Windows uses the
> top-search route — divergence recorded); keyword is pasted-only, never
> submitted (the `search.search` safety contract). Registry 115 → **117
> implemented** (alignment **88.0%**); tests 666 → **669**. Code-side is now
> complete except the classified blockers (Web-container probes, UI states,
> policy gates, one permanent API gap).

## 0. Method and evidence discipline

* The Windows public surface is extracted from `WeChatAuto.py`, `WeChatTools.py`,
  `utils.py` by `scripts/gen_registry.py` (141 names), plus `WinSettings.SystemSettings`
  (15 methods) which the generator does not scan — **added manually below**, as the
  re-scope says "functions that exist on the Windows side", and these are Windows-only
  code today.
* "Already exists on Linux" is judged by **real-machine evidence**, not by whether a
  function name exists (methodology #21 "existence ≠ correctness", `docs/VERIFIED-ASSUMPTIONS.md`).
* Everything marked `infeasible` is an **environment/device limitation** (no microphone,
  no camera, heavy Web containers under a headless server), *not* a bottom-layer porting
  gap. They are out of scope for this round's bottom-layer work and are listed in §6.

### 0.1 New empirical facts obtained for this inventory (2026-12-03, real WeChat login window)

Probing every visible node of the real Qt WeChat window over AT-SPI (`get_attributes`,
`get_description`, `get_interfaces`, `get_help_text`, states):

| Property | Result on Linux (Qt → AT-SPI) | Windows (Qt → UIA) |
|---|---|---|
| role / name / extents / states | exposed | exposed |
| `get_attributes()` | **`[]` on every node** (no `class:`, no `id:`, nothing) | `class_name()` returns e.g. `mmui::ChatTextItemView`; `automation_id()` returns e.g. `session_item_<id>` |
| `get_description()` | always `''` | UIA FullDescription (property id 30159) carries "N 条新消息" |
| Text/Value/Action interfaces | Action/Component only; text lives in `name` | richer (UIA Text/Value) |

**Conclusion:** the class-name / automation-id / full-description channels that the Windows
implementation keys on are **not implemented by Qt's Linux AT-SPI bridge at all** — this is
not a gap in *our* reader, there is nothing on the bus to read. Any Linux port must
substitute role/name/structure heuristics or pixels; no amount of bottom-layer plumbing can
recover a UIA-only property. This fact drives BL-1 below and the group-member answer in
`docs/GROUP-MEMBER-LIST.md`.

## 1. Summary

| Bucket | Count | Notes |
|---|---|---|
| Windows public functions (registry) | 141 | WeChatAuto 70, Tools 31, utils 13, Navigator 27 |
| `WinSettings.SystemSettings` (not in registry) | 15 | system/audio/clipboard file layer |
| **Total Windows-side functions** | **156** | |
| already on Linux (implemented + verified) | 80 (registry) + 15 (SystemSettings, ported 2026-12-03) | |
| missing but feasible ("planned") | 53 | BL-1 substitutes + BL-9 mechanical ports (§4) |
| infeasible in this environment | 8 | §6, device/container limits |

Per-registry alignment rate: 80/133 feasible = 60.2% (`docs/api-surface.json`).

## 2. What "the bottom layer" is here

```
+--------------------------------------------------------------+
| shared: WeChat client UI (Qt widgets, same app on both OSes)  |
+--------------------------------------------------------------+
| shared: UI-flow logic (open panel X, click row Y, read text)  |
|         = what WeChatAuto/WeChatTools/utils do                |
+--------------------------------------------------------------+
| platform-native bottom layer (THE PORTING SURFACE)            |
|  windows.py (pywinauto/UIA, win32gui, win32clipboard, winreg, |
|             pycaw/sounddevice, SetThreadExecutionState)       |
|  linux/*   (AT-SPI, XTest/X11, X11 selections, /proc,        |
|             pactl/xset, GTK dialogs)                          |
+--------------------------------------------------------------+
```

The bottom-layer call surface on the Windows side (from `docs/windows-only-inventory.md`,
counts = call sites in the Windows source): UIA control-tree ops (~900 sites),
win32gui window management (22), win32clipboard (36), winreg (9), pyautogui input (161),
pycaw/sounddevice/SetThreadExecutionState/DPI (8), screenshots (pyautogui → ffmpeg).

## 3. Bottom-layer inventory — primitive by primitive

| # | Windows primitive (call sites) | Linux counterpart | State |
|---|---|---|---|
| BL-0 | UIA tree: `child_window/children/descendants/window_text/...` (~900) | AT-SPI snapshot + `LinuxElement` (`platform/linux/{atspi,element,subtree}.py`) | ✅ done (session-list fast path 15–20 ms) |
| BL-0b | input: `click_input/type_keys/set_text` (pyautogui 161) | XTest via `platform/linux/x11.py` | ✅ done (no `Action.DoAction` — crashes) |
| BL-1 | UIA identity: `class_name()` (47), `automation_id()` (11), `runtime_id`, FullDescription 30159 | **no bus data** (see §0.1) → substituted by role/name/structure heuristics (`linux/parsing.py`, `empirical.py`) | ⚠️ substituted, some features blocked (§4 BL-1) |
| BL-2 | native file dialog `FindWindow('#32770')` + `utils.NativeChooseFolder` | GTK/portal file dialog driving | ✅ **ported 2026-12-03** (`linux/dialogs.py`; untested against a live save flow — noted in registry) |
| BL-3 | clipboard **read**: `GetClipboardData` CF_BITMAP/CF_DIB (images), CF_HDROP (files) | X11 selection **read** of `image/png` and `text/uri-list` | ✅ **ported 2026-12-03** (`x11.get_clipboard_uris/get_clipboard_image`, live-verified on real X) |
| BL-4 | audio: `pycaw` volume + `sounddevice` default output | `pactl` (PulseAudio/PipeWire) | ✅ **ported 2026-12-03** (unit-tested; live skipped — no audio server in sandbox) |
| BL-5 | `SetThreadExecutionState` (prevent sleep/lock during listens) | X11 DPMS/screensaver inhibit (`xset -dpms s off`, `systemd-inhibit`) | ✅ **ported 2026-12-03** (xset path + systemd-inhibit fallback, live-verified fallback) |
| BL-6 | `winreg` InstallPath/Version (9) | fixed `/opt/wechat` + binary version scan (`linux/paths.py`) | ✅ done (verified) |
| BL-7 | `win32gui` window mgmt: SendMessage maximize/restore/minimize, HWND_TOPMOST, MoveWindow, GetSystemMetrics, EnumWindows, IsWindowVisible (22) | X11/EWMH: `windows()/find_window/resize_window/focus_window/remove_window_above` (`x11.py`), `xdotool` | 🟡 mostly done; `cancel_pin` degrades gracefully without a WM |
| BL-8 | embedded Chromium (WeChatAppEx) content: Moments/Channels/MiniProgram | same container on Linux; a11y tree unreliable headless | ⛔ container limit, not a porting gap |
| BL-9 | everything else (pure UI-flow over the tree) | same approach on AT-SPI | ✅ no bottom-layer work needed — port is mechanical |

## 4. Missing functions → exact bottom-layer gap (the porting list)

Grouped by the bottom-layer primitive each one is blocked on. Function names use the
Windows registry names. This is the work list for step 3, **function by function**.

### BL-1 (substitute-only; no Linux data source exists)
* `Monitor.listen_on_newMemberJoin` — Windows keys on `class_name()=='mmui::ChatItemView'`
  for system messages. Qt/AT-SPI exports no class names (§0.1). Substitutes under
  consideration: role/child-structure differences of a *real* join/leave message (no sample
  captured yet → stays `planned`, pickup condition recorded in the registry).
* message `sender` in `read_messages` / `pull_messages` — Windows reads the Button
  sub-control inside each message item; Linux message items have **no children** (self-drawn
  composite). Stays `None` (documented tri-state contract).
* `utils.get_new_message_num` (UIA 30159) — ✅ already substituted by per-row accumulation.
* unread detection in `check_new_messages` / `scan_for_new_messages` / `listen_on_*` —
  ✅ already substituted by `[N条]` text + row diff (miss window quantified: interval+10.5 ms).

### BL-2 (native dialog driver) — ✅ ported 2026-12-03 (commit d5638f6)
* `utils.NativeChooseFolder` (Windows: drives `#32770` "选择文件夹") → GTK/portal dialog.
* `Messages.save_media` (right-click → 另存为 → dialog) and other 另存为 flows.
* Bottom-layer work: locate the GTK dialog window via AT-SPI, type path into the location
  bar (Ctrl+L / GTK entry), confirm; treat unknown dialog toolkits fail-closed.

### BL-3 (clipboard read) — ✅ ported 2026-12-03 (commit b81104b)
* `WinSettings.SystemSettings.save_pasted_image` (Windows: `GetClipboardData(CF_BITMAP)`)
  → read `image/png`/`image/bmp` selection and write file.
* `SystemSettings.save_pasted_video` / `save_pasted_file` (Windows: `CF_HDROP`) → parse
  `text/uri-list` selection and copy/move files.
* Unblocks: `Moments.dump_*` image saving, any "save what is on the clipboard" flow.

### BL-4 (audio) — ✅ ported 2026-12-03 (commit b81104b)
* `SystemSettings.set_system_volume` (pycaw `IAudioEndpointVolume`) → `pactl set-sink-volume`.
* `SystemSettings.get_default_output` (sounddevice) → `pactl get-default-sink` / list sinks.
* Unblocks: `open_listening_mode(volume=True)`. (`send_audios_to_friend` / `process_audios`
  additionally need a *recording* device → remain `infeasible` in this environment, §6.)

### BL-5 (power management) — ✅ ported 2026-12-03 (commit b81104b)
* `SystemSettings.open_listening_mode` / `close_listening_mode`
  (`SetThreadExecutionState(ES_CONTINUOUS|ES_SYSTEM_REQUIRED|ES_DISPLAY_REQUIRED)`)
  → `xset -dpms -s off` / restore, best-effort `systemd-inhibit --what=sleep`.
* Unblocks: unattended `listen_on_*` long runs not dying to screen lock (the 3 h run
  survived because Xvfb has no locker; on a real desktop this matters).

### BL-9 (no bottom-layer gap — mechanical ports, ranked by Windows usage)
`Navigator.open_settings` / `open_note` / `open_my_profile` / `open_friend_profile` /
`open_add_friend_panel` / `open_chatfiles` / `open_contacts_manage` /
`open_seperate_dialog_window` / `open_chat_history` / `open_chatSearch_window`;
`Contacts.check_my_info` / `get_friends_detail` / `get_wecom_friends_detail` /
`get_serAcc_detail` / `get_offAcc_detail` / `get_common_groups` / `get_friend_profile` /
`get_recent_groups` / `get_tags` / `check_new_friends`;
`FriendSettings.clear_chat_history` / `change_privacy` / `star_friend` / `delete_friend` /
`block_friend` / `change_remark` / `get_common_groups`;
`Messages.message_chain` / `save_media` / `accept_group_invitation`;
`Collections.*` (5), `Moments.*` (6), `Tools.about_weixin` / `is_sns_at_bottom` /
`activate_chatHistoryList` / `activate_momentsList` / `select_chatHistoryList` /
`collapse_contact_manage` / `is_group_chat`, `utils.traverse_chatHistoryList`,
`utils.ColorMatch.*` (2), `NativeChooseFolder`, `Settings.Log_out` /
`change_language` (partial) / `auto_download_size` (partial).
These follow the Windows UI-flow 1:1 over the existing AT-SPI/XTest bottom layer;
remaining risk is **state-dependence of the Qt tree** (nodes appear/disappear with panel
state, `rect=(0,0,0,0)` transitions — see `docs/MENU-MAP.md` §9.13), not the platform layer.

## 5. `WinSettings.SystemSettings` (15 methods — outside the generated registry)

> **All 15 ported 2026-12-03** (`src/pyweixin/linux/system.py`, commit `b81104b`),
> same names/signatures as Windows; test `tests/test_linux_system.py` asserts the
> method-name set matches `WinSettings.SystemSettings` exactly. Statuses below are
> pre-port, kept as the gap record.

| Windows method | Linux status (before 2026-12-03) | Bottom-layer gap |
|---|---|---|
| `copy_text_to_clipboard` | capability ✅ (`x11.set_clipboard_text`) | facade missing (BL-9) |
| `get_copied_text` | capability ✅ (`x11.get_clipboard`) | facade missing (BL-9) |
| `copy_file_to_clipboard` / `copy_files_to_clipboard` | capability ✅ (`x11.set_clipboard_uris`) | facade missing (BL-9) |
| `convert_long_text_to_txt` | missing (pure text→file) | none (BL-9) |
| `copy_file` / `copy_files` | missing (pure filesystem) | none (BL-9) |
| `clear_folder_with_powershell` | missing (pure filesystem) | none (BL-9) |
| `save_pasted_image` | ❌ missing | **BL-3** (clipboard image read) |
| `save_pasted_video` / `save_pasted_file` | ❌ missing | **BL-3** (uri-list read) |
| `set_system_volume` | ❌ missing | **BL-4** (pactl) |
| `get_default_output` | ❌ missing | **BL-4** (pactl) |
| `open_listening_mode` / `close_listening_mode` | ❌ missing | **BL-4 + BL-5** |

## 6. Out of scope this round (infeasible here, not porting gaps)

| Function | Reason |
|---|---|
| `Call.voice_call` / `Call.video_call` | no microphone/speaker/camera on a headless box |
| `Messages.send_audios_to_friend`, `utils.process_audios` | needs audio recording device |
| `Navigator.open_channels` / `search_channels` / `search_miniprogram` / `open_miniprogram_pane` | heavy WeChatAppEx Web containers; no reliable a11y/render headless |

`Tools.where_userlib_folder` is `planned`-but-blocked by an **API difference**: Windows
reads `--user-lib-dir` from the process cmdline; the Linux process has no such argument
(evidence in `docs/WIN32-PARITY.md` §6.5). Not a porting task unless WeChat for Linux
grows the flag.

## 7. Full table — 141 registry functions
>
> ⚠ **Snapshot at 2026-12-03**（下表状态已过时）；**实时状态以
> [`docs/api-surface.json`](api-surface.json) 与 `src/pyweixin/linux/_registry.py`
> 为准**（2026-12-04 起注册表可由 `scripts/gen_registry.py` 无损再生，
> `test_registry_regenerable` 钉死一致性）。

| Function | Grade | Linux status | Note |
|---|---|---|---|
| `Navigator.capture_Login_QRCode` | A | implemented | 已实现：登录二维码截图 |
| `Navigator.connect_weixin` | A | implemented | 已实现：附着已运行的主窗口 |
| `Navigator.find_friend_in_SessionList` | B | implemented | 第二项返回 ChatRow 而非窗口对象（更有用，但不完全同形） |
| `Navigator.open_add_friend_panel` | A | planned |  |
| `Navigator.open_channels` | C | infeasible | 视频号是重 Web 容器（WeChatAppEx），无头下渲染与 a11y 树不可靠 |
| `Navigator.open_chatSearch_window` | B | planned | 搜索窗口结构需适配 |
| `Navigator.open_chat_history` | B | planned | 聊天记录窗口 + 虚拟列表 |
| `Navigator.open_chatfiles` | A | planned |  |
| `Navigator.open_chatinfo` | B | planned | 可打开面板(实测 1396,113)，但面板文本未暴露在 AT-SPI，字段需 OCR；且偶发叠出退出登录确认框 |
| `Navigator.open_collections` | A | implemented | 能打开收藏面板；条目读取受限 |
| `Navigator.open_contacts` | A | implemented | 能打开通讯录列表（只读导航） |
| `Navigator.open_contacts_manage` | A | planned |  |
| `Navigator.open_dialog_window` | A | implemented | 已实现：按名字打开会话（幂等） |
| `Navigator.open_friend_moments` | B | planned | 同上 |
| `Navigator.open_friend_profile` | A | planned |  |
| `Navigator.open_miniprogram_pane` | C | infeasible | 小程序是重 Web 容器，无头下不可靠 |
| `Navigator.open_moments` | B | planned | 需 --force-renderer-accessibility 才有 a11y 树 |
| `Navigator.open_my_profile` | A | planned |  |
| `Navigator.open_note` | A | planned |  |
| `Navigator.open_search` | B | planned | 搜一搜为独立 Web 窗口 |
| `Navigator.open_seperate_dialog_window` | A | planned |  |
| `Navigator.open_settings` | A | planned |  |
| `Navigator.open_weixin` | A | implemented | 已实现：启动/附着主窗口 |
| `Navigator.search_channels` | C | infeasible | 同上 |
| `Navigator.search_friend` | B | implemented | 只搜索不打开会话（Windows 会切换到该聊天） |
| `Navigator.search_miniprogram` | C | infeasible | 同上 |
| `Navigator.search_official_account` | B | planned | 文章内容在 Web 容器内 |
| `Tools.about_weixin` | B | planned | 关于页信息需解析 |
| `Tools.activate_chatHistoryList` | A | planned |  |
| `Tools.activate_chatList` | A | implemented | 点列表中部置焦，只读 |
| `Tools.activate_momentsList` | A | planned |  |
| `Tools.cancel_pin` | A | implemented | 裸 Xvfb 无窗口管理器时返回 False（不报错） |
| `Tools.collapse_contact_manage` | A | planned | 实现已就绪，但通讯录管理窗口入口未开放（DEVIATIONS 6.15），无法真机验证 |
| `Tools.collapse_contacts` | A | implemented | 通讯录分区逐个收起，纯导航 |
| `Tools.find_Popover` | A | implemented | 找可见浮层，不点击 |
| `Tools.get_current_wxid` | A | implemented | 2026-12-01 实测与账号目录名一致；仅作目录解读，非身份凭据 |
| `Tools.get_next_item` | A | implemented | 列表下一项；真机未复验 |
| `Tools.get_search_result` | A | implemented | 搜索结果按名字查找，只读不点击 |
| `Tools.get_weixin_hwnd` | B | implemented | 返回 X11 window id 而非 HWND（语义等价） |
| `Tools.get_weixin_version` | A | implemented | 已实现：扫二进制版本号 |
| `Tools.is_group_chat` | B | planned | 群聊标题栏是否有可读成员数 label 待实测 |
| `Tools.is_my_bubble` | B | implemented | 截图 + 像素判定（与 Windows 同一套启发式） |
| `Tools.is_scrollable` | A | implemented | 滚动比较首末项；真机未复验，见 VERIFIED-ASSUMPTIONS 二 |
| `Tools.is_sns_at_bottom` | B | planned | 朋友圈列表底部判定 |
| `Tools.is_weixin_running` | A | implemented | 已实现：扫描 /proc |
| `Tools.language_detector` | A | implemented | 已实现：读 WeChatAppEx --lang= |
| `Tools.match_duration` | A | implemented | 纯字符串解析 30s/2min/1h |
| `Tools.move_window_to_center` | A | implemented | 已实现：xdotool 摆位 |
| `Tools.select_chatHistoryList` | A | planned |  |
| `Tools.select_chatList` | A | implemented | 选中最新非系统消息，只读 |
| `Tools.where_chatfiles_folder` | A | implemented | 2026-12-01 实测 exists=True |
| `Tools.where_db_folder` | A | implemented | 2026-12-01 实测 exists=True |
| `Tools.where_favoriteTemp_folder` | A | implemented | 2026-12-01 实测 exists=True |
| `Tools.where_msg_folder` | A | implemented | 2026-12-01 实测 exists=True |
| `Tools.where_userlib_folder` | B | planned | 路径需从进程参数推导 |
| `Tools.where_video_folder` | A | implemented | 2026-12-01 实测 exists=True |
| `Tools.where_weixin` | A | implemented | 已实现：固定路径探测 |
| `Tools.where_wxid_folder` | A | implemented | 2026-12-01 实测 exists=True |
| `WeChatAuto.AutoReply.auto_reply_messages` | B | planned | 依赖未读识别，精度低于 Windows |
| `WeChatAuto.AutoReply.auto_reply_to_friend` | B | planned | 依赖监听 diff + 消息方向判定 |
| `WeChatAuto.Call.video_call` | C | infeasible | 无头服务器无摄像头，通话无意义 |
| `WeChatAuto.Call.voice_call` | C | infeasible | 无头服务器无麦克风/扬声器，通话无意义 |
| `WeChatAuto.Collections.cardLink_to_url` | B | planned | 卡片链接需解析 |
| `WeChatAuto.Collections.collect_offAcc_articles` | B | planned | 文章列表在 Web 容器内 |
| `WeChatAuto.Collections.save_files` | B | planned | 收藏文件另存 |
| `WeChatAuto.Collections.save_notes` | B | planned | Markdown 导出需转换 |
| `WeChatAuto.Collections.take_notes` | B | planned | 笔记编辑器控件需实测 |
| `WeChatAuto.Contacts.check_my_info` | B | planned |  |
| `WeChatAuto.Contacts.check_new_friends` | B | planned | 有账号风险，不建议自动化 |
| `WeChatAuto.Contacts.get_common_groups` | B | planned | 资料页「共同群聊」区块 |
| `WeChatAuto.Contacts.get_friend_profile` | B | planned | 资料页自绘内容 |
| `WeChatAuto.Contacts.get_friends_detail` | B | planned | 资料页多为自绘标签，字段完整性需实测 |
| `WeChatAuto.Contacts.get_friends_info` | B | implemented | 通讯录联系人分区枚举，同名去重（与 Windows 一致）；note 由 VERIFIED-ASSUMPTIONS 追踪 |
| `WeChatAuto.Contacts.get_groupMembers_info` | B | implemented | 已实现：list 聊天成员 下的 list item 直接枚举（实测群聊(8) 读到 8 个昵称）；此前 面板成员未进 AT-SPI 的结论是错的 |
| `WeChatAuto.Contacts.get_groups_info` | B | implemented | 依赖搜索结果面板结构 |
| `WeChatAuto.Contacts.get_offAcc_detail` | B | planned | 同上 |
| `WeChatAuto.Contacts.get_offAcc_info` | B | implemented | Linux 客户端把公众号与服务号合并为一个分区，两个方法返回同一份列表 |
| `WeChatAuto.Contacts.get_recent_groups` | B | planned |  |
| `WeChatAuto.Contacts.get_serAcc_detail` | B | planned | 同上 |
| `WeChatAuto.Contacts.get_serAcc_info` | B | implemented | 同上：与 get_offAcc_info 共用「公众号、服务号」分区 |
| `WeChatAuto.Contacts.get_tags` | B | planned | 通讯录管理界面分区遍历 |
| `WeChatAuto.Contacts.get_wecom_friends_detail` | B | planned | 同上 |
| `WeChatAuto.Contacts.get_wecom_friends_info` | B | implemented | 企业微信联系人分区枚举；同上去重 |
| `WeChatAuto.Files.export_recent_files` | B | planned | 同上 |
| `WeChatAuto.Files.export_videos` | A | implemented | 纯文件系统操作，直接读 ~/.xwechat 与 ~/Documents/xwechat_files |
| `WeChatAuto.Files.export_wxfiles` | A | implemented | 纯文件系统操作 |
| `WeChatAuto.Files.save_chatfiles` | B | planned | 聊天文件窗口遍历 + 另存 |
| `WeChatAuto.Files.send_files_to_friend` | B | implemented | 已真机验证：剪贴板 text/uri-list 可发 txt；图片走 image/png 也可 |
| `WeChatAuto.Files.send_files_to_friends` | B | implemented | 同上 |
| `WeChatAuto.FriendSettings.add_new_friend` | B | planned | 可行但有封号风险 |
| `WeChatAuto.FriendSettings.block_friend` | B | planned | 同上 |
| `WeChatAuto.FriendSettings.change_privacy` | B | planned | 权限面板需逐项适配 |
| `WeChatAuto.FriendSettings.change_remark` | B | planned |  |
| `WeChatAuto.FriendSettings.clear_chat_history` | B | planned |  |
| `WeChatAuto.FriendSettings.delete_friend` | B | planned | 不可逆操作，需 dry_run 保护 |
| `WeChatAuto.FriendSettings.get_common_groups` | B | planned | 同 Contacts.get_common_groups |
| `WeChatAuto.FriendSettings.mute_notification` | A | implemented | 已真机验证：消息免打扰↔允许消息通知，含恢复（文件传输助手） |
| `WeChatAuto.FriendSettings.pin_chat` | A | implemented | 已真机验证：置顶↔取消置顶，含恢复（文件传输助手） |
| `WeChatAuto.FriendSettings.star_friend` | B | planned |  |
| `WeChatAuto.Messages.accept_group_invitation` | B | planned | 邀请卡片为自绘控件，靠文本定位 |
| `WeChatAuto.Messages.check_new_messages` | B | implemented | 无 UIA 私有属性，未读只能按 [N条] 文本推断 |
| `WeChatAuto.Messages.dump_chat_history` | B | implemented | 同上；长历史需反复滚动 |
| `WeChatAuto.Messages.dump_recent_sessions` | A | implemented | 同上，按时间过滤 |
| `WeChatAuto.Messages.dump_sessions` | A | implemented | 真机验证：3x3 每轮 baseline 均读到 13 个会话 |
| `WeChatAuto.Messages.message_chain` | B | planned | 接龙面板控件结构需实测 |
| `WeChatAuto.Messages.pull_messages` | B | implemented | 列表虚拟化，需滚动 + 等待重绘 |
| `WeChatAuto.Messages.reply_with_quote` | B | implemented | 已真机验证：右键气泡→AT-SPI 找“引用”→点击→粘贴→回车（原先判定为不可用是坐标打偏所致） |
| `WeChatAuto.Messages.save_media` | B | planned | 右键另存为 + GTK 文件对话框 |
| `WeChatAuto.Messages.search_chat_history` | B | implemented | 搜索窗口结构需按版本适配 |
| `WeChatAuto.Messages.send_audios_to_friend` | C | infeasible | 发送语音需要录音设备，无头环境不可行 |
| `WeChatAuto.Messages.send_messages_to_friend` | A | implemented | 已实现并真机验证：发文本 + 回读校验；支持 at_members/at_all |
| `WeChatAuto.Messages.send_messages_to_friends` | A | implemented | 多会话循环发送 |
| `WeChatAuto.Moments.dump_friend_posts` | B | planned | 同上 |
| `WeChatAuto.Moments.dump_recent_posts` | B | planned | 朋友圈是内嵌 Chromium，文本可能拿不全，需 OCR 兜底 |
| `WeChatAuto.Moments.like_friend_posts` | B | planned | 同上 |
| `WeChatAuto.Moments.like_posts` | B | planned | Windows 本身就用像素识别按钮，Linux 可照做 |
| `WeChatAuto.Moments.post_moments` | B | planned | 选图走文件对话框；发布面板自绘 |
| `WeChatAuto.Moments.post_notes` | B | planned | 同上 |
| `WeChatAuto.Monitor.listen_on_chat` | B | implemented | 用「列表项 name 序列 diff」替代 runtime_id |
| `WeChatAuto.Monitor.listen_on_newMemberJoin` | B | planned | 无 class_name，退化为文本前缀匹配 |
| `WeChatAuto.Monitor.listen_on_newMessages` | B | implemented | 轮询实现；同上 |
| `WeChatAuto.Monitor.listen_on_sessionList` | B | implemented | 轮询实现（无 SetWindowsHookEx 等价）；漏检窗口未量化，见 VERIFIED-ASSUMPTIONS 二 |
| `WeChatAuto.Settings.Log_out` | A | planned |  |
| `WeChatAuto.Settings.auto_download_size` | A | planned | partial：Linux 设置页无「自动下载大小」输入框，只能切开关，size 不生效 |
| `WeChatAuto.Settings.change_fontsize` | A | implemented | 已真机验证：2->3->2，slider value 10->20->10（每档 10 步） |
| `WeChatAuto.Settings.change_language` | A | planned | partial：能切一次（跟随系统->简体中文已验证），但第二次打开下拉会留下 282x177 无节点弹层，可能无法切回（MENU-MAP 9.11.4c） |
| `WeChatAuto.Settings.change_style` | A | implemented | 已真机验证：跟随系统<->浅色模式往返，combo box 点开 3 个 menu item |
| `WeChatAuto.Settings.notification_alert` | A | implemented | 已真机验证：通知标记朋友圈 True->False->True；Game 在 Linux 无对应开关，显式报不支持 |
| `utils.At` | B | implemented | @ 弹层需逐字输入触发；本轮按授权只做 dry_run，未在群里真发 |
| `utils.At_all` | B | implemented | 同上 |
| `utils.ColorMatch.click_gray_ellipsis_button` | B | planned | 同上 |
| `utils.ColorMatch.click_green_send_button` | B | planned | ffmpeg 截图 + RGB 判定 |
| `utils.NativeChooseFolder` | B | planned | 换成 GTK portal 文件对话框 |
| `utils.get_focused_element` | A | implemented | AT-SPI 的 FOCUSED 状态，已实现 |
| `utils.get_new_message_num` | B | implemented | 无 FullDescription(30159)，只能逐项累加 |
| `utils.parse_chat_history` | B | implemented | 同上 |
| `utils.parse_messages` | B | implemented | 无 class_name，按文本前缀推断类型 |
| `utils.process_audios` | C | infeasible | 依赖 sounddevice 播放音频以录制语音，无头环境不可行 |
| `utils.scan_for_new_messages` | B | implemented | 无 automation_id，靠名称正则 |
| `utils.traverse_chatHistoryList` | B | planned | 同上 |
| `utils.traverse_chatList` | B | implemented | 无焦点元素接口，改列表枚举 + 滚动 |
