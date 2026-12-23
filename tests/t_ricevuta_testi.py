"""La ricevuta in PDF si prepara anche con simboli come «<» nei testi, e l'importo in lettere è scritto correttamente."""
import io
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara

prepara("t_ricevuta_testi")
from pypdf import PdfReader
from modules import ricevuta_pdf

societa = {"denominazione": "ASD <Prova> & C", "sede": "Via <da completare>", "attivita": "Calcio <giovanile>"}
ricevuta = {"numero": "1/2026", "data": "02/05/2026", "praticante": "Ada <Alfa>", "versante": "Bo & Beta",
            "causale": "Quota Associativa Annua - <saldo>", "importo": 50.0, "pagamento": "BONIFICO"}
testo = PdfReader(io.BytesIO(ricevuta_pdf.genera(societa, ricevuta))).pages[0].extract_text()
for atteso in ("ASD <Prova> & C", "Ada <Alfa>", "<saldo>"):
    assert atteso in testo, atteso
for numero, lettere in ((8, "otto"), (108, "centotto"), (101, "centouno"), (180, "centottanta"), (23, "ventitré"),
                        (103, "centotré"), (23000, "ventitremila"), (1108, "millecentotto"), (108000, "centottomila")):
    assert ricevuta_pdf.numero_in_lettere(numero) == lettere, (numero, ricevuta_pdf.numero_in_lettere(numero))
import datetime
import pandas as pd
from modules import rendiconto_pdf

vuoto = pd.DataFrame(columns=["codice", "nome", "tipo", "livello"])
pdf = rendiconto_pdf.genera("ASD <Prova> & C", "2026", datetime.date(2026, 1, 1), datetime.date(2026, 12, 31), vuoto, {}, {}, "2025", None, {}, {})
assert "ASD <Prova> & C" in PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
print("TUTTO OK")
