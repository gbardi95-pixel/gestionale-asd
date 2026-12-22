"""Estratto conto: una riga su un conto di ricavo commerciale si registra come le altre."""
import warnings
warnings.filterwarnings("ignore")
import pandas as pd
from base_test import prepara, nuovo, db

f = prepara("t_estratto_comm")
nuovo(f, "pagina_dashboard")
from modules.pagine.prima_nota import registra_righe_estratto

c = db()
registra_righe_estratto(c, pd.DataFrame([
    {"Data": "2026-05-02", "Descrizione": "Contributo pubblicitario", "Importo (€)": 100.0, "Conto": "50.02.001 - Sponsor"},
]), "10.01.001")
c.commit()
assert c.execute("SELECT tipo_attivita FROM movimenti_prima_nota").fetchall() == [("COMMERCIALE_398",)]
assert c.execute("SELECT SUM(dare), SUM(avere) FROM righe_prima_nota").fetchone() == (100.0, 100.0)
print("TUTTO OK")
