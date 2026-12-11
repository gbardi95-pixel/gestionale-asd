"""Chiusura delle quote di una stagione: gli arretrati restano finché non sono incassati."""
import datetime
import base_test as b

f = b.prepara("arretrati")
b.nuovo(f, "pagina_parametri")
import streamlit as st
from modules.pagine import comune

c = b.db()
persona = lambda nome: c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', ?)", [nome]).lastrowid
uno, due = persona("Persona Uno"), persona("Persona Due")
c.commit()


def residui(etichetta):
    st.cache_data.clear()
    anno = int(etichetta)
    df = comune.crediti_residui(etichetta, datetime.date(anno, 1, 1), datetime.date(anno, 12, 31), "SOCIO")
    return {int(r.anagrafica_id): float(r.residuo) for r in df.itertuples()}


def chiudi(righe, data):
    with comune.db_write() as w:
        return comune.chiudi_quote_stagione(w, "2025/26", righe, data)


assert chiudi([(uno, 30), (due, 0)], datetime.date(2026, 9, 2)) == 1
assert chiudi([(uno, 30)], datetime.date(2026, 9, 20)) == 1          # premuto due volte: non raddoppia
assert c.execute("SELECT COUNT(*), SUM(importo), MIN(data_chiusura) FROM arretrati_stagione").fetchone() == (1, 30.0, "2026-09-02")
assert residui("2026") == {uno: 30.0}
assert residui("2027") == {uno: 30.0}                                 # anno nuovo senza apertura: non sparisce

c.execute("INSERT INTO ricevute_istituzionali (numero_ricevuta, data_emissione, anagrafica_id, causale, importo, modalita_pagamento, "
          "credito_pregresso) VALUES ('1/2027', '2027-02-01', ?, 'Quota', 30, 'BONIFICO', 1)", [uno])
c.commit()
assert residui("2027").get(uno, 0) == 0 and residui("2026") == {uno: 30.0}
assert residui("2028").get(uno, 0) == 0                               # incassato: non ricompare

# con la scrittura di apertura dell'anno nuovo (che riporta il credito) non si conta due volte
c.execute("INSERT INTO aperture_esercizio (esercizio, data_apertura) VALUES ('2027', '2027-01-01')")
c.execute("INSERT INTO crediti_apertura (esercizio, anagrafica_id, tipo, importo) VALUES ('2027', ?, 'SOCIO', 30)", [uno])
c.commit()
assert residui("2027").get(uno, 0) == 0
st.cache_data.clear()
assert comune.stagione_chiusa("2025/26") and not comune.stagione_chiusa("2026/27")

# dai Parametri si chiude solo una stagione finita
oggi = comune.stagione_sportiva()[2]
mese = comune.mese_inizio_stagione()
from modules import stagione
at = b.nuovo(f, "pagina_parametri")
b.vai(at, "tariffe_scheda", "Situazione quote")
assert not [x for x in at.button if x.label.startswith("📌 Chiudi le quote")]
at.selectbox(key="par_stagione").set_value(stagione.precedente(oggi, mese)).run()
assert not at.exception, at.exception
print("OK")
