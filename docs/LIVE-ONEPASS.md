# One-pass live-run checklist (:99 release)

> Execute **in order, in one exclusive session**. Started only on the explicit
> release signal. Safety policy (boss, 2026-12-03): destructive/account-visible
> steps stay commit-gated; **saving a note requires the boss's explicit
> authorization before step 4**; anything that might leave the client modified
> is either rolled back in-step or reported plainly as left-modified.
>
> Baseline before starting: 117 implemented / 16 planned / 8 infeasible,
> suite 670 green, tree clean at `fc592f3`+.

## 0. Preconditions (read-only, 2 min)
- [ ] Confirm both login signals: WeChat window ≥ 800 px wide **and** AT-SPI `list '会话'` present with rows.
- [ ] Confirm no covering/detached windows: `xdotool search --name '.'` — only main `微信` (1230×880) + expected clients; raise main window if needed.
- [ ] **Input health probe**: one sidebar click (e.g. 通讯录) + screenshot ground truth. If view doesn't switch → STOP, report (input anomaly not resolved).
- [ ] Snapshot evidence dir names (`evidence/livepass-<n>-*.png` from here on).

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

## 4. Notes flows — **BLOCKED on boss authorization**
- `Collections.take_notes` **saves a visible note** in her client. Run **only** if she has explicitly authorized; preferred pattern: create note titled `livepass-测试-可删除` so she can delete it manually after.
- `save_notes` (export to md) is read-only → safe to run: export 1 note to `/tmp/bl2-notes-test`, verify md file exists + non-empty, leave temp dir.
- **Expected evidence**: md file path + first lines; note-window screenshots.
- Rollback: delete temp exports; the created note (if any) is left with its obvious `livepass` title — deletion needs her action (deleting = destructive, not auto-run).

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
- [ ] `open_chatfiles`: open a chat whose info panel showed `聊天文件` historically; if the button appears in ANY state → click, dump the chat-files window, close it. Else record "absent in these states".
- [ ] `open_add_friend_panel`: one more `快捷操作` attempt with hover; if the popup appears → dump items, dismiss. Else confirm fail-closed with 3-attempt evidence.
- **Expected evidence**: either window/item dumps (→ then implement next code batch) or clean "absent/fail-closed" records to close those notes.
- Rollback: dismiss any popped panels; no state change.

## 9. Post-pass housekeeping
- [ ] Verify message lists unchanged in touched chats (screenshots before/after pairs).
- [ ] Run full suite (`python3 -m unittest discover -s tests -p "test_*.py"`).
- [ ] Update registry notes: flip `live-deferred` → live-verified with evidence paths for every step that ran; leave blocked steps honestly marked.
- [ ] Commit + push (green only).

## Kill criteria (stop the pass, report immediately)
- Input layer dies mid-pass (hover-only) → stop at the current step boundary.
- Any unexpected modal claiming destructive action (`确定`-type on logout/clear/delete) → only 取消, then stop and report.
- Anything that could leave the boss's client modified beyond the pre-approved `livepass`-titled note → skip that step and report it.
