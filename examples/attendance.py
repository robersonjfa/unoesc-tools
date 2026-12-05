"""Example: list meetings and read or post absences in the diary.

A real post changes the portal. dry_run=True is the default; keep it until
you mean to write. A published diary cannot be edited (the office message).
"""
import unoesc

session = unoesc.open_session()

# 1) Diários do período (com DOF quando o plano está deferido)
diarios = unoesc.list_class_diaries(session, "2026/1")
for d in diarios:
    status = "locked" if d["locked"] else f"dof={d['dof']}"
    print(f"{d['code']} — {d['name'][:50]} [{status}]")

# Escolha um diário editável (ex.: TCC I ainda aberto)
diario = next((d for d in diarios if d["dof"] and not d["locked"]), None)
if not diario:
    raise SystemExit("Nenhum diário aberto neste período.")

dof = diario["dof"]
print(f"\nUsing: {diario['code']} dof={dof}")

# 2) Encontros do quadro
encontros = unoesc.list_meetings(session, dof)
for e in encontros:
    kind = "in_person" if e["in_person"] else "not in person" if e["in_person"] is False else "?"
    print(f"  meeting_id={e['meeting_id']}  {e['title']}  {e['data']}  ({kind})")

if not encontros:
    raise SystemExit("Sem encontros no quadro.")

meeting_id = encontros[0]["meeting_id"]

# 3) Ler lista de presença / conteúdo
pres = unoesc.get_meeting_attendance(session, meeting_id)
if pres["published"]:
    print("\nDiário publicado — não é possível editar faltas.")
    raise SystemExit(0)

print(f"\n{pres['discipline']}")
print(f"Conteúdo: {(pres.get('content') or '')[:80]}...")
print(f"Students: {len(pres['students'])}")
for a in pres["students"][:5]:
    print(f"  {a['ra']}  absences={a['absences']}  {a['name'][:40]}")

# 4) Simular lançamento (não grava)
#    Marca 1 falta no primeiro aluno; zera os demais
primeiro = pres["students"][0]["ra"]
sim = unoesc.post_absences(
    session,
    meeting_id,
    absentees={primeiro: 1},
    clear_others=True,
    dry_run=True,
)
print(f"\ndry_run changed={len(sim['changed'])} unknown={sim.get('unknown')}")

# 5) Para gravar de verdade, remova dry_run:
# unoesc.post_absences(session, meeting_id, absentees={"412507": 2}, clear_others=True, dry_run=False)
# or only the content:
# unoesc.save_meeting_attendance(session, meeting_id, content="Aula sobre X...", dry_run=False)
