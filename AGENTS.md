# unoesc-tools — instructions for AI agents

Coding agents (Codex, Cursor, opencode, T3 Code, Copilot, VS Code, and others) read this file.
It says what the project is, what to never do, and where to edit. Read it before changing anything.

## What it is

Python package (`import unoesc`) that automates the UNOESC teaching portal (`acad.unoesc.edu.br`) and Moodle ON
(`on.unoesc.edu.br`): disciplines, class diary, teaching plan, grades, attendance, messages, the Moodle trail,
and quiz/question-bank export. Professors use it. Write functions change real students' academic records.

## Rules that do not bend

1. **A credential never goes into code, a prompt, a log, a commit, or a message.** It comes from `UNOESC_USUARIO` /
   `UNOESC_SENHA` in the environment, or from a mode-`600` file the process reads and exports. If you do not have
   it, **ask the human**. Do not search, guess, or try passwords.
2. **`dry_run=True` is the default and stays that way.** Every write (trail sync, create section, create activity,
   post grades, import grades, save attendance, post absences, add or remove a meeting, send a message or a push)
   takes `dry_run` and it is turned off only with an explicit order from the human, in the conversation. Show the
   preview before running.
3. **Nothing is deleted.** Do not add a delete operation.
4. **A message to a student or a grade post only happens on an explicit order.** `send_message_to_students`,
   `send_message_to_classes`, `notify_students`, `send_on_notification`, `post_diary_grades`,
   `import_diary_grades`, `post_absences`, and `save_meeting_attendance` affect real people. Confirm the target
   (class, student, value) and prefer the matching read first.
5. **Never invent academic data.** If the source did not answer, say it did not answer. Do not fill in a grade,
   a class, a student name, or plan text.
6. **Student personal data is sensitive.** Do not dump a student list, phone, email, or report into a log, a temp
   file, or anywhere outside the working repository.

## Environment

```bash
pip install -e .          # or: pip install -r requirements.txt
export UNOESC_USUARIO="12345"
export UNOESC_SENHA="..."  # never write this in a tracked file
```

Python >= 3.10 (`pyproject.toml`). Session cookies live in `~/.unoesc_session.json` with mode `600`. When the
session expires, `open_session()` logs in again. `open_course()` raises `RuntimeError` if SSO does not return a
course id.

## Where to start

- `unoesc/__init__.py` — re-exports the public functions. This is the map.
- `unoesc/portal.py` — UNOESC portal (disciplines, diary, teaching plan, grades, messages, reports).
- `unoesc/moodle.py` — Moodle ON (course, sections, activities, writes with `dry_run`).
- `unoesc/grades.py` — grade export (CSV, Excel, per activity, diary format).
- `unoesc/quiz_export.py` — quizzes and the question bank to DOCX/PDF.
- `examples/` — one script per flow, all runnable. **Start here** to see real use.
- `README.md` — API reference.

Public names are English (`list_disciplines`, `create_activity`). Return keys are English too (`name`, `code`,
`meeting_id`, `success`, `message`, `role`). `dof` stays: it is the portal's offering id. An old keyword such as
`nome=` or `ano_periodo=` still works and emits `DeprecationWarning`.

## Code conventions

- Names use `list_`, `get_`, `find_`, `create_`, `update_`, `export_`, `post_`.
- A function builds the request, validates, and returns `dict` / `list`. No hidden business rule.
- Almost every function takes the authenticated `session` first.
- Every write accepts `dry_run` and, when it is on, returns what *would* happen.
- When you add a public function, export it in `unoesc/__init__.py` (`from .module import ...` **and** `__all__`)
  and add it to the README table. A documented function that did not exist has happened before.

## How to test without breaking anything

1. Run the matching script in `examples/` first. Most of them are read-only.
2. Use the read functions (`list_*`, `get_*`, `find_*`, `analyze_*`) to learn the real search terms:
   `discipline_query`, `section_query`, `activity_query`. The portal code looks like `10276/EAD54-13`.
3. For a write: `dry_run=True`, show the preview, and only then execute.
4. Do not create a class, a student, a message, or a grade in the real environment as a test.

## Automated tests (`tests/`)

```bash
pip install -e ".[dev]"
pytest
```

They do not use the network or a credential. They run against a fake session (`FakeMoodleSession` in
`tests/test_moodle_sections.py`) that imitates real Moodle HTML, including an edge case from production: course
editing replaces each section `<a>` with menu items and drops the name, which once broke `create_section()`.
When you fix a parse or write bug, add a regression test in that style.

## Common errors

| Symptom | Likely cause |
|---|---|
| `Login failed` (`LoginFailed`) | missing or expired credential, or the env var is not exported in this process |
| Discipline search misses | the query must match the portal format (`10276/EAD54-13`). List first |
| Moodle session drops | SSO expired: call `open_course()` again |
| `Moodle course id was not found after SSO` | the portal did not return a course URL with `id=` |
| Empty export | quiz with no attempt, or an empty question bank. Check with `analyze_quiz` first |
