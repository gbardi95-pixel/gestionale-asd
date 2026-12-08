"""Togliere un giocatore da una convocazione salvata, prossima partita già proposta, nomi, date e importi scritti all'italiana."""
import datetime
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db, bottone, campo, vai

f = prepara("t_convocati")
nuovo(f, "pagina_dashboard")
from modules import solleciti

assert solleciti.euro(1234.5) == "€ 1.234,50"
assert solleciti.euro(-0.0) == "€ 0,00" and solleciti.euro(-0.001) == "€ 0,00" and solleciti.euro(-40) == "€ -40,00"
assert solleciti.euro(400000, 0) == "€ 400.000"
print("importi OK")

c = db()
oggi = datetime.date.today()
fra = str(oggi + datetime.timedelta(days=400))
ids = {}
for nome, scad in (("Ada Alfa", fra), ("Bruno Beta", fra), ("Carlo Gamma", str(oggi - datetime.timedelta(days=3))), ("Dino Delta", None)):
    aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', ?)", [nome]).lastrowid
    c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, gioca, stato) VALUES (?, 'T', 'PRIMA_SQUADRA', 1, 'ATTIVO')", [aid])
    if scad:
        c.execute("INSERT INTO certificati_medici (anagrafica_id, tipo, data_rilascio, data_scadenza) VALUES (?, 'AGONISTICO', '', ?)", [aid, scad])
    ids[nome] = aid
passata = c.execute("INSERT INTO eventi_squadra (tipo, data, categoria, avversario) VALUES ('PARTITA', ?, 'PRIMA_SQUADRA', 'Squadra Vecchia')",
                    [str(oggi - datetime.timedelta(days=7))]).lastrowid
ev = c.execute("INSERT INTO eventi_squadra (tipo, data, categoria, avversario) VALUES ('PARTITA', ?, 'PRIMA_SQUADRA', 'Squadra Ospite')",
               [str(oggi + datetime.timedelta(days=3))]).lastrowid
for e, nomi in ((passata, ("Ada Alfa",)), (ev, ("Ada Alfa", "Bruno Beta", "Carlo Gamma"))):
    for n in nomi:
        c.execute("INSERT INTO presenze_evento (evento_id, anagrafica_id, stato) VALUES (?, ?, 'CONVOCATO')", [e, ids[n]])
c.commit()
convocati = lambda e: sorted(r[0] for r in c.execute("SELECT anagrafica_id FROM presenze_evento WHERE evento_id = ?", [e]))


def convocazioni():
    at = nuovo(f, "pagina_squadra")
    campo(at.selectbox, "Convocazione").select([o for o in campo(at.selectbox, "Convocazione").options if "Ospite" in o][0]).run()
    return at


# 1. Si toglie un solo giocatore: gli altri restano, il messaggio per WhatsApp si aggiorna
at = convocazioni()
togli = lambda at: campo(at.multiselect, "Da togliere")
assert any(o == "🛑 Carlo Gamma" for o in togli(at).options), togli(at).options
bottone(at, "➖ Togli dalla convocazione").click().run()
assert any("almeno un nome" in e.value for e in at.error), [e.value for e in at.error]
togli(at).set_value([ids["Ada Alfa"], ids["Bruno Beta"], ids["Carlo Gamma"]])
bottone(at, "➖ Togli dalla convocazione").click().run()
assert any("Elimina questa convocazione" in e.value for e in at.error) and len(convocati(ev)) == 3
togli(at).set_value([ids["Carlo Gamma"]])
bottone(at, "➖ Togli dalla convocazione").click().run()
assert not at.exception, at.exception
assert convocati(ev) == sorted([ids["Ada Alfa"], ids["Bruno Beta"]]) and convocati(passata) == [ids["Ada Alfa"]]
assert any("Carlo Gamma" in s.value for s in at.success), [s.value for s in at.success]
messaggio = [x.value for x in at.code if "CONVOCAZIONE" in x.value][0]
assert "Convocati (2)" in messaggio and "Carlo" not in messaggio, messaggio
assert c.execute("SELECT COUNT(*) FROM eventi_squadra").fetchone()[0] == 2
print("togliere un convocato OK")

# 2. La prossima partita del calendario senza convocati è già proposta; cambiandole data si avvisa che la si sta spostando
prossima = oggi + datetime.timedelta(days=10)
for giorni, nome in ((17, "Seconda In Calendario"), (10, "Prima In Calendario")):
    c.execute("INSERT INTO eventi_squadra (tipo, data, categoria, avversario) VALUES ('PARTITA', ?, 'PRIMA_SQUADRA', ?)",
              [str(oggi + datetime.timedelta(days=giorni)), nome])
c.commit()
at = nuovo(f, "pagina_squadra")
assert campo(at.text_input, "Avversario").value == "Prima In Calendario"
assert campo(at.date_input, "Data della partita").value == prossima
assert not [w for w in at.warning if "spostando" in w.value]
campo(at.date_input, "Data della partita").set_value(prossima + datetime.timedelta(days=1)).run()
assert any("spostando" in w.value for w in at.warning), [w.value for w in at.warning]
scelta = campo(at.selectbox, "Partita da convocare")
scelta.set_value(0).run()
assert campo(at.text_input, "Avversario").value == "" and campo(at.date_input, "Data della partita").value == oggi
assert campo(at.selectbox, "Partita da convocare").value == 0
print("prossima partita proposta OK")

# 3. Nomi delle squadre leggibili
assert "Prima squadra" in at.selectbox(key="sq_categoria").options and "PRIMA_SQUADRA" not in at.selectbox(key="sq_categoria").options
at = nuovo(f, "pagina_soci")
vai(at, "soci_scheda", "Inserimento")
assert "Prima squadra" in campo(at.selectbox, "Categoria / Inquadramento").options

# 4. Dashboard: certificati con nomi e date leggibili, singolari giusti, importi all'italiana
forn = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('FORNITORE', 'Fornitore Inventato')").lastrowid
c.execute("INSERT INTO fatture_passive (fornitore_id, numero_doc, data_doc, causale_spesa, imponibile, iva, totale) VALUES (?, '1', ?, 'Prova', 1234.5, 0, 1234.5)",
          [forn, str(oggi)])
c.execute("INSERT INTO ricevute_istituzionali (numero_ricevuta, data_emissione, anagrafica_id, causale, importo, modalita_pagamento) "
          "VALUES ('1/P', ?, ?, 'Quota', 1500, 'BONIFICO')", [str(oggi), ids["Ada Alfa"]])
c.commit()
at = nuovo(f, "pagina_dashboard")
testi = " ".join(m.value for m in at.markdown)
assert "1 spesa da pagare, € 1.234,50" in testi, testi
metriche = {m.label: m.value for m in at.metric}
assert metriche[f"Quote Incassate ({oggi.year})"] == "€ 1.500,00" and metriche["IVA 398 ancora da versare"] == "€ 0,00", metriche
elenco = [x.value for x in at.dataframe if "Tesserato" in x.value.columns][0].set_index("Tesserato")
assert elenco.loc["Dino Delta", "Categoria"] == "Prima squadra" and elenco.loc["Dino Delta", "Scadenza"] == "—", elenco
assert elenco.loc["Carlo Gamma", "Scadenza"] == (oggi - datetime.timedelta(days=3)).strftime("%d/%m/%Y")
assert "None" not in elenco.to_string(), elenco.to_string()
print("dashboard OK")

# 5. Registro ricevute senza «None» e con il pagamento scritto per esteso
at = nuovo(f, "pagina_ricevute")
registro = [x.value for x in at.dataframe if "N. Ricevuta" in x.value.columns][0]
assert registro["Pagato da"].tolist() == [""] and registro["Pagamento"].tolist() == ["Bonifico"], registro
assert any("€ 1.500,00" in o for o in campo(at.selectbox, "Ricevuta da stampare").options)
print("TUTTO OK")
