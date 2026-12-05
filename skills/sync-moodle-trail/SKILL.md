---
name: sync-moodle-trail
description: Preview a Moodle trail sync from a UNOESC teaching plan. dry_run stays on until the human accepts the preview. Never delete a section or an activity.
---

# Sync the Moodle trail from the teaching plan

Use this when the human wants the Moodle course to follow the teaching plan.

## Rules

- `sync_trail_from_plan` defaults to `dry_run=True`. Leave it on until the human accepts the preview in this conversation.
- The sync creates and, only if asked, renames. It does not delete.
- Do not invent units, weeks, or activity titles. Section titles written into Moodle stay in the plan's language (`Apresentação`, `Aula - date`, `Semana N`).

## Steps

1. `open_session()`. `list_teaching_plans(session, year_period)` and confirm `dof`, `code`, `name`, `status`.
2. `get_teaching_plan(session, dof)` and report counts only: units, schedule rows, bibliographies, assessments.
3. `analyze_plan_trail(session, dof)` and show `summary` (`trail_pattern`, dates only in the plan, dates only in the trail).
4. For EAD, if the plan has no Week sections to infer from, ask for `weeks_per_unit` (for example `[2, 3]`). Do not guess the list.
5. `plan_trail_sync(session, dof, include_activities=True)` and list `sections_to_create` and `activities_to_create` (`role`, `name`, `kind`, `section_name`).
6. `sync_trail_from_plan(..., dry_run=True)` and show `success`, `created`, `activities_created`, `errors`.
7. A real run is a separate order: `dry_run=False`, and `create_activities=True` only if the human asked for activities. Show the same preview again first.
