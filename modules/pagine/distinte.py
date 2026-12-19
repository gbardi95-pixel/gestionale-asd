"""Pagina «Distinte di gara»."""
from modules.pagine import comune
from modules.pagine.comune import tabella
import base64
import datetime
from collections import Counter
import pandas as pd
import streamlit as st
from modules import distinte, qualifiche, regole_squadra, utenti
from modules.pagine.comune import (utente_corrente, ETICHETTE_SQUADRE, db_write, leggi_df, valore_pulito, scheda_attiva,
    area_sportiva, solo_proprie_squadre, situazione_disciplinare, segno_disciplina)

def modello_distinta_bytes():
    """Modello Word della distinta: quello caricato dall'app se presente, altrimenti quello generico del progetto."""
    df = leggi_df("SELECT contenuto_base64 FROM modelli_documenti WHERE nome = 'distinta_gara'")
    if not df.empty and df["contenuto_base64"].iloc[0]:
        return base64.b64decode(df["contenuto_base64"].iloc[0])
    with open(distinte.MODELLO_GENERICO, "rb") as f:
        return f.read()

@st.cache_data(ttl=600, show_spinner=False)
def docx_distinta(distinta_id):
    """File Word compilato di una distinta salvata."""
    df_t = leggi_df("SELECT * FROM distinte_gara WHERE id = ?", [int(distinta_id)])
    df_r = leggi_df("SELECT * FROM distinte_gara_righe WHERE distinta_id = ? ORDER BY ordine", [int(distinta_id)])
    testata = {k: valore_pulito(v) for k, v in df_t.iloc[0].items()}
    righe = [{k: valore_pulito(v) for k, v in r.items()} for r in df_r.to_dict("records")]
    # Giocatori in ordine alfabetico anche per le distinte salvate prima di questa regola
    righe = sorted((r for r in righe if r["sezione"] == "GIOCATORE"), key=lambda r: str(r["nominativo"]).casefold()) + \
        [r for r in righe if r["sezione"] != "GIOCATORE"]
    return distinte.genera_docx(modello_distinta_bytes(), distinte.contesto_distinta(testata, righe, comune.NOME_SOCIETA))

def pulsante_pdf_distinta(distinta_id, chiave):
    """«Prepara il PDF» (la conversione richiede qualche secondo) e poi il download; il PDF vale per la versione salvata."""
    stato = f"pdf_distinta_{int(distinta_id)}"
    if st.button("📄 Prepara il PDF", key=chiave + "_prep", help="Crea il PDF identico al file Word, pronto da stampare."):
        try:
            with st.spinner("Preparo il PDF…"):
                st.session_state[stato] = distinte.docx_in_pdf(docx_distinta(distinta_id))
        except Exception as ex_pdf:
            st.session_state.pop(stato, None)
            st.error(f"PDF non creato: {ex_pdf}")
    if stato in st.session_state:
        st.download_button("📥 Scarica il PDF", st.session_state[stato], file_name=f"distinta_{int(distinta_id)}.pdf",
                           mime="application/pdf", key=chiave + "_dl")

def pagina_distinte():
    area_sportiva()
    st.subheader(":material/assignment: Distinte di gara")

    RUOLI_DISTINTA = ["Allenatore", "Allenatore in seconda", "Dirigente accompagnatore", "Presidente", "Vice presidente",
                      "Dirigente", "Massaggiatore", "Medico", "Preparatore atletico"]

    df_archivio = leggi_df(
        """
        SELECT d.id, d.data_gara, d.ora, d.squadra_casa, d.squadra_ospite, d.campo, d.competizione,
               (SELECT COUNT(*) FROM distinte_gara_righe r WHERE r.distinta_id = d.id AND r.sezione = 'GIOCATORE') AS giocatori
        FROM distinte_gara d
        ORDER BY d.data_gara DESC, d.id DESC
        """,
    )
    if solo_proprie_squadre():
        # L'allenatore vede le distinte con giocatori delle sue squadre (e quelle ancora senza giocatori)
        df_cat_dist = leggi_df(
            "SELECT DISTINCT r.distinta_id, t.categoria FROM distinte_gara_righe r JOIN tesserati_calcio t ON t.anagrafica_id = r.anagrafica_id "
            "WHERE r.sezione = 'GIOCATORE'")
        proprie = set(df_cat_dist.loc[df_cat_dist["categoria"].isin(utente_corrente()["squadre"]), "distinta_id"])
        df_archivio = df_archivio[df_archivio["id"].isin(proprie) | (df_archivio["giocatori"] == 0)]
    df_modello = leggi_df("SELECT nome_file, caricato_il FROM modelli_documenti WHERE nome = 'distinta_gara'")

    schede_distinte = ["📝 Compila distinta", "📚 Archivio", "⚙️ Modello Word"]
    scheda_distinte = scheda_attiva(schede_distinte, "distinte_scheda")

    if scheda_distinte == schede_distinte[0]:
        etichette = {0: "➕ Nuova distinta"}
        # Convocazioni fatte dalla parte sportiva che non hanno ancora una distinta: la segreteria le trova già pronte
        df_conv = leggi_df(
            "SELECT e.id, e.data, e.ora, e.categoria, e.avversario, e.luogo, e.squadra_casa, e.squadra_ospite, e.competizione, "
            "(SELECT COUNT(*) FROM presenze_evento p WHERE p.evento_id = e.id AND p.stato = 'CONVOCATO') AS convocati "
            "FROM eventi_squadra e WHERE e.tipo = 'PARTITA' AND e.data BETWEEN ? AND ? AND NOT EXISTS (SELECT 1 FROM distinte_gara d WHERE d.evento_id = e.id) "
            "ORDER BY e.data, e.id", [str(datetime.date.today() - datetime.timedelta(days=30)), str(datetime.date.today() + datetime.timedelta(days=14))])
        if solo_proprie_squadre():
            df_conv = df_conv[df_conv["categoria"].isin(utente_corrente()["squadre"])]
        conv_righe = {f"c{int(r.id)}": r for r in df_conv.itertuples()}
        for chiave_cv, r in conv_righe.items():
            etichette[chiave_cv] = (f"{'📣 Dalla convocazione' if r.convocati else '📅 Dal calendario'} del {pd.Timestamp(r.data).strftime('%d/%m/%Y')}"
                                    + (f" contro {r.avversario}" if r.avversario else "")
                                    + f" ({ETICHETTE_SQUADRE.get(r.categoria, r.categoria)}) - da completare")
        for r in df_archivio.itertuples():
            etichette[int(r.id)] = f"{pd.Timestamp(r.data_gara).strftime('%d/%m/%Y')} - {r.squadra_casa or '?'} vs {r.squadra_ospite or '?'}"
        if "dist_sel_prossima" in st.session_state:  # dopo il salvataggio di una nuova distinta si passa alla distinta salvata
            st.session_state["dist_sel"] = st.session_state.pop("dist_sel_prossima")
        if st.session_state.get("dist_sel") not in etichette:
            st.session_state.pop("dist_sel", None)
        st.caption("Le distinte «Dal calendario» comprendono le partite senza distinta degli ultimi 30 giorni e dei prossimi 14 giorni.")
        scelta_dist = st.selectbox("Distinta da compilare", list(etichette), format_func=etichette.get, key="dist_sel",
                                   help="Scegli una distinta dell'archivio per correggerla, creane una nuova, oppure parti da una convocazione "
                                        "già fatta dalla parte sportiva: giocatori e dati della partita arrivano già compilati.")
        conv_sel = conv_righe.get(scelta_dist)
        did = 0 if conv_sel is not None else scelta_dist
        k = f"distc{conv_sel.id}_" if conv_sel is not None else f"dist{did}_"

        # Dati salvati (modifica) oppure, per una nuova distinta, lo staff dell'ultima distinta come proposta
        id_base = did or (int(df_archivio["id"].iloc[0]) if not df_archivio.empty else 0)
        df_t_sal = leggi_df("SELECT * FROM distinte_gara WHERE id = ?", [did])
        df_r_sal = leggi_df("SELECT * FROM distinte_gara_righe WHERE distinta_id = ? ORDER BY ordine", [id_base])
        df_pers = leggi_df(
            """
            SELECT a.id, a.denominazione, a.codice_fiscale, a.tipo_documento, a.numero_documento, t.categoria,
                   t.numero_tessera, t.numero_scheda_attivita, t.tipo_tessera, t.numero_maglia, t.gioca, t.socio_altra_societa, t.carica, t.ruolo_staff,
                   c.data_scadenza, c.stato_idoneita
            FROM tesserati_calcio t
            JOIN anagrafiche a ON a.id = t.anagrafica_id
            LEFT JOIN (
                SELECT anagrafica_id, MAX(data_scadenza) AS data_scadenza, stato_idoneita
                FROM certificati_medici
                GROUP BY anagrafica_id
            ) c ON c.anagrafica_id = a.id
            WHERE t.stato = 'ATTIVO'
            ORDER BY a.denominazione
            """,
        )
        if solo_proprie_squadre():  # l'allenatore vede i suoi giocatori e lo staff
            df_pers = df_pers[df_pers["categoria"].isin(utente_corrente()["squadre"] + ["STAFF"])]
        df_pers = df_pers.drop_duplicates("id")

        testata_sal = {c: valore_pulito(v) for c, v in df_t_sal.iloc[0].items()} if not df_t_sal.empty else {}
        righe_sal = [{c: valore_pulito(v) for c, v in r.items()} for r in df_r_sal.to_dict("records")]
        if not did:
            righe_sal = [r for r in righe_sal if r["sezione"] == "DIRIGENTE"]
        conv_ids = []
        if conv_sel is not None:  # la partita arriva dalla convocazione; l'avversario è la squadra ospite, da correggere se si gioca fuori
            testata_sal = {"data_gara": str(conv_sel.data), "ora": conv_sel.ora, "campo": conv_sel.luogo, "squadra_ospite": conv_sel.avversario}
            if valore_pulito(conv_sel.squadra_casa) and valore_pulito(conv_sel.squadra_ospite):  # partita del calendario: casa e ospite come scritti dalla lega
                testata_sal.update({"squadra_casa": conv_sel.squadra_casa, "squadra_ospite": conv_sel.squadra_ospite,
                                    "competizione": valore_pulito(conv_sel.competizione)})
            conv_ids = [int(x) for x in leggi_df("SELECT anagrafica_id FROM presenze_evento WHERE evento_id = ? AND stato = 'CONVOCATO'",
                                                 [int(conv_sel.id)])["anagrafica_id"]]
        sal_gioc = {r["anagrafica_id"]: r for r in righe_sal if r["sezione"] == "GIOCATORE" and r.get("anagrafica_id")}
        sal_dir = {r["anagrafica_id"]: r for r in righe_sal if r["sezione"] == "DIRIGENTE" and r.get("anagrafica_id")}

        pers = {int(r["id"]): {c: valore_pulito(v) for c, v in r.items()} for r in df_pers.to_dict("records")}

        st.markdown("##### Partita")
        c1, c2, c3 = st.columns(3)
        data_def = datetime.date.fromisoformat(testata_sal["data_gara"]) if testata_sal.get("data_gara") else datetime.date.today()
        data_gara = c1.date_input("Data gara", value=data_def, format="DD/MM/YYYY", key=k + "data")
        ora = c2.text_input("Ora", value=testata_sal.get("ora") or "", placeholder="es. 14:30", key=k + "ora")
        campo = c3.text_input("Campo", value=testata_sal.get("campo") or "", key=k + "campo")
        c4, c5, c6, c7 = st.columns(4)
        squadra_casa = c4.text_input("Squadra di casa (1ª nominata)", value=testata_sal.get("squadra_casa") or comune.NOME_SOCIETA, key=k + "casa")
        squadra_ospite = c5.text_input("Squadra ospite (2ª nominata)", value=testata_sal.get("squadra_ospite") or "", key=k + "ospite")
        competizione = c6.text_input("Competizione", value=testata_sal.get("competizione") or "", key=k + "comp")
        colori_maglie = c7.text_input("Colori maglie", value=testata_sal.get("colori_maglie") or "", key=k + "colori",
                                      help="Se il modello Word ha le caselle da spuntare, scrivi esattamente il testo della casella.")
        data_iso_gara = data_gara.strftime("%Y-%m-%d")

        def motivo_esclusione(p):
            """Perché la persona non può essere messa in distinta come giocatore alla data della gara ('' se può)."""
            if not p.get("gioca"):
                return "non risulta tra chi gioca (sezione Soci)"
            if not (p.get("numero_scheda_attivita") or p.get("numero_tessera")):
                return "manca il numero di tessera"
            if not p.get("data_scadenza"):
                return "certificato medico mancante"
            if str(p["data_scadenza"]) < data_iso_gara:
                return f"certificato medico scaduto il {pd.Timestamp(p['data_scadenza']).strftime('%d/%m/%Y')}"
            if p.get("stato_idoneita") in ("NON_IDONEO", "IN_ATTESA"):
                return f"certificato medico: {str(p['stato_idoneita']).replace('_', ' ').lower()}"
            return ""

        esclusi = {pid: motivo_esclusione(p) for pid, p in pers.items()}
        ammessi = [pid for pid, m in esclusi.items() if not m]

        st.markdown("##### Giocatori")
        if conv_sel is not None:
            def_gioc = [pid for pid in conv_ids if pid in ammessi]
            non_piu_ammessi = [pid for pid in conv_ids if pid not in ammessi]
            st.info(("Giocatori e dati della partita arrivano dalla convocazione" if conv_ids else "I dati della partita arrivano dal calendario")
                    + ": controlla la squadra di casa, aggiungi le persone autorizzate ad accedere al terreno di gioco e salva.")
        else:
            def_gioc = [pid for pid in sal_gioc if pid in ammessi]
            non_piu_ammessi = [pid for pid in sal_gioc if pid not in ammessi]
        if non_piu_ammessi:
            st.warning("Tolti dalla distinta perché alla data della gara non possono giocare: " + ", ".join(
                f"{pers[pid]['denominazione']} ({esclusi[pid]})" if pid in pers else str((sal_gioc.get(pid) or {}).get("nominativo", pid))
                for pid in non_piu_ammessi))
        situazioni_dist = situazione_disciplinare(set(pers), conv_sel.categoria if conv_sel is not None else None, data_gara)
        sel_gioc = st.multiselect("Giocatori convocati (in distinta compaiono in ordine alfabetico)", ammessi, default=def_gioc,
                                  format_func=lambda pid: pers[pid]["denominazione"] + segno_disciplina(situazioni_dist.get(pid)), key=k + "gioc",
                                  placeholder="Scrivi il nome per cercare o scegli i giocatori")
        sel_gioc = sorted(sel_gioc, key=lambda pid: pers[pid]["denominazione"].casefold())
        # Limiti della squadra (Impostazioni → Squadre): quella della convocazione, altrimenti la più frequente tra i giocatori scelti
        valori_sq = comune.valori_squadre()
        cat_limiti = conv_sel.categoria if conv_sel is not None and valore_pulito(conv_sel.categoria) else next(
            iter(Counter(pers[pid].get("categoria") for pid in sel_gioc if pers[pid].get("categoria") not in (None, "STAFF")).most_common(1)), ("PRIMA_SQUADRA",))[0]
        comune.mostra_limite(len(sel_gioc), regole_squadra.max_giocatori(valori_sq, cat_limiti), "Giocatori in distinta")
        for pid in sel_gioc:
            if situazioni_dist.get(pid, ("",))[0] == "SQUALIFICATO":
                st.warning(f"⛔ {pers[pid]['denominazione']}: {situazioni_dist[pid][1]}. Controlla sul comunicato prima di metterlo in distinta.")
        with st.expander(f"🚫 Non selezionabili alla data della gara ({sum(1 for pid, m in esclusi.items() if m and pers[pid].get('gioca'))})"):
            st.caption("Solo chi gioca, ha il numero di tessera e un certificato medico valido il giorno della gara può essere messo in distinta.")
            for pid, m in esclusi.items():
                if m and pers[pid].get("gioca"):
                    st.write(f"- {pers[pid]['denominazione']}: {m}")

        righe_gioc = []
        if sel_gioc:
            h = st.columns([3, 1, 1, 1, 1.2, 2])
            for col, txt in zip(h, ["Giocatore / n° usato", "Maglia", "Cap.", "Tipo tessera", "Documento", "N° documento"]):
                col.caption(txt)
            for i, pid in enumerate(sel_gioc):
                p, sal = pers[pid], sal_gioc.get(pid, {})
                numero = p.get("numero_scheda_attivita") or p.get("numero_tessera")
                tipo_def = sal.get("tipo_tessera") or ("A" if p.get("numero_scheda_attivita") else (p.get("tipo_tessera") or "A"))
                cols = st.columns([3, 1, 1, 1, 1.2, 2])
                cols[0].markdown(f"**{p['denominazione']}**  \n{'scheda attività' if p.get('numero_scheda_attivita') or p.get('socio_altra_societa') else 'tessera'} {numero}")
                # Proposta: numero della distinta salvata, altrimenti la maglia abituale del tesserato (0 = da assegnare)
                maglia = cols[1].number_input("Maglia", 0, 99, int(sal.get("numero_maglia") or p.get("numero_maglia") or 0), key=f"{k}m{pid}", label_visibility="collapsed")
                opz_cap = ["—", "C", "VC"]
                cap = cols[2].selectbox("Cap.", opz_cap, index=opz_cap.index(sal.get("capitano") or "—"), key=f"{k}c{pid}", label_visibility="collapsed")
                cap = "" if cap == "—" else cap
                tipo = cols[3].text_input("Tipo", value=tipo_def, key=f"{k}t{pid}", label_visibility="collapsed")
                tdoc = cols[4].text_input("Doc", value=sal.get("tipo_documento") or p.get("tipo_documento") or "", placeholder="es. CIE", key=f"{k}td{pid}", label_visibility="collapsed")
                ndoc = cols[5].text_input("N° doc", value=sal.get("numero_documento") or p.get("numero_documento") or "", key=f"{k}nd{pid}", label_visibility="collapsed")
                nascita = distinte.data_nascita_da_cf(p.get("codice_fiscale"))
                righe_gioc.append(dict(sezione="GIOCATORE", anagrafica_id=pid, nominativo=p["denominazione"], numero_maglia=int(maglia) or None,
                                       capitano=cap, ruolo=None, data_nascita=nascita.isoformat() if nascita else None,
                                       tipo_tessera=tipo.strip(), numero_tessera=str(numero), tipo_documento=tdoc.strip(), numero_documento=ndoc.strip()))

        st.markdown("##### Persone autorizzate ad accedere al terreno di gioco")
        def_dir = [pid for pid in sal_dir if pid in pers]
        sel_dir = st.multiselect("Allenatori e dirigenti", list(pers), default=def_dir,
                                 format_func=lambda pid: pers[pid]["denominazione"] + segno_disciplina(situazioni_dist.get(pid)), key=k + "dir",
                                 placeholder="Scrivi il nome per cercare o scegli", help="Per una nuova distinta viene proposto lo staff dell'ultima distinta salvata.")
        for pid in sel_dir:
            if situazioni_dist.get(pid, ("",))[0] == "SQUALIFICATO":
                st.warning(f"⛔ {pers[pid]['denominazione']}: {situazioni_dist[pid][1]}. Controlla sul comunicato prima di inserire il nome in distinta.")
        comune.mostra_limite(len(sel_dir), regole_squadra.max_dirigenti(valori_sq, cat_limiti), "Allenatori e dirigenti in distinta")
        righe_dir = []
        if sel_dir:
            h = st.columns([3, 2, 1, 1.2, 2])
            for col, txt in zip(h, ["Persona / n° tessera", "Ruolo", "Tipo tessera", "Documento", "N° documento"]):
                col.caption(txt)
            for pid in sel_dir:
                p, sal = pers[pid], sal_dir.get(pid, {})
                numero = p.get("numero_tessera") or p.get("numero_scheda_attivita") or ""
                tipo_def = sal.get("tipo_tessera") or p.get("tipo_tessera") or ("D/A" if p.get("gioca") else "D")
                cols = st.columns([3, 2, 1, 1.2, 2])
                cols[0].markdown(f"**{p['denominazione']}**  \ntessera {numero or '⚠️ mancante'}")
                ruolo_sal = sal.get("ruolo") or qualifiche.ruolo_in_distinta(p.get("ruolo_staff"), p.get("carica"))
                opz_ruoli = RUOLI_DISTINTA if ruolo_sal in RUOLI_DISTINTA else [ruolo_sal] + RUOLI_DISTINTA
                ruolo = cols[1].selectbox("Ruolo", opz_ruoli, index=opz_ruoli.index(ruolo_sal), key=f"{k}r{pid}", label_visibility="collapsed")
                tipo = cols[2].text_input("Tipo", value=tipo_def, key=f"{k}dt{pid}", label_visibility="collapsed")
                tdoc = cols[3].text_input("Doc", value=sal.get("tipo_documento") or p.get("tipo_documento") or "", placeholder="es. CIE", key=f"{k}dtd{pid}", label_visibility="collapsed")
                ndoc = cols[4].text_input("N° doc", value=sal.get("numero_documento") or p.get("numero_documento") or "", key=f"{k}dnd{pid}", label_visibility="collapsed")
                righe_dir.append(dict(sezione="DIRIGENTE", anagrafica_id=pid, nominativo=p["denominazione"], numero_maglia=None, capitano=None,
                                      ruolo=ruolo, data_nascita=None, tipo_tessera=tipo.strip(), numero_tessera=str(numero),
                                      tipo_documento=tdoc.strip(), numero_documento=ndoc.strip()))

        # Chi è sia giocatore sia dirigente: con la scheda attività compare con due numeri diversi
        for pid in set(sel_gioc) & set(sel_dir):
            p = pers[pid]
            if p.get("numero_scheda_attivita"):
                st.info(f"{p['denominazione']}: tra i giocatori con la scheda attività {p['numero_scheda_attivita']}, tra i dirigenti con la tessera {p.get('numero_tessera')}.")
            else:
                st.warning(f"{p['denominazione']} è sia tra i giocatori sia tra i dirigenti con lo stesso numero di tessera: verifica che il regolamento lo consenta.")

        errori = []
        maglie = [r["numero_maglia"] for r in righe_gioc if r["numero_maglia"]]
        doppie = sorted({m for m in maglie if maglie.count(m) > 1})
        if doppie:
            errori.append("Numeri di maglia ripetuti: " + ", ".join(map(str, doppie)) + ".")
        for sigla in ("C", "VC"):
            if sum(1 for r in righe_gioc if r["capitano"] == sigla) > 1:
                errori.append(f"C'è più di un {'capitano' if sigla == 'C' else 'vice capitano'}.")
        for e in errori:
            st.error(e)

        etichetta_salva = "💾 Salva modifiche alla distinta" if did else "💾 Salva distinta"
        if not sel_gioc:
            st.caption("Seleziona almeno un giocatore per poter salvare la distinta.")
        if st.button(etichetta_salva, type="primary", disabled=bool(errori) or not sel_gioc, key=k + "salva"):
            adesso = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            valori = [data_iso_gara, ora.strip(), campo.strip(), squadra_casa.strip(), squadra_ospite.strip(), competizione.strip(), colori_maglie.strip()]
            try:
                with db_write() as w_conn:
                    if did:
                        w_conn.execute(
                            "UPDATE distinte_gara SET data_gara = ?, ora = ?, campo = ?, squadra_casa = ?, squadra_ospite = ?, competizione = ?, "
                            "colori_maglie = ?, modificata_il = ? WHERE id = ?",
                            valori + [adesso, int(did)],
                        )
                        w_conn.execute("DELETE FROM distinte_gara_righe WHERE distinta_id = ?", [int(did)])
                        id_salvata = int(did)
                    else:
                        id_salvata = int(w_conn.execute(
                            "INSERT INTO distinte_gara (data_gara, ora, campo, squadra_casa, squadra_ospite, competizione, colori_maglie, creata_il, evento_id) "
                            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            valori + [adesso, int(conv_sel.id) if conv_sel is not None else None],
                        ).lastrowid)
                    for ordine, r in enumerate(righe_gioc + righe_dir):
                        w_conn.execute(
                            "INSERT INTO distinte_gara_righe (distinta_id, sezione, ordine, anagrafica_id, nominativo, numero_maglia, capitano, ruolo, "
                            "data_nascita, tipo_tessera, numero_tessera, tipo_documento, numero_documento) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            [id_salvata, r["sezione"], ordine, int(r["anagrafica_id"]), r["nominativo"], r["numero_maglia"], r["capitano"] or None,
                             r["ruolo"], r["data_nascita"], r["tipo_tessera"] or None, r["numero_tessera"] or None,
                             r["tipo_documento"] or None, r["numero_documento"] or None],
                        )
                    # La convocazione segue la distinta (e viceversa): stessa partita, stessi giocatori, anche se la distinta è stata fatta per prima
                    ev_coll = int(conv_sel.id) if conv_sel is not None else (int(testata_sal["evento_id"]) if did and testata_sal.get("evento_id") else None)
                    if ev_coll is None:
                        cats = [pers[r["anagrafica_id"]].get("categoria") for r in righe_gioc]
                        cats = [c for c in cats if c and c != "STAFF"]
                        if cats:
                            cat_ev = max(set(cats), key=cats.count)
                            trovato = w_conn.execute("SELECT id FROM eventi_squadra WHERE tipo = 'PARTITA' AND categoria = ? AND data = ? ORDER BY id LIMIT 1",
                                                     [cat_ev, data_iso_gara]).fetchone()
                            if trovato:
                                ev_coll = int(trovato[0])
                            else:
                                avversario_ev = squadra_ospite.strip() if squadra_casa.strip() == comune.NOME_SOCIETA else squadra_casa.strip()
                                ev_coll = int(w_conn.execute(
                                    "INSERT INTO eventi_squadra (tipo, data, ora, categoria, avversario, luogo, squadra_casa, squadra_ospite, competizione) "
                                    "VALUES ('PARTITA', ?, ?, ?, ?, ?, ?, ?, ?)",
                                    [data_iso_gara, ora.strip() or None, cat_ev, avversario_ev or None, campo.strip() or None, squadra_casa.strip() or None,
                                     squadra_ospite.strip() or None, competizione.strip() or None]).lastrowid)
                            w_conn.execute("UPDATE distinte_gara SET evento_id = ? WHERE id = ?", [ev_coll, id_salvata])
                    if ev_coll is not None:
                        w_conn.execute("DELETE FROM presenze_evento WHERE evento_id = ? AND stato = 'CONVOCATO'", [ev_coll])
                        for r in righe_gioc:
                            w_conn.execute("INSERT OR IGNORE INTO presenze_evento (evento_id, anagrafica_id, stato) VALUES (?, ?, 'CONVOCATO')",
                                           [ev_coll, int(r["anagrafica_id"])])
                    # Documento e tipo di tessera tornano in anagrafica, così la prossima distinta li propone già compilati
                    for r in righe_gioc + righe_dir:
                        if r["tipo_documento"] or r["numero_documento"]:
                            w_conn.execute("UPDATE anagrafiche SET tipo_documento = ?, numero_documento = ? WHERE id = ?",
                                           [r["tipo_documento"] or None, r["numero_documento"] or None, int(r["anagrafica_id"])])
                        if r["tipo_tessera"] and r["numero_tessera"] == str(pers[r["anagrafica_id"]].get("numero_tessera") or ""):
                            w_conn.execute("UPDATE tesserati_calcio SET tipo_tessera = ? WHERE anagrafica_id = ?",
                                           [r["tipo_tessera"], int(r["anagrafica_id"])])
                if not did:
                    st.session_state["dist_sel_prossima"] = id_salvata
                    for chiave in [c for c in st.session_state if str(c).startswith(k)]:
                        del st.session_state[chiave]  # la prossima "Nuova distinta" riparte vuota
                st.session_state.pop(f"pdf_distinta_{id_salvata}", None)
                st.session_state["flash"] = "Distinta salvata: scaricala qui sotto o dall'Archivio."
                st.rerun()
            except Exception as ex_dist:
                st.error(f"Errore nel salvataggio della distinta: {ex_dist}")

        if did:
            try:
                st.download_button("📥 Scarica distinta salvata (Word)", docx_distinta(did), file_name=f"distinta_{did}.docx",
                                   mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", key=f"scarica_{did}")
                pulsante_pdf_distinta(did, f"pdf_comp_{did}")
                st.caption("Il file contiene la versione salvata: se hai cambiato qualcosa sopra, salva prima di scaricare.")
            except Exception as ex_docx:
                st.error(f"Errore nella compilazione del modello Word: {ex_docx}")

    if scheda_distinte == schede_distinte[1]:
        if df_archivio.empty:
            st.info("Nessuna distinta salvata.")
        else:
            vista = df_archivio.rename(columns={"data_gara": "Data", "ora": "Ora", "squadra_casa": "Casa", "squadra_ospite": "Ospite",
                                                "campo": "Campo", "competizione": "Competizione", "giocatori": "Giocatori"}).drop(columns=["id"])
            vista["Data"] = pd.to_datetime(vista["Data"])
            tabella(vista, width="stretch", hide_index=True)
            etichette_arch = {int(r.id): f"{pd.Timestamp(r.data_gara).strftime('%d/%m/%Y')} - {r.squadra_casa or '?'} vs {r.squadra_ospite or '?'}"
                              for r in df_archivio.itertuples()}
            id_arch = st.selectbox("Distinta", list(etichette_arch), format_func=etichette_arch.get, key="arch_sel")
            ca, cb = st.columns(2)
            try:
                ca.download_button("📥 Scarica (Word)", docx_distinta(id_arch), file_name=f"distinta_{id_arch}.docx",
                                   mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document", key=f"arch_dl_{id_arch}")
            except Exception as ex_docx:
                ca.error(f"Errore nella compilazione del modello Word: {ex_docx}")
            with ca:
                pulsante_pdf_distinta(id_arch, f"pdf_arch_{id_arch}")
            conferma = cb.checkbox("Confermo l'eliminazione", key=f"arch_conf_{id_arch}")
            if cb.button("🗑️ Elimina distinta", disabled=not conferma, key=f"arch_del_{id_arch}"):
                try:
                    with db_write() as w_conn:
                        w_conn.execute("DELETE FROM distinte_gara_righe WHERE distinta_id = ?", [int(id_arch)])
                        w_conn.execute("DELETE FROM distinte_gara WHERE id = ?", [int(id_arch)])
                    st.session_state["flash"] = "Distinta eliminata."
                    st.rerun()
                except Exception as ex_del:
                    st.error(f"Errore nell'eliminazione: {ex_del}")

    if scheda_distinte == schede_distinte[2]:
        if df_modello.empty:
            st.info("In uso: modello generico del gestionale. Puoi caricare il modello Word del tuo ente con i segnaposto.")
        else:
            st.success(f"In uso: modello caricato «{df_modello['nome_file'].iloc[0]}» ({df_modello['caricato_il'].iloc[0]}).")
        with open(distinte.MODELLO_GENERICO, "rb") as f:
            st.download_button("📄 Scarica il modello generico (da usare come esempio)", f.read(), file_name="modello_distinta_generico.docx",
                               mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        with st.expander("Segnaposto utilizzabili nel modello Word"):
            st.markdown(
                "- Partita: `{{ societa }}`, `{{ squadra_casa }}`, `{{ squadra_ospite }}`, `{{ data }}`, `{{ ora }}`, `{{ campo }}`, "
                "`{{ competizione }}`, `{{ colori_maglie }}`; `{{ spunta('Bianca') }}` stampa ☒ se i colori maglie sono «Bianca», altrimenti □.\n"
                "- Tabella giocatori: una riga con `{%tr for g in giocatori|righe(20) %}`, la riga con i campi e una riga con `{%tr endfor %}` "
                "(20 = righe stampate anche se vuote). Campi: `{{ g.maglia }}`, `{{ g.nome }}`, `{{ g.cap }}`, `{{ g.nascita }}` "
                "(oppure `{{ g.nascita_g }}`, `{{ g.nascita_m }}`, `{{ g.nascita_a }}`), `{{ g.tipo_tessera }}`, `{{ g.tessera }}`, "
                "`{{ g.tipo_doc }}`, `{{ g.num_doc }}`.\n"
                "- Tabella staff: come sopra con `{%tr for d in dirigenti|righe(5) %}` e i campi `{{ d.ruolo }}`, `{{ d.nome }}`, "
                "`{{ d.tipo_tessera }}`, `{{ d.tessera }}`, `{{ d.tipo_doc }}`, `{{ d.num_doc }}`."
            )
        if solo_proprie_squadre():
            st.caption("Il modello vale per tutta la società: lo cambiano la segreteria o l'amministratore.")
        else:
            file_modello = st.file_uploader("Carica modello Word (.docx)", type=["docx"], key="modello_distinta_upl")
            if file_modello is not None and st.button("💾 Usa questo modello", key="modello_distinta_salva"):
                contenuto = file_modello.getvalue()
                try:
                    distinte.genera_docx(contenuto, distinte.contesto_distinta({}, [], comune.NOME_SOCIETA))  # prova di compilazione
                except Exception as ex_mod:
                    st.error(f"Il modello non è valido: {ex_mod}")
                else:
                    with db_write() as w_conn:
                        w_conn.execute(
                            "INSERT INTO modelli_documenti (nome, nome_file, contenuto_base64, caricato_il) VALUES ('distinta_gara', ?, ?, ?) "
                            "ON CONFLICT(nome) DO UPDATE SET nome_file = excluded.nome_file, contenuto_base64 = excluded.contenuto_base64, "
                            "caricato_il = excluded.caricato_il",
                            [file_modello.name, base64.b64encode(contenuto).decode("ascii"), datetime.datetime.now().strftime("%d/%m/%Y %H:%M")],
                        )
                    st.session_state["flash"] = "Modello della distinta aggiornato."
                    st.rerun()
            if not df_modello.empty and st.button("↩️ Torna al modello generico", key="modello_distinta_reset"):
                with db_write() as w_conn:
                    w_conn.execute("DELETE FROM modelli_documenti WHERE nome = 'distinta_gara'")
                st.session_state["flash"] = "Ripristinato il modello generico."
                st.rerun()
