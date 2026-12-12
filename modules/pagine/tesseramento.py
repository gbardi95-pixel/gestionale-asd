"""Pagina «Nuovo tesseramento»."""
import datetime
import pandas as pd
import streamlit as st
from modules import esercizio, incarichi, quote, solleciti
from modules.pagine.comune import (ETICHETTE_SQUADRE, db_write, leggi_df, prossimo_numero, CAUSALE_EROGAZIONE, emetti_ricevuta,
    dividi_incasso, mese_inizio_esercizio, parametri_esercizio, dati_quote, scegli_qualifica, avviso_presidente, azioni_ricevute, PAGAMENTI,
    stagione_sportiva, stagioni_vicine)

# ---------------------------------------------------------
# 3-bis. NUOVO TESSERAMENTO (pensato per il telefono: una colonna, solo i dati che servono al campo)
# ---------------------------------------------------------
# tipo di tesseramento -> (tipo tessera, gioca, socio di un'altra società)
TIPI_TESSERAMENTO = {"Atleta": ("A", True, False), "Dirigente": ("D", False, False), "Dirigente che gioca": ("D/A", True, False),
                     "Socio di un'altra società (qui solo scheda attività)": (None, True, True)}

def pagina_tesseramento():
    st.subheader(":material/edit_note: Nuovo tesseramento")
    esito = st.session_state.get("esito_tesseramento")
    if esito:
        st.success(esito["messaggio"])
        if esito["ricevute"]:
            azioni_ricevute(esito["ricevute"], esito["nome"], esito["telefono"], esito["email"], "tess_esito")
        if st.button("➕ Nuovo tesseramento", type="primary", width="stretch"):
            st.session_state.pop("esito_tesseramento")
            st.session_state["tess_n"] = st.session_state.get("tess_n", 0) + 1
            st.rerun()
        return

    k = f"tess{st.session_state.get('tess_n', 0)}_"  # chiavi nuove a ogni tesseramento: i campi ripartono vuoti
    oggi = datetime.date.today()
    etich_t = stagione_sportiva(oggi)[2]
    parametri_t = parametri_esercizio(etich_t)
    nuova = st.segmented_control("Persona", ["Nuova", "Già in anagrafica"], default="Nuova", key=k + "chi",
                                 label_visibility="collapsed") != "Già in anagrafica"

    if nuova:
        st.markdown("**👤 Persona**")
        nome = st.text_input("Cognome e nome*", key=k + "nome")
        cf = st.text_input("Codice fiscale", key=k + "cf", max_chars=16)
        telefono = st.text_input("Telefono (per WhatsApp)", key=k + "tel", placeholder="es. 333 1234567")
        email = st.text_input("Email", key=k + "email")
        tipo_t = st.selectbox("Tesseramento", list(TIPI_TESSERAMENTO), key=k + "tipo")
        tipo_tessera, gioca, socio_altrove = TIPI_TESSERAMENTO[tipo_t]
        squadra = st.selectbox("Squadra", list(ETICHETTE_SQUADRE), format_func=ETICHETTE_SQUADRE.get,
                               index=list(ETICHETTE_SQUADRE).index("STAFF" if not gioca else "PRIMA_SQUADRA"), key=k + "sq")
        ruolo_campo = scegli_qualifica(st, "ruolo_campo", vuoto="Da completare", key=k + "campo_ruolo") if gioca else None
        ruolo_staff = scegli_qualifica(st, "ruolo_staff", key=k + "staff")
        carica = scegli_qualifica(st, "carica", key=k + "carica", help="Solo per chi è nel consiglio direttivo della società.")
        with st.expander("Tessera e documento (facoltativi)"):
            matricola = st.text_input("Numero tessera o scheda attività", key=k + "mat")
            tipo_doc = st.text_input("Documento d'identità (es. CIE, C.I., PT)", key=k + "tdoc")
            num_doc = st.text_input("Numero del documento", key=k + "ndoc")
        st.markdown("**🩺 Certificato medico**" + ("" if gioca else " (facoltativo)"))
        st.caption("Se non è ancora stato consegnato lascia vuoto: comparirà tra i certificati mancanti." if gioca
                   else "Chi non gioca non ha l'obbligo: se c'è, puoi segnarlo.")
        data_ril = st.date_input("Rilasciato il", value=None, format="DD/MM/YYYY", key=k + "ril")
        data_scad = st.date_input("Scade il", value=None, format="DD/MM/YYYY", key=k + "scad")
        riga_quota = pd.DataFrame([{"anagrafica_id": 0, "denominazione": nome, "categoria": squadra, "tipo_tessera": tipo_tessera,
                                    "gioca": int(gioca), "numero_scheda_attivita": None, "socio_altra_societa": int(socio_altrove),
                                    "quota_stagionale": 0}])
        da_versare = float(quote.situazione_quote(riga_quota, parametri_t, None)["Da versare (€)"].iloc[0])
        aid = None
    else:
        df_pers = leggi_df("SELECT id, denominazione, codice_fiscale, telefono, email FROM anagrafiche "
                           "WHERE tipo IN ('SOCIO_CALCIATORE', 'ALTRO') ORDER BY denominazione")
        if df_pers.empty:
            st.info("Nessuna persona in anagrafica.")
            return
        aid = st.selectbox("Chi paga la quota", [int(x) for x in df_pers["id"]], index=None, placeholder="Scrivi il nome per cercare",
                           format_func=lambda x: df_pers.loc[df_pers["id"] == x, "denominazione"].iloc[0], key=k + "pers")
        if aid is None:
            return
        pers = df_pers[df_pers["id"] == aid].iloc[0]
        nome = pers["denominazione"]
        testo_o_vuoto = lambda v: "" if v is None or pd.isna(v) else str(v)
        telefono = st.text_input("Telefono (per WhatsApp)", value=testo_o_vuoto(pers["telefono"]), key=k + "tel")
        email = st.text_input("Email", value=testo_o_vuoto(pers["email"]), key=k + "email")
        df_t, df_v = dati_quote(etich_t)
        sit = quote.situazione_quote(df_t, parametri_t, df_v)
        riga = sit[sit["anagrafica_id"] == aid]
        da_versare = float(riga["Da versare (€)"].iloc[0]) if not riga.empty else None
        socio_altrove = bool(leggi_df("SELECT COALESCE(MAX(socio_altra_societa), 0) AS s FROM tesserati_calcio WHERE anagrafica_id = ?",
                                      [aid])["s"].iloc[0])
        if da_versare is None:
            st.caption("Questa persona non è tra i tesserati attivi: l'importo non viene proposto.")

    st.markdown("**💶 Quota**")
    incassa = st.toggle("Incassa ora la quota ed emetti la ricevuta", value=True, key=k + "incassa")
    importo = pagamento = competenza = None
    versante_nome = versante_cf = ""
    if incassa:
        if da_versare is not None:
            st.caption(f"Quota ancora da versare per la stagione {etich_t}: {solleciti.euro(max(da_versare, 0))}"
                       + (" (quote della stagione non ancora impostate in Parametri stagione)" if parametri_t.empty else ""))
        importo = st.number_input("Importo incassato (€)", min_value=0.0, step=5.0, value=max(float(da_versare or 0), 0.0),
                                  key=f"{k}imp_{da_versare}")
        pagamento = st.segmented_control("Pagamento", list(PAGAMENTI), format_func=PAGAMENTI.get, key=k + "pag")
        competenza = st.selectbox("Stagione di competenza", stagioni_vicine(), index=1, key=k + "stag")
        if pagamento == "CONTANTI":
            st.caption("Per la detrazione delle spese sportive dei ragazzi serve un pagamento tracciabile (non contanti).")
        with st.expander("Paga un genitore o un'altra persona"):
            versante_nome = st.text_input("Nome di chi paga", key=k + "vnome",
                                          help="Per la detrazione delle spese sportive dei figli la ricevuta deve indicare chi ha pagato.")
            versante_cf = st.text_input("Codice fiscale di chi paga", key=k + "vcf", max_chars=16)

    if not st.button("💾 Salva" + (" ed emetti la ricevuta" if incassa else " il tesseramento"), type="primary", width="stretch", key=k + "salva"):
        return
    nome = str(nome or "").strip()
    cf = str(cf).strip().upper() if nuova else ""
    errore = None
    if nuova and not nome:
        errore = "Scrivi cognome e nome."
    elif nuova and cf and not leggi_df("SELECT id FROM anagrafiche WHERE UPPER(codice_fiscale) = ?", [cf]).empty:
        errore = "Questo codice fiscale è già in anagrafica: scegli «Già in anagrafica»."
    elif nuova and data_ril and data_scad and data_scad <= data_ril:
        errore = "La scadenza del certificato deve essere dopo la data di rilascio."
    elif incassa and not importo:
        errore = "Scrivi l'importo incassato, oppure togli «Incassa ora la quota»."
    elif incassa and not pagamento:
        errore = "Scegli come è stato pagato."
    if errore:
        st.error(errore)
        return
    causale = "Quota Iscrizione e Frequenza Campionato" if socio_altrove else "Quota Associativa Annua"
    dettaglio = f"Anno {oggi.year}"
    num_ric = f"{prossimo_numero('ricevute_istituzionali', 'numero_ricevuta', 'data_emissione', str(oggi.year))}/{oggi.year}"
    avviso_pres = ""
    try:
        quota_ric, erog_ric, num_erog = (dividi_incasso(aid, oggi, num_ric, causale, importo, False, not parametri_t.empty, da_versare,
                                                       competenza=competenza)
                                         if incassa else (0.0, 0.0, None))
        ricevute = []
        with db_write() as w_conn:
            if nuova:
                aid = w_conn.execute(
                    "INSERT INTO anagrafiche (tipo, denominazione, codice_fiscale, telefono, email, tipo_documento, numero_documento) "
                    "VALUES ('SOCIO_CALCIATORE', ?, ?, ?, ?, ?, ?)",
                    [nome, cf or None, telefono.strip() or None, email.strip() or None, tipo_doc.strip() or None, num_doc.strip() or None]).lastrowid
                w_conn.execute(
                    "INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, tipo_tessera, categoria, carica, ruolo_campo, ruolo_staff, "
                    "data_tesseramento, quota_stagionale, gioca, socio_altra_societa) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)",
                    [int(aid), matricola.strip() or None, tipo_tessera, squadra, carica, ruolo_campo, ruolo_staff, str(oggi),
                     int(gioca), int(socio_altrove)])
                incarichi.registra_carica(w_conn, aid, carica)
                avviso_pres = avviso_presidente(w_conn, carica)
                if data_scad:
                    w_conn.execute(
                        "INSERT INTO certificati_medici (anagrafica_id, tipo, data_rilascio, data_scadenza, medico_certificatore, stato_idoneita) "
                        "VALUES (?, 'AGONISTICO', ?, ?, '', 'IDONEO')", [int(aid), str(data_ril or ""), str(data_scad)])
            else:
                w_conn.execute("UPDATE anagrafiche SET telefono = ?, email = ? WHERE id = ?",
                               [telefono.strip() or None, email.strip() or None, int(aid)])
            if quota_ric:
                rid = emetti_ricevuta(w_conn, num_ric, oggi, aid, causale, dettaglio, quota_ric, pagamento, False, versante_nome, versante_cf, nome, competenza=competenza)
                ricevute.append((rid, num_ric, causale, quota_ric))
            if num_erog:
                rid = emetti_ricevuta(w_conn, num_erog, oggi, aid, CAUSALE_EROGAZIONE, dettaglio, erog_ric, pagamento, False,
                                      versante_nome, versante_cf, nome, competenza=competenza)
                ricevute.append((rid, num_erog, CAUSALE_EROGAZIONE, erog_ric))
    except Exception as ex_t:
        st.error(f"Non salvato: {ex_t}")
        return
    parti = [f"{nome}: " + ("tesseramento salvato" if nuova else "dati aggiornati")]
    parti += [f"ricevuta n. {n} di {solleciti.euro(i)}" for _, n, _, i in ricevute]
    st.session_state["esito_tesseramento"] = {"messaggio": ", ".join(parti) + "." + avviso_pres, "ricevute": ricevute, "nome": nome,
                                              "telefono": telefono, "email": email}
    st.rerun()
