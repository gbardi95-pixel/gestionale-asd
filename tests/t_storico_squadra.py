"""Risalvando un allenamento o un tabellino vecchio non si perdono i dati di chi non è più nella squadra."""
import datetime
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db, bottone

f = prepara("t_storico_squadra")
nuovo(f, "pagina_dashboard")
c = db()
oggi = datetime.date.today()
ids = {}
for nome, stato in (("Ada Attiva", "ATTIVO"), ("Ugo Uscito", "INATTIVO")):
    aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', ?)", [nome]).lastrowid
    c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, gioca, stato) VALUES (?, 'T', 'PRIMA_SQUADRA', 1, ?)", [aid, stato])
    ids[nome] = aid
allen = c.execute("INSERT INTO eventi_squadra (tipo, data, categoria) VALUES ('ALLENAMENTO', ?, 'PRIMA_SQUADRA')", [str(oggi)]).lastrowid
partita = c.execute("INSERT INTO eventi_squadra (tipo, data, categoria, avversario) VALUES ('PARTITA', ?, 'PRIMA_SQUADRA', 'Ospite')", [str(oggi)]).lastrowid
for a in ids.values():
    c.execute("INSERT INTO presenze_evento (evento_id, anagrafica_id, stato) VALUES (?, ?, 'PRESENTE')", [allen, a])
    c.execute("INSERT INTO presenze_evento (evento_id, anagrafica_id, stato) VALUES (?, ?, 'CONVOCATO')", [partita, a])
    c.execute("INSERT INTO tabellino_giocatori (evento_id, anagrafica_id, reti) VALUES (?, ?, 1)", [partita, a])
c.commit()


def apri(scheda):
    at = nuovo(f, "pagina_squadra")
    at.session_state["squadra_scheda"] = scheda
    at.run()
    assert not at.exception, at.exception
    return at


at = apri("✅ Presenze allenamenti")
bottone(at, "💾 Salva le presenze").click().run()
assert not at.exception, at.exception
chi = sorted(r[0] for r in c.execute("SELECT anagrafica_id FROM presenze_evento WHERE evento_id = ?", [allen]))
assert chi == sorted(ids.values()), f"presenze perse: {chi}"
print("presenze OK")

at = apri("📝 Tabellino")
bottone(at, "💾 Salva il tabellino").click().run()
assert not at.exception, at.exception
chi = sorted(r[0] for r in c.execute("SELECT anagrafica_id FROM tabellino_giocatori WHERE evento_id = ?", [partita]))
assert chi == sorted(ids.values()), f"tabellino perso: {chi}"
print("TUTTO OK")
