import datetime
import hashlib
import hmac
import importlib
import os
import sys
import threading
import time
import warnings
import streamlit as st
from pathlib import Path


def _ricarica_moduli_cambiati():
    """Dopo una pubblicazione il server resta acceso: se in quel momento nessuno aveva l'app aperta,
    Streamlit rilegge app.py ma tiene in memoria i vecchi file di modules/ (pagine comprese). Qui, se quei file sono
    cambiati, si scartano insieme alle memorie costruite con il codice vecchio."""
    impronta = hashlib.sha256()
    for file in sorted((Path(__file__).resolve().parent / "modules").rglob("*.py")):
        impronta.update(file.name.encode() + file.read_bytes())
    impronta = impronta.hexdigest()
    # Il lucchetto e l'impronta stanno in sys, che sopravvive alle riesecuzioni di app.py
    with sys.__dict__.setdefault("_gestionale_lucchetto", threading.Lock()):
        precedente = getattr(sys, "_gestionale_impronta", None)
        if precedente == impronta:
            return
        caricati = [nome for nome in list(sys.modules) if nome == "modules" or nome.startswith("modules.")]
        if caricati or precedente:
            for nome in caricati:
                sys.modules.pop(nome, None)
            importlib.invalidate_caches()
            st.cache_data.clear()
            st.cache_resource.clear()
        sys._gestionale_impronta = impronta


_ricarica_moduli_cambiati()  # deve stare prima degli import da modules

from modules import colori, utenti
from modules.db import init_db, usa_turso, versione_schema_db
from modules.pagine import comune
from modules.pagine.comune import (ACCESSO_GENERALE, utente_corrente, scrivi_accesso, _cambia_password, sincronizza_letture, leggi_df,
    leggi_impostazione, GIORNI_PROMEMORIA_BACKUP)
from modules.pagine.account import pagina_account
from modules.pagine.utenti import pagina_utenti
from modules.pagine.piano_conti import pagina_piano_conti
from modules.pagine.preventivo import pagina_preventivo
from modules.pagine.backup import pagina_backup
from modules.pagine.dashboard import pagina_dashboard
from modules.pagine.soci import pagina_soci
from modules.pagine.parametri import pagina_parametri
from modules.pagine.impostazioni import pagina_impostazioni
from modules.pagine.messaggi import pagina_messaggi
from modules.pagine.tesseramento import pagina_tesseramento
from modules.pagine.distinte import pagina_distinte
from modules.pagine.ricevute import pagina_ricevute
from modules.pagine.sponsor import pagina_sponsor
from modules.pagine.spese import pagina_spese
from modules.pagine.lavoro_sportivo import pagina_lavoro_sportivo
from modules.pagine.prima_nota import pagina_prima_nota
from modules.pagine.squadra import pagina_squadra

# ---------------------------------------------------------
# INIZIALIZZAZIONE & CACHING RESOURCE DB
# ---------------------------------------------------------
# Incrementare a ogni modifica dello schema del DB: forza init_db() (e le migrazioni)
# anche quando Streamlit Cloud aggiorna il codice senza riavviare il server.
VERSIONE_SCHEMA_DB = 27

@st.cache_resource(show_spinner="Avvio dell'app…")
def _setup_database(versione_schema):
    # Struttura già aggiornata a questa versione: basta una lettura invece di rifare tutti i controlli
    if versione_schema_db() != versione_schema:
        init_db(versione_schema)
    return True

_setup_database(VERSIONE_SCHEMA_DB)

# Titolo dinamico da Secrets
try:
    APP_TITLE = st.secrets.get("APP_TITLE", "Gestionale A.S.D. Calcio a 11 - Regime Legge 398/91")
except Exception:
    APP_TITLE = "Gestionale A.S.D. Calcio a 11 - Regime Legge 398/91"

# Nome dell'ente di tesseramento (federazione o ente di promozione) mostrato nelle etichette: impostabile nei Secrets
try:
    ENTE_TESSERAMENTO = st.secrets.get("ENTE_TESSERAMENTO", "Ente di Tesseramento")
except Exception:
    ENTE_TESSERAMENTO = "Ente di Tesseramento"

# Nome della società stampato nelle distinte di gara (Secrets: NOME_SOCIETA)
try:
    NOME_SOCIETA = st.secrets.get("NOME_SOCIETA", "")
except Exception:
    NOME_SOCIETA = ""

# Indirizzo delle pagine partita per l'importazione dei tabellini (Secrets: SPORTBIT_URL, con {codice}); vuoto = modello predefinito di Sportbit
try:
    SPORTBIT_URL = st.secrets.get("SPORTBIT_URL", "")
except Exception:
    SPORTBIT_URL = ""

st.set_page_config(page_title=APP_TITLE, layout="wide", page_icon="⚽")

# Accessi personali con ruoli: si attivano scrivendo ACCESSI_PERSONALI = true nei Secrets.
# Finché sono spenti resta la password unica e il registro attività annota cosa viene fatto, non chi lo fa.
try:
    ACCESSI_PERSONALI = str(st.secrets.get("ACCESSI_PERSONALI", "")).strip().lower() in ("1", "true", "si", "sì")
except Exception:
    ACCESSI_PERSONALI = False

# Le pagine (modules/pagine) leggono questi valori dal file comune: si aggiornano qui a ogni apertura
comune.VERSIONE_SCHEMA_DB = VERSIONE_SCHEMA_DB
comune.ENTE_TESSERAMENTO = ENTE_TESSERAMENTO
comune.NOME_SOCIETA = NOME_SOCIETA
comune.SPORTBIT_URL = SPORTBIT_URL
comune.ACCESSI_PERSONALI = ACCESSI_PERSONALI

def _password_generale():
    try:
        password = st.secrets.get("APP_PASSWORD")
    except Exception:
        password = None
    return password or os.environ.get("APP_PASSWORD")

def _scrivi_cookie_ricordami(valore, giorni):
    """Salva (o con giorni 0 cancella) la chiave «ricordami» nel browser; la legge st.context.cookies alla prossima apertura."""
    st.html(f"""<script>document.cookie = "{utenti.COOKIE_RICORDAMI}={valore}; Max-Age={int(giorni * 86400)}; Path=/; SameSite=Lax"
        + (location.protocol === "https:" ? "; Secure" : "");</script>""", unsafe_allow_javascript=True)

def _ricorda_dispositivo(utente_id, segreto):
    """Crea la chiave per questo dispositivo: il browser la riceve appena l'app si ricarica dopo l'accesso."""
    st.session_state["_cookie_ricordami"] = scrivi_accesso(lambda c: utenti.crea_ricordo(c, utente_id, segreto))

def _segreto_utente(conn, utente_id):
    riga = conn.execute("SELECT password_hash FROM utenti WHERE id = ? AND attivo = 1", [int(utente_id)]).fetchone()
    return riga[0] if riga else None

def _rientro_ricordato():
    """Accesso senza password da un dispositivo ricordato: la chiave deve esistere, non essere scaduta e la password
    (dell'utente o generale) non deve essere cambiata da quando è stata data. Restituisce True se è entrato."""
    chiave = st.context.cookies.get(utenti.COOKIE_RICORDAMI) if hasattr(st, "context") else None
    if not chiave or st.session_state.get("_ricordo_rifiutato") == chiave:
        return False
    def controlla(conn):
        trovata, uid, segreto_imp = utenti.leggi_ricordo(conn, chiave)
        if not trovata:
            return None
        if uid is None:
            valida = hmac.compare_digest(segreto_imp, utenti.impronta(_password_generale()))
            utente = None
        else:
            valida = (segreto_imp == utenti.impronta(_segreto_utente(conn, uid))) and ACCESSI_PERSONALI
            r = conn.execute("SELECT id, nome_utente, nome, ruolo, squadre, cambio_password, revisore FROM utenti WHERE id = ?", [int(uid)]).fetchone()
            utente = {"id": r[0], "nome_utente": r[1], "nome": r[2], "ruolo": utenti.ruolo_letto(r[3], r[6]), "squadre": utenti.squadre_da_testo(r[4]),
                      "cambio_password": bool(r[5])} if r else None
            valida = valida and utente is not None and not utenti.sospeso(conn, uid)
        if not valida:
            utenti.cancella_ricordo(conn, chiave)
            return None
        utenti.annota(conn, utente["nome_utente"] if utente else ACCESSO_GENERALE["nome"], "Accesso", "accesso da dispositivo ricordato")
        return {"utente": utente}
    esito = scrivi_accesso(controlla)
    if esito is None:
        st.session_state["_ricordo_rifiutato"] = chiave
        _scrivi_cookie_ricordami("", 0)
        return False
    st.session_state["autenticato"] = True
    if esito["utente"]:
        st.session_state["utente"] = esito["utente"]
    else:
        st.session_state.pop("utente", None)
    return True

def _accesso_generale(chiave):
    with st.form(chiave):
        pwd = st.text_input("Password generale" if ACCESSI_PERSONALI else "Password", type="password")
        ricorda = st.checkbox(f"Ricordami su questo dispositivo ({utenti.GIORNI_RICORDAMI} giorni)", key=chiave + "_ricorda",
                              help="Non serve rimettere la password finché non premi «Esci». Non usarlo su computer condivisi.")
        if st.form_submit_button("Entra"):
            fino = scrivi_accesso(lambda c: utenti.blocco_generale(c, ACCESSO_GENERALE["nome"]))
            if fino:
                st.error(f"Troppi tentativi sbagliati: accesso bloccato fino alle {fino:%H:%M}.")
                return
            corretta = hmac.compare_digest(pwd.encode("utf-8"), str(_password_generale()).encode("utf-8"))
            scrivi_accesso(lambda c: utenti.annota(c, ACCESSO_GENERALE["nome"], "Accesso",
                                                   "accesso con la password generale" if corretta else "password generale errata"))
            if corretta:
                st.session_state["autenticato"] = True
                st.session_state.pop("utente", None)
                if ricorda:
                    _ricorda_dispositivo(None, _password_generale())
                st.rerun()
            time.sleep(1)  # rallenta i tentativi a caso
            st.error("Password errata.")

def _verifica_accesso():
    if not _password_generale():
        st.error("🔒 Accesso bloccato: imposta APP_PASSWORD nei Secrets dell'app su Streamlit.")
        st.stop()

    if not st.session_state.get("autenticato"):
        _rientro_ricordato()  # senza ricaricare: così si resta nella pagina dell'indirizzo aperto
    if not st.session_state.get("autenticato"):
        if st.session_state.pop("_cookie_cancella", False):
            _scrivi_cookie_ricordami("", 0)
        st.title(f"⚽ {APP_TITLE}")
        if st.session_state.pop("_sospeso", False):
            st.error(utenti.MESSAGGIO_SOSPESO)
        if not ACCESSI_PERSONALI:
            _accesso_generale("login_generale")
        elif int(leggi_df("SELECT COUNT(*) AS n FROM utenti WHERE attivo = 1")["n"].iloc[0]) == 0:
            st.info("Non ci sono ancora utenti personali: entra con la password generale e creali dalla pagina «Utenti e registro».")
            _accesso_generale("login_generale")
        else:
            with st.form("login"):
                nome_ut = st.text_input("Nome utente")
                pwd = st.text_input("Password", type="password")
                ricorda = st.checkbox(f"Ricordami su questo dispositivo ({utenti.GIORNI_RICORDAMI} giorni)", key="login_ricorda",
                                      help="Non serve rimettere la password finché non premi «Esci». Non usarlo su computer condivisi.")
                if st.form_submit_button("Entra", type="primary"):
                    def prova(conn):
                        esito = utenti.verifica_accesso(conn, nome_ut, pwd)
                        utenti.annota(conn, nome_ut.strip().lower() or "?", "Accesso", "accesso" if esito[0] else "accesso non riuscito")
                        return esito
                    utente, errore = scrivi_accesso(prova)
                    if utente:
                        st.session_state["autenticato"] = True
                        st.session_state["utente"] = utente
                        if ricorda:
                            _ricorda_dispositivo(utente["id"], scrivi_accesso(lambda c: _segreto_utente(c, utente["id"])))
                        st.rerun()
                    time.sleep(1)
                    st.error(errore)
            with st.expander("Accesso d'emergenza dell'amministratore"):
                st.caption("Con la password generale dei Secrets di Streamlit, se gli accessi personali non funzionano.")
                _accesso_generale("login_emergenza")
        st.stop()

    utente = st.session_state.get("utente")
    if utente and ACCESSI_PERSONALI:
        # Ruolo, squadre e disattivazione decisi dall'amministratore valgono subito, anche a chi è già dentro
        df_ut = leggi_df("SELECT nome, ruolo, squadre, attivo, revisore, colore FROM utenti WHERE id = ?", [utente["id"]])
        fuori = df_ut.empty or not int(df_ut["attivo"].iloc[0])
        # Lettura tenuta in memoria: questo controllo gira a ogni clic
        non_socio = not fuori and utente["id"] in utenti.sospesi_da(
            leggi_df(utenti.SQL_STATO, utenti.parametri_stato()).itertuples(index=False, name=None))
        if fuori or non_socio:
            for chiave in ("autenticato", "utente"):
                st.session_state.pop(chiave, None)
            if non_socio:
                st.session_state["_sospeso"] = True
            st.rerun()
        utente.update(nome=df_ut["nome"].iloc[0], ruolo=utenti.ruolo_letto(df_ut["ruolo"].iloc[0], df_ut["revisore"].iloc[0]), squadre=utenti.squadre_da_testo(df_ut["squadre"].iloc[0]),
                      colore=df_ut["colore"].iloc[0])
        if utente.get("cambio_password"):
            st.title(f"⚽ {APP_TITLE}")
            st.subheader(f"Benvenuto, {utente['nome']}")
            st.info("Al primo accesso, o dopo che l'amministratore ha generato una password provvisoria, scegli la tua password personale.")
            with st.form("primo_accesso"):
                nuova = st.text_input("Nuova password", type="password", help=f"Almeno {utenti.LUNGHEZZA_MINIMA} caratteri.")
                ripeti = st.text_input("Ripeti la nuova password", type="password")
                if st.form_submit_button("Salva la password", type="primary"):
                    problema = utenti.problema_password(nuova) or (None if nuova == ripeti else "Le due password non coincidono.")
                    if problema:
                        st.error(problema)
                    else:
                        _cambia_password(utente, nuova)
                        utente["cambio_password"] = False
                        st.session_state["flash"] = "Password salvata."
                        st.rerun()
            st.stop()

# pandas avvisa a ogni lettura che la connessione Turso non è sqlite3: funziona, l'avviso riempie solo i log
warnings.filterwarnings("ignore", message="pandas only supports SQLAlchemy connectable")

def giorni_da_ultimo_backup():
    """Giorni passati dall'ultima copia completa scaricata, None se non ne è mai stata scaricata una."""
    try:
        return (datetime.date.today() - datetime.date.fromisoformat(leggi_impostazione("ultimo_backup"))).days
    except ValueError:
        return None


# ---------------------------------------------------------
# ACCESSO, BARRA LATERALE E MENU A SEZIONI (le voci dipendono dal ruolo)
# ---------------------------------------------------------
_verifica_accesso()
UTENTE = utente_corrente()

if ACCESSI_PERSONALI:
    st.sidebar.markdown(f"👤 **{UTENTE['nome']}**  \n{utenti.RUOLI.get(UTENTE['ruolo'], UTENTE['ruolo'])}")
if "_cookie_ricordami" in st.session_state:
    _scrivi_cookie_ricordami(st.session_state.pop("_cookie_ricordami"), utenti.GIORNI_RICORDAMI)
if st.sidebar.button("🚪 Esci"):
    # «Esci» dimentica anche questo dispositivo: la chiave non vale più e il browser la cancella
    chiave_ric = st.context.cookies.get(utenti.COOKIE_RICORDAMI)
    if chiave_ric:
        scrivi_accesso(lambda c: utenti.cancella_ricordo(c, chiave_ric))
        st.session_state["_ricordo_rifiutato"] = chiave_ric
    for chiave in ("autenticato", "utente"):
        st.session_state.pop(chiave, None)
    st.session_state["_cookie_cancella"] = True
    st.rerun()

if st.sidebar.button("🔄 Ricarica dati", help="Rilegge i dati dal database (utile se sono stati modificati da un altro dispositivo)."):
    sincronizza_letture()
    st.cache_data.clear()
    st.rerun()

if not usa_turso():
    st.sidebar.warning("⚠️ Turso non configurato: stai usando un database LOCALE di prova.")

# Gestione Notifiche Flash
if "flash" in st.session_state:
    st.success(st.session_state.pop("flash"))
if "flash_error" in st.session_state:
    st.error(st.session_state.pop("flash_error"))

# Nome dell'app in piccolo in cima a ogni pagina: lo spazio resta al contenuto (il titolo grande solo nella pagina di accesso)
st.markdown('<style>[data-testid="stMainBlockContainer"] {padding-top: 2.5rem;}</style>', unsafe_allow_html=True)
st.caption(f"⚽ {APP_TITLE}")
MENU = {
    ":material/home: Generale": [
        (pagina_dashboard, "Dashboard e scadenze", ":material/dashboard:", "dashboard"),
    ] + ([(pagina_account, "Il mio account", ":material/person:", "account")] if ACCESSI_PERSONALI else []),
    ":material/handshake: Associazione": [
        (pagina_tesseramento, "Nuovo tesseramento", ":material/edit_note:", "tesseramento"),
        (pagina_soci, "Soci, atleti e dirigenti", ":material/groups:", "soci"),
    ],
    ":material/sports_soccer: Attività sportiva": [
        (pagina_squadra, "Convocazioni e presenze", ":material/campaign:", "convocazioni"),
        (pagina_distinte, "Distinte di gara", ":material/assignment:", "distinte"),
        (pagina_lavoro_sportivo, "Collaboratori e rimborsi", ":material/sports:", "collaboratori"),
    ],
    ":material/euro: Tesoreria": [
        (pagina_ricevute, "Ricevute e quote", ":material/receipt_long:", "ricevute"),
        (pagina_sponsor, "Sponsor e pubblicità", ":material/business:", "sponsor"),
        (pagina_spese, "Spese e fornitori", ":material/receipt:", "spese"),
        (pagina_prima_nota, "Prima nota e rendiconto", ":material/menu_book:", "prima-nota"),
        (pagina_preventivo, "Preventivo e consuntivo", ":material/flag:", "preventivo"),
    ],
    ":material/settings: Impostazioni": [
        (pagina_impostazioni, "Impostazioni generali", ":material/tune:", "impostazioni"),
        (pagina_parametri, "Parametri stagione", ":material/settings:", "parametri"),
        (pagina_messaggi, "Modelli messaggi", ":material/chat:", "modelli-messaggi"),
        (pagina_piano_conti, "Piano dei conti", ":material/account_tree:", "piano-dei-conti"),
        (pagina_backup, "Backup ed esportazioni", ":material/save:", "backup"),
        (pagina_utenti, "Utenti e registro" if ACCESSI_PERSONALI else "Registro attività", ":material/lock:" if ACCESSI_PERSONALI else ":material/history:", "utenti"),
    ],
}
pagina_iniziale = utenti.PAGINA_INIZIALE.get(UTENTE["ruolo"], "dashboard")
pagine_menu, sezioni_menu = {}, {}
for sezione, voci in MENU.items():
    for funzione, titolo, icona, url in voci:
        if utenti.pagina_permessa(UTENTE["ruolo"], url, UTENTE["squadre"]):
            pagine_menu[url] = st.Page(funzione, title=titolo, icon=icona, url_path=url, default=url == pagina_iniziale)
            sezioni_menu.setdefault(sezione, []).append(pagine_menu[url])
logo_associazione = comune.logo_societa()
if logo_associazione:
    st.logo(logo_associazione, size="large")
    # Streamlit limita il logo a 2,5 rem di altezza: qui lo portiamo a 6 rem
    st.html("<style>img[data-testid='stSidebarLogo'] {height: 6rem !important; max-width: 100%; object-fit: contain;}"
            "[data-testid='stSidebarHeader'] {height: auto !important; min-height: 7rem; align-items: flex-start;}</style>")
# Colore di accento (rosso del logo): si sceglie in Impostazioni generali > Aspetto. Testi e pulsanti restano invariati
_aspetto = comune.leggi_impostazione("aspetto_colori", comune.ASPETTO_PREDEFINITO)
_css_aspetto = comune.CSS_ASPETTO.get(_aspetto, comune.CSS_ASPETTO[comune.ASPETTO_PREDEFINITO])
if _css_aspetto:
    st.html(f"<style>{_css_aspetto}</style>")
# Colore scelto dall'utente in «Il mio account»: viene dopo, quindi vince su quello dell'associazione
_css_mio = colori.css_personale(UTENTE.get("colore"))
if _css_mio:
    st.html(f"<style>{_css_mio}</style>")
pagina = st.navigation(sezioni_menu, expanded=True)
# Le pagine in modules/pagine trovano qui il menu di questa sessione e il titolo della pagina aperta
st.session_state["_pagine_menu"] = pagine_menu
st.session_state["_pagina_corrente"] = getattr(pagina, "title", "")

if "backup" in pagine_menu:
    giorni_bk = giorni_da_ultimo_backup()
    if giorni_bk is None or giorni_bk >= GIORNI_PROMEMORIA_BACKUP:
        st.sidebar.warning("Nessuna copia di sicurezza scaricata finora." if giorni_bk is None
                           else f"L'ultima copia di sicurezza è di {giorni_bk} giorni fa.", icon="💾")
        st.sidebar.page_link(pagine_menu["backup"], label="Fai il backup adesso", icon="📥")
        if not st.session_state.get("avviso_backup_mostrato"):
            st.session_state["avviso_backup_mostrato"] = True
            st.toast("È ora di scaricare la copia di sicurezza dei dati (pagina Backup ed esportazioni).", icon="💾")

st.session_state["_area_sportiva"] = False  # la riaccendono le pagine delle squadre
if not utenti.puo_scrivere(UTENTE["ruolo"], UTENTE["squadre"], pagina.url_path in utenti.PAGINE_SPORTIVE):
    st.info("👁️ Profilo di sola consultazione: puoi vedere i dati ma non salvare modifiche.")
pagina.run()
