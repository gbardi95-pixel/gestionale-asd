"""Pagina «Impostazioni generali»: associazione, stagione ed esercizio, aspetto e funzioni."""
import base64
import streamlit as st
from modules import esercizio, regole_squadra
from modules.pagine import comune
from modules.pagine.comune import (db_write, leggi_df, leggi_impostazione, salva_impostazioni, scheda_attiva,
    mese_inizio_stagione, mese_inizio_esercizio, CAMPI_SOCIETA)


def pagina_impostazioni():
    st.subheader(":material/tune: Impostazioni generali")
    schede_impostazioni = ["🏛️ Associazione", "📅 Stagione ed esercizio", "⚽ Squadre", "🎨 Aspetto e funzioni"]
    scheda = scheda_attiva(schede_impostazioni, "impostazioni_scheda")
    if scheda == schede_impostazioni[0]:
        associazione()
    elif scheda == schede_impostazioni[1]:
        stagione_ed_esercizio()
    elif scheda == schede_impostazioni[2]:
        squadre()
    else:
        aspetto_e_funzioni()


def salva(valori, messaggio):
    with db_write() as w_conn:
        salva_impostazioni(w_conn, valori)
    st.session_state["flash"] = messaggio
    st.rerun()


def associazione():
    st.markdown("#### Dati stampati su ricevute e documenti")
    with st.form("dati_societa"):
        nuovi = {chiave: st.text_input(etichetta, value=leggi_impostazione(chiave, comune.NOME_SOCIETA if chiave == "societa_denominazione" else ""))
                 for chiave, etichetta in CAMPI_SOCIETA.items()}
        nuovi["nome_nei_comunicati"] = st.text_input(
            "Nome della società nei comunicati disciplinari", value=leggi_impostazione("nome_nei_comunicati", ""),
            help="Come è scritto nei comunicati dell'ente. Si aggiorna anche da solo quando si registra un comunicato.")
        nuovi["intestazioni_comunicato"] = st.text_input(
            "Intestazioni di pagina dei comunicati da ignorare", value=leggi_impostazione("intestazioni_comunicato", ""),
            help="Con cosa iniziano le righe che l'ente ripete in cima a ogni pagina del comunicato (sigla e denominazione), separate da virgola: "
                 "il programma le salta nella lettura.")
        if st.form_submit_button("💾 Salva i dati dell'associazione"):
            salva({k: v.strip() for k, v in nuovi.items()}, "Dati dell'associazione salvati.")

    st.markdown("#### Logo (in cima al menu)")
    logo_attuale = comune.logo_societa()
    if logo_attuale:
        st.image(logo_attuale, width=100)
    file_logo = st.file_uploader("Immagine del logo (PNG o JPG)", type=["png", "jpg", "jpeg"], key="logo_file")
    st.caption("Viene ridotta in automatico e salvata nel database, non nel codice. Si vede in cima al menu a ogni accesso.")
    c_logo1, c_logo2, _ = st.columns([1, 1, 2])
    if c_logo1.button("💾 Salva il logo", disabled=file_logo is None):
        try:
            piccolo = comune.riduci_logo(file_logo.getvalue())
        except ValueError as errore_logo:
            st.error(str(errore_logo))
        else:
            salva({"societa_logo": base64.b64encode(piccolo).decode("ascii")}, "Logo salvato.")
    if logo_attuale and c_logo2.button("Togli il logo"):
        salva({"societa_logo": ""}, "Logo tolto.")


def stagione_ed_esercizio():
    col_stagione, col_esercizio = st.columns(2)
    with col_stagione:
        st.markdown("#### Stagione sportiva")
        mese = mese_inizio_stagione()
        scelto = st.selectbox("La stagione inizia il 1° di", list(range(1, 13)), index=mese - 1,
                              format_func=lambda m: esercizio.MESI[m - 1], key="mese_stagione")
        st.caption("Vale per quote, previsionale, statistiche e disciplina (es. settembre se si segue l'ente).")
        if st.button("💾 Salva l'inizio stagione", disabled=scelto == mese, key="mese_stagione_salva"):
            salva({"mese_inizio_stagione": str(scelto)},
                  f"La stagione ora inizia a {esercizio.MESI[scelto - 1].lower()}: controlla i parametri della stagione.")
    with col_esercizio:
        st.markdown("#### Esercizio sociale (bilancio)")
        mese_es = mese_inizio_esercizio()
        nuovo = st.selectbox("L'esercizio sociale inizia a", esercizio.MESI, index=mese_es - 1,
                             help="Gennaio = anno solare (1/1-31/12). Luglio = stagione sportiva (1/7-30/6).")
        st.caption("Come previsto dallo statuto. Vale per prima nota, rendiconto e preventivo.")
        cambiato = esercizio.MESI.index(nuovo) + 1 != mese_es
        if cambiato and leggi_df("SELECT COUNT(*) AS n FROM aperture_esercizio")["n"].iloc[0]:
            st.warning("Ci sono aperture già registrate: se cambi l'inizio dell'esercizio vanno eliminate e rifatte per i nuovi periodi.")
        if cambiato and st.button("💾 Salva inizio esercizio"):
            salva({"mese_inizio_esercizio": str(esercizio.MESI.index(nuovo) + 1)}, f"Esercizio sociale impostato con inizio a {nuovo}.")


def squadre():
    """Squadre attive e limiti di giocatori e dirigenti per squadra (solo avvisi, mai blocchi)."""
    st.markdown("#### Squadre della società")
    st.caption("Attiva solo le squadre che la società ha davvero: le altre non compaiono nelle scelte di convocazioni, utenti e dashboard "
               "(i dati già registrati restano). I limiti sono quelli del regolamento della tua lega: il programma avvisa quando si arriva al "
               "massimo o lo si supera, ma non impedisce di salvare. "
               "Con 0 non c'è limite.")
    valori = comune.valori_squadre()
    nuovi = {}
    for codice in [c for c in comune.CATEGORIE_LISTA if c != "STAFF"]:
        c1, c2, c3 = st.columns([2, 1, 1])
        attiva = c1.toggle(comune.nome_squadra(codice), value=regole_squadra.squadra_attiva(valori, codice), key=f"sq_att_{codice}")
        mg = regole_squadra.max_giocatori(valori, codice)
        md = regole_squadra.max_dirigenti(valori, codice)
        n_g = c2.number_input("Max giocatori", 0, 99, int(mg or 0), key=f"sq_mg_{codice}", disabled=not attiva)
        n_d = c3.number_input("Max dirigenti", 0, 20, int(md or 0), key=f"sq_md_{codice}", disabled=not attiva)
        nuovi[regole_squadra.chiave(codice, "attiva")] = "1" if attiva else "0"
        nuovi[regole_squadra.chiave(codice, "max_giocatori")] = str(int(n_g))
        nuovi[regole_squadra.chiave(codice, "max_dirigenti")] = str(int(n_d))
    if not any(nuovi[regole_squadra.chiave(c, "attiva")] == "1" for c in comune.CATEGORIE_LISTA if c != "STAFF"):
        st.warning("Nessuna squadra attiva: convocazioni e distinte non avranno squadre da scegliere.")
    if st.button("💾 Salva le squadre", key="squadre_salva", disabled=not comune.puo_salvare()):
        salva(nuovi, "Squadre e limiti salvati.")


def aspetto_e_funzioni():
    st.markdown("#### Aspetto dei colori")
    chiavi = list(comune.NOMI_ASPETTO)
    attuale = leggi_impostazione("aspetto_colori", comune.ASPETTO_PREDEFINITO)
    if attuale not in chiavi:
        attuale = comune.ASPETTO_PREDEFINITO
    scelta = st.radio("Colore delle icone e dei titoli del menu", chiavi, index=chiavi.index(attuale),
                      format_func=comune.NOMI_ASPETTO.get, key="aspetto_scelta")
    st.caption("Cambia solo i colori, non i dati. Vale per tutti gli utenti.")
    if st.button("💾 Salva l'aspetto", disabled=scelta == attuale):
        salva({"aspetto_colori": scelta}, "Aspetto salvato.")

    st.markdown("#### Funzioni")
    ora = leggi_impostazione("posizione_ente_attiva", "0") == "1"
    ente = st.toggle("Mostra la posizione con l'ente nell'infrannuale", value=ora, key="ente_attiva")
    st.caption("Per confrontare il dovuto e il pagato con l'estratto che manda l'ente.")
    if ente != ora:
        salva({"posizione_ente_attiva": "1" if ente else "0"}, "Posizione con l'ente " + ("attivata." if ente else "nascosta."))
