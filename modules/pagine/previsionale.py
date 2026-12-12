"""Vista «Stagione» di Preventivo e consuntivo: previsionale per competenza, confronto e competenza dei movimenti."""
import datetime
import pandas as pd
import streamlit as st
from modules import preventivo, solleciti, stagione
from modules.pagine import comune, infrannuale
from modules.pagine.comune import (tabella, db_write, leggi_df, excel_da_fogli, parametri_esercizio, dati_quote, puo_salvare,
    scheda_attiva, mese_inizio_stagione, mese_inizio_esercizio, stagioni_vicine, movimenti_stagione, previsionale_salvato,
    documenti_da_confermare, documenti_della_stagione, salva_competenza)

EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def conti_costi_ricavi():
    return leggi_df("SELECT codice, nome, tipo FROM piano_dei_conti WHERE livello = 3 AND tipo IN ('RICAVO', 'COSTO') ORDER BY tipo DESC, codice")


def vista_stagione():
    prec, cor, succ = stagioni_vicine()
    mese = mese_inizio_stagione()
    sel = st.selectbox("Stagione", [succ, cor, prec], index=1, key="pv_stagione")
    inizio, fine, _ = stagione.periodo_da_etichetta(sel, mese)
    entro = stagione.fine_primo_esercizio(sel, mese, mese_inizio_esercizio())
    st.caption(f"Dal {inizio.strftime('%d/%m/%Y')} al {fine.strftime('%d/%m/%Y')}, per competenza.")
    df_conti = conti_costi_ricavi()
    salvato = previsionale_salvato(sel)

    schede_previsionale = ["📊 Confronto", "✏️ Imposta il previsionale", "🗂️ Competenza", "📈 Infrannuale"]
    visibili = schede_previsionale if puo_salvare() else [schede_previsionale[0], schede_previsionale[3]]
    scheda = scheda_attiva(visibili, "previsionale_scheda")
    if scheda == schede_previsionale[3]:
        infrannuale.scheda("stagione", (inizio, fine), df_conti, {c: t for c, (t, _) in salvato.items()},
                           lambda data: preventivo.consuntivo(movimenti_stagione(sel, data)), sel, f"stagione {sel}")
    elif scheda == schede_previsionale[1]:
        imposta(sel, mese, entro, df_conti, salvato)
    elif scheda == schede_previsionale[2]:
        competenza(sel)
    else:
        confronto(sel, df_conti, salvato)


def imposta(sel, mese, entro, df_conti, salvato):
    chiave = f"st_{sel}_"
    testo_entro = f"di cui entro il {entro.strftime('%d/%m')}" if entro else None
    st.write("Parti da una proposta e correggi. Niente viene salvato finché non premi «Salva il previsionale».")
    b1, b2 = st.columns(2)

    def proponi(valori):
        for codice, (totale, parte) in valori.items():
            st.session_state[chiave + codice + "_t"] = max(float(totale), 0.0)
            st.session_state[chiave + codice + "_e"] = max(min(float(parte), float(totale)), 0.0)

    if b1.button("⚙️ Proponi dai parametri della stagione", key=chiave + "da_param"):
        proposta = preventivo.proposta_da_parametri(dati_quote(sel)[0], parametri_esercizio(sel))
        if not proposta:
            st.warning(f"Nessun parametro impostato per la stagione {sel} (Impostazioni → Parametri stagione).")
        proponi({c: (v, v) for c, v in proposta.items()})
    prima = stagione.precedente(sel, mese)
    if b2.button(f"📋 Copia il realizzato della stagione {prima}", key=chiave + "da_prec"):
        tutto = preventivo.consuntivo(movimenti_stagione(prima))
        limite = stagione.fine_primo_esercizio(prima, mese, mese_inizio_esercizio())
        parte = preventivo.consuntivo(movimenti_stagione(prima, limite)) if limite else tutto
        if not tutto:
            st.warning(f"Nessun movimento di competenza della stagione {prima}.")
        proponi({c: (v, parte.get(c, 0.0)) for c, v in tutto.items()})

    valori = {}
    for tipo, titolo in (("RICAVO", "**Entrate previste**"), ("COSTO", "**Uscite previste**")):
        st.markdown(titolo)
        for c in df_conti[df_conti["tipo"] == tipo].itertuples():
            kt, ke = chiave + c.codice + "_t", chiave + c.codice + "_e"
            st.session_state.setdefault(kt, salvato.get(c.codice, (0.0, 0.0))[0])
            if entro:
                st.session_state.setdefault(ke, salvato.get(c.codice, (0.0, 0.0))[1])
                col1, col2 = st.columns([3, 2])
                totale = col1.number_input(f"{c.codice} {c.nome} (€)", min_value=0.0, step=50.0, key=kt)
                valori[c.codice] = (totale, col2.number_input(testo_entro + " (€)", min_value=0.0, step=50.0, key=ke))
            else:
                totale = st.number_input(f"{c.codice} {c.nome} (€)", min_value=0.0, step=50.0, key=kt)
                valori[c.codice] = (totale, totale)
    tipi = dict(zip(df_conti["codice"], df_conti["tipo"]))
    totali = {c: t for c, (t, _) in valori.items()}
    serve = preventivo.da_trovare_sponsor(totali, tipi)
    st.info(f"**Soldi da trovare con gli sponsor: {solleciti.euro(max(serve, 0))}** (sponsorizzazioni già previste: "
            f"{solleciti.euro(totali.get(preventivo.CONTO_SPONSOR, 0))}). La cassa già disponibile non è contata.")
    if st.button("💾 Salva il previsionale", key=chiave + "salva", type="primary"):
        errati = preventivo.errori_previsionale(valori)
        if errati:
            st.error(f"La parte «{testo_entro}» supera il totale per: {', '.join(errati)}. Non ho salvato.")
            return
        with db_write() as w_conn:
            w_conn.execute("DELETE FROM preventivi_stagione WHERE stagione = ?", [sel])
            for codice, (totale, parte) in valori.items():
                if totale:
                    w_conn.execute("INSERT INTO preventivi_stagione (stagione, codice_conto, totale, entro) VALUES (?, ?, ?, ?)",
                                   [sel, codice, float(totale), float(parte)])
        for k in [k for k in st.session_state if str(k).startswith(chiave)]:
            del st.session_state[k]
        st.session_state["flash"] = f"Previsionale {sel} salvato."
        st.rerun()


def confronto(sel, df_conti, salvato):
    previsto = {c: t for c, (t, _) in salvato.items()}
    realizzato = preventivo.consuntivo(movimenti_stagione(sel))
    df = preventivo.confronto(df_conti, previsto, realizzato)
    if not salvato:
        st.info(f"Il previsionale {sel} non è ancora impostato: qui sotto vedi solo quanto registrato.")
    prev_e, prev_u, cons_e, cons_u = preventivo.totali(df)
    p1, p2, p3 = st.columns(3)
    p1.metric("Entrate", solleciti.euro(cons_e), f"previste {solleciti.euro(prev_e)}", delta_color="off")
    p2.metric("Uscite", solleciti.euro(cons_u), f"previste {solleciti.euro(prev_u)}", delta_color="off")
    p3.metric("Avanzo / disavanzo", solleciti.euro(cons_e - cons_u), f"previsto {solleciti.euro(prev_e - prev_u)}", delta_color="off")
    if salvato:
        tipi = dict(zip(df_conti["codice"], df_conti["tipo"]))
        st.markdown(f"**Da trovare con gli sponsor: {solleciti.euro(max(preventivo.da_trovare_sponsor(previsto, tipi), 0))}** — "
                    f"previsti {solleciti.euro(previsto.get(preventivo.CONTO_SPONSOR, 0))}, "
                    f"registrati {solleciti.euro(realizzato.get(preventivo.CONTO_SPONSOR, 0))}.")
    tabella(df, width="stretch", hide_index=True)
    if not df.empty:
        nome = f"Previsionale {comune.NOME_SOCIETA} - stagione {sel}".replace("  ", " ")
        st.download_button(f"📥 Scarica il previsionale {sel} (.xlsx)", excel_da_fogli([("Previsionale", df)], nome),
                           file_name=f"previsionale_{sel.replace('/', '-')}.xlsx", mime=EXCEL)


def competenza(sel):
    st.write("Di solito la stagione di competenza è quella della data. Cambiala per ciò che è stato pagato o incassato per un'altra stagione.")
    scelte_possibili = stagioni_vicine()
    mese = mese_inizio_stagione()
    for titolo, df, chiave, tutte in (
            ("Da confermare (due mesi prima dell'inizio stagione)", documenti_da_confermare(sel), "conf", True),
            ("Movimenti della stagione", documenti_della_stagione(sel), "tutti", False)):
        st.markdown(f"**{titolo}**")
        if df.empty:
            st.caption("Nessuno.")
            continue
        attuali = [stagione.di(r.data_registrazione, r.stagione_competenza, mese) for r in df.itertuples()]
        vista = pd.DataFrame({"Data": pd.to_datetime(df["data_registrazione"], errors="coerce"), "Causale": df["causale"],
                              "Importo (€)": df["importo"], "Stagione": attuali})
        modificata = st.data_editor(
            vista, key=f"comp_{chiave}_{sel}", width="stretch", hide_index=True, disabled=["Data", "Causale", "Importo (€)"],
            column_config={"Data": st.column_config.DateColumn(format="DD/MM/YYYY"),
                           "Stagione": st.column_config.SelectboxColumn(options=sorted(set(scelte_possibili + attuali)), required=True)})
        if st.button("💾 Conferma queste stagioni" if tutte else "💾 Salva le modifiche", key=f"comp_salva_{chiave}_{sel}"):
            scelte = {int(i): nuova for i, vecchia, nuova in zip(df["id"], attuali, modificata["Stagione"]) if tutte or nuova != vecchia}
            if scelte:
                with db_write() as w_conn:
                    salva_competenza(w_conn, scelte)
                st.session_state["flash"] = f"Competenza aggiornata per {len(scelte)} movimenti."
                st.rerun()
            else:
                st.info("Non hai cambiato nulla.")
