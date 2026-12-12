"""Calcoli sulle stagioni: etichette, competenza e confine tra esercizio e stagione."""
from datetime import date
import base_test as b

b.prepara("stagione")
from modules import stagione as s

assert s.periodo(date(2026, 8, 31), 9)[2] == "2025/26"
assert s.periodo(date(2026, 9, 1), 9) == (date(2026, 9, 1), date(2027, 8, 31), "2026/27")
assert s.periodo(date(2026, 5, 1), 1)[2] == "2026"
assert s.periodo_da_etichetta("2026/27", 9)[:2] == (date(2026, 9, 1), date(2027, 8, 31))
assert s.periodo_da_etichetta("2026", 1)[:2] == (date(2026, 1, 1), date(2026, 12, 31))
assert s.precedente("2026/27", 9) == "2025/26" and s.successiva("2026/27", 9) == "2027/28"
# la competenza scritta a mano vince sulla data; vuota (None, "" o NaN) = dalla data
assert s.di("2026-08-21", "2026/27", 9) == "2026/27"
for vuota in (None, "", float("nan")):
    assert s.di("2026-08-21", vuota, 9) == "2025/26"
assert s.di(date(2026, 8, 21), None, 7) == "2026/27"
# fine del primo esercizio dentro la stagione; None se esercizio e stagione coincidono
assert s.fine_primo_esercizio("2026/27", 9, 1) == date(2026, 12, 31)
assert s.fine_primo_esercizio("2026/27", 9, 7) == date(2027, 6, 30)
assert s.fine_primo_esercizio("2026/27", 9, 9) is None
print("OK")
