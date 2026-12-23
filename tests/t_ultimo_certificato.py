"""Due certificati con la stessa scadenza: tutte le pagine leggono lo stesso (quello registrato dopo)."""
import datetime
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db, vai

f = prepara("t_ultimo_certificato")
nuovo(f, "pagina_dashboard")
c = db()
aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', 'Mario Doppio')").lastrowid
c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, gioca, stato) VALUES (?, 'T1', 'PRIMA_SQUADRA', 1, 'ATTIVO')", [aid])
scadenza = (datetime.date.today() + datetime.timedelta(days=10)).isoformat()
for medico, stato in (("Centro vecchio", "IDONEO"), ("Centro nuovo", "NON_IDONEO")):
    c.execute("INSERT INTO certificati_medici (anagrafica_id, data_rilascio, data_scadenza, medico_certificatore, stato_idoneita) "
              "VALUES (?, '2025-01-10', ?, ?, ?)", [aid, scadenza, medico, stato])
c.commit()
visti = {}

at = nuovo(f, "pagina_dashboard")
elenco = [x for x in at.dataframe if "Idoneità" in x.value.columns][0].value
visti["cruscotto"] = elenco["Idoneità"].tolist()
at = nuovo(f, "pagina_squadra")
vai(at, "squadra_scheda", "Rosa")
rosa = [x for x in at.dataframe if "Certificato medico" in x.value.columns][0].value
visti["rosa"] = rosa["Certificato medico"].tolist()
at = nuovo(f, "pagina_soci")
vai(at, "soci_scheda", "Modifica")
menu = [s for s in at.selectbox if s.label.startswith("Seleziona")][0]
menu.set_value([o for o in menu.options if "Mario Doppio" in o][0]).run()
assert not at.exception, at.exception
visti["scheda"] = [x.value for x in at.text_input if x.label == "Medico Certificatore"]
print(visti)
assert visti["cruscotto"] == ["Non idoneo"], "il cruscotto legge il certificato vecchio"
assert "non idoneo" in visti["rosa"][0]
assert visti["scheda"] == ["Centro nuovo"], "la scheda della persona legge il certificato vecchio"
print("TUTTO OK")
