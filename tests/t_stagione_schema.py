"""Aggiornamento dello schema: competenza, tabelle nuove, parametri copiati sulla stagione, backup e ripristino."""
import io
from datetime import date
import pandas as pd
import base_test as b

f = b.prepara("stagione_schema")
b.nuovo(f, "pagina_parametri")
from modules import db as mdb, backup
from modules.pagine import comune

conn = mdb.get_connection()
colonne = lambda t: [r[1] for r in conn.execute(f"PRAGMA table_info({t})").fetchall()]
assert "stagione_competenza" in colonne("ricevute_istituzionali") and "stagione_competenza" in colonne("movimenti_prima_nota")
assert colonne("arretrati_stagione") == ["stagione", "anagrafica_id", "importo", "data_chiusura"]
assert colonne("preventivi_stagione") == ["stagione", "codice_conto", "totale", "entro"]

metti = lambda es, voce, quota: conn.execute(
    "INSERT INTO parametri_stagione (esercizio, voce, categoria, costo_societa, quota_richiesta) VALUES (?, ?, '', 0, ?)", [es, voce, quota])
righe = lambda: sorted(tuple(r) for r in conn.execute("SELECT esercizio, voce, quota_richiesta FROM parametri_stagione").fetchall())
metti("2026", "ATLETA", 30)
metti("2026", "DIRIGENTE", 20)
metti("2026/27", "DIRIGENTE", 25)  # già impostato per la stagione: non va sovrascritto
mdb.copia_parametri_per_stagione(conn)
attese = [("2026", "ATLETA", 30.0), ("2026", "DIRIGENTE", 20.0), ("2026/27", "ATLETA", 30.0), ("2026/27", "DIRIGENTE", 25.0)]
assert righe() == attese, righe()
mdb.copia_parametri_per_stagione(conn)
assert righe() == attese

# stagione che parte a gennaio: l'etichetta resta quella dell'anno, non si copia nulla
conn.execute("INSERT INTO impostazioni (chiave, valore) VALUES ('mese_inizio_stagione', '1')")
metti("2030", "ATLETA", 10)
mdb.copia_parametri_per_stagione(conn)
assert [r[0] for r in righe() if r[0].startswith("2030")] == ["2030"]
conn.execute("DELETE FROM parametri_stagione WHERE esercizio = '2030'")
conn.execute("UPDATE impostazioni SET valore = '9' WHERE chiave = 'mese_inizio_stagione'")
conn.commit()
comune.st.cache_data.clear()
assert comune.mese_inizio_stagione() == 9
assert comune.stagione_sportiva(date(2026, 8, 31))[2] == "2025/26"

# backup e ripristino riportano le tabelle nuove
conn.execute("INSERT INTO anagrafiche (id, denominazione, tipo) VALUES (900, 'Persona Prova', 'SOCIO_CALCIATORE')")
conn.execute("INSERT INTO arretrati_stagione VALUES ('2025/26', 900, 30, '2026-09-01')")
conn.execute("INSERT INTO preventivi_stagione VALUES ('2026/27', '40.01.006', 500, 200)")
conn.commit()
copia, _ = backup.backup_completo(conn, 25)
fogli = pd.ExcelFile(io.BytesIO(copia)).sheet_names
assert "arretrati_stagione" in fogli and "preventivi_stagione" in fogli
conn.execute("DELETE FROM arretrati_stagione")
conn.execute("DELETE FROM preventivi_stagione")
conn.commit()
conn.executescript(backup.script_ripristino(conn, backup.leggi_copia(copia)[1])[0])
assert conn.execute("SELECT importo FROM arretrati_stagione").fetchone()[0] == 30.0
assert tuple(conn.execute("SELECT totale, entro FROM preventivi_stagione").fetchone()) == (500.0, 200.0)
print("OK")
