import base64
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

from modules import calendario, disciplina, distinte, esercizio, estratti, f24, fattura_xml, lavoro_sportivo, preventivo, qualifiche, quote, rendiconto_pdf, solleciti, sportbit, squadra, utenti
from modules.db import init_db, usa_turso, versione_schema_db
from modules.pagine import comune
from modules.pagine.comune import (ACCESSO_GENERALE, utente_corrente, etichetta_utente, pagina_corrente, scrivi_accesso, _cambia_password,
    CATEGORIE_LISTA, ETICHETTE_SQUADRE, nome_squadra, db_write, get_ro_conn, sincronizza_letture, leggi_df, excel_da_fogli, get_conto_id,
    prossimo_numero, controlla_numero_documento, valore_pulito, post_journal, leggi_impostazione, salva_impostazioni, CAUSALE_EROGAZIONE,
    CAMPI_SOCIETA, dati_societa, righe_incasso, emetti_ricevuta, salva_pdf_ricevuta, dividi_incasso, mese_inizio_esercizio,
    esercizio_corrente, stagione_sportiva, saldi_conti_prima_del, movimenti_costi_ricavi, parametri_esercizio, dati_quote, crediti_residui,
    ripristina_scelta, puo_salvare, scheda_attiva, azioni_ricevute, PAGAMENTI, GIORNI_PROMEMORIA_BACKUP, situazione_disciplinare)
from modules.pagine.account import pagina_account
from modules.pagine.utenti import pagina_utenti
from modules.pagine.piano_conti import pagina_piano_conti
from modules.pagine.preventivo import pagina_preventivo
from modules.pagine.backup import pagina_backup
from modules.pagine.dashboard import pagina_dashboard
from modules.pagine.soci import pagina_soci
from modules.pagine.parametri import pagina_parametri
from modules.pagine.tesseramento import pagina_tesseramento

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
    return distinte.genera_docx(modello_distinta_bytes(), distinte.contesto_distinta(testata, righe, NOME_SOCIETA))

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

ETICHETTE_ATTIVITA = {"ISTITUZIONALE": "Istituzionale (soci e attività sportiva)", "COMMERCIALE_398": "Commerciale (sponsor e pubblicità)"}

def riscrivi_movimento(conn, mov_id, righe, data_reg=None, num_doc=None, causale=None):
    """Sostituisce le righe di una scrittura già registrata (bilanciata) e, se indicati, data, documento e causale."""
    if round(sum(r[2] for r in righe), 2) != round(sum(r[3] for r in righe), 2):
        raise ValueError("Scrittura sbilanciata: DARE e AVERE devono essere uguali.")
    for campo, valore in (("data_registrazione", data_reg), ("numero_documento", num_doc), ("causale", causale)):
        if valore is not None:
            conn.execute(f"UPDATE movimenti_prima_nota SET {campo} = ? WHERE id = ?", [str(valore).strip(), int(mov_id)])
    conn.execute("DELETE FROM righe_prima_nota WHERE movimento_id = ?", [int(mov_id)])
    for acc_id, desc, dare, avere in righe:
        conn.execute("INSERT INTO righe_prima_nota (movimento_id, sottoconto_id, descrizione, dare, avere) VALUES (?, ?, ?, ?, ?)",
                     [int(mov_id), int(acc_id), str(desc).strip(), float(dare), float(avere)])

def movimento_ricevuta(conn, numero, data):
    """Id della scrittura di prima nota nata da una ricevuta (stesso numero e stessa data), None se non c'è."""
    r = conn.execute("SELECT id FROM movimenti_prima_nota WHERE numero_documento = ? AND data_registrazione = ? AND causale LIKE 'Incasso%' ORDER BY id LIMIT 1",
                     [str(numero).strip(), str(data)[:10]]).fetchone()
    return int(r[0]) if r else None

def modifica_ricevuta(w_conn, rid, numero, data, anagrafica_id, tipo_causale, dettaglio, importo, pagamento, pregresso, versante_nome, versante_cf, nome_socio):
    """Corregge una ricevuta già emessa: aggiorna anche la scrittura di prima nota collegata e la copia del PDF."""
    v = w_conn.execute("SELECT numero_ricevuta, data_emissione FROM ricevute_istituzionali WHERE id = ?", [int(rid)]).fetchone()
    mov_id = movimento_ricevuta(w_conn, v[0], v[1])
    causale = f"{tipo_causale} - {dettaglio}".strip(" -")
    w_conn.execute(
        "UPDATE ricevute_istituzionali SET numero_ricevuta = ?, data_emissione = ?, anagrafica_id = ?, causale = ?, importo = ?, modalita_pagamento = ?, "
        "credito_pregresso = ?, versante_nome = ?, versante_cf = ? WHERE id = ?",
        [str(numero).strip(), str(data), int(anagrafica_id), causale, float(importo), str(pagamento), int(pregresso),
         (versante_nome or "").strip() or None, (versante_cf or "").strip().upper() or None, int(rid)])
    righe = righe_incasso(w_conn, tipo_causale, importo, pagamento, pregresso)
    descrizione = f"Incasso {tipo_causale} - {nome_socio}".strip(" -")
    if mov_id is None:
        post_journal(w_conn, data, numero, descrizione, "ISTITUZIONALE", righe)
    else:
        riscrivi_movimento(w_conn, mov_id, righe, data_reg=data, num_doc=numero, causale=descrizione)
    salva_pdf_ricevuta(w_conn, rid)

def elimina_ricevuta(w_conn, rid):
    """Elimina una ricevuta e la sua scrittura di prima nota."""
    v = w_conn.execute("SELECT numero_ricevuta, data_emissione FROM ricevute_istituzionali WHERE id = ?", [int(rid)]).fetchone()
    mov_id = movimento_ricevuta(w_conn, v[0], v[1])
    if mov_id is not None:
        w_conn.execute("DELETE FROM righe_prima_nota WHERE movimento_id = ?", [mov_id])
        w_conn.execute("DELETE FROM movimenti_prima_nota WHERE id = ?", [mov_id])
    w_conn.execute("DELETE FROM ricevute_istituzionali WHERE id = ?", [int(rid)])

def pagina_distinte():
    st.subheader("📋 Distinte di Gara")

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
    if utenti.limita_squadre(utente_corrente()["ruolo"]):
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
        if utenti.limita_squadre(utente_corrente()["ruolo"]):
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
        if utenti.limita_squadre(utente_corrente()["ruolo"]):  # l'allenatore vede i suoi giocatori e lo staff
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
        squadra_casa = c4.text_input("Squadra di casa (1ª nominata)", value=testata_sal.get("squadra_casa") or NOME_SOCIETA, key=k + "casa")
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
                                avversario_ev = squadra_ospite.strip() if squadra_casa.strip() == NOME_SOCIETA else squadra_casa.strip()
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
            vista["Data"] = pd.to_datetime(vista["Data"]).dt.strftime("%d/%m/%Y")
            st.dataframe(vista, width="stretch", hide_index=True)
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
        if utenti.limita_squadre(utente_corrente()["ruolo"]):
            st.caption("Il modello vale per tutta la società: lo cambiano la segreteria o l'amministratore.")
        else:
            file_modello = st.file_uploader("Carica modello Word (.docx)", type=["docx"], key="modello_distinta_upl")
            if file_modello is not None and st.button("💾 Usa questo modello", key="modello_distinta_salva"):
                contenuto = file_modello.getvalue()
                try:
                    distinte.genera_docx(contenuto, distinte.contesto_distinta({}, [], NOME_SOCIETA))  # prova di compilazione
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

def pagina_ricevute():
    st.subheader("📜 Emissione Ricevute Istituzionali / Quote Associative")

    societa_ric = dati_societa()
    mancanti_soc = [CAMPI_SOCIETA["societa_" + k] for k in ("sede", "cf") if not societa_ric.get({"cf": "codice_fiscale"}.get(k, k))]
    with st.expander("🏛️ Dati dell'associazione stampati sulle ricevute" + (" ⚠️ da completare" if mancanti_soc else "")):
        with st.form("dati_societa"):
            nuovi_soc = {chiave: st.text_input(etichetta, value=leggi_impostazione(chiave, NOME_SOCIETA if chiave == "societa_denominazione" else ""))
                         for chiave, etichetta in CAMPI_SOCIETA.items()}
            if st.form_submit_button("💾 Salva i dati dell'associazione"):
                with db_write() as w_conn:
                    salva_impostazioni(w_conn, {k: v.strip() for k, v in nuovi_soc.items()})
                st.session_state["flash"] = "Dati dell'associazione salvati."
                st.rerun()

    if "tesseramento" in pagine_menu:
        st.page_link(pagine_menu["tesseramento"], label="Tesseramento di una persona nuova, con certificato e ricevuta in un solo passaggio", icon="📝")
    with st.expander("➕ Aggiungi una persona che non si tessera (es. chi fa un'erogazione liberale)"):
        with st.form("nuovo_socio_fast", clear_on_submit=True):
            s_nome = st.text_input("Cognome e Nome / Ragione Sociale*")
            s_cf = st.text_input("Codice Fiscale")
            s_tel = st.text_input("Telefono")
            s_email = st.text_input("Email")
            if st.form_submit_button("Salva Socio"):
                if s_nome:
                    try:
                        with db_write() as w_conn:
                            w_conn.execute(
                                "INSERT INTO anagrafiche (tipo, denominazione, codice_fiscale, telefono, email) VALUES ('SOCIO_CALCIATORE', ?, ?, ?, ?)",
                                [str(s_nome).strip(), str(s_cf).strip().upper() or None, str(s_tel).strip() or None, str(s_email).strip() or None]
                            )
                        st.session_state["flash"] = f"Socio '{s_nome}' aggiunto con successo!"
                        st.rerun()
                    except Exception as ex_s:
                        st.error(f"Errore durante il salvataggio del socio: {ex_s}")

    df_soci = leggi_df(
        "SELECT id, denominazione, codice_fiscale FROM anagrafiche WHERE tipo IN ('SOCIO_CALCIATORE', 'ALTRO') ORDER BY denominazione")

    if not df_soci.empty:
        st.markdown("### 📝 Nuova Ricevuta di Incasso")
        soci_dict = {f"{row['denominazione']} (CF: {row['codice_fiscale'] or 'N.D.'})": int(row["id"]) for _, row in df_soci.iterrows()}

        with st.form("nuova_ricevuta", clear_on_submit=True):
            col1, col2, col3 = st.columns(3)
            data_ric = col1.date_input("Data Emissione")
            anno_ric = str(data_ric.year)

            next_num = prossimo_numero("ricevute_istituzionali", "numero_ricevuta", "data_emissione", anno_ric)

            num_ric = col2.text_input("Numero Ricevuta (Progressivo automatico)", value=f"{next_num}/{anno_ric}")
            socio_sel = col3.selectbox("Socio / Tesserato / Versante", list(soci_dict.keys()), index=None,
                                       placeholder="Scrivi il nome per cercare o scegli dall'elenco")

            c4, c5, c6 = st.columns(3)
            tipo_causale = c4.selectbox("Tipologia", ["Quota Associativa Annua", "Quota Iscrizione e Frequenza Campionato", "Contributo Istituzionale Straordinario",
                                                      CAUSALE_EROGAZIONE],
                                        help="Erogazione liberale: donazione senza nulla in cambio; non conta come quota versata.")
            causale_custom = c5.text_input("Dettaglio / Anno Sociale", value=f"Anno {anno_ric}")
            importo = c6.number_input("Importo Incassato (€)", min_value=0.01, step=10.0)

            pagamento = st.selectbox("Modalità Pagamento", ["BONIFICO", "POS", "PAYPAL", "CONTANTI"],
                                     help="Per la detrazione delle spese sportive dei ragazzi serve un pagamento tracciabile (non contanti).")
            v1, v2 = st.columns(2)
            versante_nome = v1.text_input("Pagato da (solo se diverso, es. il genitore)",
                                          help="Per la detrazione delle spese sportive dei figli la ricevuta deve indicare chi ha pagato.")
            versante_cf = v2.text_input("Codice fiscale di chi ha pagato")
            pregresso = st.checkbox(
                "Incasso di una quota degli esercizi precedenti (già inserita tra i crediti di apertura)",
                help="La ricevuta riduce il credito verso il socio invece di registrare un nuovo ricavo, che è già stato contato nell'esercizio in cui la quota era dovuta.")
            dividi_erog = st.checkbox(
                "Se si versa più della quota ancora dovuta, la parte in più è un'erogazione liberale (due ricevute)", value=True,
                help="Solo la parte versata volontariamente oltre la quota ordinaria può essere un'erogazione liberale (Agenzia delle Entrate, "
                     "risoluzione 59/E del 2017): l'app emette una ricevuta per la quota e una per l'erogazione. "
                     "Togli la spunta se la somma in più è un errore da restituire o riguarda un'altra persona.")

            if st.form_submit_button("Emetti Ricevuta e Registra in Prima Nota"):
                if socio_sel is None:
                    st.error("Scegli la persona a cui intestare la ricevuta.")
                    st.stop()
                socio_altrove_ric = leggi_df("SELECT COALESCE(MAX(socio_altra_societa), 0) AS s FROM tesserati_calcio WHERE anagrafica_id = ?",
                                             [int(soci_dict[socio_sel])])["s"].iloc[0]
                if pregresso and tipo_causale == CAUSALE_EROGAZIONE:
                    st.error("Un'erogazione liberale non incassa quote degli esercizi precedenti: togli la spunta sulla quota pregressa.")
                elif socio_altrove_ric and "Associativa" in tipo_causale:
                    st.error("Questa persona è socia di un'altra società e qui ha solo la scheda attività: non può versare la quota associativa. "
                             "Scegli «Quota Iscrizione e Frequenza Campionato».")
                elif importo > 0:
                    aid_ric = int(soci_dict[socio_sel])
                    nome_ric = socio_sel.split(" (CF:")[0]
                    try:
                        quota_ric, erog_ric, num_erog = dividi_incasso(aid_ric, data_ric, num_ric, tipo_causale, importo, pregresso, dividi_erog)
                        with db_write() as w_conn:
                            emetti_ricevuta(w_conn, num_ric, data_ric, aid_ric, tipo_causale, causale_custom, quota_ric, pagamento, pregresso,
                                            versante_nome, versante_cf, nome_ric)
                            if num_erog:
                                emetti_ricevuta(w_conn, num_erog, data_ric, aid_ric, CAUSALE_EROGAZIONE, causale_custom, erog_ric, pagamento, False,
                                                versante_nome, versante_cf, nome_ric)

                        st.session_state["flash"] = (
                            f"Ricevute N. {num_ric} (quota {solleciti.euro(quota_ric)}) e N. {num_erog} (erogazione liberale {solleciti.euro(erog_ric)}) emesse e contabilizzate."
                            if num_erog else f"Ricevuta N. {num_ric} emessa e contabilizzata con successo!") + " Il PDF si scarica dal registro qui sotto."
                        st.rerun()
                    except Exception as ex_ric:
                        st.error(f"Errore durante l'emissione della ricevuta: {ex_ric}")
                else:
                    st.error("Inserisci un importo valido maggiore di zero.")
    else:
        st.info("Nessun socio presente in anagrafica. Registra un nuovo socio per emettere le ricevute.")

    ini_ec, fin_ec, etich_ec = esercizio_corrente()
    df_tess_ric, df_vers_ric = dati_quote(ini_ec, fin_ec)
    df_sit_ric = quote.situazione_quote(df_tess_ric, parametri_esercizio(etich_ec), df_vers_ric)
    da_pagare = df_sit_ric[df_sit_ric["Da versare (€)"] > 0]
    if not da_pagare.empty:
        with st.expander(f"📋 Quote della stagione {etich_ec} ancora da versare: {len(da_pagare)} persone, {solleciti.euro(da_pagare['Da versare (€)'].sum())}"):
            st.dataframe(da_pagare.drop(columns=["anagrafica_id"]), width="stretch", hide_index=True)
            st.caption("Importi dai Parametri Stagione (o dalla quota personalizzata della persona), meno le ricevute emesse nell'esercizio.")
    df_res_soci = crediti_residui(etich_ec, ini_ec, fin_ec, "SOCIO")
    if not df_res_soci.empty:
        with st.expander(f"💰 Quote degli esercizi precedenti da incassare (esercizio {etich_ec}): {solleciti.euro(df_res_soci['residuo'].clip(lower=0).sum())}"):
            st.caption("Crediti inseriti nell'apertura dell'esercizio, meno le ricevute emesse come «incasso di una quota degli esercizi precedenti».")
            st.dataframe(df_res_soci.rename(columns={"denominazione": "Socio", "iniziale": "Credito iniziale (€)", "incassato": "Incassato (€)",
                                                     "residuo": "Da incassare (€)"}).drop(columns=["anagrafica_id", "addebitato"]),
                         width="stretch", hide_index=True)

    st.divider()
    st.markdown("### 📖 Registro Ricevute Istituzionali Emesse")
    df_ric = leggi_df(
        """
        SELECT r.id, r.numero_ricevuta as 'N. Ricevuta', r.data_emissione as Data, a.denominazione as Socio,
               r.versante_nome as 'Pagato da', r.causale as Causale, r.importo as 'Importo (€)', r.modalita_pagamento as Pagamento,
               a.telefono, a.email
        FROM ricevute_istituzionali r
        JOIN anagrafiche a ON r.anagrafica_id = a.id
        ORDER BY r.id DESC
        """)
    vista_ric = df_ric.drop(columns=["id", "telefono", "email"]).copy()
    vista_ric["Data"] = pd.to_datetime(vista_ric["Data"], errors="coerce")  # resta una data: la colonna si ordina bene
    vista_ric["Pagato da"] = vista_ric["Pagato da"].fillna("")
    vista_ric["Pagamento"] = [PAGAMENTI.get(p, qualifiche.testo(p)) for p in vista_ric["Pagamento"]]
    st.dataframe(vista_ric, width="stretch", hide_index=True, column_config={"Data": st.column_config.DateColumn(format="DD/MM/YYYY")})
    if not df_ric.empty:
        etichette_ric = {f"N. {r['N. Ricevuta']} · {r['Socio']} · {solleciti.euro(float(r['Importo (€)']))}": int(r["id"]) for _, r in df_ric.iterrows()}
        scelta_ric = st.selectbox("Ricevuta da stampare o inviare", list(etichette_ric), key="ric_pdf_sel")
        if mancanti_soc:
            st.caption("⚠️ Completa i dati dell'associazione (in alto) prima di consegnare le ricevute: " + ", ".join(mancanti_soc) + ".")
        r_sel = df_ric[df_ric["id"] == etichette_ric[scelta_ric]].iloc[0]
        vuoto = lambda v: "" if v is None or pd.isna(v) else str(v)
        azioni_ricevute([(int(r_sel["id"]), r_sel["N. Ricevuta"], r_sel["Causale"], float(r_sel["Importo (€)"]))],
                        r_sel["Socio"], vuoto(r_sel["telefono"]), vuoto(r_sel["email"]), "ric_reg")
        modifica_ricevuta_ui(int(r_sel["id"]), df_soci)

def modifica_ricevuta_ui(rid, df_soci):
    """Riquadro per correggere o eliminare la ricevuta scelta nel registro."""
    ric = leggi_df("SELECT * FROM ricevute_istituzionali WHERE id = ?", [int(rid)]).iloc[0]
    tipi = ["Quota Associativa Annua", "Quota Iscrizione e Frequenza Campionato", "Contributo Istituzionale Straordinario", CAUSALE_EROGAZIONE]
    tipo_att = next((t for t in tipi if str(ric["causale"]).startswith(t)), None)
    if tipo_att is None:  # causale scritta in altro modo: la si tiene intera come tipologia
        tipo_att = str(ric["causale"])
        tipi = tipi + [tipo_att]
    dettaglio_att = str(ric["causale"])[len(tipo_att):].lstrip(" -")
    persone = {f"{r['denominazione']} (CF: {r['codice_fiscale'] or 'N.D.'})": int(r["id"]) for _, r in df_soci.iterrows()}
    if int(ric["anagrafica_id"]) not in persone.values():
        den = leggi_df("SELECT denominazione FROM anagrafiche WHERE id = ?", [int(ric["anagrafica_id"])])["denominazione"].iloc[0]
        persone = {f"{den} (CF: N.D.)": int(ric["anagrafica_id"]), **persone}
    nomi_persone = list(persone)
    idx_persona = list(persone.values()).index(int(ric["anagrafica_id"]))
    pagamenti = ["BONIFICO", "POS", "PAYPAL", "CONTANTI"]
    testo = lambda v: "" if v is None or pd.isna(v) else str(v)
    with st.expander("✏️ Correggi o elimina questa ricevuta"):
        st.caption("Se cambi data, importo, tipologia o modalità di pagamento, si aggiorna anche la registrazione in Prima nota e il PDF. "
                   "Se la ricevuta era già stata consegnata, riconsegna il PDF corretto.")
        k = f"ric_mod_{rid}_"
        with st.form(f"modifica_ricevuta_{rid}"):
            c1, c2, c3 = st.columns(3)
            data_m = c1.date_input("Data emissione", value=pd.to_datetime(ric["data_emissione"]).date(), format="DD/MM/YYYY", key=k + "data")
            num_m = c2.text_input("Numero ricevuta", value=testo(ric["numero_ricevuta"]), key=k + "num")
            persona_m = c3.selectbox("Persona", nomi_persone, index=idx_persona, key=k + "persona")
            c4, c5, c6 = st.columns(3)
            tipo_m = c4.selectbox("Tipologia", tipi, index=tipi.index(tipo_att), key=k + "tipo")
            det_m = c5.text_input("Dettaglio / Anno Sociale", value=dettaglio_att, key=k + "det")
            imp_m = c6.number_input("Importo (€)", min_value=0.01, step=10.0, value=float(ric["importo"]), key=k + "imp")
            pag_att = testo(ric["modalita_pagamento"])
            pag_m = st.selectbox("Modalità pagamento", pagamenti, index=pagamenti.index(pag_att) if pag_att in pagamenti else 3, key=k + "pag")
            v1, v2 = st.columns(2)
            vers_m = v1.text_input("Pagato da (solo se diverso)", value=testo(ric["versante_nome"]), key=k + "vn")
            vers_cf_m = v2.text_input("Codice fiscale di chi ha pagato", value=testo(ric["versante_cf"]), key=k + "vc")
            preg_m = st.checkbox("Incasso di una quota degli esercizi precedenti (già inserita tra i crediti di apertura)",
                                 value=bool(ric["credito_pregresso"]), key=k + "preg")
            if st.form_submit_button("💾 Salva le correzioni", type="primary"):
                anno_m = str(data_m.year)
                errore_num = None
                if f"/{anno_m}" not in num_m:
                    errore_num = f"Il numero '{num_m.strip()}' non contiene l'anno della data ({anno_m}): correggilo, es. 1/{anno_m}."
                elif num_m.strip() != testo(ric["numero_ricevuta"]).strip() and get_ro_conn().execute(
                        "SELECT COUNT(*) FROM ricevute_istituzionali WHERE numero_ricevuta = ? AND id <> ?", [num_m.strip(), int(rid)]).fetchone()[0]:
                    errore_num = f"Il numero '{num_m.strip()}' è già stato usato: scegline un altro."
                if preg_m and tipo_m == CAUSALE_EROGAZIONE:
                    st.error("Un'erogazione liberale non incassa quote degli esercizi precedenti: togli la spunta sulla quota pregressa.")
                elif errore_num:
                    st.error(errore_num)
                else:
                    try:
                        with db_write() as w_conn:
                            modifica_ricevuta(w_conn, rid, num_m, data_m, persone[persona_m], tipo_m, det_m.strip(), imp_m, pag_m, preg_m,
                                              vers_m, vers_cf_m, persona_m.split(" (CF:")[0])
                        st.session_state["flash"] = f"Ricevuta N. {num_m.strip()} corretta. Il PDF è stato rifatto."
                        st.rerun()
                    except Exception as ex_m:
                        st.error(f"Errore durante il salvataggio: {ex_m}")
        conferma = st.checkbox("Confermo di voler eliminare questa ricevuta (e la sua registrazione in Prima nota)", key=k + "conferma")
        if st.button("🗑️ Elimina la ricevuta", key=k + "elimina", disabled=not conferma):
            try:
                with db_write() as w_conn:
                    elimina_ricevuta(w_conn, rid)
                st.session_state["flash"] = f"Ricevuta N. {testo(ric['numero_ricevuta'])} eliminata."
                st.rerun()
            except Exception as ex_e:
                st.error(f"Errore durante l'eliminazione: {ex_e}")

# ---------------------------------------------------------
# 4. SPONSOR & PUBBLICITÀ (REGIME LEGGE 398/91)
# ---------------------------------------------------------
def pagina_sponsor():
    st.subheader("🏢 Gestione Fatture Sponsorizzazioni e Prospetto 398/91")

    with st.expander("➕ Aggiungi Nuova Azienda Sponsor"):
        with st.form("nuovo_sponsor", clear_on_submit=True):
            s_nome = st.text_input("Ragione Sociale Sponsor*")
            s_piva = st.text_input("Partita IVA")
            s_cf = st.text_input("Codice Fiscale")
            s_sdi = st.text_input("Codice Destinatario SDI", value="0000000")
            if st.form_submit_button("Salva Sponsor"):
                if s_nome:
                    try:
                        with db_write() as w_conn:
                            w_conn.execute(
                                "INSERT INTO anagrafiche (tipo, denominazione, partita_iva, codice_fiscale, codice_destinatario) VALUES ('SPONSOR', ?, ?, ?, ?)",
                                [str(s_nome).strip(), str(s_piva).strip(), str(s_cf).strip(), str(s_sdi).strip()]
                            )
                        st.session_state["flash"] = f"Sponsor '{s_nome}' registrato!"
                        st.rerun()
                    except Exception as ex_sp:
                        st.error(f"Errore durante il salvataggio dello sponsor: {ex_sp}")

    importa_fatture_elettroniche("sponsor")
    df_sponsor = leggi_df("SELECT id, denominazione FROM anagrafiche WHERE tipo='SPONSOR' ORDER BY denominazione")

    if not df_sponsor.empty:
        st.markdown("### 📝 Registrazione Fattura Emessa allo Sponsor")
        spon_dict = {row["denominazione"]: int(row["id"]) for _, row in df_sponsor.iterrows()}

        with st.form("nuova_fattura_sponsor", clear_on_submit=True):
            col1, col2, col3 = st.columns(3)
            data_fat = col2.date_input("Data Fattura")
            anno_fat = str(data_fat.year)

            next_fat_num = prossimo_numero("fatture_sponsor_398", "numero_fattura", "data_fattura", anno_fat)

            num_fat = col1.text_input("Numero Fattura", value=f"{next_fat_num}/{anno_fat}/398")
            spon_sel = col3.selectbox("Azienda Sponsor", list(spon_dict.keys()), index=None, placeholder="Scrivi il nome per cercare o scegli dall'elenco")

            oggetto = st.text_input("Oggetto del Contratto", value="Sponsorizzazione e cartellonistica campo da gioco Campionato Calcio a 11")
            imponibile = st.number_input("Imponibile (€)", min_value=0.01, step=100.0)
            aliquota = 22.0

            if st.form_submit_button("Registra Fattura 398/91 in Archivio e Registro"):
                if spon_sel is None:
                    st.error("Scegli l'azienda sponsor.")
                    st.stop()
                if imponibile > 0:
                    try:
                        iva_totale = round(imponibile * (aliquota / 100), 2)
                        totale_fattura = round(imponibile + iva_totale, 2)

                        conn = get_ro_conn()
                        try:
                            errore_num = controlla_numero_documento(conn, "fatture_sponsor_398", "numero_fattura", num_fat, data_fat.year)
                            if errore_num:
                                raise ValueError(errore_num)
                        finally:
                            conn.close()

                        with db_write() as w_conn:
                            registra_fattura_sponsor(w_conn, num_fat, data_fat, spon_dict[spon_sel], spon_sel, oggetto, float(imponibile),
                                                     aliquota, iva_totale, totale_fattura)

                        st.session_state["flash"] = f"Fattura Sponsor {num_fat} registrata con successo!"
                        st.rerun()
                    except Exception as ex_fat:
                        st.error(f"Errore durante la registrazione della fattura: {ex_fat}")

        # Incasso del pagamento: chiude il credito verso lo sponsor (fatture dell'esercizio o crediti di apertura)
        st.markdown("### 💶 Incasso da Sponsor")
        ini_ec, fin_ec, etich_ec = esercizio_corrente()
        if leggi_df("SELECT COUNT(*) AS n FROM aperture_esercizio WHERE esercizio = ?", [etich_ec])["n"].iloc[0] == 0:
            st.caption(f"ℹ️ L'esercizio {etich_ec} non è ancora stato aperto (Prima Nota → Apertura esercizio): "
                       "i crediti verso sponsor degli anni precedenti non sono conteggiati.")
        df_res_sp = crediti_residui(etich_ec, ini_ec, fin_ec, "SPONSOR")
        if not df_res_sp.empty:
            st.dataframe(df_res_sp.rename(columns={"denominazione": "Sponsor", "iniziale": "Credito di apertura (€)", "addebitato": "Fatturato (€)",
                                                   "incassato": "Incassato (€)", "residuo": "Da incassare (€)"}).drop(columns=["anagrafica_id"]),
                         width="stretch", hide_index=True)
            st.caption(f"Esercizio {etich_ec}: credito di apertura + fatture emesse nell'esercizio − incassi registrati.")
        with st.form("incasso_sponsor", clear_on_submit=True):
            i1, i2, i3, i4 = st.columns(4)
            spon_inc = i1.selectbox("Sponsor", list(spon_dict.keys()), key="inc_sponsor", index=None, placeholder="Scrivi per cercare")
            data_inc = i2.date_input("Data incasso", format="DD/MM/YYYY")
            importo_inc = i3.number_input("Importo incassato (€)", min_value=0.01, step=50.0)
            modo_inc = i4.selectbox("Modalità", ["BONIFICO", "POS", "PAYPAL", "CONTANTI"])
            rif_inc = st.text_input("Riferimento (es. saldo fattura n. ...)")
            if st.form_submit_button("Registra incasso"):
                if spon_inc is None:
                    st.error("Scegli lo sponsor.")
                    st.stop()
                try:
                    with db_write() as w_conn:
                        acc_fin = get_conto_id(w_conn, {"BONIFICO": "10.01.001", "POS": "10.01.001", "PAYPAL": "10.01.003"}.get(modo_inc, "10.01.002"))
                        acc_cred = get_conto_id(w_conn, esercizio.CONTO_CREDITI_SPONSOR)
                        mov_id = post_journal(w_conn, data_inc, rif_inc or "Incasso sponsor", f"Incasso da sponsor {spon_inc}", "COMMERCIALE_398",
                                              [(acc_fin, f"Incasso {spon_inc}", float(importo_inc), 0.0),
                                               (acc_cred, f"Credito v/Sponsor {spon_inc}", 0.0, float(importo_inc))])
                        w_conn.execute(
                            "INSERT INTO incassi_sponsor (sponsor_id, data_incasso, importo, modalita_pagamento, riferimento, movimento_id) VALUES (?, ?, ?, ?, ?, ?)",
                            [int(spon_dict[spon_inc]), str(data_inc), float(importo_inc), modo_inc, rif_inc.strip() or None, mov_id])
                    st.session_state["flash"] = f"Incasso di {solleciti.euro(importo_inc)} da {spon_inc} registrato."
                    st.rerun()
                except Exception as ex_inc:
                    st.error(f"Errore durante la registrazione dell'incasso: {ex_inc}")

    st.divider()
    st.markdown("### 📖 Registro Cronologico Sponsorizzazioni (D.M. 11/02/1997)")
    df_reg398 = leggi_df(
        """
        SELECT f.numero_fattura as N_Doc, f.data_fattura as Data, s.denominazione as Sponsor,
               f.imponibile as 'Imponibile (€)', f.iva_totale as 'IVA 22% (€)', f.totale_fattura as 'Totale (€)',
               f.iva_da_versare_50 as 'IVA 50% Erario (€)', f.stima_ires_3 as 'Stima IRES 24% su 3% (€)'
        FROM fatture_sponsor_398 f
        JOIN anagrafiche s ON f.sponsor_id = s.id
        ORDER BY f.id DESC
        """)
    st.dataframe(df_reg398, width="stretch")

# ---------------------------------------------------------
# 5. LAVORO SPORTIVO & RIMBORSI (D.LGS. 36/2021)
# ---------------------------------------------------------
CONTI_PAGAMENTO_COMPENSI = {"BONIFICO": "10.01.001", "PAYPAL": "10.01.003", "CONTANTI": "10.01.002"}

def pagina_lavoro_sportivo():
    st.subheader("⚽ Gestione Staff Tecnico, Compensi Sportivi e Trasferte Campionato")

    schede_collab = ["👥 Collaboratori", "💶 Compensi", "📊 Riepilogo annuale", "🚗 Rimborsi trasferta"]
    scheda_collab = scheda_attiva(schede_collab, "collab_scheda")
    ls = lavoro_sportivo
    AIUTO_ALTRA_PREVIDENZA = "Per esempio dipendente, iscritto a un'altra cassa o pensionato: l'aliquota INPS è più bassa e non si paga la quota per maternità e malattia."
    df_staff = leggi_df(
        "SELECT c.id, c.anagrafica_id, a.denominazione, a.codice_fiscale, c.mansione, c.tipo_contratto, c.compenso_pattuito, c.altra_previdenza "
        "FROM collaboratori_sportivi c JOIN anagrafiche a ON c.anagrafica_id = a.id ORDER BY a.denominazione")

    if scheda_collab == schede_collab[0]:
        if not df_staff.empty:
            st.dataframe(pd.DataFrame({
                "Collaboratore": df_staff["denominazione"], "Codice fiscale": df_staff["codice_fiscale"], "Mansione": df_staff["mansione"],
                "Contratto": df_staff["tipo_contratto"].map(lambda t: ls.CONTRATTI.get(t, t)),
                "Compenso pattuito (€)": df_staff["compenso_pattuito"],
                "Altra previdenza": df_staff["altra_previdenza"].map(lambda v: "Sì" if int(v or 0) else "")}), width="stretch", hide_index=True)
        else:
            st.info("Nessun collaboratore registrato: aggiungilo qui sotto.")

        df_persone = leggi_df("SELECT id, denominazione, codice_fiscale FROM anagrafiche WHERE tipo <> 'SPONSOR' AND tipo <> 'FORNITORE' ORDER BY denominazione")
        gia_coll = set(df_staff["anagrafica_id"].astype(int)) if not df_staff.empty else set()
        NUOVA = "— Nuova persona —"
        opzioni_pers = {NUOVA: None}
        opzioni_pers.update({f"{r.denominazione} ({r.codice_fiscale or 'CF mancante'})": int(r.id)
                             for r in df_persone.itertuples() if int(r.id) not in gia_coll})
        with st.form("nuovo_collaboratore", clear_on_submit=True):
            st.markdown("**➕ Nuovo collaboratore**")
            pers_sel = st.selectbox("Persona già in anagrafica (soci, dirigenti…) oppure nuova", list(opzioni_pers),
                                    help="Clicca e scrivi una parte del nome o del codice fiscale per filtrare l'elenco.")
            n1, n2 = st.columns(2)
            nuovo_nome = n1.text_input("Cognome e nome (solo per una nuova persona)")
            nuovo_cf = n2.text_input("Codice fiscale (solo per una nuova persona)")
            k1, k2, k3 = st.columns(3)
            mansione_c = k1.text_input("Mansione", placeholder="es. Allenatore prima squadra")
            contratto_c = k2.selectbox("Tipo di rapporto", list(ls.CONTRATTI), format_func=lambda t: ls.CONTRATTI[t])
            pattuito_c = k3.number_input("Compenso pattuito (€)", min_value=0.0, step=50.0)
            altra_c = st.checkbox("Già iscritto ad altra previdenza obbligatoria o pensionato", help=AIUTO_ALTRA_PREVIDENZA)
            if st.form_submit_button("Registra collaboratore"):
                anag_id_c = opzioni_pers[pers_sel]
                if anag_id_c is None and not nuovo_nome.strip():
                    st.error("Scegli una persona dall'elenco o scrivi cognome e nome di quella nuova.")
                elif not mansione_c.strip():
                    st.error("Indica la mansione.")
                else:
                    try:
                        with db_write() as w_conn:
                            if anag_id_c is None:
                                anag_id_c = w_conn.execute(
                                    "INSERT INTO anagrafiche (tipo, denominazione, codice_fiscale) VALUES ('COLLABORATORE_SPORTIVO', ?, ?)",
                                    [nuovo_nome.strip(), nuovo_cf.strip().upper() or None]).lastrowid
                            w_conn.execute(
                                "INSERT INTO collaboratori_sportivi (anagrafica_id, mansione, tipo_contratto, compenso_pattuito, altra_previdenza) VALUES (?, ?, ?, ?, ?)",
                                [int(anag_id_c), mansione_c.strip(), contratto_c, float(pattuito_c), int(altra_c)])
                        st.session_state["flash"] = "Collaboratore registrato."
                        st.rerun()
                    except Exception as ex_coll:
                        st.error(f"Errore durante la registrazione: {ex_coll}")

        if not df_staff.empty:
            with st.expander("✏️ Modifica o elimina un collaboratore"):
                coll_mod = {f"{r.denominazione} ({r.mansione})": r for r in df_staff.itertuples()}
                sel_mod = st.selectbox("Collaboratore", list(coll_mod), key="coll_mod_sel", index=None,
                                       placeholder="Scrivi il nome per cercare o scegli dall'elenco")
                r_mod = coll_mod[sel_mod] if sel_mod else None
                if r_mod is None:
                    st.info("Scegli il collaboratore da modificare.")
                else:
                    with st.form(f"modifica_collaboratore_{r_mod.id}"):
                        m1, m2, m3 = st.columns(3)
                        mansione_m = m1.text_input("Mansione", value=r_mod.mansione)
                        contratti_l = list(ls.CONTRATTI)
                        contratto_m = m2.selectbox("Tipo di rapporto", contratti_l, format_func=lambda t: ls.CONTRATTI[t],
                                                   index=contratti_l.index(r_mod.tipo_contratto) if r_mod.tipo_contratto in contratti_l else 0)
                        pattuito_m = m3.number_input("Compenso pattuito (€)", min_value=0.0, step=50.0, value=float(r_mod.compenso_pattuito or 0))
                        altra_m = st.checkbox("Già iscritto ad altra previdenza obbligatoria o pensionato", value=bool(int(r_mod.altra_previdenza or 0)),
                                              help=AIUTO_ALTRA_PREVIDENZA)
                        if st.form_submit_button("💾 Salva modifiche"):
                            try:
                                with db_write() as w_conn:
                                    w_conn.execute("UPDATE collaboratori_sportivi SET mansione = ?, tipo_contratto = ?, compenso_pattuito = ?, altra_previdenza = ? WHERE id = ?",
                                                   [mansione_m.strip() or r_mod.mansione, contratto_m, float(pattuito_m), int(altra_m), int(r_mod.id)])
                                st.session_state["flash"] = "Collaboratore aggiornato."
                                st.rerun()
                            except Exception as ex_mod:
                                st.error(f"Errore durante il salvataggio: {ex_mod}")
                    if st.button("🗑️ Elimina collaboratore", key=f"coll_del_{r_mod.id}"):
                        conn = get_ro_conn()
                        try:
                            n_comp = conn.execute("SELECT COUNT(*) FROM compensi_sportivi WHERE collaboratore_id = ?", [int(r_mod.id)]).fetchone()[0]
                        finally:
                            conn.close()
                        if n_comp:
                            st.error(f"Non si può eliminare: ha {n_comp} compensi registrati.")
                        else:
                            try:
                                with db_write() as w_conn:
                                    w_conn.execute("DELETE FROM collaboratori_sportivi WHERE id = ?", [int(r_mod.id)])
                                st.session_state["flash"] = "Collaboratore eliminato (la persona resta in anagrafica)."
                                st.rerun()
                            except Exception as ex_del:
                                st.error(f"Errore durante l'eliminazione: {ex_del}")

    if scheda_collab == schede_collab[1]:
        if not df_staff.empty:
            staff_dict = {f"{row['denominazione']} ({row['mansione']})": int(row["id"]) for _, row in df_staff.iterrows()}
            staff_righe = {int(r.id): r for r in df_staff.itertuples()}
            st.caption("Contributi e ritenute sono una stima per avere un'idea dei costi: vanno verificati con il consulente del lavoro.")

            with st.form("nuovo_compenso", clear_on_submit=True):
                staff_sel = st.selectbox("Seleziona Collaboratore Sportivo", list(staff_dict.keys()), index=None,
                                         placeholder="Scrivi il nome per cercare o scegli dall'elenco")
                c1, c2, c3 = st.columns(3)
                data_erog = c1.date_input("Data Erogazione", format="DD/MM/YYYY")
                anno_erog = str(data_erog.year)
                causale_c = c2.text_input("Causale", value="Compenso attività sportiva allenatore Mese")
                importo_lordo = c3.number_input("Importo Lordo (€)", min_value=0.01, step=50.0)
                pagato_con = st.selectbox("Netto pagato con", list(CONTI_PAGAMENTO_COMPENSI),
                                          help="Il compenso viene registrato anche in prima nota: costo lordo, netto pagato e ritenute da versare.")

                if st.form_submit_button("Eroga Compenso e Calcola Franchigie"):
                    if staff_sel is None:
                        st.error("Scegli il collaboratore.")
                        st.stop()
                    coll_sel = staff_righe[int(staff_dict[staff_sel])] if staff_sel else None
                    if coll_sel is not None and coll_sel.tipo_contratto == "VOLONTARIO_RIMBORSO":
                        st.error("Ai volontari non si pagano compensi, solo rimborsi delle spese documentate (scheda «🚗 Rimborsi trasferta»). "
                                 "Se è un collaboratore pagato, cambia il tipo di rapporto nella scheda «👥 Collaboratori».")
                    elif importo_lordo > 0 and staff_sel:
                        try:
                            coll_id = int(staff_dict[staff_sel])

                            conn = get_ro_conn()
                            try:
                                prev_prog = conn.execute(
                                    "SELECT COALESCE(SUM(importo_lordo), 0.0) as tot FROM compensi_sportivi "
                                    "WHERE collaboratore_id = ? AND strftime('%Y', data_erogazione) = ?",
                                    [coll_id, anno_erog]
                                ).fetchone()[0]
                            finally:
                                conn.close()

                            stima = ls.calcola(float(prev_prog), float(importo_lordo), data_erog.year, coll_sel.tipo_contratto,
                                               bool(int(coll_sel.altra_previdenza or 0)))
                            rit_inps, rit_irpef, importo_netto, new_prog = stima["ritenuta_inps"], stima["ritenuta_irpef"], stima["netto"], stima["progressivo"]

                            with db_write() as w_conn:
                                # Prima nota: costo lordo (e quota INPS della società) contro netto pagato e ritenute da versare
                                righe_comp = [(get_conto_id(w_conn, "40.01.001"), "Compenso lordo", float(importo_lordo), 0.0)]
                                if stima["inps_societa"] > 0:
                                    righe_comp.append((get_conto_id(w_conn, "40.01.007"), "Contributi INPS a carico della società (stima)", float(stima["inps_societa"]), 0.0))
                                righe_comp.append((get_conto_id(w_conn, CONTI_PAGAMENTO_COMPENSI[pagato_con]), "Netto pagato", 0.0, float(importo_netto)))
                                if rit_irpef > 0:
                                    righe_comp.append((get_conto_id(w_conn, "20.02.003"), "Ritenuta IRPEF da versare", 0.0, float(rit_irpef)))
                                if stima["contributo_inps"] > 0:
                                    righe_comp.append((get_conto_id(w_conn, "20.02.004"), "Contributi INPS da versare", 0.0, float(stima["contributo_inps"])))
                                coll_nome = staff_sel.split(" (")[0]
                                mov_comp = post_journal(w_conn, data_erog, f"Compenso {anno_erog}", f"{str(causale_c).strip()} - {coll_nome}", "ISTITUZIONALE", righe_comp)
                                w_conn.execute(
                                    "INSERT INTO compensi_sportivi (collaboratore_id, data_erogazione, causale, importo_lordo, progressivo_inps_anno, progressivo_irpef_anno, ritenuta_inps, ritenuta_irpef, importo_netto, movimento_id) "
                                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                    [coll_id, str(data_erog), str(causale_c).strip(), float(importo_lordo), float(new_prog), float(new_prog), float(rit_inps), float(rit_irpef), float(importo_netto), mov_comp]
                                )

                            st.session_state["flash"] = (f"Compenso erogato! Netto a pagare: {solleciti.euro(importo_netto)}, INPS a carico della società (stima): "
                                                         f"{solleciti.euro(stima['inps_societa'])} (Progressivo {anno_erog}: {solleciti.euro(new_prog)})")
                            st.rerun()
                        except Exception as ex_comp:
                            st.error(f"Errore durante l'erogazione del compenso: {ex_comp}")
            df_ultimi = leggi_df(
                "SELECT c.data_erogazione AS Data, a.denominazione AS Collaboratore, c.causale AS Causale, c.importo_lordo AS 'Lordo (€)', "
                "c.ritenuta_inps AS 'Ritenuta INPS (€)', c.ritenuta_irpef AS 'Ritenuta IRPEF (€)', c.importo_netto AS 'Netto (€)', "
                "c.progressivo_irpef_anno AS 'Progressivo anno (€)' "
                "FROM compensi_sportivi c JOIN collaboratori_sportivi s ON s.id = c.collaboratore_id JOIN anagrafiche a ON a.id = s.anagrafica_id "
                "ORDER BY c.data_erogazione DESC, c.id DESC LIMIT 100")
            if not df_ultimi.empty:
                st.markdown("**Ultimi compensi registrati**")
                st.dataframe(df_ultimi, width="stretch", hide_index=True)

            # Ritenute e contributi trattenuti o dovuti, da versare con F24
            saldi_rit = saldi_conti_prima_del(datetime.date.today() + datetime.timedelta(days=1))
            da_versare_irpef = round(-saldi_rit.get("20.02.003", 0.0), 2) + 0.0  # + 0.0 evita «-0,00»
            da_versare_inps = round(-saldi_rit.get("20.02.004", 0.0), 2) + 0.0
            with st.expander(f"🏦 Ritenute e contributi da versare (F24): IRPEF {solleciti.euro(da_versare_irpef)} · INPS {solleciti.euro(da_versare_inps)}"):
                st.caption("Importi accumulati dai compensi registrati e non ancora versati. Il versamento si fa con F24 (di norma entro il 16 del mese "
                           "successivo al pagamento): i codici tributo e le scadenze vanno confermati con il consulente del lavoro.")
                with st.form("versamento_f24", clear_on_submit=True):
                    w1, w2, w3, w4 = st.columns(4)
                    data_f24 = w1.date_input("Data versamento", format="DD/MM/YYYY")
                    vers_irpef = w2.number_input("IRPEF versata (€)", min_value=0.0, step=10.0, value=max(da_versare_irpef, 0.0))
                    vers_inps = w3.number_input("INPS versata (€)", min_value=0.0, step=10.0, value=max(da_versare_inps, 0.0))
                    conto_f24 = w4.selectbox("Pagato con", ["BONIFICO", "PAYPAL", "CONTANTI"])
                    if st.form_submit_button("Registra il versamento"):
                        tot_f24 = round(vers_irpef + vers_inps, 2)
                        if tot_f24 <= 0:
                            st.error("Indica almeno un importo versato.")
                        else:
                            try:
                                with db_write() as w_conn:
                                    righe_f24 = []
                                    if vers_irpef > 0:
                                        righe_f24.append((get_conto_id(w_conn, "20.02.003"), "Versamento ritenute IRPEF", float(vers_irpef), 0.0))
                                    if vers_inps > 0:
                                        righe_f24.append((get_conto_id(w_conn, "20.02.004"), "Versamento contributi INPS", float(vers_inps), 0.0))
                                    righe_f24.append((get_conto_id(w_conn, CONTI_PAGAMENTO_COMPENSI[conto_f24]), "Pagamento F24", 0.0, tot_f24))
                                    post_journal(w_conn, data_f24, "F24", "Versamento ritenute e contributi collaboratori sportivi", "ISTITUZIONALE", righe_f24)
                                st.session_state["flash"] = f"Versamento F24 di {solleciti.euro(tot_f24)} registrato in prima nota."
                                st.rerun()
                            except Exception as ex_f24:
                                st.error(f"Errore nella registrazione del versamento: {ex_f24}")
        else:
            st.warning("Registra prima un collaboratore nella scheda «👥 Collaboratori».")

    if scheda_collab == schede_collab[2]:
        st.markdown("#### 📊 Compensi dell'anno per collaboratore")
        st.caption("Anno solare (dal 1° gennaio al 31 dicembre), come per la Certificazione Unica. "
                   f"Nessun contributo INPS fino a {solleciti.euro(ls.FRANCHIGIA_INPS, 0)} e nessuna IRPEF fino a {solleciti.euro(ls.FRANCHIGIA_IRPEF, 0)} all'anno. "
                   "Contributi e ritenute sono una stima da verificare con il consulente del lavoro; le soglie valgono sul totale "
                   "dei compensi sportivi che la persona riceve nell'anno anche da altre società, qui si contano solo i nostri.")
        anni_comp = leggi_df("SELECT DISTINCT strftime('%Y', data_erogazione) AS anno FROM compensi_sportivi WHERE data_erogazione IS NOT NULL")
        anni_r = sorted({str(datetime.date.today().year)} | {a for a in anni_comp["anno"].dropna()}, reverse=True)
        anno_r = st.selectbox("Anno", anni_r, key="riep_anno")
        df_tot_comp = leggi_df(
            "SELECT collaboratore_id, COUNT(*) AS n, SUM(importo_lordo) AS lordo, SUM(ritenuta_inps) AS inps, SUM(ritenuta_irpef) AS irpef, "
            "SUM(importo_netto) AS netto FROM compensi_sportivi WHERE strftime('%Y', data_erogazione) = ? GROUP BY collaboratore_id", [anno_r])
        df_tot_rimb = leggi_df(
            "SELECT anagrafica_id, SUM(totale_rimborso) AS rimborsi FROM rimborsi_trasferta WHERE strftime('%Y', data_partita) = ? GROUP BY anagrafica_id", [anno_r])
        df_riep = ls.riepilogo_annuale(df_staff, df_tot_comp, df_tot_rimb, int(anno_r))
        if df_riep.empty:
            st.info("Nessun collaboratore registrato.")
        else:
            t1, t2, t3, t4, t5 = st.columns(5)
            t1.metric("Lordo", solleciti.euro(df_riep['Lordo (€)'].sum()))
            t2.metric("Ritenute INPS", solleciti.euro(df_riep['Ritenute INPS (€)'].sum()))
            t3.metric("Ritenute IRPEF", solleciti.euro(df_riep['Ritenute IRPEF (€)'].sum()))
            t4.metric("Netto pagato", solleciti.euro(df_riep['Netto (€)'].sum()))
            t5.metric("INPS a carico società", solleciti.euro(df_riep['INPS a carico società (stima €)'].sum()))
            st.dataframe(df_riep, width="stretch", hide_index=True)
            df_det = leggi_df(
                "SELECT a.denominazione AS Collaboratore, c.data_erogazione AS Data, c.causale AS Causale, c.importo_lordo AS 'Lordo (€)', "
                "c.ritenuta_inps AS 'Ritenuta INPS (€)', c.ritenuta_irpef AS 'Ritenuta IRPEF (€)', c.importo_netto AS 'Netto (€)' "
                "FROM compensi_sportivi c JOIN collaboratori_sportivi s ON s.id = c.collaboratore_id JOIN anagrafiche a ON a.id = s.anagrafica_id "
                "WHERE strftime('%Y', c.data_erogazione) = ? ORDER BY a.denominazione, c.data_erogazione", [anno_r])
            file_riep = excel_da_fogli([("Riepilogo", df_riep), ("Dettaglio compensi", df_det)],
                                       f"Compensi sportivi {NOME_SOCIETA} - anno {anno_r}".replace("  ", " "))
            st.download_button(f"📥 Scarica il riepilogo {anno_r} (.xlsx)", file_riep, file_name=f"compensi_sportivi_{anno_r}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    if scheda_collab == schede_collab[3]:
        df_anag_sport = leggi_df("SELECT id, denominazione FROM anagrafiche WHERE tipo IN ('SOCIO_CALCIATORE', 'ALTRO', 'COLLABORATORE_SPORTIVO') ORDER BY denominazione")

        if not df_anag_sport.empty:
            a_dict = {row["denominazione"]: int(row["id"]) for _, row in df_anag_sport.iterrows()}
            with st.form("nuovo_rimborso", clear_on_submit=True):
                atleta_sel = st.selectbox("Atleta / Dirigente in Trasferta", list(a_dict.keys()), index=None,
                                          placeholder="Scrivi il nome per cercare o scegli dall'elenco")

                r1, r2, r3 = st.columns(3)
                data_partita = r1.date_input("Data Partita di Campionato")
                incontro = r2.text_input("Incontro / Gara", value="Squadra Casa vs Squadra Ospite")
                luogo = r3.text_input("Luogo Trasferta")

                r4, r5, r6 = st.columns(3)
                km = r4.number_input("Km Percorsi", min_value=0.0)
                tariffa_aci = r5.number_input("Tariffa ACI per Km (€)", value=0.25)
                spese_doc = r6.number_input("Spese Piè di Lista (Autostrada/Pasto €)", min_value=0.0)

                if st.form_submit_button("Registra Distinta Rimborso Trasferta"):
                    if atleta_sel is None:
                        st.error("Scegli la persona che ha fatto la trasferta.")
                        st.stop()
                    tot_rimborso = (km * tariffa_aci) + spese_doc
                    if tot_rimborso > 0:
                        try:
                            with db_write() as w_conn:
                                w_conn.execute(
                                    "INSERT INTO rimborsi_trasferta (anagrafica_id, data_partita, incontro_calcio, luogo_trasferta, km_percorsi, tariffa_aci, spese_pie_di_lista, totale_rimborso) "
                                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                                    [int(a_dict[atleta_sel]), str(data_partita), str(incontro).strip(), str(luogo).strip(), float(km), float(tariffa_aci), float(spese_doc), float(tot_rimborso)]
                                )
                            st.session_state["flash"] = f"Rimborso trasferta di {solleciti.euro(tot_rimborso)} registrato per {atleta_sel}!"
                            st.rerun()
                        except Exception as ex_r:
                            st.error(f"Errore durante il salvataggio del rimborso: {ex_r}")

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


CONTI_PAGAMENTO_SPESE = {"BONIFICO": "10.01.001", "POS / CARTA": "10.01.001", "PAYPAL": "10.01.003", "CONTANTI": "10.01.002"}

def _righe_segno(conto_dare, conto_avere, descr_dare, descr_avere, importo):
    """Scrittura a due righe; con importo negativo (nota di credito) dare e avere si scambiano."""
    importo = round(float(importo), 2)
    if importo < 0:
        return [(conto_avere, descr_avere, -importo, 0.0), (conto_dare, descr_dare, 0.0, -importo)]
    return [(conto_dare, descr_dare, importo, 0.0), (conto_avere, descr_avere, 0.0, importo)]

def registra_spesa(w_conn, fornitore_id, nome_fornitore, numero, data_doc, descrizione, categoria, totale, iva, modo_pagamento,
                   xml_base64=None, data_scadenza=None):
    """Spesa in prima nota per il totale lordo (l'IVA sugli acquisti è un costo) e nel registro delle spese; l'IVA resta come dato informativo.
    modo_pagamento: chiave di CONTI_PAGAMENTO_SPESE, oppure None se è da pagare (debito verso il fornitore)."""
    conto_avere = CONTI_PAGAMENTO_SPESE[modo_pagamento] if modo_pagamento else "20.01.001"
    righe = _righe_segno(get_conto_id(w_conn, categoria), get_conto_id(w_conn, conto_avere), descrizione,
                         "Pagamento" if modo_pagamento else "Debito verso fornitore", totale)
    mov = post_journal(w_conn, data_doc, numero or "Spesa", f"{descrizione} - {nome_fornitore}", "ISTITUZIONALE", righe)
    w_conn.execute(
        "INSERT INTO fatture_passive (fornitore_id, numero_doc, data_doc, causale_spesa, imponibile, iva, totale, categoria_spesa, "
        "modalita_pagamento, data_pagamento, movimento_id, movimento_pagamento_id, xml_base64, data_scadenza) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [int(fornitore_id), numero, str(data_doc), descrizione, round(float(totale) - float(iva), 2), float(iva), float(totale), categoria,
         modo_pagamento, str(data_doc) if modo_pagamento else None, mov, mov if modo_pagamento else None, xml_base64, data_scadenza])
    return mov

def registra_pagamento_spesa(w_conn, riga, data_pagamento, modo):
    """Chiude il debito verso il fornitore: scrittura di pagamento in prima nota e spesa segnata come pagata.
    riga: spesa da pagare con id, numero_doc, fornitore, totale; modo: chiave di CONTI_PAGAMENTO."""
    mov_pag = post_journal(w_conn, data_pagamento, riga["numero_doc"] or "Spesa", f"Pagamento a {riga['fornitore']}", "ISTITUZIONALE",
                           [(get_conto_id(w_conn, "20.01.001"), "Chiusura debito verso fornitore", float(riga["totale"]), 0.0),
                            (get_conto_id(w_conn, CONTI_PAGAMENTO_SPESE[modo]), "Pagamento", 0.0, float(riga["totale"]))])
    w_conn.execute("UPDATE fatture_passive SET modalita_pagamento = ?, data_pagamento = ?, movimento_pagamento_id = ? WHERE id = ?",
                   [modo, str(data_pagamento), mov_pag, int(riga["id"])])
    return mov_pag

def registra_fattura_sponsor(w_conn, numero, data_fat, sponsor_id, nome_sponsor, oggetto, imponibile, aliquota, iva_totale, totale, xml_base64=None):
    """Fattura emessa allo sponsor (regime 398/91): credito per il totale, ricavo per l'imponibile, IVA a debito."""
    iva_da_versare_50 = round(iva_totale * 0.50, 2)
    # Legge 398/91: reddito imponibile forfettario = 3% dei proventi; IRES 24% su quel reddito (IRAP esclusa)
    stima_ires_3 = round(imponibile * 0.03 * 0.24, 2)
    w_conn.execute(
        "INSERT INTO fatture_sponsor_398 (numero_fattura, data_fattura, sponsor_id, oggetto_contratto, imponibile, aliquota_iva, iva_totale, "
        "totale_fattura, iva_da_versare_50, stima_ires_3, xml_base64) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [str(numero).strip(), str(data_fat), int(sponsor_id), str(oggetto).strip(), float(imponibile), float(aliquota), float(iva_totale),
         float(totale), iva_da_versare_50, stima_ires_3, xml_base64])
    righe_journal = [
        (get_conto_id(w_conn, "10.02.002"), f"Credito v/Sponsor {nome_sponsor}", float(totale), 0.0),
        (get_conto_id(w_conn, "50.02.001"), "Ricavo Sponsor 398", 0.0, float(imponibile)),
    ]
    if iva_totale:
        righe_journal.append((get_conto_id(w_conn, "20.02.001"), f"IVA {aliquota:g}% Commerciale a Debito", 0.0, float(iva_totale)))
    return post_journal(w_conn, data_fat, numero, f"Fattura Sponsor {nome_sponsor}", "COMMERCIALE_398", righe_journal)

def anagrafica_da_fattura(w_conn, tipo, soggetto):
    """Fornitore o sponsor della fattura elettronica: lo stesso se esiste già (stessa partita IVA o codice fiscale), altrimenti nuovo.
    Dell'anagrafica esistente si completano solo i dati mancanti."""
    piva, cf = soggetto.get("partita_iva"), soggetto.get("codice_fiscale")
    trovato = w_conn.execute(
        "SELECT id FROM anagrafiche WHERE tipo = ? AND ((partita_iva IS NOT NULL AND partita_iva = ?) OR (codice_fiscale IS NOT NULL AND UPPER(codice_fiscale) = UPPER(?))) "
        "ORDER BY id LIMIT 1", [tipo, piva or "", cf or ""]).fetchone()
    campi = ["partita_iva", "codice_fiscale", "indirizzo", "cap", "comune", "provincia", "codice_destinatario"]
    if trovato:
        aid = int(trovato[0])
        for campo in campi:
            if soggetto.get(campo):
                w_conn.execute(f"UPDATE anagrafiche SET {campo} = ? WHERE id = ? AND ({campo} IS NULL OR {campo} = '' OR {campo} = '0000000')",
                               [soggetto[campo], aid])
        return aid
    return int(w_conn.execute(
        "INSERT INTO anagrafiche (tipo, denominazione, " + ", ".join(campi) + ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [tipo, soggetto["denominazione"]] + [soggetto.get(c) or (None if c != "codice_destinatario" else "0000000") for c in campi]).lastrowid)

def importa_fatture_elettroniche(chiave):
    """Caricamento dei file delle fatture elettroniche (XML o p7m): le ricevute dai fornitori diventano spese, quelle emesse
    agli sponsor fatture 398/91; fornitori e sponsor nuovi entrano in anagrafica da soli e le fatture già caricate si saltano."""
    with st.expander("📥 Importa fatture elettroniche (file XML o p7m, anche scaricati dal cassetto fiscale)"):
        societa = dati_societa()
        if not (societa.get("partita_iva") or societa.get("codice_fiscale")):
            st.warning("Completa partita IVA o codice fiscale dell'associazione (pagina Ricevute, in alto): servono per capire se una fattura è ricevuta o emessa.")
            return
        st.caption("Le fatture ricevute vanno nelle spese per il totale lordo (l'IVA resta come dato informativo); quelle emesse agli sponsor "
                   "tra le fatture 398/91 con l'IVA a debito. Fornitori e sponsor nuovi entrano in anagrafica da soli; il file resta salvato con la fattura.")
        files = st.file_uploader("File delle fatture", type=["xml", "p7m"], accept_multiple_files=True, key=f"fe_file_{chiave}")
        if not files:
            return
        lette = []
        for file_fe in files:
            try:
                testo_xml, fatture_fe = fattura_xml.leggi_file(file_fe.name, file_fe.getvalue())
            except Exception as ex_fe:
                st.error(f"{file_fe.name}: {ex_fe}")
                continue
            for fe in fatture_fe:
                verso = fattura_xml.direzione(fe, societa.get("partita_iva"), societa.get("codice_fiscale"))
                if verso is None:
                    st.error(f"{file_fe.name}: la fattura {fe['numero']} non è intestata all'associazione né emessa da lei.")
                else:
                    lette.append((file_fe.name, base64.b64encode(testo_xml).decode("ascii"), fe, verso))
        if not lette:
            return

        df_cat_fe = leggi_df("SELECT codice, nome FROM piano_dei_conti WHERE livello = 3 AND tipo = 'COSTO' ORDER BY codice")
        categorie_fe = {f"{r.nome} ({r.codice})": r.codice for r in df_cat_fe.itertuples()}
        per_codice = {v: k for k, v in categorie_fe.items()}
        df_passive = leggi_df("SELECT f.numero_doc, f.data_doc, f.categoria_spesa, a.partita_iva, a.codice_fiscale FROM fatture_passive f "
                              "JOIN anagrafiche a ON a.id = f.fornitore_id ORDER BY f.id")
        df_attive = leggi_df("SELECT numero_fattura, data_fattura FROM fatture_sponsor_398")
        righe_fe, viste = [], set()
        for nome_f, _, fe, verso in lette:
            altro = fe["cedente"] if verso == "PASSIVA" else fe["cessionario"]
            ident = {x for x in (altro["partita_iva"], altro["codice_fiscale"]) if x}
            chiave_fe = (verso, frozenset(ident), fe["numero"], fe["data"])
            doppia = chiave_fe in viste  # stessa fattura caricata due volte (es. XML e p7m)
            viste.add(chiave_fe)
            if verso == "PASSIVA":
                stesse = df_passive[df_passive["partita_iva"].isin(ident) | df_passive["codice_fiscale"].isin(ident)]
                gia = bool(((stesse["numero_doc"] == fe["numero"]) & (stesse["data_doc"] == fe["data"])).any())
                categoria = per_codice.get(stesse["categoria_spesa"].iloc[-1]) if not stesse.empty else None  # come l'ultima spesa del fornitore
            else:
                gia = bool(((df_attive["numero_fattura"] == fe["numero"]) & (df_attive["data_fattura"].str[:4] == fe["data"][:4])).any())
                categoria = None
            gia = gia or doppia
            righe_fe.append({"Importa": not gia, "Tipo": "Ricevuta (spesa)" if verso == "PASSIVA" else "Emessa (sponsor)",
                             "Data": datetime.date.fromisoformat(fe["data"]), "Numero": fe["numero"], "Fornitore o sponsor": altro["denominazione"],
                             "Descrizione": fe["descrizione"], "Totale (€)": fe["totale"], "di cui IVA (€)": fe["iva"],
                             "Già caricata": "sì" if gia else "", "Categoria": categoria,
                             "Pagamento": "Da pagare" if verso == "PASSIVA" else ""})
        ed_fe = st.data_editor(pd.DataFrame(righe_fe), hide_index=True, width="stretch", key=f"fe_tab_{chiave}",
                               disabled=["Tipo", "Data", "Numero", "Fornitore o sponsor", "Totale (€)", "di cui IVA (€)", "Già caricata"],
                               column_config={
                                   "Data": st.column_config.DateColumn(format="DD/MM/YYYY"),
                                   "Totale (€)": st.column_config.NumberColumn(format="%.2f"),
                                   "di cui IVA (€)": st.column_config.NumberColumn(format="%.2f"),
                                   "Categoria": st.column_config.SelectboxColumn(options=list(categorie_fe), width="large",
                                                                                 help="Solo per le spese: conto di costo."),
                                   "Pagamento": st.column_config.SelectboxColumn(options=["Da pagare"] + [f"Pagata con {m}" for m in CONTI_PAGAMENTO_SPESE] + [""],
                                                                                 help="Solo per le spese. Se la paghi dopo, registra il pagamento dalla lista delle spese da pagare.")})
        st.caption("Le fatture già caricate non sono spuntate. Per le spese scegli la categoria: l'app propone quella dell'ultima spesa dello stesso fornitore. "
                   "Le fatture emesse arrivano come credito verso lo sponsor: l'incasso si registra quando arriva il pagamento.")
        if st.button("💾 Importa le fatture spuntate", type="primary", key=f"fe_importa_{chiave}"):
            scelte = [(i, r) for i, r in ed_fe.iterrows() if r["Importa"]]
            mancano = [r["Numero"] for i, r in scelte if lette[i][3] == "PASSIVA" and not r["Categoria"]]
            note_attive = [r["Numero"] for i, r in scelte if lette[i][3] == "ATTIVA" and lette[i][2]["totale"] < 0]
            if not scelte:
                st.error("Spunta almeno una fattura da importare.")
            elif mancano:
                st.error("Scegli la categoria per le spese: " + ", ".join(mancano) + ".")
            elif note_attive:
                st.error("Le note di credito emesse vanno registrate a mano (pagina Sponsor): " + ", ".join(note_attive) + ".")
            else:
                try:
                    with db_write() as w_conn:
                        for i, r in scelte:
                            _, xml_b64, fe, verso = lette[i]
                            if verso == "PASSIVA":
                                fid = anagrafica_da_fattura(w_conn, "FORNITORE", fe["cedente"])
                                modo = None if r["Pagamento"] in ("Da pagare", "", None) else str(r["Pagamento"]).replace("Pagata con ", "")
                                registra_spesa(w_conn, fid, fe["cedente"]["denominazione"], fe["numero"], fe["data"],
                                               str(r["Descrizione"] or "").strip() or "Fattura " + fe["numero"], categorie_fe[r["Categoria"]],
                                               fe["totale"], fe["iva"], modo, xml_b64, fe["scadenza"])
                            else:
                                # Il numero è quello della fattura elettronica già emessa: si controlla solo che non sia già registrato
                                if w_conn.execute("SELECT COUNT(*) FROM fatture_sponsor_398 WHERE numero_fattura = ? AND substr(data_fattura, 1, 4) = ?",
                                                  [fe["numero"], fe["data"][:4]]).fetchone()[0]:
                                    raise ValueError(f"la fattura emessa {fe['numero']} del {fe['data'][:4]} è già registrata")
                                sid = anagrafica_da_fattura(w_conn, "SPONSOR", fe["cessionario"])
                                aliquote = [a["aliquota"] for a in fe["aliquote"] if a["imposta"]]
                                registra_fattura_sponsor(w_conn, fe["numero"], fe["data"], sid, fe["cessionario"]["denominazione"],
                                                         str(r["Descrizione"] or "").strip() or "Sponsorizzazione", fe["imponibile"],
                                                         aliquote[0] if aliquote else 0.0, fe["iva"], fe["totale"], xml_b64)
                    st.session_state["flash"] = f"{len(scelte)} fatture elettroniche importate."
                    st.rerun()
                except Exception as ex_imp:
                    st.error(f"Fatture non importate (nessuna è stata salvata): {ex_imp}")

def pagina_spese():
    st.subheader("🧾 Spese e fornitori")
    st.caption("Registra ogni spesa (affitto campi, materiale, visite mediche, utenze…): l'app la scrive in prima nota da sola. "
               "Se non è ancora pagata resta come debito verso il fornitore finché non registri il pagamento.")
    CONTI_PAGAMENTO = CONTI_PAGAMENTO_SPESE
    importa_fatture_elettroniche("spese")
    df_cat = leggi_df("SELECT id, codice, nome FROM piano_dei_conti WHERE livello = 3 AND tipo = 'COSTO' ORDER BY codice")
    categorie = {f"{r.nome} ({r.codice})": r.codice for r in df_cat.itertuples()}
    df_forn = leggi_df("SELECT id, denominazione, partita_iva, codice_fiscale FROM anagrafiche WHERE tipo = 'FORNITORE' ORDER BY denominazione")
    NUOVO = "— Nuovo fornitore —"
    fornitori = {NUOVO: None}
    fornitori.update({r.denominazione: int(r.id) for r in df_forn.itertuples()})

    with st.form("nuova_spesa", clear_on_submit=True):
        st.markdown("**➕ Nuova spesa**")
        f1, f2, f3 = st.columns(3)
        data_sp = f1.date_input("Data del documento", format="DD/MM/YYYY")
        forn_sel = f2.selectbox("Fornitore", list(fornitori))
        num_sp = f3.text_input("N° fattura / scontrino / ricevuta")
        n1, n2 = st.columns(2)
        nuovo_forn = n1.text_input("Nome del nuovo fornitore (solo se nuovo)")
        nuovo_piva = n2.text_input("Partita IVA o codice fiscale del nuovo fornitore")
        d1, d2 = st.columns([2, 1])
        descr_sp = d1.text_input("Descrizione", placeholder="es. Affitto campo ottobre, 20 palloni, visite mediche")
        cat_sp = d2.selectbox("Categoria", list(categorie))
        i1, i2, i3 = st.columns(3)
        totale_sp = i1.number_input("Totale pagato o da pagare (€)", min_value=0.0, step=10.0,
                                    help="IVA compresa: per l'associazione l'IVA sugli acquisti è un costo.")
        iva_sp = i2.number_input("di cui IVA (€)", min_value=0.0, step=1.0)
        stato_sp = i3.selectbox("Pagamento", [f"Pagata con {m}" for m in CONTI_PAGAMENTO] + ["Da pagare"])
        if st.form_submit_button("💾 Registra la spesa", type="primary"):
            nome_forn = nuovo_forn.strip() if fornitori[forn_sel] is None else forn_sel
            if not nome_forn:
                st.error("Scegli il fornitore o scrivi il nome di quello nuovo.")
            elif totale_sp <= 0:
                st.error("Indica l'importo della spesa.")
            elif iva_sp > totale_sp:
                st.error("L'IVA non può superare il totale.")
            else:
                modo_sp = None if stato_sp == "Da pagare" else stato_sp.replace("Pagata con ", "")
                try:
                    with db_write() as w_conn:
                        id_forn = fornitori[forn_sel]
                        if id_forn is None:
                            codice_id = nuovo_piva.strip().upper()
                            id_forn = w_conn.execute(
                                "INSERT INTO anagrafiche (tipo, denominazione, partita_iva, codice_fiscale) VALUES ('FORNITORE', ?, ?, ?)",
                                [nome_forn, codice_id if codice_id.isdigit() else None, None if codice_id.isdigit() else (codice_id or None)]).lastrowid
                        registra_spesa(w_conn, id_forn, nome_forn, num_sp.strip(), data_sp, descr_sp.strip() or cat_sp.split(" (")[0],
                                       categorie[cat_sp], totale_sp, iva_sp, modo_sp)
                    st.session_state["flash"] = f"Spesa di {solleciti.euro(totale_sp)} registrata" + (" e pagata." if modo_sp else ": risulta da pagare.")
                    st.rerun()
                except Exception as ex_sp:
                    st.error(f"Errore nella registrazione della spesa: {ex_sp}")

    df_sp = leggi_df(
        "SELECT f.id, f.data_doc, a.denominazione AS fornitore, f.numero_doc, f.causale_spesa, f.categoria_spesa, f.totale, f.iva, "
        "f.modalita_pagamento, f.data_pagamento, f.data_scadenza FROM fatture_passive f JOIN anagrafiche a ON a.id = f.fornitore_id ORDER BY f.data_doc DESC, f.id DESC")
    nomi_cat = {r.codice: r.nome for r in df_cat.itertuples()}
    da_pagare = df_sp[df_sp["data_pagamento"].isna()] if not df_sp.empty else df_sp
    if not da_pagare.empty:
        with st.expander(f"⏳ Spese da pagare: {len(da_pagare)}, totale {solleciti.euro(da_pagare['totale'].sum())}", expanded=True):
            st.caption("Il pagamento si può registrare anche dalla «Prima nota».")
            opz_pag = {f"{r.fornitore} · {r.numero_doc or 's.n.'} del {pd.to_datetime(r.data_doc).strftime('%d/%m/%Y')} · {solleciti.euro(float(r.totale))}"
                       + (f" · scade il {pd.to_datetime(r.data_scadenza).strftime('%d/%m/%Y')}" if pd.notna(r.data_scadenza) and r.data_scadenza else ""): int(r.id)
                       for r in da_pagare.itertuples()}
            scadute = da_pagare[da_pagare["data_scadenza"].notna() & (da_pagare["data_scadenza"] < datetime.date.today().isoformat())]
            if not scadute.empty:
                st.warning(f"⚠️ {len(scadute)} spese con la scadenza di pagamento già passata: {solleciti.euro(scadute['totale'].sum())}")
            with st.form("paga_spesa"):
                q1, q2, q3 = st.columns([3, 1, 1])
                sp_sel = q1.selectbox("Spesa", list(opz_pag))
                data_pag_sp = q2.date_input("Pagata il", format="DD/MM/YYYY")
                modo_pag_sp = q3.selectbox("Con", list(CONTI_PAGAMENTO))
                if st.form_submit_button("✅ Registra il pagamento"):
                    riga_sp = da_pagare[da_pagare["id"] == opz_pag[sp_sel]].iloc[0]
                    try:
                        with db_write() as w_conn:
                            registra_pagamento_spesa(w_conn, riga_sp, data_pag_sp, modo_pag_sp)
                        st.session_state["flash"] = f"Pagamento a {riga_sp['fornitore']} registrato."
                        st.rerun()
                    except Exception as ex_pag:
                        st.error(f"Errore nella registrazione del pagamento: {ex_pag}")

    st.markdown("**📒 Registro delle spese**")
    if df_sp.empty:
        st.info("Nessuna spesa registrata.")
    else:
        ini_s, fin_s, etich_s = esercizio_corrente()
        nell_es = df_sp[(df_sp["data_doc"] >= str(ini_s)) & (df_sp["data_doc"] <= str(fin_s))]
        if not nell_es.empty:
            per_cat = nell_es.groupby("categoria_spesa")["totale"].sum().sort_values(ascending=False)
            st.caption(f"Esercizio {etich_s}: {solleciti.euro(nell_es['totale'].sum())} — " +
                       " · ".join(f"{nomi_cat.get(c, c)} {solleciti.euro(v)}" for c, v in per_cat.items()))
        st.dataframe(pd.DataFrame({
            "Data": pd.to_datetime(df_sp["data_doc"]).dt.strftime("%d/%m/%Y"), "Fornitore": df_sp["fornitore"], "Documento": df_sp["numero_doc"],
            "Descrizione": df_sp["causale_spesa"], "Categoria": df_sp["categoria_spesa"].map(lambda c: nomi_cat.get(c, c)),
            "Totale (€)": df_sp["totale"], "IVA (€)": df_sp["iva"],
            "Pagata": df_sp.apply(lambda r: f"{pd.to_datetime(r['data_pagamento']).strftime('%d/%m/%Y')} ({r['modalita_pagamento']})"
                                  if pd.notna(r["data_pagamento"]) else "⏳ da pagare", axis=1)}), width="stretch", hide_index=True)
        correggi_spesa(df_sp, categorie)


def correggi_spesa(df_sp, categorie):
    """Correzione o eliminazione di una spesa dal registro: si aggiornano insieme il registro e le scritture di prima nota
    (acquisto e, se pagata a parte, pagamento)."""
    with st.expander("✏️ Correggi o elimina una spesa"):
        etichette_sp = {f"{pd.to_datetime(r.data_doc).strftime('%d/%m/%Y')} · {r.fornitore} · {r.numero_doc or 's.n.'} · {r.causale_spesa} · {solleciti.euro(float(r.totale))}": int(r.id)
                        for r in df_sp.itertuples()}
        sp_id = st.selectbox("Spesa da correggere", list(etichette_sp.values()), index=None, placeholder="Scrivi per cercare (fornitore, descrizione…)",
                             format_func=lambda i: next(k for k, v in etichette_sp.items() if v == i), key="sp_corr_sel")
        if sp_id is None:
            return
        r = leggi_df("SELECT * FROM fatture_passive WHERE id = ?", [sp_id]).iloc[0]
        mov_acq = int(r["movimento_id"]) if pd.notna(r["movimento_id"]) else None
        mov_pag = int(r["movimento_pagamento_id"]) if pd.notna(r["movimento_pagamento_id"]) else None
        pagata_insieme = mov_pag is not None and mov_pag == mov_acq
        if mov_acq is None:
            st.warning("Questa spesa non ha una scrittura di prima nota collegata: la correzione cambia solo il registro.")
        codici_cat = list(categorie.values())
        with st.form(f"correggi_spesa_{sp_id}"):
            c1, c2 = st.columns(2)
            data_c = c1.date_input("Data del documento", value=pd.to_datetime(r["data_doc"]).date(), format="DD/MM/YYYY")
            num_c = c2.text_input("N° documento", value=str(r["numero_doc"] or ""))
            descr_c = st.text_input("Descrizione", value=str(r["causale_spesa"] or ""))
            cat_c = st.selectbox("Categoria", codici_cat, index=codici_cat.index(r["categoria_spesa"]) if r["categoria_spesa"] in codici_cat else 0,
                                 format_func=lambda c: next(k for k, v in categorie.items() if v == c))
            i1, i2 = st.columns(2)
            tot_c = i1.number_input("Totale (€)", value=float(r["totale"]), step=10.0, help="Negativo per una nota di credito.")
            iva_c = i2.number_input("di cui IVA (€)", value=float(r["iva"] or 0), step=1.0)
            if st.form_submit_button("💾 Salva la correzione", type="primary"):
                if not tot_c:
                    st.error("Il totale non può essere zero: per togliere la spesa usa «Elimina».")
                elif abs(iva_c) > abs(tot_c):
                    st.error("L'IVA non può superare il totale.")
                else:
                    try:
                        with db_write() as w_conn:
                            nome_f = w_conn.execute("SELECT denominazione FROM anagrafiche WHERE id = ?", [int(r["fornitore_id"])]).fetchone()[0]
                            w_conn.execute("UPDATE fatture_passive SET data_doc = ?, numero_doc = ?, causale_spesa = ?, categoria_spesa = ?, totale = ?, iva = ?, "
                                           "imponibile = ? WHERE id = ?",
                                           [str(data_c), num_c.strip(), descr_c.strip(), cat_c, round(float(tot_c), 2), round(float(iva_c), 2),
                                            round(float(tot_c) - float(iva_c), 2), int(sp_id)])
                            if mov_acq is not None:
                                conto_av = CONTI_PAGAMENTO_SPESE.get(r["modalita_pagamento"], "10.01.001") if pagata_insieme else "20.01.001"
                                righe_c = _righe_segno(get_conto_id(w_conn, cat_c), get_conto_id(w_conn, conto_av), descr_c.strip(),
                                                       "Pagamento" if pagata_insieme else "Debito verso fornitore", tot_c)
                                riscrivi_movimento(w_conn, mov_acq, righe_c, data_c, num_c.strip() or "Spesa", f"{descr_c.strip()} - {nome_f}")
                            if mov_pag is not None and not pagata_insieme:
                                # pagamento registrato a parte: cambia solo l'importo, data e conto restano quelli del pagamento
                                cassa = w_conn.execute("SELECT sottoconto_id FROM righe_prima_nota WHERE movimento_id = ? AND sottoconto_id <> ? LIMIT 1",
                                                      [mov_pag, get_conto_id(w_conn, "20.01.001")]).fetchone()
                                if cassa:
                                    riscrivi_movimento(w_conn, mov_pag, _righe_segno(get_conto_id(w_conn, "20.01.001"), int(cassa[0]),
                                                                                     "Chiusura debito verso fornitore", "Pagamento", tot_c))
                        st.session_state["flash"] = "Spesa corretta, anche in prima nota."
                        st.rerun()
                    except Exception as ex_c:
                        st.error(f"Errore nella correzione: {ex_c}")
        conferma_c = st.checkbox("Confermo di voler eliminare questa spesa" + (" e il suo pagamento" if mov_pag and not pagata_insieme else ""),
                                 key=f"sp_corr_conf_{sp_id}")
        if st.button("🗑️ Elimina la spesa", disabled=not conferma_c, key=f"sp_corr_del_{sp_id}"):
            try:
                with db_write() as w_conn:
                    w_conn.execute("DELETE FROM fatture_passive WHERE id = ?", [int(sp_id)])
                    for m in {x for x in (mov_acq, mov_pag) if x is not None}:
                        w_conn.execute("DELETE FROM righe_prima_nota WHERE movimento_id = ?", [m])
                        w_conn.execute("DELETE FROM movimenti_prima_nota WHERE id = ?", [m])
                st.session_state["flash"] = "Spesa eliminata, con le sue scritture di prima nota."
                st.rerun()
            except Exception as ex_d:
                st.error(f"Errore nell'eliminazione: {ex_d}")


def segno_disciplina(situazione):
    """Segnalino da accostare al nome in elenchi e menu."""
    if not situazione:
        return ""
    return " ⛔ squalificato" if situazione[0] == "SQUALIFICATO" else " ⚠️ diffidato"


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
