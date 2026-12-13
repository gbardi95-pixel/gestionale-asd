"""Colore personale dell'interfaccia: scelta in «Il mio account»."""
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db, bottone

SEGRETI = 'APP_PASSWORD = "prova"\nNOME_SOCIETA = "ASD Prova"\nACCESSI_PERSONALI = true\n'
f = prepara("t_colore", SEGRETI)
nuovo(f, "pagina_dashboard")
import streamlit as st
from streamlit.testing.v1 import AppTest
from modules import colori


def luminanza(esa):
    canali = [int(esa[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in canali]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


# 1. Colori e CSS
for vuoto in (None, "", "boh"):
    assert colori.css_personale(vuoto) == "" and colori.tinta(vuoto) == colori.PREDEFINITO
for chiave, (nome, esa) in colori.COLORI.items():
    assert 1.05 / (luminanza(esa) + 0.05) >= 4.5, f"{nome}: testo bianco poco leggibile"
css = colori.css_personale("verde")
for pezzo in (colori.tinta("verde"), "stSidebarNav", "stNavSectionHeader", "stBaseButton-primary", "stButtonGroup",
              "data-selected", "stSidebar", "stHeader"):
    assert pezzo in css, pezzo
from modules.pagine import comune
assert "stHeadingWithActionElements" in comune.CSS_ASPETTO["icone"]  # titoli di pagina, non solo il menu
print("colori OK")

c = db()
assert "colore" in [r[1] for r in c.execute("PRAGMA table_info(utenti)")]
# Due amministratori non servono: l'utente di prova è di sola consultazione
uid = c.execute("INSERT INTO utenti (nome_utente, nome, ruolo, password_hash, cambio_password) VALUES ('lettore', 'Lea Lettrice', "
                "'CONSULTAZIONE', 'x', 0)").lastrowid
c.commit()


def entra(utente=True):
    st.cache_data.clear()
    at = AppTest.from_file(f, default_timeout=120)
    at.session_state["autenticato"] = True
    if utente:
        at.session_state["utente"] = {"id": uid, "nome_utente": "lettore", "nome": "Lea Lettrice", "ruolo": "CONSULTAZIONE",
                                      "squadre": [], "cambio_password": False}
    at.session_state["pagina_test"] = "pagina_account"
    at.run()
    assert not at.exception, at.exception
    return at


def stili(at):
    return " ".join(str(e.proto) for e in at.get("html"))


def salvato():
    return c.execute("SELECT colore FROM utenti WHERE id = ?", [uid]).fetchone()[0]


# 2. Scelta e salvataggio
at = entra()
assert at.radio(key="colore_scelta").value == "" and colori.tinta("verde") not in stili(at)
at.radio(key="colore_scelta").set_value("verde").run()
bottone(at, "💾 Salva il colore").click().run()
assert not at.exception, at.exception
assert salvato() == "verde", salvato()
assert colori.tinta("verde") in stili(at), "il colore deve cambiare subito"
assert colori.tinta("verde") in stili(entra()), "il colore resta al nuovo accesso"

# 3. Ritorno al colore dell'associazione
at = entra()
at.radio(key="colore_scelta").set_value("").run()
bottone(at, "💾 Salva il colore").click().run()
assert salvato() is None
assert colori.tinta("verde") not in stili(at)

# 4. Password generale: nessuna scelta
at = entra(utente=False)
assert not [r for r in at.radio if r.key == "colore_scelta"]
print("account OK")
