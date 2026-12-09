"""Pagina «Sponsor e pubblicità»."""
import streamlit as st
from modules import esercizio, solleciti
from modules.pagine.comune import (tabella, db_write, get_ro_conn, leggi_df, get_conto_id, prossimo_numero, controlla_numero_documento,
    post_journal, esercizio_corrente, crediti_residui, registra_fattura_sponsor, importa_fatture_elettroniche)

# ---------------------------------------------------------
# 4. SPONSOR & PUBBLICITÀ (REGIME LEGGE 398/91)
# ---------------------------------------------------------
def pagina_sponsor():
    st.subheader(":material/business: Fatture di sponsorizzazione e prospetto 398/91")

    with st.expander("➕ Aggiungi Nuova Azienda Sponsor"):
        with st.form("nuovo_sponsor", clear_on_submit=True):
            s_nome = st.text_input("Ragione Sociale Sponsor*")
            s_piva = st.text_input("Partita IVA")
            s_cf = st.text_input("Codice Fiscale")
            s_sdi = st.text_input("Codice Destinatario SDI", value="0000000")
            if st.form_submit_button("Salva Sponsor"):
                if s_nome:
                    try:
                        with db_write() as w_conn:
                            w_conn.execute(
                                "INSERT INTO anagrafiche (tipo, denominazione, partita_iva, codice_fiscale, codice_destinatario) VALUES ('SPONSOR', ?, ?, ?, ?)",
                                [str(s_nome).strip(), str(s_piva).strip(), str(s_cf).strip(), str(s_sdi).strip()]
                            )
                        st.session_state["flash"] = f"Sponsor '{s_nome}' registrato!"
                        st.rerun()
                    except Exception as ex_sp:
                        st.error(f"Errore durante il salvataggio dello sponsor: {ex_sp}")

    importa_fatture_elettroniche("sponsor")
    df_sponsor = leggi_df("SELECT id, denominazione FROM anagrafiche WHERE tipo='SPONSOR' ORDER BY denominazione")

    if not df_sponsor.empty:
        st.markdown("### 📝 Registrazione Fattura Emessa allo Sponsor")
        spon_dict = {row["denominazione"]: int(row["id"]) for _, row in df_sponsor.iterrows()}

        with st.form("nuova_fattura_sponsor", clear_on_submit=True):
            col1, col2, col3 = st.columns(3)
            data_fat = col2.date_input("Data Fattura", format="DD/MM/YYYY")
            anno_fat = str(data_fat.year)

            next_fat_num = prossimo_numero("fatture_sponsor_398", "numero_fattura", "data_fattura", anno_fat)

            num_fat = col1.text_input("Numero Fattura", value=f"{next_fat_num}/{anno_fat}/398")
            spon_sel = col3.selectbox("Azienda Sponsor", list(spon_dict.keys()), index=None, placeholder="Scrivi il nome per cercare o scegli dall'elenco")

            oggetto = st.text_input("Oggetto del Contratto", value="Sponsorizzazione e cartellonistica campo da gioco Campionato Calcio a 11")
            imponibile = st.number_input("Imponibile (€)", min_value=0.01, step=100.0)
            aliquota = 22.0

            if st.form_submit_button("Registra Fattura 398/91 in Archivio e Registro"):
                if spon_sel is None:
                    st.error("Scegli l'azienda sponsor.")
                    st.stop()
                if imponibile > 0:
                    try:
                        iva_totale = round(imponibile * (aliquota / 100), 2)
                        totale_fattura = round(imponibile + iva_totale, 2)

                        conn = get_ro_conn()
                        try:
                            errore_num = controlla_numero_documento(conn, "fatture_sponsor_398", "numero_fattura", num_fat, data_fat.year)
                            if errore_num:
                                raise ValueError(errore_num)
                        finally:
                            conn.close()

                        with db_write() as w_conn:
                            registra_fattura_sponsor(w_conn, num_fat, data_fat, spon_dict[spon_sel], spon_sel, oggetto, float(imponibile),
                                                     aliquota, iva_totale, totale_fattura)

                        st.session_state["flash"] = f"Fattura Sponsor {num_fat} registrata con successo!"
                        st.rerun()
                    except Exception as ex_fat:
                        st.error(f"Errore durante la registrazione della fattura: {ex_fat}")

        # Incasso del pagamento: chiude il credito verso lo sponsor (fatture dell'esercizio o crediti di apertura)
        st.markdown("### 💶 Incasso da Sponsor")
        ini_ec, fin_ec, etich_ec = esercizio_corrente()
        if leggi_df("SELECT COUNT(*) AS n FROM aperture_esercizio WHERE esercizio = ?", [etich_ec])["n"].iloc[0] == 0:
            st.caption(f"ℹ️ L'esercizio {etich_ec} non è ancora stato aperto (Prima Nota → Apertura esercizio): "
                       "i crediti verso sponsor degli anni precedenti non sono conteggiati.")
        df_res_sp = crediti_residui(etich_ec, ini_ec, fin_ec, "SPONSOR")
        if not df_res_sp.empty:
            tabella(df_res_sp.rename(columns={"denominazione": "Sponsor", "iniziale": "Credito di apertura (€)", "addebitato": "Fatturato (€)",
                                                   "incassato": "Incassato (€)", "residuo": "Da incassare (€)"}).drop(columns=["anagrafica_id"]),
                         width="stretch", hide_index=True)
            st.caption(f"Esercizio {etich_ec}: credito di apertura + fatture emesse nell'esercizio − incassi registrati.")
        with st.form("incasso_sponsor", clear_on_submit=True):
            i1, i2, i3, i4 = st.columns(4)
            spon_inc = i1.selectbox("Sponsor", list(spon_dict.keys()), key="inc_sponsor", index=None, placeholder="Scrivi per cercare")
            data_inc = i2.date_input("Data incasso", format="DD/MM/YYYY")
            importo_inc = i3.number_input("Importo incassato (€)", min_value=0.01, step=50.0)
            modo_inc = i4.selectbox("Modalità", ["BONIFICO", "POS", "PAYPAL", "CONTANTI"])
            rif_inc = st.text_input("Riferimento (es. saldo fattura n. ...)")
            if st.form_submit_button("Registra incasso"):
                if spon_inc is None:
                    st.error("Scegli lo sponsor.")
                    st.stop()
                try:
                    with db_write() as w_conn:
                        acc_fin = get_conto_id(w_conn, {"BONIFICO": "10.01.001", "POS": "10.01.001", "PAYPAL": "10.01.003"}.get(modo_inc, "10.01.002"))
                        acc_cred = get_conto_id(w_conn, esercizio.CONTO_CREDITI_SPONSOR)
                        mov_id = post_journal(w_conn, data_inc, rif_inc or "Incasso sponsor", f"Incasso da sponsor {spon_inc}", "COMMERCIALE_398",
                                              [(acc_fin, f"Incasso {spon_inc}", float(importo_inc), 0.0),
                                               (acc_cred, f"Credito v/Sponsor {spon_inc}", 0.0, float(importo_inc))])
                        w_conn.execute(
                            "INSERT INTO incassi_sponsor (sponsor_id, data_incasso, importo, modalita_pagamento, riferimento, movimento_id) VALUES (?, ?, ?, ?, ?, ?)",
                            [int(spon_dict[spon_inc]), str(data_inc), float(importo_inc), modo_inc, rif_inc.strip() or None, mov_id])
                    st.session_state["flash"] = f"Incasso di {solleciti.euro(importo_inc)} da {spon_inc} registrato."
                    st.rerun()
                except Exception as ex_inc:
                    st.error(f"Errore durante la registrazione dell'incasso: {ex_inc}")

    st.divider()
    st.markdown("### 📖 Registro Cronologico Sponsorizzazioni (D.M. 11/02/1997)")
    df_reg398 = leggi_df(
        """
        SELECT f.numero_fattura as N_Doc, f.data_fattura as Data, s.denominazione as Sponsor,
               f.imponibile as 'Imponibile (€)', f.iva_totale as 'IVA 22% (€)', f.totale_fattura as 'Totale (€)',
               f.iva_da_versare_50 as 'IVA 50% Erario (€)', f.stima_ires_3 as 'Stima IRES 24% su 3% (€)'
        FROM fatture_sponsor_398 f
        JOIN anagrafiche s ON f.sponsor_id = s.id
        ORDER BY f.id DESC
        """)
    tabella(df_reg398, width="stretch")
