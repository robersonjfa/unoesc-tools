# GEMINI.md

The project instructions are in **`AGENTS.md`** at the repository root. Read that file before changing anything
and follow it.

What must not break:

- Portal credentials only via the environment (`UNOESC_USUARIO` / `UNOESC_SENHA`) or a mode-`600` file — never in
  code, a prompt, a log, or a commit.
- `dry_run=True` is the default on every write, including attendance, and it is turned off only with an explicit
  order from the human.
- A message to a student or a grade post needs an explicit order. Check with the matching read first.
- Never invent academic data, and do not put a student's personal data in a log or a temp file.

Quick map: `unoesc/__init__.py` (public functions), `examples/` (one script per flow), `README.md` (API reference).
Public names and return keys are English. `dof` is the portal offering id and stays. Old keywords emit
`DeprecationWarning`.
