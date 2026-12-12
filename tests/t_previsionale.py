"""Previsionale di stagione, cassa dell'esercizio e correzione della stagione di competenza."""
import datetime
import base_test as b

f = b.prepara("previsionale")
b.nuovo(f, "pagina_parametri")
import streamlit as st
from modules import preventivo, stagione
from modules.pagine import comune

# calcoli
assert preventivo.cassa_esercizio({"a": (300, 100)}, {"a": (500, 200)}) == {"a": 400.0}
assert preventivo.cassa_esercizio(None, {"a": (500, 200), "b": (50, 0)}) == {"a": 200.0}
assert preventivo.da_trovare_sponsor({"50.02.001": 500, "50.01.004": 400, "40.01.006": 1000},
                                     {"50.02.001": "RICAVO", "50.01.004": "RICAVO", "40.01.006": "COSTO"}) == 600.0
assert preventivo.errori_previsionale({"a": (500, 600), "b": (500, 500)}) == ["a"]

c = b.db()
conto = lambda cod: c.execute("SELECT id FROM piano_dei_conti WHERE codice = ?", [cod]).fetchone()[0]


def movimento(data, cod, importo, comp=None):
    m = c.execute("INSERT INTO movimenti_prima_nota (data_registrazione, numero_documento, causale, stagione_competenza) VALUES (?, 'P', 'Prova', ?)",
                  [data, comp]).lastrowid
    c.execute("INSERT INTO righe_prima_nota (movimento_id, sottoconto_id, dare, avere) VALUES (?, ?, ?, 0), (?, ?, 0, ?)",
              [m, conto(cod), importo, m, conto("10.01.001"), importo])
    c.commit()
    return m


c.execute("INSERT INTO impostazioni (chiave, valore) VALUES ('mese_inizio_stagione', '9')")
movimento("2026-10-01", "40.01.006", 100)
movimento("2027-02-01", "40.01.006", 50)
agosto = movimento("2026-08-20", "40.01.006", 7)
movimento("2026-10-02", "40.01.006", 9, "2025/26")   # costo della stagione precedente pagato ora
c.commit()
st.cache_data.clear()
somma = lambda df: float((df["dare"] - df["avere"]).sum()) if not df.empty else 0.0
assert somma(comune.movimenti_stagione("2026/27")) == 150
assert somma(comune.movimenti_stagione("2026/27", datetime.date(2026, 12, 31))) == 100
assert somma(comune.movimenti_stagione("2025/26")) == 16

# pagina: previsionale di stagione salvato e riletto
S = comune.stagione_sportiva()[2]
at = b.nuovo(f, "pagina_preventivo")
at.radio(key="pv_vista").set_value("Stagione").run()
b.vai(at, "previsionale_scheda", "Imposta il previsionale")
at.selectbox(key="pv_stagione").set_value("2026/27").run()
at.number_input(key="st_2026/27_40.01.006_t").set_value(500.0)
at.number_input(key="st_2026/27_40.01.006_e").set_value(600.0)
at.button(key="st_2026/27_salva").click().run()
assert at.error and c.execute("SELECT COUNT(*) FROM preventivi_stagione").fetchone()[0] == 0
at.number_input(key="st_2026/27_40.01.006_e").set_value(200.0)
at.button(key="st_2026/27_salva").click().run()
assert not at.exception, at.exception
assert c.execute("SELECT totale, entro FROM preventivi_stagione WHERE stagione = '2026/27' AND codice_conto = '40.01.006'").fetchone() == (500.0, 200.0)

# vista Esercizio: «Riprendi dalle stagioni» propone «dopo» della precedente + «entro» di quella che inizia
c.execute("INSERT INTO preventivi_stagione VALUES ('2025/26', '40.01.006', 300, 100)")
c.execute("INSERT INTO preventivi (esercizio, codice_conto, importo) VALUES ('2026', '40.01.006', 111)")
c.commit()
at = b.nuovo(f, "pagina_preventivo")
b.vai(at, "preventivo_scheda", "Imposta il preventivo")
at.selectbox(key="pv_esercizio").set_value("2026").run()
assert at.number_input(key="pv_2026_40.01.006").value == 111      # il preventivo salvato non cambia da solo
at.button(key="pv_2026_da_stagioni").click().run()
assert not at.exception, at.exception
assert at.number_input(key="pv_2026_40.01.006").value == 400
assert c.execute("SELECT importo FROM preventivi WHERE esercizio = '2026'").fetchone()[0] == 111

# correzione della competenza di un movimento (prima i due mesi prima dell'inizio stagione)
da_confermare = comune.documenti_da_confermare("2026/27")
assert int(agosto) in set(da_confermare["id"]), da_confermare
with comune.db_write() as w:
    comune.salva_competenza(w, {int(agosto): "2026/27"})
st.cache_data.clear()
assert somma(comune.movimenti_stagione("2026/27")) == 157
assert int(agosto) not in set(comune.documenti_da_confermare("2026/27")["id"])

# sola lettura: nessun pulsante per salvare
st.cache_data.clear()
at = b.nuovo(f, "pagina_preventivo")
at.session_state["utente"] = {"username": "lettore", "ruolo": "LETTURA", "nome": "Lettore"}
at.run()
assert not at.exception, at.exception
print("OK")
