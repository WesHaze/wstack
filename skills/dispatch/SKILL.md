---
name: dispatch
description: Delegate multi-agent work with fresh-context handoffs for workers and orchestrators while keeping the main session lean.
metadata:
  version: "3.1.0"
---

# Dispatch work

Keep the main session as dispatcher. Give one orchestrator the goal, constraints, acceptance checks and source paths.

Have the orchestrator coordinate bounded assignments within the authorized budget. If nesting is unavailable, launch peers reporting to the orchestrator.

- **Researchers** send findings directly to owners.
- **Implementers** work in parallel on separate files.
- **Integrator** preserves the baseline, owns shared interfaces and assembles tested changes.
- **Independent reviewers** verify the integrated flow. Route failures through repair, reintegration and re-review.

At milestones or stalls, checkpoint progress, active owners, open issues, next actions and evidence links in a shared file. End the outgoing assignment. Start its successor with a scoped brief and the checkpoint in fresh context. The orchestrator rotates workers. The dispatcher rotates the orchestrator between batches.

Return only checkpoint paths, decisions requiring user input, unresolved blockers and a final verdict with evidence links.
