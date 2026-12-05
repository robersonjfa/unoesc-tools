"""
Grade export from UNOESC Moodle ON.

Exports a whole course (CSV or Excel), one assignment, or one quiz.
The portal CSV keeps the column labels the diary importer expects.
"""
import re
import os
import csv
import io
from bs4 import BeautifulSoup
from requests import Session

from ._compat import deprecated_params

MOODLE_BASE = "https://on.unoesc.edu.br"


def _soup(html):
    return BeautifulSoup(html, "html.parser")


def _export_form(session, course_id, export_format="txt"):
    """Return ``(form_soup, sesskey, all_item_ids)`` from the export page."""
    resp = session.get(f"{MOODLE_BASE}/grade/export/{export_format}/index.php?id={course_id}")
    soup = _soup(resp.text)
    form = soup.find("form", action=re.compile("export.php"))
    if not form:
        raise RuntimeError("Grade export form was not found.")
    sesskey = form.find("input", {"name": "sesskey"})["value"]
    item_ids = []
    for checkbox in form.find_all("input", {"type": "checkbox", "name": re.compile("itemids")}):
        match = re.search(r"\[(\d+)\]", checkbox["name"])
        if match:
            item_ids.append(match.group(1))
    return form, sesskey, item_ids


def list_grade_items(session: Session, course_id: str) -> list[dict]:
    """List graded activities in the course.

    Returns:
        list[dict]: ``[{item_id, name}, ...]``.
        ``item_id`` filters an export. The last item is the course total,
        whose label comes from Moodle (often ``Total do curso``).
    """
    resp = session.get(f"{MOODLE_BASE}/grade/export/txt/index.php?id={course_id}")
    soup = _soup(resp.text)
    form = soup.find("form", action=re.compile("export.php"))
    if not form:
        return []
    items = []
    for checkbox in form.find_all("input", {"type": "checkbox", "name": re.compile("itemids")}):
        match = re.search(r"\[(\d+)\]", checkbox["name"])
        if not match:
            continue
        item_id = match.group(1)
        label = checkbox.find_next_sibling("label") or checkbox.find_next("label")
        name = label.get_text(strip=True) if label else item_id
        items.append({"item_id": item_id, "name": name})
    return items


def export_grades_csv(
    session: Session,
    course_id: str,
    item_ids: list[str] | None = None,
    destination: str | None = None,
    separator: str = "comma",
) -> tuple[str, list[dict]]:
    """Export course grades as CSV.

    Args:
        item_ids: item ids to include. None means all of them.
        destination: output path. None writes ``~/Downloads/notas_<course_id>.csv``.
        separator: ``comma``, ``tab``, ``semicolon``, or ``colon``.

    Returns:
        ``(path, rows)``. Column names are whatever Moodle exported
        (for example ``Nome``, ``Sobrenome``, ``Endereço de e-mail``).
    """
    _form, sesskey, all_ids = _export_form(session, course_id, "txt")
    selected = item_ids if item_ids else all_ids

    data = {
        "mform_isexpanded_id_gradeitems": "1",
        "checkbox_controller1": "1",
        "mform_isexpanded_id_options": "0",
        "id": course_id,
        "sesskey": sesskey,
        "_qf__grade_export_form": "1",
        "export_onlyactive": "1",
        "display[real]": "1",
        "separator": separator,
        "decimals": "2",
        "submitbutton": "Download",
    }
    for item_id in selected:
        data[f"itemids[{item_id}]"] = "1"

    resp_dl = session.post(f"{MOODLE_BASE}/grade/export/txt/export.php", data=data)

    if destination is None:
        destination = os.path.expanduser(f"~/Downloads/notas_{course_id}.csv")

    with open(destination, "w", encoding="utf-8") as handle:
        handle.write(resp_dl.text)

    sep_char = {"comma": ",", "tab": "\t", "semicolon": ";", "colon": ":"}.get(separator, ",")
    rows = list(csv.DictReader(io.StringIO(resp_dl.text), delimiter=sep_char))

    print(f"Grades exported: {len(rows)} students → {destination}")
    return destination, rows


def export_grades_excel(
    session: Session,
    course_id: str,
    item_ids: list[str] | None = None,
    destination: str | None = None,
) -> str:
    """Export course grades as Excel (.xlsx).

    Args:
        item_ids: item ids to include. None means all of them.
        destination: output path. None writes ``~/Downloads/notas_<course_id>.xlsx``.

    Returns:
        Path of the saved file.
    """
    _form, sesskey, all_ids = _export_form(session, course_id, "xls")
    selected = item_ids if item_ids else all_ids

    data = {
        "mform_isexpanded_id_gradeitems": "1",
        "checkbox_controller1": "1",
        "mform_isexpanded_id_options": "0",
        "id": course_id,
        "sesskey": sesskey,
        "_qf__grade_export_form": "1",
        "export_onlyactive": "1",
        "display[real]": "1",
        "decimals": "2",
        "submitbutton": "Download",
    }
    for item_id in selected:
        data[f"itemids[{item_id}]"] = "1"

    resp_dl = session.post(f"{MOODLE_BASE}/grade/export/xls/export.php", data=data)

    if destination is None:
        destination = os.path.expanduser(f"~/Downloads/notas_{course_id}.xlsx")

    with open(destination, "wb") as handle:
        handle.write(resp_dl.content)

    print(f"Excel saved to: {destination}")
    return destination


def export_assignment_grades(session: Session, assign_id: str) -> list[dict]:
    """Return grades and submission status for one assignment.

    Args:
        assign_id: ``activity_id`` from ``list_activities``.

    Returns:
        list[dict]: ``[{student, grade, status, submitted_at}, ...]``.
        Cell text is whatever Moodle rendered.
    """
    resp = session.get(f"{MOODLE_BASE}/mod/assign/view.php?id={assign_id}&action=grading")
    soup = _soup(resp.text)
    rows = []
    for tr in soup.find_all("tr", class_=re.compile("student|user")):
        cols = tr.find_all("td")
        if len(cols) < 3:
            continue
        student = tr.find(class_=re.compile("fullname|username"))
        grade = tr.find(class_=re.compile("grade"))
        status = tr.find(class_=re.compile("status|submissionstatus"))
        submitted = tr.find(class_=re.compile("timemodified|date"))
        rows.append({
            "student": student.get_text(strip=True) if student else cols[0].get_text(strip=True),
            "grade": grade.get_text(strip=True) if grade else "-",
            "status": status.get_text(strip=True) if status else "-",
            "submitted_at": submitted.get_text(strip=True) if submitted else "-",
        })
    return rows


# Moodle's own CSV headers, in Portuguese and English. Not our API.
_MOODLE_META_COLUMNS = {
    "nome", "sobrenome", "número de identificação", "instituição",
    "departamento", "endereço de e-mail", "email address",
    "first name", "surname", "id number", "institution", "department",
    "último download realizado neste curso.",
}


@deprecated_params(nome_atividade="activity_name", tipo="activity_kind")
def export_grades_for_portal(
    session: Session,
    course_id: str,
    item_id: str,
    activity_name: str | None = None,
    activity_kind: str = "Tarefa",
    destination: str | None = None,
) -> tuple[str, list[dict]]:
    """Export one Moodle activity as the CSV the UNOESC diary imports.

    The file can be sent with ``import_diary_grades`` or uploaded by hand.
    Column labels stay ``Usuário``, ``Atividade``, ``Avaliação``,
    ``Tipo de atividade`` because that is the portal's format.
    ``activity_kind`` defaults to ``Tarefa``, which is a portal label.

    Args:
        item_id: activity id from ``list_grade_items``.
        activity_name: name written in the CSV. None uses the Moodle name.
        activity_kind: portal activity kind (``Tarefa``, ``Quiz``, ...).
        destination: output path. None writes ``~/Downloads/portal_<slug>.csv``.

    Returns:
        ``(path, rows)`` with those four portal columns.
    """
    if activity_name is None:
        items = list_grade_items(session, course_id)
        item = next((i for i in items if i["item_id"] == item_id), None)
        activity_name = item["name"] if item else item_id

    _, moodle_rows = export_grades_csv(session, course_id, item_ids=[item_id], separator="comma")

    def _grade_column(keys: list[str]) -> str | None:
        target = activity_name.lower()
        for key in keys:
            if target in key.lower():
                return key
        for key in keys:
            lowered = key.lower()
            if lowered not in _MOODLE_META_COLUMNS and "total do curso" not in lowered and "last downloaded" not in lowered:
                return key
        return None

    result = []
    for row in moodle_rows:
        keys = list(row.keys())
        first_col = next((k for k in keys if k.lower() in ("nome", "first name")), keys[0] if keys else "")
        last_col = next((k for k in keys if k.lower() in ("sobrenome", "surname")), keys[1] if len(keys) > 1 else "")
        grade_col = _grade_column(keys)

        full_name = f"{row.get(first_col, '')} {row.get(last_col, '')}".strip().upper()
        raw_grade = row.get(grade_col, "0") if grade_col else "0"
        try:
            grade_text = f"{float(raw_grade):.2f}"
        except (ValueError, TypeError):
            grade_text = "0.00"

        result.append({
            "Usuário": full_name,
            "Atividade": activity_name.upper(),
            "Avaliação": grade_text,
            "Tipo de atividade": activity_kind,
        })

    if destination is None:
        slug = re.sub(r"\W+", "_", activity_name).strip("_").lower()
        destination = os.path.expanduser(f"~/Downloads/portal_{slug}.csv")

    with open(destination, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["Usuário", "Atividade", "Avaliação", "Tipo de atividade"],
        )
        writer.writeheader()
        writer.writerows(result)

    print(f"Portal CSV written: {len(result)} students → {destination}")
    return destination, result


def export_quiz_grades(session: Session, quiz_id: str) -> list[dict]:
    """Return attempt rows for a quiz.

    Args:
        quiz_id: ``activity_id`` from ``list_activities``.

    Returns:
        One dict per attempt. Keys are the table headers Moodle rendered
        (often ``Nome`` / ``Sobrenome``, ``E-mail``, ``Situação``, and so on).
    """
    resp = session.get(f"{MOODLE_BASE}/mod/quiz/report.php?id={quiz_id}&mode=overview")
    soup = _soup(resp.text)
    table = (
        soup.find("table", id=re.compile("attempts"))
        or soup.find("table", class_=re.compile("generaltable"))
    )
    if not table:
        return []
    headers = [th.get_text(strip=True) for th in table.find_all("th")]
    rows = []
    for tr in table.find_all("tr")[1:]:
        cols = [td.get_text(strip=True) for td in tr.find_all("td")]
        if cols:
            rows.append(dict(zip(headers, cols)) if headers else cols)
    return rows
