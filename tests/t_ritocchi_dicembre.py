"""Date degli incarichi, doppio Presidente, certificati nella dashboard (allenatore e sola lettura), ordine delle liste e conferme prima di eliminare."""
import datetime
import warnings
warnings.filterwarnings("ignore")
import streamlit as st
from streamlit.testing.v1 import AppTest
from base_test import prepara, nuovo, db, bottone, campo, vai

SEGRETI = 'APP_PASSWORD = "prova"\nNOME_SOCIETA = "ASD Prova"\nACCESSI_PERSONALI = true\n'
f = prepara("t_ritocchi", SEGRETI)
nuovo(f, "pagina_dashboard")
c = db()
oggi = datetime.date.today()
fra = oggi + datetime.timedelta(days=400)
ids = {}


def persona(nome, categoria="PRIMA_SQUADRA", gioca=1, scad=fra, idoneita="IDONEO", carica=None, ruolo=None, dal=None):
    aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', ?)", [nome]).lastrowid
    c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, gioca, stato, carica, ruolo_campo) VALUES (?, 'T', ?, ?, 'ATTIVO', ?, ?)",
              [aid, categoria, gioca, carica, ruolo])
    if scad:
        c.execute("INSERT INTO certificati_medici (anagrafica_id, tipo, data_rilascio, data_scadenza, stato_idoneita) VALUES (?, 'AGONISTICO', '', ?, ?)",
                  [aid, str(scad), idoneita])
    if carica:
        c.execute("INSERT INTO incarichi (anagrafica_id, carica, dal) VALUES (?, ?, ?)", [aid, carica, dal])
    ids[nome] = aid
    return aid


persona("Ada Alfa", ruolo="Portiere")
persona("Bruno Beta")
persona("Carlo Gamma", scad=None)
persona("Dino Delta", ruolo="Difensore")
persona("Elio Dirigente", categoria="STAFF", scad=oggi - datetime.timedelta(days=10), carica="Tesoriere", dal="2024-07-01")
persona("Fabio Attesa", idoneita="IN_ATTESA")
persona("Gino Capo", categoria="STAFF", gioca=0, scad=None, carica="Presidente", dal="2025-07-01")
persona("Ivo Socio", categoria="STAFF", gioca=0, scad=None)
c.execute("INSERT INTO incarichi (anagrafica_id, carica, dal, al) VALUES (?, 'Consigliere', '2020-07-01', '2023-06-30')", [ids["Ivo Socio"]])
for i, (nome, ruolo, revisore) in enumerate((("mister", "ALLENATORE", 0), ("consigliere", "CONSULTAZIONE", 0), ("revisore", "CONSULTAZIONE", 1)), start=1):
    c.execute("INSERT INTO utenti (id, nome_utente, nome, ruolo, revisore, squadre, password_hash, cambio_password) VALUES (?, ?, 'Prova', ?, ?, 'PRIMA_SQUADRA', 'x', 0)",
              [i, nome, ruolo, revisore])
c.commit()


def come(uid, ruolo, pagina):
    st.cache_data.clear()
    at = AppTest.from_file(f, default_timeout=120)
    at.session_state["autenticato"] = True
    at.session_state["utente"] = {"id": uid, "nome_utente": "x", "nome": "Prova", "ruolo": ruolo, "squadre": ["PRIMA_SQUADRA"], "cambio_password": False}
    at.session_state["pagina_test"] = pagina
    at.run()
    assert not at.exception, at.exception
    return at


def scheda(nome):
    at = nuovo(f, "pagina_soci")
    vai(at, "soci_scheda", "Modifica")
    sel = campo(at.selectbox, "Seleziona Persona")
    sel.select([o for o in sel.options if o.startswith(nome)][0]).run()
    return at


def salva(at):
    bottone(at, "💾 Salva Modifiche Scheda").click().run()
    assert not at.exception, at.exception
    return " ".join(s.value for s in at.success)


# 1. «Carica dal» cambiata senza cambiare carica: si salva il resto, ma si dice che la data non è stata usata
at = scheda("Elio")
campo(at.date_input, "Carica dal").set_value(datetime.date(2022, 1, 1))
esito = salva(at)
assert "non è stata usata" in esito, esito
assert c.execute("SELECT dal FROM incarichi WHERE anagrafica_id = ?", [ids["Elio Dirigente"]]).fetchall() == [("2024-07-01",)]
assert "non è stata usata" not in salva(scheda("Elio"))
print("carica dal OK")

# 2. Un secondo Presidente si salva ma viene segnalato, anche nello storico
at = scheda("Ivo")
campo(at.selectbox, "Carica").select("Presidente")
esito = salva(at)
assert "2 Presidenti" in esito and "Gino Capo" in esito, esito
at = nuovo(f, "pagina_soci")
vai(at, "soci_scheda", "Storico")
assert any("2 Presidenti" in w.value for w in at.warning), [w.value for w in at.warning]
at = scheda("Ivo")
campo(at.selectbox, "Carica").select("")
assert "Presidenti" not in salva(at)
at = nuovo(f, "pagina_soci")
vai(at, "soci_scheda", "Storico")
assert not [w for w in at.warning if "Presidenti" in w.value]
print("doppio presidente OK")

# 3. Storico: in carica e conclusi separati, Presidente in cima
tabelle = [x.value for x in at.dataframe if "Incarico" in x.value.columns]
assert tabelle[0]["Persona"].tolist() == ["Gino Capo", "Elio Dirigente"], tabelle[0]
assert set(tabelle[0]["Al"]) == {"in corso"} and "in corso" not in set(tabelle[1]["Al"])
print("ordine dello storico OK")

# 4. La data di inizio si può svuotare: il campo non ha un valore predefinito a cui tornare
rid = c.execute("SELECT id FROM incarichi WHERE anagrafica_id = ?", [ids["Elio Dirigente"]]).fetchone()[0]
campo(at.selectbox, "Riga da correggere").set_value(rid).run()
inizio = campo(at.date_input, "Data di inizio")
assert inizio.value == datetime.date(2024, 7, 1) and not list(inizio.proto.default), inizio.proto
inizio.set_value(None)
bottone(at, "💾 Salva la correzione").click().run()
assert not at.exception, at.exception
assert c.execute("SELECT dal FROM incarichi WHERE id = ?", [rid]).fetchone()[0] is None
campo(at.selectbox, "Riga da correggere").set_value(rid).run()
assert campo(at.date_input, "Data di inizio").value is None
print("data svuotata OK")

# 5. Eliminare chiede conferma
concluso = c.execute("SELECT id FROM incarichi WHERE al IS NOT NULL LIMIT 1").fetchone()[0]
campo(at.selectbox, "Riga da correggere").set_value(concluso).run()
assert not [b for b in at.button if b.label.startswith("🗑️ Elimina la riga")]
bottone(at, "Sì, elimina la riga").click().run()
assert not at.exception, at.exception
assert c.execute("SELECT COUNT(*) FROM incarichi WHERE id = ?", [concluso]).fetchone()[0] == 0
print("conferma storico OK")

# 6. Rosa: certificato accanto al nome; ruoli in ordine alfabetico e filtro «solo da completare»
at = nuovo(f, "pagina_squadra")
vai(at, "squadra_scheda", "Rosa")
rosa = [x for x in at.dataframe if "Certificato medico" in x.value.columns][0].value
assert list(rosa.columns)[:2] == ["Giocatore", "Certificato medico"], list(rosa.columns)
ruoli = lambda: [s.label for s in at.selectbox if s.label in ids]
assert ruoli() == ["Ada Alfa", "Bruno Beta", "Carlo Gamma", "Dino Delta", "Elio Dirigente", "Fabio Attesa"], ruoli()
campo(at.checkbox, "Mostra solo").check().run()
assert ruoli() == ["Bruno Beta", "Carlo Gamma", "Elio Dirigente", "Fabio Attesa"], ruoli()
campo(at.selectbox, "Bruno Beta").select("Attaccante")
bottone(at, "💾 Salva i ruoli").click().run()
assert not at.exception, at.exception
assert c.execute("SELECT ruolo_campo FROM tesserati_calcio WHERE anagrafica_id = ?", [ids["Ada Alfa"]]).fetchone()[0] == "Portiere"
assert c.execute("SELECT ruolo_campo FROM tesserati_calcio WHERE anagrafica_id = ?", [ids["Bruno Beta"]]).fetchone()[0] == "Attaccante"
print("rosa OK")

# 7. Allenatore: tra le visite da sistemare anche il dirigente che gioca e il certificato in attesa
at = come(1, "ALLENATORE", "pagina_dashboard")
cert = [x.value for x in at.dataframe if "Situazione" in x.value.columns][0].set_index("Giocatore")["Situazione"]
assert set(cert.index) == {"Carlo Gamma", "Elio Dirigente", "Fabio Attesa"}, cert
assert "scaduto" in cert["Elio Dirigente"] and "in attesa" in cert["Fabio Attesa"], cert
print("dashboard allenatore OK")


def tutto(at):
    pezzi = [m.value for m in at.markdown] + [e.label for e in at.expander] + [x.value for x in at.code]
    pezzi += [x.value.to_string() for x in at.dataframe]
    return " ".join(str(p) for p in pezzi)


# 8. Il consigliere vede persone e certificati come prima; il revisore solo contabilità e fisco
at = come(2, "CONSULTAZIONE", "pagina_dashboard")
visto = tutto(at)
assert "Carlo Gamma" in visto and [e for e in at.expander if e.label.startswith("📣 Avvisi")]
at = come(3, "REVISORE", "pagina_dashboard")
visto = tutto(at)
assert not [n for n in ids if n in visto], visto
assert not [e for e in at.expander if e.label.startswith(("📋 Elenco dei tesserati", "📣 Avvisi"))]
assert not [t for t in at.text_area if t.label.startswith("Testo del messaggio")]
assert "certificat" not in visto.lower() and "convocazione" not in visto, visto
assert not [e for e in list(at.error) + list(at.warning) if "certificat" in e.value]
etichette = [m.label for m in at.metric]
assert "Anagrafiche attive" not in etichette and any(e.startswith("IVA 398") for e in etichette), etichette
assert "Scadenze fiscali" in visto
from modules import utenti
assert not utenti.puo_scrivere("REVISORE") and not utenti.pagina_permessa("REVISORE", "soci") and utenti.pagina_permessa("REVISORE", "prima-nota")
# il revisore si crea dalla pagina «Utenti»: nel database resta un profilo in sola lettura con il segno «revisore»
at = nuovo(f, "pagina_utenti")
campo(at.text_input, "Nome e cognome").input("Rita Conti")
campo(at.text_input, "Nome utente").input("rita.conti")
[x for x in at.selectbox if x.label == "Ruolo"][0].select("REVISORE")
bottone(at, "Crea l'utente").click().run()
assert not at.exception, at.exception
assert c.execute("SELECT ruolo, revisore FROM utenti WHERE nome_utente = 'rita.conti'").fetchone() == ("CONSULTAZIONE", 1)
c.execute("UPDATE utenti SET password_hash = ? WHERE nome_utente = 'rita.conti'", [utenti.cifra_password("parola di prova")])
c.commit()
assert utenti.verifica_accesso(c, "rita.conti", "parola di prova")[0]["ruolo"] == "REVISORE"
c.commit()
print("consigliere e revisore OK")

# 9. Anche la convocazione si elimina solo confermando
ev = c.execute("INSERT INTO eventi_squadra (tipo, data, categoria) VALUES ('PARTITA', ?, 'PRIMA_SQUADRA')", [str(fra)]).lastrowid
c.execute("INSERT INTO presenze_evento (evento_id, anagrafica_id, stato) VALUES (?, ?, 'CONVOCATO')", [ev, ids["Ada Alfa"]])
c.commit()
at = nuovo(f, "pagina_squadra")
assert not [b for b in at.button if b.label.startswith("🗑️ Elimina questa")]
bottone(at, "Sì, elimina la convocazione").click().run()
assert not at.exception, at.exception
assert c.execute("SELECT COUNT(*) FROM eventi_squadra WHERE id = ?", [ev]).fetchone()[0] == 0

# 10. Partita già giocata con la distinta: la convocazione non si elimina; quella di oggi sì
oggi_iso = datetime.date.today()
for giorno, si_elimina in ((oggi_iso - datetime.timedelta(days=1), False), (oggi_iso, True)):
    ev = c.execute("INSERT INTO eventi_squadra (tipo, data, categoria) VALUES ('PARTITA', ?, 'PRIMA_SQUADRA')", [str(giorno)]).lastrowid
    c.execute("INSERT INTO presenze_evento (evento_id, anagrafica_id, stato) VALUES (?, ?, 'CONVOCATO')", [ev, ids["Ada Alfa"]])
    c.execute("INSERT INTO distinte_gara (data_gara, evento_id) VALUES (?, ?)", [str(giorno), ev])
    c.commit()
    at = nuovo(f, "pagina_squadra")
    at.session_state["sq_conv_sel_id"] = ev
    at.run()
    assert not at.exception, at.exception
    assert bool([b for b in at.button if b.key == f"sq_del_{ev}"]) == si_elimina, (giorno, si_elimina)
    assert bool([x for x in at.caption if "non si può eliminare" in x.value]) != si_elimina
print("TUTTO OK")
