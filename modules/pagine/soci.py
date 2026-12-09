"""Pagina «Soci, atleti e dirigenti»."""
from modules.pagine import comune
from modules.pagine.comune import tabella
import datetime
import pandas as pd
import streamlit as st
from modules import esercizio, incarichi, libro_soci, qualifiche, tesseramento, utenti, cap as cap_comuni
from modules.pagine.comune import (utente_corrente, CATEGORIE_LISTA, ETICHETTE_SQUADRE, nome_squadra, db_write, get_ro_conn, leggi_df,
    excel_da_fogli, valore_pulito, SQL_NON_EROGAZIONE, mese_inizio_esercizio, scegli_qualifica, scheda_attiva, avviso_presidente)

def first_val(df, col, default=""):
    """Estrae in modo sicuro il primo valore da un DataFrame."""
    if df.empty or col not in df.columns or pd.isna(df[col].iloc[0]):
        return default
    return df[col].iloc[0]

def data_iso(val):
    """Converte una data da Excel (data, 31/05/2027 o 2027-05-31) nel formato AAAA-MM-GG; stringa vuota se assente o non valida."""
    if val is None or (not isinstance(val, str) and pd.isna(val)) or not str(val).strip():
        return ""
    if isinstance(val, (datetime.date, datetime.datetime, pd.Timestamp)):
        return pd.Timestamp(val).strftime("%Y-%m-%d")
    s = str(val).strip()
    parsed = pd.to_datetime(s[:10], format="%Y-%m-%d", errors="coerce") if len(s) >= 10 and s[4] == "-" else pd.to_datetime(s, dayfirst=True, errors="coerce")
    return parsed.strftime("%Y-%m-%d") if pd.notna(parsed) else ""

@st.cache_data(ttl=7 * 24 * 3600, show_spinner=False)
def _scarica_indice_cap():
    return cap_comuni.indice(cap_comuni.scarica())

def indice_cap():
    """Elenco CAP/comuni scaricato al bisogno e tenuto in memoria una settimana; None se internet non risponde
    (in quel caso i dati si inseriscono a mano, senza suggerimenti)."""
    try:
        return _scarica_indice_cap()
    except Exception:
        return None


def scheda_storico_incarichi():
    """Archivio delle cariche nel consiglio direttivo, con le date: la carica in corso segue quella scritta nella scheda della persona."""
    st.markdown("#### 🏛️ Storico degli incarichi")
    st.caption("Gli incarichi in corso seguono la carica scritta nella scheda della persona: per cambiarla o chiuderla usa «✏️ Modifica / Elimina Scheda». "
               "Qui si aggiungono quelli passati e si correggono le date.")
    df = leggi_df(incarichi.SQL_ELENCO)
    vista = incarichi.tabella(df)
    if vista.empty:
        st.info("Nessun incarico registrato.")
    else:
        # Due tabelle, perché su telefono tutto stia in larghezza: in carica oggi (basta il «Dal») e conclusi (periodo in una colonna sola)
        aperti_vista = vista["Al"] == "in corso"
        breve = lambda d: d[:6] + d[8:] if d[2:3] == "/" else d  # anno a due cifre
        periodo = vista.assign(Periodo=[f"{breve(d)} – {breve(a)}" for d, a in zip(vista["Dal"], vista["Al"])])
        for titolo, parte, colonne in (("**In carica**", periodo[aperti_vista], ["Incarico", "Persona", "Dal", "Note"]),
                                       ("**Incarichi conclusi**", periodo[~aperti_vista], ["Incarico", "Persona", "Periodo", "Note"])):
            if not parte.empty:
                st.markdown(titolo)
                tabella(parte, width="stretch", hide_index=True, column_order=colonne)
        doppio = incarichi.avviso_presidenti(leggi_df(incarichi.SQL_PRESIDENTI)["denominazione"].tolist())
        if doppio:
            st.warning(f"⚠️ {doppio}")
        st.download_button("📥 Scarica lo storico (.xlsx)", excel_da_fogli([("Storico incarichi", vista)], f"{comune.NOME_SOCIETA} · Storico degli incarichi"),
                           file_name="storico_incarichi.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    if not utenti.puo_scrivere(utente_corrente()["ruolo"]):
        return
    minima = datetime.date(1950, 1, 1)

    with st.expander("➕ Aggiungi un incarico passato"):
        persone = leggi_df("SELECT id, denominazione, codice_fiscale FROM anagrafiche WHERE tipo IN ('SOCIO_CALCIATORE', 'ALTRO') ORDER BY denominazione")
        nomi = {int(r.id): r.denominazione + (f" ({r.codice_fiscale})" if r.codice_fiscale else "") for r in persone.itertuples()}
        with st.form("inc_nuovo"):
            n1, n2 = st.columns(2)
            aid = n1.selectbox("Persona", list(nomi), index=None, format_func=nomi.get, placeholder="Scegli la persona")
            carica = n2.selectbox("Incarico", qualifiche.CARICHE, index=None, placeholder="Scegli l'incarico")
            d1, d2 = st.columns(2)
            dal = d1.date_input("Dal (vuoto = da completare)", value=None, min_value=minima, format="DD/MM/YYYY")
            al = d2.date_input("Al", value=None, min_value=minima, format="DD/MM/YYYY")
            note = st.text_input("Note (es. estremi del verbale)", key="inc_note_nuovo")
            if st.form_submit_button("💾 Aggiungi all'archivio"):
                errore = ("Scegli la persona e l'incarico." if aid is None or carica is None
                          else "Indica quando è finito l'incarico: quelli in corso si segnano nella scheda della persona." if al is None
                          else incarichi.errore_date(dal, al))
                if errore:
                    st.error(errore)
                else:
                    with db_write() as w_conn:
                        w_conn.execute("INSERT INTO incarichi (anagrafica_id, carica, dal, al, note) VALUES (?, ?, ?, ?, ?)",
                                       [int(aid), carica, dal.isoformat() if dal else None, al.isoformat(), note.strip() or None])
                    st.session_state["flash"] = "Incarico aggiunto allo storico."
                    st.rerun()

    if df.empty:
        return
    with st.expander("✏️ Correggi una riga"):
        righe = {int(r["id"]): r for r in df.to_dict("records")}
        etichette = {int(i): " · ".join(vista.iloc[n][["Persona", "Incarico"]]) + f" · dal {vista.iloc[n]['Dal']} · al {vista.iloc[n]['Al']}"
                     for n, i in enumerate(df["id"])}
        rid = st.selectbox("Riga da correggere", list(etichette), index=None, format_func=etichette.get, placeholder="Scegli la riga", key="inc_riga")
        if rid is None:
            return
        r = righe[rid]
        data_di = lambda v: None if not qualifiche.testo(v) else datetime.date.fromisoformat(qualifiche.testo(v)[:10])
        in_corso = data_di(r["al"]) is None
        with st.form(f"inc_correggi_{rid}"):
            m1, m2 = st.columns(2)
            # value=None e valore messo a parte: solo così il campo si può svuotare
            chiave_dal = f"inc_dal_{rid}_{qualifiche.testo(r['dal'])}"
            st.session_state.setdefault(chiave_dal, data_di(r["dal"]))
            nuovo_dal = m1.date_input("Data di inizio (vuota = da completare)", value=None, min_value=minima, format="DD/MM/YYYY", key=chiave_dal)
            nuovo_al = None if in_corso else m2.date_input("Data di fine", value=data_di(r["al"]), min_value=minima, format="DD/MM/YYYY", key=f"inc_al_{rid}")
            nuove_note = st.text_input("Note", value=qualifiche.testo(r["note"]), key=f"inc_note_{rid}")
            if st.form_submit_button("💾 Salva la correzione"):
                errore = ("La data di fine di un incarico concluso non si può lasciare vuota." if not in_corso and nuovo_al is None
                          else incarichi.errore_date(nuovo_dal, nuovo_al))
                if errore:
                    st.error(errore)
                else:
                    with db_write() as w_conn:
                        w_conn.execute("UPDATE incarichi SET dal = ?, al = ?, note = ? WHERE id = ?",
                                       [nuovo_dal.isoformat() if nuovo_dal else None, nuovo_al.isoformat() if nuovo_al else None,
                                        nuove_note.strip() or None, rid])
                    st.session_state["flash"] = "Storico corretto."
                    st.rerun()
        if in_corso:
            return
        with st.popover("🗑️ Elimina la riga"):
            st.markdown("La riga sparisce dallo storico e non si può recuperare.")
            if st.button("Sì, elimina la riga", key=f"inc_elimina_{rid}", type="primary"):
                with db_write() as w_conn:
                    w_conn.execute("DELETE FROM incarichi WHERE id = ?", [rid])
                st.session_state.pop("inc_riga", None)
                st.session_state["flash"] = "Riga eliminata dallo storico."
                st.rerun()


def pagina_soci():
    st.subheader(":material/groups: Anagrafiche: soci, dirigenza e atleti")

    schede_soci = ["📋 Elenco Anagrafiche & Filtri", "➕ Inserimento & Importazione", "✏️ Modifica / Elimina Scheda", "📒 Libro soci", "🏛️ Storico incarichi"]
    scheda = scheda_attiva(schede_soci, "soci_scheda")

    if scheda == schede_soci[0]:
        e1, e3, e2 = st.columns([1, 1, 2])
        filtro_cat = e1.selectbox("Squadra", ["TUTTI"] + CATEGORIE_LISTA, format_func=lambda c: "Tutte" if c == "TUTTI" else ETICHETTE_SQUADRE.get(c, c))
        filtri_qualifica = {"Tutti": "", "Consiglio direttivo": " AND COALESCE(t.carica, '') <> ''", "Giocatori": " AND t.gioca = 1",
                            "Staff": " AND COALESCE(t.ruolo_staff, '') <> ''"}
        filtro_qual = e3.selectbox("Mostra", list(filtri_qualifica), key="soci_mostra")
        cerca_anag = e2.text_input("Cerca per nome o codice fiscale", key="soci_cerca")
        query_anag = """
            SELECT a.denominazione as Nome,
                   t.categoria as Squadra,
                   t.carica as Carica,
                   t.ruolo_campo as 'Ruolo in campo',
                   t.ruolo_staff as 'Ruolo staff',
                   a.telefono as Telefono,
                   CASE WHEN t.gioca = 1 THEN 'Sì' ELSE 'No' END as Gioca,
                   COALESCE(c.data_scadenza, CASE WHEN t.gioca = 1 THEN 'MANCANTE' ELSE '' END) as 'Certificato fino al',
                   CASE WHEN t.socio_altra_societa = 1 THEN 'Tesserato non socio' ELSE 'Sì' END as 'Socio',
                   t.stato as Stato,
                   a.codice_fiscale as 'Codice Fiscale',
                   a.email as Email,
                   t.numero_tessera as 'Matricola/Tessera N°',
                   t.numero_scheda_attivita as 'N° Scheda Attività',
                   t.tipo_tessera as 'Tipo Tessera',
                   t.numero_maglia as 'Maglia',
                   a.tipo_documento as 'Documento',
                   a.numero_documento as 'N° Documento',
                   t.quota_stagionale as 'Quota Personalizzata (€)'
            FROM anagrafiche a
            LEFT JOIN tesserati_calcio t ON t.anagrafica_id = a.id
            LEFT JOIN (
                SELECT anagrafica_id, MAX(data_scadenza) as data_scadenza
                FROM certificati_medici GROUP BY anagrafica_id
            ) c ON c.anagrafica_id = a.id
            WHERE a.tipo IN ('SOCIO_CALCIATORE', 'ALTRO')
        """
        params = []
        if filtro_cat != "TUTTI":
            query_anag += " AND t.categoria = ?"
            params.append(filtro_cat)
        query_anag += filtri_qualifica[filtro_qual] + " ORDER BY t.categoria, a.denominazione"

        df_anag_view = leggi_df(query_anag, params).copy()
        if cerca_anag.strip():
            f_an = cerca_anag.strip().lower()
            df_anag_view = df_anag_view[(df_anag_view["Nome"].fillna("") + " " + df_anag_view["Codice Fiscale"].fillna("")).str.lower().str.contains(f_an, regex=False)]
        # Testi leggibili al posto dei codici; celle vuote invece di «None»
        df_anag_view["Squadra"] = df_anag_view["Squadra"].map(lambda c: ETICHETTE_SQUADRE.get(c, c))
        df_anag_view["Certificato fino al"] = df_anag_view["Certificato fino al"].map(
            lambda d: "⛔ mancante" if d == "MANCANTE" else (pd.to_datetime(d, errors="coerce").strftime("%d/%m/%Y") if d else ""))
        df_anag_view["Quota Personalizzata (€)"] = df_anag_view["Quota Personalizzata (€)"].map(lambda q: q if q else None)
        df_anag_view["Stato"] = df_anag_view["Stato"].map(lambda s: str(s).capitalize() if s else s)
        tutte_col = st.toggle("Mostra tutte le colonne (tessera, documento, quota personalizzata…)", key="soci_tutte")
        colonne_base = ["Nome", "Squadra", "Carica", "Ruolo in campo", "Ruolo staff", "Telefono", "Gioca", "Certificato fino al", "Socio", "Stato"]
        tabella((df_anag_view if tutte_col else df_anag_view[colonne_base]).astype(object).where(lambda d: d.notna(), ""),
                     width="stretch", hide_index=True)
        st.caption(f"{len(df_anag_view)} persone. Per modificare una scheda usa «✏️ Modifica / Elimina Scheda».")

        df_gioca = leggi_df(
            """
            SELECT t.id, a.denominazione as Nome, t.categoria as Categoria, t.carica, t.ruolo_campo, t.ruolo_staff, t.gioca = 1 as Gioca
            FROM tesserati_calcio t JOIN anagrafiche a ON t.anagrafica_id = a.id
            ORDER BY t.categoria, a.denominazione
            """)

        with st.expander("⚽ Imposta rapidamente chi gioca (certificato medico obbligatorio)"):
            if df_gioca.empty:
                st.info("Nessun tesserato presente.")
            else:
                df_gioca = df_gioca.copy()
                df_gioca["Categoria"] = df_gioca["Categoria"].map(nome_squadra)
                df_gioca.insert(3, "Ruoli", [qualifiche.descrizione(*v) for v in zip(
                    df_gioca.pop("carica"), df_gioca.pop("ruolo_campo"), df_gioca.pop("ruolo_staff"))])
                df_gioca["Gioca"] = df_gioca["Gioca"].astype(bool)
                df_gioca_edit = st.data_editor(
                    df_gioca,
                    hide_index=True,
                    width="stretch",
                    disabled=["id", "Nome", "Categoria", "Ruoli"],
                    column_config={"id": None, "Gioca": st.column_config.CheckboxColumn("Gioca")},
                    key="editor_gioca"
                )
                if st.button("💾 Salva chi gioca"):
                    cambiati = df_gioca_edit[df_gioca_edit["Gioca"] != df_gioca["Gioca"]]
                    try:
                        with db_write() as w_conn:
                            for _, r in cambiati.iterrows():
                                w_conn.execute("UPDATE tesserati_calcio SET gioca = ? WHERE id = ?", [int(bool(r["Gioca"])), int(r["id"])])
                        st.session_state["flash"] = f"Aggiornati {len(cambiati)} tesserati."
                        st.rerun()
                    except Exception as ex_g:
                        st.error(f"Errore durante il salvataggio: {ex_g}")

    if scheda == schede_soci[1]:
        with st.expander("➕ Inserisci Singola Persona / Dirigente / Atleta"):
            with st.form("nuovo_tesserato_form", clear_on_submit=True):
                c1, c2, c3 = st.columns(3)
                nome = c1.text_input("Cognome e Nome*")
                cf = c2.text_input("Codice Fiscale")
                matricola = c3.text_input("Matricola/Tessera N°")
                ct1, ct2 = st.columns(2)
                telefono_n = ct1.text_input("Telefono")
                email_n = ct2.text_input("Email")

                st.markdown("**🏛️ In società**")
                q1, q2 = st.columns(2)
                carica = scegli_qualifica(q1, "carica")
                quota = q2.number_input("Quota personalizzata (€)", min_value=0.0, step=10.0,
                                        help="Lascia 0 per usare la quota dei Parametri Stagione.")

                c7, c8, c9, c10 = st.columns(4)
                tipo_tess = c7.text_input("Tipo tessera (es. A, D, D/A)")
                maglia = c8.number_input("N° maglia abituale (0 = nessuno)", 0, 99, 0)
                tipo_doc = c9.text_input("Documento d'identità (es. CIE, C.I., PT)")
                num_doc = c10.text_input("N° documento d'identità")

                st.markdown("**⚽ Nello sport**")
                c4, c5, c6 = st.columns(3)
                categoria = c4.selectbox("Categoria / Inquadramento", CATEGORIE_LISTA, format_func=nome_squadra)
                ruolo_campo = scegli_qualifica(c5, "ruolo_campo", vuoto="Da completare")
                ruolo_staff = scegli_qualifica(c6, "ruolo_staff")
                gioca = st.checkbox("⚽ Gioca / svolge attività sportiva (certificato medico obbligatorio)", value=True)
                socio_altrove = st.checkbox("Socio di un'altra società: qui ha solo la scheda attività", help="Il numero di tessera inserito è quello della scheda attività. Non è socio di questa società: non paga la quota associativa.")

                st.markdown("---")
                st.write("**Certificato Medico Agonistico** (obbligatorio per chi gioca, facoltativo per gli altri: lascia vuoto se non disponibile)")
                cm1, cm2, cm3 = st.columns(3)
                data_ril = cm1.date_input("Data Rilascio Certificato", value=None, format="DD/MM/YYYY")
                data_scad = cm2.date_input("Data Scadenza Certificato", value=None, format="DD/MM/YYYY")
                medico = cm3.text_input("Medico Certificatore / Centro")

                if st.form_submit_button("Salva in Anagrafica"):
                    if data_ril and data_scad and data_scad <= data_ril:
                        st.error("La data di scadenza del certificato deve essere successiva alla data di rilascio.")
                    elif nome:
                        try:
                            with db_write() as w_conn:
                                res1 = w_conn.execute(
                                    "INSERT INTO anagrafiche (tipo, denominazione, codice_fiscale, telefono, email, tipo_documento, numero_documento) "
                                    "VALUES ('SOCIO_CALCIATORE', ?, ?, ?, ?, ?, ?)",
                                    [str(nome).strip(), str(cf).strip(), str(telefono_n).strip() or None, str(email_n).strip() or None,
                                     str(tipo_doc).strip() or None, str(num_doc).strip() or None]
                                )
                                anag_id = res1.lastrowid

                                w_conn.execute(
                                    "INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, tipo_tessera, numero_maglia, categoria, carica, ruolo_campo, ruolo_staff, "
                                    "data_tesseramento, quota_stagionale, gioca, socio_altra_societa) VALUES (?, ?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%d', 'now'), ?, ?, ?)",
                                    [int(anag_id), str(matricola).strip(), str(tipo_tess).strip() or None, int(maglia) or None, str(categoria), carica, ruolo_campo, ruolo_staff,
                                     float(quota), int(gioca), int(socio_altrove)]
                                )
                                incarichi.registra_carica(w_conn, anag_id, carica)
                                avviso_pres = avviso_presidente(w_conn, carica)

                                if data_scad:
                                    w_conn.execute(
                                        "INSERT INTO certificati_medici (anagrafica_id, tipo, data_rilascio, data_scadenza, medico_certificatore, stato_idoneita) "
                                        "VALUES (?, 'AGONISTICO', ?, ?, ?, 'IDONEO')",
                                        [int(anag_id), str(data_ril or ""), str(data_scad), str(medico).strip()]
                                    )

                            st.session_state["flash"] = f"Anagrafica '{nome}' salvata con successo!" + avviso_pres
                            st.rerun()
                        except Exception as ex:
                            st.error(f"Errore durante l'inserimento dell'anagrafica: {ex}")

        with st.expander(f"🔄 Aggiorna da Export Tesserati {comune.ENTE_TESSERAMENTO} (.csv)"):
            st.caption(
                f"Carica il CSV dei tesserati esportato dal portale {comune.ENTE_TESSERAMENTO}. Gli abbinamenti avvengono per codice fiscale "
                "(o per cognome e nome se il codice manca). Vedrai un'anteprima: nulla viene salvato finché non confermi."
            )
            file_export = st.file_uploader("File CSV tesserati", type=["csv"], key="file_export_tesserati")

            if file_export is not None:
                try:
                    df_export = tesseramento.leggi_csv_tesseramento(file_export.getvalue())
                    df_anag_u = leggi_df(
                        "SELECT a.id, a.denominazione, a.codice_fiscale, t.id AS tid, t.numero_tessera, t.numero_scheda_attivita, t.stato "
                        "FROM anagrafiche a LEFT JOIN tesserati_calcio t ON t.anagrafica_id = a.id "
                        "WHERE a.tipo IN ('SOCIO_CALCIATORE', 'ALTRO')")
                    df_cert_u = leggi_df(
                        "SELECT anagrafica_id, MAX(data_scadenza) AS scad FROM certificati_medici GROUP BY anagrafica_id")

                    piano, solo_gestionale = tesseramento.calcola_piano(df_export, df_anag_u, df_cert_u)
                    st.write(f"📋 Nel file: **{len(df_export)}** tesserati {comune.ENTE_TESSERAMENTO}.")

                    o1, o2 = st.columns(2)
                    opzioni = {
                        "tessere": o1.checkbox("Compila i numeri tessera mancanti", value=True),
                        "sostituisci_tessere": o1.checkbox("Sostituisci anche i numeri tessera diversi (nuova stagione)", value=False),
                        "cf": o1.checkbox("Correggi / completa i codici fiscali con quelli del file", value=True),
                        "certificati": o2.checkbox("Aggiungi le scadenze certificato più recenti", value=True),
                        "nuovi": o2.checkbox("Aggiungi i tesserati del file non presenti nel gestionale", value=True),
                        "riattiva": o2.checkbox("Riattiva chi risulta INATTIVO ma è nel file", value=True),
                    }
                    categoria_nuovi = "PRIMA_SQUADRA"
                    if opzioni["nuovi"]:
                        categoria_nuovi = st.selectbox("Categoria per i nuovi tesserati", CATEGORIE_LISTA, index=CATEGORIE_LISTA.index("PRIMA_SQUADRA"), format_func=nome_squadra)

                    inattivare_ids = []
                    if solo_gestionale:
                        etichette = {f"{r['denominazione']} (CF: {r['codice_fiscale'] or 'N.D.'})": int(r["tid"]) for r in solo_gestionale}
                        scelti = st.multiselect(
                            f"Tesserati attivi del gestionale NON presenti nel file ({len(solo_gestionale)}): seleziona chi segnare come INATTIVO (mancato rinnovo)",
                            list(etichette.keys()), placeholder="Nessuno"
                        )
                        inattivare_ids = [etichette[s] for s in scelti]

                    st.markdown("**Anteprima delle modifiche**")
                    tabella(tesseramento.descrivi_piano(piano, opzioni), width="stretch", hide_index=True)

                    n = tesseramento.conta_azioni(piano, opzioni, inattivare_ids)
                    st.info(
                        f"Tessere: **{n['tessera']}** · Codici fiscali: **{n['cf']}** · Certificati: **{n['cert']}** · "
                        f"Nuovi tesserati: **{n['nuovo']}** · Riattivati: **{n['riattiva']}** · Inattivati: **{n['inattiva']}**"
                    )

                    if sum(n.values()) == 0:
                        st.success("✅ Nessuna modifica da applicare: il gestionale è già allineato al file.")
                    elif st.button("✅ Conferma e salva le modifiche"):
                        try:
                            with db_write() as w_conn:
                                tesseramento.applica_piano(w_conn, piano, opzioni, inattivare_ids, categoria_nuovi)
                            st.session_state["flash"] = "Dati tesserati salvati: " + ", ".join(f"{k} {v}" for k, v in n.items() if v)
                            st.rerun()
                        except Exception as ex_u:
                            st.error(f"Errore durante il salvataggio: nessuna modifica è stata salvata. Dettaglio: {ex_u}")
                except ValueError as ex_csv:
                    st.error(f"⚠️ {ex_csv}")

        with st.expander("📥 Importazione Massiva da File Excel (.xlsx)"):
            df_template_demo = pd.DataFrame([{
                "Cognome_Nome": "Rossi Mario",
                "Codice_Fiscale": "RSSMRA90A01H501U",
                "Matricola_Tessera_N": "1234567",
                "Categoria": "STAFF",
                "Carica": "",
                "Ruolo_In_Campo": "",
                "Ruolo_Staff": "Dirigente",
                "Quota_Stagionale": 0.00,
                "Gioca": "NO",
                "Data_Rilascio_Certificato": "2026-06-01",
                "Scadenza_Certificato": "2027-05-31"
            }])

            st.download_button(
                label="📄 Scarica File Modello Excel (.xlsx)",
                data=excel_da_fogli([("Tesserati", df_template_demo)]),
                file_name="template_tesserati_asd.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

            st.markdown("---")
            uploaded_excel = st.file_uploader("Seleziona il file Excel compilato da caricare", type=["xlsx", "xls"])

            if uploaded_excel is not None:
                try:
                    df_import = pd.read_excel(uploaded_excel)
                    st.write("📋 **Anteprima dei dati rilevati nel file:**")
                    tabella(df_import.head(10), width="stretch")

                    if st.button("🚀 Conferma Importazione Dati nel Database"):
                        count = 0
                        errors = []

                        with db_write() as w_conn:
                            for i, row in df_import.iterrows():
                                try:
                                    nome = str(row.get("Cognome_Nome", "")).strip()
                                    if not nome or nome.lower() == "nan":
                                        continue

                                    cf = str(row.get("Codice_Fiscale", "")).strip() if pd.notna(row.get("Codice_Fiscale")) else ""

                                    if cf:
                                        check_cf = w_conn.execute("SELECT id FROM anagrafiche WHERE codice_fiscale = ?", [cf]).fetchone()
                                        if check_cf:
                                            errors.append(f"Riga {i+2}: Codice Fiscale {cf} già esistente.")
                                            continue

                                    matricola_val = row.get("Matricola_Tessera_N", "")
                                    matricola = str(valore_pulito(matricola_val) or "").strip()  # 1234567.0 da Excel -> 1234567

                                    cat_imported = str(row.get("Categoria", "STAFF")).strip() if pd.notna(row.get("Categoria")) else "STAFF"
                                    categoria = cat_imported if cat_imported in CATEGORIE_LISTA else "STAFF"
                                    nuove = qualifiche.da_riga(row)  # un valore sconosciuto ferma la riga, con il motivo
                                    ruolo = qualifiche.testo(row.get("Ruolo")) or None  # colonna unica dei file vecchi: conservata

                                    # Gioca: SI/NO dal file; se la colonna manca, lo STAFF non gioca e gli altri sì
                                    gioca_raw = row.get("Gioca")
                                    if pd.notna(gioca_raw) and str(gioca_raw).strip():
                                        gioca_imp = 1 if str(gioca_raw).strip().upper() in ("SI", "SÌ", "S", "X", "1", "TRUE", "VERO") else 0
                                    else:
                                        gioca_imp = 0 if categoria == "STAFF" else 1

                                    quota_raw = str(row.get("Quota_Stagionale", 0)).replace(",", ".")
                                    quota_stag = float(quota_raw) if pd.notna(row.get("Quota_Stagionale")) else 0.0

                                    data_ril = data_iso(row.get("Data_Rilascio_Certificato"))
                                    scad_medica = data_iso(row.get("Scadenza_Certificato"))

                                    res_a = w_conn.execute(
                                        "INSERT INTO anagrafiche (tipo, denominazione, codice_fiscale) VALUES ('SOCIO_CALCIATORE', ?, ?)",
                                        [nome, cf]
                                    )
                                    anag_id = res_a.lastrowid

                                    w_conn.execute(
                                        "INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, ruolo, carica, ruolo_campo, ruolo_staff, "
                                        "data_tesseramento, quota_stagionale, gioca) VALUES (?, ?, ?, ?, ?, ?, ?, strftime('%Y-%m-%d', 'now'), ?, ?)",
                                        [int(anag_id), matricola, categoria, ruolo, nuove["carica"], nuove["ruolo_campo"], nuove["ruolo_staff"],
                                         quota_stag, gioca_imp]
                                    )
                                    incarichi.registra_carica(w_conn, anag_id, nuove["carica"])

                                    if scad_medica and scad_medica.lower() != "nan":
                                        rilascio = data_ril if (data_ril and data_ril.lower() != "nan") else ""
                                        w_conn.execute(
                                            "INSERT INTO certificati_medici (anagrafica_id, tipo, data_rilascio, data_scadenza, stato_idoneita) "
                                            "VALUES (?, 'AGONISTICO', ?, ?, 'IDONEO')",
                                            [int(anag_id), rilascio, scad_medica]
                                        )
                                    count += 1
                                except Exception as ex_row:
                                    errors.append(f"Riga {i+2}: {ex_row}")

                        if errors:
                            st.warning(f"Importati {count} record. Anomalie riscontrate:\n" + "\n".join(errors))
                        else:
                            st.session_state["flash"] = f"✅ Importazione completata! Inseriti {count} record nel DB."
                            st.rerun()

                except Exception as e:
                    st.error(f"Errore durante la lettura del file Excel: {e}")

    if scheda == schede_soci[2]:
        st.markdown("### ✏️ Modifica / Elimina Dati Scheda Anagrafica")
        df_people = leggi_df(
            "SELECT id, denominazione, codice_fiscale FROM anagrafiche WHERE tipo IN ('SOCIO_CALCIATORE', 'ALTRO') ORDER BY denominazione")

        if not df_people.empty:
            people_dict = {f"{row['denominazione']} (CF: {row['codice_fiscale'] or 'N.D.'})": int(row['id']) for _, row in df_people.iterrows()}
            selected_label = st.selectbox("Seleziona Persona da Modificare", list(people_dict.keys()), index=None,
                                          placeholder="Scrivi il nome o il codice fiscale per cercare")
            selected_anag_id = int(people_dict[selected_label]) if selected_label else None
            if selected_anag_id is None:
                st.info("Scegli la persona da modificare.")
            else:

                df_a = leggi_df("SELECT denominazione, codice_fiscale, tipo_documento, numero_documento, telefono, email, indirizzo, cap, comune, provincia "
                                "FROM anagrafiche WHERE id = ?", [selected_anag_id])
                df_t = leggi_df(
                    "SELECT numero_tessera, numero_scheda_attivita, tipo_tessera, numero_maglia, categoria, carica, ruolo_campo, ruolo_staff, quota_stagionale, stato, gioca, socio_altra_societa, "
                    "data_tesseramento, data_uscita "
                    "FROM tesserati_calcio WHERE anagrafica_id = ?", [selected_anag_id])
                df_c = leggi_df("SELECT data_rilascio, data_scadenza, medico_certificatore FROM certificati_medici WHERE anagrafica_id = ? ORDER BY data_scadenza DESC", [selected_anag_id])

                cur_nome = first_val(df_a, "denominazione")
                cur_cf = first_val(df_a, "codice_fiscale")
                cur_tipo_doc = first_val(df_a, "tipo_documento")
                cur_num_doc = first_val(df_a, "numero_documento")
                cur_tel = first_val(df_a, "telefono")
                cur_email = first_val(df_a, "email")
                cur_indirizzo = first_val(df_a, "indirizzo")
                cur_cap = first_val(df_a, "cap")
                cur_comune = first_val(df_a, "comune")
                cur_prov = first_val(df_a, "provincia")

                has_tess = not df_t.empty
                cur_matricola = first_val(df_t, "numero_tessera")
                cur_scheda = first_val(df_t, "numero_scheda_attivita")
                cur_tipo_tess = first_val(df_t, "tipo_tessera")
                cur_maglia = int(first_val(df_t, "numero_maglia", 0) or 0)
                cur_cat_raw = first_val(df_t, "categoria", "STAFF")
                cur_cat = cur_cat_raw if cur_cat_raw in CATEGORIE_LISTA else "STAFF"
                cur_carica, cur_campo, cur_staff = (first_val(df_t, c) for c in qualifiche.CAMPI)
                cur_quota = float(first_val(df_t, "quota_stagionale", 0.0))
                cur_stato = first_val(df_t, "stato", "ATTIVO")
                cur_gioca = bool(int(first_val(df_t, "gioca", 1)))
                cur_socio_altrove = bool(int(first_val(df_t, "socio_altra_societa", 0) or 0))
                cur_ammissione = libro_soci.data_iso(first_val(df_t, "data_tesseramento"))
                cur_uscita = libro_soci.data_iso(first_val(df_t, "data_uscita"))

                has_cert = not df_c.empty
                cur_ril = first_val(df_c, "data_rilascio")
                cur_scad = first_val(df_c, "data_scadenza")
                cur_medico = first_val(df_c, "medico_certificatore")

                # Il nome del modulo porta la persona: ciò che si scrive senza salvare non passa a un'altra scheda
                with st.form(f"form_edit_anagrafica_{selected_anag_id}"):
                    st.markdown(f"#### Scheda di: **{cur_nome}**")
                    e_col1, e_col2, e_col3 = st.columns(3)
                    e_nome = e_col1.text_input("Cognome e Nome*", value=cur_nome)
                    e_cf = e_col2.text_input("Codice Fiscale", value=cur_cf)
                    e_matricola = e_col3.text_input("Matricola/Tessera N°", value=cur_matricola)
                    e_scheda = st.text_input("N° Scheda Attività (secondo tesseramento, es. dirigente che gioca)", value=cur_scheda)

                    st.markdown("**🏛️ In società**")
                    e_col4, e_col5, e_col6 = st.columns(3)
                    e_carica = scegli_qualifica(e_col4, "carica", cur_carica)
                    e_carica_dal = e_col5.date_input("Carica dal (solo se la cambi)", value=datetime.date.today(), min_value=datetime.date(1950, 1, 1),
                                                     format="DD/MM/YYYY", help="La data del cambio: chiude l'incarico precedente nello storico e apre il nuovo.")
                    e_quota = e_col6.number_input("Quota personalizzata (€)", value=float(cur_quota), step=10.0,
                                                  help="Lascia 0 per usare la quota dei Parametri Stagione.")

                    e_col7, e_col8, e_col9 = st.columns(3)
                    st_opts = ["ATTIVO", "INATTIVO", "IN_PRESTITO"]
                    st_idx = st_opts.index(cur_stato) if cur_stato in st_opts else 0
                    e_stato = e_col7.selectbox("Stato Scheda", st_opts, index=st_idx)
                    e_maglia = e_col8.number_input("N° maglia abituale (0 = nessuno)", 0, 99, cur_maglia)
                    e_tipo_tess = e_col9.text_input("Tipo tessera (es. A, D, D/A)", value=cur_tipo_tess)
                    d_col1, d_col2 = st.columns(2)
                    e_tipo_doc = d_col1.text_input("Documento d'identità (es. CIE, C.I., PT)", value=cur_tipo_doc)
                    e_num_doc = d_col2.text_input("N° documento d'identità", value=cur_num_doc)
                    c_col1, c_col2 = st.columns(2)
                    e_tel = c_col1.text_input("Telefono (per i solleciti WhatsApp)", value=cur_tel)
                    e_email = c_col2.text_input("Email", value=cur_email)
                    r_col1, r_col2, r_col3, r_col4 = st.columns([3, 1, 2, 1])
                    e_indirizzo = r_col1.text_input("Indirizzo di residenza", value=cur_indirizzo)
                    e_cap = r_col2.text_input("CAP", value=cur_cap, max_chars=5)
                    e_comune = r_col3.text_input("Comune", value=cur_comune)
                    e_prov = r_col4.text_input("Prov.", value=cur_prov, max_chars=2)
                    st.caption("Basta il CAP o il comune: al salvataggio l'altro si completa da solo quando è possibile.")
                    s_col1, s_col2 = st.columns(2)
                    e_ammissione = s_col1.date_input("Data di ammissione a socio", value=cur_ammissione, format="DD/MM/YYYY",
                                                     help="Per il libro soci. Nuove schede: se vuota si usa la data di oggi.")
                    e_uscita = s_col2.date_input("Data di uscita (solo se INATTIVO)", value=cur_uscita, format="DD/MM/YYYY",
                                                 help="Per il libro soci. Chi passa ora a INATTIVO senza data riceve la data di oggi; "
                                                      "con stato ATTIVO o IN PRESTITO la data viene tolta.")
                    st.markdown("**⚽ Nello sport**")
                    sp1, sp2, sp3 = st.columns(3)
                    cat_idx = CATEGORIE_LISTA.index(cur_cat) if cur_cat in CATEGORIE_LISTA else 0
                    e_categoria = sp1.selectbox("Categoria / Inquadramento", CATEGORIE_LISTA, index=cat_idx, format_func=nome_squadra)
                    e_campo = scegli_qualifica(sp2, "ruolo_campo", cur_campo, vuoto="Da completare")
                    e_staff = scegli_qualifica(sp3, "ruolo_staff", cur_staff)
                    e_gioca = st.checkbox("⚽ Gioca / svolge attività sportiva (certificato medico obbligatorio)", value=cur_gioca)
                    e_socio_altrove = st.checkbox("Socio di un'altra società: qui ha solo la scheda attività", value=cur_socio_altrove, help="Il numero di tessera inserito è quello della scheda attività. Non è socio di questa società: non paga la quota associativa.")

                    st.markdown("---")
                    # Il certificato è obbligatorio solo per chi gioca; se è segnato per altri, si vede e si conserva
                    st.write("**Certificato Medico Agonistico**")
                    if not cur_gioca:
                        st.caption("🩺 Non gioca: il certificato medico non è obbligatorio. Se c'è, puoi segnarlo qui.")
                    m_col1, m_col2, m_col3 = st.columns(3)

                    # Nessuna data predefinita: un certificato assente resta assente
                    try:
                        d_ril = datetime.datetime.strptime(cur_ril, "%Y-%m-%d").date() if cur_ril else None
                    except Exception:
                        d_ril = None

                    try:
                        d_scad = datetime.datetime.strptime(cur_scad, "%Y-%m-%d").date() if cur_scad else None
                    except Exception:
                        d_scad = None

                    e_data_ril = m_col1.date_input("Data Rilascio Certificato", value=d_ril, format="DD/MM/YYYY")
                    e_data_scad = m_col2.date_input("Data Scadenza Certificato", value=d_scad, format="DD/MM/YYYY")
                    e_medico = m_col3.text_input("Medico Certificatore", value=cur_medico)

                    if st.form_submit_button("💾 Salva Modifiche Scheda"):
                        if e_data_ril and e_data_scad and e_data_scad <= e_data_ril:
                            st.error("La data di scadenza del certificato deve essere successiva alla data di rilascio.")
                            st.stop()
                        # La data di oggi si mette solo a chi diventa INATTIVO adesso: per chi lo era già non si sa quando è uscito
                        uscita_salva = None
                        if e_stato == "INATTIVO":
                            if e_uscita:
                                uscita_salva = e_uscita.isoformat()
                            elif cur_stato != "INATTIVO":
                                uscita_salva = datetime.date.today().isoformat()
                        if e_ammissione and uscita_salva and uscita_salva < e_ammissione.isoformat():
                            st.error("La data di uscita non può essere precedente alla data di ammissione.")
                            st.stop()
                        carica_cambiata = (e_carica or "") != qualifiche.testo(cur_carica)
                        if carica_cambiata:
                            if not e_carica_dal:
                                st.error("Hai cambiato la carica: indica da che data.")
                                st.stop()
                            aperti = leggi_df("SELECT dal FROM incarichi WHERE anagrafica_id = ? AND al IS NULL AND dal IS NOT NULL", [int(selected_anag_id)])
                            if not aperti.empty and e_carica_dal.isoformat() < str(aperti["dal"].max()):
                                st.error(f"La data del cambio di carica è precedente all'inizio dell'incarico in corso "
                                         f"({pd.to_datetime(aperti['dal'].max()).strftime('%d/%m/%Y')}). Controlla la data o correggila nello storico incarichi.")
                                st.stop()
                        res_cap, res_comune, res_prov, avviso_cap = cap_comuni.completa(
                            indice_cap() if (str(e_cap).strip() or str(e_comune).strip()) else None, e_cap, e_comune, e_prov)
                        try:
                            with db_write() as w_conn:
                                w_conn.execute(
                                    "UPDATE anagrafiche SET indirizzo = ?, cap = ?, comune = ?, provincia = ? WHERE id = ?",
                                    [str(e_indirizzo).strip() or None, res_cap or None, res_comune or None, res_prov or None, int(selected_anag_id)])
                                w_conn.execute(
                                    "UPDATE anagrafiche SET denominazione = ?, codice_fiscale = ?, tipo_documento = ?, numero_documento = ?, telefono = ?, email = ? WHERE id = ?",
                                    [str(e_nome).strip(), str(e_cf).strip(), str(e_tipo_doc).strip() or None, str(e_num_doc).strip() or None,
                                     str(e_tel).strip() or None, str(e_email).strip() or None, int(selected_anag_id)]
                                )

                                if has_tess:
                                    w_conn.execute(
                                        "UPDATE tesserati_calcio SET numero_tessera = ?, numero_scheda_attivita = ?, tipo_tessera = ?, numero_maglia = ?, categoria = ?, "
                                        "carica = ?, ruolo_campo = ?, ruolo_staff = ?, "
                                        "quota_stagionale = ?, stato = ?, gioca = ?, socio_altra_societa = ?, data_tesseramento = ?, data_uscita = ? WHERE anagrafica_id = ?",
                                        [str(e_matricola).strip(), str(e_scheda).strip(), str(e_tipo_tess).strip() or None, int(e_maglia) or None, str(e_categoria),
                                         e_carica, e_campo, e_staff, float(e_quota), str(e_stato), int(e_gioca), int(e_socio_altrove),
                                         e_ammissione.isoformat() if e_ammissione else None, uscita_salva, int(selected_anag_id)]
                                    )
                                else:
                                    w_conn.execute(
                                        "INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, numero_scheda_attivita, tipo_tessera, numero_maglia, categoria, "
                                        "carica, ruolo_campo, ruolo_staff, data_tesseramento, quota_stagionale, stato, gioca, socio_altra_societa, data_uscita) "
                                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                        [int(selected_anag_id), str(e_matricola).strip(), str(e_scheda).strip(), str(e_tipo_tess).strip() or None, int(e_maglia) or None,
                                         str(e_categoria), e_carica, e_campo, e_staff, (e_ammissione or datetime.date.today()).isoformat(),
                                         float(e_quota), str(e_stato),
                                         int(e_gioca), int(e_socio_altrove), uscita_salva]
                                    )

                                if carica_cambiata:
                                    incarichi.registra_carica(w_conn, selected_anag_id, e_carica, e_carica_dal.isoformat())
                                avviso_pres = avviso_presidente(w_conn, e_carica)

                                if e_data_scad:
                                    if has_cert:
                                        w_conn.execute(
                                            # Solo il certificato più recente: quelli precedenti restano come storico
                                            "UPDATE certificati_medici SET data_rilascio = ?, data_scadenza = ?, medico_certificatore = ? WHERE id = "
                                            "(SELECT id FROM certificati_medici WHERE anagrafica_id = ? ORDER BY data_scadenza DESC LIMIT 1)",
                                            [str(e_data_ril or ""), str(e_data_scad), str(e_medico).strip(), int(selected_anag_id)]
                                        )
                                    else:
                                        w_conn.execute(
                                            "INSERT INTO certificati_medici (anagrafica_id, tipo, data_rilascio, data_scadenza, medico_certificatore, stato_idoneita) "
                                            "VALUES (?, 'AGONISTICO', ?, ?, ?, 'IDONEO')",
                                            [int(selected_anag_id), str(e_data_ril or ""), str(e_data_scad), str(e_medico).strip()]
                                        )

                            avviso_data = (" ⚠️ La data in «Carica dal» non è stata usata perché la carica non è cambiata: per correggere la data di inizio "
                                           "vai in «Storico incarichi»." if not carica_cambiata and e_carica_dal and e_carica_dal != datetime.date.today() else "")
                            st.session_state["flash"] = (f"Scheda di '{e_nome}' aggiornata con successo!" + (f" ⚠️ {avviso_cap}" if avviso_cap else "")
                                                         + avviso_data + avviso_pres)
                            st.rerun()
                        except Exception as ex_edit:
                            st.error(f"Errore durante l'aggiornamento della scheda: {ex_edit}")

                st.divider()
                with st.expander("🗑️ Elimina Scheda Anagrafica"):
                    st.warning("Attenzione: questa operazione rimuoverà definitivamente la persona ed i suoi dati associati se non vi sono documenti contabili collegati.")
                    if st.button("❌ Conferma Eliminazione Definitiva Persona"):
                        conn = get_ro_conn()
                        try:
                            c_ric = conn.execute("SELECT COUNT(*) FROM ricevute_istituzionali WHERE anagrafica_id = ?", [selected_anag_id]).fetchone()[0]
                            c_comp = conn.execute("SELECT COUNT(*) FROM compensi_sportivi WHERE collaboratore_id IN (SELECT id FROM collaboratori_sportivi WHERE anagrafica_id = ?)", [selected_anag_id]).fetchone()[0]
                            c_rimb = conn.execute("SELECT COUNT(*) FROM rimborsi_trasferta WHERE anagrafica_id = ?", [selected_anag_id]).fetchone()[0]
                        finally:
                            conn.close()

                        if c_ric > 0 or c_comp > 0 or c_rimb > 0:
                            st.error("Impossibile eliminare l'anagrafica: risultano ricevute, compensi o rimborsi trasferta associati. "
                                     "Se non è più tesserata, imposta lo stato INATTIVO.")
                        else:
                            try:
                                with db_write() as w_conn:
                                    w_conn.execute("DELETE FROM certificati_medici WHERE anagrafica_id = ?", [selected_anag_id])
                                    w_conn.execute("DELETE FROM incarichi WHERE anagrafica_id = ?", [selected_anag_id])
                                    w_conn.execute("DELETE FROM tesserati_calcio WHERE anagrafica_id = ?", [selected_anag_id])
                                    w_conn.execute("DELETE FROM collaboratori_sportivi WHERE anagrafica_id = ?", [selected_anag_id])
                                    w_conn.execute("DELETE FROM anagrafiche WHERE id = ?", [selected_anag_id])

                                st.session_state["flash"] = "Anagrafica eliminata con successo!"
                                st.rerun()
                            except Exception as ex_del:
                                st.error(f"Errore durante l'eliminazione: {ex_del}")
        else:
            st.info("Nessuna anagrafica presente da modificare.")

    if scheda == schede_soci[3]:
        st.markdown("#### 📒 Libro soci")
        st.caption("Chi ha una tessera di questa società nell'esercizio scelto. Restano fuori chi è socio di un'altra società "
                   "e chi ha solo la scheda attività. Le date di ammissione e di uscita si correggono nella scheda della persona.")
        mese_ini_ls = mese_inizio_esercizio()
        oggi_ls = datetime.date.today().replace(day=1)
        periodi_ls = {}
        for anni_fa in range(0, 5):
            ini_l, fin_l, etich_l = esercizio.periodo_esercizio(oggi_ls.replace(year=oggi_ls.year - anni_fa), mese_ini_ls)
            periodi_ls.setdefault(etich_l, (ini_l, fin_l))
        es_ls = st.selectbox("Esercizio", list(periodi_ls), key="libro_esercizio")
        ini_ls, fin_ls = periodi_ls[es_ls]
        df_versato_ls = leggi_df(
            "SELECT anagrafica_id, SUM(importo) AS versato FROM ricevute_istituzionali WHERE data_emissione BETWEEN ? AND ? "
            "AND " + SQL_NON_EROGAZIONE + " GROUP BY anagrafica_id",
            [str(ini_ls), str(fin_ls)])
        df_libro = libro_soci.elenco(leggi_df(libro_soci.SQL_SOCI), df_versato_ls, ini_ls, fin_ls)
        l1, l2, l3 = st.columns(3)
        l1.metric("Soci nell'esercizio", len(df_libro))
        l2.metric("Usciti nell'esercizio", int((df_libro["Data di uscita"] != "").sum()))
        l3.metric("Senza data di ammissione", int((df_libro["Data di ammissione"] == "da completare").sum()))
        tabella(df_libro, width="stretch", hide_index=True)
        senza_uscita = leggi_df(libro_soci.SQL_SOCI + " AND t.stato = 'INATTIVO' AND t.data_uscita IS NULL ORDER BY a.denominazione")
        if not senza_uscita.empty:
            st.warning(f"{len(senza_uscita)} soci INATTIVI senza data di uscita non compaiono nel libro: indicala nella loro scheda. "
                       + ", ".join(senza_uscita["denominazione"]))
        if st.button("📮 Completa CAP e comuni mancanti", key="libro_cap",
                     help="Per chi ha il comune ma non il CAP (o il contrario). I comuni con più CAP, come le città grandi, vanno completati a mano."):
            idx_cap = indice_cap()
            if idx_cap is None:
                st.error("Elenco dei CAP non raggiungibile in questo momento: riprova più tardi.")
            else:
                df_res = leggi_df(
                    "SELECT a.id, a.denominazione, a.cap, a.comune, a.provincia FROM anagrafiche a JOIN tesserati_calcio t ON t.anagrafica_id = a.id "
                    "WHERE (COALESCE(a.cap, '') = '' AND COALESCE(a.comune, '') <> '') OR (COALESCE(a.comune, '') = '' AND COALESCE(a.cap, '') <> '') "
                    "OR (COALESCE(a.provincia, '') = '' AND COALESCE(a.comune, '') <> '')")
                completati, da_vedere = 0, []
                with db_write() as w_conn:
                    for r in df_res.itertuples():
                        vecchi = tuple("" if v is None or pd.isna(v) else str(v) for v in (r.cap, r.comune, r.provincia))
                        nuovo_cap, nuovo_comune, nuova_prov, avviso_r = cap_comuni.completa(idx_cap, *vecchi)
                        if (nuovo_cap, nuovo_comune, nuova_prov) != tuple(v.strip() for v in vecchi):
                            w_conn.execute("UPDATE anagrafiche SET cap = ?, comune = ?, provincia = ? WHERE id = ?",
                                           [nuovo_cap or None, nuovo_comune or None, nuova_prov or None, int(r.id)])
                            completati += 1
                        if avviso_r:
                            da_vedere.append(f"{r.denominazione}: {avviso_r}")
                st.session_state["flash"] = f"Residenze completate: {completati}." + (
                    f" Da completare a mano ({len(da_vedere)}): " + " · ".join(da_vedere) if da_vedere else "")
                st.rerun()
        st.download_button("📥 Scarica il libro soci (.xlsx)", excel_da_fogli([("Libro soci", df_libro)], libro_soci.titolo(comune.NOME_SOCIETA, es_ls, ini_ls, fin_ls)),
                           file_name=f"libro_soci_{es_ls.replace('/', '-')}.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    if scheda == schede_soci[4]:
        scheda_storico_incarichi()
