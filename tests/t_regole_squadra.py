"""Regole per squadra: squadre attive e limiti di giocatori e dirigenti (solo avviso)."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from modules import regole_squadra as r

# Predefiniti: solo la prima squadra, 18 giocatori e 4 dirigenti
assert r.squadra_attiva({}, "PRIMA_SQUADRA") and not r.squadra_attiva({}, "JUNIORES")
assert r.max_giocatori({}, "PRIMA_SQUADRA") == 18 and r.max_dirigenti({}, "PRIMA_SQUADRA") == 4
tutte = ["STAFF", "PRIMA_SQUADRA", "JUNIORES", "ALLIEVI"]
assert r.squadre_attive({}, tutte) == ["PRIMA_SQUADRA"]

# Ogni squadra si attiva e si imposta da sola
v = {r.chiave("JUNIORES", "attiva"): "1", r.chiave("JUNIORES", "max_giocatori"): "14", r.chiave("PRIMA_SQUADRA", "attiva"): "0"}
assert r.squadre_attive(v, tutte) == ["JUNIORES"]
assert r.max_giocatori(v, "JUNIORES") == 14 and r.max_giocatori(v, "PRIMA_SQUADRA") == 18

# Valori vuoti, strani o 0
assert r.max_giocatori({r.chiave("X", "max_giocatori"): ""}, "X") == 18
assert r.max_giocatori({r.chiave("X", "max_giocatori"): "boh"}, "X") == 18
assert r.max_giocatori({r.chiave("X", "max_giocatori"): "0"}, "X") is None  # nessun limite
assert r.max_giocatori({r.chiave("X", "max_giocatori"): "12.0"}, "X") == 12

# Avvisi: sotto, al limite, oltre, senza limite
assert r.stato_limite(17, 18)[0] == "ok" and r.stato_limite(18, 18)[0] == "raggiunto"
assert r.stato_limite(19, 18)[0] == "oltre" and "18" in r.stato_limite(19, 18)[1]
assert r.stato_limite(25, None)[0] == "libero"
print("TUTTO OK")
