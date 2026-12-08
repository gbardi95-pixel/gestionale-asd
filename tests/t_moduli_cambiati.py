"""Pubblicazione con l'app accesa e nessuna pagina aperta: i file di modules/ cambiati vanno ricaricati
prima di aggiornare il database. AppTest, come il server in quella situazione, non scarta i moduli da sé."""
import os
from base_test import prepara, nuovo, db

f = prepara("t_moduli_cambiati")
nuovo(f, "pagina_dashboard")


def cambia(percorso, vecchio, nuovo_testo):
    testo = open(percorso, encoding="utf-8").read()
    assert vecchio in testo, vecchio
    open(percorso, "w", encoding="utf-8").write(testo.replace(vecchio, nuovo_testo, 1))


versione = int(db().execute("SELECT valore FROM impostazioni WHERE chiave='versione_schema'").fetchone()[0])
cambia(os.path.join("modules", "db.py"), "    cursor = conn.cursor()\n\n    try:",
       "    cursor = conn.cursor()\n    cursor.execute('CREATE TABLE IF NOT EXISTS prova_migrazione (id INTEGER)')\n    conn.commit()\n\n    try:")
cambia(os.path.join("modules", "utenti.py"), "def puo_scrivere", "def marca_nuova():\n    return 'nuova'\n\n\ndef puo_scrivere")
# anche i file delle pagine (modules/pagine) vanno ricaricati
cambia(os.path.join("modules", "pagine", "dashboard.py"), "def pagina_dashboard():", "def marca_pagina():\n    return 'nuova'\n\n\ndef pagina_dashboard():")
cambia(f, f"VERSIONE_SCHEMA_DB = {versione}", f"VERSIONE_SCHEMA_DB = {versione + 1}")
cambia(f, "_setup_database(VERSIONE_SCHEMA_DB)\n", "_setup_database(VERSIONE_SCHEMA_DB)\nassert utenti.marca_nuova() == 'nuova'\n"
       "from modules.pagine import dashboard as _pagina_dashboard\nassert _pagina_dashboard.marca_pagina() == 'nuova'\n")

nuovo(f, "pagina_dashboard")
assert db().execute("SELECT COUNT(*) FROM sqlite_master WHERE name='prova_migrazione'").fetchone()[0] == 1, "modifica del database persa"
print("OK: moduli e pagine ricaricati, database aggiornato")
