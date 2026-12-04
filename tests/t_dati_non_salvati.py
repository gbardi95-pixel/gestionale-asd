"""Ciò che si scrive senza salvare non passa a un'altra scheda e non va perso; una convocazione già salvata non si somma alla nuova."""
import datetime
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db, bottone, campo, vai

f = prepara("t_non_salvati")
nuovo(f, "pagina_dashboard")
c = db()
oggi = datetime.date.today()
fra = str(oggi + datetime.timedelta(days=400))
ids = {}
for nome, categoria, gioca in (("Ada Prima", "STAFF", 0), ("Bruno Secondo", "STAFF", 0), ("Mario Uno", "PRIMA_SQUADRA", 1),
                               ("Luigi Due", "PRIMA_SQUADRA", 1), ("Carlo Tre", "PRIMA_SQUADRA", 1)):
    aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', ?)", [nome]).lastrowid
    c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, gioca, stato) VALUES (?, 'T', ?, ?, 'ATTIVO')", [aid, categoria, gioca])
    if gioca:
        c.execute("INSERT INTO certificati_medici (anagrafica_id, tipo, data_rilascio, data_scadenza) VALUES (?, 'AGONISTICO', '', ?)", [aid, fra])
    ids[nome] = aid
c.commit()

# 1. Scheda persona: quello che si scrive su una persona e non si salva non compare su un'altra
at = nuovo(f, "pagina_soci")
vai(at, "soci_scheda", "Modifica")
persone = lambda: campo(at.selectbox, "Seleziona Persona")
scegli = lambda nome: persone().select([o for o in persone().options if o.startswith(nome)][0]).run()
scegli("Ada")
campo(at.text_input, "N° documento").set_value("DOC-DI-ADA")
campo(at.date_input, "Data Scadenza Certificato").set_value(oggi + datetime.timedelta(days=100))
campo(at.selectbox, "Carica nel consiglio").select("Tesoriere")
scegli("Bruno")
assert campo(at.text_input, "N° documento").value == "", campo(at.text_input, "N° documento").value
assert campo(at.date_input, "Data Scadenza Certificato").value is None
bottone(at, "💾 Salva Modifiche Scheda").click().run()
assert not at.exception, at.exception
assert c.execute("SELECT numero_documento FROM anagrafiche WHERE id = ?", [ids["Bruno Secondo"]]).fetchone()[0] is None
assert c.execute("SELECT carica FROM tesserati_calcio WHERE anagrafica_id = ?", [ids["Bruno Secondo"]]).fetchone()[0] is None
assert c.execute("SELECT COUNT(*) FROM certificati_medici WHERE anagrafica_id = ?", [ids["Bruno Secondo"]]).fetchone()[0] == 0
print("scheda persona OK")

# 2. Convocazione: senza convocati i campi scritti restano; dopo un salvataggio riuscito il modulo torna vuoto
partita = oggi + datetime.timedelta(days=5)
at = nuovo(f, "pagina_squadra")
campo(at.date_input, "Data della partita").set_value(partita).run()
modulo = lambda: [b for b in at.get("form") if "nuova_convocazione" in b.proto.form.form_id][0].proto.form
assert not modulo().clear_on_submit, "il browser svuoterebbe i campi anche quando il salvataggio è rifiutato"
campo(at.text_input, "Avversario").set_value("Squadra Ospite")
campo(at.text_input, "Ora del ritrovo").set_value("13:45")
bottone(at, "💾 Salva la convocazione").click().run()
assert any("almeno un convocato" in e.value for e in at.error)
assert campo(at.text_input, "Avversario").value == "Squadra Ospite"
campo(at.multiselect, "Convocati").set_value([ids["Mario Uno"], ids["Luigi Due"]])
bottone(at, "💾 Salva la convocazione").click().run()
assert not at.exception, at.exception
assert campo(at.text_input, "Avversario").value == "" and campo(at.multiselect, "Convocati").value == []
convocati = lambda: sorted(r[0] for r in c.execute("SELECT anagrafica_id FROM presenze_evento WHERE stato = 'CONVOCATO'"))
testata = lambda: c.execute("SELECT avversario, ritrovo_ora FROM eventi_squadra WHERE tipo = 'PARTITA'").fetchall()
assert convocati() == sorted([ids["Mario Uno"], ids["Luigi Due"]])
print("campi della convocazione OK")

# 3. Stessa data già convocata: non si somma di nascosto, si sostituisce solo se lo si chiede
campo(at.date_input, "Data della partita").set_value(partita).run()
assert any("già una convocazione" in w.value and "Squadra Ospite" in w.value for w in at.warning), [w.value for w in at.warning]
campo(at.multiselect, "Convocati").set_value([ids["Carlo Tre"]])
campo(at.text_input, "Campo").set_value("Campo Nuovo")
bottone(at, "💾 Salva la convocazione").click().run()
assert not at.exception, at.exception
assert convocati() == sorted([ids["Mario Uno"], ids["Luigi Due"]]), convocati()
assert any("Sostituisci" in e.value for e in at.error), [e.value for e in at.error]
assert campo(at.text_input, "Campo").value == "Campo Nuovo" and campo(at.multiselect, "Convocati").value == [ids["Carlo Tre"]]
campo(at.checkbox, "Sostituisci").check()
bottone(at, "💾 Salva la convocazione").click().run()
assert not at.exception, at.exception
assert convocati() == [ids["Carlo Tre"]], convocati()
assert testata() == [("Squadra Ospite", "13:45")], testata()  # i campi lasciati vuoti restano com'erano
assert c.execute("SELECT luogo FROM eventi_squadra").fetchone()[0] == "Campo Nuovo"
assert any("sostituita" in s.value and "1" in s.value for s in at.success), [s.value for s in at.success]
print("sostituzione OK")

# partita già in calendario o creata altrove ma senza convocati: si aggiunge la convocazione, senza domande
altra = oggi + datetime.timedelta(days=12)
c.execute("INSERT INTO eventi_squadra (tipo, data, categoria, avversario) VALUES ('PARTITA', ?, 'PRIMA_SQUADRA', 'Da Calendario')", [str(altra)])
c.commit()
at = nuovo(f, "pagina_squadra")
campo(at.date_input, "Data della partita").set_value(altra).run()
assert not [w for w in at.warning if "già una convocazione" in w.value]
campo(at.multiselect, "Convocati").set_value([ids["Mario Uno"]])
bottone(at, "💾 Salva la convocazione").click().run()
assert c.execute("SELECT COUNT(*) FROM eventi_squadra WHERE tipo = 'PARTITA'").fetchone()[0] == 2
print("TUTTO OK")
