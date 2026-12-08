"""Pagina «Prima nota e rendiconto»."""
from modules.pagine import comune
import datetime
import pandas as pd
import streamlit as st
from modules import esercizio, estratti, f24, preventivo, rendiconto_pdf, solleciti, utenti
from modules.pagine.comune import (utente_corrente, etichetta_utente, pagina_corrente, db_write, leggi_df, get_conto_id, valore_pulito,
    post_journal, mese_inizio_esercizio, esercizio_corrente, saldi_conti_prima_del, movimenti_costi_ricavi, crediti_residui,
    ripristina_scelta, puo_salvare, scheda_attiva, CONTI_PAGAMENTO_SPESE, registra_pagamento_spesa)

ETICHETTE_ATTIVITA = {"ISTITUZIONALE": "Istituzionale (soci e attività sportiva)", "COMMERCIALE_398": "Commerciale (sponsor e pubblicità)"}

# ---------------------------------------------------------
# 7. PRIMA NOTA & RENDICONTO ASD
# ---------------------------------------------------------
def moduli_prima_nota():
    """Nuova registrazione, correzione o eliminazione e pagamento di una spesa."""
    with st.expander("➕ Nuova registrazione manuale", expanded=True):
        df_pdc = leggi_df("SELECT id, codice || ' - ' || nome as conto FROM piano_dei_conti WHERE livello = 3 ORDER BY codice")

        pdc_dict = {row["conto"]: int(row["id"]) for _, row in df_pdc.iterrows()}

        scelte_rm = ["💸 Spesa pagata", "💰 Incasso", "🔁 Spostamento tra banca, cassa e PayPal", "📐 Altro (conti DARE e AVERE)"]
        ripristina_scelta("pn_rm_tipo", scelte_rm[0])
        tipo_rm = st.segmented_control("Cosa vuoi registrare?", scelte_rm, key="pn_rm_tipo") or scelte_rm[0]
        st.session_state["pn_rm_tipo__u"] = tipo_rm
        LIQUIDI_RM = {"Banca": "10.01.001", "Cassa contanti": "10.01.002", "PayPal": "10.01.003"}
        id_liquidi = {nome: int(df_pdc.loc[df_pdc["conto"].str.startswith(cod), "id"].iloc[0]) for nome, cod in LIQUIDI_RM.items()
                      if df_pdc["conto"].str.startswith(cod).any()}
        if not tipo_rm.startswith("📐"):
            costi_ricavi = leggi_df("SELECT id, codice || ' - ' || nome AS conto FROM piano_dei_conti WHERE livello = 3 AND tipo = ? ORDER BY codice",
                                    ["RICAVO" if tipo_rm.startswith("💰") else "COSTO"])
            with st.form(f"pn_rm_{scelte_rm.index(tipo_rm)}", clear_on_submit=True):
                g1, g2, g3 = st.columns(3)
                data_g = g1.date_input("Data", format="DD/MM/YYYY")
                importo_g = g2.number_input("Importo (€)", min_value=0.01, step=10.0)
                doc_g = g3.text_input("Documento / riferimento", value="Scontrino" if tipo_rm.startswith("💸") else "")
                descr_g = st.text_input("Descrizione", placeholder="Es. acquisto palloni, affitto campo, quota incassata in contanti…")
                if tipo_rm.startswith("🔁"):
                    h1, h2 = st.columns(2)
                    da_g = h1.selectbox("Da (esce)", list(id_liquidi), key="pn_rm_da")
                    a_g = h2.selectbox("A (entra)", [n for n in id_liquidi if n != da_g] or list(id_liquidi), key="pn_rm_a")
                    conto_g = None
                else:
                    h1, h2 = st.columns(2)
                    conto_g = h1.selectbox("Tipo di spesa" if tipo_rm.startswith("💸") else "Tipo di entrata", list(costi_ricavi["conto"]), index=None,
                                           placeholder="Scrivi per cercare", key="pn_rm_conto")
                    liquido_g = h2.selectbox("Pagata con" if tipo_rm.startswith("💸") else "Incassato su", list(id_liquidi), key="pn_rm_liq")
                ambito_g = st.selectbox("Tipo di attività", list(ETICHETTE_ATTIVITA), format_func=ETICHETTE_ATTIVITA.get, key="pn_rm_ambito",
                                        help="Istituzionale: attività dei soci (quote, spese sportive). Commerciale: sponsorizzazioni e pubblicità (regime 398/91).")
                if st.form_submit_button("Salva la registrazione"):
                    if tipo_rm.startswith("🔁"):
                        if da_g == a_g:
                            st.error("Scegli due conti diversi.")
                            st.stop()
                        righe_g = [(id_liquidi[a_g], descr_g.strip() or "Spostamento", float(importo_g), 0.0), (id_liquidi[da_g], descr_g.strip() or "Spostamento", 0.0, float(importo_g))]
                        causale_g = descr_g.strip() or f"Spostamento da {da_g} a {a_g}"
                    else:
                        if conto_g is None:
                            st.error("Scegli il tipo di " + ("spesa." if tipo_rm.startswith("💸") else "entrata."))
                            st.stop()
                        id_conto_g = int(costi_ricavi.loc[costi_ricavi["conto"] == conto_g, "id"].iloc[0])
                        causale_g = descr_g.strip() or conto_g.split(" - ", 1)[-1]
                        if tipo_rm.startswith("💸"):
                            righe_g = [(id_conto_g, causale_g, float(importo_g), 0.0), (id_liquidi[liquido_g], causale_g, 0.0, float(importo_g))]
                        else:
                            righe_g = [(id_liquidi[liquido_g], causale_g, float(importo_g), 0.0), (id_conto_g, causale_g, 0.0, float(importo_g))]
                    try:
                        with db_write() as w_conn:
                            post_journal(w_conn, data_g, doc_g.strip() or "Registrazione", causale_g, ambito_g, righe_g)
                        st.session_state["flash"] = "Registrazione salvata in prima nota."
                        st.rerun()
                    except Exception as ex_g:
                        st.error(f"Errore durante il salvataggio in Prima Nota: {ex_g}")
            st.caption("Se la spesa è di un fornitore da pagare più avanti, usa la pagina «Spese e fornitori».")
        else:
            with st.form("nuova_prima_nota_manuale", clear_on_submit=True):
                col1, col2, col3 = st.columns(3)
                data_reg = col1.date_input("Data Registrazione")
                num_doc = col2.text_input("N. Documento / Riferimento", value="Scontrino / Bonifico")
                causale = col3.text_input("Causale Operazione", value="Pagamento affitto campo / Acquisto materiale")

                tipo_att = st.selectbox("Tipo di attività", list(ETICHETTE_ATTIVITA), format_func=ETICHETTE_ATTIVITA.get)

                col_d, col_a = st.columns(2)
                conto_dare = col_d.selectbox("Conto DARE (Costo da addebitare o Cassa/Banca che riceve)", list(pdc_dict.keys()), key="dare_acc",
                                             index=None, placeholder="Scrivi per cercare il conto")
                importo_dare = col_d.number_input("Importo DARE (€)", min_value=0.01, step=10.0, key="dare_val")

                conto_avere = col_a.selectbox("Conto AVERE (Cassa/Banca da cui si paga o Ricavo)", list(pdc_dict.keys()), key="avere_acc",
                                              index=None, placeholder="Scrivi per cercare il conto")
                importo_avere = col_a.number_input("Importo AVERE (€)", min_value=0.01, step=10.0, key="avere_val")

                if st.form_submit_button("Salva Scrittura in Prima Nota"):
                    if conto_dare is None or conto_avere is None:
                        st.error("Scegli sia il conto DARE sia il conto AVERE.")
                    elif conto_dare == conto_avere:
                        st.error("I conti DARE e AVERE non possono essere identici.")
                    elif round(importo_dare, 2) != round(importo_avere, 2):
                        st.error("Gli importi DARE e AVERE devono essere perfettamente uguali.")
                    else:
                        try:
                            righe_journal = [
                                (int(pdc_dict[conto_dare]), str(causale).strip(), float(importo_dare), 0.0),
                                (int(pdc_dict[conto_avere]), str(causale).strip(), 0.0, float(importo_avere))
                            ]
                            with db_write() as w_conn:
                                post_journal(w_conn, data_reg, num_doc, causale, tipo_att, righe_journal)

                            st.session_state["flash"] = "Scrittura di Prima Nota registrata con successo!"
                            st.rerun()
                        except Exception as ex_pn:
                            st.error(f"Errore durante il salvataggio in Prima Nota: {ex_pn}")

    with st.expander("✏️ Modifica o elimina una registrazione"):
        st.caption("Scegli la registrazione dal numero (colonna «N° reg.» del giornale qui sotto), dalla data o dalla causale. "
                   "Puoi cambiare data, documento, causale, conti e importi, aggiungere righe o toglierne una mettendo a zero "
                   "dare e avere. Il totale DARE deve restare uguale al totale AVERE.")
        df_mov = leggi_df(
            "SELECT m.id, m.data_registrazione, m.numero_documento, m.causale, m.tipo_attivita, COALESCE(SUM(r.dare), 0) AS totale "
            "FROM movimenti_prima_nota m LEFT JOIN righe_prima_nota r ON r.movimento_id = m.id "
            "GROUP BY m.id ORDER BY m.data_registrazione DESC, m.id DESC LIMIT 1000")
        if df_mov.empty:
            st.info("Nessuna registrazione in prima nota.")
        else:
            filtro_mov = st.text_input("Cerca (causale, documento o numero)", key="pn_mod_cerca")
            if filtro_mov.strip():
                f_mov = filtro_mov.strip().lower()
                df_mov = df_mov[df_mov.apply(lambda r: f_mov in f"{r['id']} {r['numero_documento']} {r['causale']}".lower(), axis=1)]
            if df_mov.empty:
                st.warning("Nessuna registrazione trovata.")
            else:
                etichette_mov = {
                    f"N° {r.id} · {pd.to_datetime(r.data_registrazione, errors='coerce').strftime('%d/%m/%Y') if pd.notna(pd.to_datetime(r.data_registrazione, errors='coerce')) else r.data_registrazione}"
                    f" · {r.numero_documento or '—'} · {r.causale} · {solleciti.euro(float(r.totale))}": int(r.id)
                    for r in df_mov.itertuples()}
                mov_sel = etichette_mov[st.selectbox("Registrazione", list(etichette_mov), key="pn_mod_sel")]
                testata = df_mov[df_mov["id"] == mov_sel].iloc[0]
                df_righe_mod = leggi_df(
                    "SELECT r.sottoconto_id, r.descrizione, r.dare, r.avere FROM righe_prima_nota r WHERE r.movimento_id = ? ORDER BY r.id", [mov_sel])
                collegamenti = leggi_df(
                    "SELECT 'apertura' AS tipo, esercizio AS rif FROM aperture_esercizio WHERE movimento_id = ? "
                    "UNION ALL SELECT 'incasso_sponsor', CAST(id AS TEXT) FROM incassi_sponsor WHERE movimento_id = ? "
                    "UNION ALL SELECT 'spesa', CAST(id AS TEXT) FROM fatture_passive WHERE movimento_id = ? "
                    "UNION ALL SELECT 'compenso', CAST(id AS TEXT) FROM compensi_sportivi WHERE movimento_id = ? "
                    "UNION ALL SELECT 'f24', CAST(id AS TEXT) FROM versamenti_f24 WHERE movimento_id = ? "
                    "UNION ALL SELECT 'pagamento_spesa', CAST(id AS TEXT) FROM fatture_passive WHERE movimento_pagamento_id = ? "
                    "UNION ALL SELECT 'ricevuta', numero_ricevuta FROM ricevute_istituzionali WHERE numero_ricevuta = ? AND data_emissione = ? "
                    "UNION ALL SELECT 'fattura', numero_fattura FROM fatture_sponsor_398 WHERE numero_fattura = ? AND data_fattura = ?",
                    [mov_sel, mov_sel, mov_sel, mov_sel, mov_sel, mov_sel, str(testata["numero_documento"]), str(testata["data_registrazione"]),
                     str(testata["numero_documento"]), str(testata["data_registrazione"])])
                tipi_coll = set(collegamenti["tipo"])
                if "apertura" in tipi_coll:
                    st.info("È la scrittura di apertura dell'esercizio: si modifica da «📅 Fine anno» → «📂 Apertura e chiusura esercizio».")
                else:
                    if "ricevuta" in tipi_coll or "fattura" in tipi_coll:
                        st.warning("Questa registrazione è nata da una ricevuta o da una fattura: qui cambi solo la contabilità, "
                                   "il documento resta com'è. Se l'errore è nel documento, correggi anche quello.")
                    if "compenso" in tipi_coll:
                        st.warning("Questa registrazione è collegata a un compenso: se la modifichi, il compenso e il riepilogo annuale non cambiano; "
                                   "se la elimini, viene eliminato anche il compenso.")
                    if "spesa" in tipi_coll or "pagamento_spesa" in tipi_coll:
                        st.warning("Questa registrazione è collegata al registro spese: se la modifichi, l'importo nel registro non cambia; "
                                   "se la elimini, viene eliminata la spesa (o, per un pagamento, la spesa torna «da pagare»).")
                    if "f24" in tipi_coll:
                        st.warning("Questa registrazione è un versamento F24: se la modifichi, i codici tributo nella scheda «🧾 Versamenti F24» "
                                   "non cambiano; se la elimini, viene eliminato anche il versamento.")
                    if "incasso_sponsor" in tipi_coll:
                        st.warning("Questa registrazione è collegata a un incasso da sponsor: se la modifichi, l'importo dell'incasso nella pagina Sponsor "
                                   "non cambia; se la elimini, viene eliminato anche l'incasso.")
                    conti_mod = {row["conto"]: int(row["id"]) for _, row in df_pdc.iterrows()}
                    nomi_per_id = {v: k for k, v in conti_mod.items()}
                    elenco_conti = list(conti_mod)
                    km = f"pn_mod_{mov_sel}_"
                    with st.form(f"modifica_movimento_{mov_sel}"):
                        m1, m2, m3, m4 = st.columns([1, 1, 2, 1])
                        data_m = m1.date_input("Data", value=pd.to_datetime(testata["data_registrazione"]).date(), format="DD/MM/YYYY", key=km + "data")
                        doc_m = m2.text_input("Documento", value=str(testata["numero_documento"] or ""), key=km + "doc")
                        causale_m = m3.text_input("Causale", value=str(testata["causale"] or ""), key=km + "causale")
                        tipi_att = ["ISTITUZIONALE", "COMMERCIALE_398"]
                        att_m = m4.selectbox("Tipo di attività", tipi_att, format_func=ETICHETTE_ATTIVITA.get, index=tipi_att.index(testata["tipo_attivita"]) if testata["tipo_attivita"] in tipi_att else 0,
                                             key=km + "att")
                        righe_input = []
                        esistenti = list(df_righe_mod.itertuples())
                        for i in range(len(esistenti) + 2):
                            r_es = esistenti[i] if i < len(esistenti) else None
                            c1, c2, c3, c4 = st.columns([3, 2, 1, 1])
                            conto_def = nomi_per_id.get(int(r_es.sottoconto_id)) if r_es is not None else None
                            opzioni_c = (["—"] if r_es is None else []) + elenco_conti
                            conto_r = c1.selectbox(f"Conto riga {i + 1}", opzioni_c, index=opzioni_c.index(conto_def) if conto_def in opzioni_c else 0,
                                                   key=f"{km}conto{i}", label_visibility="visible" if i == 0 else "collapsed")
                            desc_r = c2.text_input(f"Descrizione riga {i + 1}", value=str(r_es.descrizione or "") if r_es is not None else "",
                                                   key=f"{km}desc{i}", label_visibility="visible" if i == 0 else "collapsed")
                            dare_r = c3.number_input(f"Dare riga {i + 1} (€)", min_value=0.0, step=10.0, value=float(r_es.dare or 0) if r_es is not None else 0.0,
                                                     key=f"{km}dare{i}", label_visibility="visible" if i == 0 else "collapsed")
                            avere_r = c4.number_input(f"Avere riga {i + 1} (€)", min_value=0.0, step=10.0, value=float(r_es.avere or 0) if r_es is not None else 0.0,
                                                      key=f"{km}avere{i}", label_visibility="visible" if i == 0 else "collapsed")
                            righe_input.append((conto_r, desc_r, dare_r, avere_r))
                        st.caption("Le ultime due righe sono vuote: usale per aggiungere conti. Per togliere una riga metti a zero dare e avere.")
                        if st.form_submit_button("💾 Salva le modifiche", type="primary"):
                            righe_ok = [(conti_mod[c], d, round(float(da), 2), round(float(av), 2))
                                        for c, d, da, av in righe_input if c != "—" and (da > 0 or av > 0)]
                            tot_d = round(sum(r[2] for r in righe_ok), 2)
                            tot_a = round(sum(r[3] for r in righe_ok), 2)
                            if any(c == "—" and (da > 0 or av > 0) for c, _, da, av in righe_input):
                                st.error("Scegli il conto per ogni riga con un importo.")
                            elif any(r[2] > 0 and r[3] > 0 for r in righe_ok):
                                st.error("Una riga può avere un importo in DARE oppure in AVERE, non in entrambi.")
                            elif len(righe_ok) < 2:
                                st.error("Servono almeno due righe con un importo.")
                            elif tot_d != tot_a:
                                st.error(f"La scrittura non è bilanciata: DARE {solleciti.euro(tot_d)}, AVERE {solleciti.euro(tot_a)} (differenza {solleciti.euro(tot_d - tot_a)}).")
                            else:
                                try:
                                    with db_write() as w_conn:
                                        w_conn.execute("UPDATE movimenti_prima_nota SET data_registrazione = ?, numero_documento = ?, causale = ?, tipo_attivita = ? WHERE id = ?",
                                                       [str(data_m), doc_m.strip(), causale_m.strip(), att_m, int(mov_sel)])
                                        w_conn.execute("DELETE FROM righe_prima_nota WHERE movimento_id = ?", [int(mov_sel)])
                                        for acc_id, desc, dare, avere in righe_ok:
                                            w_conn.execute("INSERT INTO righe_prima_nota (movimento_id, sottoconto_id, descrizione, dare, avere) VALUES (?, ?, ?, ?, ?)",
                                                           [int(mov_sel), int(acc_id), str(desc).strip(), dare, avere])
                                    st.session_state["flash"] = f"Registrazione N° {mov_sel} modificata."
                                    st.rerun()
                                except Exception as ex_mod:
                                    st.error(f"Errore durante il salvataggio: {ex_mod}")

                    conferma_del = st.checkbox("Confermo di voler eliminare questa registrazione", key=km + "conferma")
                    if st.button("🗑️ Elimina la registrazione", key=km + "elimina", disabled=not conferma_del):
                        try:
                            with db_write() as w_conn:
                                w_conn.execute("DELETE FROM incassi_sponsor WHERE movimento_id = ?", [int(mov_sel)])
                                # Spesa: se si elimina l'acquisto si elimina la spesa (e l'eventuale pagamento collegato resta da sistemare a mano);
                                # se si elimina il pagamento la spesa torna da pagare
                                w_conn.execute("UPDATE fatture_passive SET data_pagamento = NULL, modalita_pagamento = NULL, movimento_pagamento_id = NULL "
                                               "WHERE movimento_pagamento_id = ? AND movimento_id <> ?", [int(mov_sel), int(mov_sel)])
                                w_conn.execute("DELETE FROM fatture_passive WHERE movimento_id = ?", [int(mov_sel)])
                                w_conn.execute("DELETE FROM compensi_sportivi WHERE movimento_id = ?", [int(mov_sel)])
                                w_conn.execute("DELETE FROM righe_f24 WHERE versamento_id IN (SELECT id FROM versamenti_f24 WHERE movimento_id = ?)", [int(mov_sel)])
                                w_conn.execute("DELETE FROM versamenti_f24 WHERE movimento_id = ?", [int(mov_sel)])
                                w_conn.execute("DELETE FROM righe_prima_nota WHERE movimento_id = ?", [int(mov_sel)])
                                w_conn.execute("DELETE FROM movimenti_prima_nota WHERE id = ?", [int(mov_sel)])
                            st.session_state["flash"] = f"Registrazione N° {mov_sel} eliminata" + (
                                " insieme all'incasso da sponsor collegato." if "incasso_sponsor" in tipi_coll else ".")
                            st.rerun()
                        except Exception as ex_del:
                            st.error(f"Errore durante l'eliminazione: {ex_del}")

    with st.expander("💳 Segna come pagata una spesa da pagare", expanded=True):
        df_dp = leggi_df("SELECT f.id, f.data_doc, f.numero_doc, f.totale, a.denominazione AS fornitore FROM fatture_passive f "
                         "JOIN anagrafiche a ON a.id = f.fornitore_id WHERE f.data_pagamento IS NULL ORDER BY f.data_doc, f.id")
        if df_dp.empty:
            st.info("Non ci sono spese da pagare.")
        else:
            st.caption("Il pagamento chiude il debito verso il fornitore e compare qui sotto come nuova registrazione. Lo stesso pagamento si può registrare anche da «Spese e fornitori».")
            opz_dp = {f"{r.fornitore} · {r.numero_doc or 's.n.'} del {pd.to_datetime(r.data_doc).strftime('%d/%m/%Y')} · {solleciti.euro(float(r.totale))}": int(r.id)
                      for r in df_dp.itertuples()}
            with st.form("pn_paga_spesa"):
                p1, p2, p3 = st.columns([3, 1, 1])
                sel_dp = p1.selectbox("Spesa", list(opz_dp))
                data_dp = p2.date_input("Pagata il", format="DD/MM/YYYY")
                modo_dp = p3.selectbox("Con", list(CONTI_PAGAMENTO_SPESE))
                if st.form_submit_button("✅ Registra il pagamento"):
                    riga_dp = df_dp[df_dp["id"] == opz_dp[sel_dp]].iloc[0]
                    try:
                        with db_write() as w_conn:
                            registra_pagamento_spesa(w_conn, riga_dp, data_dp, modo_dp)
                        st.session_state["flash"] = f"Pagamento a {riga_dp['fornitore']} registrato."
                        st.rerun()
                    except Exception as ex_dp:
                        st.error(f"Errore nella registrazione del pagamento: {ex_dp}")


def apertura_in_lettura(es_sel, apertura_es):
    """L'apertura registrata, senza campi da compilare."""
    if apertura_es.empty:
        st.info(f"L'esercizio {es_sel} non è stato aperto nell'app.")
        return
    st.success(f"L'esercizio {es_sel} è stato aperto ({apertura_es['creata_il'].iloc[0]}).")
    movimento = apertura_es["movimento_id"].iloc[0]
    if pd.notna(movimento):
        st.markdown("##### Scrittura di apertura")
        st.dataframe(leggi_df("SELECT p.codice || ' - ' || p.nome AS 'Conto', r.descrizione AS 'Descrizione', r.dare AS 'Dare (€)', r.avere AS 'Avere (€)' "
                              "FROM righe_prima_nota r JOIN piano_dei_conti p ON p.id = r.sottoconto_id WHERE r.movimento_id = ? ORDER BY r.id", [int(movimento)]),
                     width="stretch", hide_index=True)
    crediti = leggi_df("SELECT a.denominazione AS 'Chi deve ancora pagare', c.importo AS 'Importo (€)', COALESCE(c.descrizione, '') AS 'Descrizione' "
                       "FROM crediti_apertura c JOIN anagrafiche a ON a.id = c.anagrafica_id WHERE c.esercizio = ? ORDER BY a.denominazione", [es_sel])
    if not crediti.empty:
        st.markdown("##### Crediti ancora da incassare all'apertura")
        st.dataframe(crediti, width="stretch", hide_index=True, column_config={"Importo (€)": st.column_config.NumberColumn(format="%.2f")})


def pagina_prima_nota():
    st.subheader("📖 Prima nota e rendiconto")

    # Tre sezioni invece di cinque schede in fila: il lavoro di tutti i giorni, i controlli del mese e quelli di fine anno.
    # Si costruisce solo la sezione scelta, così la pagina si apre più in fretta.
    SEZIONI_PN = {"movimenti": "📒 Movimenti", "mese": "🗓️ Controlli del mese", "anno": "📅 Fine anno"}
    ripristina_scelta("pn_sezione", "movimenti")
    sezione_pn = st.segmented_control("Sezione", list(SEZIONI_PN), format_func=SEZIONI_PN.get, key="pn_sezione",
                                      label_visibility="collapsed") or "movimenti"
    st.session_state["pn_sezione__u"] = sezione_pn
    if sezione_pn == "mese":
        schede_pn_mese = ["🧾 Versamenti F24", "🏦 Controllo estratto conto"]
        scheda_pn_mese = scheda_attiva(schede_pn_mese, "pn_mese_scheda")
    elif sezione_pn == "anno":
        schede_pn_anno = ["🏛️ Rendiconto economico finanziario", "📂 Apertura e chiusura esercizio"]
        scheda_pn_anno = scheda_attiva(schede_pn_anno, "pn_anno_scheda")

    if sezione_pn == "movimenti":
        saldi_liquidi = saldi_conti_prima_del(datetime.date.today() + datetime.timedelta(days=1))
        m_banca, m_cassa, m_paypal = st.columns(3)
        for colonna, etichetta, codice in ((m_banca, "🏦 Banca", "10.01.001"), (m_cassa, "💶 Cassa contanti", "10.01.002"), (m_paypal, "🅿️ PayPal", "10.01.003")):
            colonna.metric(etichetta, solleciti.euro(saldi_liquidi.get(codice, 0.0)))
        st.caption("Saldi in contabilità alla data di oggi, secondo le registrazioni di prima nota.")
        if puo_salvare():
            moduli_prima_nota()

        st.divider()
        conti_filtro =leggi_df("SELECT id, codice || ' - ' || nome AS conto FROM piano_dei_conti WHERE livello = 3 ORDER BY codice")
        scelta_conto = st.selectbox("Mostra solo le registrazioni di un conto", ["Tutti i conti"] + list(conti_filtro["conto"]), key="pn_filtro_conto")
        id_conto_filtro = None if scelta_conto == "Tutti i conti" else int(conti_filtro.loc[conti_filtro["conto"] == scelta_conto, "id"].iloc[0])
        df_pn = leggi_df(
            """
            SELECT m.id as 'N° reg.', m.data_registrazione as Data, m.numero_documento as Doc, m.causale as Causale,
                   m.tipo_attivita as Attività, p.codice || ' - ' || p.nome as Sottoconto,
                   r.dare as 'Dare (€)', r.avere as 'Avere (€)'
            FROM righe_prima_nota r
            JOIN movimenti_prima_nota m ON r.movimento_id = m.id
            JOIN piano_dei_conti p ON r.sottoconto_id = p.id
            WHERE ? IS NULL OR m.id IN (SELECT movimento_id FROM righe_prima_nota WHERE sottoconto_id = ?)
            ORDER BY m.data_registrazione DESC, m.id DESC, r.id ASC LIMIT 1500
            """, [id_conto_filtro, id_conto_filtro])
        coll_sp = leggi_df(
            "SELECT f.movimento_id AS mov, 'Spesa' AS tipo, a.denominazione AS fornitore, f.numero_doc, f.data_pagamento FROM fatture_passive f "
            "JOIN anagrafiche a ON a.id = f.fornitore_id UNION ALL "
            "SELECT f.movimento_pagamento_id, 'Pagamento', a.denominazione, f.numero_doc, f.data_pagamento FROM fatture_passive f "
            "JOIN anagrafiche a ON a.id = f.fornitore_id WHERE f.movimento_pagamento_id IS NOT NULL AND f.movimento_pagamento_id <> f.movimento_id")
        etich_coll = {int(r.mov): f"{r.tipo}: {r.fornitore} · {r.numero_doc or 's.n.'}" + (" · da pagare" if r.tipo == "Spesa" and pd.isna(r.data_pagamento) else "")
                      for r in coll_sp.itertuples() if pd.notna(r.mov)}
        df_pn.insert(4, "Spesa collegata", df_pn["N° reg."].map(etich_coll).fillna(""))
        st.caption("Le registrazioni sono in ordine di data, dalla più recente." + (f" Mostro solo quelle che toccano «{scelta_conto}»." if id_conto_filtro else ""))
        # Vista semplice: una riga per registrazione con i conti movimentati; la partita doppia resta a un clic
        vista_pn = st.segmented_control("Vista del giornale", ["Una riga per registrazione", "Partita doppia (dare e avere)"],
                                        default="Una riga per registrazione", key="pn_vista") or "Una riga per registrazione"
        if vista_pn.startswith("Partita") or df_pn.empty:
            st.dataframe(df_pn, width="stretch", hide_index=True)
        else:
            conti_lato = lambda g, col: " + ".join(g.loc[g[col] > 0, "Sottoconto"].str.split(" - ", n=1).str[-1])
            st.dataframe(pd.DataFrame([{
                "N° reg.": n, "Data": pd.to_datetime(g["Data"].iloc[0], errors="coerce").strftime("%d/%m/%Y"), "Doc": g["Doc"].iloc[0],
                "Causale": g["Causale"].iloc[0], "Spesa collegata": g["Spesa collegata"].iloc[0], "Importo (€)": round(float(g["Dare (€)"].sum()), 2),
                "Va a (dare)": conti_lato(g, "Dare (€)"), "Viene da (avere)": conti_lato(g, "Avere (€)")}
                for n, g in df_pn.groupby("N° reg.", sort=False)]), width="stretch", hide_index=True)

    if sezione_pn == "anno":
        if scheda_pn_anno == schede_pn_anno[0]:
            st.markdown("### 🏛️ Rendiconto Economico-Finanziario dell'Esercizio")
            mese_ini_rend = mese_inizio_esercizio()
            date_pn = leggi_df("SELECT DISTINCT data_registrazione FROM movimenti_prima_nota WHERE data_registrazione IS NOT NULL")
            periodi_rend = {esercizio_corrente()[2]: esercizio_corrente()[:2]}
            for d in pd.to_datetime(date_pn["data_registrazione"], errors="coerce").dropna():
                ini_r, fin_r, etich_r = esercizio.periodo_esercizio(d.date(), mese_ini_rend)
                periodi_rend.setdefault(etich_r, (ini_r, fin_r))
            anno_rend = st.selectbox("Esercizio", sorted(periodi_rend, reverse=True))
            ini_rend, fin_rend = periodi_rend[anno_rend]
            st.caption(f"Dal {ini_rend.strftime('%d/%m/%Y')} al {fin_rend.strftime('%d/%m/%Y')}.")
            df_rend = leggi_df(
                """
                SELECT p.id AS id_conto, p.tipo, p.codice, p.nome,
                       COALESCE(SUM(x.dare), 0.0) as Tot_Dare, COALESCE(SUM(x.avere), 0.0) as Tot_Avere
                FROM piano_dei_conti p
                LEFT JOIN (
                    SELECT r.sottoconto_id, r.dare, r.avere
                    FROM righe_prima_nota r
                    JOIN movimenti_prima_nota m ON m.id = r.movimento_id
                    WHERE m.data_registrazione BETWEEN ? AND ?
                ) x ON p.id = x.sottoconto_id
                WHERE p.livello = 3 AND p.tipo IN ('COSTO', 'RICAVO')
                GROUP BY p.id, p.tipo, p.codice, p.nome
                HAVING COALESCE(SUM(x.dare), 0.0) > 0 OR COALESCE(SUM(x.avere), 0.0) > 0
                ORDER BY p.codice
                """, [str(ini_rend), str(fin_rend)])
            tot_costi = float((df_rend.loc[df_rend["tipo"] == "COSTO", "Tot_Dare"] - df_rend.loc[df_rend["tipo"] == "COSTO", "Tot_Avere"]).sum())
            tot_ricavi = float((df_rend.loc[df_rend["tipo"] == "RICAVO", "Tot_Avere"] - df_rend.loc[df_rend["tipo"] == "RICAVO", "Tot_Dare"]).sum())
            r1, r2, r3 = st.columns(3)
            r1.metric(f"Ricavi {anno_rend}", solleciti.euro(tot_ricavi))
            r2.metric(f"Costi {anno_rend}", solleciti.euro(tot_costi))
            r3.metric("Avanzo / Disavanzo", solleciti.euro(tot_ricavi - tot_costi))
            # Ricavi e costi in due tabelle, con l'importo netto di ogni conto (codici e totali dare/avere solo nel PDF e nella prima nota)
            t_ric, t_cos = st.columns(2)
            for colonna, tipo_r, titolo_r, segno_r in ((t_ric, "RICAVO", "Ricavi", -1), (t_cos, "COSTO", "Costi", 1)):
                parte = df_rend[df_rend["tipo"] == tipo_r]
                colonna.markdown(f"**{titolo_r}**")
                if parte.empty:
                    colonna.caption("Nessun importo nell'esercizio.")
                    continue
                colonna.dataframe(pd.DataFrame({"Conto": parte["nome"], "Codice": parte["codice"],
                                                "Importo (€)": (segno_r * (parte["Tot_Dare"] - parte["Tot_Avere"])).round(2)}),
                                  width="stretch", hide_index=True,
                                  column_config={"Importo (€)": st.column_config.NumberColumn(format="%.2f")})

            if not df_rend.empty:
                with st.expander("🔎 Apri il mastrino di un conto (le registrazioni che lo compongono)"):
                    conti_m = {f"{r['codice']} - {r['nome']}": (int(r["id_conto"]), r["tipo"]) for _, r in df_rend.iterrows()}
                    conto_m = st.selectbox("Conto", list(conti_m), key=f"mastrino_{anno_rend}")
                    id_m, tipo_m = conti_m[conto_m]
                    df_mast = leggi_df(
                        """SELECT m.id AS mov, m.data_registrazione AS Data, m.numero_documento AS Documento, m.causale AS Causale,
                                  r.descrizione AS Descrizione, r.dare, r.avere
                           FROM righe_prima_nota r JOIN movimenti_prima_nota m ON m.id = r.movimento_id
                           WHERE r.sottoconto_id = ? AND m.data_registrazione BETWEEN ? AND ?
                           ORDER BY m.data_registrazione, m.id, r.id""", [id_m, str(ini_rend), str(fin_rend)])
                    segno_m = 1 if tipo_m == "COSTO" else -1
                    df_mast["Importo (€)"] = (segno_m * (df_mast["dare"] - df_mast["avere"])).round(2)
                    df_mast["Progressivo (€)"] = df_mast["Importo (€)"].cumsum().round(2)
                    st.metric(f"Totale {conto_m}", solleciti.euro(df_mast['Importo (€)'].sum()))
                    st.dataframe(df_mast.rename(columns={"mov": "N° reg."}).drop(columns=["dare", "avere"]), width="stretch", hide_index=True,
                                 column_config={"Importo (€)": st.column_config.NumberColumn(format="%.2f"),
                                                "Progressivo (€)": st.column_config.NumberColumn(format="%.2f")})
                    st.caption("Il «N° reg.» è quello della Prima nota → Movimenti"
                               + (": lì puoi correggere la registrazione. " if puo_salvare() else ". ")
                               + "Un importo negativo è uno storno o una rettifica.")

            st.markdown("**📄 Rendiconto per l'assemblea dei soci**")
            st.caption("PDF con rendiconto economico (a confronto con l'esercizio precedente e con il preventivo, se impostato), "
                       "disponibilità liquide e situazione patrimoniale a fine esercizio, e spazio per firme e data di approvazione.")
            if st.button(f"Prepara il PDF del rendiconto {anno_rend}", key=f"rend_pdf_{anno_rend}"):
                try:
                    ini_pr, fin_pr, etich_pr = esercizio.esercizio_precedente(ini_rend, mese_ini_rend)
                    df_prev_pdf = leggi_df("SELECT codice_conto, importo FROM preventivi WHERE esercizio = ?", [anno_rend])
                    st.session_state["rend_pdf"] = (anno_rend, rendiconto_pdf.genera(
                        comune.NOME_SOCIETA, anno_rend, ini_rend, fin_rend,
                        leggi_df("SELECT codice, nome, tipo, livello FROM piano_dei_conti"),
                        preventivo.consuntivo(movimenti_costi_ricavi(ini_rend, fin_rend)),
                        preventivo.consuntivo(movimenti_costi_ricavi(ini_pr, fin_pr)), etich_pr,
                        {r.codice_conto: float(r.importo) for r in df_prev_pdf.itertuples()} if not df_prev_pdf.empty else None,
                        saldi_conti_prima_del(ini_rend), saldi_conti_prima_del(fin_rend + datetime.timedelta(days=1))))
                except Exception as ex_pdf:
                    st.error(f"Errore nella preparazione del PDF: {ex_pdf}")
            if st.session_state.get("rend_pdf", (None,))[0] == anno_rend:
                st.download_button(f"📥 Scarica il rendiconto {anno_rend} (PDF)", st.session_state["rend_pdf"][1],
                                   file_name=f"rendiconto_{anno_rend.replace('/', '-')}.pdf", mime="application/pdf")

    if sezione_pn == "anno":
        if scheda_pn_anno == schede_pn_anno[1]:
            st.markdown("### 📂 Esercizio sociale e apertura dei conti")
            mese_ini = mese_inizio_esercizio()
            if puo_salvare():
                c_es1, c_es2 = st.columns([2, 1])
                nuovo_mese = c_es1.selectbox(
                    "L'esercizio sociale inizia a", esercizio.MESI, index=mese_ini - 1,
                    help="Gennaio = anno solare (1/1-31/12). Luglio = stagione sportiva (1/7-30/6).")
                if esercizio.MESI.index(nuovo_mese) + 1 != mese_ini and leggi_df("SELECT COUNT(*) AS n FROM aperture_esercizio")["n"].iloc[0]:
                    st.warning("Ci sono aperture già registrate: se cambi l'inizio dell'esercizio vanno eliminate e rifatte per i nuovi periodi.")
                if esercizio.MESI.index(nuovo_mese) + 1 != mese_ini and c_es2.button("💾 Salva inizio esercizio"):
                    with db_write() as w_conn:
                        w_conn.execute(
                            "INSERT INTO impostazioni (chiave, valore) VALUES ('mese_inizio_esercizio', ?) "
                            "ON CONFLICT(chiave) DO UPDATE SET valore = excluded.valore",
                            [str(esercizio.MESI.index(nuovo_mese) + 1)])
                    st.session_state["flash"] = f"Esercizio sociale impostato con inizio a {nuovo_mese}."
                    st.rerun()
            else:
                st.caption(f"L'esercizio sociale inizia a {esercizio.MESI[mese_ini - 1].lower()}.")

            # Esercizi selezionabili: il precedente, quello in corso, il successivo e quelli già aperti
            oggi = datetime.date.today()
            periodi = {}
            for d in (oggi - datetime.timedelta(days=365), oggi, oggi + datetime.timedelta(days=365)):
                ini, fin, etich = esercizio.periodo_esercizio(d, mese_ini)
                periodi[etich] = (ini, fin)
            df_aperture = leggi_df("SELECT esercizio, data_apertura, movimento_id, creata_il FROM aperture_esercizio")
            for r in df_aperture.itertuples():
                ini, fin, etich = esercizio.periodo_esercizio(datetime.date.fromisoformat(r.data_apertura), mese_ini)
                periodi.setdefault(etich, (ini, fin))
            etich_corrente = esercizio.periodo_esercizio(oggi, mese_ini)[2]
            elenco_es = sorted(periodi, reverse=True)
            es_sel = st.selectbox("Esercizio da aprire" if puo_salvare() else "Esercizio", elenco_es, index=elenco_es.index(etich_corrente))
            ini_es, fin_es = periodi[es_sel]
            ini_prec, fin_prec, etich_prec = esercizio.esercizio_precedente(ini_es, mese_ini)
            st.caption(f"Esercizio {es_sel}: dal {ini_es.strftime('%d/%m/%Y')} al {fin_es.strftime('%d/%m/%Y')}."
                       + (f" La scrittura di apertura viene registrata in prima nota il {ini_es.strftime('%d/%m/%Y')}." if puo_salvare() else ""))

            apertura_es = df_aperture[df_aperture["esercizio"] == es_sel]
            if not puo_salvare():
                apertura_in_lettura(es_sel, apertura_es)
            else:
                if not apertura_es.empty:
                    st.success(f"L'esercizio {es_sel} è già stato aperto ({apertura_es['creata_il'].iloc[0]}). Puoi correggere i valori e salvare di nuovo.")
                # I saldi si sommano su tutta la prima nota: se ci sono già registrazioni precedenti, i saldi di partenza
                # esistono già e un'apertura li conterebbe due volte (l'apertura serve solo per il primo esercizio gestito nell'app)
                n_prec_ap = leggi_df("SELECT COUNT(*) AS n FROM movimenti_prima_nota WHERE data_registrazione < ? AND id NOT IN "
                                     "(SELECT movimento_id FROM aperture_esercizio WHERE movimento_id IS NOT NULL AND esercizio = ?)",
                                     [str(ini_es), es_sel])["n"].iloc[0]
                apertura_bloccata = bool(n_prec_ap) and apertura_es.empty
                if apertura_bloccata:
                    st.warning(f"In prima nota ci sono già {int(n_prec_ap)} registrazioni prima del {ini_es.strftime('%d/%m/%Y')}: "
                               "i saldi di partenza di banca, PayPal, cassa e debiti risultano già da quelle. "
                               "Un'apertura li conterebbe due volte, quindi qui non si può salvare.")

                persone = leggi_df("SELECT id, denominazione FROM anagrafiche WHERE tipo IN ('SOCIO_CALCIATORE', 'ALTRO') ORDER BY denominazione")
                sponsor = leggi_df("SELECT id, denominazione FROM anagrafiche WHERE tipo = 'SPONSOR' ORDER BY denominazione")
                nomi = {int(r.id): r.denominazione for r in pd.concat([persone, sponsor]).itertuples()}
                ka = f"ap_{es_sel}_"

                def imposta_valori(saldi, crediti):
                    """Mette nei campi i saldi per conto e i crediti per persona/sponsor."""
                    for codice, _, lato in esercizio.CONTI_APERTURA:
                        saldo = saldi.get(codice, 0.0)
                        st.session_state[ka + codice] = float(saldo if lato == "DARE" else -saldo)
                    for tipo in ("SOCIO", "SPONSOR"):
                        righe_tipo = [c for c in crediti if c["tipo"] == tipo and c["importo"] and int(c["anagrafica_id"]) in nomi]
                        st.session_state[ka + tipo] = [c["anagrafica_id"] for c in righe_tipo]
                        for c in righe_tipo:
                            st.session_state[f"{ka}{tipo}_{c['anagrafica_id']}"] = float(c["importo"])
                            st.session_state[f"{ka}{tipo}_d_{c['anagrafica_id']}"] = c.get("descrizione") or ""

                # Primo caricamento: valori dell'apertura già salvata
                if ka + "caricato" not in st.session_state:
                    if not apertura_es.empty:
                        righe_ap = leggi_df(
                            "SELECT p.codice, r.dare - r.avere AS saldo FROM righe_prima_nota r JOIN piano_dei_conti p ON p.id = r.sottoconto_id WHERE r.movimento_id = ?",
                            [int(apertura_es["movimento_id"].iloc[0])])
                        crediti_sal = leggi_df("SELECT anagrafica_id, tipo, importo, descrizione FROM crediti_apertura WHERE esercizio = ?", [es_sel])
                        imposta_valori({r.codice: float(r.saldo) for r in righe_ap.itertuples()},
                                       [{k: valore_pulito(v) for k, v in c.items()} for c in crediti_sal.to_dict("records")])
                    st.session_state[ka + "caricato"] = True

                if st.button(f"📥 Proponi i saldi di chiusura dell'esercizio {etich_prec}",
                             help="Riprende dalla prima nota i saldi di banca, PayPal, cassa e debiti a fine esercizio precedente, "
                                  "e i crediti ancora da incassare da soci e sponsor."):
                    crediti_prop = []
                    for tipo in ("SOCIO", "SPONSOR"):
                        df_res = crediti_residui(etich_prec, ini_prec, fin_prec, tipo)
                        crediti_prop += [{"anagrafica_id": int(r.anagrafica_id), "tipo": tipo, "importo": float(r.residuo),
                                          "descrizione": f"Residuo esercizio {etich_prec}"} for r in df_res.itertuples() if r.residuo > 0]
                    imposta_valori(saldi_conti_prima_del(ini_es), crediti_prop)
                    st.info("Valori proposti dalla chiusura dell'esercizio precedente: controllali e salva.")

                st.markdown("##### Saldi iniziali")
                valori_saldi = {}
                col_saldi = st.columns(3)
                for i, (codice, etichetta, lato) in enumerate(esercizio.CONTI_APERTURA):
                    valori_saldi[codice] = col_saldi[i % 3].number_input(
                        f"{etichetta} (€)", step=10.0, format="%.2f", key=ka + codice,
                        help="Saldo a debito: scrivilo con il segno meno." if codice == "10.01.001" else None)
                # Ogni campo è scritto dal suo lato naturale (attività e debiti in positivo): righe_apertura li mette in dare o in avere
                saldi_scrittura = valori_saldi

                crediti_inseriti = []
                for tipo, titolo, elenco in (("SOCIO", "Quote ancora da incassare dai soci", persone),
                                             ("SPONSOR", "Sponsorizzazioni non ancora saldate", sponsor)):
                    st.markdown(f"##### {titolo}")
                    if elenco.empty:
                        st.caption("Nessuna anagrafica di questo tipo.")
                        continue
                    scelti = st.multiselect("Chi deve ancora pagare", [int(x) for x in elenco["id"]], format_func=lambda x: nomi.get(x, str(x)),
                                            key=ka + tipo, placeholder="Scrivi il nome per cercare o scegli dall'elenco")
                    for aid in scelti:
                        cc = st.columns([3, 1, 3])
                        cc[0].markdown(f"**{nomi.get(aid, aid)}**")
                        imp = cc[1].number_input("Importo €", min_value=0.0, step=10.0, format="%.2f", key=f"{ka}{tipo}_{aid}", label_visibility="collapsed")
                        descr = cc[2].text_input("Descrizione", key=f"{ka}{tipo}_d_{aid}", placeholder="es. quota stagione precedente / fattura n.",
                                                 label_visibility="collapsed")
                        if imp:
                            crediti_inseriti.append({"anagrafica_id": aid, "tipo": tipo, "importo": round(imp, 2), "descrizione": descr.strip()})

                tot_soci = round(sum(c["importo"] for c in crediti_inseriti if c["tipo"] == "SOCIO"), 2)
                tot_sponsor = round(sum(c["importo"] for c in crediti_inseriti if c["tipo"] == "SPONSOR"), 2)
                righe_ap, netto = esercizio.righe_apertura(saldi_scrittura, tot_soci, tot_sponsor)

                st.markdown("##### Riepilogo")
                m1, m2, m3 = st.columns(3)
                m1.metric("Crediti verso soci", solleciti.euro(tot_soci))
                m2.metric("Crediti verso sponsor", solleciti.euro(tot_sponsor))
                m3.metric("Patrimonio netto di apertura", solleciti.euro(netto))
                if righe_ap:
                    st.dataframe(pd.DataFrame(righe_ap, columns=["Conto", "Descrizione", "Dare (€)", "Avere (€)"]), width="stretch", hide_index=True)

                if st.button(f"💾 Salva apertura esercizio {es_sel}", type="primary", disabled=not righe_ap or apertura_bloccata, key=ka + "salva"):
                    try:
                        with db_write() as w_conn:
                            if not apertura_es.empty:
                                vecchio = apertura_es["movimento_id"].iloc[0]
                                if pd.notna(vecchio):
                                    w_conn.execute("DELETE FROM righe_prima_nota WHERE movimento_id = ?", [int(vecchio)])
                                    w_conn.execute("DELETE FROM movimenti_prima_nota WHERE id = ?", [int(vecchio)])
                                w_conn.execute("DELETE FROM crediti_apertura WHERE esercizio = ?", [es_sel])
                                w_conn.execute("DELETE FROM aperture_esercizio WHERE esercizio = ?", [es_sel])
                            righe_journal = [(get_conto_id(w_conn, cod), descr, dare, avere) for cod, descr, dare, avere in righe_ap]
                            mov_id = post_journal(w_conn, ini_es, f"APERTURA {es_sel}", f"Apertura esercizio {es_sel}", "ISTITUZIONALE", righe_journal)
                            w_conn.execute(
                                "INSERT INTO aperture_esercizio (esercizio, data_apertura, movimento_id, creata_il) VALUES (?, ?, ?, ?)",
                                [es_sel, str(ini_es), mov_id, datetime.datetime.now().strftime("%d/%m/%Y %H:%M")])
                            for c in crediti_inseriti:
                                w_conn.execute(
                                    "INSERT INTO crediti_apertura (esercizio, anagrafica_id, tipo, importo, descrizione) VALUES (?, ?, ?, ?, ?)",
                                    [es_sel, int(c["anagrafica_id"]), c["tipo"], float(c["importo"]), c["descrizione"] or None])
                        st.session_state["flash"] = f"Apertura dell'esercizio {es_sel} registrata in prima nota."
                        st.rerun()
                    except Exception as ex_ap:
                        st.error(f"Errore nel salvataggio dell'apertura: nessuna modifica è stata salvata. Dettaglio: {ex_ap}")

                if not apertura_es.empty:
                    with st.expander("🗑️ Elimina apertura"):
                        conferma_ap = st.checkbox("Confermo l'eliminazione della scrittura di apertura", key=ka + "conf_del")
                        if st.button("Elimina apertura", disabled=not conferma_ap, key=ka + "del"):
                            with db_write() as w_conn:
                                vecchio = apertura_es["movimento_id"].iloc[0]
                                if pd.notna(vecchio):
                                    w_conn.execute("DELETE FROM righe_prima_nota WHERE movimento_id = ?", [int(vecchio)])
                                    w_conn.execute("DELETE FROM movimenti_prima_nota WHERE id = ?", [int(vecchio)])
                                w_conn.execute("DELETE FROM crediti_apertura WHERE esercizio = ?", [es_sel])
                                w_conn.execute("DELETE FROM aperture_esercizio WHERE esercizio = ?", [es_sel])
                            for chiave in [c for c in st.session_state if str(c).startswith(ka)]:
                                del st.session_state[chiave]
                            st.session_state["flash"] = f"Apertura dell'esercizio {es_sel} eliminata."
                            st.rerun()

            st.divider()
            st.markdown("### 🔒 Chiusura dell'esercizio")
            st.caption("Dopo l'approvazione del rendiconto in assemblea l'esercizio si chiude: resta consultabile (giornale, rendiconto, PDF, "
                       "esportazioni), ma non si possono più registrare, modificare o eliminare movimenti con data in quel periodo, "
                       "da nessuna pagina. Chiude e riapre solo l'amministratore; ogni chiusura e riapertura resta nel registro attività.")
            df_chiusi = leggi_df("SELECT esercizio, data_inizio, data_fine, chiuso_il, chiuso_da, note FROM esercizi_chiusi ORDER BY data_inizio DESC")
            if df_chiusi.empty:
                st.info("Nessun esercizio chiuso.")
            else:
                st.dataframe(pd.DataFrame({
                    "Esercizio": df_chiusi["esercizio"],
                    "Periodo": [f"{datetime.date.fromisoformat(a):%d/%m/%Y} – {datetime.date.fromisoformat(b):%d/%m/%Y}"
                                for a, b in zip(df_chiusi["data_inizio"], df_chiusi["data_fine"])],
                    "Chiuso il": df_chiusi["chiuso_il"].fillna(""), "Da": df_chiusi["chiuso_da"].fillna(""),
                    "Approvazione": df_chiusi["note"].fillna("")}), width="stretch", hide_index=True)
            if utente_corrente()["ruolo"] != "ADMIN":
                st.caption("Solo l'amministratore può chiudere o riaprire un esercizio.")
            else:
                chiusi = set(df_chiusi["esercizio"])
                periodi_ch = dict(periodi)
                for r in df_chiusi.itertuples():  # anche gli esercizi chiusi più vecchi, per poterli riaprire
                    periodi_ch.setdefault(r.esercizio, (datetime.date.fromisoformat(r.data_inizio), datetime.date.fromisoformat(r.data_fine)))
                elenco_ch = sorted(periodi_ch, reverse=True)
                # Di norma si chiude l'esercizio prima di quello in corso
                prec_ch = esercizio.esercizio_precedente(periodi[etich_corrente][0], mese_ini)[2]
                es_ch = st.selectbox("Esercizio da chiudere o riaprire", elenco_ch, index=elenco_ch.index(prec_ch) if prec_ch in elenco_ch else 0, key="es_chiusura")
                ini_ch, fin_ch = periodi_ch[es_ch]
                if es_ch not in chiusi:
                    with st.form("chiudi_esercizio", clear_on_submit=True):
                        st.markdown(f"Chiudi l'esercizio **{es_ch}** (dal {ini_ch:%d/%m/%Y} al {fin_ch:%d/%m/%Y})")
                        appr_ch = st.text_input("Approvazione del rendiconto", placeholder="es. assemblea dei soci del gg/mm/aaaa")
                        conf_ch = st.checkbox("Confermo: il rendiconto è approvato e i movimenti del periodo non vanno più cambiati")
                        if st.form_submit_button("🔒 Chiudi l'esercizio", type="primary"):
                            if not conf_ch:
                                st.error("Spunta la conferma per chiudere l'esercizio.")
                            else:
                                with db_write() as w_conn:
                                    w_conn.execute("INSERT INTO esercizi_chiusi (esercizio, data_inizio, data_fine, chiuso_il, chiuso_da, note) "
                                                   "VALUES (?, ?, ?, ?, ?, ?)",
                                                   [es_ch, str(ini_ch), str(fin_ch), datetime.datetime.now().strftime("%d/%m/%Y %H:%M"),
                                                    etichetta_utente(utente_corrente()), appr_ch.strip() or None])
                                st.session_state["flash"] = f"Esercizio {es_ch} chiuso: i suoi movimenti non si possono più modificare."
                                st.rerun()
                else:
                    with st.form("riapri_esercizio", clear_on_submit=True):
                        st.markdown(f"L'esercizio **{es_ch}** è chiuso. Riaprilo solo per correggere un errore, poi richiudilo.")
                        motivo_ch = st.text_input("Motivo della riapertura")
                        if st.form_submit_button("🔓 Riapri l'esercizio"):
                            if not motivo_ch.strip():
                                st.error("Scrivi il motivo della riapertura: resta nel registro attività.")
                            else:
                                with db_write() as w_conn:
                                    w_conn.execute("DELETE FROM esercizi_chiusi WHERE esercizio = ?", [es_ch])
                                    utenti.annota(w_conn, etichetta_utente(utente_corrente()), pagina_corrente(),
                                                  f"esercizio {es_ch} riaperto: {motivo_ch.strip()}")
                                st.session_state["flash"] = f"Esercizio {es_ch} riaperto."
                                st.rerun()

    if sezione_pn == "mese":
        if scheda_pn_mese == schede_pn_mese[0]:
            st.markdown("### 🧾 Versamenti con modello F24")
            if puo_salvare():
                st.caption("Scrivi i codici tributo e gli importi come sulla quietanza dell'F24: l'app registra ogni importo sul conto giusto. "
                           "IVA trimestrale (6031-6034) del regime 398: si versa la metà dell'IVA delle fatture, l'altra metà è la detrazione forfettaria, "
                           "che l'app registra da sola chiudendo tutto il debito IVA.")
                with st.form("nuovo_f24", clear_on_submit=True):
                    f1, f2 = st.columns(2)
                    data_f24 = f1.date_input("Data del versamento", format="DD/MM/YYYY")
                    pag_f24 = f2.selectbox("Pagato con", ["BONIFICO", "PAYPAL", "CONTANTI"], format_func=lambda x: {"BONIFICO": "Banca"}.get(x, x.capitalize()))
                    vuote = pd.DataFrame({"Codice tributo": pd.Series([None] * 3, dtype="object"), "Anno o periodo": pd.Series([""] * 3, dtype="object"),
                                          "Importo (€)": pd.Series([0.0] * 3, dtype="float")})
                    righe_f24_ed = st.data_editor(vuote, num_rows="dynamic", width="stretch", hide_index=True, key="f24_righe", column_config={
                        "Codice tributo": st.column_config.SelectboxColumn(options=[f24.etichetta(c) for c in f24.CODICI_TRIBUTO], width="large"),
                        "Anno o periodo": st.column_config.TextColumn(help="Come sull'F24, es. 2026 oppure 3° trimestre 2026"),
                        "Importo (€)": st.column_config.NumberColumn(min_value=0.0, step=0.01, format="%.2f")})
                    detr_f24 = st.checkbox("IVA trimestrale con detrazione forfettaria del regime 398", value=True,
                                           help="Togli la spunta solo se l'IVA versata non è quella del regime 398.")
                    note_f24 = st.text_input("Note (facoltative)")
                    if st.form_submit_button("💾 Registra l'F24", type="primary"):
                        righe_ok = [(str(r["Codice tributo"]).split(" - ")[0], str(r["Anno o periodo"] or "").strip(), round(float(r["Importo (€)"] or 0), 2))
                                    for _, r in righe_f24_ed.iterrows() if r["Codice tributo"] and float(r["Importo (€)"] or 0) > 0]
                        if not righe_ok:
                            st.error("Inserisci almeno un codice tributo con il suo importo.")
                        else:
                            conto_pag_f24 = {"BONIFICO": "10.01.001", "PAYPAL": "10.01.003"}.get(pag_f24, "10.01.002")
                            scrittura_f24 = f24.righe_scrittura(righe_ok, conto_pag_f24, detr_f24)
                            totale_f24 = round(sum(r[2] for r in righe_ok), 2)
                            try:
                                with db_write() as w_conn:
                                    righe_j = [(get_conto_id(w_conn, cod), descr, dare, avere) for cod, descr, dare, avere in scrittura_f24]
                                    mov_f24 = post_journal(w_conn, data_f24, "F24", "Versamento F24 " + ", ".join(sorted({r[0] for r in righe_ok})),
                                                           "ISTITUZIONALE", righe_j)
                                    vid = w_conn.execute("INSERT INTO versamenti_f24 (data, modalita_pagamento, totale, note, movimento_id) VALUES (?, ?, ?, ?, ?)",
                                                         [str(data_f24), pag_f24, totale_f24, note_f24.strip() or None, mov_f24]).lastrowid
                                    for cod, per, imp in righe_ok:
                                        w_conn.execute("INSERT INTO righe_f24 (versamento_id, codice_tributo, periodo, importo) VALUES (?, ?, ?, ?)", [vid, cod, per or None, imp])
                                st.session_state["flash"] = f"F24 del {data_f24.strftime('%d/%m/%Y')} di {solleciti.euro(totale_f24)} registrato in prima nota."
                                st.rerun()
                            except Exception as ex_f24:
                                st.error(f"F24 non registrato: {ex_f24}")

            df_f24 = leggi_df(
                "SELECT v.id, v.data, v.modalita_pagamento, r.codice_tributo, r.periodo, r.importo, v.note "
                "FROM versamenti_f24 v JOIN righe_f24 r ON r.versamento_id = v.id ORDER BY v.data DESC, v.id DESC, r.id")
            if df_f24.empty:
                st.info("Nessun F24 registrato.")
            else:
                st.markdown("##### Registro degli F24")
                st.dataframe(pd.DataFrame({
                    "Data": pd.to_datetime(df_f24["data"]).dt.strftime("%d/%m/%Y"),
                    "Codice tributo": [f24.etichetta(c) if c in f24.CODICI_TRIBUTO else c for c in df_f24["codice_tributo"]],
                    "Periodo": df_f24["periodo"].fillna(""), "Importo (€)": df_f24["importo"],
                    "Pagato con": df_f24["modalita_pagamento"].fillna(""), "Note": df_f24["note"].fillna("")}), width="stretch", hide_index=True)
                if puo_salvare():
                    st.caption("Per correggere o eliminare un F24 usa «Modifica o elimina una registrazione» nel giornale di prima nota.")

    if sezione_pn == "mese":
        if scheda_pn_mese == schede_pn_mese[1]:
            st.markdown("### 🏦 Controllo dell'estratto conto")
            st.caption("Carica l'estratto scaricato dalla banca (Excel «Lista movimenti») o da PayPal (rapporto delle attività in CSV): "
                       "l'app lo confronta con la prima nota e mostra cosa manca da una parte o dall'altra. Il file non viene salvato.")
            file_ec = st.file_uploader("Estratto conto", type=["xlsx", "xls", "csv"], key="estratto_conto")
            mov_ec = None
            if file_ec is not None:
                try:
                    mov_ec, info_ec = estratti.leggi(file_ec.name, file_ec.getvalue())
                except Exception as ex_ec:
                    st.error(f"Estratto non letto: {ex_ec}")
            if mov_ec is not None:
                conti_ec = {"10.01.001": "Banca", "10.01.003": "PayPal", "10.01.002": "Cassa"}
                conto_ec = st.selectbox("Conto della prima nota da controllare", list(conti_ec), index=1 if info_ec["tipo"] == "PAYPAL" else 0,
                                        format_func=lambda c: f"{c} - {conti_ec[c]}")
                dal_ec, al_ec = info_ec["dal"], info_ec["al"]
                reg_ec = leggi_df(
                    """
                    SELECT r.id AS riga_id, m.data_registrazione AS Data, m.causale AS Causale, ROUND(r.dare - r.avere, 2) AS Importo
                    FROM righe_prima_nota r
                    JOIN movimenti_prima_nota m ON m.id = r.movimento_id
                    JOIN piano_dei_conti p ON p.id = r.sottoconto_id
                    WHERE p.codice = ? AND m.data_registrazione BETWEEN ? AND ?
                      AND m.id NOT IN (SELECT movimento_id FROM aperture_esercizio WHERE movimento_id IS NOT NULL)
                    ORDER BY m.data_registrazione, r.id
                    """, [conto_ec, str(dal_ec), str(al_ec)])
                abbinati_ec, non_trovate_ec = estratti.abbina(mov_ec, reg_ec)
                mancanti_ec = abbinati_ec[abbinati_ec["riga_id"].isna()].reset_index(drop=True)
                saldo_cont_ec = round(saldi_conti_prima_del(al_ec + datetime.timedelta(days=1)).get(conto_ec, 0.0), 2)
                saldo_file_ec = info_ec.get("saldo_finale")

                s1, s2, s3 = st.columns(3)
                s1.metric(f"Saldo dell'estratto al {al_ec:%d/%m/%Y}", solleciti.euro(saldo_file_ec) if saldo_file_ec is not None else "da completare")
                s2.metric("Saldo in contabilità", solleciti.euro(saldo_cont_ec))
                if saldo_file_ec is not None:
                    s3.metric("Differenza", solleciti.euro(saldo_cont_ec - saldo_file_ec))
                st.caption(f"Periodo dal {dal_ec:%d/%m/%Y} al {al_ec:%d/%m/%Y}: {len(abbinati_ec)} movimenti nell'estratto, "
                           f"{len(abbinati_ec) - len(mancanti_ec)} trovati in prima nota (stesso importo, entro {estratti.GIORNI_TOLLERANZA} giorni). "
                           "I pagamenti PayPal restituiti si annullano con il loro rimborso; la commissione trattenuta resta.")
                if mancanti_ec.empty and non_trovate_ec.empty and saldo_file_ec is not None and abs(saldo_cont_ec - saldo_file_ec) < 0.005:
                    st.success("L'estratto e la prima nota coincidono.")

                if not mancanti_ec.empty:
                    st.markdown(f"##### Movimenti dell'estratto non registrati ({len(mancanti_ec)})")
                    if not puo_salvare():
                        st.dataframe(pd.DataFrame({"Data": pd.to_datetime(mancanti_ec["Data"]).dt.strftime("%d/%m/%Y"),
                                                   "Importo (€)": mancanti_ec["Importo"], "Descrizione": mancanti_ec["Descrizione"]}),
                                     width="stretch", hide_index=True, column_config={"Importo (€)": st.column_config.NumberColumn(format="%.2f")})
                    else:
                        conti_reg_ec = leggi_df("SELECT codice || ' - ' || nome AS conto FROM piano_dei_conti "
                                                "WHERE livello = 3 AND tipo IN ('COSTO', 'RICAVO') ORDER BY codice")["conto"].tolist()
                        conto_comm_ec = next((c for c in conti_reg_ec if c.startswith("40.02.003")), None)
                        commissioni_ec = [estratti.e_commissione(d) for d in mancanti_ec["Descrizione"]]
                        ed_ec = st.data_editor(pd.DataFrame({
                            "Registra": commissioni_ec, "Data": mancanti_ec["Data"], "Descrizione": mancanti_ec["Descrizione"],
                            "Importo (€)": mancanti_ec["Importo"], "Conto": [conto_comm_ec if c else None for c in commissioni_ec]}),
                            hide_index=True, width="stretch", disabled=["Data", "Descrizione", "Importo (€)"], key=f"ec_mancanti_{conto_ec}",
                            column_config={"Data": st.column_config.DateColumn(format="DD/MM/YYYY"),
                                           "Importo (€)": st.column_config.NumberColumn(format="%.2f"),
                                           "Conto": st.column_config.SelectboxColumn(options=conti_reg_ec, width="large")})
                        st.caption("Le commissioni sono già pronte. Per gli altri movimenti scegli il conto e spunta «Registra». "
                                   "Quote e sponsor registrali invece da Ricevute e Fatture sponsor, così si emette anche il documento.")
                        if st.button("💾 Registra le righe spuntate", type="primary", key="ec_registra"):
                            scelte_ec = ed_ec[ed_ec["Registra"]]
                            if scelte_ec.empty:
                                st.error("Spunta almeno una riga da registrare.")
                            elif scelte_ec["Conto"].isna().any():
                                st.error("Scegli il conto per ogni riga spuntata.")
                            else:
                                try:
                                    with db_write() as w_conn:
                                        id_cassa_ec = get_conto_id(w_conn, conto_ec)
                                        for _, r in scelte_ec.iterrows():
                                            imp_ec, cod_ec = round(float(r["Importo (€)"]), 2), str(r["Conto"]).split(" - ")[0]
                                            id_contro_ec, descr_ec = get_conto_id(w_conn, cod_ec), str(r["Descrizione"])[:150]
                                            righe_ec = ([(id_cassa_ec, descr_ec, imp_ec, 0.0), (id_contro_ec, descr_ec, 0.0, imp_ec)] if imp_ec > 0 else
                                                        [(id_contro_ec, descr_ec, -imp_ec, 0.0), (id_cassa_ec, descr_ec, 0.0, -imp_ec)])
                                            post_journal(w_conn, r["Data"], "Estratto conto", descr_ec,
                                                         "COMMERCIALE" if cod_ec.startswith("50.02") else "ISTITUZIONALE", righe_ec)
                                    st.session_state["flash"] = f"{len(scelte_ec)} movimenti dell'estratto registrati in prima nota."
                                    st.rerun()
                                except Exception as ex_reg_ec:
                                    st.error(f"Movimenti non registrati: {ex_reg_ec}")

                if not non_trovate_ec.empty:
                    st.markdown(f"##### Registrazioni della prima nota che non compaiono nell'estratto ({len(non_trovate_ec)})")
                    st.dataframe(pd.DataFrame({"Data": pd.to_datetime(non_trovate_ec["Data"]).dt.strftime("%d/%m/%Y"),
                                               "Causale": non_trovate_ec["Causale"], "Importo (€)": non_trovate_ec["Importo"]}),
                                 width="stretch", hide_index=True)
                    st.caption("Controlla data, importo e conto: possono essere registrazioni sbagliate, doppie o sul conto sbagliato."
                               + (" Si correggono da «Modifica o elimina una registrazione» nel giornale." if puo_salvare() else ""))

                with st.expander("Tutti i movimenti dell'estratto"):
                    st.dataframe(pd.DataFrame({"Data": pd.to_datetime(abbinati_ec["Data"]).dt.strftime("%d/%m/%Y"),
                                               "Descrizione": abbinati_ec["Descrizione"], "Importo (€)": abbinati_ec["Importo"],
                                               "In prima nota": ["✅" if pd.notna(x) else "❌" for x in abbinati_ec["riga_id"]]}),
                                 width="stretch", hide_index=True)
