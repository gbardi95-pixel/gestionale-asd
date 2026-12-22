"""Se un aggiornamento del database fallisce, la versione non viene segnata come fatta."""
import warnings
warnings.filterwarnings("ignore")
import sqlite3
from base_test import prepara, nuovo, db

f = prepara("t_migrazioni")
nuovo(f, "pagina_dashboard")
from modules import db as modulo

vera = modulo.get_connection


class Cursore:
    def __init__(self, c):
        self.c = c

    def execute(self, sql, *a):
        if "ADD COLUMN xml_base64" in sql:
            raise sqlite3.OperationalError("connessione persa")
        return self.c.execute(sql, *a)

    def __getattr__(self, nome):
        return getattr(self.c, nome)


class Connessione:
    def __init__(self, conn):
        self.conn = conn

    def cursor(self):
        return Cursore(self.conn.cursor())

    def __getattr__(self, nome):
        return getattr(self.conn, nome)


modulo.init_db(9001)  # rifare gli aggiornamenti su un database già a posto non dà errori
assert modulo.versione_schema_db() == 9001
modulo.get_connection = lambda: Connessione(vera())
try:
    modulo.init_db(9002)
    raise AssertionError("errore ignorato")
except sqlite3.OperationalError:
    pass
modulo.get_connection = vera
assert modulo.versione_schema_db() == 9001, modulo.versione_schema_db()
print("TUTTO OK")
