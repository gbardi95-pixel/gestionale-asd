"""Pagina «Il mio account»."""
import streamlit as st
from modules import colori, utenti
from modules.pagine.comune import (utente_corrente, _cambia_password, get_ro_conn, scrivi_accesso, sincronizza_letture)

def _scelta_colore(utente):
    scelte = [""] + list(colori.COLORI)
    attuale = utente.get("colore") if utente.get("colore") in colori.COLORI else ""
    st.markdown("**🎨 Il tuo colore**")
    scelta = st.radio("Il tuo colore", scelte, index=scelte.index(attuale), key="colore_scelta", horizontal=True,
                      format_func=lambda k: colori.COLORI[k][0] if k else "Come l'associazione", label_visibility="collapsed")
    st.caption("Colora il menu, i pulsanti di conferma e le linguette. Vale solo per te, su tutti i tuoi dispositivi.")
    if st.button("💾 Salva il colore", disabled=scelta == attuale):
        # Vale anche per i profili di sola consultazione: è una preferenza, non un dato dell'associazione
        scrivi_accesso(lambda c: c.execute("UPDATE utenti SET colore = ? WHERE id = ?", [scelta or None, utente["id"]]))
        sincronizza_letture()
        st.cache_data.clear()
        st.rerun()

def pagina_account():
    st.subheader(":material/person: Il mio account")
    utente = utente_corrente()
    if not utente.get("id"):
        st.info("Sei entrato con la **password generale** (accesso d'emergenza dell'amministratore). "
                "Si cambia dai Secrets dell'app su Streamlit; gli accessi personali si creano dalla pagina «Utenti e registro».")
        return
    st.write(f"**{utente['nome']}** — nome utente `{utente['nome_utente']}` — ruolo: {utenti.RUOLI.get(utente['ruolo'], utente['ruolo'])}")
    if utenti.limita_squadre(utente["ruolo"], utente.get("squadre"), True):
        st.write("Squadre: " + (", ".join(utente["squadre"]) or "nessuna (chiedi all'amministratore di assegnartele)"))
    _scelta_colore(utente)
    with st.form("cambio_password", clear_on_submit=True):
        st.markdown("**🔑 Cambia la password**")
        attuale = st.text_input("Password attuale", type="password")
        nuova = st.text_input("Nuova password", type="password", help=f"Almeno {utenti.LUNGHEZZA_MINIMA} caratteri.")
        ripeti = st.text_input("Ripeti la nuova password", type="password")
        if st.form_submit_button("Salva la nuova password"):
            conn_pw = get_ro_conn()
            try:
                hash_attuale = conn_pw.execute("SELECT password_hash FROM utenti WHERE id = ?", [utente["id"]]).fetchone()[0]
            finally:
                conn_pw.close()
            problema = (None if utenti.password_corretta(attuale, hash_attuale) else "La password attuale non è corretta.") \
                or utenti.problema_password(nuova) or (None if nuova == ripeti else "Le due password non coincidono.")
            if problema:
                st.error(problema)
            else:
                _cambia_password(utente, nuova)
                st.success("Password cambiata.")
