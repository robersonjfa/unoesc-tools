# Skills

Recurring flows for agents that use this package. Each directory has a `SKILL.md`.

| Skill | What it does | Writes? |
|---|---|---|
| `export-grades` | Pull Moodle grades and, when asked, build the portal CSV | Only `import_diary_grades` / `post_diary_grades`, and only after an explicit yes |
| `sync-moodle-trail` | Preview, then optionally apply, a plan-to-Moodle trail sync | `dry_run=True` until the human accepts the preview |
| `audit-teaching-plan` | Compare the teaching plan with the Moodle trail | No |

`dof` is the portal offering id. Public names and return keys are English. See `AGENTS.md`.
