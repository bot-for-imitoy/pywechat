# Why the group-member list is (and isn't) readable — plain-language explanation

> Audience: non-specialist reader. Question answered: *"Why can't the group-member list
> be read — is it because the UI is self-drawn with no accessibility text? And will the
> current bottom-layer porting work change that?"*
>
> Short answer: **the member nicknames are already readable** (verified on real WeChat),
> and the parts that genuinely cannot be read will **not** become readable through this
> bottom-layer work — because on Linux there is no hidden text channel left to unlock.
> Details and reasoning below. Evidence: `docs/MENU-MAP.md` §9.7/§9.13, real-machine
> probes on 2026-12-01 and 2026-12-03.

## 1. What "reading the UI" actually means here

Neither library reads pixels to understand the WeChat window. Both use the operating
system's *accessibility API* — the same mechanism screen readers use. The app's UI
toolkit (Qt, on both Windows and Linux) publishes a tree of controls: each control has a
role ("button", "list item"), a name ("王朝"), a rectangle, and a few states. Automation
walks that tree.

So "readable" means: **did Qt publish this text as a control name (or similar) in the
accessibility tree?** If yes, we read it instantly and reliably. If no, the text is just
paint — pixels — and the only fallback is OCR (error-prone) or reading WeChat's local
databases (a different, heavier approach).

## 2. The group-member list: what works today

Open a group chat → click "聊天信息" (chat info). The panel contains a list named
**"聊天成员"** (chat members). On real WeChat (Linux 4.13.x, group with 8 members) the
accessibility tree shows:

* a `list` container named `聊天成员`;
* one `list item` per member, **with the nickname as the readable name** — all 8 read
  back correctly in the 2026-12-01 test;
* plus the `添加` / `移出` action items (which we filter out).

So the belief *"the member list cannot be read because the UI is self-drawn"* is
**outdated**: an earlier dump indeed showed nothing, but that dump was taken in the wrong
panel state (the list is state-dependent — see below). When the panel is open, the names
are there. `Contacts.get_groupMembers_info` is therefore **implemented and verified** on
Linux.

## 3. What genuinely cannot be read (and why)

| Thing | Why not | Is it "self-drawn"? |
|---|---|---|
| **Who sent each group message** (`sender` field) | Each message row is published as **one** control with only its body text; the sender name is painted inside the bubble and has no child control. Windows can read it because Qt's Windows accessibility bridge exposes sub-controls per message; Linux's bridge does not. | Yes — this is the real self-drawn case |
| Group name / group announcement / "my nickname in group" / remark (panel top) | No text controls exist for them in the tree at all (verified in panel dumps) | Yes |
| The three switches (消息免打扰 / 置顶聊天 / 保存到通讯录) | Published without checkbox controls; state unknown | Yes (painted toggle) |
| Rows scrolled out of view, and rows during panel transitions | Qt only materializes controls that are on screen; during transitions the rows report a `(0,0,0,0)` rectangle ("has a name but no geometry") | Virtualization artifact, not self-drawing |

## 4. Why the bottom-layer porting does not change this

Today's porting round closed **platform-service** gaps: clipboard file/image reads
(Windows `CF_HDROP` → Linux `text/uri-list`), system volume (`pactl`), keep-awake
(`xset`/`systemd-inhibit`), and the system "choose folder" dialog driver. None of these
affect what the accessibility tree contains.

Could a *smarter* bottom layer unlock the missing texts? We checked the bus directly
(2026-12-03, real WeChat login window): every Qt control answers its "object attributes"
query with an **empty list** on Linux. On Windows, the same Qt app exposes rich properties
through UIA — `ClassName` (e.g. `mmui::ChatTextItemView`), `AutomationId`
(e.g. `session_item_<id>`), and a hidden "full description" carrying unread counts.
Qt's Linux accessibility bridge simply **does not export these properties**. There is no
data left unread on our side; the data is never published.

In one sentence: *the upper layer (Qt UI) is indeed the same on both systems, but the two
"translators" Qt uses to talk to the OS (UIA on Windows, AT-SPI on Linux) are not equally
talkative.* That is a platform-native difference we cannot bridge from the outside.

## 5. So what *does* help, if we need the missing pieces?

* **Member nicknames**: nothing needed — already readable. For very large groups, expect
  only on-screen rows to appear at once (same virtualization as the message list); the
  standard scroll-and-collect loop handles that, exactly like reading long chat history.
* **Message sender in groups**: only two viable routes, both non-`accessibility`:
  (a) OCR/pixel heuristics on the avatar/nickname strip (the Windows library already uses
  pixel heuristics for "is this my bubble"); (b) read the local chat database files.
  Both are new features, not bottom-layer ports — per the current scope (port only what
  Windows has), they are deliberately out of scope.
* **Panel-top fields and switches**: same story — OCR or database, not more tree plumbing.

## 6. One-line takeaway

> The member list is readable **now** (names are real accessibility text, not paint).
> The pieces that stay unreadable — per-message sender, group name/announcement, the
> three switches — are genuinely self-drawn with no text published on Linux, and no
> amount of bottom-layer work can recover text that Qt never exposes there. The current
> porting round is still valuable (it removes real platform gaps), but it will not make
> those specific fields readable.
