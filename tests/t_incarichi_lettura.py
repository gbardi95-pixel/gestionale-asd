"""Storico degli incarichi: chi è in sola lettura lo consulta ma non lo modifica."""
import warnings
warnings.filterwarnings("ignore")
import streamlit as st
from streamlit.testing.v1 import AppTest
from base_test import prepara, nuovo, db, vai

SEGRETI = """APP_PASSWORD = "prova"
NOME_SOCIETA = "ASD Prova"
ACCESSI_PERSONALI = true
"""
f = prepara("t_incarichi_lettura", SEGRETI)
nuovo(f, "pagina_dashboard")
c = db()
aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', 'Fabio Carica')").lastrowid
c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, gioca, carica) VALUES (?, 'T', 'STAFF', 0, 'Presidente')", [aid])
c.execute("INSERT INTO incarichi (anagrafica_id, carica) VALUES (?, 'Presidente')", [aid])
c.execute("INSERT INTO utenti (id, nome_utente, nome, ruolo, password_hash, cambio_password) VALUES (1, 'lettore', 'Prova', 'CONSULTAZIONE', 'x', 0)")
c.commit()
st.cache_data.clear()
at = AppTest.from_file(f, default_timeout=120)
at.session_state["autenticato"] = True
at.session_state["utente"] = {"id": 1, "nome_utente": "lettore", "nome": "Prova", "ruolo": "CONSULTAZIONE", "squadre": [], "cambio_password": False}
at.session_state["pagina_test"] = "pagina_soci"
at.run()
vai(at, "soci_scheda", "Storico")
assert [x for x in at.dataframe if "Incarico" in x.value.columns][0].value["Persona"].tolist() == ["Fabio Carica"]
assert not [b for b in at.button if b.label.startswith(("💾 Aggiungi", "💾 Salva la correzione", "🗑️", "Sì, elimina"))]
print("storico incarichi OK")
