"""Funzioni e costanti usate da più pagine (e dall'avvio in app.py)."""
import datetime
import io
import threading
import time
import pandas as pd
import streamlit as st
from contextlib import contextmanager
from modules import backup, esercizio, qualifiche, utenti
from modules.db import ERRORE_ESERCIZIO_CHIUSO, connessione_replica, get_connection

# Versione dello schema e valori letti dai Secrets: li riscrive app.py a ogni apertura di pagina
VERSIONE_SCHEMA_DB = None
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

def leggi_impostazione(chiave, predefinito=""):
    """Valore salvato nella tabella impostazioni (testi e preferenze dell'app), o il predefinito."""
    df = leggi_df("SELECT valore FROM impostazioni WHERE chiave = ?", [chiave])
    return str(df["valore"].iloc[0]) if not df.empty and df["valore"].iloc[0] is not None else predefinito

def salva_impostazioni(w_conn, valori):
    for chiave, valore in valori.items():
        w_conn.execute("INSERT INTO impostazioni (chiave, valore) VALUES (?, ?) ON CONFLICT(chiave) DO UPDATE SET valore = excluded.valore",
                       [chiave, str(valore)])
SQL_NON_EROGAZIONE = "causale NOT LIKE 'Erogazione Liberale%'"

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


GIORNI_PROMEMORIA_BACKUP = 7
