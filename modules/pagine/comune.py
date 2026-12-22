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
from modules import backup, colori, disciplina, esercizio, fattura_xml, incarichi, qualifiche, quote, regole_squadra, ricevuta_pdf, solleciti, stagione, utenti
from modules.db import ERRORE_ESERCIZIO_CHIUSO, connessione_replica, get_connection

# Versione dello schema e valori letti dai Secrets: li riscrive app.py a ogni apertura di pagina
VERSIONE_SCHEMA_DB = None
ENTE_TESSERAMENTO = ""
NOME_SOCIETA = ""
SPORTBIT_URL = ""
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
    if not puo_salvare():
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

# Tabelle: stesso aspetto ovunque. Importi in euro, date gg/mm/aaaa (restano date vere: cliccando l'intestazione si ordinano bene)
FORMATO_EURO = "euro"
FORMATO_DATA = "DD/MM/YYYY"
_NOMI_DATA = re.compile(r"^(data|scadenza|dal|al|certificato fino al)\b|^data[ _]", re.IGNORECASE)
_DATA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}( 00:00:00)?$")
_DATA_ORA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}")

def _e_testo(serie):
    """Colonna di testo: vale sia per il tipo «object» sia per il tipo testo delle versioni nuove di pandas."""
    return serie.dtype == object or pd.api.types.is_string_dtype(serie)

def _date_iso(serie, modello):
    """True se tutti i valori non vuoti della colonna sono testi data nel formato del modello."""
    valori = [str(v) for v in serie if v is not None and not (isinstance(v, float) and pd.isna(v)) and str(v).strip() not in ("", "NaT")]
    return bool(valori) and all(modello.match(v) for v in valori)

def tabella(df, column_config=None, dove=None, **opzioni):
    """st.dataframe con il formato comune: colonne con «€» nel nome come importi, colonne data come gg/mm/aaaa,
    senza il numero di riga e a tutta larghezza. Le impostazioni passate a mano vincono su quelle automatiche.
    Cambia solo come si vedono i dati: la tabella di partenza non viene toccata."""
    dove = dove or st
    if not isinstance(df, pd.DataFrame):
        return dove.dataframe(df, column_config=column_config, **opzioni)
    vista, colonne = df, {}
    for nome in df.columns:
        testo, serie = str(nome), df[nome]
        if "€" in testo and pd.api.types.is_numeric_dtype(serie) and not pd.api.types.is_bool_dtype(serie):
            colonne[nome] = st.column_config.NumberColumn(format=FORMATO_EURO)
        elif pd.api.types.is_datetime64_any_dtype(serie):
            piene = serie.dropna()
            con_ora = bool(((piene.dt.hour != 0) | (piene.dt.minute != 0)).any())
            colonne[nome] = (st.column_config.DatetimeColumn(format=FORMATO_DATA + " HH:mm") if con_ora
                             else st.column_config.DateColumn(format=FORMATO_DATA))
        elif _e_testo(serie) and _NOMI_DATA.search(testo.strip()):
            if _date_iso(serie, _DATA_ISO):
                if vista is df:
                    vista = df.copy()
                vista[nome] = pd.to_datetime(serie, errors="coerce").dt.date
                colonne[nome] = st.column_config.DateColumn(format=FORMATO_DATA)
            elif _date_iso(serie, _DATA_ORA_ISO):
                if vista is df:
                    vista = df.copy()
                vista[nome] = pd.to_datetime(serie, errors="coerce")
                colonne[nome] = st.column_config.DatetimeColumn(format=FORMATO_DATA + " HH:mm")
    # Dove manca qualche data Streamlit scriverebbe «None»: in quelle colonne la data diventa testo gg/mm/aaaa e il vuoto «—»
    for nome, regola in list(colonne.items()):
        if isinstance(regola, dict) and regola.get("type_config", {}).get("type") in ("date", "datetime") and vista[nome].isna().any():
            con_ora = regola["type_config"]["type"] == "datetime"
            if vista is df:
                vista = df.copy()
            vista[nome] = [pd.Timestamp(v).strftime("%d/%m/%Y %H:%M" if con_ora else "%d/%m/%Y") if pd.notna(v) else "—" for v in vista[nome]]
            del colonne[nome]
    # Celle di testo vuote: vuote anche a schermo, non «None»
    for nome in vista.columns:
        if _e_testo(vista[nome]) and nome not in colonne and vista[nome].isna().any():
            if vista is df:
                vista = df.copy()
            vista[nome] = vista[nome].where(vista[nome].notna(), "")
    colonne.update(column_config or {})
    opzioni.setdefault("hide_index", True)
    opzioni.setdefault("width", "stretch")
    return dove.dataframe(vista, column_config=colonne or None, **opzioni)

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

def leggi_impostazione(chiave, predefinito=""):
    """Valore salvato nella tabella impostazioni (testi e preferenze dell'app), o il predefinito."""
    df = leggi_df("SELECT valore FROM impostazioni WHERE chiave = ?", [chiave])
    return str(df["valore"].iloc[0]) if not df.empty and df["valore"].iloc[0] is not None else predefinito

def valori_squadre():
    """Impostazioni per squadra (attiva, limiti) come dizionario {chiave: valore}: una sola lettura (vedi modules/regole_squadra.py)."""
    df = leggi_df("SELECT chiave, valore FROM impostazioni WHERE chiave LIKE 'squadra\\_%' ESCAPE '\\'")
    return {r.chiave: r.valore for r in df.itertuples()}

def mostra_limite(n, massimo, cosa):
    """Conteggio «n su massimo» sotto una scelta di persone: grigio sotto il limite, avviso al limite e oltre. Non blocca mai."""
    stato, testo = regole_squadra.stato_limite(n, massimo)
    if stato in ("ok", "libero"):
        st.caption(f"{cosa}: {testo}")
    elif stato == "raggiunto":
        st.warning(f"⚠️ {cosa}: {testo}.")
    else:
        st.warning(f"⚠️ {cosa}: {testo}. Il salvataggio resta possibile, ma controlla il regolamento.")

def squadre_attive_lista(codici=None):
    """Squadre attive (nell'ordine di CATEGORIE_LISTA, STAFF escluso salvo richiesta)."""
    valori = valori_squadre()
    return regole_squadra.squadre_attive(valori, codici if codici is not None else [c for c in CATEGORIE_LISTA if c != "STAFF"])

def salva_impostazioni(w_conn, valori):
    for chiave, valore in valori.items():
        w_conn.execute("INSERT INTO impostazioni (chiave, valore) VALUES (?, ?) ON CONFLICT(chiave) DO UPDATE SET valore = excluded.valore",
                       [chiave, str(valore)])

def riduci_logo(dati, lato=400):
    """Logo ridotto a poche centinaia di pixel (PNG leggero): nel database ne basta una copia piccola.
    Se l'immagine non si può ridurre, la tiene com'è solo se pesa meno di 300 KB; altrimenti solleva ValueError."""
    try:
        from PIL import Image
        immagine = Image.open(io.BytesIO(dati))
        immagine.thumbnail((lato, lato))
        uscita = io.BytesIO()
        immagine.save(uscita, format="PNG", optimize=True)
        return uscita.getvalue()
    except Exception:
        if len(dati) > 300_000:
            raise ValueError("Immagine troppo pesante o non leggibile: usa un PNG o JPG più piccolo.")
        return dati

def logo_societa():
    """Logo dell'associazione caricato in Parametri (salvato nelle impostazioni come testo), come byte; None se non c'è."""
    testo = leggi_impostazione("societa_logo", "")
    try:
        return base64.b64decode(testo) if testo else None
    except Exception:
        return None

# Aspetto dei colori (scelta in Parametri > Aspetto): chiave -> (nome mostrato, CSS aggiunto)
_ICONE_ROSSE = ("[data-testid='stHeadingWithActionElements'] span[role='img'],"
                "[data-testid='stSidebarNav'] [data-testid='stIconMaterial']")
_SEZIONI_ROSSE = "[data-testid='stNavSectionHeader'], [data-testid='stNavSectionHeader'] p"
ASPETTO_PREDEFINITO = "icone"
NOMI_ASPETTO = {
    "grigio": "Tutto grigio",
    "icone": "Solo icone rosse",
    "icone_sezioni": "Icone e titoli delle sezioni rossi",
}
CSS_ASPETTO = {
    "grigio": "",
    "icone": _ICONE_ROSSE + " {color: #A6192E;}",
    "icone_sezioni": _ICONE_ROSSE + ", " + _SEZIONI_ROSSE + " {color: #A6192E !important;}",
}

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

def conto_pagamento(modo):
    """Codice del conto su cui passa un pagamento; tutto ciò che non è banca o PayPal è contanti."""
    return {"BONIFICO": "10.01.001", "POS": "10.01.001", "PAYPAL": "10.01.003"}.get(modo, "10.01.002")

def righe_incasso(w_conn, tipo_causale, importo, pagamento, pregresso):
    """Righe di prima nota di una ricevuta: entra in cassa/banca, esce un ricavo (o un credito verso il socio)."""
    cod_cassa = conto_pagamento(pagamento)
    cod_ricavo = "50.01.003" if tipo_causale == CAUSALE_EROGAZIONE else (quote.CONTO_RICAVO_QUOTE if "Annua" in tipo_causale else "50.01.002")
    if pregresso:
        cod_ricavo = esercizio.CONTO_CREDITI_SOCI  # si incassa un credito, non un nuovo ricavo
    return [(get_conto_id(w_conn, cod_cassa), f"Incasso {tipo_causale}", float(importo), 0.0),
            (get_conto_id(w_conn, cod_ricavo), "Incasso credito verso socio" if pregresso else "Ricavo Istituzionale", 0.0, float(importo))]

def emetti_ricevuta(w_conn, numero, data, anagrafica_id, tipo_causale, dettaglio, importo, pagamento, pregresso=False,
                    versante_nome="", versante_cf="", nome_socio="", competenza=None):
    """Registra la ricevuta, la scrittura di prima nota e la copia del PDF com'è al momento dell'emissione."""
    causale = f"{tipo_causale} - {dettaglio}".strip(" -")
    rid = w_conn.execute(
        "INSERT INTO ricevute_istituzionali (numero_ricevuta, data_emissione, anagrafica_id, causale, importo, modalita_pagamento, marca_da_bollo, "
        "credito_pregresso, versante_nome, versante_cf, stagione_competenza) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        # bollo 0: ASD esenti dall'imposta di bollo, art. 27-bis Tabella B DPR 642/1972 (art. 90 c. 6 L. 289/2002)
        [str(numero).strip(), str(data), int(anagrafica_id), causale, float(importo), str(pagamento), 0.0, int(pregresso),
         (versante_nome or "").strip() or None, (versante_cf or "").strip().upper() or None, competenza]).lastrowid
    mov = post_journal(w_conn, data, numero, f"Incasso {tipo_causale} - {nome_socio}".strip(" -"), "ISTITUZIONALE",
                       righe_incasso(w_conn, tipo_causale, importo, pagamento, pregresso))
    if competenza:
        w_conn.execute("UPDATE movimenti_prima_nota SET stagione_competenza = ? WHERE id = ?", [competenza, mov])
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

def dividi_incasso(aid, data_ric, num_ric, tipo_causale, importo, pregresso, dividi_erog, da_versare=None, competenza=None):
    """(quota, erogazione liberale, numero della seconda ricevuta) di un incasso; ValueError se non si può emettere.

    Fino alla quota ancora dovuta nella stagione è quota, il resto è erogazione liberale (seconda ricevuta).
    da_versare: quota ancora dovuta se già nota (persona appena inserita); altrimenti si calcola dalle ricevute della stagione.
    """
    quota_ric, erog_ric = round(float(importo), 2), 0.0
    if dividi_erog and tipo_causale != CAUSALE_EROGAZIONE and not pregresso:
        if da_versare is None:
            etich_q = competenza or stagione_sportiva(data_ric)[2]
            df_t_q, df_v_q = dati_quote(etich_q)
            sit_q = quote.situazione_quote(df_t_q, parametri_esercizio(etich_q), df_v_q)
            riga_q = sit_q[sit_q["anagrafica_id"] == aid]
            da_versare = float(riga_q["Da versare (€)"].iloc[0]) if not riga_q.empty else None
        if da_versare is not None:
            quota_ric, erog_ric = quote.dividi_versamento(importo, da_versare)
    num_erog = numero_successivo(num_ric) if erog_ric and quota_ric else None
    if erog_ric and not quota_ric:
        raise ValueError("Questa persona ha già versato tutta la quota della stagione. Se la somma è un'erogazione liberale scegli "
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

def mese_inizio_stagione():
    """Mese in cui inizia la stagione sportiva (7 = luglio), impostabile nei Parametri."""
    df = leggi_df("SELECT valore FROM impostazioni WHERE chiave = 'mese_inizio_stagione'")
    try:
        return int(df["valore"].iloc[0]) if not df.empty else 7
    except (TypeError, ValueError):
        return 7

def stagioni_vicine():
    """Etichette della stagione precedente, in corso e successiva: quelle tra cui si sceglie la competenza."""
    mese, corrente = mese_inizio_stagione(), stagione_sportiva()[2]
    return [stagione.precedente(corrente, mese), corrente, stagione.successiva(corrente, mese)]

def stagione_sportiva(data=None):
    """(inizio, fine, etichetta) della stagione sportiva che contiene la data (se manca, oggi). Vale per quote, previsionale,
    statistiche e disciplina, anche quando la contabilità segue un esercizio diverso."""
    return stagione.periodo(data or datetime.date.today(), mese_inizio_stagione())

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

def movimenti_stagione(etichetta, fino_a=None):
    """Dare e avere di ogni conto di costo e di ricavo di competenza della stagione, eventualmente solo fino a una data."""
    inizio, fine, _ = stagione.periodo_da_etichetta(etichetta, mese_inizio_stagione())
    return leggi_df(
        """
        SELECT p.codice, p.tipo, COALESCE(SUM(r.dare), 0.0) AS dare, COALESCE(SUM(r.avere), 0.0) AS avere
        FROM righe_prima_nota r
        JOIN movimenti_prima_nota m ON m.id = r.movimento_id
        JOIN piano_dei_conti p ON p.id = r.sottoconto_id
        WHERE p.tipo IN ('RICAVO', 'COSTO') AND m.data_registrazione <= ?
          AND (m.stagione_competenza = ? OR (COALESCE(m.stagione_competenza, '') = '' AND m.data_registrazione BETWEEN ? AND ?))
        GROUP BY p.codice, p.tipo
        """, [str(fino_a or "9999-12-31"), etichetta, str(inizio), str(fine)])

def _documenti_stagione(dove, parametri):
    return leggi_df(
        "SELECT m.id, m.data_registrazione, m.causale, m.stagione_competenza, SUM(r.dare) AS importo "
        "FROM movimenti_prima_nota m JOIN righe_prima_nota r ON r.movimento_id = m.id JOIN piano_dei_conti p ON p.id = r.sottoconto_id "
        "WHERE p.tipo IN ('RICAVO', 'COSTO') AND " + dove +
        " GROUP BY m.id, m.data_registrazione, m.causale, m.stagione_competenza ORDER BY m.data_registrazione, m.id", parametri)

def _due_mesi_prima(inizio):
    mese, anno = inizio.month - 2, inizio.year
    return inizio.replace(year=anno - 1, month=mese + 12) if mese < 1 else inizio.replace(month=mese)

def documenti_da_confermare(etichetta):
    """Costi e ricavi dei due mesi prima dell'inizio stagione senza competenza scelta: potrebbero riguardare la stagione nuova."""
    inizio = stagione.periodo_da_etichetta(etichetta, mese_inizio_stagione())[0]
    return _documenti_stagione("COALESCE(m.stagione_competenza, '') = '' AND m.data_registrazione >= ? AND m.data_registrazione < ?",
                               [str(_due_mesi_prima(inizio)), str(inizio)])

def documenti_della_stagione(etichetta):
    inizio, fine, _ = stagione.periodo_da_etichetta(etichetta, mese_inizio_stagione())
    return _documenti_stagione("(m.stagione_competenza = ? OR m.data_registrazione BETWEEN ? AND ?)", [etichetta, str(inizio), str(fine)])

def salva_competenza(w_conn, scelte):
    """Scrive la stagione di competenza di movimenti di prima nota ({id: etichetta o None}) e delle ricevute collegate."""
    for mov_id, etichetta in scelte.items():
        riga = w_conn.execute("SELECT numero_documento, data_registrazione, causale FROM movimenti_prima_nota WHERE id = ?", [int(mov_id)]).fetchone()
        w_conn.execute("UPDATE movimenti_prima_nota SET stagione_competenza = ? WHERE id = ?", [etichetta, int(mov_id)])
        if riga and str(riga[2]).startswith("Incasso"):  # solo l'incasso della ricevuta, non altri documenti con stesso numero e data
            w_conn.execute("UPDATE ricevute_istituzionali SET stagione_competenza = ? WHERE numero_ricevuta = ? AND data_emissione = ?",
                           [etichetta, riga[0], riga[1]])

def previsionale_salvato(etichetta):
    """{conto: (totale, entro)} del previsionale di una stagione."""
    df = leggi_df("SELECT codice_conto, totale, entro FROM preventivi_stagione WHERE stagione = ?", [etichetta])
    return {r.codice_conto: (float(r.totale), float(r.entro)) for r in df.itertuples()}

def parametri_esercizio(etichetta):
    """Costi e quote impostati per l'esercizio (vuoto se non ancora impostati)."""
    return leggi_df("SELECT voce, categoria, costo_societa, quota_richiesta FROM parametri_stagione WHERE esercizio = ?", [etichetta])

def dati_quote(etichetta):
    """Tesserati attivi con i dati per calcolare la quota, e quanto ha versato ognuno per la stagione `etichetta`
    (ricevute con quella competenza o, se non indicata, emesse in quei mesi; escluse le quote pregresse e le erogazioni)."""
    inizio, fine, _ = stagione.periodo_da_etichetta(etichetta, mese_inizio_stagione())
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
        "WHERE credito_pregresso = 0 AND (stagione_competenza = ? OR (COALESCE(stagione_competenza, '') = '' AND data_emissione BETWEEN ? AND ?)) "
        "AND " + SQL_NON_EROGAZIONE + " GROUP BY anagrafica_id",
        [etichetta, str(inizio), str(fine)])
    return df_tess, df_vers

def crediti_residui(etichetta, inizio, fine, tipo):
    """Crediti ancora da incassare a fine esercizio, persona per persona (tipo SOCIO) o sponsor per sponsor (tipo SPONSOR).

    SOCIO: crediti dell'ultima apertura registrata più gli arretrati delle stagioni chiuse da allora, meno le ricevute che
    incassano quote pregresse: così un credito resta visibile anche negli anni senza scrittura di apertura.
    SPONSOR: crediti di apertura più fatture dell'esercizio meno incassi dell'esercizio.
    """
    if tipo == "SOCIO":
        base = leggi_df("SELECT MAX(esercizio) AS es FROM (SELECT esercizio FROM aperture_esercizio UNION SELECT esercizio FROM crediti_apertura) "
                        "WHERE esercizio <= ?", [etichetta])["es"].iloc[0]
        dal = str(stagione.periodo_da_etichetta(base, mese_inizio_esercizio())[0]) if isinstance(base, str) else "0000-01-01"
        sql = """
            SELECT a.id AS anagrafica_id, a.denominazione,
                   COALESCE((SELECT SUM(importo) FROM crediti_apertura c WHERE c.anagrafica_id = a.id AND c.tipo = 'SOCIO' AND c.esercizio = ?), 0)
                 + COALESCE((SELECT SUM(importo) FROM arretrati_stagione s WHERE s.anagrafica_id = a.id AND s.data_chiusura >= ? AND s.data_chiusura < ?), 0)
                 - COALESCE((SELECT SUM(importo) FROM ricevute_istituzionali r WHERE r.anagrafica_id = a.id AND r.credito_pregresso = 1
                             AND r.data_emissione >= ? AND r.data_emissione < ?), 0) AS iniziale,
                   COALESCE((SELECT SUM(importo) FROM arretrati_stagione s WHERE s.anagrafica_id = a.id AND s.data_chiusura BETWEEN ? AND ?), 0) AS addebitato,
                   COALESCE((SELECT SUM(importo) FROM ricevute_istituzionali r WHERE r.anagrafica_id = a.id AND r.credito_pregresso = 1
                             AND r.data_emissione BETWEEN ? AND ?), 0) AS incassato
            FROM anagrafiche a
            """
        params = [base if isinstance(base, str) else "", dal, str(inizio), dal, str(inizio), str(inizio), str(fine), str(inizio), str(fine)]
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


def stagione_chiusa(etichetta):
    """True se per quella stagione sono già stati salvati gli arretrati."""
    return int(leggi_df("SELECT COUNT(*) AS n FROM arretrati_stagione WHERE stagione = ?", [etichetta])["n"].iloc[0]) > 0

def chiudi_quote_stagione(w_conn, etichetta, righe, data):
    """Salva chi deve ancora la quota della stagione: righe = [(anagrafica_id, da versare)]. Si può ripetere: gli arretrati
    della stagione vengono riscritti, conservando la data della prima chiusura. Restituisce quante persone restano."""
    prima = {int(r[0]): r[1] for r in w_conn.execute(
        "SELECT anagrafica_id, data_chiusura FROM arretrati_stagione WHERE stagione = ?", [etichetta]).fetchall()}
    w_conn.execute("DELETE FROM arretrati_stagione WHERE stagione = ?", [etichetta])
    da_salvare = [(int(a), round(float(i), 2)) for a, i in righe if round(float(i), 2) > 0]
    for aid, importo in da_salvare:
        w_conn.execute("INSERT INTO arretrati_stagione (stagione, anagrafica_id, importo, data_chiusura) VALUES (?, ?, ?, ?)",
                       [etichetta, aid, importo, prima.get(aid, str(data))])
    return len(da_salvare)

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
    u = utente_corrente()
    return utenti.puo_scrivere(u["ruolo"], u.get("squadre"), st.session_state.get("_area_sportiva", False))

def area_sportiva():
    """La chiamano in testa le pagine delle squadre: lì un consigliere che allena salva e vede le sue squadre."""
    st.session_state["_area_sportiva"] = True

def solo_proprie_squadre():
    u = utente_corrente()
    return utenti.limita_squadre(u["ruolo"], u.get("squadre"), st.session_state.get("_area_sportiva", False))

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
  background:{colori.tinta(utente_corrente().get('colore'))};color:#fff;font-size:1rem;font-family:inherit">📤 Condividi ricevuta (PDF allegato)</button>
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

def dove_si_cambia(cosa="il testo del messaggio", pagina="modelli-messaggi", nome="Modelli messaggi"):
    """Indicazione, nei punti d'uso, di dove si modifica un'impostazione (solo per chi può arrivarci)."""
    if not utenti.pagina_permessa(utente_corrente()["ruolo"], pagina, utente_corrente().get("squadre")):
        return
    st.caption(f"Per cambiare {cosa}: Impostazioni → {nome}.")
    if pagina in pagine_menu():
        st.page_link(pagine_menu()[pagina], label=f"Apri {nome}", icon="✏️")


def azioni_ricevute(ricevute, nome, telefono, email, chiave):
    """PDF delle ricevute e messaggio pronto per WhatsApp o email (ricevute = [(id, numero, causale, importo), ...])."""
    societa = dati_societa()
    testo = solleciti.testo_ricevuta(nome, [(n, c, i) for _, n, c, i in ricevute], societa.get("denominazione") or NOME_SOCIETA,
                                     leggi_impostazione("testo_ricevuta", ""))
    dove_si_cambia()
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


def segno_disciplina(situazione):
    """Segnalino da accostare al nome in elenchi e menu."""
    if not situazione:
        return ""
    return " ⛔ squalificato" if situazione[0] == "SQUALIFICATO" else " ⚠️ diffidato"
