"""Pagina «Convocazioni e presenze»."""
from modules.pagine import comune
from modules.pagine.comune import tabella
import datetime
import difflib
import urllib.parse
import zlib
import pandas as pd
import streamlit as st
from modules import calendario, disciplina, qualifiche, quote, regole_squadra, solleciti, sportbit, squadra
from modules.pagine.comune import (dove_si_cambia, utente_corrente, nome_squadra, db_write, leggi_df, valore_pulito, leggi_impostazione,
    salva_impostazioni, puo_salvare, area_sportiva, solo_proprie_squadre, stagione_sportiva, scheda_attiva, registra_spesa, situazione_disciplinare, segno_disciplina)

def importa_da_sportbit(ev_id, ev, nomi_sq):
    """Risultato, reti, ammonizioni ed espulsioni della partita letti dalla pagina pubblica di Sportbit, da controllare prima di applicarli."""
    chiave = f"sb_dati_{ev_id}"
    with st.expander("🔗 Importa da Sportbit (risultato, reti e cartellini)", expanded=chiave in st.session_state):
        st.caption("Apri la partita sul sito, copia l'indirizzo della pagina e incollalo qui. Vengono presi solo i dati della tua squadra; "
                   "minuti, titolari e assist restano da inserire a mano.")
        st.caption("ℹ️ Funziona con le pagine partita di Sportbit (sportbit.it). Se la tua lega usa un altro sito o un altro indirizzo, "
                   "va cambiato l'indirizzo (impostazione SPORTBIT_URL nei Secrets) o adattato `modules/sportbit.py`: vedi il README.")
        c1, c2 = st.columns([4, 1])
        link = c1.text_input("Link o codice della partita", key=f"sb_link_{ev_id}", placeholder="https://www.sportbit.it/Page/GameDetails.aspx?GameCompleteCode=…")
        c2.write("")
        if c2.button("🔍 Leggi", key=f"sb_leggi_{ev_id}"):
            codice = sportbit.codice_partita(link)
            if not codice:
                st.error("Non riconosco il link: deve contenere il codice della partita, per esempio «…GameCompleteCode=2321-180498».")
            else:
                try:
                    with st.spinner("Leggo la pagina di Sportbit…"):
                        st.session_state[chiave] = sportbit.leggi_partita(sportbit.scarica_partita(codice, indirizzo=comune.SPORTBIT_URL or None))
                except (RuntimeError, ValueError) as ex_sb:
                    st.session_state.pop(chiave, None)
                    st.error(str(ex_sb))
        dati = st.session_state.get(chiave)
        if not dati:
            return
        st.markdown(f"**{dati['casa']} {'-' if dati['reti_casa'] is None else dati['reti_casa']} – "
                    f"{'-' if dati['reti_ospite'] is None else dati['reti_ospite']} {dati['ospite']}**"
                    + (f" · {pd.to_datetime(dati['data']).strftime('%d/%m/%Y')}" if dati["data"] else "") + (f" ore {dati['ora']}" if dati["ora"] else ""))
        if dati["data"] and dati["data"] != str(ev["data"])[:10]:
            st.warning(f"La data della partita su Sportbit è diversa da quella della convocazione ({pd.to_datetime(ev['data']).strftime('%d/%m/%Y')}): "
                       "controlla di aver scelto la partita giusta.")
        riferimento = leggi_impostazione("nome_nei_comunicati", "") or comune.NOME_SOCIETA
        simili = [difflib.SequenceMatcher(None, " ".join(disciplina.chiave_nome(riferimento)), " ".join(disciplina.chiave_nome(dati[l]))).ratio()
                  for l in ("casa", "ospite")]
        lato = st.radio("La tua squadra è", ["casa", "ospite"], index=simili.index(max(simili)), horizontal=True, key=f"sb_lato_{ev_id}",
                        format_func=lambda l: f"{dati[l]} ({'casa' if l == 'casa' else 'ospite'})")
        mie = dati["giocatori_" + lato]
        nostre, loro = (dati["reti_casa"], dati["reti_ospite"]) if lato == "casa" else (dati["reti_ospite"], dati["reti_casa"])
        if not mie:
            st.info("Su Sportbit per la tua squadra non risultano reti né cartellini.")
        opzioni = [None] + list(nomi_sq)
        with st.form(f"sb_conferma_{ev_id}"):
            scelte = []
            for i, g in enumerate(mie):
                certo, sugg = disciplina.abbina_nome(g["nome"], nomi_sq)
                iniziale = certo or (sugg[0] if sugg else None)
                a1, a2 = st.columns([2, 3])
                a1.markdown(f"**{g['nome']}** · " + " ".join(x for x in (f"⚽ {g['reti']}" if g["reti"] else "", f"🟨 {g['ammonizioni']}" if g["ammonizioni"] else "",
                                                                       f"🟥 {g['espulsioni']}" if g["espulsioni"] else "") if x))
                scelte.append(a2.selectbox("Giocatore", opzioni, index=opzioni.index(iniziale), key=f"sb_ab_{ev_id}_{lato}_{i}", label_visibility="collapsed",
                                           format_func=lambda a: "— non registrare —" if a is None else nomi_sq[a]))
            if st.form_submit_button("✅ Applica al tabellino", type="primary"):
                assegnate = sum(g["reti"] for g, a in zip(mie, scelte) if a is not None)
                try:
                    with db_write() as w_conn:
                        if nostre is not None and loro is not None:
                            w_conn.execute("UPDATE eventi_squadra SET gol_nostri = ?, gol_avversari = ? WHERE id = ?", [nostre, loro, ev_id])
                        for g, aid in zip(mie, scelte):
                            if aid is None:
                                continue
                            w_conn.execute(
                                "INSERT INTO tabellino_giocatori (evento_id, anagrafica_id, titolare, reti, assist, ammonizioni, espulso) VALUES (?, ?, 0, ?, 0, ?, ?) "
                                "ON CONFLICT(evento_id, anagrafica_id) DO UPDATE SET reti = excluded.reti, ammonizioni = excluded.ammonizioni, espulso = excluded.espulso",
                                [ev_id, int(aid), g["reti"], min(g["ammonizioni"], 2), 1 if g["espulsioni"] else 0])
                    st.session_state.pop(chiave, None)
                    st.session_state[f"tab_ver_{ev_id}"] = st.session_state.get(f"tab_ver_{ev_id}", 0) + 1
                    avviso = ""
                    if nostre is not None and assegnate != nostre:
                        avviso = f" Attenzione: reti assegnate ai giocatori {assegnate}, nel risultato {nostre} (autoreti o giocatori non abbinati?)."
                    st.session_state["flash"] = "Dati di Sportbit applicati al tabellino: controlla e aggiungi minuti, titolari e assist." + avviso
                    st.rerun()
                except Exception as ex_ap:
                    st.error(f"Errore nel salvataggio: {ex_ap}")


def scheda_tabellino(cat_sq, nomi_sq):
    """Tabellino della partita: risultato e, per ogni giocatore, titolare, minuti, reti, assist, ammonizioni ed espulsione."""
    df_ev = leggi_df("SELECT * FROM eventi_squadra WHERE tipo = 'PARTITA' AND categoria = ? AND data <= ? ORDER BY data DESC, id DESC",
                     [cat_sq, str(datetime.date.today())])
    if df_ev.empty:
        st.info("Il tabellino si compila per le partite già giocate, registrate con la convocazione o importate dal calendario (scheda «Convocazioni»).")
        return
    etich = {f"{pd.to_datetime(r.data).strftime('%d/%m/%Y')}" + (f" contro {r.avversario}" if r.avversario else ""): int(r.id) for r in df_ev.itertuples()}
    ev_id = etich[st.selectbox("Partita", list(etich), key="tab_partita")]
    ev = df_ev[df_ev["id"] == ev_id].iloc[0]
    salvati = leggi_df("SELECT * FROM tabellino_giocatori WHERE evento_id = ?", [ev_id]).set_index("anagrafica_id")
    convocati = leggi_df("SELECT anagrafica_id FROM presenze_evento WHERE evento_id = ? AND stato = 'CONVOCATO'", [ev_id])["anagrafica_id"].tolist()
    in_tabella = [a for a in dict.fromkeys(convocati + salvati.index.tolist()) if a in nomi_sq]
    altri = [a for a in nomi_sq if a not in in_tabella]
    versione = st.session_state.get(f"tab_ver_{ev_id}", 0)  # cambia quando l'importazione riscrive il tabellino, per ripartire dai dati salvati
    importa_da_sportbit(ev_id, ev, nomi_sq)
    extra = st.multiselect("Altri giocatori che hanno giocato (non convocati)", altri, format_func=lambda a: nomi_sq[a],
                           placeholder="Nessuno", key=f"tab_extra_{ev_id}_{versione}")
    elenco = in_tabella + extra
    with st.form(f"tabellino_{ev_id}_{len(extra)}_{versione}"):
        r1, r2, r3 = st.columns([1, 1, 2])
        noto = pd.notna(ev["gol_nostri"])
        gol_n = r1.number_input("Reti nostre", min_value=0, value=int(ev["gol_nostri"]) if noto else 0, step=1)
        gol_a = r2.number_input("Reti avversarie", min_value=0, value=int(ev["gol_avversari"]) if noto else 0, step=1)
        con_risultato = r3.checkbox("Indica il risultato", value=bool(noto), help="Lascia vuoto se non vuoi registrarlo.")
        righe = pd.DataFrame({
            "Giocatore": [nomi_sq[a] for a in elenco],
            "Ha giocato": [bool(a in salvati.index) or a in extra for a in elenco],
            "Titolare": [bool(salvati.at[a, "titolare"]) if a in salvati.index else False for a in elenco],
            "Minuti": [salvati.at[a, "minuti"] if a in salvati.index and pd.notna(salvati.at[a, "minuti"]) else None for a in elenco],
            "Reti": [int(salvati.at[a, "reti"]) if a in salvati.index else 0 for a in elenco],
            "Assist": [int(salvati.at[a, "assist"]) if a in salvati.index else 0 for a in elenco],
            "Ammonizioni": [int(salvati.at[a, "ammonizioni"]) if a in salvati.index else 0 for a in elenco],
            "Espulso": [bool(salvati.at[a, "espulso"]) if a in salvati.index else False for a in elenco],
        })
        modificata = st.data_editor(
            righe, hide_index=True, width="stretch", disabled=["Giocatore"], key=f"tab_editor_{ev_id}_{len(extra)}_{versione}",
            column_config={"Minuti": st.column_config.NumberColumn(min_value=0, max_value=130, step=1),
                           "Reti": st.column_config.NumberColumn(min_value=0, step=1),
                           "Assist": st.column_config.NumberColumn(min_value=0, step=1),
                           "Ammonizioni": st.column_config.NumberColumn(min_value=0, max_value=2, step=1)})
        if st.form_submit_button("💾 Salva il tabellino", type="primary"):
            # chi non è più in elenco (uscito dalla squadra) resta nel tabellino, con le sue reti
            reti_tot = int(modificata["Reti"].sum()) + int(salvati.loc[~salvati.index.isin(elenco), "reti"].sum())
            if con_risultato and reti_tot > gol_n:
                st.error(f"Le reti dei giocatori ({reti_tot}) superano quelle del risultato ({gol_n}).")
            else:
                try:
                    with db_write() as w_conn:
                        w_conn.execute("UPDATE eventi_squadra SET gol_nostri = ?, gol_avversari = ? WHERE id = ?",
                                       [int(gol_n) if con_risultato else None, int(gol_a) if con_risultato else None, ev_id])
                        for aid, (_, r) in zip(elenco, modificata.iterrows()):
                            w_conn.execute("DELETE FROM tabellino_giocatori WHERE evento_id = ? AND anagrafica_id = ?", [ev_id, int(aid)])
                            if r["Ha giocato"] or r["Reti"] or r["Assist"] or r["Ammonizioni"] or r["Espulso"]:
                                w_conn.execute(
                                    "INSERT INTO tabellino_giocatori (evento_id, anagrafica_id, titolare, minuti, reti, assist, ammonizioni, espulso) "
                                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                    [ev_id, int(aid), int(bool(r["Titolare"])), None if pd.isna(r["Minuti"]) else int(r["Minuti"]), int(r["Reti"]),
                                     int(r["Assist"]), int(r["Ammonizioni"]), int(bool(r["Espulso"]))])
                    st.session_state["flash"] = "Tabellino salvato."
                    st.rerun()
                except Exception as ex_tab:
                    st.error(f"Errore nel salvataggio del tabellino: {ex_tab}")


def scheda_disciplina(con_contabilita):
    """Importazione del comunicato ufficiale (PDF) per la propria società, ammende da registrare come debito ed elenco dei provvedimenti."""
    st.markdown("**📥 Importa il comunicato ufficiale**")
    st.caption("Carica il PDF del comunicato: il programma legge solo ciò che riguarda la tua società (ammonizioni, diffide, squalifiche, ammende, "
               "reti dei marcatori). I nomi delle altre società non vengono salvati. Prima di registrare vedi cosa ha letto e puoi correggerlo.")
    file = st.file_uploader("Comunicato (PDF)", type="pdf", key="disc_pdf") if puo_salvare() else None
    if file is not None:
        try:
            testo = disciplina.testo_pdf(file.getvalue())
        except Exception as ex_pdf:
            st.error(f"Non riesco a leggere il PDF: {ex_pdf}")
            testo = ""
        intestazioni_cu = disciplina.intestazioni_da_testo(leggi_impostazione("intestazioni_comunicato", ""))
        squadre = disciplina.nomi_squadre(testo, intestazioni_cu) if testo else []
        if testo and not squadre:
            st.warning("Non trovo l'elenco delle squadre nel comunicato: il formato potrebbe essere diverso da quello previsto. Non registro nulla.")
        elif squadre:
            salvato = leggi_impostazione("nome_nei_comunicati", "")
            if salvato in squadre:
                predef = squadre.index(salvato)
            else:
                simili = [difflib.SequenceMatcher(None, " ".join(disciplina.chiave_nome(comune.NOME_SOCIETA)), " ".join(disciplina.chiave_nome(s))).ratio()
                          for s in squadre]
                predef = simili.index(max(simili)) if comune.NOME_SOCIETA else 0
            nostra = st.selectbox("Il nome della tua società nel comunicato", squadre, index=predef, key="disc_squadra")
            dati = disciplina.leggi_comunicato(testo, nostra, intestazioni_cu)
            for av in dati["avvisi"]:
                st.warning(av)
            if dati["numero"] is None:  # es. numero e data solo nell'immagine di copertina: si scrivono a mano
                chiave = zlib.crc32(testo.encode())  # un altro comunicato riparte con i campi vuoti
                c_num, c_data = st.columns(2)
                numero_cu = c_num.number_input("Numero del comunicato", min_value=1, step=1, value=None, key=f"disc_num_{chiave}")
                data_cu = c_data.date_input("Data del comunicato", value=None, format="DD/MM/YYYY", key=f"disc_data_{chiave}")
                if numero_cu is None or data_cu is None:
                    st.info("Scrivi numero e data come sono sul comunicato per continuare.")
                    return
                dati.update(numero=int(numero_cu), data=data_cu.isoformat())
            gia = leggi_df("SELECT id FROM comunicati_disciplina WHERE numero = ? AND data = ?", [dati["numero"], dati["data"]])
            st.markdown(f"**Comunicato n. {dati['numero']} del {pd.to_datetime(dati['data']).strftime('%d/%m/%Y')}**")
            somme = [p["nome"] for p in dati["provvedimenti"] if p["tipo"] == "SQUALIFICA_SOMMA"]
            if somme and int(str(dati["data"])[5:7]) < 7:  # seconda metà della stagione sportiva, cioè dopo il 1° gennaio
                st.warning(f"⚠️ Squalifica per somma di ammonizioni dopo il 1° gennaio: {', '.join(somme)}. Il programma conta diffide e ammonizioni "
                           "sull'intera stagione sportiva (1/7-30/6), senza azzerarle a gennaio: controlla sul regolamento e sul comunicato "
                           "che il conteggio corrisponda.")
            if not gia.empty:
                st.info("Questo comunicato è già stato registrato: se lo registri di nuovo le voci vengono sostituite "
                        "(le ammende già registrate come debito restano e non vengono duplicate).")
            persone = leggi_df("SELECT a.id, a.denominazione FROM anagrafiche a JOIN tesserati_calcio t ON t.anagrafica_id = a.id ORDER BY a.denominazione")
            candidati = dict(zip(persone["id"].astype(int), persone["denominazione"]))
            opzioni = [None] + list(candidati)
            voci = [p for p in dati["provvedimenti"] if p["tipo"] != "AMMENDA"] + [dict(m, tipo="RETI") for m in dati["marcatori"]]
            ammende = [p for p in dati["provvedimenti"] if p["tipo"] == "AMMENDA"]
            if not voci and not ammende:
                st.info("Nel comunicato non ci sono provvedimenti né reti per la tua società.")
            with st.form(f"disc_conferma_{dati['numero']}_{dati['data']}_{nostra}"):
                scelte = []
                for i, v in enumerate(voci):
                    certo, sugg = disciplina.abbina_nome(v["nome"], candidati)
                    iniziale = certo or (sugg[0] if sugg else None)
                    c1, c2 = st.columns([2, 3])
                    if v["tipo"] == "RETI":
                        c1.markdown(f"⚽ **{v['nome']}** · {v['reti']} reti")
                    else:
                        dettaglio = (f" fino al {pd.to_datetime(v['fino_al']).strftime('%d/%m/%Y')}" if v.get("fino_al") else "") \
                            + (f" · {v['giornate']} giornate" if v.get("giornate") and v["tipo"] == "SQUALIFICA_GIORNATE" else "")
                        c1.markdown(f"**{v['nome']}** · {disciplina.TIPI[v['tipo']]}{dettaglio}")
                    scelte.append(c2.selectbox("Persona", opzioni, index=opzioni.index(iniziale), key=f"disc_ab_{i}",
                                               format_func=lambda a: "— non registrare —" if a is None else candidati[a],
                                               label_visibility="collapsed",
                                               help="Persona del programma a cui assegnare la voce. Se il nome non coincide, scegli la persona giusta."))
                for p in ammende:
                    st.markdown(f"💶 **Ammenda alla società: {solleciti.euro(p['importo'])}**" if p["importo"] else "💶 **Ammenda alla società** (importo da completare)")
                if st.form_submit_button("💾 Registra nel programma", type="primary", disabled=not (voci or ammende)):
                    try:
                        with db_write() as w_conn:
                            w_conn.execute("INSERT INTO comunicati_disciplina (numero, data, ente, importato_il) VALUES (?, ?, ?, ?) "
                                           "ON CONFLICT(numero, data) DO UPDATE SET ente = excluded.ente",
                                           [dati["numero"], dati["data"], dati["ente"], datetime.datetime.now().isoformat(timespec="seconds")])
                            cid = w_conn.execute("SELECT id FROM comunicati_disciplina WHERE numero = ? AND data = ?", [dati["numero"], dati["data"]]).fetchone()[0]
                            w_conn.execute("DELETE FROM provvedimenti_disciplinari WHERE comunicato_id = ? AND spesa_id IS NULL", [cid])
                            w_conn.execute("DELETE FROM reti_comunicato WHERE comunicato_id = ?", [cid])
                            for v, aid in zip(voci, scelte):
                                if aid is None:
                                    continue
                                if v["tipo"] == "RETI":
                                    w_conn.execute("INSERT OR REPLACE INTO reti_comunicato (comunicato_id, anagrafica_id, reti) VALUES (?, ?, ?)",
                                                   [cid, int(aid), int(v["reti"])])
                                else:
                                    w_conn.execute(
                                        "INSERT INTO provvedimenti_disciplinari (comunicato_id, anagrafica_id, nome_comunicato, tipo, giornate, fino_al, articolo, importo, testo) "
                                        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                        [cid, int(aid), v["nome"], v["tipo"], v.get("giornate"), v.get("fino_al"), v.get("articolo"), v.get("importo"), v["testo"]])
                            gia_reg = [r[0] for r in w_conn.execute(
                                "SELECT importo FROM provvedimenti_disciplinari WHERE comunicato_id = ? AND tipo = 'AMMENDA'", [cid]).fetchall()]
                            for p in ammende:
                                if p["importo"] in gia_reg:
                                    gia_reg.remove(p["importo"])
                                    continue
                                w_conn.execute(
                                    "INSERT INTO provvedimenti_disciplinari (comunicato_id, nome_comunicato, tipo, articolo, importo, testo) "
                                    "VALUES (?, ?, 'AMMENDA', ?, ?, ?)", [cid, nostra, p.get("articolo"), p.get("importo"), p["testo"]])
                            salva_impostazioni(w_conn, {"nome_nei_comunicati": nostra})
                        st.session_state["flash"] = "Comunicato registrato."
                        st.rerun()
                    except Exception as ex_cu:
                        st.error(f"Errore nella registrazione del comunicato: {ex_cu}")

    da_pagare = leggi_df(
        "SELECT p.id, p.importo, p.articolo, c.numero, c.data, c.ente FROM provvedimenti_disciplinari p JOIN comunicati_disciplina c ON c.id = p.comunicato_id "
        "WHERE p.tipo = 'AMMENDA' AND p.spesa_id IS NULL AND p.importo IS NOT NULL ORDER BY c.data, c.numero")
    if not da_pagare.empty and not con_contabilita:
        st.info(f"Ammende da registrare come debito: {len(da_pagare)}. Se ne occupa la segreteria.")
    elif not da_pagare.empty:
        st.markdown("**💶 Ammende da registrare come debito**")
        st.caption("L'ammenda è un debito che nasce con il comunicato: la registro come spesa «da pagare» (conto multe e sanzioni sportive). "
                   "Quando la paghi, la chiudi dalla pagina «Spese e fornitori» → «Spese da pagare».")
        for r in da_pagare.itertuples():
            with st.form(f"amm_{r.id}"):
                a1, a2, a3 = st.columns([2, 1, 1])
                forn = a1.text_input("Creditore (chi riceve il pagamento)", value=str(r.ente or ""),
                                     help="Se esiste già tra i fornitori viene usato quello, altrimenti viene creato.")
                con_scad = a3.checkbox("Indico la scadenza", help="Se non la indichi resta «da completare».")
                scad = a2.date_input("Scadenza", format="DD/MM/YYYY", disabled=not con_scad)
                st.caption(f"Comunicato n. {r.numero} del {pd.to_datetime(r.data).strftime('%d/%m/%Y')}"
                           + (f" · art. {r.articolo}" if r.articolo else "") + f" · {solleciti.euro(float(r.importo))}")
                if st.form_submit_button("➕ Registra il debito"):
                    if not forn.strip():
                        st.error("Indica a chi va pagata l'ammenda.")
                    else:
                        try:
                            with db_write() as w_conn:
                                trovato = w_conn.execute("SELECT id FROM anagrafiche WHERE tipo = 'FORNITORE' AND denominazione = ? LIMIT 1", [forn.strip()]).fetchone()
                                id_forn = int(trovato[0]) if trovato else w_conn.execute(
                                    "INSERT INTO anagrafiche (tipo, denominazione) VALUES ('FORNITORE', ?)", [forn.strip()]).lastrowid
                                mov = registra_spesa(w_conn, id_forn, forn.strip(), f"CU {r.numero}", r.data, f"Ammenda sportiva (comunicato n. {r.numero})",
                                                     quote.CONTO_MULTE, float(r.importo), 0.0, None, data_scadenza=str(scad) if con_scad else None)
                                spesa = w_conn.execute("SELECT id FROM fatture_passive WHERE movimento_id = ? ORDER BY id DESC LIMIT 1", [mov]).fetchone()[0]
                                w_conn.execute("UPDATE provvedimenti_disciplinari SET spesa_id = ? WHERE id = ?", [int(spesa), int(r.id)])
                            st.session_state["flash"] = f"Ammenda di {solleciti.euro(float(r.importo))} registrata come debito da pagare."
                            st.rerun()
                        except Exception as ex_amm:
                            st.error(f"Errore nella registrazione dell'ammenda: {ex_amm}")

    df_reg = leggi_df(
        "SELECT p.anagrafica_id, c.numero, c.data, COALESCE(a.denominazione, p.nome_comunicato) AS persona, p.tipo, p.giornate, p.fino_al, p.importo, p.spesa_id "
        "FROM provvedimenti_disciplinari p JOIN comunicati_disciplina c ON c.id = p.comunicato_id LEFT JOIN anagrafiche a ON a.id = p.anagrafica_id "
        "ORDER BY c.data DESC, c.numero DESC, p.id")
    if solo_proprie_squadre():  # l'allenatore vede i provvedimenti dei giocatori delle sue squadre e quelli della società
        proprie = set(leggi_df("SELECT anagrafica_id FROM tesserati_calcio WHERE categoria IN (%s)" % ",".join("?" * len(utente_corrente()["squadre"])) ,
                               list(utente_corrente()["squadre"]))["anagrafica_id"]) if utente_corrente()["squadre"] else set()
        df_reg = df_reg[(df_reg["tipo"] == "AMMENDA") | df_reg["anagrafica_id"].isin(proprie)]
    st.markdown("**📜 Provvedimenti registrati**")
    if df_reg.empty:
        st.info("Nessun comunicato registrato finora.")
    else:
        def dettaglio(g, f, i, s, t):
            parti = []
            if pd.notna(g) and t == "SQUALIFICA_GIORNATE":
                parti.append(f"{int(g)} giornate")
            if pd.notna(f) and f:
                parti.append("fino al " + pd.to_datetime(f).strftime("%d/%m/%Y"))
            if pd.notna(i):
                parti.append(solleciti.euro(float(i)) + (" · debito registrato" if pd.notna(s) else " · da registrare"))
            return " · ".join(parti)
        tabella(pd.DataFrame({
            "Comunicato": [f"n. {n} del {pd.to_datetime(d).strftime('%d/%m/%Y')}" for n, d in zip(df_reg["numero"], df_reg["data"])],
            "Persona": df_reg["persona"].where(df_reg["tipo"] != "AMMENDA", "Società"), "Provvedimento": df_reg["tipo"].map(disciplina.TIPI),
            "Dettaglio": [dettaglio(*x) for x in zip(df_reg["giornate"], df_reg["fino_al"], df_reg["importo"], df_reg["spesa_id"], df_reg["tipo"])]}),
            width="stretch", hide_index=True)


def importa_calendario(cat_sq):
    """Partite del calendario della lega (Excel di Sportbit) registrate come partite della squadra, pronte per convocazioni e distinte."""
    with st.expander("📅 Importa il calendario delle partite (Excel)"):
        st.caption("Da Sportbit: «Calendario PDF-XLS» → «Calendario per singola squadra» → scarica l'Excel e caricalo qui. Le partite compaiono già pronte "
                   "per le convocazioni e le distinte (squadre, data, ora, campo). Se ricarichi un calendario aggiornato, le partite già presenti "
                   "vengono aggiornate senza toccare convocati e note. Il modello atteso è quello di Sportbit: con un altro formato il programma lo segnala.")
        file = st.file_uploader("File Excel del calendario", type=["xlsx"], key="cal_xlsx") if puo_salvare() else None
        if file is None:
            return
        try:
            dati = calendario.leggi_calendario(file.getvalue())
        except ValueError as ex_cal:
            st.error(str(ex_cal))
            return
        st.markdown(f"**{dati['squadra']}** · {dati['competizione']} · {len(dati['partite'])} partite")
        tabella(pd.DataFrame({
            "Giornata": [p["giornata"] for p in dati["partite"]],
            "Data": [pd.to_datetime(p["data"]).date() for p in dati["partite"]], "Ora": [p["ora"] for p in dati["partite"]],
            "Partita": [f"{p['casa']} - {p['ospite']}" for p in dati["partite"]], "Campo": [p["campo"] for p in dati["partite"]]}),
            width="stretch", hide_index=True)
        if st.button("💾 Registra le partite nella squadra", key="cal_registra", type="primary"):
            nuove = aggiornate = 0
            try:
                with db_write() as w_conn:
                    for p in dati["partite"]:
                        valori = [p["data"], p["ora"] or None, p["avversario"], p["campo"] or None, p["casa"], p["ospite"],
                                  dati["competizione"] or None, p["giornata"], p["numero_gara"] or None]
                        esistente = w_conn.execute(
                            "SELECT id FROM eventi_squadra WHERE tipo = 'PARTITA' AND categoria = ? AND ((numero_gara = ? AND ? <> '') OR data = ?) "
                            "ORDER BY (numero_gara = ?) DESC LIMIT 1", [cat_sq, p["numero_gara"], p["numero_gara"], p["data"], p["numero_gara"]]).fetchone()
                        if esistente:
                            w_conn.execute("UPDATE eventi_squadra SET data = ?, ora = ?, avversario = ?, luogo = ?, squadra_casa = ?, squadra_ospite = ?, "
                                           "competizione = ?, giornata = ?, numero_gara = ? WHERE id = ?", valori + [int(esistente[0])])
                            aggiornate += 1
                        else:
                            w_conn.execute("INSERT INTO eventi_squadra (tipo, data, ora, avversario, luogo, squadra_casa, squadra_ospite, competizione, "
                                           "giornata, numero_gara, categoria) VALUES ('PARTITA', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", valori + [cat_sq])
                            nuove += 1
                st.session_state["flash"] = f"Calendario registrato: {nuove} partite nuove, {aggiornate} aggiornate."
                st.rerun()
            except Exception as ex_reg:
                st.error(f"Errore nella registrazione del calendario: {ex_reg}")


def compila_ruoli_campo(cat_sq, giocatori):
    """Ruolo in campo dei giocatori di una squadra: lo compila anche l'allenatore, che non apre la pagina Soci."""
    with st.expander("✏️ Compila i ruoli in campo"):
        if st.checkbox("Mostra solo chi ha il ruolo da completare", key=f"ruoli_solo_{cat_sq}"):
            giocatori = giocatori[[not qualifiche.testo(v) for v in giocatori["ruolo_campo"]]]
            if giocatori.empty:
                st.success("Tutti i ruoli sono compilati.")
                return
        elenco = list(giocatori.itertuples())
        with st.form(f"ruoli_campo_{cat_sq}"):
            scelti = {}
            # Una riga di colonne alla volta: su telefono le colonne si impilano e l'ordine alfabetico resta
            for inizio in range(0, len(elenco), 3):
                for colonna, r in zip(st.columns(3), elenco[inizio:inizio + 3]):
                    attuale = qualifiche.testo(r.ruolo_campo)
                    valori = [""] + qualifiche.RUOLI_CAMPO + ([attuale] if attuale and attuale not in qualifiche.RUOLI_CAMPO else [])
                    scelti[int(r.id)] = (attuale, colonna.selectbox(r.denominazione, valori, index=valori.index(attuale),
                                                                    format_func=lambda v: v or "da completare", key=f"ruolo_campo_{r.id}_{attuale}"))
            if st.form_submit_button("💾 Salva i ruoli", type="primary"):
                cambiati = {aid: nuovo for aid, (prima, nuovo) in scelti.items() if nuovo != prima}
                if not cambiati:
                    st.info("Non hai cambiato nessun ruolo.")
                else:
                    try:
                        with db_write() as w_conn:
                            for aid, nuovo in cambiati.items():
                                w_conn.execute("UPDATE tesserati_calcio SET ruolo_campo = ? WHERE anagrafica_id = ?", [nuovo or None, aid])
                        st.session_state["flash"] = f"Ruoli in campo salvati: {len(cambiati)}."
                        st.rerun()
                    except Exception as ex_ru:
                        st.error(f"Errore nel salvataggio dei ruoli: {ex_ru}")


def modifica_convocazione(riga_ev, nomi_conv, nomi_sq, motivi, cat_sq):
    """Modifica di una convocazione salvata: chi è convocato (si aggiunge e si toglie) e ora, avversario, campo, ritrovo e note.
    Si può aggiungere solo chi può giocare nel giorno della partita; chi è già convocato resta scelto anche se non idoneo (segnato 🛑).
    Per togliere tutti c'è «Elimina»; la data si cambia dal calendario o con una nuova convocazione."""
    ev = int(riga_ev["id"])
    non_idonei = {a for a in nomi_conv if motivi.get(a)}
    scelte = {**{a: n for a, n in nomi_sq.items() if not motivi.get(a)}, **nomi_conv}
    pulito = lambda c: valore_pulito(riga_ev[c]) or ""
    with st.expander("✏️ Modifica convocazione"):
        with st.form(f"sq_modifica_{ev}_{len(nomi_conv)}"):
            chi = st.multiselect("Chi è convocato", sorted(scelte, key=lambda a: scelte[a].casefold()), default=list(nomi_conv),
                                 format_func=lambda a: ("🛑 " if a in non_idonei else "") + scelte[a], placeholder="Scrivi il nome per cercare o scegli i giocatori",
                                 key=f"mc_chi_{ev}_{len(nomi_conv)}")
            c1, c2 = st.columns(2)
            ora = c1.text_input("Ora della partita", value=pulito("ora"), placeholder="15:00", key=f"mc_ora_{ev}")
            avv = c2.text_input("Avversario", value=pulito("avversario"), key=f"mc_avv_{ev}")
            c3, c4, c5 = st.columns(3)
            luogo = c3.text_input("Campo", value=pulito("luogo"), key=f"mc_luogo_{ev}")
            rit_ora = c4.text_input("Ora del ritrovo", value=pulito("ritrovo_ora"), placeholder="13:45", key=f"mc_rit_ora_{ev}")
            rit_luogo = c5.text_input("Luogo del ritrovo", value=pulito("ritrovo_luogo"), key=f"mc_rit_luogo_{ev}")
            note = st.text_area("Note per i convocati", value=pulito("note"), height=70, key=f"mc_note_{ev}")
            if not st.form_submit_button("💾 Salva le modifiche", type="primary"):
                return
            if not chi:
                st.error("Per non avere convocati usa «Elimina questa convocazione».")
                return
            tolti = [a for a in nomi_conv if a not in chi]
            aggiunti = [a for a in chi if a not in nomi_conv]
            distinta = not leggi_df("SELECT 1 FROM distinte_gara WHERE evento_id = ?", [ev]).empty
            try:
                with db_write() as w_conn:
                    w_conn.execute("UPDATE eventi_squadra SET ora = ?, avversario = ?, luogo = ?, ritrovo_ora = ?, ritrovo_luogo = ?, note = ? WHERE id = ?",
                                   [ora.strip() or None, avv.strip() or None, luogo.strip() or None, rit_ora.strip() or None,
                                    rit_luogo.strip() or None, note.strip() or None, ev])
                    for a in tolti:
                        w_conn.execute("DELETE FROM presenze_evento WHERE evento_id = ? AND anagrafica_id = ? AND stato = 'CONVOCATO'", [ev, int(a)])
                    for a in aggiunti:
                        w_conn.execute("INSERT OR REPLACE INTO presenze_evento (evento_id, anagrafica_id, stato) VALUES (?, ?, 'CONVOCATO')", [ev, int(a)])
            except Exception as ex_mod:
                st.error(f"Errore nel salvataggio: {ex_mod}")
                return
            massimo = regole_squadra.max_giocatori(comune.valori_squadre(), cat_sq)
            parti = ["Convocazione aggiornata."]
            if aggiunti:
                parti.append("Aggiunti: " + ", ".join(scelte[a] for a in aggiunti) + ".")
            if tolti:
                parti.append("Tolti: " + ", ".join(scelte[a] for a in tolti) + ".")
            parti.append("Se avevi già mandato il messaggio, rimandalo.")
            if distinta:
                parti.append("La distinta già compilata va corretta a parte.")
            if massimo and len(chi) > massimo:
                parti.append(f"⚠️ Sono più del massimo di {massimo}.")
            st.session_state["flash"] = " ".join(parti)
            st.session_state["sq_conv_sel_id"] = ev
            st.rerun()


def pagina_squadra():
    area_sportiva()
    st.subheader(":material/campaign: Convocazioni e presenze")
    categorie_sq = comune.squadre_attive_lista()  # solo le squadre attive (Impostazioni → Squadre)
    if not categorie_sq:
        st.info("Nessuna squadra attiva: attivala in Impostazioni → Squadre.")
        return
    df_gioc = leggi_df(
        f"""
        SELECT a.id, a.denominazione, a.telefono, a.email, t.categoria, t.ruolo_campo, c.data_scadenza AS scad, c.stato_idoneita AS idoneita
        FROM tesserati_calcio t JOIN anagrafiche a ON a.id = t.anagrafica_id
        LEFT JOIN {squadra.SQL_ULTIMI_CERTIFICATI} c ON c.anagrafica_id = a.id
        WHERE t.stato = 'ATTIVO' AND t.gioca = 1
        ORDER BY a.denominazione
        """)
    usate = [c for c in categorie_sq if c in set(df_gioc["categoria"])] or categorie_sq
    if solo_proprie_squadre():
        usate = [c for c in categorie_sq if c in utente_corrente()["squadre"]]
        if not usate:
            st.info("Non hai ancora squadre assegnate: chiedi all'amministratore di indicarle nella pagina «Utenti e registro».")
            return
    cat_sq = st.selectbox("Squadra", usate, format_func=nome_squadra, key="sq_categoria")
    # Con la squadra c'è anche chi è registrato nello Staff ma gioca (dirigente/atleta, anche se altre volte fa l'allenatore)
    gioc_cat = df_gioc[df_gioc["categoria"].isin([cat_sq, "STAFF"])]
    nomi_sq = {int(r.id): r.denominazione for r in gioc_cat.itertuples()}
    motivi_cert = lambda giorno: {int(r.id): squadra.motivo_certificato(r.scad, r.idoneita, giorno) for r in gioc_cat.itertuples()}
    con_contabilita = utente_corrente()["ruolo"] in ("ADMIN", "SEGRETERIA")  # solo la segreteria registra le ammende come debiti
    schede_squadra = ["⚽ Convocazioni", "✅ Presenze allenamenti", "📝 Tabellino", "📊 Statistiche", "👥 Rosa", "⚖️ Disciplina"]
    scheda_squadra = scheda_attiva(schede_squadra, "squadra_scheda")
    situazioni = situazione_disciplinare(set(nomi_sq), cat_sq)
    if scheda_squadra == schede_squadra[5]:
        scheda_disciplina(con_contabilita)
    if scheda_squadra == schede_squadra[2]:
        scheda_tabellino(cat_sq, nomi_sq)

    if scheda_squadra == schede_squadra[4]:
        motivi_oggi = motivi_cert(datetime.date.today())
        tabella(pd.DataFrame({
            "Giocatore": gioc_cat["denominazione"],
            "Certificato medico": [f"🛑 {motivi_oggi[int(a)].removeprefix('certificato medico').lstrip(': ')}" if motivi_oggi[int(a)]
                                   else f"✅ valido fino al {pd.Timestamp(s).strftime('%d/%m/%Y')}" for a, s in zip(gioc_cat["id"], gioc_cat["scad"])],
            "Ruolo in campo": [qualifiche.testo(v) or "da completare" for v in gioc_cat["ruolo_campo"]],
            "Telefono": gioc_cat["telefono"].fillna(""), "Email": gioc_cat["email"].fillna(""),
            "Disciplina": [situazioni[int(a)][1] if int(a) in situazioni else "" for a in gioc_cat["id"]],
        }), width="stretch", hide_index=True, column_config={"Giocatore": st.column_config.TextColumn(pinned=True)})
        st.caption(f"{len(gioc_cat)} giocatori attivi.")
        if puo_salvare() and nomi_sq:
            compila_ruoli_campo(cat_sq, gioc_cat)

    if scheda_squadra == schede_squadra[0]:
        importa_calendario(cat_sq)
        df_cal = leggi_df(
            "SELECT * FROM eventi_squadra e WHERE e.tipo = 'PARTITA' AND e.categoria = ? AND e.data >= ? "
            "AND NOT EXISTS (SELECT 1 FROM presenze_evento p WHERE p.evento_id = e.id AND p.stato = 'CONVOCATO') ORDER BY e.data, e.id",
            [cat_sq, str(datetime.date.today())])
        cal_righe = {int(r.id): r for r in df_cal.itertuples()}
        cal_id = st.selectbox(
            "Partita da convocare", [0] + list(cal_righe), index=1 if cal_righe else 0, key=f"sq_cal_sel_{cat_sq}",  # proposta la più vicina
            format_func=lambda i: "— Partita fuori dal calendario (inserisco i dati a mano) —" if not i else (  # 0 = fuori calendario
                f"{pd.Timestamp(cal_righe[i].data).strftime('%d/%m/%Y')}" + (f" ore {cal_righe[i].ora}" if cal_righe[i].ora else "")
                + (f" · {cal_righe[i].squadra_casa} - {cal_righe[i].squadra_ospite}" if valore_pulito(cal_righe[i].squadra_casa)
                   else (f" · contro {cal_righe[i].avversario}" if cal_righe[i].avversario else ""))),
            help="Le partite del calendario importato che non hanno ancora i convocati: data, ora, avversario e campo arrivano già compilati.")
        cal = cal_righe.get(cal_id)
        cal_id = cal_id if cal else None
        st.markdown("**➕ Nuova convocazione**")
        # La data sta fuori dal modulo: cambiandola si aggiorna subito chi si può convocare
        data_cv = st.columns(3)[0].date_input("Data della partita", value=datetime.date.fromisoformat(str(cal.data)) if cal else datetime.date.today(),
                                              format="DD/MM/YYYY", key=f"sq_data_cv_{cat_sq}_{cal_id}")
        if cal and str(data_cv) != str(cal.data):
            st.warning(f"Stai spostando la partita del calendario dal {pd.Timestamp(cal.data).strftime('%d/%m/%Y')} al {data_cv:%d/%m/%Y}. "
                       "Se è un'altra partita (es. un'amichevole), in «Partita da convocare» scegli «fuori dal calendario».")
        motivi_gara = motivi_cert(data_cv)
        convocabili = [a for a in nomi_sq if not motivi_gara[a]]
        # Fuori dal calendario in una data che ha già i convocati: non si somma nulla, si sostituisce solo su richiesta
        df_gia = None if cal else leggi_df(
            "SELECT e.id, e.avversario FROM eventi_squadra e WHERE e.tipo = 'PARTITA' AND e.categoria = ? AND e.data = ? "
            "AND EXISTS (SELECT 1 FROM presenze_evento p WHERE p.evento_id = e.id AND p.stato = 'CONVOCATO') ORDER BY e.id LIMIT 1",
            [cat_sq, str(data_cv)])
        gia = None if df_gia is None or df_gia.empty else df_gia.iloc[0]
        # Il modulo si svuota solo dopo un salvataggio riuscito (cambia nome): se il salvataggio è rifiutato, quanto scritto resta
        n_salvate = st.session_state.get("sq_conv_salvate", 0)
        with st.form(f"nuova_convocazione_{cat_sq}_{cal_id}_{n_salvate}"):
            k2, k3 = st.columns(2)
            ora_cv = k2.text_input("Ora della partita", value=valore_pulito(cal.ora) or "" if cal else "", placeholder="15:00")
            avv_cv = k3.text_input("Avversario", value=valore_pulito(cal.avversario) or "" if cal else "")
            k4, k5, k6 = st.columns(3)
            luogo_cv = k4.text_input("Campo", value=valore_pulito(cal.luogo) or "" if cal else "")
            rit_ora_cv = k5.text_input("Ora del ritrovo", placeholder="13:45")
            rit_luogo_cv = k6.text_input("Luogo del ritrovo")
            situazioni_gara = situazione_disciplinare(set(nomi_sq), cat_sq, data_cv)  # alla data della partita
            conv_cv = st.multiselect("Convocati", convocabili, format_func=lambda a: nomi_sq[a] + segno_disciplina(situazioni_gara.get(a)),
                                     placeholder="Scrivi il nome per cercare o scegli i giocatori")
            max_conv = regole_squadra.max_giocatori(comune.valori_squadre(), cat_sq)
            st.caption(f"Massimo {max_conv} giocatori per questa squadra (si cambia in Impostazioni → Squadre): se lo superi il programma avvisa, ma salva lo stesso."
                       if max_conv else "Nessun limite di giocatori impostato per questa squadra.")
            if len(convocabili) < len(nomi_sq):
                st.error("🛑 **Non convocabili**: senza un certificato medico valido il giorno della partita\n\n"
                         + "\n".join(f"- 🛑 {nomi_sq[a]}: {m}" for a, m in motivi_gara.items() if m))
            note_cv = st.text_area("Note per i convocati (facoltative)", height=70, placeholder="es. portare la tuta di rappresentanza")
            sostituisci = False
            if gia is not None:
                contro_gia = f" contro {valore_pulito(gia['avversario'])}" if valore_pulito(gia["avversario"]) else ""
                st.warning(f"In questa data c'è già una convocazione{contro_gia}. Per cambiarla scegli qui sopra **tutti** i giocatori "
                           "e spunta «Sostituisci»: i campi che lasci vuoti restano com'erano.")
                sostituisci = st.checkbox("Sostituisci la convocazione già salvata")
            if st.form_submit_button("💾 Salva la convocazione", type="primary"):
                if not conv_cv:
                    st.error("Scegli almeno un convocato.")
                elif gia is not None and not sostituisci:
                    st.error("Non ho salvato: in questa data c'è già una convocazione. Spunta «Sostituisci la convocazione già salvata» oppure cambia data.")
                else:
                    try:
                        with db_write() as w_conn:
                            if cal:
                                ev = int(cal.id)
                                w_conn.execute("UPDATE eventi_squadra SET data = ?, ora = ?, avversario = ?, luogo = ?, ritrovo_ora = ?, ritrovo_luogo = ?, note = ? WHERE id = ?",
                                               [str(data_cv), ora_cv.strip() or None, avv_cv.strip() or None, luogo_cv.strip() or None,
                                                rit_ora_cv.strip() or None, rit_luogo_cv.strip() or None, note_cv.strip() or None, ev])
                            elif gia is not None or w_conn.execute("SELECT 1 FROM eventi_squadra WHERE tipo = 'PARTITA' AND categoria = ? AND data = ?",
                                                                   [cat_sq, str(data_cv)]).fetchone():
                                # la partita esiste già (in calendario, creata dalla distinta o da sostituire): la convocazione va su quella
                                ev = int(gia["id"]) if gia is not None else int(w_conn.execute(
                                    "SELECT id FROM eventi_squadra WHERE tipo = 'PARTITA' AND categoria = ? AND data = ? ORDER BY id LIMIT 1",
                                    [cat_sq, str(data_cv)]).fetchone()[0])
                                if gia is not None:
                                    w_conn.execute("DELETE FROM presenze_evento WHERE evento_id = ? AND stato = 'CONVOCATO'", [ev])
                                w_conn.execute("UPDATE eventi_squadra SET ora = COALESCE(?, ora), avversario = COALESCE(?, avversario), luogo = COALESCE(?, luogo), "
                                               "ritrovo_ora = COALESCE(?, ritrovo_ora), ritrovo_luogo = COALESCE(?, ritrovo_luogo), note = COALESCE(?, note) WHERE id = ?",
                                               [ora_cv.strip() or None, avv_cv.strip() or None, luogo_cv.strip() or None,
                                                rit_ora_cv.strip() or None, rit_luogo_cv.strip() or None, note_cv.strip() or None, ev])
                            else:
                                ev = w_conn.execute(
                                    "INSERT INTO eventi_squadra (tipo, data, ora, categoria, avversario, luogo, ritrovo_ora, ritrovo_luogo, note) "
                                    "VALUES ('PARTITA', ?, ?, ?, ?, ?, ?, ?, ?)",
                                    [str(data_cv), ora_cv.strip() or None, cat_sq, avv_cv.strip() or None, luogo_cv.strip() or None,
                                     rit_ora_cv.strip() or None, rit_luogo_cv.strip() or None, note_cv.strip() or None]).lastrowid
                            for aid in conv_cv:
                                w_conn.execute("INSERT OR REPLACE INTO presenze_evento (evento_id, anagrafica_id, stato) VALUES (?, ?, 'CONVOCATO')", [ev, int(aid)])
                        st.session_state["flash"] = (f"Convocazione {'sostituita' if gia is not None else 'salvata'}: {len(conv_cv)} giocatori."
                                                     + (f" ⚠️ Sono più del massimo di {max_conv}." if max_conv and len(conv_cv) > max_conv else ""))
                        st.session_state["sq_conv_salvate"] = n_salvate + 1
                        st.session_state["sq_conv_sel_id"] = ev
                        st.rerun()
                    except Exception as ex_cv:
                        st.error(f"Errore nel salvataggio della convocazione: {ex_cv}")

        df_ev = leggi_df(
            "SELECT * FROM eventi_squadra e WHERE e.tipo = 'PARTITA' AND e.categoria = ? "
            "AND EXISTS (SELECT 1 FROM presenze_evento p WHERE p.evento_id = e.id AND p.stato = 'CONVOCATO') ORDER BY e.data DESC, e.id DESC", [cat_sq])
        if df_ev.empty:
            st.info("Nessuna convocazione salvata per questa squadra.")
        else:
            st.markdown("**📋 Convocazioni salvate**")
            etich_ev = {f"{pd.to_datetime(r.data).strftime('%d/%m/%Y')}" + (f" contro {r.avversario}" if r.avversario else ""): int(r.id)
                        for r in df_ev.itertuples()}
            ids_ev = list(etich_ev.values())
            scelta_id = st.session_state.get("sq_conv_sel_id")
            ev_sel = etich_ev[st.selectbox("Convocazione", list(etich_ev), key="sq_conv_sel",
                                           index=ids_ev.index(scelta_id) if scelta_id in ids_ev else 0)]
            riga_ev = df_ev[df_ev["id"] == ev_sel].iloc[0]
            df_conv = leggi_df("SELECT p.anagrafica_id, a.denominazione FROM presenze_evento p JOIN anagrafiche a ON a.id = p.anagrafica_id "
                               "WHERE p.evento_id = ? AND p.stato = 'CONVOCATO' ORDER BY a.denominazione", [ev_sel])
            conv_nomi = df_conv["denominazione"].tolist()
            comune.mostra_limite(len(conv_nomi), regole_squadra.max_giocatori(comune.valori_squadre(), cat_sq), "Convocati")
            testo_cv = squadra.testo_convocazione({k: (None if pd.isna(v) else v) for k, v in riga_ev.items()}, conv_nomi, comune.NOME_SOCIETA,
                                                 leggi_impostazione("testo_convocazione", ""))
            motivi_salvata = motivi_cert(riga_ev["data"])
            fuori_regola = [a for a in leggi_df("SELECT anagrafica_id FROM presenze_evento WHERE evento_id = ? AND stato = 'CONVOCATO'",
                                                [ev_sel])["anagrafica_id"] if motivi_salvata.get(int(a))]
            if fuori_regola and str(riga_ev["data"]) >= str(datetime.date.today()):  # per le partite passate conta quanto accaduto
                st.error("🛑 **In questa convocazione ci sono giocatori che non possono giocare**\n\n"
                         + "\n".join(f"- 🛑 {nomi_sq[int(a)]}: {motivi_salvata[int(a)]}" for a in fuori_regola))
            st.code(testo_cv, language=None, wrap_lines=True)
            dove_si_cambia()
            b1, b2 = st.columns([1, 1])
            b1.link_button("💬 Condividi su WhatsApp", "https://wa.me/?text=" + urllib.parse.quote(testo_cv),
                           help="Si apre WhatsApp: scegli il gruppo della squadra.")
            dal_calendario = valore_pulito(riga_ev["numero_gara"]) is not None
            # Partita già giocata e con la distinta: l'elenco dei convocati è storia, un tocco sbagliato non deve cancellarlo
            conferma = False
            if str(riga_ev["data"]) < str(datetime.date.today()) and not leggi_df(
                    "SELECT 1 FROM distinte_gara WHERE evento_id = ?", [ev_sel]).empty:
                b2.caption("Partita già giocata con la distinta: la convocazione non si può eliminare.")
            else:
                with b2.popover("🗑️ Elimina questa convocazione"):
                    st.markdown("Si cancella l'elenco dei convocati; la partita resta nel calendario." if dal_calendario
                                else "Si cancellano la partita, i convocati e l'eventuale tabellino. Non si può recuperare.")
                    conferma = st.button("Sì, elimina la convocazione", key=f"sq_del_{ev_sel}", type="primary")
            if conferma:
                with db_write() as w_conn:
                    if dal_calendario:  # la partita resta nel calendario: si toglie solo l'elenco dei convocati
                        w_conn.execute("DELETE FROM presenze_evento WHERE evento_id = ?", [ev_sel])
                    else:
                        w_conn.execute("DELETE FROM presenze_evento WHERE evento_id = ?", [ev_sel])
                        w_conn.execute("DELETE FROM tabellino_giocatori WHERE evento_id = ?", [ev_sel])
                        w_conn.execute("DELETE FROM eventi_squadra WHERE id = ?", [ev_sel])
                st.session_state["flash"] = "Convocazione eliminata." + (" La partita resta nel calendario." if dal_calendario else "")
                st.session_state.pop("sq_conv_sel_id", None)
                st.rerun()
            modifica_convocazione(riga_ev, {int(r.anagrafica_id): r.denominazione for r in df_conv.itertuples()}, nomi_sq,
                                  motivi_salvata if str(riga_ev["data"]) >= str(datetime.date.today()) else {}, cat_sq)

    if scheda_squadra == schede_squadra[1]:
        p1, p2 = st.columns(2)
        data_all = p1.date_input("Data dell'allenamento", format="DD/MM/YYYY", key="sq_data_all")
        ora_all = p2.text_input("Ora (facoltativa)", key="sq_ora_all", placeholder="19:00")
        esistente = leggi_df("SELECT id FROM eventi_squadra WHERE tipo = 'ALLENAMENTO' AND categoria = ? AND data = ? ORDER BY id LIMIT 1",
                             [cat_sq, str(data_all)])
        id_all = int(esistente["id"].iloc[0]) if not esistente.empty else None
        stati_prec = {}
        if id_all:
            stati_prec = {int(r.anagrafica_id): r.stato for r in leggi_df(
                "SELECT anagrafica_id, stato FROM presenze_evento WHERE evento_id = ?", [id_all]).itertuples()}
            st.info("Allenamento già registrato per questa data: puoi correggere le presenze e salvare di nuovo.")
        with st.form(f"presenze_{cat_sq}_{data_all}"):
            st.caption("Tutti risultano presenti tranne quelli che indichi qui sotto.")
            assenti = st.multiselect("Assenti", list(nomi_sq), format_func=lambda a: nomi_sq[a],
                                     default=[a for a, s in stati_prec.items() if s == "ASSENTE" and a in nomi_sq], placeholder="Nessuno")
            giustificati = st.multiselect("Assenti giustificati", list(nomi_sq), format_func=lambda a: nomi_sq[a],
                                          default=[a for a, s in stati_prec.items() if s == "GIUSTIFICATO" and a in nomi_sq], placeholder="Nessuno")
            if st.form_submit_button("💾 Salva le presenze", type="primary"):
                doppi = set(assenti) & set(giustificati)
                if doppi:
                    st.error("Una persona non può essere sia assente sia assente giustificata: " + ", ".join(nomi_sq[a] for a in doppi))
                elif not nomi_sq:
                    st.error("Nessun giocatore attivo in questa squadra.")
                else:
                    try:
                        with db_write() as w_conn:
                            ev_all = id_all or w_conn.execute(
                                "INSERT INTO eventi_squadra (tipo, data, ora, categoria) VALUES ('ALLENAMENTO', ?, ?, ?)",
                                [str(data_all), ora_all.strip() or None, cat_sq]).lastrowid
                            for aid in nomi_sq:  # si riscrive solo chi è in elenco: chi è uscito dalla squadra conserva le sue presenze
                                stato = "ASSENTE" if aid in assenti else ("GIUSTIFICATO" if aid in giustificati else "PRESENTE")
                                w_conn.execute("INSERT INTO presenze_evento (evento_id, anagrafica_id, stato) VALUES (?, ?, ?) "
                                               "ON CONFLICT(evento_id, anagrafica_id) DO UPDATE SET stato = excluded.stato", [ev_all, int(aid), stato])
                        st.session_state["flash"] = f"Presenze salvate: {len(nomi_sq) - len(assenti) - len(giustificati)} presenti su {len(nomi_sq)}."
                        st.rerun()
                    except Exception as ex_pr:
                        st.error(f"Errore nel salvataggio delle presenze: {ex_pr}")

    if scheda_squadra == schede_squadra[3]:
        ini_sq, fin_sq, etich_sq = stagione_sportiva()
        df_pr = leggi_df(
            "SELECT p.anagrafica_id, a.denominazione AS nome, e.tipo, p.stato FROM presenze_evento p "
            "JOIN eventi_squadra e ON e.id = p.evento_id JOIN anagrafiche a ON a.id = p.anagrafica_id "
            "WHERE e.categoria = ? AND e.data BETWEEN ? AND ?", [cat_sq, str(ini_sq), str(fin_sq)])
        n_all_sq = leggi_df("SELECT COUNT(*) AS n FROM eventi_squadra WHERE tipo = 'ALLENAMENTO' AND categoria = ? AND data BETWEEN ? AND ?",
                            [cat_sq, str(ini_sq), str(fin_sq)])["n"].iloc[0]
        df_dist = leggi_df(
            "SELECT r.anagrafica_id, COUNT(*) AS n FROM distinte_gara_righe r JOIN distinte_gara d ON d.id = r.distinta_id "
            "WHERE r.sezione = 'GIOCATORE' AND r.anagrafica_id IS NOT NULL AND d.data_gara BETWEEN ? AND ? GROUP BY r.anagrafica_id", [str(ini_sq), str(fin_sq)])
        df_tabs = leggi_df(
            "SELECT t.* FROM tabellino_giocatori t JOIN eventi_squadra e ON e.id = t.evento_id WHERE e.categoria = ? AND e.data BETWEEN ? AND ?",
            [cat_sq, str(ini_sq), str(fin_sq)])
        df_disc = leggi_df(
            "SELECT p.anagrafica_id, p.tipo FROM provvedimenti_disciplinari p JOIN comunicati_disciplina c ON c.id = p.comunicato_id "
            "WHERE p.anagrafica_id IS NOT NULL AND c.data BETWEEN ? AND ?", [str(ini_sq), str(fin_sq)])
        st.caption(f"Stagione sportiva {etich_sq} (1/7-30/6): {int(n_all_sq)} allenamenti registrati. Reti, assist, minuti e cartellini vengono dal tabellino "
                   "delle partite; le squalifiche dai comunicati importati.")
        tabella(disciplina.statistiche(nomi_sq, df_pr, df_dist, df_tabs, df_disc), width="stretch", hide_index=True)
