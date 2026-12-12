"""Rosa: l'allenatore compila il ruolo in campo dei giocatori della propria squadra; chi è in sola lettura non lo può fare."""
import datetime
import warnings
warnings.filterwarnings("ignore")
import streamlit as st
from streamlit.testing.v1 import AppTest
from base_test import prepara, nuovo, db, bottone, campo, vai

f = prepara("t_ruolo_rosa", 'APP_PASSWORD = "prova"\nNOME_SOCIETA = "ASD Prova"\nACCESSI_PERSONALI = true\n')
nuovo(f, "pagina_dashboard")
c = db()
ids = {}
for nome, categoria, gioca, stato, ruolo in (("Mario Senzaruolo", "PRIMA_SQUADRA", 1, "ATTIVO", None),
                                             ("Luigi Portiere", "PRIMA_SQUADRA", 1, "ATTIVO", "Portiere"),
                                             ("Nino StaffAtleta", "STAFF", 1, "ATTIVO", None),
                                             ("Dante SoloDirigente", "STAFF", 0, "ATTIVO", None),
                                             ("Remo Inattivo", "PRIMA_SQUADRA", 1, "INATTIVO", None),
                                             ("Ugo AltraSquadra", "JUNIORES", 1, "ATTIVO", None)):
    aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', ?)", [nome]).lastrowid
    c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, gioca, stato, ruolo_campo, carica, ruolo_staff) VALUES (?, 'T', ?, ?, ?, ?, 'Consigliere', 'Dirigente')",
              [aid, categoria, gioca, stato, ruolo])
    ids[nome] = aid
for i, ruolo in ((1, "ALLENATORE"), (2, "CONSULTAZIONE")):
    c.execute("INSERT INTO utenti (id, nome_utente, nome, ruolo, squadre, password_hash, cambio_password) VALUES (?, ?, 'Prova', ?, ?, 'x', 0)",
              [i, f"utente{i}", ruolo, "PRIMA_SQUADRA" if ruolo == "ALLENATORE" else None])
c.commit()


def apri(i, ruolo):
    st.cache_data.clear()
    at = AppTest.from_file(f, default_timeout=120)
    at.session_state["autenticato"] = True
    at.session_state["utente"] = {"id": i, "nome_utente": f"utente{i}", "nome": "Prova", "ruolo": ruolo, "squadre": ["PRIMA_SQUADRA"] if ruolo == "ALLENATORE" else [], "cambio_password": False}
    at.session_state["pagina_test"] = "pagina_squadra"
    at.run()
    vai(at, "squadra_scheda", "Rosa")
    assert not at.exception, at.exception
    return at


leggi = lambda nome: c.execute("SELECT ruolo_campo, carica, ruolo_staff FROM tesserati_calcio WHERE anagrafica_id = ?", [ids[nome]]).fetchone()
menu = lambda at: {s.label: s for s in at.selectbox if s.label in ids}

at = apri(1, "ALLENATORE")
print(sorted(menu(at)))
assert sorted(menu(at)) == ["Luigi Portiere", "Mario Senzaruolo", "Nino StaffAtleta"]
assert menu(at)["Luigi Portiere"].value == "Portiere" and menu(at)["Mario Senzaruolo"].value == ""
rosa = [x for x in at.dataframe if "Ruolo in campo" in x.value.columns][0].value.set_index("Giocatore")["Ruolo in campo"]
assert rosa["Luigi Portiere"] == "Portiere" and rosa["Mario Senzaruolo"] == "da completare", rosa.to_dict()
menu(at)["Mario Senzaruolo"].select("Difensore")
menu(at)["Nino StaffAtleta"].select("Attaccante")
bottone(at, "💾 Salva i ruoli").click().run()
assert not at.exception, at.exception
assert leggi("Mario Senzaruolo") == ("Difensore", "Consigliere", "Dirigente")
assert leggi("Nino StaffAtleta") == ("Attaccante", "Consigliere", "Dirigente")
assert leggi("Luigi Portiere") == ("Portiere", "Consigliere", "Dirigente")
assert leggi("Ugo AltraSquadra")[0] is None and leggi("Remo Inattivo")[0] is None
assert menu(at)["Mario Senzaruolo"].value == "Difensore"
assert any("2" in s.value and "ruol" in s.value.lower() for s in at.success), [s.value for s in at.success]
print("compilazione allenatore OK")

menu(at)["Luigi Portiere"].select("")
bottone(at, "💾 Salva i ruoli").click().run()
assert leggi("Luigi Portiere")[0] is None
print("ruolo tolto OK")

at = apri(2, "CONSULTAZIONE")
assert not menu(at) and not [b for b in at.button if b.label.startswith("💾 Salva i ruoli")]
print("TUTTO OK")
