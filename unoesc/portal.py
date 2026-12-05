"""
Funções para o Portal de Ensino UNOESC (acad.unoesc.edu.br).

Cobre: disciplinas, diário de classe, plano de ensino, notas,
listas de presença, ocorrências, mensagens, horários.
"""
import os
import re
from bs4 import BeautifulSoup
from requests import Session
from .auth import BASE_URL
from ._compat import deprecated_params
from .errors import NotFound

MODULES = {
    "online_class":           "/portal/modules/prof/aulaOnlineMoodlerooms.jspa?t=1",
    "assessments":            "/portal/modules/prof/avaliacao.jspa",
    "occurrences":           "/portal/modules/prof/alunoCursoObservacao.jspa",
    "message_students":       "/portal/modules/prof/sendmail.jspa",
    "message_select":   "/portal/modules/prof/sendmail2.jspa",
    "message_compose":       "/portal/modules/prof/sendmail3.jspa",
    "message_graduates":     "/portal/modules/prof/sendmailFormado.jspa?evt=formado",
    "message_teachers":  "/portal/modules/prof/sendmailprof.jspa",
    "on_notification":        "/portal/modules/prof/sendNotificationProfessor.jspa",
    "class_diary":         "/portal/modules/prof/diarioClasse.jspa",
    "teaching_plan":          "/portal/modules/prof/planoEnsino.jspa",
    "diary_review":        "/portal/modules/prof/diarioClasseTramiteCoordenador.jspa",
    "plan_review":         "/portal/modules/prof/planoEnsinoCoordenadorAcessor.jspa",
    "activity_plan":      "/portal/modules/prof/planoAtividades.jspa",
    "list_timetable":       "/portal/modules/prof/quadroHorariosProfessor.jspa",
    "grade_query":        "/portal/modules/prof/consnota.jspa",
    "attendance_a1":     "/portal/modules/prof/alulistag2.jspa",
    "list_a2_students":   "/portal/modules/prof/alulistaexame.jspa",
    "report_signatures": "/portal/modules/prof/aluassinat.jspa",
    "report_profiles":      "/portal/modules/prof/aluperfil.jspa",
    "report_phones":   "/portal/modules/prof/alufone.jspa",
    "diary_meetings":          "/portal/modules/prof/diarioClasseAulas.jspa",
    "diary_grades":          "/portal/modules/prof/diarioClasseAvaliacoesNotas.jspa",
    "diary_file":        "/portal/modules/prof/diarioClasseAvaliacoesArquivo.jspa",
}


# ── Utilitários internos ──────────────────────────────────────────────────────

def _soup(html):
    return BeautifulSoup(html, "html.parser")

def _get(session, module, params=None):
    path = MODULES.get(module, module)
    return session.get(f"{BASE_URL}{path}", params=params, allow_redirects=True)

def _post(session, module, data):
    path = MODULES.get(module, module)
    return session.post(f"{BASE_URL}{path}", data=data, allow_redirects=True)

def _table(soup, index=0):
    """Converte tabela HTML em lista de dicts. Usa <th> como chaves."""
    tables = soup.find_all("table")
    if not tables or index >= len(tables):
        return []
    table = tables[index]
    headers = [th.get_text(strip=True) for th in table.find_all("th")]
    rows = []
    for tr in table.find_all("tr")[1:]:
        cols = [re.sub(r"\s+", " ", td.get_text()).strip() for td in tr.find_all("td")]
        if cols:
            rows.append(dict(zip(headers, cols)) if headers else cols)
    return rows


# ── Disciplinas ───────────────────────────────────────────────────────────────

@deprecated_params(ano_periodo="year_period")
def list_disciplines(session: Session, year_period: str | None = None) -> list[dict]:
    """Lista disciplinas do professor com acesso ao Moodle.

    Args:
        ano_periodo: ex. "2026/1". None = período atual.

    Returns:
        list[dict]: [{codigo, nome, dof}, ...]
          - dof: identificador usado para abrir o curso no Moodle
    """
    params = {"selAnoPeriodo": year_period} if year_period else None
    resp = _get(session, "online_class", params)
    rows = re.findall(
        r'<a class="link-moodle"\s+data-dof="(\d+)"[^>]*>\s*(.*?)\s*</a>',
        resp.text, re.DOTALL,
    )
    result = []
    for dof, text in rows:
        text = re.sub(r"\s+", " ", text).strip()
        parts = text.split(" - ", 1)
        result.append({
            "code": parts[0].strip(),
            "name":   parts[1].strip() if len(parts) > 1 else text,
            "dof":    dof,
        })
    return result


@deprecated_params(termo="query")
def find_discipline(session: Session, query: str) -> dict | None:
    """Busca disciplina por código ou nome parcial (case-insensitive).

    Returns:
        dict com {codigo, nome, dof} ou None se não encontrado.
    """
    query = query.lower()
    for d in list_disciplines(session):
        if query in d["code"].lower() or query in d["name"].lower():
            return d
    return None


# ── Diário de Classe ──────────────────────────────────────────────────────────

def list_class_diaries(session: Session, year_period: str | None = None) -> list[dict]:
    """Lista diários de classe do professor no período.

    Args:
        ano_periodo: ex. ``"2026/1"``. None = período selecionado no portal.

    Returns:
        list[dict]: [{dof, nome, codigo, fase, turma, estudantes, pcd, bloqueado}]
          - dof:        identificador da oferta (abre encontros/presenças)
          - bloqueado:  True quando o plano de ensino não está deferido
                        (sem link para o diário)
    """
    data = {"submit": "Consultar"}
    if year_period:
        data["selAnoPeriodo"] = year_period
    resp = _post(session, "class_diary", data)
    soup = _soup(resp.text)
    result = []
    for tr in soup.find_all("tr"):
        link = tr.find("a", href=re.compile(r"diarioClasseAulas\.jspa\?dof=(\d+)"))
        cells = [re.sub(r"\s+", " ", td.get_text()).strip() for td in tr.find_all("td")]
        if not cells:
            continue
        # Linha típica: componente | obs | fase | turma | estudantes | pcd
        component = cells[0] if cells else ""
        if not re.search(r"\d{4,5}\s*-", component):
            continue
        parts = component.split(" - ", 1)
        code = parts[0].strip()
        name = parts[1].strip() if len(parts) > 1 else component
        dof = None
        locked = True
        if link:
            m = re.search(r"dof=(\d+)", link.get("href", ""))
            if m:
                dof = m.group(1)
                locked = False
                nome_link = re.sub(r"\s+", " ", link.get_text()).strip()
                if nome_link:
                    partes_l = nome_link.split(" - ", 1)
                    code = partes_l[0].strip()
                    name = partes_l[1].strip() if len(partes_l) > 1 else nome_link
        # Colunas: componente | obs | fase | turma | (vazio/ícone) | estudantes | pcd
        result.append({
            "dof":        dof,
            "code":     code,
            "name":       name,
            "phase":       cells[2] if len(cells) > 2 else "",
            "class_group":      cells[3] if len(cells) > 3 else "",
            "student_count": cells[5] if len(cells) > 5 else (cells[4] if len(cells) > 4 else ""),
            "pcd":        cells[6] if len(cells) > 6 else (cells[5] if len(cells) > 5 else ""),
            "locked":  locked,
        })
    return result


def open_class_diary(session: Session, dof: str) -> str:
    """Retorna HTML bruto do quadro de encontros do diário.

    Args:
        dof: código DOF da disciplina ofertada.
    """
    resp = session.get(
        f"{BASE_URL}{MODULES['diary_meetings']}",
        params={"dof": dof},
    )
    return resp.text


def list_meetings(session: Session, dof: str) -> list[dict]:
    """Lista os encontros (aulas) do quadro do diário de classe.

    Args:
        dof: código DOF da disciplina (campo ``dof`` de ``list_class_diaries`` /
             ``list_disciplines``).

    Returns:
        list[dict]: [{aula, titulo, data, matriculados, presencial, pode_remover}]
          - aula:         ID usado em ``get_meeting_attendance`` / salvar faltas
          - presencial:   True/False/None
          - pode_remover: se o portal exibe "Remover Encontro"
    """
    resp = session.post(
        f"{BASE_URL}/portal/modules/prof/diarioClasseAulasQuadro.jspa",
        data={"action": "getQuadro", "dof": dof},
    )
    soup = _soup(resp.text)
    meetings = []
    for div in soup.find_all("div", id=re.compile(r"^a_\d+")):
        meeting_id = div.get("id", "").replace("a_", "", 1)
        title_el = div.find("h3")
        title = re.sub(r"\s+", " ", title_el.get_text()).strip() if title_el else ""
        text = re.sub(r"\s+", " ", div.get_text(" ")).strip()
        m_data = re.search(r"Data:\s*(.+?)(?:\s+Matriculados:|$)", text)
        m_mat = re.search(r"Matriculados:\s*(\d+)", text)
        in_person = None
        if re.search(r"\bNão presencial\b", text, re.I):
            in_person = False
        elif re.search(r"\bPresencial\b", text, re.I):
            in_person = True
        meetings.append({
            "meeting_id":         meeting_id,
            "title":       title,
            "data":         m_data.group(1).strip() if m_data else "",
            "enrolled": int(m_mat.group(1)) if m_mat else None,
            "in_person":   in_person,
            "can_remove": "Remover Encontro" in text or "delEncontro" in str(div),
        })
    return meetings


def add_meeting(session: Session, dof: str) -> dict:
    """Adiciona um encontro ao quadro do diário (mesma ação do botão do portal).

    Returns:
        dict com {sucesso, status_code, encontros}
    """
    resp = session.post(
        f"{BASE_URL}/portal/modules/prof/diarioClasseAulasQuadro.jspa",
        data={"action": "addEncontro", "dof": dof},
    )
    return {
        "success": resp.status_code == 200,
        "status_code": resp.status_code,
        "meetings": list_meetings(session, dof) if resp.status_code == 200 else [],
    }


@deprecated_params(aula="meeting_id")
def remove_meeting(session: Session, meeting_id: str, dof: str | None = None) -> dict:
    """Remove um encontro do quadro.

    Falha se houver QR Code de presença em aberto.

    Args:
        aula: ID do encontro.
        dof:  opcional; se informado, devolve a lista atualizada de encontros.
    """
    resp = session.post(
        f"{BASE_URL}/portal/modules/prof/diarioClasseAulasQuadro.jspa",
        data={"action": "delEncontro", "aula": meeting_id},
    )
    out = {
        "success": resp.status_code == 200,
        "status_code": resp.status_code,
    }
    if dof and resp.status_code == 200:
        out["meetings"] = list_meetings(session, dof)
    return out


@deprecated_params(aula="meeting_id", presencial="in_person")
def set_meeting_in_person(session: Session, meeting_id: str, in_person: bool) -> dict:
    """Marca o encontro como presencial (S) ou não presencial (N).

    Em EAD, encontros não presenciais ocultam o quadro de faltas.
    """
    resp = session.post(
        f"{BASE_URL}/portal/modules/prof/diarioClassePresencasTipo.jspa",
        data={
            "action": "setPresencial",
            "aula": meeting_id,
            "presencial": "S" if in_person else "N",
        },
    )
    return {"success": resp.status_code == 200, "status_code": resp.status_code}


def _parse_attendance_html(html: str) -> dict:
    """Extrai metadados e alunos da página Conteúdo/Faltas."""
    soup = _soup(html)
    if "Diário de Classe publicado" in html:
        h2 = soup.find("h2")
        return {
            "published": True,
            "discipline": re.sub(r"\s+", " ", h2.get_text()).strip() if h2 else "",
            "meeting_id": None,
            "students": [],
            "message": "Diário de Classe publicado! Contate a Secretaria Acadêmica!",
        }

    form = soup.find("form", id="frmPres") or soup.find("form")
    def _val(name, default=""):
        if not form:
            return default
        el = form.find(["input", "textarea", "select"], attrs={"name": name})
        if not el:
            return default
        if el.name == "textarea":
            return el.get_text()
        if el.name == "select":
            opt = el.find("option", selected=True) or el.find("option")
            return opt.get("value", "") if opt else default
        return el.get("value", default) or default

    meeting_id = _val("aula")
    students = []
    for inp in soup.select("input[name^=presencas_]"):
        ra = inp["name"].split("_", 1)[1]
        tr = inp.find_parent("tr")
        tds_txt = []
        if tr:
            for td in tr.find_all("td", recursive=False):
                # tooltip "Dados pessoais" polui o texto — remove antes de ler
                clone = _soup(str(td)).find("td")
                tip = clone.select_one(".tooltiptext") if clone else None
                if tip:
                    tip.decompose()
                tds_txt.append(re.sub(r"\s+", " ", clone.get_text(" ")).strip() if clone else "")
        # Colunas: faltas | código | nome | campus | curso | total | situação | histórico
        onchange = inp.get("onchange", "")
        m_adm = re.search(r"atualizaTotalFaltasAndSituacao\(\s*this\s*,\s*(\d+)\s*\)", onchange)
        total_el = soup.find("input", {"name": f"inputTotalFaltas_{ra}"})
        lanc_el = soup.find("input", {"name": f"inputFaltasLancadasNoEncontro_{ra}"})
        students.append({
            "ra":              ra,
            "name":            tds_txt[2] if len(tds_txt) > 2 else "",
            "campus":          tds_txt[3] if len(tds_txt) > 3 else "",
            "curso":           tds_txt[4] if len(tds_txt) > 4 else "",
            "absences":          int(inp.get("value") or 0),
            "total_absences":    int(total_el.get("value") or 0) if total_el else None,
            "saved_meeting_absences": int(lanc_el.get("value") or 0) if lanc_el else None,
            "status":        tds_txt[6] if len(tds_txt) > 6 else "",
            "admin_code":         m_adm.group(1) if m_adm else None,
        })

    h2 = soup.find("h2")
    return {
        "published":     False,
        "discipline":    re.sub(r"\s+", " ", h2.get_text()).strip() if h2 else "",
        "meeting_id":          meeting_id,
        "start_date":  _val("dataula"),
        "end_date":    _val("dataulafinal"),
        "lesson_count":     _val("qtdaulas"),
        "content":      _val("conteudo"),
        "notes":   _val("obs"),
        "students":        students,
        "message":      None,
    }


def get_meeting_attendance(session: Session, meeting_id: str) -> dict:
    """Lê conteúdo e lançamento de faltas de um encontro.

    Args:
        aula: ID do encontro (campo ``aula`` de ``list_meetings``).

    Returns:
        dict com disciplina, datas, conteúdo, observações e lista de alunos
        ``[{ra, nome, faltas, total_faltas, situacao, ...}]``.

        Se o diário estiver publicado, ``publicado=True`` e ``alunos=[]``.
    """
    resp = session.get(
        f"{BASE_URL}/portal/modules/prof/diarioClassePresencas.jspa",
        params={"aula": meeting_id},
    )
    data = _parse_attendance_html(resp.text)
    data["status_code"] = resp.status_code
    return data


@deprecated_params(aula="meeting_id", faltas="absences", conteudo="content", observacoes="notes", data_inicial="start_date", data_final="end_date", qtd_aulas="lesson_count")
def save_meeting_attendance(
    session: Session,
    meeting_id: str,
    absences: dict[str, int] | None = None,
    *,
    content: str | None = None,
    notes: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    lesson_count: str | int | None = None,
    dry_run: bool = True,
) -> dict:
    """Salva conteúdo e/ou faltas de um encontro.

    O portal grava o formulário inteiro: valores omitidos são reenviados
    como estão hoje na tela.

    Args:
        aula:          ID do encontro.
        faltas:        ``{RA: n_faltas}`` neste encontro (0 = presente).
                       RAs omitidos mantêm o valor atual.
        conteudo:      texto do conteúdo ministrado (até 4000 chars).
        observacoes:   observações do encontro.
        data_inicial / data_final: ``dd/mm/yyyy``.
        qtd_aulas:     quantidade de aulas do encontro (limite de faltas).
        dry_run:       se True, monta o payload e não envia.

    Returns:
        dict com {sucesso, status_code, publicado, alterados, dry_run, ...}
    """
    current = get_meeting_attendance(session, meeting_id)
    if current.get("published"):
        return {
            "success": False,
            "published": True,
            "message": current.get("message"),
            "alterados": [],
        }
    if not current.get("students"):
        return {
            "success": False,
            "published": False,
            "message": "No students were found on the attendance list.",
            "alterados": [],
        }

    absences = {str(k): int(v) for k, v in (absences or {}).items()}
    idx = {a["ra"]: a for a in current["students"]}
    unknown = sorted(set(absences) - set(idx))
    changed = []
    for ra, n in absences.items():
        if ra in idx and idx[ra]["absences"] != n:
            changed.append({"ra": ra, "name": idx[ra]["name"], "before": idx[ra]["absences"], "after": n})

    # Recarrega HTML para hidden fields e valores base
    resp_get = session.get(
        f"{BASE_URL}/portal/modules/prof/diarioClassePresencas.jspa",
        params={"aula": meeting_id},
    )
    soup = _soup(resp_get.text)
    form = soup.find("form", id="frmPres") or soup.find("form")
    if not form:
        return {"success": False, "message": "Attendance form was not found.", "alterados": changed}

    data: dict[str, str] = {}
    for el in form.find_all(["input", "textarea", "select"]):
        name = el.get("name")
        if not name or el.get("type") == "submit":
            continue
        if el.name == "textarea":
            data[name] = el.get_text()
        elif el.name == "select":
            opt = el.find("option", selected=True)
            data[name] = opt.get("value", "") if opt else ""
        elif el.get("type") == "checkbox":
            if el.has_attr("checked"):
                data[name] = el.get("value", "on")
        else:
            data[name] = el.get("value", "") or ""

    data["aula"] = str(meeting_id)
    data["action"] = "salvarPresencas"
    data["submit"] = "Salvar"

    if content is not None:
        data["conteudo"] = content
    if notes is not None:
        data["obs"] = notes
    if start_date is not None:
        data["dataula"] = start_date
    if end_date is not None:
        data["dataulafinal"] = end_date
    if lesson_count is not None:
        data["qtdaulas"] = str(lesson_count)

    lesson_limit = int(data.get("qtdaulas") or current.get("lesson_count") or 0)
    for ra, n in absences.items():
        if ra not in idx:
            continue
        if n < 0:
            raise ValueError(f"Negative absences for RA {ra}.")
        if lesson_limit and n > lesson_limit:
            raise ValueError(
                f"Absences ({n}) exceed lesson_count ({lesson_limit}) for RA {ra}."
            )
        data[f"presencas_{ra}"] = str(n)

    if dry_run:
        return {
            "success": True,
            "dry_run": True,
            "published": False,
            "alterados": changed,
            "unknown": unknown,
            "payload_fields": len(data),
        }

    resp = session.post(
        f"{BASE_URL}/portal/modules/prof/diarioClassePresencas.jspa",
        data=data,
    )
    pos = _parse_attendance_html(resp.text)
    return {
        "success": resp.status_code == 200 and not pos.get("published"),
        "status_code": resp.status_code,
        "dry_run": False,
        "published": bool(pos.get("published")),
        "alterados": changed,
        "unknown": unknown,
        "students": pos.get("students", []),
        "message": pos.get("message"),
    }


@deprecated_params(aula="meeting_id", faltosos="absentees", presentes="present", zerar_demais="clear_others")
def post_absences(
    session: Session,
    meeting_id: str,
    absentees: dict[str, int] | list[str] | None = None,
    *,
    present: list[str] | None = None,
    clear_others: bool = False,
    dry_run: bool = True,
    **kwargs,
) -> dict:
    """Atalho amigável para lançar faltas em um encontro.

    Args:
        aula:         ID do encontro.
        faltosos:     ``{RA: n_faltas}`` ou lista de RAs (1 falta cada).
        presentes:    RAs marcados com 0 falta.
        zerar_demais: se True, quem não estiver em ``faltosos`` recebe 0.
        dry_run:      não envia; só simula.
        **kwargs:     repassados a ``save_meeting_attendance``
                      (conteudo, observacoes, datas, ...).

    Examples:
        # Só marca faltosos; demais ficam como estão
        post_absences(s, aula, {"412507": 2, "414049": 1})

        # Todo mundo presente, exceto esses
        post_absences(s, aula, faltosos=["412507"], zerar_demais=True)
    """
    mapping: dict[str, int] = {}
    if isinstance(absentees, dict):
        mapping.update({str(k): int(v) for k, v in absentees.items()})
    elif isinstance(absentees, list):
        mapping.update({str(ra): 1 for ra in absentees})

    if present:
        for ra in present:
            mapping[str(ra)] = 0

    if clear_others:
        current = get_meeting_attendance(session, meeting_id)
        if current.get("published"):
            return {
                "success": False,
                "published": True,
                "message": current.get("message"),
                "alterados": [],
            }
        for a in current.get("students", []):
            mapping.setdefault(a["ra"], 0)

    return save_meeting_attendance(
        session, meeting_id, absences=mapping or None, dry_run=dry_run, **kwargs
    )


# ── Plano de Ensino ───────────────────────────────────────────────────────────

def list_teaching_plans(session: Session, year_period: str | None = None) -> list[dict]:
    """Lista planos de ensino do professor no período.

    Args:
        ano_periodo: ex. ``"2026/2"``. None = período atual do portal.

    Returns:
        list[dict]: [{dof, codigo, nome, fase, turma, situacao, observacao}]
    """
    data = {"submit": "Consultar"}
    if year_period:
        data["selAnoPeriodo"] = year_period
    resp = _post(session, "teaching_plan", data)
    soup = _soup(resp.text)
    result = []
    for tr in soup.find_all("tr"):
        link = tr.find("a", href=re.compile(r"editPlanoEnsino\.jspa\?dof=(\d+)"))
        if not link:
            continue
        m = re.search(r"dof=(\d+)", link.get("href", ""))
        if not m:
            continue
        cells = [re.sub(r"\s+", " ", td.get_text()).strip() for td in tr.find_all("td")]
        component = cells[0] if cells else ""
        parts = component.split(" - ", 1)
        result.append({
            "dof":         m.group(1),
            "code":      parts[0].strip(),
            "name":        parts[1].strip() if len(parts) > 1 else component,
            "phase":        cells[1] if len(cells) > 1 else "",
            "class_group":       cells[2] if len(cells) > 2 else "",
            "status":    cells[7] if len(cells) > 7 else "",
            "note":  cells[8] if len(cells) > 8 else "",
        })
    return result


def _plan_field(soup, name: str) -> str:
    el = soup.find(attrs={"name": name}) or soup.find(id=name)
    if not el:
        return ""
    if el.name == "textarea":
        return el.get_text()
    return el.get("value", "") or ""


def _parse_schedule_date(day: str) -> dict:
    """Extrai datas/horários de strings do cronograma do plano."""
    day = (day or "").strip()
    out = {
        "day_raw": day,
        "start_date": None,
        "end_date": None,
        "start_time": None,
        "end_time": None,
        "self_study": False,
    }
    if not day or day == "-":
        return out
    if re.search(r"autoestudo", day, re.I):
        out["self_study"] = True
        return out
    # 05/10/2026 - 13/12/2026  |  14/10/2026 19:00 - 21:00  |  28/07/2026 19:00 - 20:30
    m_range = re.match(
        r"^(\d{2}/\d{2}/\d{4})\s*-\s*(\d{2}/\d{2}/\d{4})$", day
    )
    if m_range:
        out["start_date"], out["end_date"] = m_range.group(1), m_range.group(2)
        return out
    m_hora = re.match(
        r"^(\d{2}/\d{2}/\d{4})\s+(\d{2}:\d{2})\s*-\s*(\d{2}:\d{2})$", day
    )
    if m_hora:
        out["start_date"] = m_hora.group(1)
        out["end_date"] = m_hora.group(1)
        out["start_time"] = m_hora.group(2)
        out["end_time"] = m_hora.group(3)
        return out
    m_data = re.match(r"^(\d{2}/\d{2}/\d{4})", day)
    if m_data:
        out["start_date"] = m_data.group(1)
        out["end_date"] = m_data.group(1)
    return out


def list_plan_schedule(session: Session, dof: str) -> list[dict]:
    """Lista o cronograma (encontros) do plano de ensino.

    Fonte: ``editPlanoEnsinoCronograma.jspa?action=getCronograma`` (somente leitura).

    Returns:
        list[dict]: [{ordem, dia, dia_semana, tipo, conteudo, atividade,
                      data_inicio, data_fim, hora_inicio, hora_fim, autoestudo}]
    """
    resp = session.post(
        f"{BASE_URL}/portal/modules/prof/editPlanoEnsinoCronograma.jspa",
        data={"action": "getCronograma", "dof": dof},
    )
    soup = _soup(resp.text)
    items = []
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 6:
            continue
        ordem_txt = re.sub(r"\s+", " ", tds[0].get_text()).strip()
        m_ord = re.search(r"\d+", ordem_txt)
        if not m_ord:
            continue
        # conteúdo pode ter <br/>
        content = tds[4].get_text("\n", strip=True)
        activity = tds[5].get_text("\n", strip=True)
        day = re.sub(r"\s+", " ", tds[1].get_text()).strip()
        item = {
            "order":      int(m_ord.group(0)),
            "day":        day,
            "weekday": re.sub(r"\s+", " ", tds[2].get_text()).strip(),
            "kind":       re.sub(r"\s+", " ", tds[3].get_text()).strip(),
            "content":   content,
            "atividade":  activity,
        }
        item.update(_parse_schedule_date(day))
        items.append(item)
    return items


def list_plan_units(session: Session, dof: str) -> list[dict]:
    """Lista unidades de ensino do plano.

    Returns:
        list[dict]: [{ordem, nome, descricao}]
    """
    resp = session.post(
        f"{BASE_URL}/portal/modules/prof/planoEnsinoUnidadeEnsinoList.jspa",
        data={"action": "getUnidadesDeEnsino", "dof": dof},
    )
    soup = _soup(resp.text)
    items = []
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 3:
            continue
        order = re.sub(r"\s+", " ", tds[0].get_text()).strip()
        if not order.isdigit():
            continue
        items.append({
            "order":     int(order),
            "name":      re.sub(r"\s+", " ", tds[1].get_text()).strip(),
            "description": tds[2].get_text("\n", strip=True),
        })
    return items


def list_plan_bibliographies(session: Session, dof: str) -> list[dict]:
    """Lista bibliografias (básica/complementar) do plano.

    Returns:
        list[dict]: [{referencia, tipo}]
          - tipo: ``"Básica"`` ou ``"Complementar"``
    """
    resp = session.post(
        f"{BASE_URL}/portal/modules/prof/editPlanoEnsinoBibliografia.jspa",
        data={"action": "getBibliografias", "dof": dof},
    )
    soup = _soup(resp.text)
    items = []
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        reference = re.sub(r"\s+", " ", tds[0].get_text()).strip()
        kind = re.sub(r"\s+", " ", tds[1].get_text()).strip()
        if not reference or reference.lower().startswith("referência"):
            continue
        if kind.lower() not in ("básica", "basica", "complementar"):
            # evita linhas de metadados
            if "básic" not in kind.lower() and "complement" not in kind.lower():
                continue
        items.append({"reference": reference, "kind": kind})
    return items


def list_plan_assessments(session: Session, dof: str) -> list[dict]:
    """Lista avaliações cadastradas no plano de ensino (A1/A2 etc.).

    Returns:
        list[dict]: [{tipo, nome, peso, descritivo, data_inicial, data_final}]
    """
    resp = session.post(
        f"{BASE_URL}/portal/modules/prof/editPlanoEnsinoAvaliacao.jspa",
        data={"action": "getAvaliacoes", "dof": dof},
    )
    soup = _soup(resp.text)
    items = []
    for tr in soup.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 4:
            continue
        kind = re.sub(r"\s+", " ", tds[0].get_text()).strip()
        if not kind or kind.lower().startswith("kind"):
            continue
        items.append({
            "kind":          kind,
            "name":          re.sub(r"\s+", " ", tds[1].get_text()).strip(),
            "weight":          re.sub(r"\s+", " ", tds[2].get_text()).strip(),
            "details":    tds[3].get_text("\n", strip=True),
            "start_date":  re.sub(r"\s+", " ", tds[4].get_text()).strip() if len(tds) > 4 else "",
            "end_date":    re.sub(r"\s+", " ", tds[5].get_text()).strip() if len(tds) > 5 else "",
        })
    return items


def get_teaching_plan(session: Session, dof: str) -> dict:
    """Lê o plano de ensino completo de uma oferta (somente leitura).

    Inclui textos principais, unidades, cronograma, bibliografias e avaliações.

    Args:
        dof: código DOF da disciplina ofertada.

    Returns:
        dict com chaves:
          dof, disciplina, objetivo_geral, justificativa, metodologia,
          avaliacao, unidades_texto, unidades, cronograma, bibliografias,
          avaliacoes
    """
    resp = session.get(
        f"{BASE_URL}/portal/modules/prof/editPlanoEnsino.jspa",
        params={"dof": dof},
    )
    soup = _soup(resp.text)
    h2 = soup.find("h2")
    discipline = re.sub(r"\s+", " ", h2.get_text()).strip() if h2 else ""
    # fallback: metadados na página
    if not discipline:
        for tr in soup.find_all("tr"):
            tds = tr.find_all("td")
            if len(tds) >= 2 and "componente" in tds[0].get_text().lower():
                discipline = re.sub(r"\s+", " ", tds[1].get_text()).strip()
                break

    return {
        "dof":             str(dof),
        "discipline":      discipline,
        "general_objective":  _plan_field(soup, "objetivoGeral"),
        "rationale":   _plan_field(soup, "justificativa"),
        "methodology":     _plan_field(soup, "metodologiaPEA"),
        "assessment":       _plan_field(soup, "avaliacaoPEA"),
        "units_text":  _plan_field(soup, "unidadesEnsinoPEA"),
        "units":        list_plan_units(session, dof),
        "schedule":      list_plan_schedule(session, dof),
        "bibliographies":   list_plan_bibliographies(session, dof),
        "assessments":      list_plan_assessments(session, dof),
    }


@deprecated_params(incluir_atividades="include_activities")
def analyze_plan_trail(session: Session, dof: str, *, include_activities: bool = False) -> dict:
    """Compara (somente leitura) o plano de ensino com a trilha atual no Moodle.

    Não cria nem altera seções/atividades. Usa o plano como fonte e a estrutura
    do curso Moodle como espelho atual.

    Args:
        dof: código DOF.
        incluir_atividades: se True, lista atividades de cada seção Moodle
            (mais lento).

    Returns:
        dict com ``plano``, ``trilha`` (estrutura Moodle) e ``resumo``
        (contagens e padrões detectados).
    """
    from . import moodle as moodle_mod

    plan_doc = get_teaching_plan(session, dof)
    ms, course_id = moodle_mod.open_course(session, dof)
    trail = moodle_mod.get_course_structure(
        ms, course_id, include_activities=include_activities
    )

    datas_plano = sorted({
        c["start_date"] for c in plan_doc["schedule"]
        if c.get("start_date")
    })
    datas_trilha = sorted({
        s.get("data") for s in trail["sections"] if s.get("data")
    })

    return {
        "dof": dof,
        "plan": plan_doc,
        "trail": trail,
        "summary": {
            "n_plan_units": len(plan_doc["units"]),
            "n_plan_schedule": len(plan_doc["schedule"]),
            "n_bibliographies": len(plan_doc["bibliographies"]),
            "n_plan_assessments": len(plan_doc["assessments"]),
            "n_moodle_sections": trail["n_sections"],
            "trail_pattern": trail["pattern"],
            "plan_dates": datas_plano,
            "trail_dates": datas_trilha,
            "dates_only_in_plan": sorted(set(datas_plano) - set(datas_trilha)),
            "dates_only_in_trail": sorted(set(datas_trilha) - set(datas_plano)),
        },
    }


def _detect_plan_pattern(
    plan_doc: dict,
    *,
    pattern: str | None = None,
    trail: dict | None = None,
) -> str:
    """Resolve o template da trilha: ead_semanas | presencial_aulas."""
    if pattern in ("ead_weeks", "in_person_lessons"):
        return pattern
    if trail and trail.get("pattern") in ("ead_weeks", "in_person_lessons"):
        return trail["pattern"]
    disc = (plan_doc.get("discipline") or "").upper()
    if "EAD" in disc:
        return "ead_weeks"
    # Heurística: muitos encontros datados → presencial
    datados = [
        c for c in plan_doc.get("schedule", [])
        if c.get("start_date") and not c.get("self_study")
        and c.get("start_date") == c.get("end_date")
    ]
    if len(datados) >= 3:
        return "in_person_lessons"
    return "ead_weeks"


def _infer_weeks_per_unit(trail: dict | None, n_unidades: int) -> tuple[list[int], list[list[str]]] | tuple[None, None]:
    """Infere semanas por unidade e nomes das seções já existentes.

    Returns:
        (contagens, nomes_por_unidade) ou (None, None).
    """
    if not trail or n_unidades <= 0:
        return None, None
    sections = trail.get("sections") or []
    grupos: list[list[str]] = []
    current: list[str] = []
    contando = False
    for s in sections:
        role = s.get("role")
        if role == "unit":
            if contando:
                grupos.append(current)
            contando = True
            current = []
        elif role == "week" and contando:
            current.append(s.get("name") or "")
        elif role in ("assessment", "support", "forum") and contando:
            grupos.append(current)
            contando = False
            current = []
    if contando:
        grupos.append(current)
    if len(grupos) == n_unidades and all(len(g) > 0 for g in grupos):
        return [len(g) for g in grupos], grupos
    n_sem = sum(1 for s in sections if s.get("role") == "week")
    if n_sem > 0 and n_unidades > 0:
        base, resto = divmod(n_sem, n_unidades)
        if base > 0:
            contagens = [base + (1 if i < resto else 0) for i in range(n_unidades)]
            return contagens, None
    return None, None


def _existing_lesson_format(trail: dict | None) -> str:
    """Retorna 'numerada' se o curso usa 'Aula N - data', senão 'simples'."""
    if not trail:
        return "plain"
    for s in trail.get("sections") or []:
        if re.search(r"(?i)^aula\s+\d+\s*-", s.get("name") or ""):
            return "numbered"
    return "plain"


def _guess_activity_type(text: str) -> str | None:
    """Sugere tipo Moodle a partir do texto do plano. None = sem sugestão clara."""
    t = (text or "").lower()
    if not t.strip():
        return None
    if re.search(r"\b(prova|question[aá]rio|quiz|objetiva)\b", t):
        return "quiz"
    if re.search(r"\b(f[oó]rum|discuss[aã]o)\b", t):
        return "hsuforum"
    if re.search(r"\b(webconfer[eê]ncia|webconf|url|link|http)\b", t):
        return "url"
    if re.search(r"\b(pasta|materiais?|material de apoio)\b", t):
        return "folder"
    if re.search(r"\b(tarefa|atividade avaliativa|trabalho|mvp|entrega)\b", t):
        return "assign"
    return None


@deprecated_params(plano="plan_doc", padrao="pattern", semanas_por_unidade="weeks_per_unit", trilha="trail")
def plan_sections_from_plan(
    plan_doc: dict,
    *,
    pattern: str | None = None,
    weeks_per_unit: list[int] | None = None,
    trail: dict | None = None,
) -> list[dict]:
    """Monta a lista desejada de seções Moodle a partir do plano (sem HTTP).

    Args:
        plano: retorno de ``get_teaching_plan``.
        padrao: ``ead_semanas`` | ``presencial_aulas`` | None (auto).
        semanas_por_unidade: obrigatório no EAD se a trilha atual não permitir
            inferir (ex. ``[2, 3]`` = 2 semanas na U1 e 3 na U2).
        trilha: estrutura atual (``obter_estrutura_curso``) para inferir formato.

    Returns:
        list[dict]: [{nome, papel, data, unidade_ordem, semana_rotulo,
                      fonte, conteudo, atividade, ordem_cronograma}]
    """
    pattern = _detect_plan_pattern(plan_doc, pattern=pattern, trail=trail)
    sections: list[dict] = []

    def add(name, role, **extra):
        item = {
            "name": name,
            "role": role,
            "data": extra.get("data"),
            "unit_order": extra.get("unit_order"),
            "week_label": extra.get("week_label"),
            "source": extra.get("source", "template"),
            "content": extra.get("content"),
            "atividade": extra.get("activity"),
            "schedule_order": extra.get("schedule_order"),
        }
        sections.append(item)

    add("Apresentação", "presentation")

    if pattern == "in_person_lessons":
        add("Plano de Ensino", "plan")
        add("Material Didático", "material")
        fmt = _existing_lesson_format(trail)
        aula_n = 0
        for c in plan_doc.get("schedule") or []:
            if c.get("self_study"):
                continue
            data = c.get("start_date")
            # só encontros de um dia (não intervalos longos de autoestudo)
            if not data or c.get("start_date") != c.get("end_date"):
                # intervalo multiperíodo → seção não presencial opcional
                if data and c.get("end_date") and c.get("start_date") != c.get("end_date"):
                    kind = (c.get("kind") or "").lower()
                    if "não presencial" in kind or "nao presencial" in kind:
                        continue  # conteúdo embutido nas aulas; não gera seção
                continue
            aula_n += 1
            if fmt == "numbered":
                name = f"Aula {aula_n} - {data}"
            else:
                name = f"Aula - {data}"
            add(
                name, "lesson",
                data=data,
                fonte="cronograma",
                content=c.get("content"),
                activity=c.get("activity"),
                ordem_cronograma=c.get("order"),
            )
        # Avaliações
        tem_a2 = any(
            (a.get("kind") or "").upper() == "A2" or "exame" in (a.get("name") or "").lower()
            for a in (plan_doc.get("assessments") or [])
        )
        if tem_a2 or any("exame" in (c.get("content") or "").lower() for c in plan_doc.get("schedule") or []):
            add("Exame Final | A2", "assessment", fonte="avaliacoes")
        else:
            add("Avaliações", "assessment", fonte="avaliacoes")

    else:  # ead_semanas
        unidades = plan_doc.get("units") or []
        n_u = len(unidades)
        nomes_inferidos = None
        semanas = weeks_per_unit
        if semanas is None:
            semanas, nomes_inferidos = _infer_weeks_per_unit(trail, n_u)
        if n_u == 0:
            raise ValueError(
                "EAD plan has no units; the trail cannot be built."
            )
        if not semanas or len(semanas) != n_u:
            raise ValueError(
                "For EAD pass weeks_per_unit (for example [2, 3]) or use a Moodle "
                "course that already has Week sections under each Unit so the counts can be inferred."
            )
        # Preferir nomes de unidade já existentes na trilha
        unidades_exist = [
            s.get("name") for s in (trail or {}).get("sections") or []
            if s.get("role") == "unit"
        ]
        crono = [
            c for c in (plan_doc.get("schedule") or [])
            if not c.get("self_study")
        ]
        meetings = [
            c for c in crono
            if "presencial" in (c.get("kind") or "").lower()
            and c.get("start_date") == c.get("end_date")
        ]
        semana_global = 1
        for i, u in enumerate(unidades):
            ordem_u = u.get("order", i + 1)
            nome_u = (u.get("name") or f"Unidade {ordem_u}").strip()
            if i < len(unidades_exist) and unidades_exist[i]:
                nome_secao_u = unidades_exist[i]
            else:
                nome_secao_u = f"UNIDADE {ordem_u} | {nome_u.upper()}"
            add(
                nome_secao_u,
                "unit",
                unidade_ordem=ordem_u,
                fonte="unidades",
                content=u.get("description"),
            )
            n_sem = semanas[i]
            labels = None
            if nomes_inferidos and i < len(nomes_inferidos):
                labels = nomes_inferidos[i]
            for j in range(n_sem):
                if labels and j < len(labels) and labels[j]:
                    rotulo = labels[j]
                else:
                    rotulo = f"Semana {semana_global}"
                c_ref = meetings[min(i, len(meetings) - 1)] if meetings else (crono[0] if crono else None)
                add(
                    rotulo, "week",
                    unidade_ordem=ordem_u,
                    semana_rotulo=rotulo,
                    fonte="semanas_por_unidade",
                    content=(c_ref or {}).get("content"),
                    activity=(c_ref or {}).get("activity"),
                    ordem_cronograma=(c_ref or {}).get("order"),
                    data=(c_ref or {}).get("start_date") if j == 0 and c_ref and c_ref.get("start_date") == c_ref.get("end_date") else None,
                )
                semana_global += 1

        add("Exame Final | A2", "assessment", fonte="avaliacoes")
        add("APOIO PEDAGÓGICO", "support", fonte="template")
        add("Tira-dúvidas", "forum", fonte="template")
        add("Tutoriais", "support", fonte="template")

    return sections


@deprecated_params(plano="plan_doc", secoes_planejadas="planned_sections", padrao="pattern")
def plan_activities_from_plan(
    plan_doc: dict,
    planned_sections: list[dict],
    *,
    pattern: str | None = None,
) -> list[dict]:
    """Sugere atividades Moodle a partir do plano e das seções planejadas.

    Não inclui LTI. Tipos: assign, quiz, hsuforum, folder, url.

    Returns:
        list[dict]: [{secao_nome, tipo, nome, intro, fonte, ordem_cronograma}]
    """
    pattern = pattern or _detect_plan_pattern(plan_doc)
    atividades: list[dict] = []

    # Fórum de apresentação
    for s in planned_sections:
        if s["role"] == "presentation":
            atividades.append({
                "section_name": s["name"],
                "kind": "hsuforum",
                "name": "Fórum de apresentação",
                "intro": "Apresente-se à turma.",
                "source": "template",
                "schedule_order": None,
            })
            break

    # Material didático: pasta
    for s in planned_sections:
        if s["role"] == "material":
            atividades.append({
                "section_name": s["name"],
                "kind": "folder",
                "name": "Material Didático",
                "intro": "Arquivos de apoio da disciplina.",
                "source": "template",
                "schedule_order": None,
            })
            break

    # Por seção de aula/semana: heurística no texto
    for s in planned_sections:
        if s["role"] not in ("lesson", "week"):
            continue
        text = " ".join(filter(None, [s.get("activity"), s.get("content")]))
        kind = _guess_activity_type(text)
        if not kind:
            # padrão suave: pasta de material da aula
            kind = "folder"
            name = f"Material — {s['name']}"
        else:
            if kind == "quiz":
                name = f"Questionário — {s['name']}"
            elif kind == "assign":
                name = f"Atividade — {s['name']}"
            elif kind == "hsuforum":
                name = f"Fórum — {s['name']}"
            elif kind == "url":
                name = f"Webconferência — {s['name']}"
            else:
                name = f"Material — {s['name']}"
        atividades.append({
            "section_name": s["name"],
            "kind": kind,
            "name": name[:200],
            "intro": (s.get("content") or "")[:2000],
            "source": "cronograma" if s.get("schedule_order") else "heuristica",
            "schedule_order": s.get("schedule_order"),
        })

    # Avaliações do plano → assign/quiz
    for a in plan_doc.get("assessments") or []:
        secao_aval = next((s for s in planned_sections if s["role"] == "assessment"), None)
        if not secao_aval:
            continue
        desc = (a.get("details") or "") + " " + (a.get("name") or "")
        kind = _guess_activity_type(desc) or "assign"
        if kind == "url":
            kind = "assign"
        atividades.append({
            "section_name": secao_aval["name"],
            "kind": kind,
            "name": a.get("name") or a.get("kind") or "Avaliação",
            "intro": a.get("details") or "",
            "source": "avaliacoes",
            "schedule_order": None,
        })

    # Fórum tira-dúvidas
    for s in planned_sections:
        if s["role"] == "forum" or "tira" in s["name"].lower():
            atividades.append({
                "section_name": s["name"],
                "kind": "hsuforum",
                "name": "Tira-dúvidas",
                "intro": "Canal para dúvidas da disciplina.",
                "source": "template",
                "schedule_order": None,
            })
            break

    return atividades


def _match_planned_section(wanted: dict, existing: list[dict]) -> dict | None:
    """Encontra seção Moodle correspondente à planejada."""
    nome_d = (wanted.get("name") or "").strip().lower()
    data_d = wanted.get("data")
    for s in existing:
        if data_d and s.get("data") == data_d and wanted.get("role") == "lesson":
            return s
        nome_e = (s.get("name") or "").strip().lower()
        if nome_e == nome_d:
            return s
        # match parcial para unidade/semana
        if wanted.get("role") in ("unit", "week", "assessment", "presentation", "plan", "material", "support", "forum"):
            if nome_d and (nome_d in nome_e or nome_e in nome_d):
                return s
    return None


@deprecated_params(incluir_atividades="include_activities", padrao="pattern", semanas_por_unidade="weeks_per_unit")
def plan_trail_sync(
    session: Session,
    dof: str,
    *,
    include_activities: bool = False,
    pattern: str | None = None,
    weeks_per_unit: list[int] | None = None,
) -> dict:
    """Calcula o diff plano × Moodle sem alterar nada.

    Returns:
        dict com padrao, secoes_planejadas, secoes_criar, secoes_atualizar,
        secoes_ignorar, atividades_planejadas, atividades_criar, atividades_ignorar,
        plano, trilha.
    """
    from . import moodle as moodle_mod

    plan_doc = get_teaching_plan(session, dof)
    ms, course_id = moodle_mod.open_course(session, dof)
    trail = moodle_mod.get_course_structure(
        ms, course_id, include_activities=include_activities
    )

    resolved_pattern = _detect_plan_pattern(plan_doc, pattern=pattern, trail=trail)
    planned_sections = plan_sections_from_plan(
        plan_doc,
        pattern=resolved_pattern,
        weeks_per_unit=weeks_per_unit,
        trail=trail,
    )

    existing = trail.get("sections") or []
    to_create, to_update, to_skip = [], [], []
    for wanted in planned_sections:
        match = _match_planned_section(wanted, existing)
        if not match:
            to_create.append({**wanted, "action": "create"})
        elif (match.get("name") or "").strip() != (wanted.get("name") or "").strip():
            to_update.append({
                **wanted,
                "action": "update",
                "section_id": match.get("section_id"),
                "current_name": match.get("name"),
            })
            to_skip.append({  # já existe; rename é opcional no sync
                **wanted,
                "action": "exists",
                "section_id": match.get("section_id"),
                "current_name": match.get("name"),
            })
        else:
            to_skip.append({
                **wanted,
                "action": "skip",
                "section_id": match.get("section_id"),
                "current_name": match.get("name"),
            })

    atividades_planejadas = plan_activities_from_plan(
        plan_doc, planned_sections, pattern=resolved_pattern
    ) if include_activities else []

    # index atividades existentes por seção
    ativ_por_secao: dict[str, list] = {}
    for s in existing:
        ativ_por_secao[s.get("name", "")] = s.get("activities") or []

    ativ_criar, ativ_ignorar = [], []
    for a in atividades_planejadas:
        # resolve seção destino (nome planejado ou match)
        secao_match = _match_planned_section(
            {"name": a["section_name"], "role": "other", "data": None},
            existing,
        )
        existentes_ativ = []
        if secao_match:
            existentes_ativ = secao_match.get("activities") or ativ_por_secao.get(secao_match.get("name", ""), [])
        nome_l = (a.get("name") or "").lower()
        found = None
        for ea in existentes_ativ:
            if nome_l and nome_l in (ea.get("name") or "").lower():
                found = ea
                break
            if a.get("kind") and ea.get("activity_type") == a["kind"] and nome_l[:20] in (ea.get("name") or "").lower():
                found = ea
                break
        if found:
            ativ_ignorar.append({**a, "action": "skip", "activity_id": found.get("activity_id")})
        else:
            ativ_criar.append({
                **a,
                "action": "create",
                "section_id": secao_match.get("section_id") if secao_match else None,
                "section_num": None,  # preenchido no sync
            })

    return {
        "dof": str(dof),
        "course_id": course_id,
        "pattern": resolved_pattern,
        "plan": plan_doc,
        "trail": trail,
        "planned_sections": planned_sections,
        "sections_to_create": to_create,
        "sections_to_update": to_update,
        "sections_to_skip": [x for x in to_skip if x.get("action") == "skip"],
        "planned_activities": atividades_planejadas,
        "activities_to_create": ativ_criar,
        "activities_to_skip": ativ_ignorar,
    }


@deprecated_params(criar_secoes="create_sections", criar_atividades="create_activities", atualizar_nomes="update_names", padrao="pattern", semanas_por_unidade="weeks_per_unit")
def sync_trail_from_plan(
    session: Session,
    dof: str,
    *,
    create_sections: bool = True,
    create_activities: bool = False,
    update_names: bool = False,
    pattern: str | None = None,
    weeks_per_unit: list[int] | None = None,
    dry_run: bool = True,
) -> dict:
    """Sincroniza a trilha Moodle com o plano (nunca apaga conteúdo).

    Por padrão só simula (``dry_run=True``). Atividades só são criadas se
    ``criar_atividades=True``.
    """
    from . import moodle as moodle_mod

    plano_sync = plan_trail_sync(
        session,
        dof,
        include_activities=create_activities,
        pattern=pattern,
        weeks_per_unit=weeks_per_unit,
    )
    course_id = plano_sync["course_id"]
    details: list[dict] = []
    created_sections, updated_sections, created_activities = [], [], []

    if dry_run:
        if create_sections:
            for s in plano_sync["sections_to_create"]:
                details.append({"kind": "section", "action": "create", "dry_run": True, **s})
                created_sections.append(s)
            if update_names:
                for s in plano_sync["sections_to_update"]:
                    details.append({"kind": "section", "action": "update", "dry_run": True, **s})
                    updated_sections.append(s)
        if create_activities:
            for a in plano_sync["activities_to_create"]:
                details.append({"kind": "activity", "action": "create", "dry_run": True, **a})
                created_activities.append(a)
        return {
            "success": True,
            "dry_run": True,
            "pattern": plano_sync["pattern"],
            "course_id": course_id,
            "created": created_sections,
            "updated": updated_sections,
            "activities_created": created_activities,
            "skipped": {
                "sections": plano_sync["sections_to_skip"],
                "activities": plano_sync["activities_to_skip"],
            },
            "details": details,
            "errors": [],
        }

    # Escrita real
    errors: list[str] = []
    ms, _ = moodle_mod.open_course(session, dof)

    if create_sections:
        for s in plano_sync["sections_to_create"]:
            try:
                r = moodle_mod.create_section(ms, course_id, s["name"], dry_run=False)
                details.append({"kind": "section", **r, "planned": s})
                if r.get("success"):
                    created_sections.append(r)
                else:
                    errors.append(r.get("message") or f"Failed to create section {s['name']}")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"create_section({s['name']}): {exc}")
        if update_names:
            for s in plano_sync["sections_to_update"]:
                try:
                    r = moodle_mod.update_section(
                        ms, s["section_id"], name=s["name"], dry_run=False
                    )
                    details.append({"kind": "section", **r, "planned": s})
                    if r.get("success"):
                        updated_sections.append(r)
                    else:
                        errors.append(r.get("message") or f"Failed to update {s['name']}")
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"update_section({s.get('section_id')}): {exc}")

    if create_activities:
        # Relê estrutura para mapear section_num
        trail = moodle_mod.get_course_structure(ms, course_id, include_activities=True)
        nome_para_num = {
            s["name"]: idx for idx, s in enumerate(trail["sections"])
        }
        # também por match parcial
        for a in plano_sync["activities_to_create"]:
            section_num = None
            sid = a.get("section_id")
            for idx, s in enumerate(trail["sections"]):
                if sid and s.get("section_id") == sid:
                    section_num = idx
                    break
                if (a["section_name"] or "").lower() in (s.get("name") or "").lower():
                    section_num = idx
                    break
            if section_num is None:
                section_num = nome_para_num.get(a["section_name"])
            if section_num is None:
                errors.append(f"Destination section was not found for activity {a['name']}")
                continue
            try:
                r = moodle_mod.create_activity(
                    ms,
                    course_id,
                    section_num,
                    a["kind"],
                    a["name"],
                    intro=a.get("intro"),
                    dry_run=False,
                )
                details.append({"kind": "activity", **r, "planned": a})
                if r.get("success"):
                    created_activities.append(r)
                else:
                    errors.append(r.get("message") or f"Failed to create {a['name']}")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"create_activity({a['name']}): {exc}")

    return {
        "success": len(errors) == 0,
        "dry_run": False,
        "pattern": plano_sync["pattern"],
        "course_id": course_id,
        "created": created_sections,
        "updated": updated_sections,
        "activities_created": created_activities,
        "skipped": {
            "sections": plano_sync["sections_to_skip"],
            "activities": plano_sync["activities_to_skip"],
        },
        "details": details,
        "errors": errors,
    }


# ── Avaliações e Notas ────────────────────────────────────────────────────────

def list_grades_summary(session: Session, year_period: str | None = None) -> list[dict]:
    """Retorna tabela de notas consolidada por disciplina.

    Returns:
        list[dict] com aluno, notas e situação.
    """
    params = {"selAnoPeriodo": year_period} if year_period else None
    resp = _get(session, "grade_query", params)
    return _table(_soup(resp.text))


def list_attendance_report(session: Session, year_period: str | None = None) -> list[dict]:
    """Retorna lista de presença A1 (estudantes aptos).

    Returns:
        list[dict] com nome, RA e dados do estudante.
    """
    params = {"selAnoPeriodo": year_period} if year_period else None
    resp = _get(session, "attendance_a1", params)
    return _table(_soup(resp.text))


def list_a2_students(session: Session, year_period: str | None = None) -> list[dict]:
    """Retorna lista de estudantes em recuperação (A2).

    Returns:
        list[dict] com nome, RA e nota A1.
    """
    params = {"selAnoPeriodo": year_period} if year_period else None
    resp = _get(session, "list_a2_students", params)
    return _table(_soup(resp.text))


# ── Mensagens ─────────────────────────────────────────────────────────────────

def _as_list(valor: str | list[str] | None) -> list[str]:
    if valor is None:
        return []
    if isinstance(valor, list):
        return [str(v) for v in valor]
    return [str(valor)]


def _resolve_dofs(session: Session, disciplines: str | list[str] | None) -> list[str]:
    """Aceita DOF numérico (7+ dígitos), código ou nome da disciplina."""
    items = _as_list(disciplines)
    if not items:
        raise ValueError("Provide at least one discipline (DOF, code, or name).")

    # DOFs conhecidos das telas de mensagem / aula online
    dofs_validos: set[str] = set()
    try:
        dofs_validos.update(t["dof"] for t in list_message_classes(session) if t.get("dof"))
    except Exception:
        pass
    try:
        dofs_validos.update(d["dof"] for d in list_disciplines(session) if d.get("dof"))
    except Exception:
        pass

    dofs: list[str] = []
    for item in items:
        if item.isdigit() and (item in dofs_validos or len(item) >= 7):
            dofs.append(item)
            continue
        disc = find_discipline(session, item)
        if not disc:
            raise NotFound(f"Discipline '{item}' was not found.")
        dofs.append(disc["dof"])

    seen: set[str] = set()
    out: list[str] = []
    for d in dofs:
        if d not in seen:
            seen.add(d)
            out.append(d)
    return out


def list_message_classes(session: Session, year_period: str | None = None) -> list[dict]:
    """Lista turmas disponíveis para mensagem direta / push.

    Returns:
        list[dict] com dof, componente, fase, turma, estudantes.
    """
    params = {"selAnoPeriodo": year_period} if year_period else None
    resp = _get(session, "message_students", params)
    soup = _soup(resp.text)
    rows = _table(soup)
    dofs_por_ordem = [
        cb.get("value")
        for cb in soup.select("input[name='discturma[]']")
        if cb.get("value")
    ]
    result = []
    for i, row in enumerate(rows):
        dof = dofs_por_ordem[i] if i < len(dofs_por_ordem) else ""
        result.append({
            "dof":        dof,
            "component": row.get("Componente curricular", ""),
            "phase":       row.get("Fase", ""),
            "class_group":      row.get("Turma", ""),
            "student_count": row.get("Estudantes", ""),
            "pcd":        row.get("Pessoas com Deficiência (PcD)", ""),
        })
    return result


@deprecated_params(disciplinas="disciplines", ano_periodo="year_period")
def list_students_for_message(
    session: Session,
    disciplines: str | list[str],
    year_period: str | None = None,
) -> list[dict]:
    """Lista alunos (RA, nome, e-mail) das turmas selecionadas.

    Args:
        disciplinas: DOF, nome/código da disciplina, ou lista.
        ano_periodo: opcional (ex. '2026/1') — aplicado na tela inicial.

    Returns:
        list[dict]: [{ra, nome, email, dof}, ...]
    """
    if year_period:
        _get(session, "message_students", {"selAnoPeriodo": year_period})

    dofs = _resolve_dofs(session, disciplines)
    resp = session.post(
        f"{BASE_URL}{MODULES['message_select']}",
        data={"origem": "D", "discturma[]": dofs},
        allow_redirects=True,
    )
    soup = _soup(resp.text)
    students: list[dict] = []
    seen: set[str] = set()
    for cb in soup.select("input[name='pessoas[]']"):
        ra = (cb.get("value") or "").strip()
        if not ra or ra in seen:
            continue
        seen.add(ra)
        tr = cb.find_parent("tr")
        text = tr.get_text(" ", strip=True) if tr else ""
        # formato: "453563 - Nome Completo email@x.com"
        m = re.match(r"^(\d+)\s*-\s*(.+?)\s+(\S+@\S+)\s*$", text)
        if m:
            name, email = m.group(2).strip(), m.group(3).strip()
        else:
            parts = text.split()
            email = next((p for p in parts if "@" in p), "")
            name = text
            if email:
                name = text.replace(email, "").strip(" -")
            name = re.sub(rf"^{ra}\s*-\s*", "", name).strip()
        # dof do onclick sendmailAddOferta(DOF)
        dof = ""
        onclick = cb.get("onclick") or ""
        m_dof = re.search(r"sendmailAddOferta\((\d+)\)", onclick)
        if m_dof:
            dof = m_dof.group(1)
        students.append({"ra": ra, "name": name, "email": email, "dof": dof or (dofs[0] if len(dofs) == 1 else "")})
    return students


@deprecated_params(disciplinas="disciplines", termo="query")
def find_message_students(
    session: Session,
    disciplines: str | list[str],
    query: str,
) -> list[dict]:
    """Filtra alunos da turma por RA, nome ou e-mail (case-insensitive)."""
    query = query.strip().lower()
    return [
        a for a in list_students_for_message(session, disciplines)
        if query in a["ra"].lower()
        or query in a["name"].lower()
        or query in a.get("email", "").lower()
    ]


def _default_sender(html: str) -> str:
    soup = _soup(html)
    sel = soup.find("select", {"name": "remetente"})
    if not sel:
        return ""
    selected = sel.find("option", selected=True) or sel.find("option")
    return selected.get("value", "") if selected else ""


def _send_composed_message(
    session: Session,
    html_compose: str,
    subject: str,
    message: str,
    sender: str | None = None,
) -> dict:
    """Conclui o envio a partir da tela sendmail3 (sessão já com destinatários)."""
    sender = sender or _default_sender(html_compose)
    if not sender:
        raise RuntimeError("Could not read the sender on the compose screen.")
    if not subject or not message or len(message.strip()) <= 5:
        raise ValueError("Subject and message (more than 5 characters) are required.")

    m = re.search(r"Adicionados\s+(\d+)\s+e-mails", html_compose, re.I)
    n_dest = int(m.group(1)) if m else 0

    resp = session.post(
        f"{BASE_URL}{MODULES['message_compose']}",
        data={
            "action":    "enviar",
            "origem":    "S",
            "remetente": sender,
            "assunto":   subject,
            "mensagem":  message,
            "adicionais": "",
        },
        allow_redirects=True,
    )
    text = _soup(resp.text).get_text(" ", strip=True)
    ok = resp.status_code == 200 and not re.search(r"erro|falha|obrigat", text, re.I)
    # sucesso típico: volta para lista ou mensagem de confirmação
    if "sendmail.jspa" in resp.url or "enviad" in text.lower() or "sucesso" in text.lower():
        ok = True
    return {
        "success":       ok,
        "status_code":   resp.status_code,
        "recipients": n_dest,
        "url":           resp.url,
        "message":      text[:300],
    }


@deprecated_params(disciplinas="disciplines", assunto="subject", mensagem="message", remetente="sender")
def send_message_to_classes(
    session: Session,
    disciplines: str | list[str],
    subject: str,
    message: str,
    sender: str | None = None,
) -> dict:
    """Envia mensagem do portal para todos os alunos das turmas (DOF/nome)."""
    dofs = _resolve_dofs(session, disciplines)
    resp = session.post(
        f"{BASE_URL}{MODULES['message_compose']}",
        data={"origem": "D", "discturma[]": dofs},
        allow_redirects=True,
    )
    return _send_composed_message(session, resp.text, subject, message, sender)


@deprecated_params(alunos="students", assunto="subject", mensagem="message", disciplinas="disciplines", remetente="sender")
def send_message_to_students(
    session: Session,
    students: str | list[str],
    subject: str,
    message: str,
    disciplines: str | list[str] | None = None,
    sender: str | None = None,
) -> dict:
    """Envia mensagem acadêmica do portal para alunos específicos (por RA).

    Args:
        alunos:       RA ou lista de RAs.
        assunto:      assunto da mensagem.
        mensagem:     corpo (HTML simples ou texto).
        disciplinas:  DOF/nome das turmas onde buscar os RAs.
                      Se omitido, tenta em todas as turmas do período.
        remetente:    valor completo do select (opcional).

    Returns:
        dict com {sucesso, destinatarios, status_code, ...}
    """
    registration_ids = set(_as_list(students))
    if not registration_ids:
        raise ValueError("Provide at least one student id (RA).")

    if disciplines is None:
        class_groups = list_message_classes(session)
        dofs = [t["dof"] for t in class_groups if t.get("dof")]
    else:
        dofs = _resolve_dofs(session, disciplines)

    # 1) abre lista de alunos das turmas
    resp2 = session.post(
        f"{BASE_URL}{MODULES['message_select']}",
        data={"origem": "D", "discturma[]": dofs},
        allow_redirects=True,
    )
    soup2 = _soup(resp2.text)
    selected: list[str] = []
    offerings: list[str] = []
    for cb in soup2.select("input[name='pessoas[]']"):
        ra = (cb.get("value") or "").strip()
        if ra not in registration_ids:
            continue
        selected.append(ra)
        m_dof = re.search(r"sendmailAddOferta\((\d+)\)", cb.get("onclick") or "")
        if m_dof:
            offerings.append(m_dof.group(1))

    if not selected:
        raise ValueError(
            f"None of the RAs {sorted(registration_ids)} were found in the given classes."
        )

    ofertas_str = "".join(f"{o};" for o in dict.fromkeys(offerings))
    resp3 = session.post(
        f"{BASE_URL}{MODULES['message_compose']}",
        data={
            "origem":    "A",
            "pessoas[]": selected,
            "ofertas":   ofertas_str,
        },
        allow_redirects=True,
    )
    return _send_composed_message(session, resp3.text, subject, message, sender)


@deprecated_params(mensagem="message", disciplinas="disciplines", titulo="title", tipo="kind")
def send_on_notification(
    session: Session,
    message: str,
    disciplines: str | list[str],
    title: str = "",
    kind: str = "INFORMACAO",
) -> dict:
    """Envia notificação push via app Unoesc ON.

    Args:
        mensagem:    texto da notificação.
        disciplinas: DOF ou nome/código (ou lista).
        titulo:      título curto (opcional).
        tipo:        INFORMACAO | ALERTA | ERRO | SUCESSO.

    Returns:
        dict com {sucesso, mensagem, status_code, ...}
    """
    dofs = _resolve_dofs(session, disciplines)
    # Carrega metadados do formulário (remetente, email, etc.)
    resp = _get(session, "on_notification")
    soup = _soup(resp.text)

    def _val(name: str, default: str = "") -> str:
        el = soup.find("input", {"name": name})
        return el.get("value", default) if el else default

    payload = {
        "origem":         _val("origem", "PROFESSOR"),
        "remetente":      _val("remetente"),
        "remetenteEmail": _val("remetenteEmail"),
        "titulo":         title or message[:60],
        "mensagem":       message,
        "tipo":           kind,
        "campus":         _val("campus"),
        "curso":          _val("curso"),
        "cursoNivel":     _val("cursoNivel"),
        "perfil":         _val("perfil", "ESTUDANTE"),
        "filtro":         _val("filtro", "1"),
        "ofertas":        dofs,
    }
    r = session.post(
        f"{BASE_URL}{MODULES['on_notification']}?action=sendNotification",
        json=payload,
        headers={"Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest"},
        allow_redirects=True,
    )
    msg = ""
    try:
        body = r.json()
        msg = body.get("message") or str(body)
    except Exception:
        msg = r.text[:300]
    return {
        "success":     r.status_code == 200,
        "status_code": r.status_code,
        "message":    msg,
        "ofertas":     dofs,
    }


@deprecated_params(disciplinas="disciplines", mensagem="message", assunto="subject", alunos="students", canais="channels", titulo_push="push_title", tipo_push="push_kind")
def notify_students(
    session: Session,
    disciplines: str | list[str],
    message: str,
    subject: str | None = None,
    students: str | list[str] | None = None,
    channels: tuple[str, ...] = ("portal", "push"),
    push_title: str = "",
    push_kind: str = "INFORMACAO",
) -> dict:
    """Envia aviso por mensagem do portal e/ou push Unoesc ON.

    Args:
        disciplinas: DOF ou nome da disciplina (ou lista).
        mensagem:    texto do aviso.
        assunto:     assunto da mensagem do portal (obrigatório se canal portal).
        alunos:      se informado, mensagem do portal vai só para esses RAs.
                     Push ON continua por disciplina (limitação do portal).
        canais:      subset de ('portal', 'push').

    Returns:
        dict com resultados por canal.
    """
    result: dict = {"portal": None, "push": None}
    if "portal" in channels:
        if not subject:
            raise ValueError("Provide 'subject' for the portal channel.")
        if students:
            result["portal"] = send_message_to_students(
                session, students=students, subject=subject, message=message,
                disciplines=disciplines,
            )
        else:
            result["portal"] = send_message_to_classes(
                session, disciplines=disciplines, subject=subject, message=message,
            )
    if "push" in channels:
        result["push"] = send_on_notification(
            session, message=message, disciplines=disciplines,
            title=push_title or (subject or ""),
            kind=push_kind,
        )
    return result


# ── Ocorrências ───────────────────────────────────────────────────────────────

def list_occurrences(session: Session, year_period: str | None = None) -> list[dict]:
    """Lista ocorrências/observações lançadas sobre estudantes.

    Returns:
        list[dict] com aluno, data e descrição.
    """
    params = {"selAnoPeriodo": year_period} if year_period else None
    resp = _get(session, "occurrences", params)
    return _table(_soup(resp.text))


# ── Relatórios ────────────────────────────────────────────────────────────────

def report_profiles(session: Session, year_period: str | None = None) -> list[dict]:
    """Retorna relatório de perfil dos estudantes."""
    params = {"selAnoPeriodo": year_period} if year_period else None
    resp = _get(session, "report_profiles", params)
    return _table(_soup(resp.text))


def report_phones(session: Session, year_period: str | None = None) -> list[dict]:
    """Retorna lista de telefones dos estudantes."""
    params = {"selAnoPeriodo": year_period} if year_period else None
    resp = _get(session, "report_phones", params)
    return _table(_soup(resp.text))


def report_signatures(session: Session, year_period: str | None = None) -> list[dict]:
    """Retorna relatório de assinaturas de presença."""
    params = {"selAnoPeriodo": year_period} if year_period else None
    resp = _get(session, "report_signatures", params)
    return _table(_soup(resp.text))


# ── Notas — Importação do diário ─────────────────────────────────────────────

def list_diary_assessments(session: Session, dof: str) -> list[dict]:
    """Lista as avaliações disponíveis no diário de classe de uma disciplina.

    Cada avaliação pode receber notas via import_diary_grades().

    Args:
        dof: código DOF da disciplina (campo 'dof' de list_disciplines).

    Returns:
        list[dict]: [{nome, cod_tipo_nota, avaliacao, nota}, ...]
          - nome:          ex. 'A1/01', 'A1/02', 'A1/03'
          - cod_tipo_nota: código interno do tipo de nota
          - avaliacao:     sequência da avaliação
          - nota:          sequência da nota dentro da avaliação
    """
    resp = session.post(
        f"{BASE_URL}{MODULES['diary_grades']}",
        data={"action": "getNotas", "dof": dof},
    )
    pattern = re.compile(
        r"openImportacaoNotasMoodlerooms\(\s*['\"]?(\d+)['\"]?\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*['\"]([^'\"]+)['\"]"
    )
    seen = set()
    assessments = []
    for m in pattern.finditer(resp.text):
        _, cod_tipo_nota, seq_aval, seq_nota, name = m.groups()
        key = (cod_tipo_nota, seq_aval, seq_nota)
        if key not in seen:
            seen.add(key)
            assessments.append({
                "name":          name,
                "grade_type_code": cod_tipo_nota,
                "assessment":     seq_aval,
                "nota":          seq_nota,
            })
    return assessments


@deprecated_params(avaliacao="assessment", nome_avaliacao="assessment_name")
def import_diary_grades(
    session: Session,
    dof: str,
    csv_path: str,
    assessment: str | int | None = None,
    assessment_name: str | None = None,
) -> dict:
    """Importa notas de um CSV no formato do Portal para o diário de classe.

    O CSV deve ter o formato:
        Usuário,Atividade,Avaliação,Tipo de atividade
        NOME ALUNO,ATIVIDADE AVALIATIVA 3,10.00,Tarefa

    Use grades.exportar_notas_para_portal() para gerar o CSV a partir do Moodle.

    ATENÇÃO: A importação substitui quaisquer notas já lançadas.
    Estudantes ausentes do CSV recebem nota 0 automaticamente.

    Args:
        dof:            código DOF da disciplina.
        csv_path:       caminho do arquivo CSV.
        avaliacao:      sequência da avaliação a importar (ex. 1, 2, 3).
                        None = usa a primeira avaliação disponível.
        nome_avaliacao: filtra por nome (ex. 'A1/03'). Alternativa a avaliacao.

    Returns:
        dict com {sucesso: bool, status_code: int, mensagem: str, avaliacao: dict}
    """
    assessments = list_diary_assessments(session, dof)
    if not assessments:
        raise RuntimeError(f"No assessment was found in the diary for dof={dof}.")

    if assessment_name:
        assessment_row = next((a for a in assessments if assessment_name.lower() in a["name"].lower()), None)
        if not assessment_row:
            names = [a["name"] for a in assessments]
            raise ValueError(f"Assessment '{assessment_name}' was not found. Available: {names}")
    elif assessment is not None:
        assessment_row = next((a for a in assessments if a["assessment"] == str(assessment)), None)
        if not assessment_row:
            raise ValueError(f"Assessment sequence={assessment} was not found in {[a['assessment'] for a in assessments]}")
    else:
        assessment_row = assessments[0]

    with open(csv_path, "rb") as f:
        content = f.read()

    file_name = os.path.basename(csv_path)
    # Parâmetros duplicados como query string E no corpo multipart — servidores
    # Java antigos (JSP/Servlet sem configuração multipart) ignoram parâmetros
    # de formulário quando a requisição é multipart, mas leem a query string.
    qs_params = {
        "action":        "executeImportacao",
        "codDof":        dof,
        "codTipoNota":   assessment_row["cod_tipo_nota"],
        "avaliacao":     assessment_row["avaliacao"],
        "nota":          assessment_row["nota"],
        "nomeAvaliacao": assessment_row["nome"],
    }
    resp = session.post(
        f"{BASE_URL}{MODULES['diary_file']}",
        params=qs_params,
        data=qs_params,
        files={"file": (file_name, content, "text/csv")},
        allow_redirects=True,
    )

    soup = _soup(resp.text)
    msg_elem = (
        soup.find(class_=re.compile(r"success|erro|alert|mensagem|info", re.I))
        or soup.find("h2")
        or soup.find("p")
    )
    message = msg_elem.get_text(strip=True) if msg_elem else resp.text[:300]

    return {
        "success":    resp.status_code in (200, 302),
        "status_code": resp.status_code,
        "message":   message,
        "assessment":  assessment_row,
    }


# ── Diário — lançamento direto de notas ──────────────────────────────────────

def extract_diary_student_map(session: Session, dof: str) -> list[dict]:
    """Retorna lista de alunos do diário com seus identificadores internos.

    Consulta a tabela de notas do diário e extrai os dados de cada aluno
    a partir dos IDs dos spans e do conteúdo das células de cabeçalho.

    Args:
        dof: código DOF da disciplina.

    Returns:
        list[dict]: [{ra, nome, cod_adm, notas_atuais}]
          - ra:           matrícula do aluno (ex. '445509')
          - nome:         nome completo em maiúsculas (ex. 'VINICIOS ANDREI MENSEN')
          - cod_adm:      ID interno do vínculo aluno-disciplina (ex. '10128571')
          - notas_atuais: dict com médias e status extraídos dos spans
    """
    resp = session.post(
        f"{BASE_URL}{MODULES['diary_grades']}",
        data={"action": "getNotas", "dof": dof},
    )
    html = resp.text
    soup = _soup(html)

    # Coleta cod_adm únicos a partir dos spans de média/faltas/status
    # Formato: <span id="<codAdm>-<codTipoNota>"> ou <span id="<codAdm>-faltas">
    cod_adms_ordem = []
    cod_adms_vistos = set()
    for span in soup.find_all("span", id=re.compile(r"^\d+-")):
        sid = span.get("id", "")
        parts = sid.split("-", 1)
        cod_adm = parts[0]
        if cod_adm and cod_adm not in cod_adms_vistos:
            cod_adms_vistos.add(cod_adm)
            cod_adms_ordem.append(cod_adm)

    # Extrai notas atuais por cod_adm
    notas_por_adm: dict[str, dict] = {ca: {} for ca in cod_adms_ordem}
    for span in soup.find_all("span", id=re.compile(r"^\d+-")):
        sid = span.get("id", "")
        parts = sid.split("-", 1)
        if len(parts) == 2 and parts[0] in notas_por_adm:
            notas_por_adm[parts[0]][parts[1]] = span.get_text(strip=True)

    # Extrai RA + nome das células <th> que seguem o padrão RA(5-7 dígitos)+NOME
    ra_nome_list: list[tuple[str, str]] = []
    for th in soup.find_all("th"):
        text = th.get_text(strip=True)
        m = re.match(r"^(\d{5,7})(.+)$", text)
        if m:
            ra_nome_list.append((m.group(1), m.group(2).strip()))

    # Monta a lista final combinando a ordem de cod_adm com ra/nome
    students = []
    for i, cod_adm in enumerate(cod_adms_ordem):
        if i < len(ra_nome_list):
            ra, name = ra_nome_list[i]
        else:
            ra, name = "", ""
        students.append({
            "ra":           ra,
            "name":         name,
            "admin_code":      cod_adm,
            "current_grades": notas_por_adm.get(cod_adm, {}),
        })
    return students


@deprecated_params(notas="grades", avaliacao="assessment")
def post_diary_grades(
    session: Session,
    dof: str,
    grades: dict,
    assessment: str | int = 3,
    cod_tipo_nota: str = "24",
    nota_seq: str = "1",
) -> dict:
    """Lança notas diretamente no diário via saveNota (uma por vez).

    Estratégia:
    1. Busca HTML da tabela de notas (action=getNotas)
    2. Extrai (cod_adm, ra, nome) de cada aluno pelos span IDs e células <th>
    3. Mapeia RA/nome → valor da nota a lançar
    4. Tenta descobrir o cn (codNotaEditada) para cada aluno:
       a. Busca inputs com id numérico no HTML
       b. Tenta cod_adm diretamente
       c. Tenta cod_adm + "-" + cod_tipo_nota + "-" + avaliacao + "-" + nota_seq
    5. Chama saveNota para cada aluno

    Args:
        dof:           código DOF da disciplina.
        notas:         {RA_ou_nome: valor_nota} — RA em string ou nome completo.
        avaliacao:     sequência da avaliação (ex. 3 para A1/03).
        cod_tipo_nota: código do tipo de nota (padrão '24').
        nota_seq:      sequência da nota dentro da avaliação (padrão '1').

    Returns:
        dict com {total, sucesso, falha, nao_encontrados, resultados}
          - resultados: list[dict] com {ra, nome, cn, nota, sucesso, resposta}
    """
    assessment = str(assessment)

    # 1. Busca e parseia a tabela de notas
    resp = session.post(
        f"{BASE_URL}{MODULES['diary_grades']}",
        data={"action": "getNotas", "dof": dof},
    )
    html = resp.text
    soup = _soup(html)

    # 2. Extrai alunos (cod_adm + ra + nome)
    students = extract_diary_student_map(session, dof)

    # Constrói índices de busca normalizados
    def _norm(s: str) -> str:
        return re.sub(r"\s+", " ", s).strip().upper()

    idx_ra:   dict[str, dict] = {a["ra"]: a for a in students if a["ra"]}
    idx_nome: dict[str, dict] = {_norm(a["name"]): a for a in students if a["name"]}
    idx_adm:  dict[str, dict] = {a["admin_code"]: a for a in students}

    # 3. Descobre inputs numéricos no HTML para mapear cod_adm → cn
    #    O HTML do portal tem inputs <input id="<cn>" ...> dentro de cada linha
    cn_por_adm: dict[str, str] = {}
    for inp in soup.find_all("input", id=re.compile(r"^\d+")):
        inp_id = inp.get("id", "")
        # Tenta associar o input ao cod_adm da linha procurando no pai
        parent_html = str(inp.parent) if inp.parent else ""
        for cod_adm in idx_adm:
            if cod_adm in parent_html and cod_adm not in cn_por_adm:
                cn_por_adm[cod_adm] = inp_id
                break

    def _cn_para(student: dict) -> str:
        """Determina o melhor candidato de cn para um aluno."""
        cod_adm = student["admin_code"]
        # a) Input encontrado no HTML
        if cod_adm in cn_por_adm:
            return cn_por_adm[cod_adm]
        # b) cod_adm diretamente
        return cod_adm

    def _cn_alternativas(student: dict) -> list[str]:
        """Lista de cn a tentar em ordem de preferência."""
        cod_adm = student["admin_code"]
        candidatos = []
        if cod_adm in cn_por_adm:
            candidatos.append(cn_por_adm[cod_adm])
        candidatos.append(cod_adm)
        candidatos.append(f"{cod_adm}-{cod_tipo_nota}-{assessment}-{nota_seq}")
        # deduplica mantendo ordem
        seen: set[str] = set()
        result = []
        for c in candidatos:
            if c not in seen:
                seen.add(c)
                result.append(c)
        return result

    # 4. Para cada aluno em notas, tenta saveNota
    resultados = []
    n_success = 0
    not_found = []

    for original_key, grade_value in grades.items():
        key = _norm(str(original_key))

        # Tenta encontrar o aluno: primeiro por RA, depois por nome
        student = idx_ra.get(key) or idx_nome.get(key)
        if student is None:
            # Busca parcial por nome
            student = next(
                (a for nome_idx, a in idx_nome.items() if key in nome_idx or nome_idx in key),
                None,
            )

        if student is None:
            not_found.append(str(original_key))
            resultados.append({
                "key":   str(original_key),
                "ra":      None,
                "name":    None,
                "cn":      None,
                "nota":    grade_value,
                "success": False,
                "response": "Student was not found in the diary",
            })
            continue

        # Normaliza o valor da nota (portal usa vírgula como separador decimal)
        try:
            vn = f"{float(str(grade_value).replace(',', '.')):.1f}".replace(".", ",")
        except (ValueError, TypeError):
            vn = str(grade_value)

        # Tenta cada cn candidato
        grade_ok = False
        cn_usado = None
        response_text = ""

        for cn in _cn_alternativas(student):
            r = session.post(
                f"{BASE_URL}{MODULES['diary_grades']}",
                data={"action": "saveNota", "cn": cn, "vn": vn},
                allow_redirects=True,
            )
            response_text = r.text.strip()

            # Considera sucesso se a resposta contém um número (média atualizada)
            # ou é "ok" ou similar
            if re.search(r"^\d+([.,]\d+)?$", response_text) or response_text.lower() in ("ok", "true", "1", "sucesso"):
                grade_ok = True
                cn_usado = cn
                break
            # Se a resposta contiver "erro" ou "error" em qualquer forma, continua tentando
            # caso contrário, mantém o último cn tentado como referência
            cn_usado = cn

        if grade_ok:
            n_success += 1

        resultados.append({
            "key":   str(original_key),
            "ra":      student["ra"],
            "name":    student["name"],
            "admin_code": student["admin_code"],
            "cn":      cn_usado,
            "nota":    vn,
            "success": grade_ok,
            "response": response_text,
        })

    n_total = len(grades)
    return {
        "total":           n_total,
        "success":         n_success,
        "failed":           n_total - n_success - len(not_found),
        "not_found": not_found,
        "results":      resultados,
    }


# ── Horários ──────────────────────────────────────────────────────────────────

def list_timetable(session: Session, year_period: str | None = None) -> list[dict]:
    """Retorna quadro de horários do professor.

    Returns:
        list[dict] com dia, horário e disciplina.
    """
    params = {"selAnoPeriodo": year_period, "tipRel": "pessoa"}
    resp = _get(session, "list_timetable", params)
    return _table(_soup(resp.text))
