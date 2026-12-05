---
name: audit-teaching-plan
description: Read-only audit of a UNOESC teaching plan against the Moodle trail. Report gaps. Do not create sections or post grades.
---

# Audit a teaching plan

Use this when the human wants to know whether the plan and the Moodle trail match. This skill does not write.

## Steps

1. `open_session()`. `list_teaching_plans` for the period the human named. If they did not name one, list the current period and ask which `dof`.
2. `get_teaching_plan(session, dof)`. Report, without inventing text:
   - `discipline`, `general_objective` present or empty
   - number of `units`, `schedule` rows, `bibliographies`, `assessments`
   - schedule rows whose `start_date` is missing
3. `open_course` and `get_course_structure(session, course_id)`. If `open_course` raises, say SSO did not return a course id and stop the Moodle half.
4. `analyze_plan_trail(session, dof)` and report:
   - `trail_pattern` (`ead_weeks`, `in_person_lessons`, `mixed`, `empty`)
   - `dates_only_in_plan` and `dates_only_in_trail`
   - section `role` counts from `patterns`
5. Do not call `sync_trail_from_plan`, `create_section`, or `create_activity` from this skill. If the human wants the trail updated, switch to `sync-moodle-trail` and keep `dry_run=True`.

## What not to put in the answer

Student names, emails, phones, or a grade table. This audit is about the plan and the course structure.
