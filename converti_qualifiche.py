"""Conversione del vecchio campo «Ruolo» in carica, ruolo in campo e ruolo nello staff.

Senza --applica mostra solo l'anteprima, senza scrivere. Con --applica salva prima la copia di sicurezza
completa in backup/ e poi scrive. Con --database-reale usa il database online indicato nel file .env,
altrimenti quello locale.

    python converti_qualifiche.py [--database-reale] [--correzioni file.json] [--applica]

Il file delle correzioni (da tenere in backup/, mai su GitHub) è {"numero anagrafica": {"carica": "Tesoriere"}}.
"""
import argparse
import datetime
import json
import logging
import os
import pathlib
import sys

import pandas as pd

from modules import backup, qualifiche
from modules.db import get_connection, usa_turso, versione_schema_db

QUI = pathlib.Path(__file__).resolve().parent
log = logging.getLogger("converti_qualifiche")


def _leggi_env(percorso):
    """Porta nell'ambiente le due credenziali del database online scritte nel file .env."""
    for riga in percorso.read_text(encoding="utf-8").splitlines():
        nome, uguale, valore = riga.partition("=")
        if uguale and nome.strip() in ("TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN"):
            os.environ[nome.strip()] = valore.strip().strip("\"'")


def _descrivi(piano):
    righe = [{"N°": p["anagrafica_id"], "Persona": p["persona"], "Ruolo di oggi": p["ruolo_attuale"] or "—",
              "Gioca": "sì" if p["gioca"] else "no", "Carica": p["finale"]["carica"] or "—",
              "Ruolo in campo": p["finale"]["ruolo_campo"] or ("da completare" if p["gioca"] else "—"),
              "Ruolo staff": p["finale"]["ruolo_staff"] or "—", "Cambia": "sì" if p["nuovo"] else "no", "Nota": p["nota"]}
             for p in piano]
    return pd.DataFrame(righe).to_string(index=False) if righe else "Nessuna scheda."


def _copia_di_sicurezza(conn):
    contenuto, _ = backup.backup_completo(conn, versione_schema_db())
    os.makedirs("backup", exist_ok=True)
    percorso = os.path.join("backup", f"backup_prima_delle_qualifiche_{datetime.datetime.now():%Y-%m-%d_%H%M%S}.xlsx")
    with open(percorso + ".tmp", "wb") as f:
        f.write(contenuto)
    os.replace(percorso + ".tmp", percorso)
    return percorso


def main(argomenti=None):
    parser = argparse.ArgumentParser(description="Conversione del vecchio campo «Ruolo» nei tre campi nuovi.")
    parser.add_argument("--applica", action="store_true", help="scrive le modifiche (senza, solo anteprima)")
    parser.add_argument("--database-reale", action="store_true", help="usa il database online indicato in .env")
    parser.add_argument("--correzioni", help="file JSON con cariche e ruoli indicati a mano")
    opzioni = parser.parse_args(argomenti)
    if not log.handlers:
        log.setLevel(logging.INFO)
        for gestore in (logging.StreamHandler(sys.stdout), logging.FileHandler("converti_qualifiche.log", encoding="utf-8")):
            gestore.setFormatter(logging.Formatter("%(message)s"))
            log.addHandler(gestore)

    if opzioni.database_reale:
        _leggi_env(QUI / ".env")
        if not usa_turso():
            log.error("Credenziali del database online non trovate nel file .env.")
            return 1
    correzioni = json.loads(pathlib.Path(opzioni.correzioni).read_text(encoding="utf-8")) if opzioni.correzioni else {}

    conn = get_connection()
    try:
        piano = qualifiche.calcola_conversione(conn, correzioni)
        log.info("Database %s\n%s", "ONLINE" if usa_turso() else "locale", _descrivi(piano))
        da_cambiare = sum(1 for p in piano if p["nuovo"])
        log.info("\nSchede: %d, da modificare: %d", len(piano), da_cambiare)
        if not opzioni.applica:
            log.info("Anteprima: non è stato scritto nulla.")
            return 0
        if not set(qualifiche.CAMPI) <= set(pd.read_sql_query("SELECT * FROM tesserati_calcio LIMIT 0", conn).columns):
            log.error("Il database non ha ancora i campi nuovi: prima va pubblicata (e aperta) la nuova versione dell'app.")
            return 1
        if not da_cambiare:
            log.info("Niente da modificare.")
            return 0
        log.info("Copia di sicurezza: %s", _copia_di_sicurezza(conn))
        try:
            qualifiche.applica_conversione(conn, piano)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        log.info("Schede modificate: %d", da_cambiare)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
