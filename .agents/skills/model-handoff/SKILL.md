---
name: model-handoff
description: Safely hand off ongoing repository work between Codex, Kimi, or another coding model using a shared handoff file and Git state.
---

# Cross-model repository handoff

Use this skill when another model may continue work in this repository, or when resuming work another model started.

## Before continuing

1. Read `AGENTS.md`, `HANDOFF.md`, and the linked project/task documents named there.
2. Run `git status --short` and inspect relevant diffs before editing. The handoff file is a summary, not a replacement for the working tree.
3. Treat all pre-existing edits as shared work. Do not reset, checkout over, clean, or overwrite them. Identify their owner from `HANDOFF.md` when possible. If ownership is unclear, preserve the edits and continue only in independent files or ask the user before touching overlapping changes.
4. Confirm the active objective and its acceptance criteria. Resume from current evidence, not from an old suggested plan.

## While working

- Keep one active writer in a shared working tree. The user should switch models sequentially. If parallel work is required, use separate Git worktrees and branches, then integrate explicitly.
- Avoid committing unless the user asks. If committing is requested, stage only files belonging to the agreed task and inspect the staged diff first.
- Never place secrets, tokens, private keys, raw credentials, or sensitive device logs in `HANDOFF.md` or Git.
- Keep task status and evidence in the project's task cards and ledger as required by `AGENTS.md`. The handoff file supplements those records.
- When the user reports, or the active client clearly indicates, that the current agent's quota is below 10%, promptly tell the user to switch models. Before yielding, update `HANDOFF.md` with the actual stopping point, global task status, modified files, verification, live processes, blockers, and one concrete next action. Do not claim to monitor quota continuously: only use an explicit quota signal visible in the current interface/session or provided by the user.
- Maintain a global delivery snapshot in `HANDOFF.md` with phase gates, completed/accepted scope, remaining task-card states, deferred items, current active task, evidence links, and next milestone. Reconcile this snapshot against `TASKS.md`, relevant cards, `PLANS.md`, and `docs/progress/current.md` whenever handing off. Never infer DONE from implementation alone.

## Before yielding to another model

Update `HANDOFF.md` with the date, global delivery snapshot, active objective, completed work, current worktree state, exact verification performed, outstanding decisions/blockers, and the next concrete action. Link relevant files and sanitized evidence. Mark whether a live service or process is still running, and give the command to inspect or stop it without including secrets.

Do not claim tests, hardware operations, or deployment steps that were not actually observed. Do not remove another model's changes when finishing your own task.

## Suggested prompt for the next model

"Read `AGENTS.md` and `.agents/skills/model-handoff/SKILL.md`, then read `HANDOFF.md`. Inspect `git status` and the relevant diffs before editing. Continue the stated objective from the current repository state, preserve existing changes, and update `HANDOFF.md` before yielding."
