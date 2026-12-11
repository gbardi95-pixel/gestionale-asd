"""Pagina «Parametri stagione»."""
from modules.pagine import comune
from modules.pagine.comune import tabella
import base64
import datetime
import pandas as pd
import streamlit as st
from modules import esercizio, quote, solleciti, stagione
from modules.pagine.comune import (CATEGORIE_LISTA, nome_squadra, db_write, leggi_df, get_conto_id, post_journal, leggi_impostazione,
    salva_impostazioni, puo_salvare, mese_inizio_esercizio, saldi_conti_prima_del, parametri_esercizio, dati_quote, crediti_residui, scheda_attiva,
    mese_inizio_stagione, stagioni_vicine,
    stagione_chiusa, chiudi_quote_stagione, esercizio_corrente)

# ---------------------------------------------------------
# 3. RICEVUTE ISTITUZIONALI (ART. 4 DPR 633/72)
# ---------------------------------------------------------
def pagina_parametri():
    st.subheader(":material/settings: Parametri della stagione: costi dei tesseramenti e quote")

    mese_ini_par = mese_inizio_stagione()
    if puo_salvare():
        with st.expander("📅 Inizio della stagione sportiva"):
            mese_scelto = st.selectbox("La stagione inizia il 1° di", list(range(1, 13)), index=mese_ini_par - 1,
                                       format_func=lambda m: esercizio.MESI[m - 1], key="mese_stagione")
            st.caption("Vale per quote, previsionale, statistiche e disciplina (es. settembre se si segue l'ente). "
                       "L'esercizio contabile si sceglie invece in Prima nota → Fine anno.")
            if st.button("💾 Salva l'inizio stagione", disabled=mese_scelto == mese_ini_par, key="mese_stagione_salva"):
                with db_write() as w_conn:
                    salva_impostazioni(w_conn, {"mese_inizio_stagione": str(mese_scelto)})
                st.session_state["flash"] = f"La stagione ora inizia a {esercizio.MESI[mese_scelto - 1].lower()}: controlla i parametri della stagione."
                st.rerun()
    if puo_salvare():
        with st.expander("🏛️ Posizione con l'ente (uso interno)"):
            ente_ora = leggi_impostazione("posizione_ente_attiva", "0") == "1"
            ente_scelta = st.toggle("Mostra la posizione con l'ente nell'infrannuale", value=ente_ora, key="ente_attiva")
            st.caption("Per confrontare il dovuto e il pagato con l'estratto che manda l'ente.")
            if ente_scelta != ente_ora:
                with db_write() as w_conn:
                    salva_impostazioni(w_conn, {"posizione_ente_attiva": "1" if ente_scelta else "0"})
                st.session_state["flash"] = "Posizione con l'ente " + ("attivata." if ente_scelta else "nascosta.")
                st.rerun()
    prec_par, cor_par, succ_par = stagioni_vicine()
    es_par = st.selectbox("Stagione", [succ_par, cor_par, prec_par], index=1, key="par_stagione")
    ini_par, fin_par, _ = stagione.periodo_da_etichetta(es_par, mese_ini_par)
    df_par = parametri_esercizio(es_par)

    if puo_salvare():
        with st.expander("🖼️ Logo dell'associazione (in cima al menu)"):
            logo_attuale = comune.logo_societa()
            if logo_attuale:
                st.image(logo_attuale, width=100)
            file_logo = st.file_uploader("Immagine del logo (PNG o JPG)", type=["png", "jpg", "jpeg"], key="logo_file")
            st.caption("Viene ridotta in automatico e salvata nel database, non nel codice. Si vede in cima al menu a ogni accesso.")
            c_logo1, c_logo2, _ = st.columns([1, 1, 2])
            if c_logo1.button("💾 Salva il logo", disabled=file_logo is None):
                try:
                    piccolo = comune.riduci_logo(file_logo.getvalue())
                except ValueError as errore_logo:
                    st.error(str(errore_logo))
                else:
                    with db_write() as w_conn:
                        salva_impostazioni(w_conn, {"societa_logo": base64.b64encode(piccolo).decode("ascii")})
                    st.session_state["flash"] = "Logo salvato."
                    st.rerun()
            if logo_attuale and c_logo2.button("Togli il logo"):
                with db_write() as w_conn:
                    salva_impostazioni(w_conn, {"societa_logo": ""})
                st.session_state["flash"] = "Logo tolto."
                st.rerun()

    if puo_salvare():
        with st.expander("🎨 Aspetto dei colori"):
            chiavi_asp = list(comune.NOMI_ASPETTO)
            attuale_asp = leggi_impostazione("aspetto_colori", comune.ASPETTO_PREDEFINITO)
            if attuale_asp not in chiavi_asp:
                attuale_asp = comune.ASPETTO_PREDEFINITO
            scelta_asp = st.radio("Colore delle icone e dei titoli del menu", chiavi_asp, index=chiavi_asp.index(attuale_asp),
                                  format_func=comune.NOMI_ASPETTO.get, key="aspetto_scelta")
            st.caption("Cambia solo i colori, non i dati. Vale per tutti gli utenti.")
            if st.button("💾 Salva l'aspetto", disabled=scelta_asp == attuale_asp):
                with db_write() as w_conn:
                    salva_impostazioni(w_conn, {"aspetto_colori": scelta_asp})
                st.session_state["flash"] = "Aspetto salvato."
                st.rerun()

    schede_tariffe = ["💶 Costi e quote", "📋 Situazione quote", "📣 Solleciti", "🏛️ Costo tesseramenti"]
    scheda_tariffe = scheda_attiva(schede_tariffe, "tariffe_scheda")

    if scheda_tariffe == schede_tariffe[0]:
        st.caption("Costo per la società = quanto si paga all'ente per ogni tesseramento. Quota richiesta = quanto la società chiede alla persona. "
                   "Chi ha una quota personalizzata nella sua scheda (sezione Soci) paga quella.")
        if df_par.empty:
            es_prec_par = stagione.precedente(es_par, mese_ini_par)
            df_prec_par = parametri_esercizio(es_prec_par)
            if not df_prec_par.empty and st.button(f"📋 Copia i valori della stagione {es_prec_par}"):
                with db_write() as w_conn:
                    for r in df_prec_par.itertuples():
                        w_conn.execute(
                            "INSERT INTO parametri_stagione (esercizio, voce, categoria, costo_societa, quota_richiesta) VALUES (?, ?, ?, ?, ?)",
                            [es_par, r.voce, r.categoria or "", float(r.costo_societa or 0), float(r.quota_richiesta or 0)])
                st.session_state["flash"] = f"Valori copiati dalla stagione {es_prec_par}: controllali."
                st.rerun()

        squadre = {quote.TUTTE: "Tutte le squadre"} | {c: nome_squadra(c) for c in CATEGORIE_LISTA}
        cat_par = st.selectbox("Valori per", list(squadre), format_func=squadre.get,
                               help="Imposta prima i valori per tutte le squadre; per una squadra con importi diversi sceglila qui e salva i suoi valori.")
        specifici = df_par[df_par["categoria"].fillna("") == cat_par] if not df_par.empty else df_par
        if cat_par != quote.TUTTE and specifici.empty:
            st.info(f"{squadre[cat_par]} usa i valori di «Tutte le squadre». Salva qui sotto per impostare importi diversi.")

        valori_par = {}
        intest = st.columns([3, 2, 2])
        intest[1].caption("Costo per la società (€)")
        intest[2].caption("Quota richiesta alla persona (€)")
        for codice, etichetta, ambito in quote.VOCI:
            per_persone = ambito == "PERSONA"
            if ambito == "SOCIETA" and cat_par != quote.TUTTE:
                continue
            riga = st.columns([3, 2, 2])
            riga[0].markdown(f"**{etichetta}**")
            kp = f"par_{es_par}_{cat_par}_{codice}"
            costo = riga[1].number_input("Costo", min_value=0.0, step=1.0, format="%.2f", key=kp + "_c", label_visibility="collapsed",
                                         value=quote.valore(df_par, codice, cat_par, "costo_societa"))
            quota_v = riga[2].number_input("Quota", min_value=0.0, step=5.0, format="%.2f", key=kp + "_q", label_visibility="collapsed",
                                           value=quote.valore(df_par, codice, cat_par, "quota_richiesta"), disabled=not per_persone)
            valori_par[codice] = (costo, quota_v if per_persone else 0.0)

        cs1, cs2 = st.columns(2)
        if cs1.button(f"💾 Salva valori ({squadre[cat_par]})", type="primary", key=f"par_salva_{es_par}_{cat_par}"):
            with db_write() as w_conn:
                for codice, (costo, quota_v) in valori_par.items():
                    # Per una squadra si salvano solo le voci diverse da «Tutte le squadre»: le altre seguono i valori generali
                    if cat_par != quote.TUTTE and (costo, quota_v) == (quote.valore(df_par, codice, quote.TUTTE, "costo_societa"),
                                                                       quote.valore(df_par, codice, quote.TUTTE, "quota_richiesta")):
                        w_conn.execute("DELETE FROM parametri_stagione WHERE esercizio = ? AND voce = ? AND categoria = ?", [es_par, codice, cat_par])
                        continue
                    w_conn.execute(
                        "INSERT INTO parametri_stagione (esercizio, voce, categoria, costo_societa, quota_richiesta) VALUES (?, ?, ?, ?, ?) "
                        "ON CONFLICT(esercizio, voce, categoria) DO UPDATE SET costo_societa = excluded.costo_societa, quota_richiesta = excluded.quota_richiesta",
                        [es_par, codice, cat_par, float(costo), float(quota_v)])
            st.session_state["flash"] = f"Parametri {es_par} salvati ({squadre[cat_par]})."
            st.rerun()
        if cat_par != quote.TUTTE and not specifici.empty and cs2.button("↩️ Usa i valori di tutte le squadre", key=f"par_reset_{es_par}_{cat_par}"):
            with db_write() as w_conn:
                w_conn.execute("DELETE FROM parametri_stagione WHERE esercizio = ? AND categoria = ?", [es_par, cat_par])
            st.session_state["flash"] = f"{squadre[cat_par]} torna a usare i valori di tutte le squadre."
            st.rerun()

    df_tess_par, df_vers_par = dati_quote(es_par)

    if scheda_tariffe == schede_tariffe[1]:
        df_sit = quote.situazione_quote(df_tess_par, df_par, df_vers_par)
        q1, q2, q3 = st.columns(3)
        q1.metric("Quote dovute", solleciti.euro(df_sit['Dovuto (€)'].sum()))
        q2.metric("Versate", solleciti.euro(df_sit['Versato (€)'].sum()))
        q3.metric("Da incassare", solleciti.euro(df_sit['Da versare (€)'].clip(lower=0).sum()))
        solo_da_pagare = st.checkbox("Mostra solo chi deve ancora pagare", value=False)
        vista_sit = df_sit[df_sit["Da versare (€)"] > 0] if solo_da_pagare else df_sit
        tabella(vista_sit.drop(columns=["anagrafica_id"]), width="stretch", hide_index=True)
        if stagione_chiusa(es_par):
            st.info(f"Quote della stagione {es_par} chiuse: chi doveva ancora è tra gli arretrati, in Ricevute.")
        if puo_salvare() and fin_par < datetime.date.today() and not df_sit.empty:
            st.caption("La stagione è finita: chiudendo le quote, chi deve ancora resta tra gli arretrati finché non paga. "
                       "Fallo prima di rendere inattivo chi lascia.")
            if st.button(f"📌 Chiudi le quote della stagione {es_par}", key="par_chiudi_quote"):
                with db_write() as w_conn:
                    rimasti = chiudi_quote_stagione(w_conn, es_par, list(zip(df_sit["anagrafica_id"], df_sit["Da versare (€)"])), datetime.date.today())
                st.session_state["flash"] = f"Quote {es_par} chiuse: {rimasti} persone con arretrati."
                st.rerun()
        st.caption(f"Tesserati attivi. Versato = ricevute della stagione {es_par} (dal {ini_par.strftime('%d/%m/%Y')} al "
                   f"{fin_par.strftime('%d/%m/%Y')}, salvo diversa competenza), escluse quelle che incassano quote precedenti.")

    if scheda_tariffe == schede_tariffe[2]:
        st.markdown(f"#### 📣 Solleciti per le quote della stagione {es_par}")
        st.caption("Per ognuno trovi il messaggio pronto: copialo con l'icona in alto a destra del riquadro, oppure aprilo "
                   "direttamente in WhatsApp o nella posta. Telefono ed email si inseriscono nella scheda della persona (Soci).")
        modello_soll = leggi_impostazione("testo_sollecito", solleciti.TESTO_PREDEFINITO)
        pagamento_soll = leggi_impostazione("istruzioni_pagamento", "")
        with st.expander("✏️ Testo del messaggio e istruzioni di pagamento"):
            with st.form("form_testo_sollecito"):
                nuovo_modello = st.text_area("Testo del messaggio", value=modello_soll, height=120)
                st.caption("Parole tra graffe sostituite in automatico: " +
                           "; ".join(f"{k} = {v}" for k, v in solleciti.SEGNAPOSTO.items()))
                nuovo_pagamento = st.text_input("Istruzioni di pagamento", value=pagamento_soll,
                                                placeholder="es. Puoi pagare con bonifico all'IBAN IT00 X000 0000 0000 0000 0000 000 o in contanti al campo")
                fs1, fs2 = st.columns(2)
                if fs1.form_submit_button("💾 Salva il testo"):
                    with db_write() as w_conn:
                        salva_impostazioni(w_conn, {"testo_sollecito": nuovo_modello.strip() or solleciti.TESTO_PREDEFINITO,
                                                    "istruzioni_pagamento": nuovo_pagamento.strip()})
                    st.session_state["flash"] = "Testo dei solleciti salvato."
                    st.rerun()
                if fs2.form_submit_button("↩️ Ripristina il testo predefinito"):
                    with db_write() as w_conn:
                        salva_impostazioni(w_conn, {"testo_sollecito": solleciti.TESTO_PREDEFINITO})
                    st.session_state["flash"] = "Ripristinato il testo predefinito dei solleciti."
                    st.rerun()

        ini_es_soll, fin_es_soll, es_soll = esercizio_corrente()
        df_arr_soll = crediti_residui(es_soll, ini_es_soll, fin_es_soll, "SOCIO")
        df_contatti_soll = leggi_df("SELECT id, telefono, email FROM anagrafiche")
        sit_soll = quote.situazione_quote(df_tess_par, df_par, df_vers_par)
        if stagione_chiusa(es_par):
            sit_soll = sit_soll.iloc[0:0]  # la quota di una stagione chiusa è già tra gli arretrati
        df_soll = solleciti.elenco(sit_soll, df_arr_soll, df_contatti_soll)
        if df_soll.empty:
            st.success("Nessuno deve pagare quote o arretrati. 🎉")
        else:
            s1, s2, s3 = st.columns(3)
            s1.metric("Persone da sollecitare", len(df_soll))
            s2.metric("Totale da incassare", solleciti.euro(df_soll["Totale (€)"].sum()))
            s3.metric("Senza telefono né email", int(((df_soll["Telefono"] == "") & (df_soll["Email"] == "")).sum()))
            tabella(df_soll.drop(columns=["anagrafica_id"]), width="stretch", hide_index=True)
            oggetto_soll = f"Quota stagione {es_par}" + (f" - {comune.NOME_SOCIETA}" if comune.NOME_SOCIETA else "")
            for _, r in df_soll.iterrows():
                testo_soll = solleciti.componi(modello_soll, r["Persona"], r["Quota (€)"], r["Arretrati (€)"], es_par, pagamento_soll, comune.NOME_SOCIETA)
                with st.container(border=True):
                    st.markdown(f"**{r['Persona']}** – {solleciti.euro(r['Totale (€)'])}")
                    st.code(testo_soll, language=None, wrap_lines=True)
                    w1, w2, _ = st.columns([1, 1, 2])
                    link_wa = solleciti.link_whatsapp(r["Telefono"], testo_soll)
                    link_mail = solleciti.link_email(r["Email"], oggetto_soll, testo_soll)
                    if link_wa:
                        w1.link_button("💬 WhatsApp", link_wa)
                    else:
                        w1.caption("Telefono mancante o non valido")
                    if link_mail:
                        w2.link_button("✉️ Email", link_mail)
                    else:
                        w2.caption("Email mancante")

    if scheda_tariffe == schede_tariffe[3]:
        df_costo = quote.costo_tesseramenti(df_tess_par, df_par)
        totale_costo = float(df_costo["Totale (€)"].sum()) if not df_costo.empty else 0.0
        st.metric(f"Totale dovuto all'ente per la stagione {es_par}", solleciti.euro(totale_costo))
        tabella(df_costo.drop(columns=["Conto"]), width="stretch", hide_index=True)
        st.caption("Calcolato sui tesserati attivi di oggi e sui costi dei parametri. Iscrizione e cauzione sono contate una volta "
                   "per ogni squadra con tesserati (escluso lo staff).")

        # Quattro gruppi con conti diversi: la cauzione è un deposito che tornerà indietro, non un costo
        gruppi_pag = [
            ("tess", "Tesseramenti", quote.CONTO_TESSERAMENTI),
            ("affil", "Affiliazione", quote.CONTO_VOCE["AFFILIAZIONE"]),
            ("iscr", "Iscrizione campionati", quote.CONTO_VOCE["ISCRIZIONE_CAMPIONATO"]),
            ("cauz", "Cauzioni campionati", quote.CONTO_VOCE["CAUZIONE"]),
        ]
        registrato = leggi_df(
            """
            SELECT p.codice, COALESCE(SUM(r.dare), 0) AS tot FROM righe_prima_nota r
            JOIN movimenti_prima_nota m ON m.id = r.movimento_id
            JOIN piano_dei_conti p ON p.id = r.sottoconto_id
            WHERE p.codice IN (?, ?, ?, ?) AND m.data_registrazione BETWEEN ? AND ? AND m.numero_documento NOT LIKE 'APERTURA%'
            GROUP BY p.codice
            """, [g[2] for g in gruppi_pag] + [str(ini_par), str(fin_par)])
        gia = {r.codice: float(r.tot) for r in registrato.itertuples()}
        dovuto_gruppo = {g[2]: float(df_costo.loc[df_costo["Conto"] == g[2], "Totale (€)"].sum()) for g in gruppi_pag}
        tabella(pd.DataFrame([{"Voce": nome, "Dovuto (€)": dovuto_gruppo[conto], "Già pagato nella stagione (€)": gia.get(conto, 0.0),
                                    "Da pagare (€)": round(dovuto_gruppo[conto] - gia.get(conto, 0.0), 2)} for _, nome, conto in gruppi_pag]),
                     width="stretch", hide_index=True)

        with st.form(f"paga_tesseramenti_{es_par}", clear_on_submit=True):
            st.markdown("**Registra un pagamento all'ente**")
            p1, p2 = st.columns(2)
            data_pag = p1.date_input("Data pagamento", format="DD/MM/YYYY")
            modo_pag = p2.selectbox("Pagato con", ["BONIFICO", "POS", "PAYPAL", "CONTANTI"])
            importi_pag = {}
            colonne_pag = st.columns(len(gruppi_pag))
            for col, (chiave, nome, conto) in zip(colonne_pag, gruppi_pag):
                importi_pag[conto] = col.number_input(f"{nome} (€)", min_value=0.0, step=10.0, key=f"pag_{es_par}_{chiave}",
                                                      value=max(round(dovuto_gruppo[conto] - gia.get(conto, 0.0), 2), 0.0))
            if st.form_submit_button("Registra in prima nota"):
                totale_pag = round(sum(importi_pag.values()), 2)
                if totale_pag <= 0:
                    st.error("Inserisci almeno un importo maggiore di zero.")
                else:
                    try:
                        with db_write() as w_conn:
                            righe_pag = [(get_conto_id(w_conn, conto), nome, float(importi_pag[conto]), 0.0)
                                         for _, nome, conto in gruppi_pag if importi_pag[conto] > 0]
                            acc_fin = get_conto_id(w_conn, {"BONIFICO": "10.01.001", "POS": "10.01.001", "PAYPAL": "10.01.003"}.get(modo_pag, "10.01.002"))
                            righe_pag.append((acc_fin, "Pagamento all'ente", 0.0, totale_pag))
                            post_journal(w_conn, data_pag, f"Ente {es_par}", f"Pagamento all'ente di tesseramento, stagione {es_par}", "ISTITUZIONALE", righe_pag)
                        st.session_state["flash"] = f"Pagamento di {solleciti.euro(totale_pag)} registrato in prima nota."
                        st.rerun()
                    except Exception as ex_pag:
                        st.error(f"Errore nella registrazione: {ex_pag}")

        # Cauzione restituita a fine campionato, eventualmente meno multe e sanzioni trattenute
        saldo_cauzioni = saldi_conti_prima_del(datetime.date.today() + datetime.timedelta(days=1)).get(quote.CONTO_VOCE["CAUZIONE"], 0.0)
        with st.expander(f"↩️ Restituzione cauzione (cauzioni versate ancora da recuperare: {solleciti.euro(saldo_cauzioni)})"):
            with st.form(f"restituzione_cauzione_{es_par}", clear_on_submit=True):
                r1, r2, r3, r4 = st.columns(4)
                data_rest = r1.date_input("Data", format="DD/MM/YYYY")
                rest = r2.number_input("Restituito (€)", min_value=0.0, step=10.0)
                trattenuto = r3.number_input("Trattenuto per multe/sanzioni (€)", min_value=0.0, step=10.0)
                modo_rest = r4.selectbox("Ricevuto su", ["BONIFICO", "PAYPAL", "CONTANTI"])
                if st.form_submit_button("Registra restituzione"):
                    totale_rest = round(rest + trattenuto, 2)
                    if totale_rest <= 0:
                        st.error("Inserisci l'importo restituito o trattenuto.")
                    else:
                        try:
                            with db_write() as w_conn:
                                righe_rest = []
                                if rest > 0:
                                    acc_fin = get_conto_id(w_conn, {"BONIFICO": "10.01.001", "PAYPAL": "10.01.003"}.get(modo_rest, "10.01.002"))
                                    righe_rest.append((acc_fin, "Cauzione restituita", float(rest), 0.0))
                                if trattenuto > 0:
                                    righe_rest.append((get_conto_id(w_conn, quote.CONTO_MULTE), "Multe e sanzioni trattenute dalla cauzione",
                                                       float(trattenuto), 0.0))
                                righe_rest.append((get_conto_id(w_conn, quote.CONTO_VOCE["CAUZIONE"]), "Chiusura cauzione", 0.0, totale_rest))
                                post_journal(w_conn, data_rest, "Cauzione", "Restituzione cauzione campionato", "ISTITUZIONALE", righe_rest)
                            st.session_state["flash"] = f"Restituzione cauzione registrata ({solleciti.euro(rest)} restituiti, {solleciti.euro(trattenuto)} trattenuti)."
                            st.rerun()
                        except Exception as ex_rest:
                            st.error(f"Errore nella registrazione: {ex_rest}")
