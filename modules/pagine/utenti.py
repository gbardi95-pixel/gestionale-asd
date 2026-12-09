"""Pagina «Utenti e registro»."""
from modules.pagine import comune
from modules.pagine.comune import tabella
import datetime
import pandas as pd
import streamlit as st
from modules import utenti
from modules.pagine.comune import (utente_corrente, CATEGORIE_LISTA, nome_squadra, db_write, get_ro_conn, scheda_attiva)

def registro_attivita():
    st.caption("Chi ha salvato, modificato o eliminato cosa, e gli accessi. Le righe non si possono modificare dall'app.")
    r1, r2, r3 = st.columns(3)
    dal = r1.date_input("Dal", value=datetime.date.today() - datetime.timedelta(days=30), format="DD/MM/YYYY", key="reg_dal")
    al = r2.date_input("Al", value=datetime.date.today(), format="DD/MM/YYYY", key="reg_al")
    conn_reg = get_ro_conn()
    try:
        df_reg = pd.read_sql_query("SELECT quando, utente, pagina, azione FROM registro_attivita WHERE quando >= ? AND quando < ? ORDER BY id DESC LIMIT 2000",
                                   conn_reg, params=[str(dal), str(al + datetime.timedelta(days=1))])
    finally:
        conn_reg.close()
    chi = r3.selectbox("Utente", ["Tutti"] + sorted(df_reg["utente"].unique()), key="reg_chi")
    if chi != "Tutti":
        df_reg = df_reg[df_reg["utente"] == chi]
    df_reg["quando"] = pd.to_datetime(df_reg["quando"], errors="coerce")
    tabella(df_reg.rename(columns={"quando": "Quando", "utente": "Utente", "pagina": "Pagina", "azione": "Cosa"}),
                 width="stretch", hide_index=True)
    st.caption(f"{len(df_reg)} righe (al massimo le ultime 2000 del periodo).")


def pagina_utenti():
    if not comune.ACCESSI_PERSONALI:
        st.subheader(":material/receipt_long: Registro attività")
        st.info("Con la password unica il registro annota cosa è stato fatto e quando, ma non da chi: "
                "il nome compare quando si attivano gli accessi personali.")
        registro_attivita()
        return
    st.subheader(":material/lock: Utenti e registro attività")
    schede_utenti = ["👥 Utenti", "📜 Registro attività"]
    scheda_utenti = scheda_attiva(schede_utenti, "utenti_scheda")
    io_stesso = utente_corrente().get("id")
    squadre_possibili = [c for c in CATEGORIE_LISTA if c != "STAFF"]

    if scheda_utenti == schede_utenti[0]:
        if "ut_password_nuova" in st.session_state:
            nome_pw, pw = st.session_state.pop("ut_password_nuova")
            st.success(f"Password provvisoria di **{nome_pw}** (si vede solo adesso: comunicala a voce o in un messaggio privato). "
                       "Al primo accesso l'app chiederà di sceglierne una personale.")
            st.code(pw, language=None)
        conn_ut = get_ro_conn()  # sempre aggiornata: ultimo accesso e blocchi cambiano a ogni tentativo di accesso
        try:
            df_ut = pd.read_sql_query("SELECT id, nome_utente, nome, ruolo, squadre, attivo, ultimo_accesso, bloccato_fino, revisore FROM utenti "
                                      "ORDER BY attivo DESC, nome", conn_ut)
        finally:
            conn_ut.close()
        df_ut["ruolo"] = [utenti.ruolo_letto(r, v) for r, v in zip(df_ut["ruolo"], df_ut["revisore"])]
        if df_ut.empty:
            st.info("Nessun utente ancora: crea il primo qui sotto (per te stesso, come amministratore).")
        else:
            vista_ut = pd.DataFrame({
                "Nome": df_ut["nome"], "Nome utente": df_ut["nome_utente"],
                "Ruolo": df_ut["ruolo"].map(utenti.RUOLI),
                "Squadre": [", ".join(nome_squadra(s) for s in utenti.squadre_da_testo(v)) for v in df_ut["squadre"]],
                "Attivo": df_ut["attivo"].map({1: "Sì", 0: "No"}),
                "Ultimo accesso": pd.to_datetime(df_ut["ultimo_accesso"], errors="coerce").dt.strftime("%d/%m/%Y %H:%M").fillna("mai"),
            })
            tabella(vista_ut, width="stretch", hide_index=True)

        with st.form("nuovo_utente", clear_on_submit=True):
            st.markdown("**➕ Nuovo utente**")
            n1, n2 = st.columns(2)
            nome_nu = n1.text_input("Nome e cognome")
            utente_nu = n2.text_input("Nome utente per entrare", placeholder="es. mario.rossi",
                                      help="Solo lettere minuscole, numeri, punto, trattino; da 3 a 30 caratteri.")
            n3, n4 = st.columns(2)
            ruolo_nu = n3.selectbox("Ruolo", list(utenti.RUOLI), format_func=utenti.RUOLI.get)
            squadre_nu = n4.multiselect("Squadre (solo per allenatori e dirigenti di squadra)", squadre_possibili, format_func=nome_squadra)
            if st.form_submit_button("Crea l'utente", type="primary"):
                utente_nu = utente_nu.strip().lower()
                if not nome_nu.strip():
                    st.error("Scrivi nome e cognome.")
                elif not utenti.nome_utente_valido(utente_nu):
                    st.error("Nome utente non valido: solo lettere minuscole, numeri, punto, trattino (da 3 a 30 caratteri).")
                elif utente_nu in set(df_ut["nome_utente"]):
                    st.error("Questo nome utente esiste già.")
                elif ruolo_nu == "ALLENATORE" and not squadre_nu:
                    st.error("Scegli almeno una squadra per l'allenatore.")
                else:
                    pw_nu = utenti.password_provvisoria()
                    try:
                        with db_write() as w_conn:
                            w_conn.execute("INSERT INTO utenti (nome_utente, nome, ruolo, revisore, squadre, password_hash) VALUES (?, ?, ?, ?, ?, ?)",
                                           [utente_nu, nome_nu.strip(), *utenti.ruolo_da_salvare(ruolo_nu), ",".join(squadre_nu) if ruolo_nu == "ALLENATORE" else None,
                                            utenti.cifra_password(pw_nu)])
                        st.session_state["ut_password_nuova"] = (nome_nu.strip(), pw_nu)
                        st.rerun()
                    except Exception as ex_nu:
                        st.error(f"Utente non creato: {ex_nu}")

        if not df_ut.empty:
            st.markdown("**✏️ Modifica un utente**")
            elenco_ut = {int(r.id): f"{r.nome} ({r.nome_utente})" + ("" if r.attivo else " — disattivato") for r in df_ut.itertuples()}
            uid = st.selectbox("Utente", list(elenco_ut), format_func=elenco_ut.get, key="ut_sel")
            riga = df_ut[df_ut["id"] == uid].iloc[0]
            with st.form(f"modifica_utente_{uid}"):
                m1, m2 = st.columns(2)
                ruolo_mod = m1.selectbox("Ruolo", list(utenti.RUOLI), index=list(utenti.RUOLI).index(riga["ruolo"]), format_func=utenti.RUOLI.get)
                squadre_mod = m2.multiselect("Squadre (solo per allenatori e dirigenti di squadra)", squadre_possibili, format_func=nome_squadra,
                                             default=[s for s in utenti.squadre_da_testo(riga["squadre"]) if s in squadre_possibili])
                attivo_mod = st.checkbox("Attivo (può entrare)", value=bool(riga["attivo"]),
                                         help="Chi lascia la società va disattivato, non cancellato: il registro attività resta leggibile.")
                if pd.notna(riga["bloccato_fino"]):
                    st.caption(f"Accesso bloccato per troppi tentativi fino a {str(riga['bloccato_fino'])[11:16]}: salvando si sblocca.")
                if st.form_submit_button("💾 Salva le modifiche"):
                    if uid == io_stesso and (ruolo_mod != "ADMIN" or not attivo_mod):
                        st.error("Non puoi togliere a te stesso il ruolo di amministratore o disattivarti.")
                    elif ruolo_mod == "ALLENATORE" and not squadre_mod:
                        st.error("Scegli almeno una squadra per l'allenatore.")
                    else:
                        with db_write() as w_conn:
                            w_conn.execute("UPDATE utenti SET ruolo = ?, revisore = ?, squadre = ?, attivo = ?, tentativi_falliti = 0, bloccato_fino = NULL WHERE id = ?",
                                           [*utenti.ruolo_da_salvare(ruolo_mod), ",".join(squadre_mod) if ruolo_mod == "ALLENATORE" else None, int(attivo_mod), uid])
                        st.session_state["flash"] = f"Utente {riga['nome']} aggiornato."
                        st.rerun()
            if st.button("🔑 Genera una nuova password provvisoria", key="ut_reset",
                         help="Per chi ha dimenticato la password: al prossimo accesso dovrà sceglierne una nuova."):
                pw_reset = utenti.password_provvisoria()
                with db_write() as w_conn:
                    w_conn.execute("UPDATE utenti SET password_hash = ?, cambio_password = 1, tentativi_falliti = 0, bloccato_fino = NULL WHERE id = ?",
                                   [utenti.cifra_password(pw_reset), uid])
                st.session_state["ut_password_nuova"] = (riga["nome"], pw_reset)
                st.rerun()

    if scheda_utenti == schede_utenti[1]:
        registro_attivita()
