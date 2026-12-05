"""
Moodle ON (on.unoesc.edu.br).

Covers SSO into a course, sections, activities (assignments, quizzes,
forums, resources), search, and file download.

Activity writes follow py-moodle ``update_generic_module``: GET
``modedit.php?update=…``, keep the current form, and apply only the
fields that were asked for. Never deletes.
"""
import re
import os
from datetime import date, datetime
from bs4 import BeautifulSoup
import requests
from requests import Session
from .auth import BASE_URL
from ._compat import deprecated_params
from .errors import LoginFailed, ParseError

MOODLE_BASE = "https://on.unoesc.edu.br"

# Moodle mform date/time prefixes (assign, quiz, forum, …)
_MOODLE_DATETIME_PREFIXES = (
    "allowsubmissionsfromdate",
    "duedate",
    "cutoffdate",
    "gradingduedate",
    "timeopen",
    "timeclose",
    "assesstimestart",
    "assesstimefinish",
)


def _soup(html):
    return BeautifulSoup(html, "html.parser")


# ── Course access ─────────────────────────────────────────────────────────────

def open_course(session: Session, dof: str) -> tuple[Session, str]:
    """Sign in to Moodle via SSO using the offering's DOF.

    The portal issues a JWT. The HTTP session is shared, so the same
    session works for the portal and Moodle after this call.

    Args:
        dof: offering id from ``portal.list_disciplines``.

    Returns:
        ``(session, course_id)`` for the Moodle course.
    """
    def _attempt():
        try:
            resp_link = session.post(
                f"{BASE_URL}/portal/modules/portal/moodleRooms.jspa",
                data={"action": "criarLinkMoodleRooms", "dof": dof},
                headers={"X-Requested-With": "XMLHttpRequest"},
            )
        except requests.RequestException:
            resp_link = session.post(
                f"{BASE_URL}/portal/modules/portal/moodleRooms.jspa",
                data={"action": "criarLinkMoodleRooms", "dof": dof},
                headers={"X-Requested-With": "XMLHttpRequest"},
            )
        url = resp_link.json().get("url")
        if not url:
            raise LoginFailed("Could not build the Moodle SSO link.")
        resp = session.get(url, allow_redirects=True)
        match = re.search(r"id=(\d+)", resp.url)
        if not match:
            raise ParseError("Moodle course id was not found after SSO.")
        return session, match.group(1)

    return _attempt()


# ── Navigation ────────────────────────────────────────────────────────────────

def list_sections(session: Session, course_id: str) -> list[dict]:
    """List every section in the course.

    Returns:
        list[dict]: ``[{name, section_id, url}, ...]``.
        ``name`` is the section title as Moodle shows it
        (for example ``Apresentação``, ``Aula - 09/02/2026``).
    """
    resp = session.get(f"{MOODLE_BASE}/course/view.php?id={course_id}")
    matches = re.findall(
        r'<a href="(https://on\.unoesc\.edu\.br/course/section\.php\?id=(\d+))">(.*?)</a>',
        resp.text, re.DOTALL,
    )
    result = []
    for url, sid, name in matches:
        name = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", name)).strip()
        result.append({"name": name, "section_id": sid, "url": url})
    return result


@deprecated_params(termo="query")
def find_section(session: Session, course_id: str, query: str) -> dict | None:
    """Find a section by a case-insensitive substring of its name.

    Args:
        query: for example ``27/04`` or ``material didático``.

    Returns:
        ``{name, section_id, url}`` or None.
    """
    query = query.lower()
    for s in list_sections(session, course_id):
        if query in s["name"].lower():
            return s
    return None


@deprecated_params(termo="query", tipo="activity_type")
def find_activity(
    session: Session,
    section_id: str,
    query: str,
    activity_type: str | None = None,
) -> dict | None:
    """Find an activity by a case-insensitive substring of its name.

    Args:
        query: for example ``Prova Objetiva``.
        activity_type: Moodle module (``quiz``, ``assign``, ``lti``, ...).
            None matches any type.

    Returns:
        ``{name, activity_type, activity_id, url}`` or None.
    """
    query = query.lower()
    for a in list_activities(session, section_id):
        if activity_type and a["activity_type"] != activity_type:
            continue
        if query in a["name"].lower():
            return a
    return None


def list_activities(session: Session, section_id: str) -> list[dict]:
    """List activities in a section.

    Returns:
        list[dict]: ``[{name, activity_type, activity_id, url}, ...]``.
        ``activity_type`` is the Moodle module: ``assign``, ``quiz``,
        ``resource``, ``url``, ``hsuforum``, ``lti``.
    """
    resp = session.get(f"{MOODLE_BASE}/course/section.php?id={section_id}")
    html = resp.text
    result, seen = [], set()

    # 1. Activities visible in the section (instancename)
    matches = re.findall(
        r'<a[^>]+href="(https://on\.unoesc\.edu\.br/mod/([^/]+)/[^"?]+\?id=(\d+))[^"]*"[^>]*>'
        r'.*?<span[^>]*class="[^"]*instancename[^"]*"[^>]*>(.*?)</span>',
        html, re.DOTALL,
    )
    for url, activity_type, aid, name in matches:
        name = re.sub(r"<[^>]+>", "", name).strip()
        key = (activity_type, aid)
        if key not in seen:
            seen.add(key)
            result.append({"name": name, "activity_type": activity_type, "activity_id": aid, "url": url})

    # 2. Fallback: mod/* links in the section without instancename (e.g. a quiz hidden behind LTI)
    for url in re.findall(r'href="(https://on\.unoesc\.edu\.br/mod/[^"]+)"', html):
        m = re.search(r'/mod/([^/]+)/[^"?]+\?id=(\d+)', url)
        if not m:
            continue
        activity_type, aid = m.group(1), m.group(2)
        if activity_type == "lti" and "coursetools" in url:
            continue
        key = (activity_type, aid)
        if key in seen:
            continue
        seen.add(key)
        name = ""
        chunk = html[max(0, html.find(url) - 400): html.find(url) + 400]
        nm = re.search(r'instancename[^>]*>(.*?)</span>', chunk, re.DOTALL)
        if nm:
            name = re.sub(r"<[^>]+>", "", nm.group(1)).strip()
        if not name:
            vr = session.get(url, allow_redirects=True)
            title = re.search(r"<title>(.*?)</title>", vr.text, re.I)
            if title:
                name = re.sub(r"\s*\|\s*On$", "", title.group(1)).strip()
                name = re.sub(r"^[^:]+:\s*", "", name, count=1)
        result.append({"name": name or f"{activity_type} {aid}", "activity_type": activity_type, "activity_id": aid, "url": url})

    return result


@deprecated_params(nome="name")
def classify_section(name: str) -> str:
    """Classify a trail section from its title.

    The patterns match Portuguese titles written in the course
    (``Aula``, ``Unidade``, ``Semana``, and so on).

    Returns:
        One of ``presentation``, ``plan``, ``unit``, ``week``,
        ``lesson``, ``material``, ``assessment``, ``support``, ``forum``,
        ``other``.
    """
    n = (name or "").strip()
    low = n.lower()
    if re.search(r"apresenta|boas.?vindas|in[ií]cio", low):
        return "presentation"
    if re.search(r"plano\s*de\s*ensino|schedule", low):
        return "plan"
    if re.search(r"^unidade\b|unidade\s*\d+", low):
        return "unit"
    if re.search(r"^semana\s*\d+", low):
        return "week"
    if re.search(r"^aula\b", low) or re.search(r"aula\s*-?\s*\d{1,2}/\d{1,2}", low):
        return "lesson"
    if re.search(r"material\s*did", low):
        return "material"
    if re.search(r"avalia|exame\s*\|\s*a2|\ba2\b|exame\s*final", low):
        return "assessment"
    if re.search(r"apoio|tutorial", low):
        return "support"
    if re.search(r"tira.?d[uú]vida|f[oó]rum", low):
        return "forum"
    return "other"


def _extract_section_date(name: str) -> str | None:
    """Return the first dd/mm/yyyy (or dd/mm/yy) date in a section title."""
    m = re.search(r"(\d{1,2}/\d{1,2}/\d{2,4})", name or "")
    if not m:
        return None
    d, mo, y = m.group(1).split("/")
    if len(y) == 2:
        y = "20" + y
    return f"{int(d):02d}/{int(mo):02d}/{y}"


def get_course_structure(
    session: Session,
    course_id: str,
    *,
    include_activities: bool = False,
) -> dict:
    """Read the current Moodle trail. Does not write.

    Args:
        course_id: Moodle course id.
        include_activities: when True, also list each section's activities
            (slower).

    Returns:
        ``course_id``, ``n_sections``, ``pattern``, ``patterns``, and
        ``sections`` (each with ``name``, ``section_id``, ``url``, ``role``,
        ``data``, and ``activities`` when requested).

        ``pattern`` is ``ead_weeks``, ``in_person_lessons``, ``mixed``, or ``empty``.
    """
    from collections import Counter

    sections_raw = list_sections(session, course_id)
    sections = []
    for s in sections_raw:
        role = classify_section(s["name"])
        item = {
            "name": s["name"],
            "section_id": s["section_id"],
            "url": s["url"],
            "role": role,
            "data": _extract_section_date(s["name"]),
        }
        if include_activities:
            try:
                acts = list_activities(session, s["section_id"])
            except Exception as exc:  # noqa: BLE001 - read is best-effort
                acts = []
                item["activities_error"] = str(exc)
            item["activities"] = acts
            item["n_activities"] = len(acts)
            item["activity_types"] = dict(Counter(a["activity_type"] for a in acts))
        sections.append(item)

    counts = Counter(s["role"] for s in sections)
    if counts.get("week", 0) >= 2 and counts.get("week", 0) >= counts.get("lesson", 0):
        pattern = "ead_weeks"
    elif counts.get("lesson", 0) >= 2:
        pattern = "in_person_lessons"
    elif counts.get("week", 0) and counts.get("lesson", 0):
        pattern = "mixed"
    else:
        pattern = "mixed" if len(sections) else "empty"

    return {
        "course_id": course_id,
        "n_sections": len(sections),
        "pattern": pattern,
        "patterns": dict(counts),
        "sections": sections,
    }


# ── Writes (dry_run=True by default; never deletes) ───────────────────────────

_ACTIVITY_TYPES = ("url", "folder", "hsuforum", "assign", "quiz")


def _read_sesskey(html: str) -> str | None:
    match = re.search(r'name="sesskey"\s+value="([^"]+)"', html)
    if not match:
        match = re.search(r'"sesskey"\s*:\s*"([^"]+)"', html)
    return match.group(1) if match else None


def _sesskey_cache(session) -> dict:
    cache = getattr(session, "_unoesc_sesskeys", None)
    if isinstance(cache, dict):
        return cache
    cache = {}
    try:
        session._unoesc_sesskeys = cache
    except Exception:
        return cache
    return cache


def _get_sesskey(session: Session, course_id: str, html: str | None = None) -> str:
    """Read the sesskey from the course page.

    Reuses a key already stored on this session, and a page the caller
    already fetched, so a write does not GET the course again just for it.
    """
    cache = _sesskey_cache(session)
    if html is None and course_id in cache:
        return cache[course_id]
    if html is None:
        resp = session.get(f"{MOODLE_BASE}/course/view.php", params={"id": course_id})
        html = resp.text
    key = _read_sesskey(html)
    if not key:
        raise ParseError("sesskey was not found on the Moodle course page.")
    cache[course_id] = key
    return key


def _parse_mform(html: str, form_action_substr: str | None = None) -> tuple[object, dict[str, str]]:
    """Read the action and fields of a Moodle mform.

    Same rules as py-moodle ``_extract_modedit_form_data``: checkboxes and
    radios are included only when checked; ``file`` is skipped (the browser
    does not resend the stored value either).

    Returns:
        ``(form_tag, data_dict)``.
    """
    soup = _soup(html)
    form = None
    if form_action_substr:
        form = soup.find("form", action=re.compile(re.escape(form_action_substr), re.I))
    if form is None:
        form = soup.find("form", id=re.compile(r"mform", re.I))
    if form is None:
        form = soup.find("form", class_=re.compile(r"mform", re.I))
    if form is None:
        raise ParseError("Moodle form (mform) was not found.")

    data: dict[str, str] = {}
    for el in form.find_all("input"):
        name = el.get("name")
        if not name:
            continue
        input_type = (el.get("type") or "text").lower()
        if input_type in ("submit", "button", "image", "reset", "file"):
            continue
        if input_type == "checkbox":
            if el.has_attr("checked"):
                data[name] = el.get("value", "1")
            continue
        if input_type == "radio":
            if el.has_attr("checked"):
                data[name] = el.get("value", "")
            continue
        data[name] = el.get("value", "") or ""
    for el in form.find_all("textarea"):
        name = el.get("name")
        if name:
            data[name] = el.get_text() or ""
    for el in form.find_all("select"):
        name = el.get("name")
        if not name:
            continue
        if el.has_attr("multiple"):
            selected = [
                opt.get("value", "")
                for opt in el.find_all("option", selected=True)
            ]
            if selected:
                data[name] = selected[0]
            continue
        opt = el.find("option", selected=True) or el.find("option")
        data[name] = opt.get("value", "") if opt else ""
    return form, data


def _extract_moodle_error(html: str) -> str | None:
    """Read an error message from a Moodle page after a form POST."""
    soup = _soup(html)
    for sel in (
        ".alert-danger",
        ".notifyproblem",
        "#notice .box",
        ".error",
        "[role='alert']",
    ):
        el = soup.select_one(sel)
        if el:
            txt = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
            if txt:
                return txt[:500]
    return None


def _parse_moodle_datetime(value) -> datetime:
    """Convert a datetime, date, or string into a ``datetime`` for Moodle fields.

    Accepted strings: ``dd/mm/yyyy``, ``dd/mm/yyyy HH:MM``, ``yyyy-mm-dd``,
    ``yyyy-mm-ddTHH:MM``, ``yyyy-mm-dd HH:MM``.
    """
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if not isinstance(value, str):
        raise TypeError(f"Invalid Moodle date: {type(value)!r}")
    s = value.strip()
    for fmt in (
        "%d/%m/%Y %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y",
        "%Y-%m-%dT%H:%M",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
    ):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(
        f"Date '{value}' was not recognized. Use dd/mm/yyyy[ HH:MM] or ISO."
    )


@deprecated_params(prefixo="prefix", valor="value", hora="hour", minuto="minute")
def moodle_datetime_fields(
    prefix: str,
    value,
    *,
    enabled: bool = True,
    hour: int | None = None,
    minute: int | None = None,
) -> dict[str, str]:
    """Build ``prefix[year|month|day|hour|minute|enabled]`` mform fields.

    Args:
        prefix: for example ``duedate``, ``timeopen``, ``allowsubmissionsfromdate``.
        value: ``datetime``, ``date``, or string (see ``_parse_moodle_datetime``).
            ``None`` or ``False`` disables the field (``enabled=0``).
        enabled: force the field on or off.
        hour / minute: override the time taken from ``value``.
    """
    if value is None or value is False:
        return {f"{prefix}[enabled]": "0"}
    dt = _parse_moodle_datetime(value)
    h = dt.hour if hour is None else hour
    m = dt.minute if minute is None else minute
    return {
        f"{prefix}[enabled]": "1" if enabled else "0",
        f"{prefix}[day]": str(dt.day),
        f"{prefix}[month]": str(dt.month),
        f"{prefix}[year]": str(dt.year),
        f"{prefix}[hour]": str(h),
        f"{prefix}[minute]": str(m),
    }


def _expand_activity_options(options: dict | None) -> dict[str, str]:
    """Expand date shortcuts into mform fields. Other keys are sent as strings.

    Keys in ``_MOODLE_DATETIME_PREFIXES`` with a date, datetime, string,
    None, or False become ``[day]`` / ``[month]`` / ... fields. Keys that
    are already ``duedate[year]`` pass through.
    """
    if not options:
        return {}
    out: dict[str, str] = {}
    for k, v in options.items():
        if k in _MOODLE_DATETIME_PREFIXES:
            out.update(moodle_datetime_fields(k, v))
            continue
        if isinstance(v, bool):
            out[k] = "1" if v else "0"
        elif v is None:
            continue
        else:
            out[k] = str(v)
    return out


def _resolve_moodle_action(form, default_path: str) -> str:
    action = form.get("action") or default_path
    if action.startswith("/"):
        return MOODLE_BASE + action
    if not action.startswith("http"):
        return f"{MOODLE_BASE}/course/{action}"
    return action


def _set_editing_mode(
    session: Session,
    course_id: str,
    *,
    turn_on: bool = True,
    dry_run: bool = True,
) -> dict:
    """Turn course editing on or off."""
    sesskey = _get_sesskey(session, course_id)
    if dry_run:
        return {"success": True, "dry_run": True, "sesskey": sesskey, "edit": turn_on}
    session.get(
        f"{MOODLE_BASE}/course/view.php",
        params={
            "id": course_id,
            "sesskey": sesskey,
            "edit": "on" if turn_on else "off",
        },
    )
    return {"success": True, "dry_run": False, "sesskey": sesskey, "edit": turn_on}


@deprecated_params(nome="name")
def create_section(
    session: Session,
    course_id: str,
    name: str,
    *,
    position: int | None = None,
    dry_run: bool = True,
) -> dict:
    """Create a course section (topic) and set its name.

    Does not remove existing sections. With ``dry_run=True`` (the default)
    no mutating POST or GET is sent.

    Args:
        course_id: Moodle course id.
        name: section title.
        position: ``insertsection`` index. None appends.
        dry_run: when True, only describe the action.

    Returns:
        ``{success, dry_run, action, name, section_id?, position?, message?}``.
    """
    before = list_sections(session, course_id)
    # HTML section ids (0..n-1)
    resp = session.get(f"{MOODLE_BASE}/course/view.php", params={"id": course_id})
    nums = [int(x) for x in re.findall(r'id="section-(\d+)"', resp.text)]
    last_num = max(nums) if nums else max(0, len(before) - 1)
    insert_at = position if position is not None else (last_num + 1)
    sesskey = _get_sesskey(session, course_id, html=resp.text)

    if dry_run:
        return {
            "success": True,
            "dry_run": True,
            "action": "create_section",
            "name": name,
            "position": insert_at,
            "section_id": None,
            "message": f"Would insert a section at insertsection={insert_at} and rename it to '{name}'.",
        }

    _set_editing_mode(session, course_id, turn_on=True, dry_run=False)
    session.get(
        f"{MOODLE_BASE}/course/changenumsections.php",
        params={
            "courseid": course_id,
            "insertsection": insert_at,
            "numsections": 1,
            "sesskey": sesskey,
        },
        allow_redirects=True,
    )
    # With editing on, Moodle replaces each section <a> with menu items
    # ("Ver", "Link permanente") and drops the section name. list_sections()
    # then matches nothing, so the before/after check fails even when the
    # section was created. Turn editing off before comparing.
    _set_editing_mode(session, course_id, turn_on=False, dry_run=False)
    after = list_sections(session, course_id)
    previous_ids = {s["section_id"] for s in before}
    created_sections = [s for s in after if s["section_id"] not in previous_ids]
    if not created_sections:
        # fallback: last section
        if len(after) > len(before):
            created_sections = after[len(before):]
        else:
            return {
                "success": False,
                "dry_run": False,
                "action": "create_section",
                "name": name,
                "position": insert_at,
                "message": "The new section was not found after changenumsections.",
            }

    created = created_sections[-1]
    ren = update_section(session, created["section_id"], name=name, dry_run=False)
    return {
        "success": bool(ren.get("success")),
        "dry_run": False,
        "action": "create_section",
        "name": name,
        "position": insert_at,
        "section_id": created["section_id"],
        "message": ren.get("message"),
    }


@deprecated_params(nome="name")
def update_section(
    session: Session,
    section_id: str,
    *,
    name: str | None = None,
    visible: bool | None = None,
    dry_run: bool = True,
) -> dict:
    """Update a section's name and, optionally, its visibility. Does not delete."""
    resp = session.get(
        f"{MOODLE_BASE}/course/editsection.php",
        params={"id": section_id},
    )
    try:
        form, data = _parse_mform(resp.text, "editsection.php")
    except RuntimeError as exc:
        return {
            "success": False,
            "dry_run": dry_run,
            "action": "update_section",
            "section_id": section_id,
            "message": str(exc),
        }

    if name is not None:
        data["name"] = name
    # visibility: the field is not always present; skip it when absent
    if visible is not None and "visible" in data:
        data["visible"] = "1" if visible else "0"

    data["submitbutton"] = "Salvar alterações"
    action = form.get("action") or f"{MOODLE_BASE}/course/editsection.php"
    if action.startswith("/"):
        action = MOODLE_BASE + action

    if dry_run:
        return {
            "success": True,
            "dry_run": True,
            "action": "update_section",
            "section_id": section_id,
            "name": name,
            "payload_fields": len(data),
            "message": f"Would rename section_id={section_id} to '{name}'.",
        }

    post = session.post(action, data=data, allow_redirects=True)
    ok = post.status_code == 200
    return {
        "success": ok,
        "dry_run": False,
        "action": "update_section",
        "section_id": section_id,
        "name": name,
        "status_code": post.status_code,
        "message": None if ok else f"HTTP {post.status_code}",
    }


@deprecated_params(tipo="activity_type", nome="name")
def create_activity(
    session: Session,
    course_id: str,
    section_num: int,
    activity_type: str,
    name: str,
    *,
    intro: str | None = None,
    options: dict | None = None,
    dry_run: bool = True,
) -> dict:
    """Create a Moodle activity in the given section.

    Supported types: ``url``, ``folder``, ``hsuforum``, ``assign``, ``quiz``.
    LTI is not supported. ``dry_run=True`` by default.

    Args:
        section_num: section index (0 is the first), not ``section_id``.
        activity_type: Moodle module name.
        name: activity title.
        options: extra fields, for example ``{"externalurl": "https://..."}``.
    """
    activity_type = (activity_type or "").lower().strip()
    if activity_type not in _ACTIVITY_TYPES:
        return {
            "success": False,
            "dry_run": dry_run,
            "action": "create_activity",
            "activity_type": activity_type,
            "name": name,
            "message": f"Activity type '{activity_type}' is not supported. Use: {_ACTIVITY_TYPES}",
        }

    options = options or {}
    resp = session.get(
        f"{MOODLE_BASE}/course/modedit.php",
        params={
            "add": activity_type,
            "type": "",
            "course": course_id,
            "section": section_num,
            "return": 0,
        },
    )
    try:
        form, data = _parse_mform(resp.text, "modedit")
    except RuntimeError as exc:
        return {
            "success": False,
            "dry_run": dry_run,
            "action": "create_activity",
            "activity_type": activity_type,
            "name": name,
            "message": str(exc),
        }

    data["name"] = name
    if "introeditor[text]" in data:
        data["introeditor[text]"] = intro or ""
    if "introeditor[format]" in data and not data.get("introeditor[format]"):
        data["introeditor[format]"] = "1"
    data["section"] = str(section_num)
    data["course"] = str(course_id)
    data["add"] = activity_type
    data["modulename"] = activity_type

    if activity_type == "url":
        url = options.get("externalurl") or options.get("url") or "https://on.unoesc.edu.br"
        data["externalurl"] = url

    extras = _expand_activity_options(
        {k: v for k, v in options.items() if k not in ("externalurl", "url")}
    )
    data.update(extras)

    # Save and return to the course (Moodle button label, sent as-is)
    data["submitbutton2"] = "Salvar e voltar ao curso"
    data.pop("submitbutton", None)

    action = _resolve_moodle_action(form, f"{MOODLE_BASE}/course/modedit.php")

    if dry_run:
        return {
            "success": True,
            "dry_run": True,
            "action": "create_activity",
            "activity_type": activity_type,
            "name": name,
            "section_num": section_num,
            "payload_fields": len(data),
            "changed_fields": extras,
            "message": f"Would create {activity_type} '{name}' in section {section_num}.",
        }

    post = session.post(action, data=data, allow_redirects=True)
    # try to read the cmid from the final URL
    m = re.search(r"[?&]id=(\d+)", post.url or "")
    activity_id = m.group(1) if m and "mod/" in (post.url or "") else None
    ok = post.status_code == 200
    error = None if ok else f"HTTP {post.status_code}"
    if ok:
        moodle_error = _extract_moodle_error(post.text)
        if moodle_error and "modedit" in (post.url or ""):
            ok = False
            error = moodle_error
    return {
        "success": ok,
        "dry_run": False,
        "action": "create_activity",
        "activity_type": activity_type,
        "name": name,
        "section_num": section_num,
        "activity_id": activity_id,
        "status_code": post.status_code,
        "url": post.url,
        "message": error,
    }


@deprecated_params(nome="name")
def update_activity(
    session: Session,
    activity_id: str | int,
    *,
    name: str | None = None,
    intro: str | None = None,
    options: dict | None = None,
    dry_run: bool = True,
) -> dict:
    """Update an existing activity via ``modedit.php?update=…``.

    Same idea as py-moodle ``update_generic_module``: load the current form
    (keep every field), apply only the requested changes, and POST.
    Never deletes the activity. ``dry_run=True`` by default.

    Args:
        activity_id: activity cmid (``id=`` on ``/mod/.../view.php``).
        name: new title (optional).
        intro: new ``introeditor[text]`` (optional).
        options: mform fields to overwrite. Date shortcuts:
            ``duedate``, ``allowsubmissionsfromdate``, ``cutoffdate``,
            ``gradingduedate``, ``timeopen``, ``timeclose`` — a
            ``datetime``, ``date``, ``"dd/mm/yyyy[ HH:MM]"``, or ``None``
            (turns the field off). Raw keys such as ``duedate[year]``
            are also accepted.
        dry_run: when True, do not POST.

    Returns:
        ``success``, ``dry_run``, ``action``, ``activity_id``,
        ``changed_fields``, ``message``, and related keys.
        Each changed field is ``{"before": ..., "after": ...}``.
    """
    activity_id = str(activity_id)
    extras = _expand_activity_options(options)
    if name is None and intro is None and not extras:
        return {
            "success": True,
            "dry_run": dry_run,
            "action": "update_activity",
            "activity_id": activity_id,
            "changed_fields": {},
            "message": "Nothing to update.",
        }

    edit_url = f"{MOODLE_BASE}/course/modedit.php"
    resp = session.get(edit_url, params={"update": activity_id})
    try:
        form, data = _parse_mform(resp.text, "modedit")
    except RuntimeError as exc:
        page_error = _extract_moodle_error(resp.text)
        return {
            "success": False,
            "dry_run": dry_run,
            "action": "update_activity",
            "activity_id": activity_id,
            "message": page_error or str(exc),
        }

    before = dict(data)
    changed: dict[str, dict[str, str | None]] = {}

    def _set(field: str, value: str) -> None:
        previous = before.get(field)
        if previous == value:
            return
        data[field] = value
        changed[field] = {"before": previous, "after": value}

    if name is not None:
        _set("name", name)
    if intro is not None and "introeditor[text]" in data:
        _set("introeditor[text]", intro)
        if "introeditor[format]" in data and not data.get("introeditor[format]"):
            _set("introeditor[format]", "1")

    for k, v in extras.items():
        _set(k, v)

    data["submitbutton2"] = "Salvar e voltar ao curso"
    data.pop("submitbutton", None)

    action = _resolve_moodle_action(form, edit_url)

    if dry_run:
        return {
            "success": True,
            "dry_run": True,
            "action": "update_activity",
            "activity_id": activity_id,
            "name": name if name is not None else data.get("name"),
            "changed_fields": changed,
            "payload_fields": len(data),
            "message": (
                f"Would update activity_id={activity_id} "
                f"({len(changed)} field(s))."
            ),
        }

    # Same as py-moodle: do not follow redirects; 302/303 means success
    post = session.post(action, data=data, allow_redirects=False)
    if post.status_code in (302, 303):
        return {
            "success": True,
            "dry_run": False,
            "action": "update_activity",
            "activity_id": activity_id,
            "name": data.get("name"),
            "changed_fields": changed,
            "status_code": post.status_code,
            "location": post.headers.get("Location"),
            "message": None,
        }

    # Some themes return 200 on the course page after a POST that followed a redirect.
    # Fallback: if status is 200 and the response is not still the form, treat it as success.
    if post.status_code == 200:
        error = _extract_moodle_error(post.text)
        still_on_form = "modedit" in (post.url or "") or bool(
            _soup(post.text).find("form", action=re.compile("modedit", re.I))
        )
        if error and still_on_form:
            return {
                "success": False,
                "dry_run": False,
                "action": "update_activity",
                "activity_id": activity_id,
                "changed_fields": changed,
                "status_code": post.status_code,
                "message": error,
            }
        if not still_on_form:
            return {
                "success": True,
                "dry_run": False,
                "action": "update_activity",
                "activity_id": activity_id,
                "name": data.get("name"),
                "changed_fields": changed,
                "status_code": post.status_code,
                "message": None,
            }

    return {
        "success": False,
        "dry_run": False,
        "action": "update_activity",
        "activity_id": activity_id,
        "changed_fields": changed,
        "status_code": post.status_code,
        "message": (
            _extract_moodle_error(post.text)
            or f"Update failed. HTTP {post.status_code}."
        ),
    }


# ── Assignments ───────────────────────────────────────────────────────────────

def get_assignment(session: Session, activity_id: str) -> dict:
    """Return details of an assignment.

    Returns:
        dict: {title, description, due, url}
    """
    resp = session.get(f"{MOODLE_BASE}/mod/assign/view.php?id={activity_id}")
    soup = _soup(resp.text)
    title   = soup.find("h2")
    description = soup.find("div", class_=re.compile("description|intro"))
    due    = soup.find(string=re.compile(r"due|due|entrega", re.I))
    return {
        "title":    title.get_text(strip=True) if title else "",
        "description": description.get_text(strip=True)[:500] if description else "",
        "due":     due.strip() if due else "",
        "url":       resp.url,
    }


# ── Quizzes ───────────────────────────────────────────────────────────────────

def get_quiz(session: Session, activity_id: str) -> dict:
    """Return details of a quiz.

    Returns:
        dict: {title, intro, url}
    """
    resp = session.get(f"{MOODLE_BASE}/mod/quiz/view.php?id={activity_id}")
    soup = _soup(resp.text)
    title = soup.find("h2") or soup.find("h1")
    intro  = soup.find("div", class_=re.compile("intro|description"))
    return {
        "title": title.get_text(strip=True) if title else "",
        "intro":  intro.get_text(strip=True)[:500] if intro else "",
        "url":    resp.url,
    }


# ── Forums (hsuforum) ─────────────────────────────────────────────────────────

def get_forum(session: Session, activity_id: str) -> dict:
    """Return posts from a forum.

    Returns:
        ``{title, posts: [{author, body}, ...], url}``.
    """
    resp = session.get(f"{MOODLE_BASE}/mod/hsuforum/view.php?id={activity_id}")
    soup = _soup(resp.text)
    title = soup.find("h2") or soup.find("h1")
    posts  = soup.find_all("div", class_=re.compile("forumpost|post"))
    parsed = []
    for p in posts[:10]:
        author = p.find(class_=re.compile("author|name"))
        body = p.find(class_=re.compile("content|message"))
        parsed.append({
            "author": author.get_text(strip=True) if author else "",
            "body": body.get_text(strip=True)[:300] if body else "",
        })
    return {
        "title": title.get_text(strip=True) if title else "",
        "posts":  parsed,
        "url":    resp.url,
    }


# ── Resources (resource / url) ────────────────────────────────────────────────

def download_resource(session: Session, activity_id: str, destination: str | None = None) -> str:
    """Download a resource file (module ``resource``).

    Args:
        activity_id: id of the resource activity.
        destination: path to write. None saves under ``~/Downloads/``
            using the original filename.

    Returns:
        Path of the saved file.
    """
    resp = session.get(
        f"{MOODLE_BASE}/mod/resource/view.php?id={activity_id}",
        allow_redirects=True,
    )
    content_disp = resp.headers.get("Content-Disposition", "")
    m = re.search(r'filename="?([^";\n]+)"?', content_disp)
    name = m.group(1).strip() if m else f"resource_{activity_id}"
    if destination is None:
        destination = os.path.expanduser(f"~/Downloads/{name}")
    with open(destination, "wb") as f:
        f.write(resp.content)
    print(f"File saved to: {destination}")
    return destination
