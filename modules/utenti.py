"""Utenti con accesso personale: password cifrate, ruoli, pagine permesse e registro delle attività."""
import datetime
import hashlib
import hmac
import re
import secrets

RUOLI = {
    "ADMIN": "Amministratore",
    "SEGRETERIA": "Segreteria / Tesoriere",
    "ALLENATORE": "Allenatore / Dirigente di squadra",
    "CONSULTAZIONE": "Consigliere (sola lettura)",
    "REVISORE": "Revisore (solo contabilità e fisco)",
}

# Pagine (url_path del menu) che ogni ruolo vede; None = tutte
PAGINE_RUOLO = {
    "ADMIN": None,
    "SEGRETERIA": {"dashboard", "account", "tesseramento", "soci", "distinte", "convocazioni", "ricevute", "sponsor", "spese", "collaboratori",
                   "prima-nota", "preventivo", "parametri", "piano-dei-conti", "backup", "impostazioni", "modelli-messaggi"},
    "ALLENATORE": {"dashboard", "account", "convocazioni", "distinte"},
    "CONSULTAZIONE": {"dashboard", "account", "prima-nota", "preventivo"},
    "REVISORE": {"dashboard", "account", "prima-nota", "preventivo"},
}
PAGINA_INIZIALE = {}  # tutti i ruoli partono dalla dashboard (quella dell'allenatore è ridotta)

LUNGHEZZA_MINIMA = 8
MAX_TENTATIVI = 5
MINUTI_BLOCCO = 10
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}


PAGINE_SPORTIVE = {"convocazioni", "distinte"}


def consigliere_che_allena(ruolo, squadre):
    """Un consigliere con squadre assegnate fa anche l'allenatore di quelle squadre."""
    return ruolo == "CONSULTAZIONE" and bool(squadre)


def pagina_permessa(ruolo, url_path, squadre=()):
    if url_path in PAGINE_SPORTIVE and consigliere_che_allena(ruolo, squadre):
        return True
    permesse = PAGINE_RUOLO.get(ruolo, set())
    return permesse is None or url_path in permesse


def puo_scrivere(ruolo, squadre=(), area_sportiva=False):
    return ruolo in ("ADMIN", "SEGRETERIA", "ALLENATORE") or (area_sportiva and consigliere_che_allena(ruolo, squadre))


def limita_squadre(ruolo, squadre=(), area_sportiva=False):
    """Vedono soltanto le proprie squadre gli allenatori e, nelle pagine sportive, i consiglieri che allenano."""
    return ruolo == "ALLENATORE" or (area_sportiva and consigliere_che_allena(ruolo, squadre))


def vede_persone(ruolo):
    """Il revisore vede solo la parte contabile e fiscale: niente elenchi di tesserati, certificati medici o messaggi."""
    return ruolo != "REVISORE"


# Nel database il revisore è un profilo in sola lettura con il segno «revisore»: il vincolo sui ruoli della tabella resta com'era
def ruolo_letto(ruolo, revisore):
    return "REVISORE" if ruolo == "CONSULTAZIONE" and revisore else ruolo


def ruolo_da_salvare(ruolo):
    """(ruolo, revisore) da scrivere nella tabella utenti."""
    return ("CONSULTAZIONE", 1) if ruolo == "REVISORE" else (ruolo, 0)


def squadre_da_testo(testo):
    """Squadre scritte nel campo separate da virgola; il campo può essere vuoto o NaN (valore vuoto di pandas)."""
    if not isinstance(testo, str):
        return []
    return [s.strip() for s in testo.split(",") if s.strip()]


# ---------------------------------------------------------
# PASSWORD
# ---------------------------------------------------------
def cifra_password(password):
    """Impronta scrypt con sale casuale: dalla stringa salvata non si può risalire alla password."""
    sale = secrets.token_bytes(16)
    impronta = hashlib.scrypt(password.encode("utf-8"), salt=sale, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${sale.hex()}${impronta.hex()}"


def password_corretta(password, salvata):
    try:
        _, n, r, p, sale, impronta = str(salvata).split("$")
        prova = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(sale), n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(prova.hex(), impronta)


def problema_password(password):
    """Messaggio se la password nuova non va bene, altrimenti None."""
    if len(password) < LUNGHEZZA_MINIMA:
        return f"La password deve avere almeno {LUNGHEZZA_MINIMA} caratteri."
    if password.strip() != password:
        return "La password non può iniziare o finire con uno spazio."
    return None


def password_provvisoria():
    """Password leggibile da comunicare a voce (senza caratteri che si confondono come 0/O o 1/l)."""
    alfabeto = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alfabeto) for _ in range(10))


def nome_utente_valido(nome):
    return bool(re.fullmatch(r"[a-z0-9._-]{3,30}", nome or ""))


# ---------------------------------------------------------
# UTENTI E SOCI
# ---------------------------------------------------------
MESSAGGIO_SOSPESO = "Accesso sospeso: non risulti tra i soci. Rivolgiti all'amministratore."
# Socio = tessera di questa società (come nel libro soci), non inattivo e non ancora uscito; chi è in prestito resta socio
_SQL_SOCIO = ("COALESCE(TRIM(t.numero_tessera), '') <> '' AND COALESCE(t.socio_altra_societa, 0) = 0 "
              "AND COALESCE(t.stato, '') <> 'INATTIVO' AND (COALESCE(t.data_uscita, '') = '' OR t.data_uscita >= ?)")


def soci(conn, oggi=None):
    """[(anagrafica_id, nome, codice fiscale)] di chi è socio oggi."""
    oggi = str(oggi or _adesso().date())
    return [tuple(r) for r in conn.execute(
        "SELECT DISTINCT a.id, a.denominazione, a.codice_fiscale FROM anagrafiche a JOIN tesserati_calcio t ON t.anagrafica_id = a.id "
        f"WHERE {_SQL_SOCIO} ORDER BY a.denominazione, a.id", [oggi]).fetchall()]


# Una riga per utente: (id, amministratore attivo, abbinato a chi non è socio). Il revisore non deve essere socio.
# Una sola lettura per tutti: il database è remoto e ogni richiesta costa quasi mezzo secondo.
SQL_STATO = ("SELECT u.id, CASE WHEN u.ruolo = 'ADMIN' AND u.attivo = 1 THEN 1 ELSE 0 END AS admin, "
             "CASE WHEN u.anagrafica_id IS NOT NULL AND COALESCE(u.revisore, 0) = 0 AND NOT EXISTS("
             "SELECT 1 FROM anagrafiche a JOIN tesserati_calcio t ON t.anagrafica_id = a.id "
             f"WHERE a.id = u.anagrafica_id AND {_SQL_SOCIO}) THEN 1 ELSE 0 END AS senza FROM utenti u")


def parametri_stato(oggi=None):
    return [str(oggi or _adesso().date())]


def _unico(righe, utente_id):
    senza = {int(i): bool(s) for i, admin, s in righe if admin}
    return utente_id in senza and not any(i != utente_id and not s for i, s in senza.items())


def sospesi_da(righe):
    """Chi non è più socio non entra, salvo l'unico amministratore. righe: il risultato di SQL_STATO."""
    righe = [tuple(r) for r in righe]
    return {int(i) for i, _, senza in righe if senza and not _unico(righe, int(i))}


def _stato(conn, oggi):
    return [tuple(r) for r in conn.execute(SQL_STATO, parametri_stato(oggi)).fetchall()]


def unico_amministratore(conn, utente_id, oggi=None):
    """True se è un amministratore attivo e nessun altro amministratore attivo potrebbe entrare."""
    return _unico(_stato(conn, oggi), int(utente_id))


def sospesi(conn, oggi=None):
    return sospesi_da(_stato(conn, oggi))


def sospeso(conn, utente_id, oggi=None):
    return int(utente_id) in sospesi(conn, oggi)


# ---------------------------------------------------------
# ACCESSO
# ---------------------------------------------------------
def _adesso():
    """Ora italiana (il server di Streamlit Cloud è sull'ora di Greenwich), senza fuso nel testo salvato."""
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("Europe/Rome")).replace(microsecond=0, tzinfo=None)
    except Exception:
        return datetime.datetime.now().replace(microsecond=0)


def verifica_accesso(conn, nome_utente, password, adesso=None):
    """Controlla nome utente e password e aggiorna tentativi e blocco (il chiamante fa il commit).

    Restituisce (utente, messaggio): utente è un dict se l'accesso riesce, altrimenti None con il motivo.
    Il messaggio è lo stesso per utente inesistente e password errata, per non rivelare quali nomi esistono.
    """
    adesso = adesso or _adesso()
    riga = conn.execute(
        "SELECT id, nome_utente, nome, ruolo, squadre, attivo, password_hash, tentativi_falliti, bloccato_fino, cambio_password, revisore "
        "FROM utenti WHERE nome_utente = ?", [nome_utente.strip().lower()]).fetchone()
    errore = "Nome utente o password errati."
    if riga is None:
        return None, errore
    uid, nu, nome, ruolo, squadre, attivo, hash_pw, tentativi, bloccato_fino, cambio, revisore = riga
    if not attivo:
        return None, errore
    if bloccato_fino and str(bloccato_fino) > adesso.isoformat(sep=" "):
        return None, f"Troppi tentativi sbagliati: accesso bloccato fino alle {str(bloccato_fino)[11:16]}."
    if not password_corretta(password, hash_pw):
        tentativi = int(tentativi or 0) + 1
        blocco = None
        if tentativi >= MAX_TENTATIVI:
            blocco = (adesso + datetime.timedelta(minutes=MINUTI_BLOCCO)).isoformat(sep=" ")
            tentativi = 0
        conn.execute("UPDATE utenti SET tentativi_falliti = ?, bloccato_fino = ? WHERE id = ?", [tentativi, blocco, uid])
        return None, errore
    if sospeso(conn, uid, adesso.date()):
        return None, MESSAGGIO_SOSPESO
    conn.execute("UPDATE utenti SET tentativi_falliti = 0, bloccato_fino = NULL, ultimo_accesso = ? WHERE id = ?",
                 [adesso.isoformat(sep=" "), uid])
    return {"id": uid, "nome_utente": nu, "nome": nome, "ruolo": ruolo_letto(ruolo, revisore), "squadre": squadre_da_testo(squadre),
            "cambio_password": bool(cambio)}, None


def blocco_generale(conn, nome, adesso=None):
    """Fino a quando la password generale è bloccata per troppi tentativi sbagliati (dal registro attività), None se si può provare."""
    adesso = adesso or _adesso()
    righe = conn.execute(
        "SELECT quando, azione FROM registro_attivita WHERE utente = ? AND pagina = 'Accesso' AND quando > ? ORDER BY quando DESC, id DESC",
        [nome, (adesso - datetime.timedelta(minutes=MINUTI_BLOCCO)).isoformat(sep=" ")]).fetchall()
    errati = []
    for quando, azione in righe:
        if azione != "password generale errata":
            break  # un accesso riuscito azzera il conto
        errati.append(quando)
    if len(errati) < MAX_TENTATIVI:
        return None
    return datetime.datetime.fromisoformat(str(errati[MAX_TENTATIVI - 1])) + datetime.timedelta(minutes=MINUTI_BLOCCO)


def annota(conn, utente, pagina, azione, adesso=None):
    """Riga del registro attività (il chiamante fa il commit)."""
    conn.execute("INSERT INTO registro_attivita (quando, utente, pagina, azione) VALUES (?, ?, ?, ?)",
                 [(adesso or _adesso()).isoformat(sep=" "), utente, pagina, azione[:1000]])


# ---------------------------------------------------------
# «RICORDAMI SU QUESTO DISPOSITIVO»: chiave casuale nel browser, nel database solo la sua impronta
# ---------------------------------------------------------
GIORNI_RICORDAMI = 30
COOKIE_RICORDAMI = "gestionale_ricordami"


def impronta(testo):
    return hashlib.sha256(str(testo or "").encode("utf-8")).hexdigest()


def crea_ricordo(conn, utente_id, segreto, adesso=None):
    """Nuova chiave per il dispositivo (il chiamante fa il commit). utente_id None = password generale.

    segreto: password cifrata dell'utente (o password generale): se cambia, le chiavi già date smettono di valere.
    """
    adesso = adesso or _adesso()
    conn.execute("DELETE FROM accessi_ricordati WHERE scadenza < ?", [adesso.isoformat(sep=" ")])
    chiave = secrets.token_urlsafe(32)
    conn.execute("INSERT INTO accessi_ricordati (chiave_impronta, utente_id, segreto_impronta, creato_il, scadenza) VALUES (?, ?, ?, ?, ?)",
                 [impronta(chiave), utente_id, impronta(segreto), adesso.isoformat(sep=" "),
                  (adesso + datetime.timedelta(days=GIORNI_RICORDAMI)).isoformat(sep=" ")])
    return chiave


def leggi_ricordo(conn, chiave, adesso=None):
    """(trovata, utente_id, impronta del segreto) della chiave ancora valida; trovata False se non esiste o è scaduta."""
    if not chiave:
        return False, None, None
    riga = conn.execute("SELECT utente_id, segreto_impronta FROM accessi_ricordati WHERE chiave_impronta = ? AND scadenza >= ?",
                        [impronta(chiave), (adesso or _adesso()).isoformat(sep=" ")]).fetchone()
    return (True, riga[0], riga[1]) if riga else (False, None, None)


def cancella_ricordo(conn, chiave):
    if chiave:
        conn.execute("DELETE FROM accessi_ricordati WHERE chiave_impronta = ?", [impronta(chiave)])


# ---------------------------------------------------------
# REGISTRO ATTIVITÀ: riassunto delle scritture fatte in un salvataggio
# ---------------------------------------------------------
ETICHETTE_TABELLE = {
    "anagrafiche": "anagrafica", "incarichi": "storico incarichi", "tesserati_calcio": "tesseramento", "certificati_medici": "certificato medico",
    "accessi_ricordati": None, "ricevute_istituzionali": "ricevuta", "movimenti_prima_nota": "prima nota", "righe_prima_nota": None,
    "fatture_passive": "spesa", "compensi_sportivi": "compenso", "collaboratori_sportivi": "collaboratore",
    "rimborsi_trasferta": "rimborso", "fatture_sponsor_398": "fattura sponsor", "incassi_sponsor": "incasso sponsor",
    "scadenzario": "scadenzario", "estratti_conto_importati": "estratto conto", "aperture_esercizio": "apertura esercizio",
    "crediti_apertura": "crediti di apertura", "modelli_documenti": "modello Word",
    "distinte_gara": "distinta di gara", "distinte_gara_righe": None, "eventi_squadra": "convocazione/allenamento",
    "presenze_evento": "presenze", "impostazioni": "impostazioni", "piano_dei_conti": "piano dei conti",
    "parametri_stagione": "parametri stagione", "preventivi": "preventivo", "utenti": "utenti",
    "preventivi_stagione": "previsionale di stagione", "arretrati_stagione": "arretrati di quota",
    "esercizi_chiusi": "chiusura esercizio", "registro_attivita": None,
}
VERBI = {"INSERT": "inserito", "UPDATE": "modificato", "DELETE": "eliminato", "REPLACE": "inserito"}
_SQL_SCRITTURA = re.compile(r"^\s*(INSERT|UPDATE|DELETE|REPLACE)\b(?:\s+OR\s+\w+)?(?:\s+INTO|\s+FROM)?\s+[\"'`]?(\w+)", re.IGNORECASE)


def operazione_sql(sql):
    """(verbo, tabella) di un'istruzione di scrittura, None per letture e altro."""
    m = _SQL_SCRITTURA.match(sql or "")
    return (m.group(1).upper(), m.group(2).lower()) if m else None


def riassunto_operazioni(operazioni):
    """Testo leggibile: es. «ricevuta: inserito; prima nota: inserito (Incasso quota - Rossi)».

    operazioni: elenco di (verbo, tabella, dettaglio o None) nell'ordine in cui sono state eseguite.
    """
    parti = {}
    for verbo, tabella, dettaglio in operazioni:
        etichetta = ETICHETTE_TABELLE.get(tabella, tabella.replace("_", " "))
        if etichetta is None:  # righe di dettaglio: già descritte dalla testata
            continue
        voce = parti.setdefault((etichetta, VERBI.get(verbo, verbo.lower())), [])
        if dettaglio and dettaglio not in voce:
            voce.append(dettaglio)
    return "; ".join(f"{et}: {verbo}" + (f" ({', '.join(d)})" if d else "") for (et, verbo), d in parti.items())


class ConnessioneRegistrata:
    """Avvolge la connessione di scrittura e annota quali tabelle vengono modificate, per il registro attività."""

    def __init__(self, conn):
        self._conn = conn
        self.operazioni = []

    def execute(self, sql, *args, **kwargs):
        op = operazione_sql(sql)
        if op:
            dettaglio = None
            parametri = args[0] if args else kwargs.get("parameters")
            if op == ("INSERT", "movimenti_prima_nota") and parametri and len(parametri) >= 3:
                dettaglio = str(parametri[2])[:120]  # causale della registrazione
            elif op == ("INSERT", "utenti") and parametri:
                dettaglio = str(parametri[0])  # nome utente creato
            elif op[1] == "esercizi_chiusi" and parametri:
                dettaglio = str(parametri[0])  # esercizio chiuso o riaperto
            self.operazioni.append((op[0], op[1], dettaglio))
        return self._conn.execute(sql, *args, **kwargs)

    def __getattr__(self, nome):
        return getattr(self._conn, nome)
