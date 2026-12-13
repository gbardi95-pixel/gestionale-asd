"""Consigliere che allena, utenti abbinati ai soci e ultimo amministratore."""
import datetime
import warnings
warnings.filterwarnings("ignore")
import streamlit as st
from streamlit.testing.v1 import AppTest
from base_test import prepara, nuovo, db, bottone, campo

SEGRETI = 'APP_PASSWORD = "prova"\nNOME_SOCIETA = "ASD Prova"\nACCESSI_PERSONALI = true\n'
f = prepara("t_permessi", SEGRETI)
nuovo(f, "pagina_dashboard")
from modules import utenti

# 1. Regole dei permessi
S = ["PRIMA_SQUADRA"]
assert not utenti.pagina_permessa("CONSULTAZIONE", "convocazioni")
assert utenti.pagina_permessa("CONSULTAZIONE", "convocazioni", S) and utenti.pagina_permessa("CONSULTAZIONE", "distinte", S)
assert utenti.pagina_permessa("CONSULTAZIONE", "prima-nota", S) and not utenti.pagina_permessa("CONSULTAZIONE", "soci", S)
assert not utenti.pagina_permessa("REVISORE", "convocazioni", S)
assert utenti.puo_scrivere("CONSULTAZIONE", S, True)
assert not utenti.puo_scrivere("CONSULTAZIONE", S, False) and not utenti.puo_scrivere("CONSULTAZIONE", [], True)
assert not utenti.puo_scrivere("REVISORE", S, True)
assert utenti.limita_squadre("CONSULTAZIONE", S, True) and not utenti.limita_squadre("CONSULTAZIONE", S, False)
assert utenti.limita_squadre("ALLENATORE")
print("regole OK")

# 2. Chi è socio
c = db()
oggi = datetime.date.today()
ieri, domani = str(oggi - datetime.timedelta(days=1)), str(oggi + datetime.timedelta(days=1))


def persona(nome, tessera="T", altra=0, stato="ATTIVO", uscita=None):
    a = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', ?)", [nome]).lastrowid
    c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, stato, socio_altra_societa, data_uscita) "
              "VALUES (?, ?, 'PRIMA_SQUADRA', ?, ?, ?)", [a, tessera, stato, altra, uscita])
    c.commit()
    return a


ada = persona("Ada Alfa")
bea = persona("Bea Beta", stato="IN_PRESTITO")
ugo = persona("Ugo Uscito", uscita=ieri)
ivo = persona("Ivo Inattivo", stato="INATTIVO")
scheda = persona("Sara Scheda", tessera="")
ospite = persona("Olga Ospite", altra=1)
futuro = persona("Fabio Futuro", uscita=domani)
assert [r[1] for r in utenti.soci(c)] == ["Ada Alfa", "Bea Beta", "Fabio Futuro"], utenti.soci(c)
print("soci OK")


# 3. Sospensione e ultimo amministratore
def utente(nome, ruolo, anagrafica=None, revisore=0, squadre=None, password="x"):
    u = c.execute("INSERT INTO utenti (nome_utente, nome, ruolo, revisore, squadre, anagrafica_id, password_hash, cambio_password) "
                  "VALUES (?, 'Prova', ?, ?, ?, ?, ?, 0)", [nome, ruolo, revisore, squadre, anagrafica, password]).lastrowid
    c.commit()
    return u


capo = utente("capo", "ADMIN", ugo)
assert utenti.unico_amministratore(c, capo) and not utenti.sospeso(c, capo)   # solo: resta dentro
vice = utente("vice", "ADMIN", ivo)
assert not utenti.sospeso(c, capo) and not utenti.sospeso(c, vice)           # due non soci: nessuno resta chiuso fuori
c.execute("UPDATE utenti SET anagrafica_id = ? WHERE id = ?", [ada, vice]); c.commit()
assert utenti.sospeso(c, capo) and not utenti.sospeso(c, vice) and utenti.unico_amministratore(c, vice)
ex = utente("ex", "CONSULTAZIONE", ugo, password=utenti.cifra_password("Passw0rd!"))
assert utenti.sospeso(c, ex)
assert not utenti.sospeso(c, utente("libero", "SEGRETERIA"))                  # non ancora abbinato
assert not utenti.sospeso(c, utente("rev", "CONSULTAZIONE", ugo, revisore=1))
assert utenti.sospeso(c, utente("sparito", "SEGRETERIA", 99999))              # scheda cancellata


# 3b. Il database è remoto e ogni lettura costa: gli stati di tutti gli utenti si leggono in una volta sola
class Contatore:
    letture = 0

    def execute(self, *a):
        Contatore.letture += 1
        return c.execute(*a)


tutti = [r[0] for r in c.execute("SELECT id FROM utenti").fetchall()]
attesi = {i for i in tutti if utenti.sospeso(c, i)}
assert utenti.sospesi(Contatore()) == attesi and Contatore.letture == 1, Contatore.letture
Contatore.letture = 0
utenti.sospeso(Contatore(), capo)
assert Contatore.letture == 1, Contatore.letture
print("letture OK")
assert utenti.verifica_accesso(c, "ex", "sbagliata")[1] == "Nome utente o password errati."
esito, errore = utenti.verifica_accesso(c, "ex", "Passw0rd!")
assert esito is None and "soci" in errore, errore
c.commit()
print("sospensione OK")

# 4. Sessione già aperta: chi non è più socio esce
st.cache_data.clear()
at = AppTest.from_file(f, default_timeout=120)
at.session_state["autenticato"] = True
at.session_state["utente"] = {"id": ex, "nome_utente": "ex", "nome": "Prova", "ruolo": "CONSULTAZIONE", "squadre": [], "cambio_password": False}
at.run()
assert not at.exception and "autenticato" not in at.session_state
assert any("soci" in e.value for e in at.error), [e.value for e in at.error]
print("sessione OK")

# 5. Consigliere che allena: salva nelle pagine sportive, non altrove
mister = utente("mister", "CONSULTAZIONE", bea, squadre="PRIMA_SQUADRA")


def come(pagina):
    st.cache_data.clear()
    at = AppTest.from_file(f, default_timeout=120)
    at.session_state["autenticato"] = True
    at.session_state["utente"] = {"id": mister, "nome_utente": "mister", "nome": "Prova", "ruolo": "CONSULTAZIONE",
                                  "squadre": S, "cambio_password": False}
    at.session_state["pagina_test"] = pagina
    at.run()
    assert not at.exception, at.exception
    return at


at = come("pagina_squadra")
assert at.selectbox(key="sq_categoria").options and len(at.selectbox(key="sq_categoria").options) == 1
assert [u for u in at.get("file_uploader")], "il calendario si deve poter caricare"
at = come("registra_backup")
assert at.error and c.execute("SELECT valore FROM impostazioni WHERE chiave = 'ultimo_backup'").fetchone() is None
at = come("pagina_preventivo")
assert not [b for b in at.button if b.label.startswith("💾")]
print("consigliere che allena OK")

# 6. Pagina Utenti: socio obbligatorio (tranne revisore), squadre al consigliere, ultimo amministratore
def crea(nome_utente, ruolo, socio=None, nome="", squadre=()):
    at = nuovo(f, "pagina_utenti")
    campo(at.text_input, "Nome utente per entrare").set_value(nome_utente)
    campo(at.selectbox, "Ruolo").set_value(ruolo)
    campo(at.selectbox, "Socio").set_value(socio)
    campo(at.text_input, "Nome e cognome").set_value(nome)
    if squadre:
        campo(at.multiselect, "Squadre").set_value(list(squadre))
    bottone(at, "Crea l'utente").click().run()
    assert not at.exception, at.exception
    return at


at = crea("senza.socio", "SEGRETERIA", nome="Prova Prova")
assert any("socio" in e.value for e in at.error), [e.value for e in at.error]
crea("con.socio", "CONSULTAZIONE", socio=ada, squadre=S)
assert c.execute("SELECT nome, anagrafica_id, squadre FROM utenti WHERE nome_utente = 'con.socio'").fetchone() == ("Ada Alfa", ada, "PRIMA_SQUADRA")
crea("rev.esterno", "REVISORE", nome="Rita Esterna")
assert c.execute("SELECT nome, anagrafica_id, squadre FROM utenti WHERE nome_utente = 'rev.esterno'").fetchone() == ("Rita Esterna", None, None)

at = nuovo(f, "pagina_utenti")   # con la password generale: l'unico amministratore socio è «vice»
assert any("da abbinare" in w.value for w in at.warning), [w.value for w in at.warning]
at.selectbox(key="ut_sel").set_value(vice).run()
[x for x in at.checkbox if x.label.startswith("Attivo")][0].set_value(False)
c.execute("UPDATE utenti SET attivo = 0 WHERE id = ?", [capo]); c.commit()
bottone(at, "💾 Salva le modifiche").click().run()
assert any("unico amministratore" in e.value for e in at.error), [e.value for e in at.error]
assert c.execute("SELECT attivo FROM utenti WHERE id = ?", [vice]).fetchone() == (1,)
print("pagina utenti OK")
print("TUTTO OK")
