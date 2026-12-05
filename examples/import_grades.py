"""
Example: import Moodle grades into the UNOESC portal diary.

Flow:
  1. Open a session on the portal and Moodle.
  2. Export the activity grades as the portal CSV.
  3. Try the CSV import (multipart endpoint).
  4. If the CSV fails (old Java multipart), post each grade with saveNota.

Adjust the settings below for your discipline.
"""
import unoesc

# ── Configuração ──────────────────────────────────────────────────────────────

DOF            = "1410552"   # código DOF da discipline
ITEM_ID_MOODLE = "5917"      # item_id da atividade no Moodle (list_grade_items)
NOME_ATIVIDADE = "ATIVIDADE AVALIATIVA 3"
AVALIACAO_SEQ  = 3           # sequência da avaliação no portal (1=A1/01, 2=A1/02, 3=A1/03)
COD_TIPO_NOTA  = "24"        # codTipoNota (visto nos spans do HTML do diário)

# ── Início ────────────────────────────────────────────────────────────────────

session = unoesc.open_session()
session, course_id = unoesc.open_course(session, DOF)

print(f"Curso Moodle: {course_id}")

# 1. Ver avaliações disponíveis no diário
print("\n── Avaliações no diário ──")
assessments = unoesc.list_diary_assessments(session, DOF)
for av in assessments:
    print(f"  {av['name']}  (grade_type_code={av['grade_type_code']} assessment={av['assessment']} nota={av['nota']})")

# 2. Exporta notas do Moodle no formato CSV do Portal
print(f"\n── Exportando notas do Moodle (item_id={ITEM_ID_MOODLE}) ──")
csv_path, dados_moodle = unoesc.export_grades_for_portal(
    session, course_id,
    item_id=ITEM_ID_MOODLE,
    activity_name=NOME_ATIVIDADE,
)
print(f"CSV gerado em: {csv_path}")
print(f"Primeiros 3 registros: {dados_moodle[:3]}")

# 3. Preview the CSV import. The library default is dry_run=True.
#    Pass dry_run=False only when you mean to replace diary grades.
print("\n── CSV import preview ──")
resultado_csv = unoesc.import_diary_grades(
    session,
    dof=DOF,
    csv_path=csv_path,
    assessment=AVALIACAO_SEQ,
)
print(f"dry_run: {resultado_csv['dry_run']}")
print(f"Status: {resultado_csv['status_code']}")
print(f"Message: {resultado_csv['message']}")

# 4. Se o import via CSV não funcionar (ou como alternativa direta),
#    lança nota por nota via saveNota usando o RA do Moodle como chave.
#
#    O e-mail do aluno no Moodle tem formato RA@unoesc.edu.br, mas o CSV
#    exportado por export_grades_for_portal() usa o nome completo.
#    Para usar RA como chave, exporte via export_grades_csv() e extraia
#    o RA do campo "Endereço de e-mail".

print("\n── Mapa de alunos no diário ──")
alunos_diario = unoesc.extract_diary_student_map(session, DOF)
print(f"{len(alunos_diario)} alunos encontrados no diário.")
for a in alunos_diario[:3]:
    print(f"  RA={a['ra']}  name={a['name']}  admin_code={a['admin_code']}")

# Monta dict {nome_completo: nota} a partir do CSV do Portal
notas_por_nome = {d["Usuário"]: float(d["Avaliação"]) for d in dados_moodle}

print(f"\n── Preview of {len(notas_por_nome)} grades via saveNota ──")
resultado = unoesc.post_diary_grades(
    session,
    dof=DOF,
    grades=notas_por_nome,
    assessment=AVALIACAO_SEQ,
    cod_tipo_nota=COD_TIPO_NOTA,
)
# Real post (only after you have checked the map above):
# unoesc.post_diary_grades(session, dof=DOF, grades=notas_por_nome, assessment=AVALIACAO_SEQ, cod_tipo_nota=COD_TIPO_NOTA, dry_run=False)

print("\nResultado final:")
print(f"  Total:            {resultado['total']}")
print(f"  Sucesso:          {resultado['success']}")
print(f"  Failed:           {resultado['failed']}")
print(f"  Not found:        {len(resultado['not_found'])}")

if resultado["not_found"]:
    print("\nStudents not found in the diary:")
    for nome in resultado["not_found"]:
        print(f"  - {nome}")

print("\nDetalhes (primeiros 5):")
for r in resultado["results"][:5]:
    status = "OK" if r["success"] else "FAIL"
    print(f"  [{status}] {r['name']} (RA={r['ra']}) grade={r['nota']}  cn={r['cn']}  resp={r['response'][:60]!r}")
