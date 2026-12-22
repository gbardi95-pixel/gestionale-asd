"""Nell'importazione da Excel una riga che fallisce a metà non lascia una persona inserita a metà."""
import warnings
warnings.filterwarnings("ignore")
import pandas as pd
from base_test import prepara, nuovo, db

f = prepara("t_importa_righe")
nuovo(f, "pagina_dashboard")
from modules.pagine.soci import importa_righe

c = db()
c.execute("CREATE TRIGGER prova_errore BEFORE INSERT ON certificati_medici WHEN NEW.data_scadenza = '2099-01-01' "
          "BEGIN SELECT RAISE(ABORT, 'errore di prova'); END")
c.commit()
quanti, errori = importa_righe(c, pd.DataFrame([
    {"Cognome_Nome": "Ada Alfa", "Carica": "Tesoriere", "Scadenza_Certificato": "2099-01-01"},
    {"Cognome_Nome": "Bo Beta", "Scadenza_Certificato": "2027-05-01"},
]))
c.commit()
assert quanti == 1 and len(errori) == 1, (quanti, errori)
assert c.execute("SELECT denominazione FROM anagrafiche").fetchall() == [("Bo Beta",)]
for tabella in ("tesserati_calcio", "certificati_medici"):
    assert c.execute(f"SELECT COUNT(*) FROM {tabella}").fetchone()[0] == 1, tabella
assert c.execute("SELECT COUNT(*) FROM incarichi").fetchone()[0] == 0
print("TUTTO OK")
