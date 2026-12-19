"""Pagina «Utenti e registro»."""
from modules.pagine import comune
from modules.pagine.comune import tabella
import datetime
import pandas as pd
import streamlit as st
from modules import utenti
from modules.pagine.comune import (utente_corrente, CATEGORIE_LISTA, nome_squadra, db_write, get_ro_conn, scheda_attiva)

ETICHETTA_SQUADRE = "Squadre (allenatori, dirigenti di squadra e consiglieri che allenano)"


def squadre_da_salvare(ruolo, squadre):
    """Le squadre valgono solo per allenatori e consiglieri che allenano."""
    return ",".join(squadre) or None if ruolo in ("ALLENATORE", "CONSULTAZIONE") else None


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

    if scheda_utenti == schede_utenti[0]:
        if "ut_password_nuova" in st.session_state:
            nome_pw, pw = st.session_state.pop("ut_password_nuova")
            st.success(f"Password provvisoria di **{nome_pw}** (si vede solo adesso: comunicala a voce o in un messaggio privato). "
                       "Al primo accesso l'app chiederà di sceglierne una personale.")
            st.code(pw, language=None)
        conn_ut = get_ro_conn()  # sempre aggiornata: ultimo accesso e blocchi cambiano a ogni tentativo di accesso
        try:
            df_ut = pd.read_sql_query("SELECT id, nome_utente, nome, ruolo, squadre, attivo, ultimo_accesso, bloccato_fino, revisore, anagrafica_id FROM utenti "
                                      "ORDER BY attivo DESC, nome", conn_ut)
            soci = utenti.soci(conn_ut)
            sospesi = utenti.sospesi(conn_ut)
        finally:
            conn_ut.close()
        df_ut["ruolo"] = [utenti.ruolo_letto(r, v) for r, v in zip(df_ut["ruolo"], df_ut["revisore"])]
        nomi_soci = {int(a): nome + (f" ({cf})" if cf else "") for a, nome, cf in soci}
        abbinati = {int(r.id): None if pd.isna(r.anagrafica_id) else int(r.anagrafica_id) for r in df_ut.itertuples()}
        # Solo le squadre attive (Impostazioni → Squadre) più quelle già assegnate a qualcuno, perché una modifica non le tolga senza volerlo
        attive_sq = set(comune.squadre_attive_lista())
        assegnate_sq = {c for testo in df_ut["squadre"] for c in utenti.squadre_da_testo(testo)}
        squadre_possibili = [c for c in CATEGORIE_LISTA if c != "STAFF" and (c in attive_sq or c in assegnate_sq)]
        if df_ut.empty:
            st.info("Nessun utente ancora: crea il primo qui sotto (per te stesso, come amministratore).")
        else:
            vista_ut = pd.DataFrame({
                "Nome": df_ut["nome"], "Nome utente": df_ut["nome_utente"],
                "Ruolo": df_ut["ruolo"].map(utenti.RUOLI),
                "Squadre": [", ".join(nome_squadra(s) for s in utenti.squadre_da_testo(v)) for v in df_ut["squadre"]],
                "Attivo": df_ut["attivo"].map({1: "Sì", 0: "No"}),
                "Socio": ["—" if ruolo == "REVISORE" and abbinati[i] is None else "da abbinare" if abbinati[i] is None
                          else "non entra: non è più socio" if i in sospesi else "Sì" if abbinati[i] in nomi_soci else "non più socio"
                          for i, ruolo in zip(df_ut["id"], df_ut["ruolo"])],
                "Ultimo accesso": pd.to_datetime(df_ut["ultimo_accesso"], errors="coerce").dt.strftime("%d/%m/%Y %H:%M").fillna("mai"),
            })
            tabella(vista_ut, width="stretch", hide_index=True)
            mancanti = [r.nome for r in df_ut.itertuples() if r.attivo and r.ruolo != "REVISORE" and abbinati[r.id] is None]
            if mancanti:
                st.warning(f"Utenti da abbinare a un socio: {', '.join(mancanti)}. Finché non sono abbinati continuano a entrare.")
            ex_soci = [r.nome for r in df_ut.itertuples()
                       if r.attivo and r.ruolo == "ADMIN" and abbinati[r.id] is not None and abbinati[r.id] not in nomi_soci and r.id not in sospesi]
            if ex_soci:
                st.warning(f"{', '.join(ex_soci)}: non risulta più tra i soci, ma entra ancora perché è l'unico amministratore.")

        with st.form("nuovo_utente", clear_on_submit=True):
            st.markdown("**➕ Nuovo utente**")
            n1, n2 = st.columns(2)
            socio_nu = n1.selectbox("Socio", [None, *nomi_soci], format_func=lambda a: "— nessuno (solo per il Revisore) —" if a is None else nomi_soci[a],
                                    help="Obbligatorio per tutti tranne il Revisore. L'elenco mostra chi è socio oggi.")
            nome_nu = n1.text_input("Nome e cognome (solo se non scegli un socio)")
            utente_nu = n2.text_input("Nome utente per entrare", placeholder="es. mario.rossi",
                                      help="Solo lettere minuscole, numeri, punto, trattino; da 3 a 30 caratteri.")
            n3, n4 = st.columns(2)
            ruolo_nu = n3.selectbox("Ruolo", list(utenti.RUOLI), format_func=utenti.RUOLI.get)
            squadre_nu = n4.multiselect(ETICHETTA_SQUADRE, squadre_possibili, format_func=nome_squadra)
            if st.form_submit_button("Crea l'utente", type="primary"):
                utente_nu = utente_nu.strip().lower()
                if socio_nu is not None:
                    nome_nu = next(nome for a, nome, _ in soci if a == socio_nu)
                if ruolo_nu != "REVISORE" and socio_nu is None:
                    st.error("Scegli il socio: è obbligatorio per tutti tranne il Revisore.")
                elif not nome_nu.strip():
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
                            w_conn.execute("INSERT INTO utenti (nome_utente, nome, ruolo, revisore, squadre, password_hash, anagrafica_id) "
                                           "VALUES (?, ?, ?, ?, ?, ?, ?)",
                                           [utente_nu, nome_nu.strip(), *utenti.ruolo_da_salvare(ruolo_nu), squadre_da_salvare(ruolo_nu, squadre_nu),
                                            utenti.cifra_password(pw_nu), socio_nu])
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
                squadre_mod = m2.multiselect(ETICHETTA_SQUADRE, squadre_possibili, format_func=nome_squadra,
                                             default=[s for s in utenti.squadre_da_testo(riga["squadre"]) if s in squadre_possibili])
                attuale = abbinati[uid]
                scelte_socio = [None, *nomi_soci] + ([attuale] if attuale is not None and attuale not in nomi_soci else [])
                socio_mod = st.selectbox("Socio", scelte_socio, index=scelte_socio.index(attuale),
                                         format_func=lambda a: "— nessuno —" if a is None else nomi_soci.get(a, f"{riga['nome']} (non più socio)"))
                attivo_mod = st.checkbox("Attivo (può entrare)", value=bool(riga["attivo"]),
                                         help="Chi lascia la società va disattivato, non cancellato: il registro attività resta leggibile.")
                if pd.notna(riga["bloccato_fino"]):
                    st.caption(f"Accesso bloccato per troppi tentativi fino a {str(riga['bloccato_fino'])[11:16]}: salvando si sblocca.")
                if st.form_submit_button("💾 Salva le modifiche"):
                    conn_am = get_ro_conn()
                    try:
                        solo_lui = utenti.unico_amministratore(conn_am, uid)
                    finally:
                        conn_am.close()
                    if uid == io_stesso and (ruolo_mod != "ADMIN" or not attivo_mod):
                        st.error("Non puoi togliere a te stesso il ruolo di amministratore o disattivarti.")
                    elif solo_lui and (ruolo_mod != "ADMIN" or not attivo_mod):
                        st.error("È l'unico amministratore: non si può disattivare né cambiargli ruolo. Prima creane un altro.")
                    elif attivo_mod and ruolo_mod != "REVISORE" and socio_mod is None and not solo_lui:
                        st.error("Scegli il socio: è obbligatorio per tutti tranne il Revisore.")
                    elif ruolo_mod == "ALLENATORE" and not squadre_mod:
                        st.error("Scegli almeno una squadra per l'allenatore.")
                    else:
                        with db_write() as w_conn:
                            w_conn.execute("UPDATE utenti SET ruolo = ?, revisore = ?, squadre = ?, attivo = ?, anagrafica_id = ?, nome = ?, "
                                           "tentativi_falliti = 0, bloccato_fino = NULL WHERE id = ?",
                                           [*utenti.ruolo_da_salvare(ruolo_mod), squadre_da_salvare(ruolo_mod, squadre_mod), int(attivo_mod), socio_mod,
                                            next((nome for a, nome, _ in soci if a == socio_mod), riga["nome"]), uid])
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
