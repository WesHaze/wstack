---
name: progressive-cascade
description: Explore unclear problems from first principles and ship verified implementations through fresh compression waves and hard-isolated git worktrees. Use across Codex, Claude, and Antigravity when findings determine later steps or long single-thread context would rot. Skip for a single direct edit.
---

# Progressive cascade

## 1. Start with the user

1. Ask a brief question upfront *only* if the target directory is unclear or an irreversible action lacks permission. Otherwise begin immediately.
2. Initialize the run outside the target workspace with [cascade.py](scripts/cascade.py), passing the user's verbatim request and constraints:
   `python scripts/cascade.py init <target_dir> --charter "<verbatim user request>"`
3. Tell the user briefly what `charter.md` locks in and launch Wave 0 right away, relaying each wave transition (`[Wave N | Staged] ...`, `ASK_HUMAN`, or `DONE`) in plain language as it progresses.

## 2. Run the steps

Each step receives its standalone agent prompt from [prompts/](prompts/) via `python scripts/cascade.py prompt <workspace> [--reviewer]`:
- [oversight.md](prompts/oversight.md) and [review-oversight.md](prompts/review-oversight.md) run in `oversight/`.
- [explore.md](prompts/explore.md), [probe.md](prompts/probe.md), [execute.md](prompts/execute.md), and [review-leaf.md](prompts/review-leaf.md) run in isolated leaf workspaces.

Drive execution using the host's cleanest isolation path:

- **CLI session spawning (`codex`, `claude`)**: Run `python scripts/cascade.py run <run_dir> --host auto` and relay wave milestones to the user until it returns `DONE` or `ASK_HUMAN`.
- **Antigravity conversations (`antigravity`)**: Execute Wave 0 in `oversight/` following `python scripts/cascade.py prompt <oversight_dir>`, tell the user which Wave 1 conversation(s) are launching, and run `python scripts/cascade.py handoff <oversight_dir> --host antigravity`. Each spawned conversation finishes with `handoff` until `ASK_HUMAN` or `DONE`.
- **In-app fresh subagents (when external CLI spawning is unavailable)**: Keep this chat thin. For `oversight/` and each staged leaf workspace, fetch `python scripts/cascade.py prompt <workspace>`, pass that prompt alone to a fresh subagent (`fork_turns: "none"` in Codex), and advance waves with `stage-wave` and `complete-leaf`. If subagents are unavailable, run each prompt pass distinctly in place and disclose self-review.

## 3. Handle human forks and land the result

- **When a wave returns `ASK_HUMAN`**: Show the user the exact fork question, viable options, and recommended simplest default. Wait for their answer, record it with `python scripts/cascade.py amend <run_dir> --note "<user answer>"`, and resume (`run` or `handoff`).
- **When a wave returns `DONE`**: Land the verified result into the target workspace with `python scripts/cascade.py apply-ref <run_dir> --cleanup-worktrees` (passing `--ref <worktree>` for non-git folders). Present the outcome, verification checks passed, key simplicity/fork choices from `oversight/chronicle.md`, and any remaining limitations.
