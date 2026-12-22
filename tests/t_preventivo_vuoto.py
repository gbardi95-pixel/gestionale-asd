"""Preventivo e consuntivo: dove il preventivo è zero la percentuale si legge «—», non «None»."""
import datetime
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db

f = prepara("t_preventivo_vuoto")
nuovo(f, "pagina_dashboard")
c = db()
costi = c.execute("SELECT codice, id FROM piano_dei_conti WHERE livello = 3 AND tipo = 'COSTO' ORDER BY codice LIMIT 2").fetchall()
mese = c.execute("SELECT strftime('%Y-%m-%d', 'now')").fetchone()[0]
# Il primo conto ha solo il consuntivo, il secondo solo il preventivo
mov = c.execute("INSERT INTO movimenti_prima_nota (data_registrazione, causale) VALUES (?, 'Prova')", [mese]).lastrowid
c.execute("INSERT INTO righe_prima_nota (movimento_id, sottoconto_id, dare, avere) VALUES (?, ?, 50, 0)", [mov, costi[0][1]])
c.commit()
at = nuovo(f, "pagina_preventivo")
esercizio = at.selectbox(key="pv_esercizio").value
c.execute("INSERT INTO preventivi (esercizio, codice_conto, importo) VALUES (?, ?, 200)", [esercizio, costi[1][0]])
c.commit()
at = nuovo(f, "pagina_preventivo")
tab = [x for x in at.dataframe if "% del preventivo raggiunta" in x.value.columns][0]
valori = tab.value.set_index("Codice conto")["% del preventivo raggiunta"]
assert valori.isna()[costi[0][0]] and valori[costi[1][0]] == 0, valori.to_dict()
print("testo per le celle vuote:", repr(tab.proto.placeholder))
assert tab.proto.placeholder == "—", "le celle vuote si leggono «None»"
print("TUTTO OK")
