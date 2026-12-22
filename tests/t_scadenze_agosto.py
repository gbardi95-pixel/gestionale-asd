"""Le scadenze F24 che cadono tra il 1° e il 20 agosto slittano al 20 agosto (da confermare con il commercialista)."""
import datetime
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara

prepara("t_scad_agosto")
from modules import scadenze

iva = scadenze.scadenze_iva_398([(datetime.date(2026, 5, 10), 100.0)], 100.0, 50)
assert iva[0]["scadenza"] == datetime.date(2026, 8, 20), iva
mensili = scadenze.scadenze_mensili([(datetime.date(2027, 7, 3), 40.0)], 40.0, "Ritenute")
assert mensili[0]["scadenza"] == datetime.date(2027, 8, 20), mensili
assert scadenze.scadenze_mensili([(datetime.date(2026, 8, 3), 40.0)], 40.0, "Ritenute")[0]["scadenza"] == datetime.date(2026, 9, 16)
print("TUTTO OK")
