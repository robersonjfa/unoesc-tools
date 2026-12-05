# CLAUDE.md

@AGENTS.md

## Claude Code specifics

- Before anything that **writes** to the portal or Moodle, run with `dry_run=True`, show the preview, and wait
  for the human to confirm. Never turn `dry_run` off on your own. Attendance writes
  (`save_meeting_attendance`, `post_absences`) default to `dry_run=True` as well.
- For a change that touches more than one file, plan first: show the plan, then implement.
- Personal preferences of the person running this go in `CLAUDE.local.md` (not versioned), not here.
- Do not ask for the portal password in chat. If it is needed, tell the person to export `UNOESC_USUARIO` and
  `UNOESC_SENHA`, or to keep them in a mode-`600` file.
