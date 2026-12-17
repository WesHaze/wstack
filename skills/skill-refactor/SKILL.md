---
name: skill-refactor
license: MIT
description: >
  Never use, only to be triggered by the user.
  Losslessly compacts the surface of a skill.
---

# How to write a good skill

## Writing instructions for the SKILL.md
- Give directional hand-off instructions.
- Be concise.
- Preserve every non-self-evident capability, constraint, and decision criterion.
- Don’t guard against mistakes or errors.
- Expose information only once.
- Abstract self-evident information from context or usage.
- Write in imperative.
- Write in literal.
- Leave credentials, environment variables, flags, paths, and output formats to the scripts: their defaults, error messages, and `--help`.
- Mention only the script and its arguments, not how to run it.
- Don't be open to interpretation or an information source.
- A skill should be nearly deterministic.

## Review and improve
Refactor losslessly against the original skill: review text and scripts together, improve, and loop until there are no more findings. Elicit the user before continuing every third iteration.

For the SKILL.md and other markdown files:
1. Does it adhere to the writing instructions?
2. Is it coherent overall?
3. Are sentences and parts of the skill cohesive?
4. Does the hierarchy match the order of importance?
5. Are all callable scripts exposed?
6. Does the skill contain knowledge or information that should instead be self-evident, or have only its result present in instruction form? Make it self-evident through naming, structure, or scripts (omitting what context already makes obvious), or state only the resulting instruction.
7. Do steps describe sequencing, setup, or configuration a script could do? Move it into a control flow script and replace the steps with its call.
8. Was anything non-self-evident from the original skill (including merged or deleted files) lost rather than moved into a script or kept as an instruction? Restore it.

For the scripts:
1. Is logic contained that should be exposed independently for flexible usage?
2. Is wiring done through text instead of a higher-level control flow script?
3. Do names indicate usage?
4. Do defaults, error messages, and `--help` expose every credential, environment variable, flag, path, and output format omitted from markdown?
