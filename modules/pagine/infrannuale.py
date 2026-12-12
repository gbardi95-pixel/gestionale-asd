"""Scheda «Infrannuale»: avanzamento a una data, crediti e debiti aperti, posizione con l'ente."""
import datetime
import json
import pandas as pd
import streamlit as st
from modules import infrannuale, preventivo, quote, solleciti
from modules.pagine import comune
from modules.pagine.comune import (tabella, db_write, excel_da_fogli, parametri_esercizio, dati_quote, puo_salvare, crediti_residui,
    esercizio_corrente, saldi_conti_prima_del, leggi_impostazione, salva_impostazioni)

EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def scheda(chiave, periodo, df_conti, previsto, realizzato_al, stagione_quote, nome_periodo):
    """periodo: (inizio, fine); realizzato_al(data) -> {conto: importo}; stagione_quote: stagione di quote e posizione con l'ente."""
    inizio, fine = periodo
    oggi = datetime.date.today()
    data = st.date_input("Situazione alla data", value=min(max(oggi, inizio), fine), min_value=inizio, max_value=fine,
                         format="DD/MM/YYYY", key=f"inf_data_{chiave}")
    df = infrannuale.tabella(df_conti, previsto, realizzato_al(data))
    entrate, uscite = df[df["Tipo"] == "Entrata"], df[df["Tipo"] == "Uscita"]
    m1, m2, m3 = st.columns(3)
    m1.metric("Avanzo a oggi", solleciti.euro(entrate["Già incassato o pagato (€)"].sum() - uscite["Già incassato o pagato (€)"].sum()))
    m2.metric("Ancora da incassare (previsto)", solleciti.euro(entrate["Ancora da incassare o pagare (€)"].sum()))
    m3.metric("Ancora da spendere (previsto)", solleciti.euro(uscite["Ancora da incassare o pagare (€)"].sum()))
    if df.empty:
        st.info("Nessun importo previsto o registrato.")
    else:
        tabella(df, width="stretch", hide_index=True)
        st.caption("«Rispetto al previsto»: importo già registrato meno quello previsto. Per le entrate + è meglio del previsto; "
                   "per le uscite + vuol dire che si è speso più del previsto.")
    aperti = crediti_e_debiti(data, stagione_quote)
    st.markdown("#### Crediti e debiti aperti")
    st.caption("Quote, arretrati e sponsor sono la situazione di oggi; i debiti sono quelli in prima nota alla data scelta.")
    tabella(aperti, width="stretch", hide_index=True)
    if not df.empty:
        nome = f"Infrannuale {comune.NOME_SOCIETA} - {nome_periodo} al {data.strftime('%d/%m/%Y')}".replace("  ", " ")
        st.download_button("📥 Scarica l'infrannuale (.xlsx)", excel_da_fogli([("Avanzamento", df), ("Crediti e debiti", aperti)], nome),
                           file_name=f"infrannuale_{data.isoformat()}.xlsx", mime=EXCEL, key=f"inf_scarica_{chiave}")
    if leggi_impostazione("posizione_ente_attiva", "0") == "1":
        posizione_con_ente(stagione_quote)


def crediti_e_debiti(data, stagione_quote):
    ini_es, fin_es, es = esercizio_corrente()
    tesserati, versato = dati_quote(stagione_quote)
    sit = quote.situazione_quote(tesserati, parametri_esercizio(stagione_quote), versato)
    residuo = lambda tipo: float(crediti_residui(es, ini_es, fin_es, tipo)["residuo"].clip(lower=0).sum())
    debiti = -sum(v for c, v in saldi_conti_prima_del(data + datetime.timedelta(days=1)).items() if c.startswith("20."))
    return pd.DataFrame([
        {"Voce": f"Quote della stagione {stagione_quote} da incassare", "Importo (€)": round(float(sit["Da versare (€)"].clip(lower=0).sum()), 2)},
        {"Voce": "Quote arretrate da incassare", "Importo (€)": round(residuo("SOCIO"), 2)},
        {"Voce": "Sponsor da incassare", "Importo (€)": round(residuo("SPONSOR"), 2)},
        {"Voce": "Debiti da pagare (fornitori, IVA, collaboratori)", "Importo (€)": round(debiti, 2)},
    ])


def posizione_con_ente(stagione_quote):
    chiave = f"posizione_ente_{stagione_quote}"
    try:
        voci = json.loads(leggi_impostazione(chiave, "") or "[]")
    except ValueError:
        voci = []
    st.markdown(f"#### Posizione con l'ente — stagione {stagione_quote}")
    st.caption("Riporta le voci dell'estratto che manda l'ente (gli acconti con il segno meno): fanno fede le sue cifre.")
    riquadro = st.container()
    vista = pd.DataFrame({"Voce": [v["voce"] for v in voci], "Importo (€)": [float(v["importo"]) for v in voci],
                          "Stagione precedente": [bool(v.get("precedente")) for v in voci]})
    vista = vista.astype({"Voce": "object", "Importo (€)": "float", "Stagione precedente": "bool"})
    if puo_salvare():
        vista = st.data_editor(vista, key=f"ente_voci_{stagione_quote}", num_rows="dynamic", width="stretch", hide_index=True,
                               column_config={"Importo (€)": st.column_config.NumberColumn(format="%.2f"),
                                              "Stagione precedente": st.column_config.CheckboxColumn(default=False)})
    else:
        tabella(vista, width="stretch", hide_index=True)
    nuove = [{"voce": str(r[0] or "").strip(), "importo": round(float(r[1]), 2), "precedente": bool(r[2]) and not pd.isna(r[2])}
             for r in vista.itertuples(index=False) if not pd.isna(r[1])]
    costo = quote.costo_tesseramenti(dati_quote(stagione_quote)[0], parametri_esercizio(stagione_quote))
    calcolo = float(costo["Totale (€)"].sum()) + sum(v["importo"] for v in nuove if v["importo"] < 0)
    p = infrannuale.posizione_ente(nuove, calcolo)
    c1, c2, c3 = riquadro.columns(3)
    c1.metric("Ancora da versare", solleciti.euro(p["residuo"]))
    c2.metric("di cui di questa stagione", solleciti.euro(p["stagione"]))
    c3.metric("di cui di prima", solleciti.euro(p["precedenti"]))
    if nuove:
        st.caption(f"Solo come controllo: con tessere e parametri del gestionale resterebbero {solleciti.euro(calcolo)} "
                   f"(differenza {solleciti.euro(p['differenza_dal_calcolo'])}).")
    if puo_salvare() and st.button("💾 Salva l'estratto", key=f"ente_salva_{stagione_quote}"):
        with db_write() as w_conn:
            salva_impostazioni(w_conn, {chiave: json.dumps(nuove, ensure_ascii=False)})
        st.session_state.pop(f"ente_voci_{stagione_quote}", None)
        st.session_state["flash"] = "Posizione con l'ente salvata."
        st.rerun()
