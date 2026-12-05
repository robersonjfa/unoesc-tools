"""Preview da sincronização plano → trilha Moodle (somente dry_run).

Não cria nem altera seções/atividades enquanto dry_run=True (padrão).
"""
import unoesc

session = unoesc.open_session()

# Prog IV (in_person) — datas do plano vs seções Aula N
DOF = "1416625"

plano = unoesc.plan_trail_sync(
    session, DOF, include_activities=True
)
print(f"pattern={plano['pattern']} course={plano['course_id']}")
print(f"sections to create={len(plano['sections_to_create'])} skip={len(plano['sections_to_skip'])}")
for s in plano["sections_to_create"][:10]:
    print(f"  + [{s['role']}] {s['name']}")
print(f"activities to create={len(plano['activities_to_create'])} skip={len(plano['activities_to_skip'])}")
for a in plano["activities_to_create"][:8]:
    print(f"  + {a['kind']:8} @ {a['section_name'][:30]:30} {a['name'][:40]}")

# Sync simulada (nenhum POST de mutação)
resultado = unoesc.sync_trail_from_plan(
    session,
    DOF,
    create_sections=True,
    create_activities=True,
    dry_run=True,  # padrão — mantenha True até revisar o preview
)
print(f"\ndry_run={resultado['dry_run']} success={resultado['success']}")
print(f"would create sections={len(resultado['created'])} activities={len(resultado['activities_created'])}")

# Para gravar de verdade (CUIDADO):
# unoesc.sync_trail_from_plan(session, DOF, create_sections=True, create_activities=False, dry_run=False)
