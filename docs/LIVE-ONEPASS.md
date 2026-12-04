# One-pass live-run checklist (:99 release) — **FINAL**

> Execute **in order, in one exclusive session**. Started only on the explicit
> release signal. Safety policy (boss, 2026-12-03): destructive/account-visible
> steps stay commit-gated; anything that might leave the client modified is
> either rolled back in-step or reported plainly as left-modified.
>
> **Two authorizations pending (boss being asked 2026-12-04 evening); both are
> OPT-IN steps and will be SKIPPED unless her explicit word is relayed:**
> 1. **Notes flow (step 4)**: creating **and deleting** one test note
>    (`livepass-测试-可删除`). Without her word: run only the read-only
>    `save_notes` export, never `take_notes`.
> 2. **`change_language` round-trip (step 8b, OPTIONAL)**: the recorded
>    option (a) verification — 跟随系统 → 简体中文 → back, with screenshots at
>    every step. Known defect: the 2nd dropdown open may leave a node-less
>    282×177 popup and **may not switch back** — that risk is hers to accept.
>
> Baseline before starting: 117 implemented / 16 planned / 8 infeasible,
> suite 670 green, tree clean at `d4867cb`+.

## 0. Preconditions (read-only, 2 min)
- [x] Confirm both login signals: WeChat window ≥ 800 px wide **and** AT-SPI `list '会话'` present with rows.
- [x] Confirm no covering/detached windows: `xdotool search --name '.'` — only main `微信` (1230×880) + expected clients; raise main window if needed.
- [x] **Input health probe**: one sidebar click (e.g. 通讯录) + screenshot ground truth. If view doesn't switch → STOP, report (input anomaly not resolved).
- [x] Snapshot evidence dir names (`evidence/livepass-<n>-*.png` from here on).

## 1. Clear the inert `#接龙` card (state reset)
- Steps: click into group-chat input → Ctrl+A → Delete/BackSpace → screenshot.
- **Expected evidence**: input visibly empty in screenshot.
- Rollback: none needed (it's a draft; nothing posted). If clearing fails, note and continue (the card cannot auto-send).

## 2. `message_chain(commit=False)` + draft discard
- Steps: `Messages.message_chain('群聊(8)', content='livepass', theme='测试', commit=False)`; screenshot of the chain window before discard; verify message list unchanged afterwards.
- **Expected evidence**: return `{'committed': False}` with `fields` mapping; screenshot of 接龙 window; **message list contains no 接龙 post** (the key assertion); draft-discard confirm (`退出接龙后此次编辑的内容不会保存` → `退出`) observed.
- Rollback: if the flow breaks mid-way, close the chain window via `xdotool windowclose` on the `"群聊"的接龙` window (draft is discarded; nothing posts).
- Policy note: `commit=True` is **not run** in this pass (posting = account-visible).

## 3. `open_note` clean-state retest + collections navigation
- Steps: `Navigator.open_collections()` → assert dict `opened: True`; `collections.open_note()` → note window appears; **close the note window WITHOUT saving** (取消/关闭 — do NOT Ctrl+S).
- **Expected evidence**: collections lists/items readout; note window screenshot; close-path evidence (window gone).
- Rollback: close the note window; nothing saved.
- Flip notes: `open_note` live-deferred → verified; `open_collections` re-verified.

## 4. Notes flows — **GATED on boss authorization (gate #1)**
- **With her word**: `Collections.take_notes(text='livepass-测试-可删除')` →
  verify the note appears → **delete that note** (deletion pre-authorized by the
  same word; verify it's gone). Then `save_notes` export (read-only) to
  `/tmp/bl2-notes-test`, verify md exists + non-empty.
- **Without her word**: run ONLY the `save_notes` export half (read-only);
  `take_notes` is skipped and reported as gated.
- **Expected evidence**: note-window screenshots; note visible-then-gone pairs;
  md file path + first lines.
- Rollback: delete the `livepass` note (in-pass, if authorized); `rm -rf` the
  temp exports. If deletion fails mid-way → report the note as left-behind with
  its exact title.

## 5. Collections flows (read-only)
- `Collections.cardLink_to_url(number=3, delete=False)` → dict of urls (or empty if no link cards — honest either way).
- `Collections.save_files(number=2, target_folder='/tmp/bl2-coll-test')` → saved files verified on disk.
- **Expected evidence**: returned dicts + `ls` of target folder + sizes.
- Rollback: `rm -rf /tmp/bl2-coll-test` (copies only — source untouched).

## 6. Moments smoke (read-only + one commit=False)
- `Moments.dump_recent_posts(number=5)` → parsed rows (name/content/time).
- `Moments.like_posts(number=1, commit=False)` → `{'committed': False}` + screenshot of the popover before dismiss.
- **Expected evidence**: rows json; popover screenshot; **no 赞 ever sent** (post-check: the post's like count unchanged in a follow-up screenshot).
- Rollback: none (read-only + cancel).

## 7. `collect_offAcc_articles` probe
- Steps: attempt `Navigator.search_official_account('河北经贸大学')` (the known OA in the session list) and **record the exact failure surface** (this is the probe: is the OA page's article list exposed as list items in AT-SPI?).
- **Expected evidence**: tree dump of the OA page (roles/names); verdict → implementable via 复制链接 pattern vs Web-container-blocked.
- Rollback: close the OA page; no state change.

## 8. UI-state opener retries (fail-closed candidates)
- [x] `open_chatfiles`: open a chat whose info panel showed `聊天文件` historically; if the button appears in ANY state → click, dump the chat-files window, close it. Else record "absent in these states".
- [x] `open_add_friend_panel`: one more `快捷操作` attempt with hover; if the popup appears → dump items, dismiss. Else confirm fail-closed with 3-attempt evidence.
- **Expected evidence**: either window/item dumps (→ then implement next code batch) or clean "absent/fail-closed" records to close those notes.
- Rollback: dismiss any popped panels; no state change.

## 8b. OPTIONAL — `change_language` round-trip — **GATED (gate #2)**
- **Only with the boss's explicit word** (the recorded option (a) verification).
- Steps: screenshot baseline → `Settings.change_language('简体中文')` (from 跟随系统) →
  screenshot + verify UI switched → `change_language` back → screenshot + verify
  restore. Every step screenshot-documented.
- **Expected evidence**: 3+ screenshots (before/after/restore), registry note flips
  from "partial, may not switch back" to a verified record — or to a precise
  defect record if the known 2nd-dropdown failure reproduces.
- **Rollback / known risk**: the documented defect — second dropdown open may
  leave a node-less 282×177 popup and **the language may not switch back**. If
  restore fails: stop immediately, report the exact UI language state, leave it
  (manual restore in 设置→通用 is trivial for her). That residual risk is
  pre-accepted **only** if she authorized this step.

## 9. Post-pass housekeeping
- [x] Verify message lists unchanged in touched chats (screenshots before/after pairs).
- [x] Run full suite (`python3 -m unittest discover -s tests -p "test_*.py"`).
- [x] Update registry notes: flip `live-deferred` → live-verified with evidence paths for every step that ran; leave blocked steps honestly marked.
- [x] Commit + push (green only).

## Kill criteria (stop the pass, report immediately)
- Input layer dies mid-pass (hover-only) → stop at the current step boundary.
- Any unexpected modal claiming destructive action (`确定`-type on logout/clear/delete) → only 取消, then stop and report.
- Anything that could leave the boss's client modified beyond the pre-approved `livepass`-titled note → skip that step and report it.

---

## Appendix A — input anomaly status (2026-12-04 03:5x)
Step-0 abort fired twice. Mechanism established (see VERIFIED-ASSUMPTIONS #28):
raw button/key events reach the X server but regular dispatch is consumed —
grab-signature at root level; holder unidentified among live processes.
Remedies #1 (close residue Firefox) and #3 (restart portals / webview helpers)
attempted — all ineffective. **Remedy #2 (Xvfb restart → WeChat re-login QR)
pending coordinator authorization.** The pass re-runs unchanged the moment
input dispatch recovers; nothing in this pass ever touched state.

**RESOLUTION (2026-12-04 09:26–10:09)**: Remedy #2 executed (Xvfb :99 restarted,
WeChat relaunched and **auto-resumed its saved session — no QR login screen
appeared, no scan needed**). Input-health probe at 10:08 passed both directions
(通讯录→微信 view switches with click dispatch) — the XInput state corruption is
CURED. See VERIFIED-ASSUMPTIONS #28 resolution and evidence/
QR-LOGIN-STATUS.txt.

## Appendix B — live-pass log (2026-12-04 10:07–11:35, gates #1/#2 HELD)
Executed in order. Evidence under `evidence/livepass-*`; registry flips land in
`docs/api-surface.json` per step.

| Step | Result | Record |
|---|---|---|
| 0 preconditions + input probe | **PASS** | dual signals (1229px + 会话 13 rows); probe cured, `livepass-0-*` |
| 1 clear `#接龙` draft | **PASS** | input visibly empty (`livepass-1-input-crop.png`) |
| 2 `message_chain(commit=False)` | **PASS** | chain window filled (content=livepass, 主题=unmapped→honest), 发起接龙 never clicked, 取消→discard-confirm(退出) observed+captured, no 接龙 post in list; `livepass-2-*` |
| 3 `open_collections` + `open_note` | **PART** | collections `opened:True` + readout PASS; `open_note` **defect**: `collection_rows` grabs left categories list (spy-pinned row[0]='全部收藏'); real chain found (收藏→笔记分类→单击笔记项→笔记窗) opened & closed without saving; `livepass-3-*` |
| 4 notes flows | **GATE #1 PASS（老板 2026-12-04「允许笔记」）** | create `livepass-测试-可删除` → 列表可见 → 删除→确认 → gone（笔记未留存）；save_notes 只读半段=结构受阻（4.13 无 .htm 缓存模型，诚实失败记录）；入口安全修正=「写笔记」新建语义 |
| 5 collections read-only | **BLOCKED→verdict** | `cardLink_to_url`/`save_files` MenuError (same root cause); manual link-card menu probe PASS: 复制链接/转发/编辑标签/多选/删除 present → implementable after row-selection fix; `livepass-5-link-menu.png` |
| 6 Moments smoke | **PART** | `dump_recent_posts`→[] (selector defect: flat `left>240` scan + els[0] container); `like_posts(commit=False)` on real row: 赞 never sent, rows byte-compare unchanged=True; 朋友圈=separate window, feed rows ARE AT-SPI list items (`livepass-6-*`); ⚠ one stale-rect misclick (pitfall #2) opened 群收集 mini-program — cleaned up, zero account-visible action (`livepass-6-incident-*`) |
| 7 OA article probe | **VERDICT** | main search box unusable for automation (paste ok, no results view); 公众号「列表模式」 exposes OA list as real list items (河北经贸大学 first) → implementable via list navigation; article text Web-bound; `livepass-7-oa-listmode.png` |
| 8 openers retry | **FAIL-CLOSED confirmed** | `聊天文件` absent in all observed states; `快捷操作` 3/3 hover+click NOOP |
| 8b `change_language` | **GATE #2 PARTIAL（老板 2026-12-04；缺陷预先接受）** | 跟随系统→简体中文 ✓ ok:true；回程命中已知缺陷（下拉「跟随系统」0 命中 + 282×177 无节点弹层残留）；当前语言=**简体中文**；手动恢复=设置→通用 |
| 9 housekeeping | see below | suite + registry + commit |

Kill-criteria events: none. Unexpected-modals: none. Client end-state: single
main window, inputs empty, touched-chat rows byte-identical to pre-pass text.
