"""Impostazioni generali: dati dell'associazione, stagione ed esercizio, aspetto e funzioni in una pagina."""
import base_test as b

f = b.prepara("impostazioni")
b.nuovo(f, "pagina_parametri")
c = b.db()
val = lambda k: (c.execute("SELECT valore FROM impostazioni WHERE chiave = ?", [k]).fetchone() or [None])[0]

at = b.nuovo(f, "pagina_impostazioni")
[x for x in at.text_input if x.label == "Codice fiscale"][0].set_value("91000000000")
[x for x in at.text_input if x.label.startswith("Nome della società nei comunicati")][0].set_value("ASD ROSSA")
b.bottone(at, "💾 Salva i dati dell'associazione").click().run()
assert not at.exception, at.exception
assert val("societa_cf") == "91000000000" and val("nome_nei_comunicati") == "ASD ROSSA"

b.vai(at, "impostazioni_scheda", "Stagione")
at.selectbox(key="mese_stagione").set_value(9)
at.button(key="mese_stagione_salva").click().run()
assert val("mese_inizio_stagione") == "9"
b.campo(at.selectbox, "L'esercizio sociale inizia a").set_value("Luglio").run()
b.bottone(at, "💾 Salva inizio esercizio").click().run()
assert val("mese_inizio_esercizio") == "7"

b.vai(at, "impostazioni_scheda", "Aspetto")
at.toggle(key="ente_attiva").set_value(True).run()
assert val("posizione_ente_attiva") == "1"
at.radio(key="aspetto_scelta").set_value("grigio").run()
b.bottone(at, "💾 Salva l'aspetto").click().run()
assert val("aspetto_colori") == "grigio"

# nelle vecchie pagine non si modifica più
at = b.nuovo(f, "pagina_parametri")
assert not [x for x in at.selectbox if x.key == "mese_stagione"] and not at.toggle
at = b.nuovo(f, "pagina_ricevute")
assert not [x for x in at.text_input if x.label == "Codice fiscale"]
at = b.nuovo(f, "pagina_prima_nota")
at.session_state["pn_sezione"] = "anno"
b.vai(at, "pn_anno_scheda", "Apertura")
assert "L'esercizio sociale inizia a" not in [x.label for x in at.selectbox]
from modules import utenti
for pagina in ("impostazioni", "modelli-messaggi"):
    assert utenti.pagina_permessa("SEGRETERIA", pagina)
    assert not utenti.pagina_permessa("ALLENATORE", pagina) and not utenti.pagina_permessa("CONSULTAZIONE", pagina)
print("OK")
