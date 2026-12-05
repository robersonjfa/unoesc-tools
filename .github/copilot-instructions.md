# Instructions for GitHub Copilot

The project rules live in **`AGENTS.md`** at the repository root. Read it before suggesting changes.

What must not break:

- The UNOESC portal credential never goes into code, a prompt, a log, or a commit — only `UNOESC_USUARIO` /
  `UNOESC_SENHA` in the environment, or a mode-`600` file.
- Every write (trail sync, create section/activity, post grades, save attendance) has `dry_run`, and it stays
  `True` by default. Do not turn it off without an explicit order from the human.
- Nothing is deleted: do not invent a removal.
- A student message, a notification, or a grade post only happens on an explicit order, after the matching read.
- Never invent academic data (grade, class, student, plan) and do not put student personal data in a log.

Map: `unoesc/__init__.py` (public functions), `unoesc/portal.py` (portal), `unoesc/moodle.py` (Moodle ON),
`unoesc/grades.py` (grades), `unoesc/quiz_export.py` (quizzes), `examples/` (one script per flow), and
`README.md` (API reference). Names and return keys are English. `dof` is the portal offering id.

When you add a public function, export it in `unoesc/__init__.py` (`from ... import ...` and `__all__`) and add
it to the README table. A documented function that did not exist has happened before.
