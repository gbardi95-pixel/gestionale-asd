"""Squadre attive e limiti di giocatori in convocazione e distinta (solo avvisi, mai blocchi)."""
import datetime
import warnings
warnings.filterwarnings("ignore")
import base_test as b

f = b.prepara("t_limiti_squadra")
b.nuovo(f, "pagina_dashboard")
c = b.db()
oggi = datetime.date.today()
fra = str(oggi + datetime.timedelta(days=400))
val = lambda k: (c.execute("SELECT valore FROM impostazioni WHERE chiave = ?", [k]).fetchone() or [None])[0]

ids = []
for i in range(20):
    aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', ?)", [f"Giocatore {i:02d}"]).lastrowid
    c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, gioca, stato) VALUES (?, ?, 'PRIMA_SQUADRA', 1, 'ATTIVO')", [aid, f"T{i}"])
    c.execute("INSERT INTO certificati_medici (anagrafica_id, tipo, data_rilascio, data_scadenza) VALUES (?, 'AGONISTICO', '', ?)", [aid, fra])
    ids.append(aid)
ev = c.execute("INSERT INTO eventi_squadra (tipo, data, categoria, avversario) VALUES ('PARTITA', ?, 'PRIMA_SQUADRA', 'Squadra Ospite')",
               [str(oggi + datetime.timedelta(days=3))]).lastrowid
c.commit()
avvisi = lambda at: " | ".join(w.value for w in at.warning)


def convoca(n):
    c.execute("DELETE FROM presenze_evento WHERE evento_id = ?", [ev])
    for aid in ids[:n]:
        c.execute("INSERT INTO presenze_evento (evento_id, anagrafica_id, stato) VALUES (?, ?, 'CONVOCATO')", [ev, aid])
    c.commit()


# 1. Convocazione salvata: 17 = solo conteggio, 18 = avviso di massimo raggiunto, 19 = oltre il massimo
for n, atteso in ((17, None), (18, "raggiunto il massimo"), (19, "oltre il massimo di 18")):
    convoca(n)
    at = b.nuovo(f, "pagina_squadra")
    assert not at.exception, at.exception
    testo = avvisi(at)
    if atteso is None:
        assert "Convocati: 17 su 18" in " ".join(x.value for x in at.caption), [x.value for x in at.caption]
        assert "Convocati" not in testo, testo
    else:
        assert atteso in testo, (n, testo)
print("avvisi nelle convocazioni OK")

# 2. Nuova convocazione con 19 giocatori: il salvataggio non si blocca, il messaggio avvisa
c.execute("DELETE FROM presenze_evento"); c.execute("DELETE FROM eventi_squadra"); c.commit()
at = b.nuovo(f, "pagina_squadra")
b.campo(at.multiselect, "Convocati").set_value(ids[:19])
b.bottone(at, "💾 Salva la convocazione").click().run()
assert not at.exception, at.exception
n_salvati = c.execute("SELECT COUNT(*) FROM presenze_evento WHERE stato = 'CONVOCATO'").fetchone()[0]
assert n_salvati == 19, n_salvati
print("salvataggio oltre il limite non bloccato OK")

# 3. Impostazioni → Squadre: si attiva Juniores e si cambia il limite della prima squadra
at = b.nuovo(f, "pagina_impostazioni")
b.vai(at, "impostazioni_scheda", "Squadre")
assert at.toggle(key="sq_att_PRIMA_SQUADRA").value is True and at.toggle(key="sq_att_JUNIORES").value is False
at.toggle(key="sq_att_JUNIORES").set_value(True)
at.number_input(key="sq_mg_JUNIORES").set_value(14)
at.number_input(key="sq_mg_PRIMA_SQUADRA").set_value(16)
at.button(key="squadre_salva").click().run()
assert not at.exception, at.exception
assert val("squadra_JUNIORES_attiva") == "1" and val("squadra_JUNIORES_max_giocatori") == "14" and val("squadra_PRIMA_SQUADRA_max_giocatori") == "16"
aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', 'Giovane Uno')").lastrowid
c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, gioca, stato) VALUES (?, 'TJ', 'JUNIORES', 1, 'ATTIVO')", [aid])
c.commit()
at = b.nuovo(f, "pagina_squadra")
assert "Juniores" in at.selectbox(key="sq_categoria").options, at.selectbox(key="sq_categoria").options
c.execute("UPDATE impostazioni SET valore = '0' WHERE chiave = 'squadra_JUNIORES_attiva'"); c.commit()
at = b.nuovo(f, "pagina_squadra")
assert "Juniores" not in at.selectbox(key="sq_categoria").options  # squadra disattivata: sparisce dalla scelta, i dati restano
assert c.execute("SELECT COUNT(*) FROM tesserati_calcio WHERE categoria = 'JUNIORES'").fetchone()[0] == 1
print("squadre attive e limiti per squadra OK")

# 5. Distinta da una convocazione di 19: avviso oltre il massimo di 18 (limite riportato a 18)
c.execute("UPDATE impostazioni SET valore = '18' WHERE chiave = 'squadra_PRIMA_SQUADRA_max_giocatori'"); c.commit()
at = b.nuovo(f, "pagina_distinte")
ev_dist = c.execute("SELECT id FROM eventi_squadra WHERE tipo = 'PARTITA' ORDER BY id DESC LIMIT 1").fetchone()[0]
at.session_state["dist_sel"] = "c%d" % ev_dist; at.run()
assert not at.exception, at.exception
assert any("Giocatori in distinta" in x.value for x in at.warning), [x.value for x in at.warning]
assert any("oltre il massimo di 18" in x.value for x in at.warning)
print("avviso nella distinta OK")

# 4. Nessuna squadra attiva: la pagina lo dice senza errori
c.execute("UPDATE impostazioni SET valore = '0' WHERE chiave LIKE 'squadra%attiva'"); c.commit()
at = b.nuovo(f, "pagina_squadra")
assert not at.exception and any("Nessuna squadra attiva" in i.value for i in at.info), [i.value for i in at.info]
print("TUTTO OK")
