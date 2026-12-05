"""Tests for unoesc/moodle.py sections, using a fake session. No network, no credentials.

Covers a production bug: create_section(dry_run=False) reported success=False
even after creating the section, because it compared list_sections() before
and after while course editing was still on. In editing mode Moodle replaces
each section <a> with menu items ("Ver", "Link permanente") and drops the
name, so the list_sections() regex matches nothing. The fix turns editing off
before comparing. test_create_section_finds_new_section_despite_editing_mode
is the regression: the old order (editing turned off only at the end) fails it.
"""
import inspect
import warnings
from urllib.parse import parse_qs, urlsplit

from unoesc.moodle import create_section, list_sections, open_course, update_section
from unoesc.portal import post_absences, save_meeting_attendance

BASE = "https://on.unoesc.edu.br"


class FakeResponse:
    def __init__(self, text="", status_code=200, url=""):
        self.text = text
        self.status_code = status_code
        self.url = url


class FakeMoodleSession:
    """Enough of Moodle ON to test sections without a real network.

    sections: ordered list of {"section_id": str, "name": str}.
    """

    def __init__(self, sections):
        self.sections = [dict(s) for s in sections]
        self.editing = False
        self.sesskey = "testsesskey123"
        self.calls: list[tuple[str, str, dict]] = []
        self._next_id = 900000

    def _html_view(self):
        items = []
        for i, s in enumerate(self.sections):
            url = f"{BASE}/course/section.php?id={s['section_id']}"
            if self.editing:
                # Editing mode drops the plain <a> title and shows menu items.
                link = (
                    f'<a href="{url}" class="dropdown-item view menu-action" '
                    f'role="menuitem" tabindex="-1" title="Ver">Ver</a>'
                    f'<a href="{url}" class="dropdown-item menu-action" '
                    f'role="menuitem" tabindex="-1" title="Link permanente">Link permanente</a>'
                )
            else:
                link = f'<a href="{url}">{s["name"]}</a>'
            items.append(f'<li id="section-{i}">{link}</li>')
        sesskey_field = f'<input type="hidden" name="sesskey" value="{self.sesskey}">'
        return "<html><body>" + sesskey_field + "<ul>" + "".join(items) + "</ul></body></html>"

    def _html_editsection(self, section_id):
        sec = next(s for s in self.sections if s["section_id"] == section_id)
        return (
            '<html><body><form method="post" action="/course/editsection.php">'
            f'<input type="hidden" name="id" value="{section_id}">'
            f'<input type="hidden" name="sesskey" value="{self.sesskey}">'
            f'<input type="text" name="name" value="{sec["name"]}">'
            '<select name="visible">'
            '<option value="1" selected>Mostrar</option>'
            '<option value="0">Ocultar</option>'
            "</select>"
            '<input type="submit" name="submitbutton" value="Salvar alterações">'
            "</form></body></html>"
        )

    def get(self, url, params=None, allow_redirects=True, **kwargs):
        base, query = self._split_url(url, params)
        self.calls.append(("GET", base, query))
        if base.endswith("/course/view.php"):
            if "edit" in query:
                self.editing = query["edit"] == "on"
            return FakeResponse(self._html_view(), url=url)
        if base.endswith("/course/changenumsections.php"):
            insert_at = int(query["insertsection"])
            new_id = str(self._next_id)
            self._next_id += 1
            self.sections.insert(insert_at, {"section_id": new_id, "name": "New section"})
            return FakeResponse("", url=url)
        if base.endswith("/course/editsection.php"):
            return FakeResponse(self._html_editsection(query["id"]), url=url)
        raise AssertionError(f"Unmapped GET in the fake session: {base}")

    def post(self, url, data=None, allow_redirects=True, **kwargs):
        base, _ = self._split_url(url, None)
        data = dict(data or {})
        self.calls.append(("POST", base, data))
        if base.endswith("/course/editsection.php"):
            sid = data.get("id")
            for s in self.sections:
                if s["section_id"] == sid:
                    s["name"] = data.get("name", s["name"])
            return FakeResponse("", status_code=200, url=url)
        raise AssertionError(f"Unmapped POST in the fake session: {base}")

    @staticmethod
    def _split_url(url, params):
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}{parts.path}"
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        if params:
            query.update({k: str(v) for k, v in params.items()})
        return base, query


INITIAL_SECTIONS = [
    {"section_id": "100", "name": "Apresentação"},
    {"section_id": "101", "name": "Aula - 01/10/2026"},
    {"section_id": "102", "name": "Aula - 08/10/2026"},
]


def test_list_sections_reads_real_names_when_editing_is_off():
    session = FakeMoodleSession(INITIAL_SECTIONS)
    sections = list_sections(session, "9999")
    assert [sec["name"] for sec in sections] == ["Apresentação", "Aula - 01/10/2026", "Aula - 08/10/2026"]
    assert [sec["section_id"] for sec in sections] == ["100", "101", "102"]


def test_list_sections_misses_names_when_editing_is_on():
    """Editing mode replaces each section link with the "Ver" / "Link permanente" menu.

    create_section() must turn editing off before the before/after compare.
    """
    session = FakeMoodleSession(INITIAL_SECTIONS)
    session.editing = True
    sections = list_sections(session, "9999")
    assert sections == []


def test_create_section_dry_run_does_not_write():
    session = FakeMoodleSession(INITIAL_SECTIONS)
    result = create_section(session, "9999", "Aula - 22/10/2026", position=2, dry_run=True)

    assert result["success"] is True
    assert result["dry_run"] is True
    assert result["section_id"] is None
    assert result["position"] == 2
    called_urls = {base for _, base, _ in session.calls}
    assert f"{BASE}/course/changenumsections.php" not in called_urls
    assert f"{BASE}/course/editsection.php" not in called_urls
    assert len(session.sections) == len(INITIAL_SECTIONS)
    view_gets = [
        call for call in session.calls
        if call[0] == "GET" and call[1].endswith("/course/view.php")
    ]
    assert len(view_gets) == 2


def test_create_section_finds_new_section_despite_editing_mode():
    """Regression: comparing list_sections() while editing is still on hides the new section."""
    session = FakeMoodleSession(INITIAL_SECTIONS)

    result = create_section(session, "9999", "Aula - 22/10/2026", position=2, dry_run=False)

    assert result["success"] is True, result
    assert result["dry_run"] is False
    assert result["section_id"] is not None
    assert result["position"] == 2

    final_sections = list_sections(session, "9999")
    assert final_sections[2]["name"] == "Aula - 22/10/2026"
    assert final_sections[2]["section_id"] == result["section_id"]
    assert len(final_sections) == len(INITIAL_SECTIONS) + 1
    assert session.editing is False


def test_create_section_appends_at_the_default_position():
    session = FakeMoodleSession(INITIAL_SECTIONS)
    result = create_section(session, "9999", "Avaliação final", dry_run=False)
    assert result["success"] is True
    assert result["position"] == len(INITIAL_SECTIONS)
    final_sections = list_sections(session, "9999")
    assert final_sections[-1]["name"] == "Avaliação final"


def test_update_section_renames_with_the_right_session():
    session = FakeMoodleSession(INITIAL_SECTIONS)
    result = update_section(session, "101", name="Aula - 05/10/2026", dry_run=False)
    assert result["success"] is True
    current_name = next(sec["name"] for sec in session.sections if sec["section_id"] == "101")
    assert current_name == "Aula - 05/10/2026"


def test_update_section_dry_run_changes_nothing():
    session = FakeMoodleSession(INITIAL_SECTIONS)
    result = update_section(session, "101", name="Name that must not be saved", dry_run=True)
    assert result["success"] is True
    assert result["dry_run"] is True
    current_name = next(sec["name"] for sec in session.sections if sec["section_id"] == "101")
    assert current_name == "Aula - 01/10/2026"
    called_urls = {base for method, base, _ in session.calls if method == "POST"}
    assert f"{BASE}/course/editsection.php" not in called_urls


def test_absence_writes_default_to_dry_run():
    """Writes that already take dry_run must not post unless it is turned off."""
    assert inspect.signature(save_meeting_attendance).parameters["dry_run"].default is True
    assert inspect.signature(post_absences).parameters["dry_run"].default is True


class _JsonResponse:
    def __init__(self, body):
        self._body = body

    def json(self):
        return self._body


class _RedirectResponse:
    def __init__(self, url):
        self.url = url


class _SsoSession:
    def post(self, url, data=None, headers=None, allow_redirects=True):
        return _JsonResponse({"url": "https://on.unoesc.edu.br/auth/sso"})

    def get(self, url, allow_redirects=True):
        return _RedirectResponse("https://on.unoesc.edu.br/login/index.php")


def test_open_course_raises_when_sso_has_no_course_id():
    from unoesc.errors import ParseError

    try:
        open_course(_SsoSession(), "1414934")
    except ParseError as exc:
        assert "course id" in str(exc)
    else:
        raise AssertionError("open_course returned without a course id")


def test_open_course_retries_one_transport_error():
    import requests

    class _Flaky:
        def __init__(self):
            self.posts = 0

        def post(self, url, data=None, headers=None, allow_redirects=True):
            self.posts += 1
            if self.posts == 1:
                raise requests.ConnectionError("reset")
            return _JsonResponse({"url": "https://on.unoesc.edu.br/course/view.php?id=42"})

        def get(self, url, allow_redirects=True):
            return _RedirectResponse(url)

    _session, course_id = open_course(_Flaky(), "1414934")
    assert course_id == "42"


def test_update_section_accepts_deprecated_nome_keyword():
    session = FakeMoodleSession(INITIAL_SECTIONS)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", DeprecationWarning)
        result = update_section(session, "101", nome="Aula - 05/10/2026", dry_run=True)
    assert result["success"] is True
    assert any(issubclass(item.category, DeprecationWarning) for item in caught)
    current_name = next(sec["name"] for sec in session.sections if sec["section_id"] == "101")
    assert current_name == "Aula - 01/10/2026"
