"""Convocazioni: chi non ha un certificato valido il giorno della partita non si può scegliere e compare con il segnale di stop.
Chi sta nello Staff ma è segnato come chi gioca (dirigente/atleta) si può convocare."""
import datetime
import warnings
warnings.filterwarnings("ignore")
import streamlit as st
from streamlit.testing.v1 import AppTest
from base_test import prepara, nuovo, db, bottone, campo, vai

f = prepara("t_conv_cert", 'APP_PASSWORD = "prova"\nNOME_SOCIETA = "ASD Prova"\nACCESSI_PERSONALI = true\n')
nuovo(f, "pagina_dashboard")
c = db()
oggi = datetime.date.today()
tra = lambda g: oggi + datetime.timedelta(days=g)
ids = {}
for nome, scad, idoneita in (("Mario Valido", tra(200), "IDONEO"), ("Luigi Scaduto", tra(-3), "IDONEO"), ("Carlo Senza", None, None),
                             ("Paolo InScadenza", tra(5), "IDONEO"), ("Ugo Attesa", tra(200), "IN_ATTESA")):
    aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', ?)", [nome]).lastrowid
    c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, gioca) VALUES (?, 'T', 'PRIMA_SQUADRA', 1)", [aid])
    if scad:
        c.execute("INSERT INTO certificati_medici (anagrafica_id, tipo, data_rilascio, data_scadenza, stato_idoneita) VALUES (?, 'AGONISTICO', '', ?, ?)",
                  [aid, str(scad), idoneita])
    ids[nome] = aid
for nome, gioca, scad in (("Nino AllenatoreAtleta", 1, tra(200)), ("Remo AtletaStaffSenza", 1, None), ("Dante SoloDirigente", 0, tra(200))):
    aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', ?)", [nome]).lastrowid
    c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, ruolo, tipo_tessera, gioca) VALUES (?, 'T', 'STAFF', 'Allenatore', ?, ?)",
              [aid, "D/A" if gioca else "D", gioca])
    if scad:
        c.execute("INSERT INTO certificati_medici (anagrafica_id, tipo, data_rilascio, data_scadenza, stato_idoneita) VALUES (?, 'AGONISTICO', '', ?, 'IDONEO')", [aid, str(scad)])
    ids[nome] = aid
c.execute("INSERT INTO utenti (id, nome_utente, nome, ruolo, squadre, password_hash, cambio_password) VALUES (1, 'mister', 'Mister', 'ALLENATORE', 'PRIMA_SQUADRA', 'x', 0)")
c.commit()


def allenatore():
    st.cache_data.clear()
    at = AppTest.from_file(f, default_timeout=120)
    at.session_state["autenticato"] = True
    at.session_state["utente"] = {"id": 1, "nome_utente": "mister", "nome": "Mister", "ruolo": "ALLENATORE", "squadre": ["PRIMA_SQUADRA"], "cambio_password": False}
    at.session_state["pagina_test"] = "pagina_squadra"
    at.run()
    assert not at.exception, at.exception
    return at


scelte = lambda at: sorted(str(o).split(" · ")[0] for o in campo(at.multiselect, "Convocati").options)
stop = lambda at: "\n".join(e.value for e in at.error if "Non convocabili" in e.value)

at = allenatore()
print("scelte oggi:", scelte(at))
assert scelte(at) == ["Mario Valido", "Nino AllenatoreAtleta", "Paolo InScadenza"]
avviso = stop(at)
print(avviso)
for nome, motivo in (("Luigi Scaduto", "scaduto il"), ("Carlo Senza", "mancante"), ("Ugo Attesa", "in attesa"), ("Remo AtletaStaffSenza", "mancante")):
    riga = [r for r in avviso.splitlines() if nome in r]
    assert riga and "🛑" in riga[0] and motivo in riga[0], (nome, riga)
assert "Mario Valido" not in avviso and "Dante SoloDirigente" not in avviso
print("oggi: scelta e segnale di stop OK")

# conta la data della partita: chi scade prima non si può più scegliere
campo(at.date_input, "Data della partita").set_value(tra(10)).run()
assert not at.exception, at.exception
assert scelte(at) == ["Mario Valido", "Nino AllenatoreAtleta"] and "Paolo InScadenza" in stop(at), (scelte(at), stop(at))
campo(at.multiselect, "Convocati").set_value([ids["Mario Valido"], ids["Nino AllenatoreAtleta"]])
campo(at.text_input, "Avversario").set_value("Squadra Ospite")
bottone(at, "💾 Salva la convocazione").click().run()
assert not at.exception, at.exception
assert c.execute("SELECT data FROM eventi_squadra").fetchall() == [(str(tra(10)),)]
assert sorted(c.execute("SELECT anagrafica_id FROM presenze_evento").fetchall()) == sorted([(ids["Mario Valido"],), (ids["Nino AllenatoreAtleta"],)])
assert "Nino AllenatoreAtleta" in at.code[0].value
print("data della partita e salvataggio OK")

# convocazione già salvata con chi oggi non è più in regola: resta, ma con il segnale di stop
ev = c.execute("SELECT id FROM eventi_squadra").fetchone()[0]
c.execute("INSERT INTO presenze_evento (evento_id, anagrafica_id, stato) VALUES (?, ?, 'CONVOCATO')", [ev, ids["Luigi Scaduto"]])
c.commit()
at = allenatore()
salvata = "\n".join(e.value for e in at.error if "In questa convocazione" in e.value)
assert "🛑" in salvata and "Luigi Scaduto" in salvata and "Mario Valido" not in salvata, salvata
assert c.execute("SELECT COUNT(*) FROM presenze_evento").fetchone()[0] == 3
print("convocazione già salvata OK")

vai(at, "squadra_scheda", "Rosa")
rosa = [x for x in at.dataframe if "Certificato medico" in x.value.columns][0].value.set_index("Giocatore")["Certificato medico"]
print(rosa.to_string())
assert "Dante SoloDirigente" not in rosa.index and rosa["Nino AllenatoreAtleta"].startswith("✅")
assert rosa["Mario Valido"].startswith("✅") and all(rosa[n].startswith("🛑") for n in ("Luigi Scaduto", "Carlo Senza", "Ugo Attesa"))
print("TUTTO OK")
