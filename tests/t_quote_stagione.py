"""Le quote seguono la stagione: valgono anche dopo il 31/12 e rispettano la stagione di competenza."""
import datetime
import base_test as b

f = b.prepara("quote_stagione")
b.nuovo(f, "pagina_parametri")
import streamlit as st
from modules.pagine import comune

c = b.db()
aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', 'Persona Prova')").lastrowid
c.execute("INSERT INTO tesserati_calcio (anagrafica_id, categoria, tipo_tessera, gioca, stato) VALUES (?, 'PRIMA_SQUADRA', 'A', 1, 'ATTIVO')", [aid])
ricevuta = lambda n, data, imp, comp=None, pregresso=0: c.execute(
    "INSERT INTO ricevute_istituzionali (numero_ricevuta, data_emissione, anagrafica_id, causale, importo, modalita_pagamento, "
    "credito_pregresso, stagione_competenza) VALUES (?, ?, ?, 'Quota Associativa Annua - x', ?, 'BONIFICO', ?, ?)",
    [n, data, aid, imp, pregresso, comp])
ricevuta("1/2026", "2026-12-10", 20)                    # dalla data: 2026/27
ricevuta("2/2026", "2026-06-20", 5, "2026/27")          # pagata prima, ma per la stagione nuova
ricevuta("3/2027", "2027-01-15", 7)                     # dopo il 31/12, stessa stagione
ricevuta("4/2027", "2027-01-16", 100, pregresso=1)      # arretrato: non conta
c.commit()
st.cache_data.clear()


def versato(etichetta):
    df = comune.dati_quote(etichetta)[1]
    return float(df["versato"].sum()) if not df.empty else 0.0


assert versato("2026/27") == 32, versato("2026/27")
assert versato("2025/26") == 0

# la ricevuta emessa con una competenza la scrive anche sul movimento di prima nota
with comune.db_write() as w:
    comune.emetti_ricevuta(w, "5/2026", datetime.date(2026, 6, 25), aid, "Quota Associativa Annua", "x", 10, "BONIFICO",
                           competenza="2026/27", nome_socio="Persona Prova")
assert c.execute("SELECT stagione_competenza FROM ricevute_istituzionali WHERE numero_ricevuta = '5/2026'").fetchone()[0] == "2026/27"
assert c.execute("SELECT stagione_competenza FROM movimenti_prima_nota WHERE numero_documento = '5/2026'").fetchone()[0] == "2026/27"
st.cache_data.clear()
assert versato("2026/27") == 42

# la divisione quota/erogazione guarda quanto manca nella stagione
c.execute("INSERT INTO parametri_stagione (esercizio, voce, categoria, quota_richiesta) VALUES ('2026/27', 'ATLETA', '', 50)")
c.commit()
st.cache_data.clear()
quota, erogazione, _ = comune.dividi_incasso(aid, datetime.date(2027, 2, 1), "6/2027", "Quota Associativa Annua", 20, False, True)
assert (quota, erogazione) == (8, 12), (quota, erogazione)

# pagine: i parametri si salvano con l'etichetta della stagione e le altre si aprono
oggi = comune.stagione_sportiva()[2]
at = b.nuovo(f, "pagina_parametri")
at.button(key=f"par_salva_{oggi}_").click().run()
assert not at.exception, at.exception
assert c.execute("SELECT COUNT(*) FROM parametri_stagione WHERE esercizio = ?", [oggi]).fetchone()[0] > 0
for pagina in ("pagina_ricevute", "pagina_tesseramento", "pagina_dashboard", "pagina_preventivo"):
    b.nuovo(f, pagina)
# il mese di inizio della stagione si sceglie dai Parametri
at = b.nuovo(f, "pagina_impostazioni")
b.vai(at, "impostazioni_scheda", "Stagione")
at.selectbox(key="mese_stagione").set_value(9)
at.button(key="mese_stagione_salva").click().run()
assert not at.exception, at.exception
assert c.execute("SELECT valore FROM impostazioni WHERE chiave = 'mese_inizio_stagione'").fetchone()[0] == "9"
print("OK")
