"""Pagina «Preventivo e consuntivo»."""
from modules.pagine import comune, previsionale, infrannuale
from modules.pagine.comune import tabella
import datetime
import pandas as pd
import streamlit as st
from modules import esercizio, preventivo, solleciti, stagione
from modules.pagine.comune import (db_write, leggi_df, excel_da_fogli, mese_inizio_esercizio, movimenti_costi_ricavi, parametri_esercizio,
    dati_quote, puo_salvare, scheda_attiva, stagione_sportiva,
    mese_inizio_stagione, previsionale_salvato)

def pagina_preventivo():
    st.subheader(":material/flag: Preventivo e consuntivo")
    vista_pv = st.radio("Vista", ["Esercizio", "Stagione"], horizontal=True, key="pv_vista",
                        help="Esercizio: per cassa, come il bilancio. Stagione: per competenza, per sapere quanto serve dagli sponsor.")
    if vista_pv == "Stagione":
        previsionale.vista_stagione()
        return
    st.caption("Indica quanto prevedi di incassare e spendere per ogni voce: l'app lo confronta con quanto registrato in prima nota."
               if puo_salvare() else "Il preventivo a confronto con quanto registrato in prima nota.")
    mese_ini_pv = mese_inizio_esercizio()
    oggi_pv = datetime.date.today()
    periodi_pv = {}
    for d in (oggi_pv + datetime.timedelta(days=366), oggi_pv):
        ini_v, fin_v, etich_v = esercizio.periodo_esercizio(d, mese_ini_pv)
        periodi_pv[etich_v] = (ini_v, fin_v)
    date_pv = leggi_df("SELECT DISTINCT data_registrazione FROM movimenti_prima_nota WHERE data_registrazione IS NOT NULL")
    for d in pd.to_datetime(date_pv["data_registrazione"], errors="coerce").dropna():
        ini_v, fin_v, etich_v = esercizio.periodo_esercizio(d.date(), mese_ini_pv)
        periodi_pv.setdefault(etich_v, (ini_v, fin_v))
    etich_oggi = esercizio.periodo_esercizio(oggi_pv, mese_ini_pv)[2]
    elenco_pv = sorted(periodi_pv, reverse=True)
    es_pv = st.selectbox("Esercizio", elenco_pv, index=elenco_pv.index(etich_oggi), key="pv_esercizio")
    ini_pv, fin_pv = periodi_pv[es_pv]
    st.caption(f"Dal {ini_pv.strftime('%d/%m/%Y')} al {fin_pv.strftime('%d/%m/%Y')}.")

    df_conti_pv = leggi_df("SELECT codice, nome, tipo FROM piano_dei_conti WHERE livello = 3 AND tipo IN ('RICAVO', 'COSTO') ORDER BY tipo DESC, codice")
    df_salvato = leggi_df("SELECT codice_conto, importo FROM preventivi WHERE esercizio = ?", [es_pv])
    salvato = {r.codice_conto: float(r.importo) for r in df_salvato.itertuples()}

    realizzato = preventivo.consuntivo(movimenti_costi_ricavi(ini_pv, fin_pv))
    chiave = f"pv_{es_pv}_"

    schede_preventivo = ["📊 Confronto", "✏️ Imposta il preventivo", "📈 Infrannuale"]
    visibili_pv = schede_preventivo if puo_salvare() else [schede_preventivo[0], schede_preventivo[2]]
    scheda_preventivo = scheda_attiva(visibili_pv, "preventivo_scheda")
    if scheda_preventivo == schede_preventivo[2]:
        infrannuale.scheda("esercizio", (ini_pv, fin_pv), df_conti_pv, salvato,
                           lambda data: preventivo.consuntivo(movimenti_costi_ricavi(ini_pv, data)),
                           stagione_sportiva(min(max(oggi_pv, ini_pv), fin_pv))[2], f"esercizio {es_pv}")

    if scheda_preventivo == schede_preventivo[1]:
        st.write("Puoi partire da una proposta e poi correggere gli importi. Niente viene salvato finché non premi «Salva il preventivo».")
        b1, b2 = st.columns(2)
        if b1.button("⚙️ Proponi dai parametri della stagione", key=chiave + "da_param",
                     help="Quote dovute dai tesserati attivi e costi di tesseramenti, affiliazione e iscrizione ai campionati."):
            df_tess_pv, _ = dati_quote(stagione_sportiva(ini_pv)[2])
            proposta = preventivo.proposta_da_parametri(df_tess_pv, parametri_esercizio(stagione_sportiva(ini_pv)[2]))
            if not proposta:
                st.warning(f"Nessun parametro impostato per l'esercizio {es_pv} (Impostazioni → Parametri stagione).")
            for codice, importo in proposta.items():
                st.session_state[chiave + codice] = float(importo)
        ini_prec, fin_prec, etich_prec = esercizio.esercizio_precedente(ini_pv, mese_ini_pv)
        if b2.button(f"📋 Copia il consuntivo dell'esercizio {etich_prec}", key=chiave + "da_prec"):
            cons_prec = preventivo.consuntivo(movimenti_costi_ricavi(ini_prec, fin_prec))
            if not cons_prec:
                st.warning(f"Nessun movimento registrato nell'esercizio {etich_prec}.")
            for codice, importo in cons_prec.items():
                st.session_state[chiave + codice] = max(float(importo), 0.0)

        if st.button("📅 Riprendi dalle stagioni", key=chiave + "da_stagioni",
                     help="Quello che resta della stagione precedente più quello che si prevede di muovere entro la fine dell'esercizio."):
            mese_st = mese_inizio_stagione()
            nuova_pv = stagione.periodo(fin_pv, mese_st)[2]
            vecchia_pv = stagione.precedente(nuova_pv, mese_st)
            if mese_st == mese_ini_pv:
                richieste = [nuova_pv]
                cassa = {c: t for c, (t, _) in previsionale_salvato(nuova_pv).items()}
            else:
                richieste = [vecchia_pv, nuova_pv]
                cassa = preventivo.cassa_esercizio(previsionale_salvato(vecchia_pv), previsionale_salvato(nuova_pv))
            mancanti = [s for s in richieste if not previsionale_salvato(s)]
            if mancanti:
                st.warning(f"Previsionale non ancora fatto per la stagione {', '.join(mancanti)}: la cifra proposta è parziale.")
            if cassa:
                for c in df_conti_pv.itertuples():
                    st.session_state[chiave + c.codice] = max(float(cassa.get(c.codice, 0.0)), 0.0)

        valori_pv = {}
        for tipo_pv, titolo_pv in (("RICAVO", "**Entrate previste**"), ("COSTO", "**Uscite previste**")):
            st.markdown(titolo_pv)
            conti_tipo = df_conti_pv[df_conti_pv["tipo"] == tipo_pv]
            colonne_pv = st.columns(2)
            for i, c in enumerate(conti_tipo.itertuples()):
                k = chiave + c.codice
                if k not in st.session_state:
                    st.session_state[k] = salvato.get(c.codice, 0.0)
                valori_pv[c.codice] = colonne_pv[i % 2].number_input(f"{c.codice} {c.nome} (€)", min_value=0.0, step=50.0, key=k)
        tot_e = sum(v for c, v in valori_pv.items() if c in set(df_conti_pv.loc[df_conti_pv["tipo"] == "RICAVO", "codice"]))
        tot_u = sum(valori_pv.values()) - tot_e
        st.info(f"Entrate previste {solleciti.euro(tot_e)} – uscite previste {solleciti.euro(tot_u)} = **avanzo previsto {solleciti.euro(tot_e - tot_u)}**")
        if st.button("💾 Salva il preventivo", key=chiave + "salva", type="primary"):
            try:
                with db_write() as w_conn:
                    w_conn.execute("DELETE FROM preventivi WHERE esercizio = ?", [es_pv])
                    for codice, importo in valori_pv.items():
                        if importo:
                            w_conn.execute("INSERT INTO preventivi (esercizio, codice_conto, importo) VALUES (?, ?, ?)", [es_pv, codice, float(importo)])
                for k in [k for k in st.session_state if str(k).startswith(chiave)]:
                    del st.session_state[k]
                st.session_state["flash"] = f"Preventivo {es_pv} salvato."
                st.rerun()
            except Exception as ex_pv:
                st.error(f"Errore nel salvataggio del preventivo: {ex_pv}")

    if scheda_preventivo == schede_preventivo[0]:
        df_conf = preventivo.confronto(df_conti_pv, salvato, realizzato)
        if not salvato:
            st.info(f"Il preventivo {es_pv} non è ancora impostato"
                    + (": compilalo nella scheda «✏️ Imposta il preventivo». Intanto qui sotto vedi solo il consuntivo."
                       if puo_salvare() else ": qui sotto vedi solo il consuntivo."))
        prev_e, prev_u, cons_e, cons_u = preventivo.totali(df_conf)
        p1, p2, p3 = st.columns(3)
        p1.metric("Entrate", solleciti.euro(cons_e), f"previste {solleciti.euro(prev_e)}", delta_color="off")
        p2.metric("Uscite", solleciti.euro(cons_u), f"previste {solleciti.euro(prev_u)}", delta_color="off")
        p3.metric("Avanzo / disavanzo", solleciti.euro(cons_e - cons_u), f"previsto {solleciti.euro(prev_e - prev_u)}", delta_color="off")
        if oggi_pv < ini_pv:
            st.caption("L'esercizio non è ancora iniziato.")
        elif oggi_pv <= fin_pv:
            trascorso = (oggi_pv - ini_pv).days + 1
            durata = (fin_pv - ini_pv).days + 1
            st.caption(f"Trascorso il {trascorso / durata * 100:.0f}% dell'esercizio: è normale che il consuntivo sia ancora più basso del preventivo.")
        tabella(df_conf, width="stretch", hide_index=True, placeholder="—")  # senza preventivo non c'è percentuale
        if not df_conf.empty:
            file_pv = excel_da_fogli([("Preventivo e consuntivo", df_conf)],
                                     f"Preventivo e consuntivo {comune.NOME_SOCIETA} - esercizio {es_pv}".replace("  ", " "))
            st.download_button(f"📥 Scarica preventivo e consuntivo {es_pv} (.xlsx)", file_pv,
                               file_name=f"preventivo_{es_pv.replace('/', '-')}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
