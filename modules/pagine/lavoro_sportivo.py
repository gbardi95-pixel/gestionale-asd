"""Pagina «Collaboratori e rimborsi»."""
from modules.pagine import comune
from modules.pagine.comune import tabella
import datetime
import pandas as pd
import streamlit as st
from modules import lavoro_sportivo, solleciti
from modules.pagine.comune import (db_write, get_ro_conn, leggi_df, excel_da_fogli, get_conto_id, post_journal, saldi_conti_prima_del,
    scheda_attiva)

# ---------------------------------------------------------
# 5. LAVORO SPORTIVO & RIMBORSI (D.LGS. 36/2021)
# ---------------------------------------------------------
CONTI_PAGAMENTO_COMPENSI = {"BONIFICO": "10.01.001", "PAYPAL": "10.01.003", "CONTANTI": "10.01.002"}

def pagina_lavoro_sportivo():
    st.subheader(":material/sports_soccer: Staff tecnico, compensi sportivi e trasferte del campionato")

    schede_collab = ["👥 Collaboratori", "💶 Compensi", "📊 Riepilogo annuale", "🚗 Rimborsi trasferta"]
    scheda_collab = scheda_attiva(schede_collab, "collab_scheda")
    ls = lavoro_sportivo
    AIUTO_ALTRA_PREVIDENZA = "Per esempio dipendente, iscritto a un'altra cassa o pensionato: l'aliquota INPS è più bassa e non si paga la quota per maternità e malattia."
    df_staff = leggi_df(
        "SELECT c.id, c.anagrafica_id, a.denominazione, a.codice_fiscale, c.mansione, c.tipo_contratto, c.compenso_pattuito, c.altra_previdenza "
        "FROM collaboratori_sportivi c JOIN anagrafiche a ON c.anagrafica_id = a.id ORDER BY a.denominazione")

    if scheda_collab == schede_collab[0]:
        if not df_staff.empty:
            tabella(pd.DataFrame({
                "Collaboratore": df_staff["denominazione"], "Codice fiscale": df_staff["codice_fiscale"], "Mansione": df_staff["mansione"],
                "Contratto": df_staff["tipo_contratto"].map(lambda t: ls.CONTRATTI.get(t, t)),
                "Compenso pattuito (€)": df_staff["compenso_pattuito"],
                "Altra previdenza": df_staff["altra_previdenza"].map(lambda v: "Sì" if int(v or 0) else "")}), width="stretch", hide_index=True)
        else:
            st.info("Nessun collaboratore registrato: aggiungilo qui sotto.")

        df_persone = leggi_df("SELECT id, denominazione, codice_fiscale FROM anagrafiche WHERE tipo <> 'SPONSOR' AND tipo <> 'FORNITORE' ORDER BY denominazione")
        gia_coll = set(df_staff["anagrafica_id"].astype(int)) if not df_staff.empty else set()
        NUOVA = "— Nuova persona —"
        opzioni_pers = {NUOVA: None}
        opzioni_pers.update({f"{r.denominazione} ({r.codice_fiscale or 'CF mancante'})": int(r.id)
                             for r in df_persone.itertuples() if int(r.id) not in gia_coll})
        with st.form("nuovo_collaboratore", clear_on_submit=True):
            st.markdown("**➕ Nuovo collaboratore**")
            pers_sel = st.selectbox("Persona già in anagrafica (soci, dirigenti…) oppure nuova", list(opzioni_pers),
                                    help="Clicca e scrivi una parte del nome o del codice fiscale per filtrare l'elenco.")
            n1, n2 = st.columns(2)
            nuovo_nome = n1.text_input("Cognome e nome (solo per una nuova persona)")
            nuovo_cf = n2.text_input("Codice fiscale (solo per una nuova persona)")
            k1, k2, k3 = st.columns(3)
            mansione_c = k1.text_input("Mansione", placeholder="es. Allenatore prima squadra")
            contratto_c = k2.selectbox("Tipo di rapporto", list(ls.CONTRATTI), format_func=lambda t: ls.CONTRATTI[t])
            pattuito_c = k3.number_input("Compenso pattuito (€)", min_value=0.0, step=50.0)
            altra_c = st.checkbox("Già iscritto ad altra previdenza obbligatoria o pensionato", help=AIUTO_ALTRA_PREVIDENZA)
            if st.form_submit_button("Registra collaboratore"):
                anag_id_c = opzioni_pers[pers_sel]
                if anag_id_c is None and not nuovo_nome.strip():
                    st.error("Scegli una persona dall'elenco o scrivi cognome e nome di quella nuova.")
                elif not mansione_c.strip():
                    st.error("Indica la mansione.")
                else:
                    try:
                        with db_write() as w_conn:
                            if anag_id_c is None:
                                anag_id_c = w_conn.execute(
                                    "INSERT INTO anagrafiche (tipo, denominazione, codice_fiscale) VALUES ('COLLABORATORE_SPORTIVO', ?, ?)",
                                    [nuovo_nome.strip(), nuovo_cf.strip().upper() or None]).lastrowid
                            w_conn.execute(
                                "INSERT INTO collaboratori_sportivi (anagrafica_id, mansione, tipo_contratto, compenso_pattuito, altra_previdenza) VALUES (?, ?, ?, ?, ?)",
                                [int(anag_id_c), mansione_c.strip(), contratto_c, float(pattuito_c), int(altra_c)])
                        st.session_state["flash"] = "Collaboratore registrato."
                        st.rerun()
                    except Exception as ex_coll:
                        st.error(f"Errore durante la registrazione: {ex_coll}")

        if not df_staff.empty:
            with st.expander("✏️ Modifica o elimina un collaboratore"):
                coll_mod = {f"{r.denominazione} ({r.mansione})": r for r in df_staff.itertuples()}
                sel_mod = st.selectbox("Collaboratore", list(coll_mod), key="coll_mod_sel", index=None,
                                       placeholder="Scrivi il nome per cercare o scegli dall'elenco")
                r_mod = coll_mod[sel_mod] if sel_mod else None
                if r_mod is None:
                    st.info("Scegli il collaboratore da modificare.")
                else:
                    with st.form(f"modifica_collaboratore_{r_mod.id}"):
                        m1, m2, m3 = st.columns(3)
                        mansione_m = m1.text_input("Mansione", value=r_mod.mansione)
                        contratti_l = list(ls.CONTRATTI)
                        contratto_m = m2.selectbox("Tipo di rapporto", contratti_l, format_func=lambda t: ls.CONTRATTI[t],
                                                   index=contratti_l.index(r_mod.tipo_contratto) if r_mod.tipo_contratto in contratti_l else 0)
                        pattuito_m = m3.number_input("Compenso pattuito (€)", min_value=0.0, step=50.0, value=float(r_mod.compenso_pattuito or 0))
                        altra_m = st.checkbox("Già iscritto ad altra previdenza obbligatoria o pensionato", value=bool(int(r_mod.altra_previdenza or 0)),
                                              help=AIUTO_ALTRA_PREVIDENZA)
                        if st.form_submit_button("💾 Salva modifiche"):
                            try:
                                with db_write() as w_conn:
                                    w_conn.execute("UPDATE collaboratori_sportivi SET mansione = ?, tipo_contratto = ?, compenso_pattuito = ?, altra_previdenza = ? WHERE id = ?",
                                                   [mansione_m.strip() or r_mod.mansione, contratto_m, float(pattuito_m), int(altra_m), int(r_mod.id)])
                                st.session_state["flash"] = "Collaboratore aggiornato."
                                st.rerun()
                            except Exception as ex_mod:
                                st.error(f"Errore durante il salvataggio: {ex_mod}")
                    if st.button("🗑️ Elimina collaboratore", key=f"coll_del_{r_mod.id}"):
                        conn = get_ro_conn()
                        try:
                            n_comp = conn.execute("SELECT COUNT(*) FROM compensi_sportivi WHERE collaboratore_id = ?", [int(r_mod.id)]).fetchone()[0]
                        finally:
                            conn.close()
                        if n_comp:
                            st.error(f"Non si può eliminare: ha {n_comp} compensi registrati.")
                        else:
                            try:
                                with db_write() as w_conn:
                                    w_conn.execute("DELETE FROM collaboratori_sportivi WHERE id = ?", [int(r_mod.id)])
                                st.session_state["flash"] = "Collaboratore eliminato (la persona resta in anagrafica)."
                                st.rerun()
                            except Exception as ex_del:
                                st.error(f"Errore durante l'eliminazione: {ex_del}")

    if scheda_collab == schede_collab[1]:
        if not df_staff.empty:
            staff_dict = {f"{row['denominazione']} ({row['mansione']})": int(row["id"]) for _, row in df_staff.iterrows()}
            staff_righe = {int(r.id): r for r in df_staff.itertuples()}
            st.caption("Contributi e ritenute sono una stima per avere un'idea dei costi: vanno verificati con il consulente del lavoro.")

            with st.form("nuovo_compenso", clear_on_submit=True):
                staff_sel = st.selectbox("Seleziona Collaboratore Sportivo", list(staff_dict.keys()), index=None,
                                         placeholder="Scrivi il nome per cercare o scegli dall'elenco")
                c1, c2, c3 = st.columns(3)
                data_erog = c1.date_input("Data Erogazione", format="DD/MM/YYYY")
                anno_erog = str(data_erog.year)
                causale_c = c2.text_input("Causale", value="Compenso attività sportiva allenatore Mese")
                importo_lordo = c3.number_input("Importo Lordo (€)", min_value=0.01, step=50.0)
                pagato_con = st.selectbox("Netto pagato con", list(CONTI_PAGAMENTO_COMPENSI),
                                          help="Il compenso viene registrato anche in prima nota: costo lordo, netto pagato e ritenute da versare.")

                if st.form_submit_button("Eroga Compenso e Calcola Franchigie"):
                    if staff_sel is None:
                        st.error("Scegli il collaboratore.")
                        st.stop()
                    coll_sel = staff_righe[int(staff_dict[staff_sel])] if staff_sel else None
                    if coll_sel is not None and coll_sel.tipo_contratto == "VOLONTARIO_RIMBORSO":
                        st.error("Ai volontari non si pagano compensi, solo rimborsi delle spese documentate (scheda «🚗 Rimborsi trasferta»). "
                                 "Se è un collaboratore pagato, cambia il tipo di rapporto nella scheda «👥 Collaboratori».")
                    elif importo_lordo > 0 and staff_sel:
                        try:
                            coll_id = int(staff_dict[staff_sel])

                            conn = get_ro_conn()
                            try:
                                prev_prog = conn.execute(
                                    "SELECT COALESCE(SUM(importo_lordo), 0.0) as tot FROM compensi_sportivi "
                                    "WHERE collaboratore_id = ? AND strftime('%Y', data_erogazione) = ?",
                                    [coll_id, anno_erog]
                                ).fetchone()[0]
                                successivi = conn.execute(
                                    "SELECT COUNT(*) FROM compensi_sportivi WHERE collaboratore_id = ? AND strftime('%Y', data_erogazione) = ? "
                                    "AND data_erogazione > ?", [coll_id, anno_erog, str(data_erog)]).fetchone()[0]
                            finally:
                                conn.close()

                            stima = ls.calcola(float(prev_prog), float(importo_lordo), data_erog.year, coll_sel.tipo_contratto,
                                               bool(int(coll_sel.altra_previdenza or 0)))
                            rit_inps, rit_irpef, importo_netto, new_prog = stima["ritenuta_inps"], stima["ritenuta_irpef"], stima["netto"], stima["progressivo"]

                            with db_write() as w_conn:
                                # Prima nota: costo lordo (e quota INPS della società) contro netto pagato e ritenute da versare
                                righe_comp = [(get_conto_id(w_conn, "40.01.001"), "Compenso lordo", float(importo_lordo), 0.0)]
                                if stima["inps_societa"] > 0:
                                    righe_comp.append((get_conto_id(w_conn, "40.01.007"), "Contributi INPS a carico della società (stima)", float(stima["inps_societa"]), 0.0))
                                righe_comp.append((get_conto_id(w_conn, CONTI_PAGAMENTO_COMPENSI[pagato_con]), "Netto pagato", 0.0, float(importo_netto)))
                                if rit_irpef > 0:
                                    righe_comp.append((get_conto_id(w_conn, "20.02.003"), "Ritenuta IRPEF da versare", 0.0, float(rit_irpef)))
                                if stima["contributo_inps"] > 0:
                                    righe_comp.append((get_conto_id(w_conn, "20.02.004"), "Contributi INPS da versare", 0.0, float(stima["contributo_inps"])))
                                coll_nome = staff_sel.split(" (")[0]
                                mov_comp = post_journal(w_conn, data_erog, f"Compenso {anno_erog}", f"{str(causale_c).strip()} - {coll_nome}", "ISTITUZIONALE", righe_comp)
                                w_conn.execute(
                                    "INSERT INTO compensi_sportivi (collaboratore_id, data_erogazione, causale, importo_lordo, progressivo_inps_anno, progressivo_irpef_anno, ritenuta_inps, ritenuta_irpef, importo_netto, movimento_id) "
                                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                    [coll_id, str(data_erog), str(causale_c).strip(), float(importo_lordo), float(new_prog), float(new_prog), float(rit_inps), float(rit_irpef), float(importo_netto), mov_comp]
                                )

                            st.session_state["flash"] = (f"Compenso erogato! Netto a pagare: {solleciti.euro(importo_netto)}, INPS a carico della società (stima): "
                                                         f"{solleciti.euro(stima['inps_societa'])} (Progressivo {anno_erog}: {solleciti.euro(new_prog)})")
                            if successivi:
                                st.session_state["flash"] += (f" ⚠️ Ci sono compensi con data successiva ({successivi}): le loro ritenute e i progressivi "
                                                              "non vengono ricalcolati, da verificare con il consulente del lavoro.")
                            st.rerun()
                        except Exception as ex_comp:
                            st.error(f"Errore durante l'erogazione del compenso: {ex_comp}")
            df_ultimi = leggi_df(
                "SELECT c.data_erogazione AS Data, a.denominazione AS Collaboratore, c.causale AS Causale, c.importo_lordo AS 'Lordo (€)', "
                "c.ritenuta_inps AS 'Ritenuta INPS (€)', c.ritenuta_irpef AS 'Ritenuta IRPEF (€)', c.importo_netto AS 'Netto (€)', "
                "c.progressivo_irpef_anno AS 'Progressivo anno (€)' "
                "FROM compensi_sportivi c JOIN collaboratori_sportivi s ON s.id = c.collaboratore_id JOIN anagrafiche a ON a.id = s.anagrafica_id "
                "ORDER BY c.data_erogazione DESC, c.id DESC LIMIT 100")
            if not df_ultimi.empty:
                st.markdown("**Ultimi compensi registrati**")
                tabella(df_ultimi, width="stretch", hide_index=True)

            # Ritenute e contributi trattenuti o dovuti, da versare con F24
            saldi_rit = saldi_conti_prima_del(datetime.date.today() + datetime.timedelta(days=1))
            da_versare_irpef = round(-saldi_rit.get("20.02.003", 0.0), 2) + 0.0  # + 0.0 evita «-0,00»
            da_versare_inps = round(-saldi_rit.get("20.02.004", 0.0), 2) + 0.0
            with st.expander(f"🏦 Ritenute e contributi da versare (F24): IRPEF {solleciti.euro(da_versare_irpef)} · INPS {solleciti.euro(da_versare_inps)}"):
                st.caption("Importi accumulati dai compensi registrati e non ancora versati. Il versamento si fa con F24 (di norma entro il 16 del mese "
                           "successivo al pagamento): i codici tributo e le scadenze vanno confermati con il consulente del lavoro.")
                with st.form("versamento_f24", clear_on_submit=True):
                    w1, w2, w3, w4 = st.columns(4)
                    data_f24 = w1.date_input("Data versamento", format="DD/MM/YYYY")
                    vers_irpef = w2.number_input("IRPEF versata (€)", min_value=0.0, step=10.0, value=max(da_versare_irpef, 0.0))
                    vers_inps = w3.number_input("INPS versata (€)", min_value=0.0, step=10.0, value=max(da_versare_inps, 0.0))
                    conto_f24 = w4.selectbox("Pagato con", ["BONIFICO", "PAYPAL", "CONTANTI"])
                    if st.form_submit_button("Registra il versamento"):
                        tot_f24 = round(vers_irpef + vers_inps, 2)
                        if tot_f24 <= 0:
                            st.error("Indica almeno un importo versato.")
                        else:
                            try:
                                with db_write() as w_conn:
                                    righe_f24 = []
                                    if vers_irpef > 0:
                                        righe_f24.append((get_conto_id(w_conn, "20.02.003"), "Versamento ritenute IRPEF", float(vers_irpef), 0.0))
                                    if vers_inps > 0:
                                        righe_f24.append((get_conto_id(w_conn, "20.02.004"), "Versamento contributi INPS", float(vers_inps), 0.0))
                                    righe_f24.append((get_conto_id(w_conn, CONTI_PAGAMENTO_COMPENSI[conto_f24]), "Pagamento F24", 0.0, tot_f24))
                                    post_journal(w_conn, data_f24, "F24", "Versamento ritenute e contributi collaboratori sportivi", "ISTITUZIONALE", righe_f24)
                                st.session_state["flash"] = f"Versamento F24 di {solleciti.euro(tot_f24)} registrato in prima nota."
                                st.rerun()
                            except Exception as ex_f24:
                                st.error(f"Errore nella registrazione del versamento: {ex_f24}")
        else:
            st.warning("Registra prima un collaboratore nella scheda «👥 Collaboratori».")

    if scheda_collab == schede_collab[2]:
        st.markdown("#### 📊 Compensi dell'anno per collaboratore")
        st.caption("Anno solare (dal 1° gennaio al 31 dicembre), come per la Certificazione Unica. "
                   f"Nessun contributo INPS fino a {solleciti.euro(ls.FRANCHIGIA_INPS, 0)} e nessuna IRPEF fino a {solleciti.euro(ls.FRANCHIGIA_IRPEF, 0)} all'anno. "
                   "Contributi e ritenute sono una stima da verificare con il consulente del lavoro; le soglie valgono sul totale "
                   "dei compensi sportivi che la persona riceve nell'anno anche da altre società, qui si contano solo i nostri.")
        anni_comp = leggi_df("SELECT DISTINCT strftime('%Y', data_erogazione) AS anno FROM compensi_sportivi WHERE data_erogazione IS NOT NULL")
        anni_r = sorted({str(datetime.date.today().year)} | {a for a in anni_comp["anno"].dropna()}, reverse=True)
        anno_r = st.selectbox("Anno", anni_r, key="riep_anno")
        df_tot_comp = leggi_df(
            "SELECT collaboratore_id, COUNT(*) AS n, SUM(importo_lordo) AS lordo, SUM(ritenuta_inps) AS inps, SUM(ritenuta_irpef) AS irpef, "
            "SUM(importo_netto) AS netto FROM compensi_sportivi WHERE strftime('%Y', data_erogazione) = ? GROUP BY collaboratore_id", [anno_r])
        df_tot_rimb = leggi_df(
            "SELECT anagrafica_id, SUM(totale_rimborso) AS rimborsi FROM rimborsi_trasferta WHERE strftime('%Y', data_partita) = ? GROUP BY anagrafica_id", [anno_r])
        df_riep = ls.riepilogo_annuale(df_staff, df_tot_comp, df_tot_rimb, int(anno_r))
        if df_riep.empty:
            st.info("Nessun collaboratore registrato.")
        else:
            t1, t2, t3, t4, t5 = st.columns(5)
            t1.metric("Lordo", solleciti.euro(df_riep['Lordo (€)'].sum()))
            t2.metric("Ritenute INPS", solleciti.euro(df_riep['Ritenute INPS (€)'].sum()))
            t3.metric("Ritenute IRPEF", solleciti.euro(df_riep['Ritenute IRPEF (€)'].sum()))
            t4.metric("Netto pagato", solleciti.euro(df_riep['Netto (€)'].sum()))
            t5.metric("INPS a carico società", solleciti.euro(df_riep['INPS a carico società (stima €)'].sum()))
            tabella(df_riep, width="stretch", hide_index=True)
            df_det = leggi_df(
                "SELECT a.denominazione AS Collaboratore, c.data_erogazione AS Data, c.causale AS Causale, c.importo_lordo AS 'Lordo (€)', "
                "c.ritenuta_inps AS 'Ritenuta INPS (€)', c.ritenuta_irpef AS 'Ritenuta IRPEF (€)', c.importo_netto AS 'Netto (€)' "
                "FROM compensi_sportivi c JOIN collaboratori_sportivi s ON s.id = c.collaboratore_id JOIN anagrafiche a ON a.id = s.anagrafica_id "
                "WHERE strftime('%Y', c.data_erogazione) = ? ORDER BY a.denominazione, c.data_erogazione", [anno_r])
            file_riep = excel_da_fogli([("Riepilogo", df_riep), ("Dettaglio compensi", df_det)],
                                       f"Compensi sportivi {comune.NOME_SOCIETA} - anno {anno_r}".replace("  ", " "))
            st.download_button(f"📥 Scarica il riepilogo {anno_r} (.xlsx)", file_riep, file_name=f"compensi_sportivi_{anno_r}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    if scheda_collab == schede_collab[3]:
        df_anag_sport = leggi_df("SELECT id, denominazione FROM anagrafiche WHERE tipo IN ('SOCIO_CALCIATORE', 'ALTRO', 'COLLABORATORE_SPORTIVO') ORDER BY denominazione")

        if not df_anag_sport.empty:
            a_dict = {row["denominazione"]: int(row["id"]) for _, row in df_anag_sport.iterrows()}
            with st.form("nuovo_rimborso", clear_on_submit=True):
                atleta_sel = st.selectbox("Atleta / Dirigente in Trasferta", list(a_dict.keys()), index=None,
                                          placeholder="Scrivi il nome per cercare o scegli dall'elenco")

                r1, r2, r3 = st.columns(3)
                data_partita = r1.date_input("Data Partita di Campionato", format="DD/MM/YYYY")
                incontro = r2.text_input("Incontro / Gara", value="Squadra Casa vs Squadra Ospite")
                luogo = r3.text_input("Luogo Trasferta")

                r4, r5, r6 = st.columns(3)
                km = r4.number_input("Km Percorsi", min_value=0.0)
                tariffa_aci = r5.number_input("Tariffa ACI per Km (€)", value=0.25)
                spese_doc = r6.number_input("Spese Piè di Lista (Autostrada/Pasto €)", min_value=0.0)

                if st.form_submit_button("Registra Distinta Rimborso Trasferta"):
                    if atleta_sel is None:
                        st.error("Scegli la persona che ha fatto la trasferta.")
                        st.stop()
                    tot_rimborso = (km * tariffa_aci) + spese_doc
                    if tot_rimborso > 0:
                        try:
                            with db_write() as w_conn:
                                w_conn.execute(
                                    "INSERT INTO rimborsi_trasferta (anagrafica_id, data_partita, incontro_calcio, luogo_trasferta, km_percorsi, tariffa_aci, spese_pie_di_lista, totale_rimborso) "
                                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                    [int(a_dict[atleta_sel]), str(data_partita), str(incontro).strip(), str(luogo).strip(), float(km), float(tariffa_aci), float(spese_doc), float(tot_rimborso)]
                                )
                            st.session_state["flash"] = f"Rimborso trasferta di {solleciti.euro(tot_rimborso)} registrato per {atleta_sel}!"
                            st.rerun()
                        except Exception as ex_r:
                            st.error(f"Errore durante il salvataggio del rimborso: {ex_r}")
