---
name: export-grades
description: Export Moodle grades for a UNOESC discipline and, when asked, shape the portal diary CSV. Read first. Never post a grade unless the human names the class, the assessment, and the values.
---

# Export grades

Use this when the human wants grades out of Moodle ON, or a CSV the portal diary can import.

## Before any call

- Credential comes from `UNOESC_USUARIO` / `UNOESC_SENHA` or a mode-`600` file. Never write it down.
- Do not invent a grade, a name, or a class. If a call fails, say it failed.
- Do not log the student list.

## Steps

1. `open_session()`, then `list_disciplines` or `find_discipline` and show `code`, `name`, `dof`.
2. `open_course(session, dof)`. If it raises, stop. There is no course id.
3. `list_grade_items` and show `item_id` and `name`. The last row is the course total from Moodle.
4. Export only what was asked:
   - whole course: `export_grades_csv` or `export_grades_excel`
   - one assignment: `export_assignment_grades`
   - one quiz: `export_quiz_grades`
   - portal diary file: `export_grades_for_portal` (column labels stay `Usuário`, `Atividade`, `Avaliação`, `Tipo de atividade`)
5. Show the path and the row count. Do not paste the rows into the chat.

## Posting into the diary

Only after the human names the discipline, the assessment (`list_diary_assessments`), and confirms the file.

- `import_diary_grades` and `post_diary_grades` write real grades. There is no `dry_run` on them yet. Say that, show the target, and wait for an explicit yes.
- Prefer `list_diary_assessments` and `extract_diary_student_map` before a post.
