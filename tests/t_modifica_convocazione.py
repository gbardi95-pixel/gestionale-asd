"""«Modifica convocazione»: aggiungere e togliere giocatori e cambiare ora, campo, ritrovo e note di una convocazione salvata."""
import datetime
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db, bottone, campo

f = prepara("t_modifica_conv")
nuovo(f, "pagina_dashboard")
c = db()
oggi = datetime.date.today()
fra = str(oggi + datetime.timedelta(days=400))
ids = {}
for nome, scad in (("Ada Alfa", fra), ("Bruno Beta", fra), ("Carlo Gamma", str(oggi - datetime.timedelta(days=3))), ("Dino Delta", None), ("Edo Epsilon", fra)):
    aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', ?)", [nome]).lastrowid
    c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, gioca, stato) VALUES (?, 'T', 'PRIMA_SQUADRA', 1, 'ATTIVO')", [aid])
    if scad:
        c.execute("INSERT INTO certificati_medici (anagrafica_id, tipo, data_rilascio, data_scadenza) VALUES (?, 'AGONISTICO', '', ?)", [aid, scad])
    ids[nome] = aid
ev = c.execute("INSERT INTO eventi_squadra (tipo, data, ora, categoria, avversario, luogo, note) VALUES ('PARTITA', ?, '15:00', 'PRIMA_SQUADRA', 'Squadra Ospite', 'Campo Uno', 'portare la tuta')",
               [str(oggi + datetime.timedelta(days=3))]).lastrowid
for n in ("Ada Alfa", "Bruno Beta", "Carlo Gamma"):
    c.execute("INSERT INTO presenze_evento (evento_id, anagrafica_id, stato) VALUES (?, ?, 'CONVOCATO')", [ev, ids[n]])
c.commit()
convocati = lambda: sorted(r[0] for r in c.execute("SELECT anagrafica_id FROM presenze_evento WHERE evento_id = ? AND stato = 'CONVOCATO'", [ev]))
riga = lambda: c.execute("SELECT ora, avversario, luogo, ritrovo_ora, ritrovo_luogo, note FROM eventi_squadra WHERE id = ?", [ev]).fetchone()
chi = lambda at: campo(at.multiselect, "Chi è convocato")


def pagina():
    at = nuovo(f, "pagina_squadra")
    at.session_state["sq_conv_sel_id"] = ev
    at.run()
    return at


# 1. Le scelte: chi è già convocato (anche se non idoneo, segnato) e chi si può aggiungere; non chi non può giocare
at = pagina()
assert not at.exception, at.exception
scelte = chi(at).options
assert "🛑 Carlo Gamma" in scelte and "Edo Epsilon" in scelte and "Ada Alfa" in scelte, scelte
assert not any("Dino" in o for o in scelte), scelte
print("scelte OK")

# 2. Si aggiunge uno e si toglie un altro; i dati della partita non cambiano
chi(at).set_value([ids["Ada Alfa"], ids["Bruno Beta"], ids["Edo Epsilon"]])
bottone(at, "💾 Salva le modifiche").click().run()
assert not at.exception, at.exception
assert convocati() == sorted([ids["Ada Alfa"], ids["Bruno Beta"], ids["Edo Epsilon"]]), convocati()
assert riga() == ("15:00", "Squadra Ospite", "Campo Uno", None, None, "portare la tuta"), riga()
assert any("Edo Epsilon" in s.value and "Carlo Gamma" in s.value for s in at.success), [s.value for s in at.success]
print("aggiungere e togliere OK")

# 3. Nessun convocato: non salva, rimanda a «Elimina»
at = pagina()
chi(at).set_value([])
bottone(at, "💾 Salva le modifiche").click().run()
assert any("Elimina questa convocazione" in e.value for e in at.error), [e.value for e in at.error]
assert len(convocati()) == 3
print("nessun convocato OK")

# 4. Ora, campo, ritrovo e note si cambiano; un campo svuotato torna vuoto
at = pagina()
at.text_input(key=f"mc_ora_{ev}").set_value("16:30")
at.text_input(key=f"mc_luogo_{ev}").set_value("Campo Due")
at.text_input(key=f"mc_rit_ora_{ev}").set_value("15:00")
at.text_input(key=f"mc_rit_luogo_{ev}").set_value("Piazza")
at.text_area(key=f"mc_note_{ev}").set_value("")
bottone(at, "💾 Salva le modifiche").click().run()
assert not at.exception, at.exception
assert riga() == ("16:30", "Squadra Ospite", "Campo Due", "15:00", "Piazza", None), riga()
assert len(convocati()) == 3
print("dati della partita OK")

# 5. Oltre il massimo della squadra: avviso nel messaggio, ma salva
c.execute("INSERT INTO impostazioni (chiave, valore) VALUES ('squadra_PRIMA_SQUADRA_max_giocatori', '2')"); c.commit()
at = pagina()
bottone(at, "💾 Salva le modifiche").click().run()
assert not at.exception and any("massimo di 2" in s.value for s in at.success), [s.value for s in at.success]
print("TUTTO OK")
