"""Pagina «Backup ed esportazioni»."""
from modules.pagine import comune
from modules.pagine.comune import tabella
import datetime
import time
import pandas as pd
import streamlit as st
from modules import backup, esercizio, utenti
from modules.db import _turso_credentials, get_connection, usa_turso
from modules.pagine.comune import (utente_corrente, etichetta_utente, pagina_corrente, scrivi_accesso, db_write, get_ro_conn,
    _connessione_letture, sincronizza_letture, leggi_df, leggi_impostazione, salva_impostazioni, mese_inizio_esercizio, esercizio_corrente,
    GIORNI_PROMEMORIA_BACKUP)

def registra_backup():
    """Al download della copia completa si salva la data, da cui parte il promemoria settimanale."""
    try:
        with db_write() as w_conn:
            salva_impostazioni(w_conn, {"ultimo_backup": datetime.date.today().isoformat()})
    except Exception:
        pass  # il download non deve fallire se la data non si salva

def pagina_backup():
    st.subheader(":material/save: Backup ed esportazioni in Excel")
    with st.expander("⏱️ Diagnostica velocità del database"):
        st.caption("Misura quanto impiega una lettura ad andare e tornare dal database. Sotto i 30 ms l'app è rapida; "
                   "oltre i 100 ms ogni pagina aperta per la prima volta richiede circa un secondo.")
        if st.button("Misura adesso", key="diag_misura"):
            def media_ms(conn):
                tempi = []
                for _ in range(5):
                    t0 = time.perf_counter()
                    conn.execute("SELECT 1").fetchall()
                    tempi.append((time.perf_counter() - t0) * 1000)
                return sum(tempi[1:]) / 4
            risorsa = _connessione_letture(comune.VERSIONE_SCHEMA_DB)
            with risorsa["lock"]:
                ms_letture = media_ms(risorsa["conn"])
            conn_diretta = get_ro_conn()
            try:
                ms_diretto = media_ms(conn_diretta)
            finally:
                conn_diretta.close()
            url_db = str(_turso_credentials()[0] or "")  # solo l'indirizzo, il token non viene mostrato
            regione = url_db.split(".", 1)[1].split(".turso")[0] if usa_turso() and "." in url_db else "database locale"
            d1, d2, d3 = st.columns(3)
            d1.metric("Lettura dati nell'app", f"{ms_letture:.1f} ms", "copia locale" if risorsa["replica"] else "diretta su Turso", delta_color="off")
            d2.metric("Viaggio fino al database", f"{ms_diretto:.0f} ms", "per salvataggi e controlli", delta_color="off")
            d3.metric("Regione del database", regione)
    st.caption("I file si preparano al momento leggendo i dati aggiornati dal database. Conservali in un posto sicuro "
               "(per esempio Google Drive): contengono dati personali di soci e tesserati.")
    oggi_txt = datetime.date.today().strftime("%Y-%m-%d")
    MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    st.markdown("#### 🗄️ Copia di sicurezza completa")
    st.write("Un foglio per ogni tabella del database, con tutte le righe e le colonne. "
             "Il modello Word delle distinte non è incluso: si scarica dalla pagina «Distinte di gara».")
    if st.button("Prepara la copia completa", key="bk_completo"):
        try:
            with st.spinner("Lettura di tutte le tabelle…"):
                conn_bk = get_ro_conn()
                try:
                    st.session_state["bk_completo_file"] = backup.backup_completo(conn_bk, comune.VERSIONE_SCHEMA_DB)
                finally:
                    conn_bk.close()
        except Exception as ex_bk:
            st.error(f"Errore nella preparazione della copia: {ex_bk}")
    if "bk_completo_file" in st.session_state:
        file_bk, conteggi_bk = st.session_state["bk_completo_file"]
        st.download_button("📥 Scarica la copia completa (.xlsx)", file_bk, file_name=f"backup_gestionale_{oggi_txt}.xlsx", mime=MIME_XLSX,
                           on_click=registra_backup)
        st.caption(f"{len(conteggi_bk)} tabelle, {sum(c['Righe'] for c in conteggi_bk)} righe in tutto.")
    ultimo_bk = leggi_impostazione("ultimo_backup")
    st.caption(f"Ultima copia completa scaricata: {'/'.join(reversed(ultimo_bk.split('-'))) if ultimo_bk else 'mai'}. "
               f"L'app ricorda di farne una ogni {GIORNI_PROMEMORIA_BACKUP} giorni.")

    st.markdown("---")
    st.markdown("#### 📊 Esportazione dell'esercizio per il commercialista")
    st.write("Prima nota, totali per conto, ricevute, fatture e incassi degli sponsor, spese, compensi e rimborsi "
             "dell'esercizio scelto, con nomi e importi già leggibili.")
    mese_ini_bk = mese_inizio_esercizio()
    date_bk = leggi_df("SELECT DISTINCT data_registrazione FROM movimenti_prima_nota WHERE data_registrazione IS NOT NULL")
    periodi_bk = {esercizio_corrente()[2]: esercizio_corrente()[:2]}
    for d in pd.to_datetime(date_bk["data_registrazione"], errors="coerce").dropna():
        ini_b, fin_b, etich_b = esercizio.periodo_esercizio(d.date(), mese_ini_bk)
        periodi_bk.setdefault(etich_b, (ini_b, fin_b))
    es_bk = st.selectbox("Esercizio da esportare", sorted(periodi_bk, reverse=True), key="bk_esercizio")
    ini_bk, fin_bk = periodi_bk[es_bk]
    if st.button("Prepara l'esportazione dell'esercizio", key="bk_esercizio_btn"):
        try:
            with st.spinner("Preparazione dei fogli…"):
                conn_bk = get_ro_conn()
                try:
                    st.session_state["bk_esercizio_file"] = (es_bk, backup.esportazione_esercizio(conn_bk, ini_bk, fin_bk, es_bk))
                finally:
                    conn_bk.close()
        except Exception as ex_bk:
            st.error(f"Errore nella preparazione dell'esportazione: {ex_bk}")
    if st.session_state.get("bk_esercizio_file", (None,))[0] == es_bk:
        file_es, conteggi_es = st.session_state["bk_esercizio_file"][1]
        st.download_button(f"📥 Scarica l'esercizio {es_bk} (.xlsx)", file_es,
                           file_name=f"esercizio_{es_bk.replace('/', '-')}_{oggi_txt}.xlsx", mime=MIME_XLSX)
        tabella(pd.DataFrame(conteggi_es), hide_index=True)

    if utente_corrente()["ruolo"] != "ADMIN":
        return
    st.markdown("---")
    st.markdown("#### ♻️ Ripristino da una copia completa")
    st.warning("Il ripristino **sostituisce tutti i dati** dell'app con quelli della copia (il modello Word delle distinte resta com'è). "
               "Usalo solo per recuperare dati persi o rovinati. Prima di procedere l'app prepara una copia dei dati attuali da scaricare.")
    file_rip = st.file_uploader("Copia completa da ripristinare (file .xlsx scaricato da questa pagina)", type=["xlsx"], key="rip_file")
    if file_rip is not None:
        try:
            versione_rip, tabelle_rip = backup.leggi_copia(file_rip.getvalue())
        except ValueError as ex_rip:
            st.error(str(ex_rip))
            versione_rip, tabelle_rip = None, {}
        if versione_rip is not None and versione_rip > comune.VERSIONE_SCHEMA_DB:
            st.error(f"La copia viene da una versione più nuova dell'app (schema {versione_rip}, questa è {comune.VERSIONE_SCHEMA_DB}): aggiorna prima l'app.")
        elif tabelle_rip:
            conn_rip = get_ro_conn()
            try:
                attuali_rip = {t: conn_rip.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in backup.elenco_tabelle(conn_rip)}
            finally:
                conn_rip.close()
            confronto_rip = pd.DataFrame([{"Tabella": t, "Righe nella copia": len(tabelle_rip[t][1]) if t in tabelle_rip else "—",
                                            "Righe attuali": n} for t, n in sorted(attuali_rip.items())])
            tabella(confronto_rip, width="stretch", hide_index=True)
            if versione_rip < comune.VERSIONE_SCHEMA_DB:
                st.caption(f"La copia è di una versione precedente (schema {versione_rip}): le colonne aggiunte dopo resteranno vuote.")
            conferma_rip = st.text_input("Per confermare scrivi RIPRISTINA", key="rip_conferma")
            if st.button("♻️ Ripristina i dati dalla copia", type="primary", disabled=conferma_rip.strip().upper() != "RIPRISTINA", key="rip_esegui"):
                conn_rip = get_connection()
                try:
                    with st.spinner("Copia dei dati attuali e ripristino…"):
                        st.session_state["rip_copia_prima"] = backup.backup_completo(conn_rip, comune.VERSIONE_SCHEMA_DB)[0]
                        script_rip, attese_rip = backup.script_ripristino(conn_rip, tabelle_rip)
                        try:
                            conn_rip.executescript(script_rip)
                        except Exception:
                            try:
                                conn_rip.rollback()
                            except Exception:
                                pass
                            raise
                        # Turso non sempre segnala l'errore di uno script: si controlla che ogni tabella abbia le righe attese
                        diverse = [t for t, n in attese_rip.items() if conn_rip.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] != n]
                    if diverse:
                        esito_rip = "ripristino da copia NON riuscito (tabelle non coerenti: " + ", ".join(diverse) + ")"
                        st.error("Il ripristino non è andato a buon fine (tabelle non coerenti: " + ", ".join(diverse) + "). "
                                 "Se i dati risultano cambiati, ripristina la copia dei dati di prima qui sotto.")
                    else:
                        esito_rip = f"ripristino da copia «{file_rip.name}»: {sum(attese_rip.values())} righe"
                        st.success(f"Ripristino completato: {sum(attese_rip.values())} righe in {len(attese_rip)} tabelle.")
                except Exception as ex_rip:
                    esito_rip = f"ripristino da copia non eseguito ({ex_rip})"
                    st.error(f"Ripristino non eseguito, i dati non sono stati modificati. Dettaglio: {ex_rip}")
                finally:
                    conn_rip.close()
                    sincronizza_letture()
                    st.cache_data.clear()
                scrivi_accesso(lambda c: utenti.annota(c, etichetta_utente(utente_corrente()), pagina_corrente(), esito_rip))
    if st.session_state.get("rip_copia_prima"):
        st.download_button("📥 Scarica la copia dei dati com'erano prima del ripristino", st.session_state["rip_copia_prima"],
                           file_name=f"backup_prima_del_ripristino_{oggi_txt}.xlsx", mime=MIME_XLSX, key="rip_copia_btn")
