"""Chi è in sola lettura (Consigliere e Revisore) vede dati e documenti ma nessun modulo o pulsante che salva."""
import datetime
import warnings
warnings.filterwarnings("ignore")
import streamlit as st
from streamlit.testing.v1 import AppTest
from base_test import prepara, nuovo, db, vai

SEGRETI = """APP_PASSWORD = "prova"
NOME_SOCIETA = "ASD Prova"
ACCESSI_PERSONALI = true
"""
f = prepara("t_sola_lettura", SEGRETI)
nuovo(f, "pagina_dashboard")
c = db()
oggi = datetime.date.today()
conto = lambda codice: c.execute("SELECT id FROM piano_dei_conti WHERE codice = ?", [codice]).fetchone()[0]


def movimento(data, causale, dare, avere, importo):
    m = c.execute("INSERT INTO movimenti_prima_nota (data_registrazione, numero_documento, causale, tipo_attivita) VALUES (?, 'X', ?, 'ISTITUZIONALE')",
                  [str(data), causale]).lastrowid
    c.execute("INSERT INTO righe_prima_nota (movimento_id, sottoconto_id, descrizione, dare, avere) VALUES (?, ?, ?, ?, 0)", [m, conto(dare), causale, importo])
    c.execute("INSERT INTO righe_prima_nota (movimento_id, sottoconto_id, descrizione, dare, avere) VALUES (?, ?, ?, 0, ?)", [m, conto(avere), causale, importo])
    return m


movimento(oggi, "Ammenda di prova", "40.01.010", "10.01.002", 40)
forn = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('FORNITORE', 'Fornitore Inventato')").lastrowid
c.execute("INSERT INTO fatture_passive (fornitore_id, numero_doc, data_doc, causale_spesa, imponibile, iva, totale) VALUES (?, '1', ?, 'Prova', 50, 0, 50)",
          [forn, str(oggi)])
v = c.execute("INSERT INTO versamenti_f24 (data, modalita_pagamento, totale) VALUES (?, 'BONIFICO', 12)", [str(oggi)]).lastrowid
c.execute("INSERT INTO righe_f24 (versamento_id, codice_tributo, periodo, importo) VALUES (?, '6031', 'prova', 12)", [v])
aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', 'Ada Alfa')").lastrowid
c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, gioca, stato) VALUES (?, 'T', 'PRIMA_SQUADRA', 1, 'ATTIVO')", [aid])
for i, (nome, ruolo, revisore) in enumerate((("capo", "ADMIN", 0), ("lettore", "CONSULTAZIONE", 0), ("controllo", "CONSULTAZIONE", 1)), 1):
    c.execute("INSERT INTO utenti (id, nome_utente, nome, ruolo, revisore, password_hash, cambio_password) VALUES (?, ?, 'Prova', ?, ?, 'x', 0)", [i, nome, ruolo, revisore])
c.commit()
ADMIN, CONSIGLIERE, REVISORE = (1, "ADMIN"), (2, "CONSULTAZIONE"), (3, "REVISORE")
SALVA = ("💾", "🗑️", "✅ Registra", "Salva", "Elimina", "⚙️ Proponi", "📋 Copia", "📥 Proponi", "🔒", "🔓")


def apri(chi, pagina, sezione=None, scheda=None):
    st.cache_data.clear()
    at = AppTest.from_file(f, default_timeout=120)
    at.session_state["autenticato"] = True
    at.session_state["utente"] = {"id": chi[0], "nome_utente": "prova", "nome": "Prova", "ruolo": chi[1], "squadre": [], "cambio_password": False}
    at.session_state["pagina_test"] = pagina
    if sezione:
        at.session_state["pn_sezione"] = sezione
    at.run()
    assert not at.exception, at.exception
    if scheda:
        vai(at, *scheda)
    return at


salvataggi = lambda at: [b.label for b in at.button if b.label.startswith(SALVA)]
campi = lambda at: [x.label for x in list(at.number_input) + list(at.text_input) + list(at.text_area) + list(at.date_input) + list(at.checkbox)]
tabella = lambda at, colonna: [x.value for x in at.dataframe if colonna in x.value.columns]
testi = lambda at: " ".join([m.value for m in at.markdown] + [x.value for x in at.caption] + [x.value for x in at.info] + [x.value for x in at.warning] + [x.value for x in at.success])

# 1. Movimenti: il giornale e i saldi si vedono, i tre riquadri che salvano no
at = apri(ADMIN, "pagina_prima_nota", "movimenti")
assert any(x.startswith("Salva") for x in salvataggi(at)) and any(x.startswith("✅ Registra") for x in salvataggi(at)), salvataggi(at)
for chi in (CONSIGLIERE, REVISORE):
    at = apri(chi, "pagina_prima_nota", "movimenti")
    assert not salvataggi(at) and not campi(at), (salvataggi(at), campi(at))
    assert not [e for e in at.expander if e.label.startswith(("➕", "✏️", "💳"))], [e.label for e in at.expander]
    assert len(at.metric) >= 3 and tabella(at, "Causale")[0]["Causale"].tolist() == ["Ammenda di prova"]
print("movimenti OK")

# 2. F24: resta il registro
at = apri(CONSIGLIERE, "pagina_prima_nota", "mese")
assert not salvataggi(at) and not campi(at), (salvataggi(at), campi(at))
assert tabella(at, "Codice tributo") and "correggere o eliminare" not in testi(at)
print("F24 OK")

# 3. Rendiconto: numeri, mastrino e PDF restano
at = apri(CONSIGLIERE, "pagina_prima_nota", "anno")
assert any(b.label.startswith("Prepara il PDF") for b in at.button) and any(s.label == "Conto" for s in at.selectbox)
assert not salvataggi(at), salvataggi(at)
print("rendiconto OK")

# 4. Apertura e chiusura: si consulta soltanto, prima senza apertura e poi con l'apertura registrata
APERTURA = ("pn_anno_scheda", "Apertura e chiusura")
at = apri(CONSIGLIERE, "pagina_prima_nota", "anno", APERTURA)
assert not salvataggi(at) and not campi(at) and not at.multiselect, (salvataggi(at), campi(at))
assert "non è stato aperto" in testi(at) and "si può salvare" not in testi(at), testi(at)
assert "L'esercizio sociale inizia a" not in [s.label for s in at.selectbox]
inizio = datetime.date(oggi.year, 1, 1)
mov = movimento(inizio, "Apertura di prova", "10.01.002", "40.01.010", 100)
c.execute("INSERT INTO aperture_esercizio (esercizio, data_apertura, movimento_id, creata_il) VALUES (?, ?, ?, 'oggi')", [str(oggi.year), str(inizio), mov])
c.execute("INSERT INTO crediti_apertura (esercizio, anagrafica_id, tipo, importo, descrizione) VALUES (?, ?, 'SOCIO', 70, 'Residuo')", [str(oggi.year), aid])
c.commit()
at = apri(CONSIGLIERE, "pagina_prima_nota", "anno", APERTURA)
assert not salvataggi(at) and not campi(at), (salvataggi(at), campi(at))
assert tabella(at, "Dare (€)") and tabella(at, "Chi deve ancora pagare")[0]["Chi deve ancora pagare"].tolist() == ["Ada Alfa"], testi(at)
at = apri(ADMIN, "pagina_prima_nota", "anno", APERTURA)
assert any(x.startswith("💾 Salva apertura") for x in salvataggi(at)) and any(x.startswith("Elimina apertura") for x in salvataggi(at)), salvataggi(at)
print("apertura e chiusura OK")

# 5. Preventivo: solo il confronto
at = apri(CONSIGLIERE, "pagina_preventivo")
assert not salvataggi(at) and not campi(at), (salvataggi(at), campi(at))
assert len(at.metric) == 3 and "scheda «✏️" not in testi(at), testi(at)
at = apri(ADMIN, "pagina_preventivo", scheda=("preventivo_scheda", "Imposta"))
assert any(x.startswith("💾 Salva il preventivo") for x in salvataggi(at))
print("preventivo OK")

# 6. Dashboard: il Consigliere vede i messaggi pronti ma non può cambiarne il testo; l'amministratore sì
at = apri(CONSIGLIERE, "pagina_dashboard")
assert not salvataggi(at) and not at.text_area and any("Ada Alfa" in m.value for m in at.markdown), salvataggi(at)
assert any(x.startswith("💾 Salva") for x in salvataggi(apri(ADMIN, "pagina_messaggi")))   # i testi si cambiano lì
print("dashboard OK")

# 7. Il proprio account: la password si può sempre cambiare
at = apri(CONSIGLIERE, "pagina_account")
assert [b for b in at.button if b.label == "Salva la nuova password"]
print("TUTTO OK")
