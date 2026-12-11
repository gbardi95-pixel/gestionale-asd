"""Pagina «Ricevute e quote»."""
from modules.pagine import comune
from modules.pagine.comune import tabella
import pandas as pd
import streamlit as st
from modules import qualifiche, quote, solleciti
from modules.pagine.comune import (pagine_menu, db_write, get_ro_conn, leggi_df, prossimo_numero, post_journal, riscrivi_movimento,
    leggi_impostazione, salva_impostazioni, CAUSALE_EROGAZIONE, CAMPI_SOCIETA, dati_societa, righe_incasso, emetti_ricevuta,
    salva_pdf_ricevuta, dividi_incasso, esercizio_corrente, parametri_esercizio, dati_quote, crediti_residui, azioni_ricevute, PAGAMENTI,
    stagione_sportiva, stagioni_vicine)

def movimento_ricevuta(conn, numero, data):
    """Id della scrittura di prima nota nata da una ricevuta (stesso numero e stessa data), None se non c'è."""
    r = conn.execute("SELECT id FROM movimenti_prima_nota WHERE numero_documento = ? AND data_registrazione = ? AND causale LIKE 'Incasso%' ORDER BY id LIMIT 1",
                     [str(numero).strip(), str(data)[:10]]).fetchone()
    return int(r[0]) if r else None

def modifica_ricevuta(w_conn, rid, numero, data, anagrafica_id, tipo_causale, dettaglio, importo, pagamento, pregresso, versante_nome, versante_cf, nome_socio):
    """Corregge una ricevuta già emessa: aggiorna anche la scrittura di prima nota collegata e la copia del PDF."""
    v = w_conn.execute("SELECT numero_ricevuta, data_emissione FROM ricevute_istituzionali WHERE id = ?", [int(rid)]).fetchone()
    mov_id = movimento_ricevuta(w_conn, v[0], v[1])
    causale = f"{tipo_causale} - {dettaglio}".strip(" -")
    w_conn.execute(
        "UPDATE ricevute_istituzionali SET numero_ricevuta = ?, data_emissione = ?, anagrafica_id = ?, causale = ?, importo = ?, modalita_pagamento = ?, "
        "credito_pregresso = ?, versante_nome = ?, versante_cf = ? WHERE id = ?",
        [str(numero).strip(), str(data), int(anagrafica_id), causale, float(importo), str(pagamento), int(pregresso),
         (versante_nome or "").strip() or None, (versante_cf or "").strip().upper() or None, int(rid)])
    righe = righe_incasso(w_conn, tipo_causale, importo, pagamento, pregresso)
    descrizione = f"Incasso {tipo_causale} - {nome_socio}".strip(" -")
    if mov_id is None:
        post_journal(w_conn, data, numero, descrizione, "ISTITUZIONALE", righe)
    else:
        riscrivi_movimento(w_conn, mov_id, righe, data_reg=data, num_doc=numero, causale=descrizione)
    salva_pdf_ricevuta(w_conn, rid)

def elimina_ricevuta(w_conn, rid):
    """Elimina una ricevuta e la sua scrittura di prima nota."""
    v = w_conn.execute("SELECT numero_ricevuta, data_emissione FROM ricevute_istituzionali WHERE id = ?", [int(rid)]).fetchone()
    mov_id = movimento_ricevuta(w_conn, v[0], v[1])
    if mov_id is not None:
        w_conn.execute("DELETE FROM righe_prima_nota WHERE movimento_id = ?", [mov_id])
        w_conn.execute("DELETE FROM movimenti_prima_nota WHERE id = ?", [mov_id])
    w_conn.execute("DELETE FROM ricevute_istituzionali WHERE id = ?", [int(rid)])

def pagina_ricevute():
    st.subheader(":material/receipt_long: Emissione di ricevute istituzionali e quote associative")

    societa_ric = dati_societa()
    mancanti_soc = [CAMPI_SOCIETA["societa_" + k] for k in ("sede", "cf") if not societa_ric.get({"cf": "codice_fiscale"}.get(k, k))]
    with st.expander("🏛️ Dati dell'associazione stampati sulle ricevute" + (" ⚠️ da completare" if mancanti_soc else "")):
        with st.form("dati_societa"):
            nuovi_soc = {chiave: st.text_input(etichetta, value=leggi_impostazione(chiave, comune.NOME_SOCIETA if chiave == "societa_denominazione" else ""))
                         for chiave, etichetta in CAMPI_SOCIETA.items()}
            if st.form_submit_button("💾 Salva i dati dell'associazione"):
                with db_write() as w_conn:
                    salva_impostazioni(w_conn, {k: v.strip() for k, v in nuovi_soc.items()})
                st.session_state["flash"] = "Dati dell'associazione salvati."
                st.rerun()

    if "tesseramento" in pagine_menu():
        st.page_link(pagine_menu()["tesseramento"], label="Tesseramento di una persona nuova, con certificato e ricevuta in un solo passaggio", icon="📝")
    with st.expander("➕ Aggiungi una persona che non si tessera (es. chi fa un'erogazione liberale)"):
        with st.form("nuovo_socio_fast", clear_on_submit=True):
            s_nome = st.text_input("Cognome e Nome / Ragione Sociale*")
            s_cf = st.text_input("Codice Fiscale")
            s_tel = st.text_input("Telefono")
            s_email = st.text_input("Email")
            if st.form_submit_button("Salva Socio"):
                if s_nome:
                    try:
                        with db_write() as w_conn:
                            w_conn.execute(
                                "INSERT INTO anagrafiche (tipo, denominazione, codice_fiscale, telefono, email) VALUES ('SOCIO_CALCIATORE', ?, ?, ?, ?)",
                                [str(s_nome).strip(), str(s_cf).strip().upper() or None, str(s_tel).strip() or None, str(s_email).strip() or None]
                            )
                        st.session_state["flash"] = f"Socio '{s_nome}' aggiunto con successo!"
                        st.rerun()
                    except Exception as ex_s:
                        st.error(f"Errore durante il salvataggio del socio: {ex_s}")

    df_soci = leggi_df(
        "SELECT id, denominazione, codice_fiscale FROM anagrafiche WHERE tipo IN ('SOCIO_CALCIATORE', 'ALTRO') ORDER BY denominazione")

    if not df_soci.empty:
        st.markdown("### 📝 Nuova Ricevuta di Incasso")
        soci_dict = {f"{row['denominazione']} (CF: {row['codice_fiscale'] or 'N.D.'})": int(row["id"]) for _, row in df_soci.iterrows()}

        with st.form("nuova_ricevuta", clear_on_submit=True):
            col1, col2, col3 = st.columns(3)
            data_ric = col1.date_input("Data Emissione", format="DD/MM/YYYY")
            anno_ric = str(data_ric.year)

            next_num = prossimo_numero("ricevute_istituzionali", "numero_ricevuta", "data_emissione", anno_ric)

            num_ric = col2.text_input("Numero Ricevuta (Progressivo automatico)", value=f"{next_num}/{anno_ric}")
            socio_sel = col3.selectbox("Socio / Tesserato / Versante", list(soci_dict.keys()), index=None,
                                       placeholder="Scrivi il nome per cercare o scegli dall'elenco")

            c4, c5, c6 = st.columns(3)
            tipo_causale = c4.selectbox("Tipologia", ["Quota Associativa Annua", "Quota Iscrizione e Frequenza Campionato", "Contributo Istituzionale Straordinario",
                                                      CAUSALE_EROGAZIONE],
                                        help="Erogazione liberale: donazione senza nulla in cambio; non conta come quota versata.")
            causale_custom = c5.text_input("Dettaglio / Anno Sociale", value=f"Anno {anno_ric}")
            importo = c6.number_input("Importo Incassato (€)", min_value=0.01, step=10.0)

            c_pag, c_stag = st.columns(2)
            pagamento = c_pag.selectbox("Modalità Pagamento", ["BONIFICO", "POS", "PAYPAL", "CONTANTI"],
                                        help="Per la detrazione delle spese sportive dei ragazzi serve un pagamento tracciabile (non contanti).")
            competenza = c_stag.selectbox("Stagione di competenza", [None] + stagioni_vicine(), format_func=lambda s: s or "Quella della data",
                                          help="Cambiala se la somma riguarda un'altra stagione, es. un acconto pagato prima che inizi.")
            v1, v2 = st.columns(2)
            versante_nome = v1.text_input("Pagato da (solo se diverso, es. il genitore)",
                                          help="Per la detrazione delle spese sportive dei figli la ricevuta deve indicare chi ha pagato.")
            versante_cf = v2.text_input("Codice fiscale di chi ha pagato")
            pregresso = st.checkbox(
                "Incasso di una quota precedente (arretrato o credito di apertura)",
                help="La ricevuta riduce il credito verso il socio invece di registrare un nuovo ricavo, che è già stato contato nell'esercizio in cui la quota era dovuta.")
            dividi_erog = st.checkbox(
                "Se si versa più della quota ancora dovuta, la parte in più è un'erogazione liberale (due ricevute)", value=True,
                help="Solo la parte versata volontariamente oltre la quota ordinaria può essere un'erogazione liberale (Agenzia delle Entrate, "
                     "risoluzione 59/E del 2017): l'app emette una ricevuta per la quota e una per l'erogazione. "
                     "Togli la spunta se la somma in più è un errore da restituire o riguarda un'altra persona.")

            if st.form_submit_button("Emetti Ricevuta e Registra in Prima Nota"):
                if socio_sel is None:
                    st.error("Scegli la persona a cui intestare la ricevuta.")
                    st.stop()
                socio_altrove_ric = leggi_df("SELECT COALESCE(MAX(socio_altra_societa), 0) AS s FROM tesserati_calcio WHERE anagrafica_id = ?",
                                             [int(soci_dict[socio_sel])])["s"].iloc[0]
                if pregresso and tipo_causale == CAUSALE_EROGAZIONE:
                    st.error("Un'erogazione liberale non incassa quote degli esercizi precedenti: togli la spunta sulla quota pregressa.")
                elif socio_altrove_ric and "Associativa" in tipo_causale:
                    st.error("Questa persona è socia di un'altra società e qui ha solo la scheda attività: non può versare la quota associativa. "
                             "Scegli «Quota Iscrizione e Frequenza Campionato».")
                elif importo > 0:
                    aid_ric = int(soci_dict[socio_sel])
                    nome_ric = socio_sel.split(" (CF:")[0]
                    try:
                        quota_ric, erog_ric, num_erog = dividi_incasso(aid_ric, data_ric, num_ric, tipo_causale, importo, pregresso, dividi_erog,
                                                                      competenza=competenza)
                        with db_write() as w_conn:
                            emetti_ricevuta(w_conn, num_ric, data_ric, aid_ric, tipo_causale, causale_custom, quota_ric, pagamento, pregresso,
                                            versante_nome, versante_cf, nome_ric, competenza=competenza)
                            if num_erog:
                                emetti_ricevuta(w_conn, num_erog, data_ric, aid_ric, CAUSALE_EROGAZIONE, causale_custom, erog_ric, pagamento, False,
                                                versante_nome, versante_cf, nome_ric, competenza=competenza)

                        st.session_state["flash"] = (
                            f"Ricevute N. {num_ric} (quota {solleciti.euro(quota_ric)}) e N. {num_erog} (erogazione liberale {solleciti.euro(erog_ric)}) emesse e contabilizzate."
                            if num_erog else f"Ricevuta N. {num_ric} emessa e contabilizzata con successo!") + " Il PDF si scarica dal registro qui sotto."
                        st.rerun()
                    except Exception as ex_ric:
                        st.error(f"Errore durante l'emissione della ricevuta: {ex_ric}")
                else:
                    st.error("Inserisci un importo valido maggiore di zero.")
    else:
        st.info("Nessun socio presente in anagrafica. Registra un nuovo socio per emettere le ricevute.")

    ini_ec, fin_ec, etich_ec = esercizio_corrente()
    etich_st = stagione_sportiva()[2]
    df_tess_ric, df_vers_ric = dati_quote(etich_st)
    df_sit_ric = quote.situazione_quote(df_tess_ric, parametri_esercizio(etich_st), df_vers_ric)
    da_pagare = df_sit_ric[df_sit_ric["Da versare (€)"] > 0]
    if not da_pagare.empty:
        with st.expander(f"📋 Quote della stagione {etich_st} ancora da versare: {len(da_pagare)} persone, {solleciti.euro(da_pagare['Da versare (€)'].sum())}"):
            tabella(da_pagare.drop(columns=["anagrafica_id"]), width="stretch", hide_index=True)
            st.caption("Importi dai Parametri Stagione (o dalla quota personalizzata della persona), meno le ricevute della stagione.")
    df_res_soci = crediti_residui(etich_ec, ini_ec, fin_ec, "SOCIO")
    if not df_res_soci.empty:
        with st.expander(f"💰 Quote precedenti da incassare (esercizio {etich_ec}): {solleciti.euro(df_res_soci['residuo'].clip(lower=0).sum())}"):
            st.caption("Crediti dell'apertura e arretrati delle stagioni chiuse, meno le ricevute emesse come «incasso di una quota precedente».")
            tabella(df_res_soci.rename(columns={"denominazione": "Socio", "iniziale": "Credito iniziale (€)", "incassato": "Incassato (€)",
                                                     "residuo": "Da incassare (€)", "addebitato": "Arretrati chiusi (€)"}).drop(columns=["anagrafica_id"]),
                         width="stretch", hide_index=True)

    st.divider()
    st.markdown("### 📖 Registro Ricevute Istituzionali Emesse")
    df_ric = leggi_df(
        """
        SELECT r.id, r.numero_ricevuta as 'N. Ricevuta', r.data_emissione as Data, a.denominazione as Socio,
               r.versante_nome as 'Pagato da', r.causale as Causale, r.importo as 'Importo (€)', r.modalita_pagamento as Pagamento,
               a.telefono, a.email
        FROM ricevute_istituzionali r
        JOIN anagrafiche a ON r.anagrafica_id = a.id
        ORDER BY r.id DESC
        """)
    vista_ric = df_ric.drop(columns=["id", "telefono", "email"]).copy()
    vista_ric["Data"] = pd.to_datetime(vista_ric["Data"], errors="coerce")  # resta una data: la colonna si ordina bene
    vista_ric["Pagato da"] = vista_ric["Pagato da"].fillna("")
    vista_ric["Pagamento"] = [PAGAMENTI.get(p, qualifiche.testo(p)) for p in vista_ric["Pagamento"]]
    tabella(vista_ric, width="stretch", hide_index=True, column_config={"Data": st.column_config.DateColumn(format="DD/MM/YYYY")})
    if not df_ric.empty:
        etichette_ric = {f"N. {r['N. Ricevuta']} · {r['Socio']} · {solleciti.euro(float(r['Importo (€)']))}": int(r["id"]) for _, r in df_ric.iterrows()}
        scelta_ric = st.selectbox("Ricevuta da stampare o inviare", list(etichette_ric), key="ric_pdf_sel")
        if mancanti_soc:
            st.caption("⚠️ Completa i dati dell'associazione (in alto) prima di consegnare le ricevute: " + ", ".join(mancanti_soc) + ".")
        r_sel = df_ric[df_ric["id"] == etichette_ric[scelta_ric]].iloc[0]
        vuoto = lambda v: "" if v is None or pd.isna(v) else str(v)
        azioni_ricevute([(int(r_sel["id"]), r_sel["N. Ricevuta"], r_sel["Causale"], float(r_sel["Importo (€)"]))],
                        r_sel["Socio"], vuoto(r_sel["telefono"]), vuoto(r_sel["email"]), "ric_reg")
        modifica_ricevuta_ui(int(r_sel["id"]), df_soci)

def modifica_ricevuta_ui(rid, df_soci):
    """Riquadro per correggere o eliminare la ricevuta scelta nel registro."""
    ric = leggi_df("SELECT * FROM ricevute_istituzionali WHERE id = ?", [int(rid)]).iloc[0]
    tipi = ["Quota Associativa Annua", "Quota Iscrizione e Frequenza Campionato", "Contributo Istituzionale Straordinario", CAUSALE_EROGAZIONE]
    tipo_att = next((t for t in tipi if str(ric["causale"]).startswith(t)), None)
    if tipo_att is None:  # causale scritta in altro modo: la si tiene intera come tipologia
        tipo_att = str(ric["causale"])
        tipi = tipi + [tipo_att]
    dettaglio_att = str(ric["causale"])[len(tipo_att):].lstrip(" -")
    persone = {f"{r['denominazione']} (CF: {r['codice_fiscale'] or 'N.D.'})": int(r["id"]) for _, r in df_soci.iterrows()}
    if int(ric["anagrafica_id"]) not in persone.values():
        den = leggi_df("SELECT denominazione FROM anagrafiche WHERE id = ?", [int(ric["anagrafica_id"])])["denominazione"].iloc[0]
        persone = {f"{den} (CF: N.D.)": int(ric["anagrafica_id"]), **persone}
    nomi_persone = list(persone)
    idx_persona = list(persone.values()).index(int(ric["anagrafica_id"]))
    pagamenti = ["BONIFICO", "POS", "PAYPAL", "CONTANTI"]
    testo = lambda v: "" if v is None or pd.isna(v) else str(v)
    with st.expander("✏️ Correggi o elimina questa ricevuta"):
        st.caption("Se cambi data, importo, tipologia o modalità di pagamento, si aggiorna anche la registrazione in Prima nota e il PDF. "
                   "Se la ricevuta era già stata consegnata, riconsegna il PDF corretto.")
        k = f"ric_mod_{rid}_"
        with st.form(f"modifica_ricevuta_{rid}"):
            c1, c2, c3 = st.columns(3)
            data_m = c1.date_input("Data emissione", value=pd.to_datetime(ric["data_emissione"]).date(), format="DD/MM/YYYY", key=k + "data")
            num_m = c2.text_input("Numero ricevuta", value=testo(ric["numero_ricevuta"]), key=k + "num")
            persona_m = c3.selectbox("Persona", nomi_persone, index=idx_persona, key=k + "persona")
            c4, c5, c6 = st.columns(3)
            tipo_m = c4.selectbox("Tipologia", tipi, index=tipi.index(tipo_att), key=k + "tipo")
            det_m = c5.text_input("Dettaglio / Anno Sociale", value=dettaglio_att, key=k + "det")
            imp_m = c6.number_input("Importo (€)", min_value=0.01, step=10.0, value=float(ric["importo"]), key=k + "imp")
            pag_att = testo(ric["modalita_pagamento"])
            pag_m = st.selectbox("Modalità pagamento", pagamenti, index=pagamenti.index(pag_att) if pag_att in pagamenti else 3, key=k + "pag")
            v1, v2 = st.columns(2)
            vers_m = v1.text_input("Pagato da (solo se diverso)", value=testo(ric["versante_nome"]), key=k + "vn")
            vers_cf_m = v2.text_input("Codice fiscale di chi ha pagato", value=testo(ric["versante_cf"]), key=k + "vc")
            preg_m = st.checkbox("Incasso di una quota precedente (arretrato o credito di apertura)",
                                 value=bool(ric["credito_pregresso"]), key=k + "preg")
            if st.form_submit_button("💾 Salva le correzioni", type="primary"):
                anno_m = str(data_m.year)
                errore_num = None
                if f"/{anno_m}" not in num_m:
                    errore_num = f"Il numero '{num_m.strip()}' non contiene l'anno della data ({anno_m}): correggilo, es. 1/{anno_m}."
                elif num_m.strip() != testo(ric["numero_ricevuta"]).strip() and get_ro_conn().execute(
                        "SELECT COUNT(*) FROM ricevute_istituzionali WHERE numero_ricevuta = ? AND id <> ?", [num_m.strip(), int(rid)]).fetchone()[0]:
                    errore_num = f"Il numero '{num_m.strip()}' è già stato usato: scegline un altro."
                if preg_m and tipo_m == CAUSALE_EROGAZIONE:
                    st.error("Un'erogazione liberale non incassa quote degli esercizi precedenti: togli la spunta sulla quota pregressa.")
                elif errore_num:
                    st.error(errore_num)
                else:
                    try:
                        with db_write() as w_conn:
                            modifica_ricevuta(w_conn, rid, num_m, data_m, persone[persona_m], tipo_m, det_m.strip(), imp_m, pag_m, preg_m,
                                              vers_m, vers_cf_m, persona_m.split(" (CF:")[0])
                        st.session_state["flash"] = f"Ricevuta N. {num_m.strip()} corretta. Il PDF è stato rifatto."
                        st.rerun()
                    except Exception as ex_m:
                        st.error(f"Errore durante il salvataggio: {ex_m}")
        conferma = st.checkbox("Confermo di voler eliminare questa ricevuta (e la sua registrazione in Prima nota)", key=k + "conferma")
        if st.button("🗑️ Elimina la ricevuta", key=k + "elimina", disabled=not conferma):
            try:
                with db_write() as w_conn:
                    elimina_ricevuta(w_conn, rid)
                st.session_state["flash"] = f"Ricevuta N. {testo(ric['numero_ricevuta'])} eliminata."
                st.rerun()
            except Exception as ex_e:
                st.error(f"Errore durante l'eliminazione: {ex_e}")
