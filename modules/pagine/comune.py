"""Funzioni e costanti usate da più pagine (e dall'avvio in app.py)."""
import base64
import datetime
import io
import json
import re
import threading
import time
import pandas as pd
import streamlit as st
from contextlib import contextmanager
from modules import backup, disciplina, esercizio, incarichi, qualifiche, quote, ricevuta_pdf, solleciti, utenti
from modules.db import ERRORE_ESERCIZIO_CHIUSO, connessione_replica, get_connection

# Versione dello schema e valori letti dai Secrets: li riscrive app.py a ogni apertura di pagina
VERSIONE_SCHEMA_DB = None
ENTE_TESSERAMENTO = ""
NOME_SOCIETA = ""
ACCESSI_PERSONALI = False


# ---------------------------------------------------------
# ACCESSO: utenti personali (pagina «Utenti e registro») oppure password generale
# APP_PASSWORD dei Secrets, che resta l'accesso d'emergenza dell'amministratore
# ---------------------------------------------------------
ACCESSO_GENERALE = {"id": None, "nome_utente": "", "nome": "Amministratore (password generale)", "ruolo": "ADMIN",
                    "squadre": [], "cambio_password": False}

def utente_corrente():
    return (st.session_state.get("utente") if ACCESSI_PERSONALI else None) or ACCESSO_GENERALE

def etichetta_utente(utente):
    return f"{utente['nome']} ({utente['nome_utente']})" if utente.get("nome_utente") else utente["nome"]

def pagina_corrente():
    # titolo della pagina aperta: lo annota app.py nella sessione dopo aver preparato il menu
    return st.session_state.get("_pagina_corrente", "")

def pagine_menu():
    """Le pagine del menu di questa sessione (le prepara app.py a ogni apertura, secondo il ruolo)."""
    return st.session_state.get("_pagine_menu", {})

def scrivi_accesso(operazione):
    """Scritture legate all'accesso (tentativi, cambio password): valgono anche per i profili di sola consultazione."""
    conn = get_connection()
    try:
        risultato = operazione(conn)
        conn.commit()
        return risultato
    finally:
        conn.close()

def _cambia_password(utente, nuova):
    def scrivi(conn):
        conn.execute("UPDATE utenti SET password_hash = ?, cambio_password = 0 WHERE id = ?", [utenti.cifra_password(nuova), utente["id"]])
        utenti.annota(conn, etichetta_utente(utente), "Accesso", "password cambiata")
    scrivi_accesso(scrivi)

# Squadre / inquadramenti: allineati ai valori ammessi dal vincolo CHECK del database
CATEGORIE_LISTA = ["STAFF", "PRIMA_SQUADRA", "JUNIORES", "ALLIEVI", "GIOVANISSIMI", "SCUOLA_CALCIO"]
ETICHETTE_SQUADRE = {"PRIMA_SQUADRA": "Prima squadra", "JUNIORES": "Juniores", "ALLIEVI": "Allievi", "GIOVANISSIMI": "Giovanissimi",
                     "SCUOLA_CALCIO": "Scuola calcio", "STAFF": "Staff"}


def nome_squadra(codice):
    """Nome leggibile della squadra o categoria; un valore sconosciuto resta com'è, uno mancante è vuoto."""
    return ETICHETTE_SQUADRE.get(codice, qualifiche.testo(codice))

# ---------------------------------------------------------
# HELPER DB & FUNZIONI UTILITY
# ---------------------------------------------------------
@contextmanager
def db_write():
    """Context manager per transazioni di scrittura compatibile con SQLite e Turso/libsql.

    Ogni salvataggio finisce nel registro attività con l'utente, la pagina e le tabelle modificate.
    """
    utente = utente_corrente()
    if not utenti.puo_scrivere(utente["ruolo"]):
        st.error("Il tuo profilo è di sola consultazione: le modifiche non vengono salvate.")
        st.stop()
    conn = get_connection()
    registrata = utenti.ConnessioneRegistrata(conn)
    try:
        try:
            conn.execute("PRAGMA foreign_keys = ON;")
        except Exception:
            pass
        yield registrata
        if registrata.operazioni:
            utenti.annota(conn, etichetta_utente(utente), pagina_corrente(), utenti.riassunto_operazioni(registrata.operazioni))
        conn.commit()
        sincronizza_letture()  # la copia locale per le letture riceve subito la modifica
        st.cache_data.clear()  # i dati sono cambiati: le letture in memoria vanno rifatte
    except Exception as ex:
        try:
            conn.rollback()
        except Exception:
            pass
        if ERRORE_ESERCIZIO_CHIUSO in str(ex):
            st.error("Non salvato: la data cade in un esercizio chiuso dopo l'approvazione del rendiconto. "
                     "Per correggerlo l'amministratore deve prima riaprirlo (Prima nota → Fine anno → Apertura e chiusura esercizio).")
            st.stop()
        raise
    finally:
        conn.close()

def get_ro_conn():
    """Connessione per letture che devono essere sempre aggiornate (controlli prima di salvare)."""
    return get_connection()

@st.cache_resource(show_spinner="Preparazione dei dati…")
def _connessione_letture(versione_schema=None):
    """Connessione tenuta aperta per le letture: la copia locale del database Turso se disponibile, altrimenti Turso diretto.
    versione_schema: con una nuova struttura del database si riparte da una copia nuova."""
    replica = connessione_replica()
    return {"conn": replica or get_connection(), "lock": threading.Lock(), "replica": replica is not None, "ultima_sync": time.time()}

def sincronizza_letture(forza=True):
    """Riallinea la copia locale con Turso (dopo un salvataggio, con «Ricarica dati» o se sono passati 5 minuti).
    Se non ci riesce, le letture passano a Turso diretto: meglio lente che con dati vecchi."""
    risorsa = _connessione_letture(VERSIONE_SCHEMA_DB)
    if not risorsa["replica"] or (not forza and time.time() - risorsa["ultima_sync"] < 300):
        return
    with risorsa["lock"]:
        try:
            risorsa["conn"].sync()
            risorsa["ultima_sync"] = time.time()
        except Exception:
            risorsa["conn"] = get_connection()
            risorsa["replica"] = False

@st.cache_data(ttl=6 * 3600, show_spinner=False)
def leggi_df(sql, params=None):
    """Lettura dal database tenuta in memoria fino a 6 ore, così i clic sulla pagina non rifanno le query su Turso.

    La memoria si svuota a ogni salvataggio fatto dall'app (db_write) e con il pulsante «Ricarica dati».
    """
    sincronizza_letture(forza=False)  # le modifiche fatte da fuori dall'app arrivano entro 5 minuti
    risorsa = _connessione_letture(VERSIONE_SCHEMA_DB)
    parametri = list(params) if params else None
    with risorsa["lock"]:
        try:
            return pd.read_sql_query(sql, risorsa["conn"], params=parametri)
        except Exception:
            # Connessione scaduta o interrotta: se ne apre una nuova e si riprova una volta
            try:
                risorsa["conn"].close()
            except Exception:
                pass
            risorsa["conn"] = get_connection()
            risorsa["replica"] = False
            return pd.read_sql_query(sql, risorsa["conn"], params=parametri)

@st.cache_data(show_spinner=False, max_entries=20)
def excel_da_fogli(fogli, titolo=None):
    """File Excel con un foglio per ogni (nome, tabella); il titolo va in cima al primo foglio.
    Tenuto in memoria: la pagina non lo ricrea a ogni clic se i dati non sono cambiati."""
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for i, (nome, df) in enumerate(fogli):
            backup.scrivi_foglio(writer, nome, df, riga_titolo=titolo if i == 0 else None)
    return buffer.getvalue()

def get_conto_id(conn, codice):
    """Restituisce l'ID del conto dal Piano dei Conti verificandone l'esistenza."""
    res = conn.execute("SELECT id FROM piano_dei_conti WHERE codice = ?", [str(codice)]).fetchone()
    if not res:
        raise ValueError(f"Conto '{codice}' non trovato nel Piano dei Conti!")
    return int(res[0])

def prossimo_numero(tabella, col_numero, col_data, anno):
    """Prossimo progressivo dell'anno: il numero più alto già usato + 1 (non il conteggio, che crea doppioni se si cancella un documento)."""
    df = leggi_df(
        f"SELECT COALESCE(MAX(CAST({col_numero} AS INTEGER)), 0) + 1 AS prossimo FROM {tabella} WHERE strftime('%Y', {col_data}) = ?",
        [str(anno)]
    )
    return int(df["prossimo"].iloc[0])

def controlla_numero_documento(conn, tabella, col_numero, numero, anno):
    """Restituisce un messaggio di errore se il numero è già usato o non riporta l'anno della data, altrimenti None."""
    numero = str(numero).strip()
    if f"/{anno}" not in numero:
        return f"Il numero '{numero}' non contiene l'anno della data ({anno}): correggilo, es. 1/{anno}."
    gia_usato = conn.execute(f"SELECT COUNT(*) FROM {tabella} WHERE {col_numero} = ?", [numero]).fetchone()[0]
    if gia_usato:
        return f"Il numero '{numero}' è già stato usato: scegline un altro."
    return None

def valore_pulito(v):
    """Valore letto da pandas senza NaN e con i numeri interi senza decimali (7.0 -> 7)."""
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return None
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def post_journal(conn, data_reg, num_doc, causale, tipo_att, righe):
    """
    Registra una scrittura di Prima Nota a Partita Doppia bilanciata.
    righe: lista di tuple (sottoconto_id, descrizione, dare, avere)
    """
    tot_dare = round(sum(r[2] for r in righe), 2)
    tot_avere = round(sum(r[3] for r in righe), 2)
    if tot_dare != tot_avere:
        raise ValueError(f"Scrittura sbilanciata in Prima Nota! DARE ({tot_dare} €) != AVERE ({tot_avere} €)")

    res = conn.execute(
        "INSERT INTO movimenti_prima_nota (data_registrazione, numero_documento, causale, tipo_attivita) "
        "VALUES (?, ?, ?, ?)",
        [str(data_reg), str(num_doc).strip(), str(causale).strip(), str(tipo_att)]
    )
    mov_id = res.lastrowid

    for acc_id, desc, dare, avere in righe:
        conn.execute(
            "INSERT INTO righe_prima_nota (movimento_id, sottoconto_id, descrizione, dare, avere) "
            "VALUES (?, ?, ?, ?, ?)",
            [int(mov_id), int(acc_id), str(desc).strip(), float(dare), float(avere)]
        )
    return int(mov_id)

def leggi_impostazione(chiave, predefinito=""):
    """Valore salvato nella tabella impostazioni (testi e preferenze dell'app), o il predefinito."""
    df = leggi_df("SELECT valore FROM impostazioni WHERE chiave = ?", [chiave])
    return str(df["valore"].iloc[0]) if not df.empty and df["valore"].iloc[0] is not None else predefinito

def salva_impostazioni(w_conn, valori):
    for chiave, valore in valori.items():
        w_conn.execute("INSERT INTO impostazioni (chiave, valore) VALUES (?, ?) ON CONFLICT(chiave) DO UPDATE SET valore = excluded.valore",
                       [chiave, str(valore)])

# Ricevute per donazioni: vanno sul conto Erogazioni liberali e non contano come quote versate
CAUSALE_EROGAZIONE = "Erogazione Liberale"
SQL_NON_EROGAZIONE = "causale NOT LIKE 'Erogazione Liberale%'"

CAMPI_SOCIETA = {
    "societa_denominazione": "Denominazione",
    "societa_sede": "Sede legale (indirizzo, CAP, comune)",
    "societa_cf": "Codice fiscale",
    "societa_piva": "Partita IVA (se c'è)",
    "societa_attivita": "Attività sportiva (es. Calcio)",
}

def dati_societa():
    """Dati dell'associazione per ricevute e documenti, salvati nelle impostazioni (la denominazione ripiega su NOME_SOCIETA)."""
    dati = {chiave.replace("societa_", ""): leggi_impostazione(chiave, "") for chiave in CAMPI_SOCIETA}
    dati["denominazione"] = dati["denominazione"] or NOME_SOCIETA
    dati["codice_fiscale"], dati["partita_iva"] = dati.pop("cf"), dati.pop("piva")
    return dati

@st.cache_data(show_spinner=False, max_entries=50)
def pdf_ricevuta(ricevuta_id, societa_tuple):
    """PDF di una ricevuta registrata: la copia salvata all'emissione, oppure (ricevute più vecchie) rigenerato dai dati."""
    r = leggi_df(
        "SELECT r.*, a.denominazione, a.codice_fiscale FROM ricevute_istituzionali r JOIN anagrafiche a ON a.id = r.anagrafica_id WHERE r.id = ?",
        [int(ricevuta_id)]).iloc[0]
    if r.get("pdf_base64") is not None and pd.notna(r.get("pdf_base64")) and str(r["pdf_base64"]):
        return base64.b64decode(str(r["pdf_base64"]))
    testo = lambda v: "" if v is None or pd.isna(v) else str(v).strip()
    data = pd.to_datetime(r["data_emissione"], errors="coerce")
    return ricevuta_pdf.genera(dict(societa_tuple), {
        "numero": testo(r["numero_ricevuta"]), "data": data.strftime("%d/%m/%Y") if pd.notna(data) else testo(r["data_emissione"]),
        "praticante": testo(r["denominazione"]), "praticante_cf": testo(r["codice_fiscale"]),
        "versante": testo(r.get("versante_nome")), "versante_cf": testo(r.get("versante_cf")),
        "causale": testo(r["causale"]), "importo": float(r["importo"]), "pagamento": testo(r["modalita_pagamento"]) or "da completare",
        "bollo": float(r["marca_da_bollo"] or 0)})

def righe_incasso(w_conn, tipo_causale, importo, pagamento, pregresso):
    """Righe di prima nota di una ricevuta: entra in cassa/banca, esce un ricavo (o un credito verso il socio)."""
    cod_cassa = {"BONIFICO": "10.01.001", "POS": "10.01.001", "PAYPAL": "10.01.003"}.get(pagamento, "10.01.002")
    cod_ricavo = "50.01.003" if tipo_causale == CAUSALE_EROGAZIONE else (quote.CONTO_RICAVO_QUOTE if "Annua" in tipo_causale else "50.01.002")
    if pregresso:
        cod_ricavo = esercizio.CONTO_CREDITI_SOCI  # si incassa un credito, non un nuovo ricavo
    return [(get_conto_id(w_conn, cod_cassa), f"Incasso {tipo_causale}", float(importo), 0.0),
            (get_conto_id(w_conn, cod_ricavo), "Incasso credito verso socio" if pregresso else "Ricavo Istituzionale", 0.0, float(importo))]

def emetti_ricevuta(w_conn, numero, data, anagrafica_id, tipo_causale, dettaglio, importo, pagamento, pregresso=False,
                    versante_nome="", versante_cf="", nome_socio=""):
    """Registra la ricevuta, la scrittura di prima nota e la copia del PDF com'è al momento dell'emissione."""
    causale = f"{tipo_causale} - {dettaglio}".strip(" -")
    rid = w_conn.execute(
        "INSERT INTO ricevute_istituzionali (numero_ricevuta, data_emissione, anagrafica_id, causale, importo, modalita_pagamento, marca_da_bollo, "
        "credito_pregresso, versante_nome, versante_cf) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        # bollo 0: ASD esenti dall'imposta di bollo, art. 27-bis Tabella B DPR 642/1972 (art. 90 c. 6 L. 289/2002)
        [str(numero).strip(), str(data), int(anagrafica_id), causale, float(importo), str(pagamento), 0.0, int(pregresso),
         (versante_nome or "").strip() or None, (versante_cf or "").strip().upper() or None]).lastrowid
    post_journal(w_conn, data, numero, f"Incasso {tipo_causale} - {nome_socio}".strip(" -"), "ISTITUZIONALE",
                 righe_incasso(w_conn, tipo_causale, importo, pagamento, pregresso))
    salva_pdf_ricevuta(w_conn, rid)
    return rid

def salva_pdf_ricevuta(w_conn, rid):
    """Rifà e salva la copia del PDF di una ricevuta con i dati che ha adesso."""
    r = w_conn.execute(
        "SELECT r.numero_ricevuta, r.data_emissione, r.causale, r.importo, r.modalita_pagamento, r.versante_nome, r.versante_cf, a.denominazione, a.codice_fiscale "
        "FROM ricevute_istituzionali r JOIN anagrafiche a ON a.id = r.anagrafica_id WHERE r.id = ?", [int(rid)]).fetchone()
    pdf = ricevuta_pdf.genera(dati_societa(), {
        "numero": str(r[0]).strip(), "data": pd.Timestamp(r[1]).strftime("%d/%m/%Y"), "praticante": r[7] or "", "praticante_cf": r[8] or "",
        "versante": (r[5] or "").strip(), "versante_cf": (r[6] or "").strip().upper(), "causale": r[2],
        "importo": float(r[3]), "pagamento": str(r[4]), "bollo": 0.0})
    w_conn.execute("UPDATE ricevute_istituzionali SET pdf_base64 = ? WHERE id = ?", [base64.b64encode(pdf).decode("ascii"), int(rid)])

def numero_successivo(numero):
    """Numero di ricevuta che segue (es. 7/2026 -> 8/2026), None se il formato non è numero/anno."""
    m = re.fullmatch(r"\s*(\d+)\s*/\s*(\d{4})\s*", str(numero))
    return f"{int(m.group(1)) + 1}/{m.group(2)}" if m else None

def dividi_incasso(aid, data_ric, num_ric, tipo_causale, importo, pregresso, dividi_erog, da_versare=None):
    """(quota, erogazione liberale, numero della seconda ricevuta) di un incasso; ValueError se non si può emettere.

    Fino alla quota ancora dovuta nell'esercizio è quota, il resto è erogazione liberale (seconda ricevuta).
    da_versare: quota ancora dovuta se già nota (persona appena inserita); altrimenti si calcola dalle ricevute dell'esercizio.
    """
    quota_ric, erog_ric = round(float(importo), 2), 0.0
    if dividi_erog and tipo_causale != CAUSALE_EROGAZIONE and not pregresso:
        if da_versare is None:
            ini_q, fin_q, etich_q = esercizio.periodo_esercizio(data_ric, mese_inizio_esercizio())
            df_t_q, df_v_q = dati_quote(ini_q, fin_q)
            sit_q = quote.situazione_quote(df_t_q, parametri_esercizio(etich_q), df_v_q)
            riga_q = sit_q[sit_q["anagrafica_id"] == aid]
            da_versare = float(riga_q["Da versare (€)"].iloc[0]) if not riga_q.empty else None
        if da_versare is not None:
            quota_ric, erog_ric = quote.dividi_versamento(importo, da_versare)
    num_erog = numero_successivo(num_ric) if erog_ric and quota_ric else None
    if erog_ric and not quota_ric:
        raise ValueError("Questa persona ha già versato tutta la quota dell'esercizio. Se la somma è un'erogazione liberale scegli "
                         "la tipologia «Erogazione Liberale»; se è la quota di un'altra persona emetti la ricevuta a suo nome "
                         "(con «Pagato da»); altrimenti togli la spunta sulla divisione automatica.")
    if erog_ric and not num_erog:
        raise ValueError("Per emettere due ricevute il numero deve essere nella forma numero/anno (es. 12/2026).")
    conn = get_ro_conn()
    try:
        errore_num = controlla_numero_documento(conn, "ricevute_istituzionali", "numero_ricevuta", num_ric, data_ric.year) or (
            controlla_numero_documento(conn, "ricevute_istituzionali", "numero_ricevuta", num_erog, data_ric.year) if num_erog else None)
    finally:
        conn.close()
    if errore_num:
        raise ValueError(errore_num)
    return quota_ric, erog_ric, num_erog

def mese_inizio_esercizio():
    """Mese di inizio dell'esercizio sociale (1 = anno solare, 7 = stagione sportiva 1/7-30/6), impostabile dall'app."""
    df = leggi_df("SELECT valore FROM impostazioni WHERE chiave = 'mese_inizio_esercizio'")
    try:
        return int(df["valore"].iloc[0]) if not df.empty else 1
    except (TypeError, ValueError):
        return 1

def esercizio_corrente():
    """(inizio, fine, etichetta) dell'esercizio in corso oggi."""
    return esercizio.periodo_esercizio(datetime.date.today(), mese_inizio_esercizio())

def stagione_sportiva(data=None):
    """(inizio, fine, etichetta) della stagione sportiva (1/7-30/6) che contiene la data (se manca, oggi). Vale per statistiche e disciplina,
    anche quando la contabilità segue un esercizio diverso."""
    return esercizio.periodo_esercizio(data or datetime.date.today(), 7)

def saldi_conti_prima_del(data):
    """Saldo (dare - avere) di ogni conto con i movimenti registrati prima della data indicata."""
    df = leggi_df(
        """
        SELECT p.codice, COALESCE(SUM(r.dare), 0) - COALESCE(SUM(r.avere), 0) AS saldo
        FROM righe_prima_nota r
        JOIN movimenti_prima_nota m ON m.id = r.movimento_id
        JOIN piano_dei_conti p ON p.id = r.sottoconto_id
        WHERE m.data_registrazione < ?
        GROUP BY p.codice
        """, [str(data)])
    return {r.codice: round(float(r.saldo), 2) for r in df.itertuples()}

def movimenti_costi_ricavi(inizio, fine):
    """Totali dare e avere di ogni conto di costo e di ricavo nel periodo (per preventivo e rendiconto)."""
    return leggi_df(
        """
        SELECT p.codice, p.tipo, COALESCE(SUM(r.dare), 0.0) AS dare, COALESCE(SUM(r.avere), 0.0) AS avere
        FROM righe_prima_nota r
        JOIN movimenti_prima_nota m ON m.id = r.movimento_id
        JOIN piano_dei_conti p ON p.id = r.sottoconto_id
        WHERE m.data_registrazione BETWEEN ? AND ? AND p.tipo IN ('RICAVO', 'COSTO')
        GROUP BY p.codice, p.tipo
        """, [str(inizio), str(fine)])

def parametri_esercizio(etichetta):
    """Costi e quote impostati per l'esercizio (vuoto se non ancora impostati)."""
    return leggi_df("SELECT voce, categoria, costo_societa, quota_richiesta FROM parametri_stagione WHERE esercizio = ?", [etichetta])

def dati_quote(inizio, fine):
    """Tesserati attivi con i dati per calcolare la quota, e quanto ha versato ognuno nell'esercizio (escluse le quote pregresse)."""
    df_tess = leggi_df(
        """
        SELECT a.id AS anagrafica_id, a.denominazione, t.categoria, t.tipo_tessera, t.gioca, t.numero_scheda_attivita,
               t.socio_altra_societa, t.quota_stagionale
        FROM tesserati_calcio t JOIN anagrafiche a ON a.id = t.anagrafica_id
        WHERE t.stato = 'ATTIVO'
        ORDER BY a.denominazione
        """)
    df_vers = leggi_df(
        "SELECT anagrafica_id, SUM(importo) AS versato FROM ricevute_istituzionali "
        "WHERE credito_pregresso = 0 AND data_emissione BETWEEN ? AND ? AND " + SQL_NON_EROGAZIONE + " GROUP BY anagrafica_id",
        [str(inizio), str(fine)])
    return df_tess, df_vers

def crediti_residui(etichetta, inizio, fine, tipo):
    """Crediti ancora da incassare a fine esercizio, persona per persona (tipo SOCIO) o sponsor per sponsor (tipo SPONSOR).

    SOCIO: crediti di apertura meno le ricevute che incassano quote pregresse.
    SPONSOR: crediti di apertura più fatture dell'esercizio meno incassi dell'esercizio.
    """
    if tipo == "SOCIO":
        sql = """
            SELECT a.id AS anagrafica_id, a.denominazione,
                   COALESCE((SELECT SUM(importo) FROM crediti_apertura c WHERE c.anagrafica_id = a.id AND c.tipo = 'SOCIO' AND c.esercizio = ?), 0) AS iniziale,
                   0.0 AS addebitato,
                   COALESCE((SELECT SUM(importo) FROM ricevute_istituzionali r WHERE r.anagrafica_id = a.id AND r.credito_pregresso = 1
                             AND r.data_emissione BETWEEN ? AND ?), 0) AS incassato
            FROM anagrafiche a
            """
        params = [etichetta, str(inizio), str(fine)]
    else:
        sql = """
            SELECT a.id AS anagrafica_id, a.denominazione,
                   COALESCE((SELECT SUM(importo) FROM crediti_apertura c WHERE c.anagrafica_id = a.id AND c.tipo = 'SPONSOR' AND c.esercizio = ?), 0) AS iniziale,
                   COALESCE((SELECT SUM(totale_fattura) FROM fatture_sponsor_398 f WHERE f.sponsor_id = a.id AND f.data_fattura BETWEEN ? AND ?), 0) AS addebitato,
                   COALESCE((SELECT SUM(importo) FROM incassi_sponsor i WHERE i.sponsor_id = a.id AND i.data_incasso BETWEEN ? AND ?), 0) AS incassato
            FROM anagrafiche a
            """
        params = [etichetta, str(inizio), str(fine), str(inizio), str(fine)]
    df = leggi_df(sql, params)
    for col in ("iniziale", "addebitato", "incassato"):
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)  # senza righe pandas non sa che sono numeri
    df["residuo"] = (df["iniziale"] + df["addebitato"] - df["incassato"]).round(2)
    return df[(df["iniziale"] != 0) | (df["addebitato"] != 0) | (df["incassato"] != 0)].sort_values("denominazione").reset_index(drop=True)


def scegli_qualifica(contenitore, campo, attuale=None, vuoto="—", **opzioni):
    """Menu di una qualifica (carica, ruolo in campo, ruolo nello staff). Restituisce None se non scelta."""
    attuale = qualifiche.testo(attuale)
    valori = [""] + qualifiche.CAMPI[campo]
    if attuale not in valori:
        valori.append(attuale)
    etichetta = {"carica": "Carica nel consiglio direttivo", "ruolo_campo": "Ruolo in campo", "ruolo_staff": "Ruolo nello staff"}[campo]
    return contenitore.selectbox(etichetta, valori, index=valori.index(attuale), format_func=lambda v: v or vuoto, **opzioni) or None

# ---------------------------------------------------------
# 2. SOCI, ATLETI & DIRIGENZA
# ---------------------------------------------------------
def ripristina_scelta(chiave, predefinita):
    """Un tocco sulla voce già scelta la deselezionerebbe e la pagina tornerebbe alla prima: si rimette l'ultima scelta."""
    if st.session_state.get(chiave) is None:
        st.session_state[chiave] = st.session_state.get(chiave + "__u", predefinita)

def puo_salvare():
    """False per i profili in sola lettura: moduli e pulsanti che salvano non si mostrano."""
    return utenti.puo_scrivere(utente_corrente()["ruolo"])

def scheda_attiva(etichette, chiave):
    """Selettore di schede che ricorda dove sei, anche dopo un salvataggio o se il telefono ricarica la pagina (la scheda resta nell'indirizzo).
    Al posto di st.tabs, che su telefono può tornare alla prima scheda. Si mostra solo il contenuto della scheda scelta."""
    if chiave not in st.session_state:
        try:
            posizione = int(st.query_params.get(chiave, 0))
        except (TypeError, ValueError):
            posizione = 0
        st.session_state[chiave] = etichette[posizione] if 0 <= posizione < len(etichette) else etichette[0]
    ripristina_scelta(chiave, etichette[0])
    scelta = st.pills("Sezione", etichette, key=chiave, label_visibility="collapsed") or etichette[0]
    st.session_state[chiave + "__u"] = scelta
    if st.query_params.get(chiave) != str(etichette.index(scelta)):
        st.query_params[chiave] = str(etichette.index(scelta))
    return scelta


def avviso_presidente(conn, carica):
    """Dopo aver segnato un Presidente: avviso (in coda al messaggio di salvataggio) se ne risulta già un altro."""
    if carica != "Presidente":
        return ""
    testo = incarichi.avviso_presidenti([r[0] for r in conn.execute(incarichi.SQL_PRESIDENTI).fetchall()])
    return f" ⚠️ {testo}" if testo else ""

def pulsante_condividi(file_pdf, testo, chiave):
    """Pulsante che apre il menu «Condividi» del telefono con i PDF già allegati (WhatsApp, email, …).

    Usa la condivisione del browser: funziona sui telefoni e su alcuni computer; dove non c'è, il pulsante lo dice.
    file_pdf = [(nome del file, contenuto in byte), ...]
    """
    dati = json.dumps({"files": [{"nome": n, "b64": base64.b64encode(b).decode("ascii")} for n, b in file_pdf], "testo": testo})
    id_b = re.sub(r"\W", "_", f"condividi_{chiave}")
    st.html(f"""
<button id="{id_b}" type="button" style="width:100%;padding:0.55rem 0.75rem;border-radius:0.5rem;border:none;cursor:pointer;
  background:#1F5A96;color:#fff;font-size:1rem;font-family:inherit">📤 Condividi ricevuta (PDF allegato)</button>
<div id="{id_b}_msg" style="font-size:0.85rem;color:#6b6f76;margin-top:0.3rem"></div>
<script>
(function () {{
  const dati = {dati};
  const msg = document.getElementById("{id_b}_msg");
  document.getElementById("{id_b}").addEventListener("click", async () => {{
    try {{
      const files = dati.files.map(f => new File([Uint8Array.from(atob(f.b64), c => c.charCodeAt(0))], f.nome, {{type: "application/pdf"}}));
      if (!navigator.canShare || !navigator.canShare({{files}})) {{
        msg.textContent = "Questo dispositivo non permette di condividere file dal browser: usa i pulsanti qui sotto e allega il PDF scaricato.";
        return;
      }}
      await navigator.share({{files, text: dati.testo}});
    }} catch (e) {{
      if (e.name !== "AbortError") msg.textContent = "Condivisione non riuscita: usa i pulsanti qui sotto.";
    }}
  }});
}})();
</script>""", unsafe_allow_javascript=True)

def azioni_ricevute(ricevute, nome, telefono, email, chiave):
    """PDF delle ricevute e messaggio pronto per WhatsApp o email (ricevute = [(id, numero, causale, importo), ...])."""
    societa = dati_societa()
    testo = solleciti.testo_ricevuta(nome, [(n, c, i) for _, n, c, i in ricevute], societa.get("denominazione") or NOME_SOCIETA)
    pulsante_condividi([(f"ricevuta_{str(numero).replace('/', '-')}.pdf", pdf_ricevuta(rid, tuple(sorted(societa.items()))))
                        for rid, numero, _, _ in ricevute], testo, chiave)
    for rid, numero, _, _ in ricevute:
        st.download_button(f"📄 PDF ricevuta {numero}", pdf_ricevuta(rid, tuple(sorted(societa.items()))),
                           file_name=f"ricevuta_{str(numero).replace('/', '-')}.pdf", mime="application/pdf",
                           key=f"{chiave}_pdf_{rid}", width="stretch")
    link_wa = solleciti.link_whatsapp(telefono, testo)
    link_mail = solleciti.link_email(email, "Ricevuta di pagamento", testo)
    if link_wa:
        st.link_button("💬 Invia su WhatsApp", link_wa, width="stretch")
    if link_mail:
        st.link_button("✉️ Invia per email", link_mail, width="stretch")
    if link_wa or link_mail:
        st.caption("«Condividi» allega già il PDF. WhatsApp ed email aprono il messaggio già scritto ma senza file: scarica il PDF e allegalo tu.")
    else:
        st.caption("Telefono ed email mancanti: aggiungili nella scheda della persona per inviare la ricevuta.")
PAGAMENTI = {"CONTANTI": "Contanti", "BONIFICO": "Bonifico", "POS": "POS", "PAYPAL": "PayPal"}


GIORNI_PROMEMORIA_BACKUP = 7


def situazione_disciplinare(ids, categoria, quando=None):
    """{anagrafica_id: (stato, testo)} per chi è squalificato o diffidato alla data `quando` (di solito quella della gara;
    se manca, oggi), dai comunicati importati."""
    if not ids:
        return {}
    df = leggi_df(
        "SELECT p.anagrafica_id, p.tipo, p.giornate, p.fino_al, c.numero AS numero_comunicato, c.data AS data_comunicato "
        "FROM provvedimenti_disciplinari p JOIN comunicati_disciplina c ON c.id = p.comunicato_id "
        "WHERE p.anagrafica_id IS NOT NULL AND p.tipo IN ('DIFFIDA', 'SQUALIFICA_SOMMA', 'SQUALIFICA_GIORNATE', 'SQUALIFICA_TEMPO')")
    if df.empty:
        return {}
    quando = quando or datetime.date.today()
    # le diffide di stagioni precedenti non contano più: vale la stagione sportiva (1/7-30/6), anche se la contabilità è su anno solare
    inizio_stagione = str(stagione_sportiva(quando)[0])
    df = df[(df["tipo"] != "DIFFIDA") | (df["data_comunicato"].astype(str) >= inizio_stagione)]
    date_partite = leggi_df("SELECT data FROM eventi_squadra WHERE tipo = 'PARTITA' AND (? IS NULL OR categoria = ?)", [categoria, categoria])["data"].tolist()
    risultato = {}
    for aid, g in df.groupby("anagrafica_id"):
        if int(aid) not in ids:
            continue
        stato, testo = disciplina.situazione(g.sort_values(["data_comunicato", "numero_comunicato"], ascending=False).to_dict("records"),
                                             quando, date_partite)
        if stato:
            risultato[int(aid)] = (stato, testo)
    return risultato
