---
# Required (Agent Skills standard)
name: skill-name # 1-64 chars, lowercase alphanumeric + hyphens, matches folder name
description: >
  State what the skill does and when to use it (1-1024 chars).

# Optional (Agent Skills standard)
# license: MIT
# compatibility: Requires <runtime, OS, packages, or network access> (max 500 chars)
# metadata:
#   author: <owner>
#   version: "1.0.0"
# allowed-tools: Read Write Bash(git *)

# Optional (client extensions: Claude Code, Copilot, etc.)
# argument-hint: "[target] [mode]"         # Autocomplete parameter hint for /skill-name
# arguments:                               # Named positional params (YAML list or space-separated)
#   - target                               # Bound to $target, $mode in the body
#   - mode
# user-invocable: true                     # Set false to hide from / slash menu
# disable-model-invocation: false          # Set true to require manual /skill-name trigger
# paths:                                   # Limit auto-activation to matching file globs
#   - "src/**/*.ts"
# context: fork                            # Run in an isolated subagent context
# agent: general-purpose                   # Subagent type when context: fork (e.g. Explore, Plan)
# model: <model-name>                      # Model override for this skill
# effort: medium                           # Reasoning effort: low | medium | high | max
# shell: bash                              # Inline command shell: bash | powershell
# disallowed-tools:                        # Explicitly remove tools while active
#   - Write
# hooks:                                   # Lifecycle hooks (PreToolUse, PostToolUse, etc.)
#   PreToolUse:
#     - matcher: "Bash"
#       hooks:
#         - type: command
#           command: "${CLAUDE_SKILL_DIR}/scripts/validate.sh"
---

# <Imperative skill title>

State the scope, inputs, and non-self-evident constraints or decision criteria.

Use [run.py](scripts/run.py) with `<required-args>` and optional `<optional-args>`. Leave credentials, environment variables, flags, paths, and output formats to the script's defaults, error messages, and `--help`.

See [reference.md](references/reference.md) for detailed reference material loaded on demand.

Verify the result against the expected output or state before finishing.

<!--
Optional directory layout:
  skills/<skill-name>/
  ├── SKILL.md             # Required: instructions and frontmatter
  ├── scripts/             # Optional: executable helpers (document flags via --help)
  ├── references/          # Optional: bulky docs loaded on demand
  ├── assets/              # Optional: templates, data files, static assets
  └── agents/openai.yaml   # Optional: Codex UI metadata, policy, and MCP dependencies

Optional runtime substitutions (Claude Code and compatible harnesses):
  $ARGUMENTS               # Full argument string passed on invocation
  $ARGUMENTS[0], $0, $1    # Positional arguments (space-delimited or quoted)
  $target, $mode           # Named arguments declared in frontmatter `arguments:`
  ${CLAUDE_SKILL_DIR}      # Absolute path to this skill's directory
  ${CLAUDE_SESSION_ID}     # Current session ID
  !`command`               # Preprocessing shell output injected before prompt evaluation

Before committing:
  - Keep skills generally applicable (see AGENTS.md).
  - Run the skill-refactor checklist on SKILL.md and scripts together.
  - Delete this comment block and unused optional files/fields.
-->
