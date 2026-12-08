import datetime
import difflib
import hashlib
import hmac
import importlib
import os
import sys
import threading
import time
import urllib.parse
import warnings
import pandas as pd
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

from modules import calendario, disciplina, esercizio, estratti, f24, preventivo, qualifiche, quote, rendiconto_pdf, solleciti, sportbit, squadra, utenti
from modules.db import init_db, usa_turso, versione_schema_db
from modules.pagine import comune
from modules.pagine.comune import (ACCESSO_GENERALE, utente_corrente, etichetta_utente, pagina_corrente, scrivi_accesso, _cambia_password,
    CATEGORIE_LISTA, nome_squadra, db_write, sincronizza_letture, leggi_df, get_conto_id, valore_pulito, post_journal, leggi_impostazione,
    salva_impostazioni, mese_inizio_esercizio, esercizio_corrente, stagione_sportiva, saldi_conti_prima_del, movimenti_costi_ricavi,
    crediti_residui, ripristina_scelta, puo_salvare, scheda_attiva, GIORNI_PROMEMORIA_BACKUP, CONTI_PAGAMENTO_SPESE, registra_spesa,
    registra_pagamento_spesa, situazione_disciplinare, segno_disciplina)
from modules.pagine.account import pagina_account
from modules.pagine.utenti import pagina_utenti
from modules.pagine.piano_conti import pagina_piano_conti
from modules.pagine.preventivo import pagina_preventivo
from modules.pagine.backup import pagina_backup
from modules.pagine.dashboard import pagina_dashboard
from modules.pagine.soci import pagina_soci
from modules.pagine.parametri import pagina_parametri
from modules.pagine.tesseramento import pagina_tesseramento
from modules.pagine.distinte import pagina_distinte
from modules.pagine.ricevute import pagina_ricevute
from modules.pagine.sponsor import pagina_sponsor
from modules.pagine.spese import pagina_spese
from modules.pagine.lavoro_sportivo import pagina_lavoro_sportivo

# ---------------------------------------------------------
# INIZIALIZZAZIONE & CACHING RESOURCE DB
# ---------------------------------------------------------
# Incrementare a ogni modifica dello schema del DB: forza init_db() (e le migrazioni)
# anche quando Streamlit Cloud aggiorna il codice senza riavviare il server.
VERSIONE_SCHEMA_DB = 24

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
            valida = valida and utente is not None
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
        df_ut = leggi_df("SELECT nome, ruolo, squadre, attivo, revisore FROM utenti WHERE id = ?", [utente["id"]])
        if df_ut.empty or not int(df_ut["attivo"].iloc[0]):
            for chiave in ("autenticato", "utente"):
                st.session_state.pop(chiave, None)
            st.rerun()
        utente.update(nome=df_ut["nome"].iloc[0], ruolo=utenti.ruolo_letto(df_ut["ruolo"].iloc[0], df_ut["revisore"].iloc[0]), squadre=utenti.squadre_da_testo(df_ut["squadre"].iloc[0]))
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

ETICHETTE_ATTIVITA = {"ISTITUZIONALE": "Istituzionale (soci e attività sportiva)", "COMMERCIALE_398": "Commerciale (sponsor e pubblicità)"}

# ---------------------------------------------------------
# 7. PRIMA NOTA & RENDICONTO ASD
# ---------------------------------------------------------
def moduli_prima_nota():
    """Nuova registrazione, correzione o eliminazione e pagamento di una spesa."""
    with st.expander("➕ Nuova registrazione manuale", expanded=True):
        df_pdc = leggi_df("SELECT id, codice || ' - ' || nome as conto FROM piano_dei_conti WHERE livello = 3 ORDER BY codice")

        pdc_dict = {row["conto"]: int(row["id"]) for _, row in df_pdc.iterrows()}

        scelte_rm = ["💸 Spesa pagata", "💰 Incasso", "🔁 Spostamento tra banca, cassa e PayPal", "📐 Altro (conti DARE e AVERE)"]
        ripristina_scelta("pn_rm_tipo", scelte_rm[0])
        tipo_rm = st.segmented_control("Cosa vuoi registrare?", scelte_rm, key="pn_rm_tipo") or scelte_rm[0]
        st.session_state["pn_rm_tipo__u"] = tipo_rm
        LIQUIDI_RM = {"Banca": "10.01.001", "Cassa contanti": "10.01.002", "PayPal": "10.01.003"}
        id_liquidi = {nome: int(df_pdc.loc[df_pdc["conto"].str.startswith(cod), "id"].iloc[0]) for nome, cod in LIQUIDI_RM.items()
                      if df_pdc["conto"].str.startswith(cod).any()}
        if not tipo_rm.startswith("📐"):
            costi_ricavi = leggi_df("SELECT id, codice || ' - ' || nome AS conto FROM piano_dei_conti WHERE livello = 3 AND tipo = ? ORDER BY codice",
                                    ["RICAVO" if tipo_rm.startswith("💰") else "COSTO"])
            with st.form(f"pn_rm_{scelte_rm.index(tipo_rm)}", clear_on_submit=True):
                g1, g2, g3 = st.columns(3)
                data_g = g1.date_input("Data", format="DD/MM/YYYY")
                importo_g = g2.number_input("Importo (€)", min_value=0.01, step=10.0)
                doc_g = g3.text_input("Documento / riferimento", value="Scontrino" if tipo_rm.startswith("💸") else "")
                descr_g = st.text_input("Descrizione", placeholder="Es. acquisto palloni, affitto campo, quota incassata in contanti…")
                if tipo_rm.startswith("🔁"):
                    h1, h2 = st.columns(2)
                    da_g = h1.selectbox("Da (esce)", list(id_liquidi), key="pn_rm_da")
                    a_g = h2.selectbox("A (entra)", [n for n in id_liquidi if n != da_g] or list(id_liquidi), key="pn_rm_a")
                    conto_g = None
                else:
                    h1, h2 = st.columns(2)
                    conto_g = h1.selectbox("Tipo di spesa" if tipo_rm.startswith("💸") else "Tipo di entrata", list(costi_ricavi["conto"]), index=None,
                                           placeholder="Scrivi per cercare", key="pn_rm_conto")
                    liquido_g = h2.selectbox("Pagata con" if tipo_rm.startswith("💸") else "Incassato su", list(id_liquidi), key="pn_rm_liq")
                ambito_g = st.selectbox("Tipo di attività", list(ETICHETTE_ATTIVITA), format_func=ETICHETTE_ATTIVITA.get, key="pn_rm_ambito",
                                        help="Istituzionale: attività dei soci (quote, spese sportive). Commerciale: sponsorizzazioni e pubblicità (regime 398/91).")
                if st.form_submit_button("Salva la registrazione"):
                    if tipo_rm.startswith("🔁"):
                        if da_g == a_g:
                            st.error("Scegli due conti diversi.")
                            st.stop()
                        righe_g = [(id_liquidi[a_g], descr_g.strip() or "Spostamento", float(importo_g), 0.0), (id_liquidi[da_g], descr_g.strip() or "Spostamento", 0.0, float(importo_g))]
                        causale_g = descr_g.strip() or f"Spostamento da {da_g} a {a_g}"
                    else:
                        if conto_g is None:
                            st.error("Scegli il tipo di " + ("spesa." if tipo_rm.startswith("💸") else "entrata."))
                            st.stop()
                        id_conto_g = int(costi_ricavi.loc[costi_ricavi["conto"] == conto_g, "id"].iloc[0])
                        causale_g = descr_g.strip() or conto_g.split(" - ", 1)[-1]
                        if tipo_rm.startswith("💸"):
                            righe_g = [(id_conto_g, causale_g, float(importo_g), 0.0), (id_liquidi[liquido_g], causale_g, 0.0, float(importo_g))]
                        else:
                            righe_g = [(id_liquidi[liquido_g], causale_g, float(importo_g), 0.0), (id_conto_g, causale_g, 0.0, float(importo_g))]
                    try:
                        with db_write() as w_conn:
                            post_journal(w_conn, data_g, doc_g.strip() or "Registrazione", causale_g, ambito_g, righe_g)
                        st.session_state["flash"] = "Registrazione salvata in prima nota."
                        st.rerun()
                    except Exception as ex_g:
                        st.error(f"Errore durante il salvataggio in Prima Nota: {ex_g}")
            st.caption("Se la spesa è di un fornitore da pagare più avanti, usa la pagina «Spese e fornitori».")
        else:
            with st.form("nuova_prima_nota_manuale", clear_on_submit=True):
                col1, col2, col3 = st.columns(3)
                data_reg = col1.date_input("Data Registrazione")
                num_doc = col2.text_input("N. Documento / Riferimento", value="Scontrino / Bonifico")
                causale = col3.text_input("Causale Operazione", value="Pagamento affitto campo / Acquisto materiale")

                tipo_att = st.selectbox("Tipo di attività", list(ETICHETTE_ATTIVITA), format_func=ETICHETTE_ATTIVITA.get)

                col_d, col_a = st.columns(2)
                conto_dare = col_d.selectbox("Conto DARE (Costo da addebitare o Cassa/Banca che riceve)", list(pdc_dict.keys()), key="dare_acc",
                                             index=None, placeholder="Scrivi per cercare il conto")
                importo_dare = col_d.number_input("Importo DARE (€)", min_value=0.01, step=10.0, key="dare_val")

                conto_avere = col_a.selectbox("Conto AVERE (Cassa/Banca da cui si paga o Ricavo)", list(pdc_dict.keys()), key="avere_acc",
                                              index=None, placeholder="Scrivi per cercare il conto")
                importo_avere = col_a.number_input("Importo AVERE (€)", min_value=0.01, step=10.0, key="avere_val")

                if st.form_submit_button("Salva Scrittura in Prima Nota"):
                    if conto_dare is None or conto_avere is None:
                        st.error("Scegli sia il conto DARE sia il conto AVERE.")
                    elif conto_dare == conto_avere:
                        st.error("I conti DARE e AVERE non possono essere identici.")
                    elif round(importo_dare, 2) != round(importo_avere, 2):
                        st.error("Gli importi DARE e AVERE devono essere perfettamente uguali.")
                    else:
                        try:
                            righe_journal = [
                                (int(pdc_dict[conto_dare]), str(causale).strip(), float(importo_dare), 0.0),
                                (int(pdc_dict[conto_avere]), str(causale).strip(), 0.0, float(importo_avere))
                            ]
                            with db_write() as w_conn:
                                post_journal(w_conn, data_reg, num_doc, causale, tipo_att, righe_journal)

                            st.session_state["flash"] = "Scrittura di Prima Nota registrata con successo!"
                            st.rerun()
                        except Exception as ex_pn:
                            st.error(f"Errore durante il salvataggio in Prima Nota: {ex_pn}")

    with st.expander("✏️ Modifica o elimina una registrazione"):
        st.caption("Scegli la registrazione dal numero (colonna «N° reg.» del giornale qui sotto), dalla data o dalla causale. "
                   "Puoi cambiare data, documento, causale, conti e importi, aggiungere righe o toglierne una mettendo a zero "
                   "dare e avere. Il totale DARE deve restare uguale al totale AVERE.")
        df_mov = leggi_df(
            "SELECT m.id, m.data_registrazione, m.numero_documento, m.causale, m.tipo_attivita, COALESCE(SUM(r.dare), 0) AS totale "
            "FROM movimenti_prima_nota m LEFT JOIN righe_prima_nota r ON r.movimento_id = m.id "
            "GROUP BY m.id ORDER BY m.data_registrazione DESC, m.id DESC LIMIT 1000")
        if df_mov.empty:
            st.info("Nessuna registrazione in prima nota.")
        else:
            filtro_mov = st.text_input("Cerca (causale, documento o numero)", key="pn_mod_cerca")
            if filtro_mov.strip():
                f_mov = filtro_mov.strip().lower()
                df_mov = df_mov[df_mov.apply(lambda r: f_mov in f"{r['id']} {r['numero_documento']} {r['causale']}".lower(), axis=1)]
            if df_mov.empty:
                st.warning("Nessuna registrazione trovata.")
            else:
                etichette_mov = {
                    f"N° {r.id} · {pd.to_datetime(r.data_registrazione, errors='coerce').strftime('%d/%m/%Y') if pd.notna(pd.to_datetime(r.data_registrazione, errors='coerce')) else r.data_registrazione}"
                    f" · {r.numero_documento or '—'} · {r.causale} · {solleciti.euro(float(r.totale))}": int(r.id)
                    for r in df_mov.itertuples()}
                mov_sel = etichette_mov[st.selectbox("Registrazione", list(etichette_mov), key="pn_mod_sel")]
                testata = df_mov[df_mov["id"] == mov_sel].iloc[0]
                df_righe_mod = leggi_df(
                    "SELECT r.sottoconto_id, r.descrizione, r.dare, r.avere FROM righe_prima_nota r WHERE r.movimento_id = ? ORDER BY r.id", [mov_sel])
                collegamenti = leggi_df(
                    "SELECT 'apertura' AS tipo, esercizio AS rif FROM aperture_esercizio WHERE movimento_id = ? "
                    "UNION ALL SELECT 'incasso_sponsor', CAST(id AS TEXT) FROM incassi_sponsor WHERE movimento_id = ? "
                    "UNION ALL SELECT 'spesa', CAST(id AS TEXT) FROM fatture_passive WHERE movimento_id = ? "
                    "UNION ALL SELECT 'compenso', CAST(id AS TEXT) FROM compensi_sportivi WHERE movimento_id = ? "
                    "UNION ALL SELECT 'f24', CAST(id AS TEXT) FROM versamenti_f24 WHERE movimento_id = ? "
                    "UNION ALL SELECT 'pagamento_spesa', CAST(id AS TEXT) FROM fatture_passive WHERE movimento_pagamento_id = ? "
                    "UNION ALL SELECT 'ricevuta', numero_ricevuta FROM ricevute_istituzionali WHERE numero_ricevuta = ? AND data_emissione = ? "
                    "UNION ALL SELECT 'fattura', numero_fattura FROM fatture_sponsor_398 WHERE numero_fattura = ? AND data_fattura = ?",
                    [mov_sel, mov_sel, mov_sel, mov_sel, mov_sel, mov_sel, str(testata["numero_documento"]), str(testata["data_registrazione"]),
                     str(testata["numero_documento"]), str(testata["data_registrazione"])])
                tipi_coll = set(collegamenti["tipo"])
                if "apertura" in tipi_coll:
                    st.info("È la scrittura di apertura dell'esercizio: si modifica da «📅 Fine anno» → «📂 Apertura e chiusura esercizio».")
                else:
                    if "ricevuta" in tipi_coll or "fattura" in tipi_coll:
                        st.warning("Questa registrazione è nata da una ricevuta o da una fattura: qui cambi solo la contabilità, "
                                   "il documento resta com'è. Se l'errore è nel documento, correggi anche quello.")
                    if "compenso" in tipi_coll:
                        st.warning("Questa registrazione è collegata a un compenso: se la modifichi, il compenso e il riepilogo annuale non cambiano; "
                                   "se la elimini, viene eliminato anche il compenso.")
                    if "spesa" in tipi_coll or "pagamento_spesa" in tipi_coll:
                        st.warning("Questa registrazione è collegata al registro spese: se la modifichi, l'importo nel registro non cambia; "
                                   "se la elimini, viene eliminata la spesa (o, per un pagamento, la spesa torna «da pagare»).")
                    if "f24" in tipi_coll:
                        st.warning("Questa registrazione è un versamento F24: se la modifichi, i codici tributo nella scheda «🧾 Versamenti F24» "
                                   "non cambiano; se la elimini, viene eliminato anche il versamento.")
                    if "incasso_sponsor" in tipi_coll:
                        st.warning("Questa registrazione è collegata a un incasso da sponsor: se la modifichi, l'importo dell'incasso nella pagina Sponsor "
                                   "non cambia; se la elimini, viene eliminato anche l'incasso.")
                    conti_mod = {row["conto"]: int(row["id"]) for _, row in df_pdc.iterrows()}
                    nomi_per_id = {v: k for k, v in conti_mod.items()}
                    elenco_conti = list(conti_mod)
                    km = f"pn_mod_{mov_sel}_"
                    with st.form(f"modifica_movimento_{mov_sel}"):
                        m1, m2, m3, m4 = st.columns([1, 1, 2, 1])
                        data_m = m1.date_input("Data", value=pd.to_datetime(testata["data_registrazione"]).date(), format="DD/MM/YYYY", key=km + "data")
                        doc_m = m2.text_input("Documento", value=str(testata["numero_documento"] or ""), key=km + "doc")
                        causale_m = m3.text_input("Causale", value=str(testata["causale"] or ""), key=km + "causale")
                        tipi_att = ["ISTITUZIONALE", "COMMERCIALE_398"]
                        att_m = m4.selectbox("Tipo di attività", tipi_att, format_func=ETICHETTE_ATTIVITA.get, index=tipi_att.index(testata["tipo_attivita"]) if testata["tipo_attivita"] in tipi_att else 0,
                                             key=km + "att")
                        righe_input = []
                        esistenti = list(df_righe_mod.itertuples())
                        for i in range(len(esistenti) + 2):
                            r_es = esistenti[i] if i < len(esistenti) else None
                            c1, c2, c3, c4 = st.columns([3, 2, 1, 1])
                            conto_def = nomi_per_id.get(int(r_es.sottoconto_id)) if r_es is not None else None
                            opzioni_c = (["—"] if r_es is None else []) + elenco_conti
                            conto_r = c1.selectbox(f"Conto riga {i + 1}", opzioni_c, index=opzioni_c.index(conto_def) if conto_def in opzioni_c else 0,
                                                   key=f"{km}conto{i}", label_visibility="visible" if i == 0 else "collapsed")
                            desc_r = c2.text_input(f"Descrizione riga {i + 1}", value=str(r_es.descrizione or "") if r_es is not None else "",
                                                   key=f"{km}desc{i}", label_visibility="visible" if i == 0 else "collapsed")
                            dare_r = c3.number_input(f"Dare riga {i + 1} (€)", min_value=0.0, step=10.0, value=float(r_es.dare or 0) if r_es is not None else 0.0,
                                                     key=f"{km}dare{i}", label_visibility="visible" if i == 0 else "collapsed")
                            avere_r = c4.number_input(f"Avere riga {i + 1} (€)", min_value=0.0, step=10.0, value=float(r_es.avere or 0) if r_es is not None else 0.0,
                                                      key=f"{km}avere{i}", label_visibility="visible" if i == 0 else "collapsed")
                            righe_input.append((conto_r, desc_r, dare_r, avere_r))
                        st.caption("Le ultime due righe sono vuote: usale per aggiungere conti. Per togliere una riga metti a zero dare e avere.")
                        if st.form_submit_button("💾 Salva le modifiche", type="primary"):
                            righe_ok = [(conti_mod[c], d, round(float(da), 2), round(float(av), 2))
                                        for c, d, da, av in righe_input if c != "—" and (da > 0 or av > 0)]
                            tot_d = round(sum(r[2] for r in righe_ok), 2)
                            tot_a = round(sum(r[3] for r in righe_ok), 2)
                            if any(c == "—" and (da > 0 or av > 0) for c, _, da, av in righe_input):
                                st.error("Scegli il conto per ogni riga con un importo.")
                            elif any(r[2] > 0 and r[3] > 0 for r in righe_ok):
                                st.error("Una riga può avere un importo in DARE oppure in AVERE, non in entrambi.")
                            elif len(righe_ok) < 2:
                                st.error("Servono almeno due righe con un importo.")
                            elif tot_d != tot_a:
                                st.error(f"La scrittura non è bilanciata: DARE {solleciti.euro(tot_d)}, AVERE {solleciti.euro(tot_a)} (differenza {solleciti.euro(tot_d - tot_a)}).")
                            else:
                                try:
                                    with db_write() as w_conn:
                                        w_conn.execute("UPDATE movimenti_prima_nota SET data_registrazione = ?, numero_documento = ?, causale = ?, tipo_attivita = ? WHERE id = ?",
                                                       [str(data_m), doc_m.strip(), causale_m.strip(), att_m, int(mov_sel)])
                                        w_conn.execute("DELETE FROM righe_prima_nota WHERE movimento_id = ?", [int(mov_sel)])
                                        for acc_id, desc, dare, avere in righe_ok:
                                            w_conn.execute("INSERT INTO righe_prima_nota (movimento_id, sottoconto_id, descrizione, dare, avere) VALUES (?, ?, ?, ?, ?)",
                                                           [int(mov_sel), int(acc_id), str(desc).strip(), dare, avere])
                                    st.session_state["flash"] = f"Registrazione N° {mov_sel} modificata."
                                    st.rerun()
                                except Exception as ex_mod:
                                    st.error(f"Errore durante il salvataggio: {ex_mod}")

                    conferma_del = st.checkbox("Confermo di voler eliminare questa registrazione", key=km + "conferma")
                    if st.button("🗑️ Elimina la registrazione", key=km + "elimina", disabled=not conferma_del):
                        try:
                            with db_write() as w_conn:
                                w_conn.execute("DELETE FROM incassi_sponsor WHERE movimento_id = ?", [int(mov_sel)])
                                # Spesa: se si elimina l'acquisto si elimina la spesa (e l'eventuale pagamento collegato resta da sistemare a mano);
                                # se si elimina il pagamento la spesa torna da pagare
                                w_conn.execute("UPDATE fatture_passive SET data_pagamento = NULL, modalita_pagamento = NULL, movimento_pagamento_id = NULL "
                                               "WHERE movimento_pagamento_id = ? AND movimento_id <> ?", [int(mov_sel), int(mov_sel)])
                                w_conn.execute("DELETE FROM fatture_passive WHERE movimento_id = ?", [int(mov_sel)])
                                w_conn.execute("DELETE FROM compensi_sportivi WHERE movimento_id = ?", [int(mov_sel)])
                                w_conn.execute("DELETE FROM righe_f24 WHERE versamento_id IN (SELECT id FROM versamenti_f24 WHERE movimento_id = ?)", [int(mov_sel)])
                                w_conn.execute("DELETE FROM versamenti_f24 WHERE movimento_id = ?", [int(mov_sel)])
                                w_conn.execute("DELETE FROM righe_prima_nota WHERE movimento_id = ?", [int(mov_sel)])
                                w_conn.execute("DELETE FROM movimenti_prima_nota WHERE id = ?", [int(mov_sel)])
                            st.session_state["flash"] = f"Registrazione N° {mov_sel} eliminata" + (
                                " insieme all'incasso da sponsor collegato." if "incasso_sponsor" in tipi_coll else ".")
                            st.rerun()
                        except Exception as ex_del:
                            st.error(f"Errore durante l'eliminazione: {ex_del}")

    with st.expander("💳 Segna come pagata una spesa da pagare", expanded=True):
        df_dp = leggi_df("SELECT f.id, f.data_doc, f.numero_doc, f.totale, a.denominazione AS fornitore FROM fatture_passive f "
                         "JOIN anagrafiche a ON a.id = f.fornitore_id WHERE f.data_pagamento IS NULL ORDER BY f.data_doc, f.id")
        if df_dp.empty:
            st.info("Non ci sono spese da pagare.")
        else:
            st.caption("Il pagamento chiude il debito verso il fornitore e compare qui sotto come nuova registrazione. Lo stesso pagamento si può registrare anche da «Spese e fornitori».")
            opz_dp = {f"{r.fornitore} · {r.numero_doc or 's.n.'} del {pd.to_datetime(r.data_doc).strftime('%d/%m/%Y')} · {solleciti.euro(float(r.totale))}": int(r.id)
                      for r in df_dp.itertuples()}
            with st.form("pn_paga_spesa"):
                p1, p2, p3 = st.columns([3, 1, 1])
                sel_dp = p1.selectbox("Spesa", list(opz_dp))
                data_dp = p2.date_input("Pagata il", format="DD/MM/YYYY")
                modo_dp = p3.selectbox("Con", list(CONTI_PAGAMENTO_SPESE))
                if st.form_submit_button("✅ Registra il pagamento"):
                    riga_dp = df_dp[df_dp["id"] == opz_dp[sel_dp]].iloc[0]
                    try:
                        with db_write() as w_conn:
                            registra_pagamento_spesa(w_conn, riga_dp, data_dp, modo_dp)
                        st.session_state["flash"] = f"Pagamento a {riga_dp['fornitore']} registrato."
                        st.rerun()
                    except Exception as ex_dp:
                        st.error(f"Errore nella registrazione del pagamento: {ex_dp}")


def apertura_in_lettura(es_sel, apertura_es):
    """L'apertura registrata, senza campi da compilare."""
    if apertura_es.empty:
        st.info(f"L'esercizio {es_sel} non è stato aperto nell'app.")
        return
    st.success(f"L'esercizio {es_sel} è stato aperto ({apertura_es['creata_il'].iloc[0]}).")
    movimento = apertura_es["movimento_id"].iloc[0]
    if pd.notna(movimento):
        st.markdown("##### Scrittura di apertura")
        st.dataframe(leggi_df("SELECT p.codice || ' - ' || p.nome AS 'Conto', r.descrizione AS 'Descrizione', r.dare AS 'Dare (€)', r.avere AS 'Avere (€)' "
                              "FROM righe_prima_nota r JOIN piano_dei_conti p ON p.id = r.sottoconto_id WHERE r.movimento_id = ? ORDER BY r.id", [int(movimento)]),
                     width="stretch", hide_index=True)
    crediti = leggi_df("SELECT a.denominazione AS 'Chi deve ancora pagare', c.importo AS 'Importo (€)', COALESCE(c.descrizione, '') AS 'Descrizione' "
                       "FROM crediti_apertura c JOIN anagrafiche a ON a.id = c.anagrafica_id WHERE c.esercizio = ? ORDER BY a.denominazione", [es_sel])
    if not crediti.empty:
        st.markdown("##### Crediti ancora da incassare all'apertura")
        st.dataframe(crediti, width="stretch", hide_index=True, column_config={"Importo (€)": st.column_config.NumberColumn(format="%.2f")})


def pagina_prima_nota():
    st.subheader("📖 Prima nota e rendiconto")

    # Tre sezioni invece di cinque schede in fila: il lavoro di tutti i giorni, i controlli del mese e quelli di fine anno.
    # Si costruisce solo la sezione scelta, così la pagina si apre più in fretta.
    SEZIONI_PN = {"movimenti": "📒 Movimenti", "mese": "🗓️ Controlli del mese", "anno": "📅 Fine anno"}
    ripristina_scelta("pn_sezione", "movimenti")
    sezione_pn = st.segmented_control("Sezione", list(SEZIONI_PN), format_func=SEZIONI_PN.get, key="pn_sezione",
                                      label_visibility="collapsed") or "movimenti"
    st.session_state["pn_sezione__u"] = sezione_pn
    if sezione_pn == "mese":
        schede_pn_mese = ["🧾 Versamenti F24", "🏦 Controllo estratto conto"]
        scheda_pn_mese = scheda_attiva(schede_pn_mese, "pn_mese_scheda")
    elif sezione_pn == "anno":
        schede_pn_anno = ["🏛️ Rendiconto economico finanziario", "📂 Apertura e chiusura esercizio"]
        scheda_pn_anno = scheda_attiva(schede_pn_anno, "pn_anno_scheda")

    if sezione_pn == "movimenti":
        saldi_liquidi = saldi_conti_prima_del(datetime.date.today() + datetime.timedelta(days=1))
        m_banca, m_cassa, m_paypal = st.columns(3)
        for colonna, etichetta, codice in ((m_banca, "🏦 Banca", "10.01.001"), (m_cassa, "💶 Cassa contanti", "10.01.002"), (m_paypal, "🅿️ PayPal", "10.01.003")):
            colonna.metric(etichetta, solleciti.euro(saldi_liquidi.get(codice, 0.0)))
        st.caption("Saldi in contabilità alla data di oggi, secondo le registrazioni di prima nota.")
        if puo_salvare():
            moduli_prima_nota()

        st.divider()
        conti_filtro =leggi_df("SELECT id, codice || ' - ' || nome AS conto FROM piano_dei_conti WHERE livello = 3 ORDER BY codice")
        scelta_conto = st.selectbox("Mostra solo le registrazioni di un conto", ["Tutti i conti"] + list(conti_filtro["conto"]), key="pn_filtro_conto")
        id_conto_filtro = None if scelta_conto == "Tutti i conti" else int(conti_filtro.loc[conti_filtro["conto"] == scelta_conto, "id"].iloc[0])
        df_pn = leggi_df(
            """
            SELECT m.id as 'N° reg.', m.data_registrazione as Data, m.numero_documento as Doc, m.causale as Causale,
                   m.tipo_attivita as Attività, p.codice || ' - ' || p.nome as Sottoconto,
                   r.dare as 'Dare (€)', r.avere as 'Avere (€)'
            FROM righe_prima_nota r
            JOIN movimenti_prima_nota m ON r.movimento_id = m.id
            JOIN piano_dei_conti p ON r.sottoconto_id = p.id
            WHERE ? IS NULL OR m.id IN (SELECT movimento_id FROM righe_prima_nota WHERE sottoconto_id = ?)
            ORDER BY m.data_registrazione DESC, m.id DESC, r.id ASC LIMIT 1500
            """, [id_conto_filtro, id_conto_filtro])
        coll_sp = leggi_df(
            "SELECT f.movimento_id AS mov, 'Spesa' AS tipo, a.denominazione AS fornitore, f.numero_doc, f.data_pagamento FROM fatture_passive f "
            "JOIN anagrafiche a ON a.id = f.fornitore_id UNION ALL "
            "SELECT f.movimento_pagamento_id, 'Pagamento', a.denominazione, f.numero_doc, f.data_pagamento FROM fatture_passive f "
            "JOIN anagrafiche a ON a.id = f.fornitore_id WHERE f.movimento_pagamento_id IS NOT NULL AND f.movimento_pagamento_id <> f.movimento_id")
        etich_coll = {int(r.mov): f"{r.tipo}: {r.fornitore} · {r.numero_doc or 's.n.'}" + (" · da pagare" if r.tipo == "Spesa" and pd.isna(r.data_pagamento) else "")
                      for r in coll_sp.itertuples() if pd.notna(r.mov)}
        df_pn.insert(4, "Spesa collegata", df_pn["N° reg."].map(etich_coll).fillna(""))
        st.caption("Le registrazioni sono in ordine di data, dalla più recente." + (f" Mostro solo quelle che toccano «{scelta_conto}»." if id_conto_filtro else ""))
        # Vista semplice: una riga per registrazione con i conti movimentati; la partita doppia resta a un clic
        vista_pn = st.segmented_control("Vista del giornale", ["Una riga per registrazione", "Partita doppia (dare e avere)"],
                                        default="Una riga per registrazione", key="pn_vista") or "Una riga per registrazione"
        if vista_pn.startswith("Partita") or df_pn.empty:
            st.dataframe(df_pn, width="stretch", hide_index=True)
        else:
            conti_lato = lambda g, col: " + ".join(g.loc[g[col] > 0, "Sottoconto"].str.split(" - ", n=1).str[-1])
            st.dataframe(pd.DataFrame([{
                "N° reg.": n, "Data": pd.to_datetime(g["Data"].iloc[0], errors="coerce").strftime("%d/%m/%Y"), "Doc": g["Doc"].iloc[0],
                "Causale": g["Causale"].iloc[0], "Spesa collegata": g["Spesa collegata"].iloc[0], "Importo (€)": round(float(g["Dare (€)"].sum()), 2),
                "Va a (dare)": conti_lato(g, "Dare (€)"), "Viene da (avere)": conti_lato(g, "Avere (€)")}
                for n, g in df_pn.groupby("N° reg.", sort=False)]), width="stretch", hide_index=True)

    if sezione_pn == "anno":
        if scheda_pn_anno == schede_pn_anno[0]:
            st.markdown("### 🏛️ Rendiconto Economico-Finanziario dell'Esercizio")
            mese_ini_rend = mese_inizio_esercizio()
            date_pn = leggi_df("SELECT DISTINCT data_registrazione FROM movimenti_prima_nota WHERE data_registrazione IS NOT NULL")
            periodi_rend = {esercizio_corrente()[2]: esercizio_corrente()[:2]}
            for d in pd.to_datetime(date_pn["data_registrazione"], errors="coerce").dropna():
                ini_r, fin_r, etich_r = esercizio.periodo_esercizio(d.date(), mese_ini_rend)
                periodi_rend.setdefault(etich_r, (ini_r, fin_r))
            anno_rend = st.selectbox("Esercizio", sorted(periodi_rend, reverse=True))
            ini_rend, fin_rend = periodi_rend[anno_rend]
            st.caption(f"Dal {ini_rend.strftime('%d/%m/%Y')} al {fin_rend.strftime('%d/%m/%Y')}.")
            df_rend = leggi_df(
                """
                SELECT p.id AS id_conto, p.tipo, p.codice, p.nome,
                       COALESCE(SUM(x.dare), 0.0) as Tot_Dare, COALESCE(SUM(x.avere), 0.0) as Tot_Avere
                FROM piano_dei_conti p
                LEFT JOIN (
                    SELECT r.sottoconto_id, r.dare, r.avere
                    FROM righe_prima_nota r
                    JOIN movimenti_prima_nota m ON m.id = r.movimento_id
                    WHERE m.data_registrazione BETWEEN ? AND ?
                ) x ON p.id = x.sottoconto_id
                WHERE p.livello = 3 AND p.tipo IN ('COSTO', 'RICAVO')
                GROUP BY p.id, p.tipo, p.codice, p.nome
                HAVING COALESCE(SUM(x.dare), 0.0) > 0 OR COALESCE(SUM(x.avere), 0.0) > 0
                ORDER BY p.codice
                """, [str(ini_rend), str(fin_rend)])
            tot_costi = float((df_rend.loc[df_rend["tipo"] == "COSTO", "Tot_Dare"] - df_rend.loc[df_rend["tipo"] == "COSTO", "Tot_Avere"]).sum())
            tot_ricavi = float((df_rend.loc[df_rend["tipo"] == "RICAVO", "Tot_Avere"] - df_rend.loc[df_rend["tipo"] == "RICAVO", "Tot_Dare"]).sum())
            r1, r2, r3 = st.columns(3)
            r1.metric(f"Ricavi {anno_rend}", solleciti.euro(tot_ricavi))
            r2.metric(f"Costi {anno_rend}", solleciti.euro(tot_costi))
            r3.metric("Avanzo / Disavanzo", solleciti.euro(tot_ricavi - tot_costi))
            # Ricavi e costi in due tabelle, con l'importo netto di ogni conto (codici e totali dare/avere solo nel PDF e nella prima nota)
            t_ric, t_cos = st.columns(2)
            for colonna, tipo_r, titolo_r, segno_r in ((t_ric, "RICAVO", "Ricavi", -1), (t_cos, "COSTO", "Costi", 1)):
                parte = df_rend[df_rend["tipo"] == tipo_r]
                colonna.markdown(f"**{titolo_r}**")
                if parte.empty:
                    colonna.caption("Nessun importo nell'esercizio.")
                    continue
                colonna.dataframe(pd.DataFrame({"Conto": parte["nome"], "Codice": parte["codice"],
                                                "Importo (€)": (segno_r * (parte["Tot_Dare"] - parte["Tot_Avere"])).round(2)}),
                                  width="stretch", hide_index=True,
                                  column_config={"Importo (€)": st.column_config.NumberColumn(format="%.2f")})

            if not df_rend.empty:
                with st.expander("🔎 Apri il mastrino di un conto (le registrazioni che lo compongono)"):
                    conti_m = {f"{r['codice']} - {r['nome']}": (int(r["id_conto"]), r["tipo"]) for _, r in df_rend.iterrows()}
                    conto_m = st.selectbox("Conto", list(conti_m), key=f"mastrino_{anno_rend}")
                    id_m, tipo_m = conti_m[conto_m]
                    df_mast = leggi_df(
                        """SELECT m.id AS mov, m.data_registrazione AS Data, m.numero_documento AS Documento, m.causale AS Causale,
                                  r.descrizione AS Descrizione, r.dare, r.avere
                           FROM righe_prima_nota r JOIN movimenti_prima_nota m ON m.id = r.movimento_id
                           WHERE r.sottoconto_id = ? AND m.data_registrazione BETWEEN ? AND ?
                           ORDER BY m.data_registrazione, m.id, r.id""", [id_m, str(ini_rend), str(fin_rend)])
                    segno_m = 1 if tipo_m == "COSTO" else -1
                    df_mast["Importo (€)"] = (segno_m * (df_mast["dare"] - df_mast["avere"])).round(2)
                    df_mast["Progressivo (€)"] = df_mast["Importo (€)"].cumsum().round(2)
                    st.metric(f"Totale {conto_m}", solleciti.euro(df_mast['Importo (€)'].sum()))
                    st.dataframe(df_mast.rename(columns={"mov": "N° reg."}).drop(columns=["dare", "avere"]), width="stretch", hide_index=True,
                                 column_config={"Importo (€)": st.column_config.NumberColumn(format="%.2f"),
                                                "Progressivo (€)": st.column_config.NumberColumn(format="%.2f")})
                    st.caption("Il «N° reg.» è quello della Prima nota → Movimenti"
                               + (": lì puoi correggere la registrazione. " if puo_salvare() else ". ")
                               + "Un importo negativo è uno storno o una rettifica.")

            st.markdown("**📄 Rendiconto per l'assemblea dei soci**")
            st.caption("PDF con rendiconto economico (a confronto con l'esercizio precedente e con il preventivo, se impostato), "
                       "disponibilità liquide e situazione patrimoniale a fine esercizio, e spazio per firme e data di approvazione.")
            if st.button(f"Prepara il PDF del rendiconto {anno_rend}", key=f"rend_pdf_{anno_rend}"):
                try:
                    ini_pr, fin_pr, etich_pr = esercizio.esercizio_precedente(ini_rend, mese_ini_rend)
                    df_prev_pdf = leggi_df("SELECT codice_conto, importo FROM preventivi WHERE esercizio = ?", [anno_rend])
                    st.session_state["rend_pdf"] = (anno_rend, rendiconto_pdf.genera(
                        NOME_SOCIETA, anno_rend, ini_rend, fin_rend,
                        leggi_df("SELECT codice, nome, tipo, livello FROM piano_dei_conti"),
                        preventivo.consuntivo(movimenti_costi_ricavi(ini_rend, fin_rend)),
                        preventivo.consuntivo(movimenti_costi_ricavi(ini_pr, fin_pr)), etich_pr,
                        {r.codice_conto: float(r.importo) for r in df_prev_pdf.itertuples()} if not df_prev_pdf.empty else None,
                        saldi_conti_prima_del(ini_rend), saldi_conti_prima_del(fin_rend + datetime.timedelta(days=1))))
                except Exception as ex_pdf:
                    st.error(f"Errore nella preparazione del PDF: {ex_pdf}")
            if st.session_state.get("rend_pdf", (None,))[0] == anno_rend:
                st.download_button(f"📥 Scarica il rendiconto {anno_rend} (PDF)", st.session_state["rend_pdf"][1],
                                   file_name=f"rendiconto_{anno_rend.replace('/', '-')}.pdf", mime="application/pdf")

    if sezione_pn == "anno":
        if scheda_pn_anno == schede_pn_anno[1]:
            st.markdown("### 📂 Esercizio sociale e apertura dei conti")
            mese_ini = mese_inizio_esercizio()
            if puo_salvare():
                c_es1, c_es2 = st.columns([2, 1])
                nuovo_mese = c_es1.selectbox(
                    "L'esercizio sociale inizia a", esercizio.MESI, index=mese_ini - 1,
                    help="Gennaio = anno solare (1/1-31/12). Luglio = stagione sportiva (1/7-30/6).")
                if esercizio.MESI.index(nuovo_mese) + 1 != mese_ini and leggi_df("SELECT COUNT(*) AS n FROM aperture_esercizio")["n"].iloc[0]:
                    st.warning("Ci sono aperture già registrate: se cambi l'inizio dell'esercizio vanno eliminate e rifatte per i nuovi periodi.")
                if esercizio.MESI.index(nuovo_mese) + 1 != mese_ini and c_es2.button("💾 Salva inizio esercizio"):
                    with db_write() as w_conn:
                        w_conn.execute(
                            "INSERT INTO impostazioni (chiave, valore) VALUES ('mese_inizio_esercizio', ?) "
                            "ON CONFLICT(chiave) DO UPDATE SET valore = excluded.valore",
                            [str(esercizio.MESI.index(nuovo_mese) + 1)])
                    st.session_state["flash"] = f"Esercizio sociale impostato con inizio a {nuovo_mese}."
                    st.rerun()
            else:
                st.caption(f"L'esercizio sociale inizia a {esercizio.MESI[mese_ini - 1].lower()}.")

            # Esercizi selezionabili: il precedente, quello in corso, il successivo e quelli già aperti
            oggi = datetime.date.today()
            periodi = {}
            for d in (oggi - datetime.timedelta(days=365), oggi, oggi + datetime.timedelta(days=365)):
                ini, fin, etich = esercizio.periodo_esercizio(d, mese_ini)
                periodi[etich] = (ini, fin)
            df_aperture = leggi_df("SELECT esercizio, data_apertura, movimento_id, creata_il FROM aperture_esercizio")
            for r in df_aperture.itertuples():
                ini, fin, etich = esercizio.periodo_esercizio(datetime.date.fromisoformat(r.data_apertura), mese_ini)
                periodi.setdefault(etich, (ini, fin))
            etich_corrente = esercizio.periodo_esercizio(oggi, mese_ini)[2]
            elenco_es = sorted(periodi, reverse=True)
            es_sel = st.selectbox("Esercizio da aprire" if puo_salvare() else "Esercizio", elenco_es, index=elenco_es.index(etich_corrente))
            ini_es, fin_es = periodi[es_sel]
            ini_prec, fin_prec, etich_prec = esercizio.esercizio_precedente(ini_es, mese_ini)
            st.caption(f"Esercizio {es_sel}: dal {ini_es.strftime('%d/%m/%Y')} al {fin_es.strftime('%d/%m/%Y')}."
                       + (f" La scrittura di apertura viene registrata in prima nota il {ini_es.strftime('%d/%m/%Y')}." if puo_salvare() else ""))

            apertura_es = df_aperture[df_aperture["esercizio"] == es_sel]
            if not puo_salvare():
                apertura_in_lettura(es_sel, apertura_es)
            else:
                if not apertura_es.empty:
                    st.success(f"L'esercizio {es_sel} è già stato aperto ({apertura_es['creata_il'].iloc[0]}). Puoi correggere i valori e salvare di nuovo.")
                # I saldi si sommano su tutta la prima nota: se ci sono già registrazioni precedenti, i saldi di partenza
                # esistono già e un'apertura li conterebbe due volte (l'apertura serve solo per il primo esercizio gestito nell'app)
                n_prec_ap = leggi_df("SELECT COUNT(*) AS n FROM movimenti_prima_nota WHERE data_registrazione < ? AND id NOT IN "
                                     "(SELECT movimento_id FROM aperture_esercizio WHERE movimento_id IS NOT NULL AND esercizio = ?)",
                                     [str(ini_es), es_sel])["n"].iloc[0]
                apertura_bloccata = bool(n_prec_ap) and apertura_es.empty
                if apertura_bloccata:
                    st.warning(f"In prima nota ci sono già {int(n_prec_ap)} registrazioni prima del {ini_es.strftime('%d/%m/%Y')}: "
                               "i saldi di partenza di banca, PayPal, cassa e debiti risultano già da quelle. "
                               "Un'apertura li conterebbe due volte, quindi qui non si può salvare.")

                persone = leggi_df("SELECT id, denominazione FROM anagrafiche WHERE tipo IN ('SOCIO_CALCIATORE', 'ALTRO') ORDER BY denominazione")
                sponsor = leggi_df("SELECT id, denominazione FROM anagrafiche WHERE tipo = 'SPONSOR' ORDER BY denominazione")
                nomi = {int(r.id): r.denominazione for r in pd.concat([persone, sponsor]).itertuples()}
                ka = f"ap_{es_sel}_"

                def imposta_valori(saldi, crediti):
                    """Mette nei campi i saldi per conto e i crediti per persona/sponsor."""
                    for codice, _, lato in esercizio.CONTI_APERTURA:
                        saldo = saldi.get(codice, 0.0)
                        st.session_state[ka + codice] = float(saldo if lato == "DARE" else -saldo)
                    for tipo in ("SOCIO", "SPONSOR"):
                        righe_tipo = [c for c in crediti if c["tipo"] == tipo and c["importo"] and int(c["anagrafica_id"]) in nomi]
                        st.session_state[ka + tipo] = [c["anagrafica_id"] for c in righe_tipo]
                        for c in righe_tipo:
                            st.session_state[f"{ka}{tipo}_{c['anagrafica_id']}"] = float(c["importo"])
                            st.session_state[f"{ka}{tipo}_d_{c['anagrafica_id']}"] = c.get("descrizione") or ""

                # Primo caricamento: valori dell'apertura già salvata
                if ka + "caricato" not in st.session_state:
                    if not apertura_es.empty:
                        righe_ap = leggi_df(
                            "SELECT p.codice, r.dare - r.avere AS saldo FROM righe_prima_nota r JOIN piano_dei_conti p ON p.id = r.sottoconto_id WHERE r.movimento_id = ?",
                            [int(apertura_es["movimento_id"].iloc[0])])
                        crediti_sal = leggi_df("SELECT anagrafica_id, tipo, importo, descrizione FROM crediti_apertura WHERE esercizio = ?", [es_sel])
                        imposta_valori({r.codice: float(r.saldo) for r in righe_ap.itertuples()},
                                       [{k: valore_pulito(v) for k, v in c.items()} for c in crediti_sal.to_dict("records")])
                    st.session_state[ka + "caricato"] = True

                if st.button(f"📥 Proponi i saldi di chiusura dell'esercizio {etich_prec}",
                             help="Riprende dalla prima nota i saldi di banca, PayPal, cassa e debiti a fine esercizio precedente, "
                                  "e i crediti ancora da incassare da soci e sponsor."):
                    crediti_prop = []
                    for tipo in ("SOCIO", "SPONSOR"):
                        df_res = crediti_residui(etich_prec, ini_prec, fin_prec, tipo)
                        crediti_prop += [{"anagrafica_id": int(r.anagrafica_id), "tipo": tipo, "importo": float(r.residuo),
                                          "descrizione": f"Residuo esercizio {etich_prec}"} for r in df_res.itertuples() if r.residuo > 0]
                    imposta_valori(saldi_conti_prima_del(ini_es), crediti_prop)
                    st.info("Valori proposti dalla chiusura dell'esercizio precedente: controllali e salva.")

                st.markdown("##### Saldi iniziali")
                valori_saldi = {}
                col_saldi = st.columns(3)
                for i, (codice, etichetta, lato) in enumerate(esercizio.CONTI_APERTURA):
                    valori_saldi[codice] = col_saldi[i % 3].number_input(
                        f"{etichetta} (€)", step=10.0, format="%.2f", key=ka + codice,
                        help="Saldo a debito: scrivilo con il segno meno." if codice == "10.01.001" else None)
                # Ogni campo è scritto dal suo lato naturale (attività e debiti in positivo): righe_apertura li mette in dare o in avere
                saldi_scrittura = valori_saldi

                crediti_inseriti = []
                for tipo, titolo, elenco in (("SOCIO", "Quote ancora da incassare dai soci", persone),
                                             ("SPONSOR", "Sponsorizzazioni non ancora saldate", sponsor)):
                    st.markdown(f"##### {titolo}")
                    if elenco.empty:
                        st.caption("Nessuna anagrafica di questo tipo.")
                        continue
                    scelti = st.multiselect("Chi deve ancora pagare", [int(x) for x in elenco["id"]], format_func=lambda x: nomi.get(x, str(x)),
                                            key=ka + tipo, placeholder="Scrivi il nome per cercare o scegli dall'elenco")
                    for aid in scelti:
                        cc = st.columns([3, 1, 3])
                        cc[0].markdown(f"**{nomi.get(aid, aid)}**")
                        imp = cc[1].number_input("Importo €", min_value=0.0, step=10.0, format="%.2f", key=f"{ka}{tipo}_{aid}", label_visibility="collapsed")
                        descr = cc[2].text_input("Descrizione", key=f"{ka}{tipo}_d_{aid}", placeholder="es. quota stagione precedente / fattura n.",
                                                 label_visibility="collapsed")
                        if imp:
                            crediti_inseriti.append({"anagrafica_id": aid, "tipo": tipo, "importo": round(imp, 2), "descrizione": descr.strip()})

                tot_soci = round(sum(c["importo"] for c in crediti_inseriti if c["tipo"] == "SOCIO"), 2)
                tot_sponsor = round(sum(c["importo"] for c in crediti_inseriti if c["tipo"] == "SPONSOR"), 2)
                righe_ap, netto = esercizio.righe_apertura(saldi_scrittura, tot_soci, tot_sponsor)

                st.markdown("##### Riepilogo")
                m1, m2, m3 = st.columns(3)
                m1.metric("Crediti verso soci", solleciti.euro(tot_soci))
                m2.metric("Crediti verso sponsor", solleciti.euro(tot_sponsor))
                m3.metric("Patrimonio netto di apertura", solleciti.euro(netto))
                if righe_ap:
                    st.dataframe(pd.DataFrame(righe_ap, columns=["Conto", "Descrizione", "Dare (€)", "Avere (€)"]), width="stretch", hide_index=True)

                if st.button(f"💾 Salva apertura esercizio {es_sel}", type="primary", disabled=not righe_ap or apertura_bloccata, key=ka + "salva"):
                    try:
                        with db_write() as w_conn:
                            if not apertura_es.empty:
                                vecchio = apertura_es["movimento_id"].iloc[0]
                                if pd.notna(vecchio):
                                    w_conn.execute("DELETE FROM righe_prima_nota WHERE movimento_id = ?", [int(vecchio)])
                                    w_conn.execute("DELETE FROM movimenti_prima_nota WHERE id = ?", [int(vecchio)])
                                w_conn.execute("DELETE FROM crediti_apertura WHERE esercizio = ?", [es_sel])
                                w_conn.execute("DELETE FROM aperture_esercizio WHERE esercizio = ?", [es_sel])
                            righe_journal = [(get_conto_id(w_conn, cod), descr, dare, avere) for cod, descr, dare, avere in righe_ap]
                            mov_id = post_journal(w_conn, ini_es, f"APERTURA {es_sel}", f"Apertura esercizio {es_sel}", "ISTITUZIONALE", righe_journal)
                            w_conn.execute(
                                "INSERT INTO aperture_esercizio (esercizio, data_apertura, movimento_id, creata_il) VALUES (?, ?, ?, ?)",
                                [es_sel, str(ini_es), mov_id, datetime.datetime.now().strftime("%d/%m/%Y %H:%M")])
                            for c in crediti_inseriti:
                                w_conn.execute(
                                    "INSERT INTO crediti_apertura (esercizio, anagrafica_id, tipo, importo, descrizione) VALUES (?, ?, ?, ?, ?)",
                                    [es_sel, int(c["anagrafica_id"]), c["tipo"], float(c["importo"]), c["descrizione"] or None])
                        st.session_state["flash"] = f"Apertura dell'esercizio {es_sel} registrata in prima nota."
                        st.rerun()
                    except Exception as ex_ap:
                        st.error(f"Errore nel salvataggio dell'apertura: nessuna modifica è stata salvata. Dettaglio: {ex_ap}")

                if not apertura_es.empty:
                    with st.expander("🗑️ Elimina apertura"):
                        conferma_ap = st.checkbox("Confermo l'eliminazione della scrittura di apertura", key=ka + "conf_del")
                        if st.button("Elimina apertura", disabled=not conferma_ap, key=ka + "del"):
                            with db_write() as w_conn:
                                vecchio = apertura_es["movimento_id"].iloc[0]
                                if pd.notna(vecchio):
                                    w_conn.execute("DELETE FROM righe_prima_nota WHERE movimento_id = ?", [int(vecchio)])
                                    w_conn.execute("DELETE FROM movimenti_prima_nota WHERE id = ?", [int(vecchio)])
                                w_conn.execute("DELETE FROM crediti_apertura WHERE esercizio = ?", [es_sel])
                                w_conn.execute("DELETE FROM aperture_esercizio WHERE esercizio = ?", [es_sel])
                            for chiave in [c for c in st.session_state if str(c).startswith(ka)]:
                                del st.session_state[chiave]
                            st.session_state["flash"] = f"Apertura dell'esercizio {es_sel} eliminata."
                            st.rerun()

            st.divider()
            st.markdown("### 🔒 Chiusura dell'esercizio")
            st.caption("Dopo l'approvazione del rendiconto in assemblea l'esercizio si chiude: resta consultabile (giornale, rendiconto, PDF, "
                       "esportazioni), ma non si possono più registrare, modificare o eliminare movimenti con data in quel periodo, "
                       "da nessuna pagina. Chiude e riapre solo l'amministratore; ogni chiusura e riapertura resta nel registro attività.")
            df_chiusi = leggi_df("SELECT esercizio, data_inizio, data_fine, chiuso_il, chiuso_da, note FROM esercizi_chiusi ORDER BY data_inizio DESC")
            if df_chiusi.empty:
                st.info("Nessun esercizio chiuso.")
            else:
                st.dataframe(pd.DataFrame({
                    "Esercizio": df_chiusi["esercizio"],
                    "Periodo": [f"{datetime.date.fromisoformat(a):%d/%m/%Y} – {datetime.date.fromisoformat(b):%d/%m/%Y}"
                                for a, b in zip(df_chiusi["data_inizio"], df_chiusi["data_fine"])],
                    "Chiuso il": df_chiusi["chiuso_il"].fillna(""), "Da": df_chiusi["chiuso_da"].fillna(""),
                    "Approvazione": df_chiusi["note"].fillna("")}), width="stretch", hide_index=True)
            if utente_corrente()["ruolo"] != "ADMIN":
                st.caption("Solo l'amministratore può chiudere o riaprire un esercizio.")
            else:
                chiusi = set(df_chiusi["esercizio"])
                periodi_ch = dict(periodi)
                for r in df_chiusi.itertuples():  # anche gli esercizi chiusi più vecchi, per poterli riaprire
                    periodi_ch.setdefault(r.esercizio, (datetime.date.fromisoformat(r.data_inizio), datetime.date.fromisoformat(r.data_fine)))
                elenco_ch = sorted(periodi_ch, reverse=True)
                # Di norma si chiude l'esercizio prima di quello in corso
                prec_ch = esercizio.esercizio_precedente(periodi[etich_corrente][0], mese_ini)[2]
                es_ch = st.selectbox("Esercizio da chiudere o riaprire", elenco_ch, index=elenco_ch.index(prec_ch) if prec_ch in elenco_ch else 0, key="es_chiusura")
                ini_ch, fin_ch = periodi_ch[es_ch]
                if es_ch not in chiusi:
                    with st.form("chiudi_esercizio", clear_on_submit=True):
                        st.markdown(f"Chiudi l'esercizio **{es_ch}** (dal {ini_ch:%d/%m/%Y} al {fin_ch:%d/%m/%Y})")
                        appr_ch = st.text_input("Approvazione del rendiconto", placeholder="es. assemblea dei soci del gg/mm/aaaa")
                        conf_ch = st.checkbox("Confermo: il rendiconto è approvato e i movimenti del periodo non vanno più cambiati")
                        if st.form_submit_button("🔒 Chiudi l'esercizio", type="primary"):
                            if not conf_ch:
                                st.error("Spunta la conferma per chiudere l'esercizio.")
                            else:
                                with db_write() as w_conn:
                                    w_conn.execute("INSERT INTO esercizi_chiusi (esercizio, data_inizio, data_fine, chiuso_il, chiuso_da, note) "
                                                   "VALUES (?, ?, ?, ?, ?, ?)",
                                                   [es_ch, str(ini_ch), str(fin_ch), datetime.datetime.now().strftime("%d/%m/%Y %H:%M"),
                                                    etichetta_utente(utente_corrente()), appr_ch.strip() or None])
                                st.session_state["flash"] = f"Esercizio {es_ch} chiuso: i suoi movimenti non si possono più modificare."
                                st.rerun()
                else:
                    with st.form("riapri_esercizio", clear_on_submit=True):
                        st.markdown(f"L'esercizio **{es_ch}** è chiuso. Riaprilo solo per correggere un errore, poi richiudilo.")
                        motivo_ch = st.text_input("Motivo della riapertura")
                        if st.form_submit_button("🔓 Riapri l'esercizio"):
                            if not motivo_ch.strip():
                                st.error("Scrivi il motivo della riapertura: resta nel registro attività.")
                            else:
                                with db_write() as w_conn:
                                    w_conn.execute("DELETE FROM esercizi_chiusi WHERE esercizio = ?", [es_ch])
                                    utenti.annota(w_conn, etichetta_utente(utente_corrente()), pagina_corrente(),
                                                  f"esercizio {es_ch} riaperto: {motivo_ch.strip()}")
                                st.session_state["flash"] = f"Esercizio {es_ch} riaperto."
                                st.rerun()

    if sezione_pn == "mese":
        if scheda_pn_mese == schede_pn_mese[0]:
            st.markdown("### 🧾 Versamenti con modello F24")
            if puo_salvare():
                st.caption("Scrivi i codici tributo e gli importi come sulla quietanza dell'F24: l'app registra ogni importo sul conto giusto. "
                           "IVA trimestrale (6031-6034) del regime 398: si versa la metà dell'IVA delle fatture, l'altra metà è la detrazione forfettaria, "
                           "che l'app registra da sola chiudendo tutto il debito IVA.")
                with st.form("nuovo_f24", clear_on_submit=True):
                    f1, f2 = st.columns(2)
                    data_f24 = f1.date_input("Data del versamento", format="DD/MM/YYYY")
                    pag_f24 = f2.selectbox("Pagato con", ["BONIFICO", "PAYPAL", "CONTANTI"], format_func=lambda x: {"BONIFICO": "Banca"}.get(x, x.capitalize()))
                    vuote = pd.DataFrame({"Codice tributo": pd.Series([None] * 3, dtype="object"), "Anno o periodo": pd.Series([""] * 3, dtype="object"),
                                          "Importo (€)": pd.Series([0.0] * 3, dtype="float")})
                    righe_f24_ed = st.data_editor(vuote, num_rows="dynamic", width="stretch", hide_index=True, key="f24_righe", column_config={
                        "Codice tributo": st.column_config.SelectboxColumn(options=[f24.etichetta(c) for c in f24.CODICI_TRIBUTO], width="large"),
                        "Anno o periodo": st.column_config.TextColumn(help="Come sull'F24, es. 2026 oppure 3° trimestre 2026"),
                        "Importo (€)": st.column_config.NumberColumn(min_value=0.0, step=0.01, format="%.2f")})
                    detr_f24 = st.checkbox("IVA trimestrale con detrazione forfettaria del regime 398", value=True,
                                           help="Togli la spunta solo se l'IVA versata non è quella del regime 398.")
                    note_f24 = st.text_input("Note (facoltative)")
                    if st.form_submit_button("💾 Registra l'F24", type="primary"):
                        righe_ok = [(str(r["Codice tributo"]).split(" - ")[0], str(r["Anno o periodo"] or "").strip(), round(float(r["Importo (€)"] or 0), 2))
                                    for _, r in righe_f24_ed.iterrows() if r["Codice tributo"] and float(r["Importo (€)"] or 0) > 0]
                        if not righe_ok:
                            st.error("Inserisci almeno un codice tributo con il suo importo.")
                        else:
                            conto_pag_f24 = {"BONIFICO": "10.01.001", "PAYPAL": "10.01.003"}.get(pag_f24, "10.01.002")
                            scrittura_f24 = f24.righe_scrittura(righe_ok, conto_pag_f24, detr_f24)
                            totale_f24 = round(sum(r[2] for r in righe_ok), 2)
                            try:
                                with db_write() as w_conn:
                                    righe_j = [(get_conto_id(w_conn, cod), descr, dare, avere) for cod, descr, dare, avere in scrittura_f24]
                                    mov_f24 = post_journal(w_conn, data_f24, "F24", "Versamento F24 " + ", ".join(sorted({r[0] for r in righe_ok})),
                                                           "ISTITUZIONALE", righe_j)
                                    vid = w_conn.execute("INSERT INTO versamenti_f24 (data, modalita_pagamento, totale, note, movimento_id) VALUES (?, ?, ?, ?, ?)",
                                                         [str(data_f24), pag_f24, totale_f24, note_f24.strip() or None, mov_f24]).lastrowid
                                    for cod, per, imp in righe_ok:
                                        w_conn.execute("INSERT INTO righe_f24 (versamento_id, codice_tributo, periodo, importo) VALUES (?, ?, ?, ?)", [vid, cod, per or None, imp])
                                st.session_state["flash"] = f"F24 del {data_f24.strftime('%d/%m/%Y')} di {solleciti.euro(totale_f24)} registrato in prima nota."
                                st.rerun()
                            except Exception as ex_f24:
                                st.error(f"F24 non registrato: {ex_f24}")

            df_f24 = leggi_df(
                "SELECT v.id, v.data, v.modalita_pagamento, r.codice_tributo, r.periodo, r.importo, v.note "
                "FROM versamenti_f24 v JOIN righe_f24 r ON r.versamento_id = v.id ORDER BY v.data DESC, v.id DESC, r.id")
            if df_f24.empty:
                st.info("Nessun F24 registrato.")
            else:
                st.markdown("##### Registro degli F24")
                st.dataframe(pd.DataFrame({
                    "Data": pd.to_datetime(df_f24["data"]).dt.strftime("%d/%m/%Y"),
                    "Codice tributo": [f24.etichetta(c) if c in f24.CODICI_TRIBUTO else c for c in df_f24["codice_tributo"]],
                    "Periodo": df_f24["periodo"].fillna(""), "Importo (€)": df_f24["importo"],
                    "Pagato con": df_f24["modalita_pagamento"].fillna(""), "Note": df_f24["note"].fillna("")}), width="stretch", hide_index=True)
                if puo_salvare():
                    st.caption("Per correggere o eliminare un F24 usa «Modifica o elimina una registrazione» nel giornale di prima nota.")

    if sezione_pn == "mese":
        if scheda_pn_mese == schede_pn_mese[1]:
            st.markdown("### 🏦 Controllo dell'estratto conto")
            st.caption("Carica l'estratto scaricato dalla banca (Excel «Lista movimenti») o da PayPal (rapporto delle attività in CSV): "
                       "l'app lo confronta con la prima nota e mostra cosa manca da una parte o dall'altra. Il file non viene salvato.")
            file_ec = st.file_uploader("Estratto conto", type=["xlsx", "xls", "csv"], key="estratto_conto")
            mov_ec = None
            if file_ec is not None:
                try:
                    mov_ec, info_ec = estratti.leggi(file_ec.name, file_ec.getvalue())
                except Exception as ex_ec:
                    st.error(f"Estratto non letto: {ex_ec}")
            if mov_ec is not None:
                conti_ec = {"10.01.001": "Banca", "10.01.003": "PayPal", "10.01.002": "Cassa"}
                conto_ec = st.selectbox("Conto della prima nota da controllare", list(conti_ec), index=1 if info_ec["tipo"] == "PAYPAL" else 0,
                                        format_func=lambda c: f"{c} - {conti_ec[c]}")
                dal_ec, al_ec = info_ec["dal"], info_ec["al"]
                reg_ec = leggi_df(
                    """
                    SELECT r.id AS riga_id, m.data_registrazione AS Data, m.causale AS Causale, ROUND(r.dare - r.avere, 2) AS Importo
                    FROM righe_prima_nota r
                    JOIN movimenti_prima_nota m ON m.id = r.movimento_id
                    JOIN piano_dei_conti p ON p.id = r.sottoconto_id
                    WHERE p.codice = ? AND m.data_registrazione BETWEEN ? AND ?
                      AND m.id NOT IN (SELECT movimento_id FROM aperture_esercizio WHERE movimento_id IS NOT NULL)
                    ORDER BY m.data_registrazione, r.id
                    """, [conto_ec, str(dal_ec), str(al_ec)])
                abbinati_ec, non_trovate_ec = estratti.abbina(mov_ec, reg_ec)
                mancanti_ec = abbinati_ec[abbinati_ec["riga_id"].isna()].reset_index(drop=True)
                saldo_cont_ec = round(saldi_conti_prima_del(al_ec + datetime.timedelta(days=1)).get(conto_ec, 0.0), 2)
                saldo_file_ec = info_ec.get("saldo_finale")

                s1, s2, s3 = st.columns(3)
                s1.metric(f"Saldo dell'estratto al {al_ec:%d/%m/%Y}", solleciti.euro(saldo_file_ec) if saldo_file_ec is not None else "da completare")
                s2.metric("Saldo in contabilità", solleciti.euro(saldo_cont_ec))
                if saldo_file_ec is not None:
                    s3.metric("Differenza", solleciti.euro(saldo_cont_ec - saldo_file_ec))
                st.caption(f"Periodo dal {dal_ec:%d/%m/%Y} al {al_ec:%d/%m/%Y}: {len(abbinati_ec)} movimenti nell'estratto, "
                           f"{len(abbinati_ec) - len(mancanti_ec)} trovati in prima nota (stesso importo, entro {estratti.GIORNI_TOLLERANZA} giorni). "
                           "I pagamenti PayPal restituiti si annullano con il loro rimborso; la commissione trattenuta resta.")
                if mancanti_ec.empty and non_trovate_ec.empty and saldo_file_ec is not None and abs(saldo_cont_ec - saldo_file_ec) < 0.005:
                    st.success("L'estratto e la prima nota coincidono.")

                if not mancanti_ec.empty:
                    st.markdown(f"##### Movimenti dell'estratto non registrati ({len(mancanti_ec)})")
                    if not puo_salvare():
                        st.dataframe(pd.DataFrame({"Data": pd.to_datetime(mancanti_ec["Data"]).dt.strftime("%d/%m/%Y"),
                                                   "Importo (€)": mancanti_ec["Importo"], "Descrizione": mancanti_ec["Descrizione"]}),
                                     width="stretch", hide_index=True, column_config={"Importo (€)": st.column_config.NumberColumn(format="%.2f")})
                    else:
                        conti_reg_ec = leggi_df("SELECT codice || ' - ' || nome AS conto FROM piano_dei_conti "
                                                "WHERE livello = 3 AND tipo IN ('COSTO', 'RICAVO') ORDER BY codice")["conto"].tolist()
                        conto_comm_ec = next((c for c in conti_reg_ec if c.startswith("40.02.003")), None)
                        commissioni_ec = [estratti.e_commissione(d) for d in mancanti_ec["Descrizione"]]
                        ed_ec = st.data_editor(pd.DataFrame({
                            "Registra": commissioni_ec, "Data": mancanti_ec["Data"], "Descrizione": mancanti_ec["Descrizione"],
                            "Importo (€)": mancanti_ec["Importo"], "Conto": [conto_comm_ec if c else None for c in commissioni_ec]}),
                            hide_index=True, width="stretch", disabled=["Data", "Descrizione", "Importo (€)"], key=f"ec_mancanti_{conto_ec}",
                            column_config={"Data": st.column_config.DateColumn(format="DD/MM/YYYY"),
                                           "Importo (€)": st.column_config.NumberColumn(format="%.2f"),
                                           "Conto": st.column_config.SelectboxColumn(options=conti_reg_ec, width="large")})
                        st.caption("Le commissioni sono già pronte. Per gli altri movimenti scegli il conto e spunta «Registra». "
                                   "Quote e sponsor registrali invece da Ricevute e Fatture sponsor, così si emette anche il documento.")
                        if st.button("💾 Registra le righe spuntate", type="primary", key="ec_registra"):
                            scelte_ec = ed_ec[ed_ec["Registra"]]
                            if scelte_ec.empty:
                                st.error("Spunta almeno una riga da registrare.")
                            elif scelte_ec["Conto"].isna().any():
                                st.error("Scegli il conto per ogni riga spuntata.")
                            else:
                                try:
                                    with db_write() as w_conn:
                                        id_cassa_ec = get_conto_id(w_conn, conto_ec)
                                        for _, r in scelte_ec.iterrows():
                                            imp_ec, cod_ec = round(float(r["Importo (€)"]), 2), str(r["Conto"]).split(" - ")[0]
                                            id_contro_ec, descr_ec = get_conto_id(w_conn, cod_ec), str(r["Descrizione"])[:150]
                                            righe_ec = ([(id_cassa_ec, descr_ec, imp_ec, 0.0), (id_contro_ec, descr_ec, 0.0, imp_ec)] if imp_ec > 0 else
                                                        [(id_contro_ec, descr_ec, -imp_ec, 0.0), (id_cassa_ec, descr_ec, 0.0, -imp_ec)])
                                            post_journal(w_conn, r["Data"], "Estratto conto", descr_ec,
                                                         "COMMERCIALE" if cod_ec.startswith("50.02") else "ISTITUZIONALE", righe_ec)
                                    st.session_state["flash"] = f"{len(scelte_ec)} movimenti dell'estratto registrati in prima nota."
                                    st.rerun()
                                except Exception as ex_reg_ec:
                                    st.error(f"Movimenti non registrati: {ex_reg_ec}")

                if not non_trovate_ec.empty:
                    st.markdown(f"##### Registrazioni della prima nota che non compaiono nell'estratto ({len(non_trovate_ec)})")
                    st.dataframe(pd.DataFrame({"Data": pd.to_datetime(non_trovate_ec["Data"]).dt.strftime("%d/%m/%Y"),
                                               "Causale": non_trovate_ec["Causale"], "Importo (€)": non_trovate_ec["Importo"]}),
                                 width="stretch", hide_index=True)
                    st.caption("Controlla data, importo e conto: possono essere registrazioni sbagliate, doppie o sul conto sbagliato."
                               + (" Si correggono da «Modifica o elimina una registrazione» nel giornale." if puo_salvare() else ""))

                with st.expander("Tutti i movimenti dell'estratto"):
                    st.dataframe(pd.DataFrame({"Data": pd.to_datetime(abbinati_ec["Data"]).dt.strftime("%d/%m/%Y"),
                                               "Descrizione": abbinati_ec["Descrizione"], "Importo (€)": abbinati_ec["Importo"],
                                               "In prima nota": ["✅" if pd.notna(x) else "❌" for x in abbinati_ec["riga_id"]]}),
                                 width="stretch", hide_index=True)

def giorni_da_ultimo_backup():
    """Giorni passati dall'ultima copia completa scaricata, None se non ne è mai stata scaricata una."""
    try:
        return (datetime.date.today() - datetime.date.fromisoformat(leggi_impostazione("ultimo_backup"))).days
    except ValueError:
        return None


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
                        st.session_state[chiave] = sportbit.leggi_partita(sportbit.scarica_partita(codice, indirizzo=SPORTBIT_URL or None))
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
        riferimento = leggi_impostazione("nome_nei_comunicati", "") or NOME_SOCIETA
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
            if con_risultato and int(modificata["Reti"].sum()) > gol_n:
                st.error(f"Le reti dei giocatori ({int(modificata['Reti'].sum())}) superano quelle del risultato ({gol_n}).")
            else:
                try:
                    with db_write() as w_conn:
                        w_conn.execute("UPDATE eventi_squadra SET gol_nostri = ?, gol_avversari = ? WHERE id = ?",
                                       [int(gol_n) if con_risultato else None, int(gol_a) if con_risultato else None, ev_id])
                        w_conn.execute("DELETE FROM tabellino_giocatori WHERE evento_id = ?", [ev_id])
                        for aid, (_, r) in zip(elenco, modificata.iterrows()):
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
    file = st.file_uploader("Comunicato (PDF)", type="pdf", key="disc_pdf") if utenti.puo_scrivere(utente_corrente()["ruolo"]) else None
    if file is not None:
        try:
            testo = disciplina.testo_pdf(file.getvalue())
        except Exception as ex_pdf:
            st.error(f"Non riesco a leggere il PDF: {ex_pdf}")
            testo = ""
        squadre = disciplina.nomi_squadre(testo) if testo else []
        if testo and not squadre:
            st.warning("Non trovo l'elenco delle squadre nel comunicato: il formato potrebbe essere diverso da quello previsto. Non registro nulla.")
        elif squadre:
            salvato = leggi_impostazione("nome_nei_comunicati", "")
            if salvato in squadre:
                predef = squadre.index(salvato)
            else:
                simili = [difflib.SequenceMatcher(None, " ".join(disciplina.chiave_nome(NOME_SOCIETA)), " ".join(disciplina.chiave_nome(s))).ratio()
                          for s in squadre]
                predef = simili.index(max(simili)) if NOME_SOCIETA else 0
            nostra = st.selectbox("Il nome della tua società nel comunicato", squadre, index=predef, key="disc_squadra")
            dati = disciplina.leggi_comunicato(testo, nostra)
            for av in dati["avvisi"]:
                st.warning(av)
            if dati["numero"] is None:
                return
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
    if utenti.limita_squadre(utente_corrente()["ruolo"]):  # l'allenatore vede i provvedimenti dei giocatori delle sue squadre e quelli della società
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
        st.dataframe(pd.DataFrame({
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
        file = st.file_uploader("File Excel del calendario", type=["xlsx"], key="cal_xlsx") if utenti.puo_scrivere(utente_corrente()["ruolo"]) else None
        if file is None:
            return
        try:
            dati = calendario.leggi_calendario(file.getvalue())
        except ValueError as ex_cal:
            st.error(str(ex_cal))
            return
        st.markdown(f"**{dati['squadra']}** · {dati['competizione']} · {len(dati['partite'])} partite")
        st.dataframe(pd.DataFrame({
            "Giornata": [p["giornata"] for p in dati["partite"]],
            "Data": [pd.to_datetime(p["data"]).strftime("%d/%m/%Y") for p in dati["partite"]], "Ora": [p["ora"] for p in dati["partite"]],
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


def togli_dalla_convocazione(ev, nomi, non_idonei):
    """Toglie singoli giocatori da una convocazione salvata (gli altri restano); per toglierli tutti c'è «Elimina»."""
    if len(nomi) < 2:
        return
    with st.expander("➖ Togli giocatori da questa convocazione"):
        with st.form(f"sq_togli_{ev}_{len(nomi)}"):
            via = st.multiselect("Da togliere", list(nomi), format_func=lambda a: ("🛑 " if a in non_idonei else "") + nomi[a],
                                 placeholder="Scegli i nomi")
            if not st.form_submit_button("➖ Togli dalla convocazione"):
                return
            if not via:
                st.error("Scegli almeno un nome da togliere.")
            elif len(via) == len(nomi):
                st.error("Per toglierli tutti usa «Elimina questa convocazione».")
            else:
                distinta = not leggi_df("SELECT 1 FROM distinte_gara WHERE evento_id = ?", [ev]).empty
                with db_write() as w_conn:
                    for a in via:
                        w_conn.execute("DELETE FROM presenze_evento WHERE evento_id = ? AND anagrafica_id = ? AND stato = 'CONVOCATO'", [ev, int(a)])
                st.session_state["flash"] = (f"Tolti dalla convocazione: {', '.join(nomi[a] for a in via)}. Se avevi già mandato il messaggio, rimandalo."
                                             + (" La distinta già compilata va corretta a parte." if distinta else ""))
                st.session_state["sq_conv_sel_id"] = ev
                st.rerun()


def pagina_squadra():
    st.subheader("📣 Convocazioni e presenze")
    categorie_sq = [c for c in CATEGORIE_LISTA if c != "STAFF"]
    df_gioc = leggi_df(
        """
        SELECT a.id, a.denominazione, a.telefono, a.email, t.categoria, t.ruolo_campo, c.data_scadenza AS scad, c.stato_idoneita AS idoneita
        FROM tesserati_calcio t JOIN anagrafiche a ON a.id = t.anagrafica_id
        LEFT JOIN certificati_medici c ON c.id = (SELECT id FROM certificati_medici WHERE anagrafica_id = a.id ORDER BY data_scadenza DESC, id DESC LIMIT 1)
        WHERE t.stato = 'ATTIVO' AND t.gioca = 1
        ORDER BY a.denominazione
        """)
    usate = [c for c in categorie_sq if c in set(df_gioc["categoria"])] or categorie_sq
    if utenti.limita_squadre(utente_corrente()["ruolo"]):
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
        st.dataframe(pd.DataFrame({
            "Giocatore": gioc_cat["denominazione"],
            "Certificato medico": [f"🛑 {motivi_oggi[int(a)].removeprefix('certificato medico').lstrip(': ')}" if motivi_oggi[int(a)]
                                   else f"✅ valido fino al {pd.Timestamp(s).strftime('%d/%m/%Y')}" for a, s in zip(gioc_cat["id"], gioc_cat["scad"])],
            "Ruolo in campo": [qualifiche.testo(v) or "da completare" for v in gioc_cat["ruolo_campo"]],
            "Telefono": gioc_cat["telefono"].fillna(""), "Email": gioc_cat["email"].fillna(""),
            "Disciplina": [situazioni[int(a)][1] if int(a) in situazioni else "" for a in gioc_cat["id"]],
        }), width="stretch", hide_index=True, column_config={"Giocatore": st.column_config.TextColumn(pinned=True)})
        st.caption(f"{len(gioc_cat)} giocatori attivi.")
        if utenti.puo_scrivere(utente_corrente()["ruolo"]) and nomi_sq:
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
                        st.session_state["flash"] = f"Convocazione {'sostituita' if gia is not None else 'salvata'}: {len(conv_cv)} giocatori."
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
            testo_cv = squadra.testo_convocazione({k: (None if pd.isna(v) else v) for k, v in riga_ev.items()}, conv_nomi, NOME_SOCIETA)
            motivi_salvata = motivi_cert(riga_ev["data"])
            fuori_regola = [a for a in leggi_df("SELECT anagrafica_id FROM presenze_evento WHERE evento_id = ? AND stato = 'CONVOCATO'",
                                                [ev_sel])["anagrafica_id"] if motivi_salvata.get(int(a))]
            if fuori_regola and str(riga_ev["data"]) >= str(datetime.date.today()):  # per le partite passate conta quanto accaduto
                st.error("🛑 **In questa convocazione ci sono giocatori che non possono giocare**\n\n"
                         + "\n".join(f"- 🛑 {nomi_sq[int(a)]}: {motivi_salvata[int(a)]}" for a in fuori_regola))
            st.code(testo_cv, language=None, wrap_lines=True)
            b1, b2 = st.columns([1, 1])
            b1.link_button("💬 Condividi su WhatsApp", "https://wa.me/?text=" + urllib.parse.quote(testo_cv),
                           help="Si apre WhatsApp: scegli il gruppo della squadra.")
            dal_calendario = valore_pulito(riga_ev["numero_gara"]) is not None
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
            togli_dalla_convocazione(ev_sel, {int(r.anagrafica_id): r.denominazione for r in df_conv.itertuples()},
                                     {int(a) for a in fuori_regola} if str(riga_ev["data"]) >= str(datetime.date.today()) else set())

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
                            w_conn.execute("DELETE FROM presenze_evento WHERE evento_id = ?", [ev_all])
                            for aid in nomi_sq:
                                stato = "ASSENTE" if aid in assenti else ("GIUSTIFICATO" if aid in giustificati else "PRESENTE")
                                w_conn.execute("INSERT INTO presenze_evento (evento_id, anagrafica_id, stato) VALUES (?, ?, ?)", [ev_all, int(aid), stato])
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
        st.dataframe(disciplina.statistiche(nomi_sq, df_pr, df_dist, df_tabs, df_disc), width="stretch", hide_index=True)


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
if not utenti.puo_scrivere(UTENTE["ruolo"]):
    st.info("👁️ Profilo di sola consultazione: puoi vedere i dati ma non salvare modifiche.")

MENU = {
    "🏠 Generale": [
        (pagina_dashboard, "Dashboard e scadenze", "📊", "dashboard"),
    ] + ([(pagina_account, "Il mio account", "👤", "account")] if ACCESSI_PERSONALI else []),
    "🤝 Associazione": [
        (pagina_tesseramento, "Nuovo tesseramento", "📝", "tesseramento"),
        (pagina_soci, "Soci, atleti e dirigenti", "🏃", "soci"),
    ],
    "⚽ Attività sportiva": [
        (pagina_squadra, "Convocazioni e presenze", "📣", "convocazioni"),
        (pagina_distinte, "Distinte di gara", "📋", "distinte"),
        (pagina_lavoro_sportivo, "Collaboratori e rimborsi", "🧢", "collaboratori"),
    ],
    "💶 Tesoreria": [
        (pagina_ricevute, "Ricevute e quote", "📜", "ricevute"),
        (pagina_sponsor, "Sponsor e pubblicità", "🏢", "sponsor"),
        (pagina_spese, "Spese e fornitori", "🧾", "spese"),
        (pagina_prima_nota, "Prima nota e rendiconto", "📖", "prima-nota"),
        (pagina_preventivo, "Preventivo e consuntivo", "🎯", "preventivo"),
    ],
    "⚙️ Impostazioni": [
        (pagina_parametri, "Parametri stagione", "⚙️", "parametri"),
        (pagina_piano_conti, "Piano dei conti", "🌳", "piano-dei-conti"),
        (pagina_backup, "Backup ed esportazioni", "💾", "backup"),
        (pagina_utenti, "Utenti e registro" if ACCESSI_PERSONALI else "Registro attività", "🔐" if ACCESSI_PERSONALI else "📜", "utenti"),
    ],
}
pagina_iniziale = utenti.PAGINA_INIZIALE.get(UTENTE["ruolo"], "dashboard")
pagine_menu, sezioni_menu = {}, {}
for sezione, voci in MENU.items():
    for funzione, titolo, icona, url in voci:
        if utenti.pagina_permessa(UTENTE["ruolo"], url):
            pagine_menu[url] = st.Page(funzione, title=titolo, icon=icona, url_path=url, default=url == pagina_iniziale)
            sezioni_menu.setdefault(sezione, []).append(pagine_menu[url])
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

pagina.run()
