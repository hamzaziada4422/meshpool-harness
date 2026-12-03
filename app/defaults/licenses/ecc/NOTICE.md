Meshpool bundles a selection of skills and sub-agents from ECC ("Everything Claude Code"), Copyright (c) 2026 Affaan Mustafa, licensed under the MIT License (the licence text is in the LICENSE file next to this notice).

- Source: https://github.com/affaan-m/ecc, pinned at commit 4adeee6732a12d1540f49a4d50a38ce8c97f9a53 (merge of PR #4052, 2026-11-19).
- Skills: `defaults/skills/ecc-*`. Each folder is a copy of the upstream `skills/<name>` folder, contents unchanged except the `name:` line of SKILL.md and the folder name, which gained the `ecc-` prefix, and two sentences of `ecc-tdd-workflow/SKILL.md` (its Plan Handoff section), reworded with the same meaning because they quoted the phrases they warn against and meshpool's skill scan flagged them.
- Sub-agents: `defaults/agents/ecc-*.md`. Each is a copy of the upstream `agents/<name>.md`, contents unchanged, copied to the user's agents folder only when they switch on "ECC sub-agents" on the Plugins page.
- Not included: ECC's hooks (shell commands that run on events), scripts, installer, commands, rules, MCP configs and the rest of the repository.
