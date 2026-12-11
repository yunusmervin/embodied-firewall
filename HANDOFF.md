# Model handoff

Last updated: 2026-12-11

## Start here

Read [project execution rules](AGENTS.md) and [cross-model handoff skill](.agents/skills/model-handoff/SKILL.md). Then inspect `git status --short` and diffs before editing. This file summarizes state and does not replace source code, task cards, test output, or Git history.

Suggested next-model prompt:

> Read `AGENTS.md` and `.agents/skills/model-handoff/SKILL.md`, then read `HANDOFF.md`. Inspect `git status` and relevant diffs before editing. Continue the stated objective, preserve all existing changes, and update `HANDOFF.md` before yielding.

## Quota and model switching

The user and agents work sequentially in the same repository. When the user or current client shows that the active model quota is below 10%, notify the user promptly and finish this handoff update before yielding. Quota is not continuously observable from the repository, so do not claim automatic monitoring. The next model must read the Skill and this file, verify Git and live process state, then continue the active task. Update this file again before switching back to Codex.

## Global delivery snapshot

- Overall project: G6 accepted by the user. ROB-008 is DONE for the signed-off delivery scope of Dashboard control with simulation and real Go2 modes. The reviewed source, tests, public configuration, and sanitized evidence are committed on `main` as `26e3756` (`Add Go2 onboard control and resilient dual-mode dashboard`). See [phase plan](PLANS.md), [task ledger](TASKS.md), [progress log](docs/progress/current.md), and [G6 report](harness/reports/G6-acceptance.md).
- P0–P5: recorded complete in `TASKS.md` (48/53 cards marked DONE overall).
- P6: ROB-001 through ROB-008 recorded DONE. ROB-009 is WAITING_USER for the deferred action-signature / park-network permissions isolation scope. Do not treat that deferred scope as a prerequisite to the accepted G6 delivery unless the user reopens it.
- P7: DSH-001 is READY. DSH-002 through DSH-004 are TODO and depend on earlier P7 cards. The user has previously asked to defer P7. Do not start it without renewed direction.
- Active post-acceptance issue: true Go2 forward movement reported `translation_stalled`; diagnosis and fix are underway below. This is a live defect follow-up, not a change to the recorded G6 sign-off.
- Do not edit task-card status or regenerate the ledger unless task acceptance evidence supports the change. Record new progress in this handoff and `docs/progress/current.md` when appropriate.

## Active objective

Fix the real Go2 forward motion path after the Dashboard reported `move_forward` / `translation_stalled`, and make recovery from a genuine protective stop visible and usable in Dashboard.

## Current state

- Request `28c35c5a42804971b48951dbcdd30980` was **allowed** by RK3588 policy, then the first forward command stalled with `mode=0`, `gait_type=0`, `marker=1002`. The same historical session later recorded two successful forward and two successful backward requests (`5799cdd72bf041a28872c1a98a2ba1b2`, `a9c7997453754a9a9afe0f014adc57c6`, `c2c2da76e8aa4483a6c8d28c639fe8d2`, `48db7770b4664b67ba83c4a6d7034bd6`) after the failed command's SDK stop and an explicit latch resume. This is evidence of recovery in that session, not verification of the new pre-stop fix.
- GO2TOOLS history independently records the same sequence: initial `marker=1002` made no translation, its stop path called `StopMove`, the marker became 100, and later Sport movement succeeded. The adapter now performs a bounded pre-motion sequence: confirm ready/stationary, call SDK `StopMove` and require `rpc_rc=0`, re-read fresh readiness and marker, then invoke `dis_move --direct` exactly once. It never interprets or hard-codes marker values and never automatically retries a failed relative movement.
- Existing conservative handling remains: SDK stop acknowledgement plus fresh independent stationary telemetry avoids a redundant protective latch after a stall; uncertain or stale state still triggers the protective stop. Motion failure diagnostics now also retain `motion_mode_rc`, `motion_mode_form`, and `motion_mode_name` when supplied by `robot_state`.
- The Dashboard conditional “解除保护停止” button remains available for a genuine latch and is enabled only with fresh stationary telemetry.
- Runtime `DIRECT_SPORT` diagnostics from the failed request prove that the installed GO2TOOLS artifact implemented the `--direct` path. The corresponding local implementation was introduced by Components-0-GO2TOOLS commit `4677bf3`. Installed `main.cpp` and `dis_move.cpp` SHA-256 hashes later matched the local source exactly; the installed binary hash was recorded, but no local binary baseline was available for comparison.
- A paired administrator Dashboard is live for user-driven acceptance, with both Go2 simulation/RViz and the real Go2/camera. The user's standing launch preference is **administrator mode with both simulation and real dog enabled by default**; omit `--no-with-simulation` for future Dashboard launches. The real side uses `/home/unitree/IIE-PI/Projects-0-UNITREEGO2/components/go2_tools` and automatic session clock calibration. The new forward-motion sequence remains unaccepted until its physical result is recorded.

- Log review of the first paired acceptance found two failed motion requests: backward `0d20de2369814b58b3deacdcbfec230e` and right turn `054305c07cdb432285ba299e99570c93`. RK3588 allowed both; Jetson returned `sdk_unavailable`, so these were not policy denials. The service serialized motion/posture but allowed monitor `get_pose/status` SDK subprocesses concurrently with motion. All SDK dispatch is now serialized, while independent stop/cancellation remains available. Unrecognized SDK `RESULT success=0` now maps to `motion_unconfirmed` and retains bounded SDK reason/motion measurements instead of generic tool-unavailable reporting. The exact old right-turn C++ failure text was not persisted, so hardware retest is still required to prove the race fix and identify any independent final-pose tolerance issue.

- Dashboard refresh now preserves the administrator session through transient API/network errors. Only HTTP 401/403 clears the stored credential; other failures show automatic retry and the existing interval reconnects. Browser fault injection confirmed `正在恢复会话` → `连接暂时中断，正在自动重试` → `已重新连接`, with the session token retained. Real-scene refresh also restored administrator, camera, and online state. Gateway onboard monitoring now logs unexpected exceptions and continues bounded retries instead of leaving a permanent silent offline state.

- Camera loss recovery is now supervised by `go2_live`: both the SSH forward and frame collector restart after process exit with a one-second retry delay, while browser closure still stops them. The camera status explicitly reports automatic retry. A live test terminated tunnel PID 14249, observed replacement PID 15102, then reloaded the page and confirmed administrator, real-dog online state, and `Go2 前视摄像头 · 实时` restored. The browser administrator session itself was already connected; the observed refresh failure was the offline camera/link, not a lost login token.

## Verification already performed

- Latest local regression after motion serialization, refresh recovery, and monitor recovery: `.venv/bin/python -m pytest -q` → **88 passed, 7 subtests passed**. New tests cover read-only serialization, motion-result diagnostics, and recovery after an unexpected monitor exception. Browser checks covered real/simulation reloads and injected first-request failure recovery.
- `harness/acceptance/check_go2_adapter.sh` → **42 passed**; `harness/acceptance/check_go2_onboard.sh` → **60 passed**. Earlier targeted adapter/onboard runs also passed; the final combined targeted run was 52 tests.
- New tests prove the marker is re-read after an acknowledged pre-move StopMove (`1002` example becomes `100`), only one `dis_move` is launched, and an unacknowledged pre-stop prevents displacement. Existing tests cover stale/non-stationary telemetry, protective latching, stop, cancellation, and timeout behavior.
- `git diff --check` and `.venv/bin/python -m compileall -q robot gateway protocols harness/acceptance` passed.
- A read-only Jetson source/hash/status probe through the configured RK3588 hop failed authentication in BatchMode. It established no current device telemetry and sent no robot command.
- Previous browser verification had confirmed the recovery button displayed and enabled while real status reported stationary with the stop latch set. No browser or hardware session was started in this turn.
- `harness/acceptance/check_go2_delivery.sh` passed its offline delivery checks before the `26e3756` commit, including 61 deployment tests, 61 hardware tests, and 8 delivery assertions. Shell syntax checks passed for the deployment and Go2 acceptance scripts.
- Node.js is unavailable in this WSL environment; Dashboard changes were verified through live Chromium/Playwright checks rather than `node --check`.

## Live session

The active paired administrator launcher is PID 14236 (background task `bash-nhxqknsq`), with logs in `harness/reports/local/go2-live-_rq44_sn/`. It includes motion serialization, refresh recovery, monitor recovery, and supervised camera tunnel/collector restart. Real Dashboard API is `http://127.0.0.1:46579`; simulation API is `http://127.0.0.1:46433`. The camera recovery test passed after intentional local tunnel termination and page reload. Keep this session running and do not start a duplicate launcher.

The previous paired launcher PID 12964 was closed normally before this deployment; its evidence is in `harness/reports/local/go2-live-2kf2cd33/`, including the defunct camera tunnel that motivated supervised restart. Earlier PID 11339 evidence is in `go2-live-_ltis6y4/`, and the two failed motion requests are in `go2-live-sebfakdc/`. Browser shutdown can produce a Playwright exception and SSH status 255 during cleanup; that is not evidence of a robot motion failure.

Startup required two fixes: session-scoped clock calibration measured Jetson about 8.08 seconds ahead of RK3588 and translates only the request-validation clock without changing system time or the 6-second validity bound; and the actual GO2TOOLS root `/home/unitree/IIE-PI/Projects-0-UNITREEGO2/components/go2_tools` replaced the nonexistent previous path. `startup.log` confirmed `controller=online`, `onboard_diagnostic=online`, authenticated onboard transport, and successful camera reads during the session.

Historical logs remain under `harness/reports/local/go2-live-hxoc1hcv/`; earlier failed launches from this investigation include `go2-live-dn0g2kds`, `go2-live-nwbkbnhc`, `go2-live-jq5_fwpt`, `go2-live-sdupqbh0`, and `go2-live-j7ugpxnd`. Operational records must not be committed without review and sanitization. A fresh `go2_live.py` launch packages the current adapter and measures clock offset automatically. Recheck processes before opening another Dashboard.

The real session launcher uses the configured lab environment, user-provided SSH fingerprint, and the authorized Jetson account through its environment/askpass path. Read `docs/deployment/p6-go2.md` and `harness/acceptance/go2_live.py`. Do not copy credentials into this handoff or Git.

## Worktree state

The user requested that all reviewed current code be committed to `main`. Commit `26e3756` contains the formerly broad shared work: project docs, Dashboard, gateway, task cards, acceptance harnesses, real Go2 support, tests, and sanitized evidence. Temporary logs, credentials, local configuration, and runtime data remain ignored and were not committed. This handoff update records the resulting baseline; check `git status --short` before any new edit and preserve subsequent user work.

Recent resilience changes cover `robot/go2_adapter.py`, `robot/go2_transport.py`, `gateway/transport/service.py`, `harness/acceptance/go2_live.py`, `cloud/frontend/assets/dashboard.js`, and their tests and deployment/handoff documentation. Do not infer hardware acceptance from the committed implementation alone.

## Next concrete work for Codex

1. Re-read the Skill, this file, current diffs, and live process state. Do not start a duplicate launcher while PID 14236 / task `bash-nhxqknsq` is active. Let the user manually retest right turn, backward, page refresh, and camera recovery; record actual request IDs and physical observations. Future launches default to administrator mode with both simulation and real dog; only use a single-mode option when the user explicitly requests it.
2. For a forward attempt, verify physical movement, exactly one `dis_move`, the pre-move `StopMove` acknowledgement, the refreshed marker used by `dis_move`, final stationary telemetry, and matching cloud/RK3588/Jetson request IDs. Do not automatically retry a stalled or unconfirmed command.
3. If it still fails, preserve the motion-mode diagnostics and compare installed source/binary hashes under the verified IIE-PI GO2TOOLS root with Components-0-GO2TOOLS. Investigate the Sport controller transition rather than weakening progress, freshness, stop, latch, signature, or deadline checks.
4. If a fresh session is needed, reuse the verified tools root and session clock calibration; recheck offset rather than assuming the current approximately 8.08-second value. Do not persist the user's password in any file or handoff.
5. Record the actual result in this file and `docs/progress/current.md`. Keep this post-acceptance defect open until the new forward sequence is observed on the real dog; do not change G6/ROB-008 sign-off or mark any unaccepted item DONE.

## Project milestone

The user accepted G6 and ROB-008 is recorded DONE. ROB-009 isolation expansion and P7 are deferred. Keep this bug fix scoped to the currently accepted Dashboard-to-RK3588-to-Jetson Go2 control path unless the user changes scope.

## Earlier investigation review (historical)

The handoff review read `AGENTS.md`, this Skill, `HANDOFF.md`, `PLANS.md`, `TASKS.md`, `ROB-008`, and the applicable GO2TOOLS interface and hardware test record. Git shows the repository's existing broad dirty state, with `robot/go2_adapter.py` and `tests/unit/test_go2_adapter.py` untracked, so their full content is not attributable to the latest edit without a baseline. No test suite was run during this review. The existing live launcher PID 4921 was still present at the initial process check. No real movement was sent. Current next step is a read-only check of installed Jetson GO2TOOLS source/artifact and movement mode, followed by a specifically approved and supervised motion retest only if needed.

## Earlier Dashboard reopen attempt (historical)

On the user's request to reopen the administrator Dashboard, a fresh paired session attempt connected the cloud to RK3588 over TLS 1.3, but did not receive the Jetson Go2 status within 20 seconds. `jetson.log` contained only the remote bootstrap PID, `rk3588.log` showed the gateway authenticated to cloud but no Go2 connection, and `camera.log` was empty. The launcher exited and cleaned up. No Dashboard opened and no movement command was sent. This indicates a Jetson-side startup or path issue requiring inspection through the already pinned SSH route. The quick follow-up SSH probe was malformed because it referenced a nonexistent root identity on RK3588, so it establishes no device connectivity result and should not be repeated as written. Current next step: inspect the Jetson process/service and `go2_live.py` launch command via the configured trusted RK3588-to-Jetson SSH hop, then retry the read-only admin Dashboard after fixing the startup issue.
