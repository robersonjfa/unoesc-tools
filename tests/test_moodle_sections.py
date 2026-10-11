"""Testes de unoesc/moodle.py (seções) usando uma sessão falsa — sem rede, sem credencial.

Cobre o bug real encontrado em produção: create_section(dry_run=False) marcava
success=False mesmo tendo criado a seção, porque comparava list_sections()
"antes/depois" com o modo de edição do curso ligado — e em modo de edição o
Moodle troca o <a> de cada seção por itens de menu ("Ver", "Link permanente"),
sem o nome, quebrando a regex de list_sections(). A correção desliga o modo de
edição antes de comparar. test_create_section_detects_new_section_with_editing_bug
é o teste de regressão: com o código antigo (editing só desligado no final) ele
falharia.
"""
from urllib.parse import parse_qs, urlsplit

from unoesc.moodle import create_section, list_sections, update_section

BASE = "https://on.unoesc.edu.br"


class FakeResponse:
    def __init__(self, text="", status_code=200, url=""):
        self.text = text
        self.status_code = status_code
        self.url = url


class FakeMoodleSession:
    """Simula o suficiente do Moodle ON pra testar seções sem rede real.

    secoes: lista ordenada de {"section_id": str, "nome": str}.
    """

    def __init__(self, secoes):
        self.secoes = [dict(s) for s in secoes]  # cópia profunda — testes não compartilham dict
        self.editing = False
        self.sesskey = "testsesskey123"
        self.calls: list[tuple[str, str, dict]] = []
        self._proximo_id = 900000

    # -- HTML simulado -------------------------------------------------------

    def _html_view(self):
        itens = []
        for i, s in enumerate(self.secoes):
            url = f"{BASE}/course/section.php?id={s['section_id']}"
            if self.editing:
                # Em modo de edição o nome não fica num <a> simples — some,
                # e aparecem itens de menu no lugar (comportamento real do Moodle).
                link = (
                    f'<a href="{url}" class="dropdown-item view menu-action" '
                    f'role="menuitem" tabindex="-1" title="Ver">Ver</a>'
                    f'<a href="{url}" class="dropdown-item menu-action" '
                    f'role="menuitem" tabindex="-1" title="Link permanente">Link permanente</a>'
                )
            else:
                link = f'<a href="{url}">{s["nome"]}</a>'
            itens.append(f'<li id="section-{i}">{link}</li>')
        sesskey_field = f'<input type="hidden" name="sesskey" value="{self.sesskey}">'
        return "<html><body>" + sesskey_field + "<ul>" + "".join(itens) + "</ul></body></html>"

    def _html_editsection(self, section_id):
        sec = next(s for s in self.secoes if s["section_id"] == section_id)
        return (
            '<html><body><form method="post" action="/course/editsection.php">'
            f'<input type="hidden" name="id" value="{section_id}">'
            f'<input type="hidden" name="sesskey" value="{self.sesskey}">'
            f'<input type="text" name="name" value="{sec["nome"]}">'
            '<select name="visible">'
            '<option value="1" selected>Mostrar</option>'
            '<option value="0">Ocultar</option>'
            "</select>"
            '<input type="submit" name="submitbutton" value="Salvar alterações">'
            "</form></body></html>"
        )

    # -- API no formato requests.Session --------------------------------------

    def get(self, url, params=None, allow_redirects=True, **kwargs):
        base, query = self._dividir(url, params)
        self.calls.append(("GET", base, query))
        if base.endswith("/course/view.php"):
            if "edit" in query:
                self.editing = query["edit"] == "on"
            return FakeResponse(self._html_view(), url=url)
        if base.endswith("/course/changenumsections.php"):
            insert_at = int(query["insertsection"])
            novo_id = str(self._proximo_id)
            self._proximo_id += 1
            self.secoes.insert(insert_at, {"section_id": novo_id, "nome": "Nova seção"})
            return FakeResponse("", url=url)
        if base.endswith("/course/editsection.php"):
            return FakeResponse(self._html_editsection(query["id"]), url=url)
        raise AssertionError(f"GET não mapeado no fake: {base}")

    def post(self, url, data=None, allow_redirects=True, **kwargs):
        base, _ = self._dividir(url, None)
        data = dict(data or {})
        self.calls.append(("POST", base, data))
        if base.endswith("/course/editsection.php"):
            sid = data.get("id")
            for s in self.secoes:
                if s["section_id"] == sid:
                    s["nome"] = data.get("name", s["nome"])
            return FakeResponse("", status_code=200, url=url)
        raise AssertionError(f"POST não mapeado no fake: {base}")

    @staticmethod
    def _dividir(url, params):
        partes = urlsplit(url)
        base = f"{partes.scheme}://{partes.netloc}{partes.path}"
        query = {k: v[0] for k, v in parse_qs(partes.query).items()}
        if params:
            query.update({k: str(v) for k, v in params.items()})
        return base, query


SECOES_INICIAIS = [
    {"section_id": "100", "nome": "Apresentação"},
    {"section_id": "101", "nome": "Aula - 01/10/2026"},
    {"section_id": "102", "nome": "Aula - 08/10/2026"},
]


def test_list_sections_le_nomes_reais_com_edicao_desligada():
    s = FakeMoodleSession(SECOES_INICIAIS)
    secoes = list_sections(s, "9999")
    assert [sec["nome"] for sec in secoes] == ["Apresentação", "Aula - 01/10/2026", "Aula - 08/10/2026"]
    assert [sec["section_id"] for sec in secoes] == ["100", "101", "102"]


def test_list_sections_nao_encontra_nomes_com_edicao_ligada():
    """Documenta a limitação real do Moodle: com o modo de edição ligado, o
    <a> de cada seção não traz mais o nome (vira menu "Ver"/"Link permanente").
    Por isso create_section() precisa desligar o modo de edição antes de
    comparar antes/depois — ver test_create_section_detecta_secao_nova_* abaixo.
    """
    s = FakeMoodleSession(SECOES_INICIAIS)
    s.editing = True
    secoes = list_sections(s, "9999")
    assert secoes == []


def test_create_section_dry_run_nao_escreve_nada():
    s = FakeMoodleSession(SECOES_INICIAIS)
    resultado = create_section(s, "9999", "Aula - 22/10/2026", position=2, dry_run=True)

    assert resultado["success"] is True
    assert resultado["dry_run"] is True
    assert resultado["section_id"] is None
    assert resultado["position"] == 2
    # nenhuma chamada de mutação (changenumsections/editsection) foi feita
    bases_chamadas = {base for _, base, _ in s.calls}
    assert f"{BASE}/course/changenumsections.php" not in bases_chamadas
    assert f"{BASE}/course/editsection.php" not in bases_chamadas
    # e a seção não foi de fato criada
    assert len(s.secoes) == len(SECOES_INICIAIS)


def test_create_section_detecta_secao_nova_mesmo_com_bug_do_modo_de_edicao():
    """Teste de regressão do bug real: antes da correção, create_section(dry_run=False)
    chamava list_sections() pra comparar "antes/depois" enquanto o modo de edição
    ainda estava ligado, e o Moodle não mostra o nome das seções nesse modo — a
    seção nova nunca era encontrada, mesmo tendo sido criada (success=False falso).
    """
    s = FakeMoodleSession(SECOES_INICIAIS)

    resultado = create_section(s, "9999", "Aula - 22/10/2026", position=2, dry_run=False)

    assert resultado["success"] is True, resultado
    assert resultado["dry_run"] is False
    assert resultado["section_id"] is not None
    assert resultado["position"] == 2

    # a seção realmente existe, na posição certa, com o nome certo
    secoes_finais = list_sections(s, "9999")
    assert secoes_finais[2]["nome"] == "Aula - 22/10/2026"
    assert secoes_finais[2]["section_id"] == resultado["section_id"]
    assert len(secoes_finais) == len(SECOES_INICIAIS) + 1

    # o modo de edição não ficou ligado no curso depois de terminar
    assert s.editing is False


def test_create_section_ao_final_na_posicao_padrao():
    s = FakeMoodleSession(SECOES_INICIAIS)
    resultado = create_section(s, "9999", "Avaliação final", dry_run=False)
    assert resultado["success"] is True
    assert resultado["position"] == len(SECOES_INICIAIS)
    secoes_finais = list_sections(s, "9999")
    assert secoes_finais[-1]["nome"] == "Avaliação final"


def test_update_section_renomeia_com_a_sessao_correta():
    s = FakeMoodleSession(SECOES_INICIAIS)
    resultado = update_section(s, "101", nome="Aula - 05/10/2026", dry_run=False)
    assert resultado["success"] is True
    nome_atual = next(sec["nome"] for sec in s.secoes if sec["section_id"] == "101")
    assert nome_atual == "Aula - 05/10/2026"


def test_update_section_dry_run_nao_altera_nada():
    s = FakeMoodleSession(SECOES_INICIAIS)
    resultado = update_section(s, "101", nome="Nome que não deveria ser salvo", dry_run=True)
    assert resultado["success"] is True
    assert resultado["dry_run"] is True
    nome_atual = next(sec["nome"] for sec in s.secoes if sec["section_id"] == "101")
    assert nome_atual == "Aula - 01/10/2026"
    bases_chamadas = {base for metodo, base, _ in s.calls if metodo == "POST"}
    assert f"{BASE}/course/editsection.php" not in bases_chamadas
