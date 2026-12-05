"""Write functions must not touch the portal unless dry_run=False.

The session here is a fake. Nothing is sent to acad.unoesc.edu.br.
"""
from unoesc.portal import (
    add_meeting,
    import_diary_grades,
    notify_students,
    post_diary_grades,
    remove_meeting,
    send_message_to_classes,
    send_message_to_students,
    send_on_notification,
    set_meeting_in_person,
)


class FakeResponse:
    def __init__(self, text="<html></html>", status_code=200, url="https://acad.unoesc.edu.br/fake"):
        self.text = text
        self.status_code = status_code
        self.url = url

    def json(self):
        return {"message": "ok"}


class RecordingSession:
    def __init__(self):
        self.calls = []

    def post(self, url, data=None, **kwargs):
        self.calls.append(("POST", url, data))
        return FakeResponse()

    def get(self, url, params=None, **kwargs):
        self.calls.append(("GET", url, params))
        return FakeResponse()


def test_writes_do_not_call_the_session_by_default():
    session = RecordingSession()
    previews = [
        add_meeting(session, "1414934"),
        remove_meeting(session, "99"),
        set_meeting_in_person(session, "99", True),
        send_message_to_classes(session, "Banco de Dados", "Aviso", "Texto longo o bastante."),
        send_message_to_students(session, "445509", "Aviso", "Texto longo o bastante."),
        send_on_notification(session, "Lembrete de entrega.", "Banco de Dados"),
        notify_students(session, "Banco de Dados", "Texto longo o bastante.", subject="Aviso"),
        import_diary_grades(session, "1414934", "/tmp/notas.csv"),
        post_diary_grades(session, "1414934", {"445509": 9.5}),
    ]
    assert session.calls == []
    assert all(item["dry_run"] is True for item in previews)


def test_add_meeting_posts_only_when_dry_run_is_off():
    session = RecordingSession()
    result = add_meeting(session, "1414934", dry_run=False)
    assert result["dry_run"] is False
    assert session.calls
    assert session.calls[0][0] == "POST"
    assert session.calls[0][2]["action"] == "addEncontro"
    assert "acad.unoesc.edu.br" in session.calls[0][1]


def test_import_and_post_grades_send_only_when_asked():
    session = RecordingSession()
    preview = post_diary_grades(session, "1414934", {"445509": 8})
    assert preview["dry_run"] is True
    assert preview["success"] == 0
    assert session.calls == []

    class DiarySession(RecordingSession):
        def post(self, url, data=None, **kwargs):
            self.calls.append(("POST", url, data))
            if data and data.get("action") == "saveNota":
                return FakeResponse(text="8,0")
            html = '<span id="101-24">8</span><table><tr><th>445509STUDENT</th></tr></table>'
            return FakeResponse(text=html)

    diary = DiarySession()
    sent = post_diary_grades(diary, "1414934", {"445509": 8}, dry_run=False)
    assert sent["dry_run"] is False
    actions = [call[2].get("action") for call in diary.calls if call[2]]
    assert "saveNota" in actions
    assert all("acad.unoesc.edu.br" in call[1] for call in diary.calls)
