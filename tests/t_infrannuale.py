"""Infrannuale (stagione o esercizio) e posizione con l'ente, dove fanno fede le cifre dell'ente."""
import datetime
import json
import pandas as pd
import base_test as b

f = b.prepara("infrannuale")
b.nuovo(f, "pagina_parametri")
import streamlit as st
from modules import infrannuale

conti = pd.DataFrame([{"codice": "40.01.006", "nome": "Iscrizione", "tipo": "COSTO"}, {"codice": "50.01.004", "nome": "Quote", "tipo": "RICAVO"}])
t = infrannuale.tabella(conti, {"40.01.006": 100}, {"40.01.006": 130, "50.01.004": 20}).set_index("Conto")
assert t.loc["40.01.006", "Da qui alla fine (€)"] == 0 and t.loc["40.01.006", "Differenza (€)"] == 30
assert t.loc["50.01.004", "Previsto (€)"] == 0 and t.loc["50.01.004", "Realizzato (€)"] == 20
assert list(infrannuale.tabella(conti, {"40.01.006": 100}, {"40.01.006": 40})["Da qui alla fine (€)"]) == [60]

voci = [{"voce": "Iscrizione", "importo": 850, "precedente": False}, {"voce": "Multa", "importo": 20, "precedente": True},
        {"voce": "Acconto", "importo": -300, "precedente": False}]
p = infrannuale.posizione_ente(voci, 500.0)
assert (p["residuo"], p["stagione"], p["precedenti"], p["differenza_dal_calcolo"]) == (570.0, 550.0, 20.0, 70.0)
assert infrannuale.posizione_ente(voci, 999.0)["residuo"] == 570.0        # il nostro calcolo non cambia il residuo
assert infrannuale.posizione_ente([], 100.0)["residuo"] == 0.0

c = b.db()
for vista in ("Esercizio", "Stagione"):
    at = b.nuovo(f, "pagina_preventivo")
    at.radio(key="pv_vista").set_value(vista).run()
    b.vai(at, "preventivo_scheda" if vista == "Esercizio" else "previsionale_scheda", "Infrannuale")
    assert not [x for x in at.markdown if "Posizione con l'ente" in x.value]   # spenta di base

c.execute("INSERT INTO impostazioni (chiave, valore) VALUES ('posizione_ente_attiva', '1')")
stag = __import__("modules.pagine.comune", fromlist=["x"]).stagione_sportiva()[2]
c.execute("INSERT INTO impostazioni (chiave, valore) VALUES (?, ?)", [f"posizione_ente_{stag}", json.dumps(voci)])
c.commit()
st.cache_data.clear()
at = b.nuovo(f, "pagina_preventivo")
at.radio(key="pv_vista").set_value("Stagione").run()
b.vai(at, "previsionale_scheda", "Infrannuale")
assert [x for x in at.markdown if "Posizione con l'ente" in x.value]
assert [m for m in at.metric if m.label == "Ancora da versare" and "570,00" in m.value], [(m.label, m.value) for m in at.metric]
at.button(key=f"ente_salva_{stag}").click().run()
assert not at.exception, at.exception
assert len(json.loads(c.execute("SELECT valore FROM impostazioni WHERE chiave = ?", [f"posizione_ente_{stag}"]).fetchone()[0])) == 3

# si attiva e si spegne dai Parametri
at = b.nuovo(f, "pagina_impostazioni")
b.vai(at, "impostazioni_scheda", "Aspetto")
at.toggle(key="ente_attiva").set_value(False).run()
assert not at.exception, at.exception
assert c.execute("SELECT valore FROM impostazioni WHERE chiave = 'posizione_ente_attiva'").fetchone()[0] == "0"
print("OK")
