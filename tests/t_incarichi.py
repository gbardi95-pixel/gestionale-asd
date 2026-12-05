"""Storico degli incarichi: chi ha avuto quale carica, da quando e fino a quando."""
import datetime
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db, bottone, campo, vai

f = prepara("t_incarichi")
nuovo(f, "pagina_dashboard")
c = db()


def persona(nome, carica=None):
    aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', ?)", [nome]).lastrowid
    c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, gioca, stato, carica) VALUES (?, 'T', 'STAFF', 0, 'ATTIVO', ?)",
              [aid, carica])
    c.commit()
    return aid


storico = lambda aid: c.execute("SELECT carica, dal, al FROM incarichi WHERE anagrafica_id = ? ORDER BY id", [aid]).fetchall()

# 1. Primo aggiornamento: chi ha già una carica entra nello storico, con la data di inizio da completare
ada = persona("Ada Presidente", "Presidente")
bruno = persona("Bruno Semplice")
c.execute("DROP TABLE incarichi")
c.commit()
from modules.db import init_db
init_db()
assert storico(ada) == [("Presidente", None, None)], storico(ada)
assert storico(bruno) == []
init_db()
assert storico(ada) == [("Presidente", None, None)], "il secondo aggiornamento non deve duplicare"
c.execute("DELETE FROM incarichi")
c.commit()
init_db()
assert storico(ada) == [], "una riga tolta a mano non deve ricomparire"
c.execute("INSERT INTO incarichi (anagrafica_id, carica, dal) VALUES (?, 'Presidente', '2024-07-01')", [ada])
c.commit()
print("primo riempimento OK")


def scheda(nome):
    at = nuovo(f, "pagina_soci")
    vai(at, "soci_scheda", "Modifica")
    sel = campo(at.selectbox, "Seleziona Persona")
    sel.select([o for o in sel.options if o.startswith(nome)][0]).run()
    return at


def salva(at):
    bottone(at, "💾 Salva Modifiche Scheda").click().run()
    assert not at.exception, at.exception
    return at


# 2. Salvare la scheda senza cambiare carica non aggiunge righe
salva(scheda("Ada Presidente"))
assert storico(ada) == [("Presidente", "2024-07-01", None)], storico(ada)

# 3. Una data precedente all'inizio dell'incarico in corso è rifiutata
at = scheda("Ada Presidente")
campo(at.selectbox, "Carica").select("Consigliere")
campo(at.date_input, "Carica dal").set_value(datetime.date(2024, 1, 1))
salva(at)
assert any("precedente" in e.value for e in at.error), [e.value for e in at.error]
assert storico(ada) == [("Presidente", "2024-07-01", None)]
assert c.execute("SELECT carica FROM tesserati_calcio WHERE anagrafica_id = ?", [ada]).fetchone()[0] == "Presidente"

# 4. Cambio di carica: si chiude il vecchio incarico e si apre il nuovo alla data indicata
at = scheda("Ada Presidente")
campo(at.selectbox, "Carica").select("Consigliere")
campo(at.date_input, "Carica dal").set_value(datetime.date(2026, 6, 30))
salva(at)
assert storico(ada) == [("Presidente", "2024-07-01", "2026-06-30"), ("Consigliere", "2026-06-30", None)], storico(ada)

# 5. Carica tolta: l'incarico si chiude (data proposta: oggi)
at = scheda("Ada Presidente")
campo(at.selectbox, "Carica").select("")
salva(at)
oggi = datetime.date.today().isoformat()
assert storico(ada)[-1] == ("Consigliere", "2026-06-30", oggi) and len(storico(ada)) == 2, storico(ada)
print("cambio di carica OK")

# 6. Nuova anagrafica con carica: riga aperta con la data di inizio da completare
at = nuovo(f, "pagina_soci")
vai(at, "soci_scheda", "Inserimento")
campo(at.text_input, "Cognome e Nome").input("Carla Nuova")
campo(at.selectbox, "Carica").select("Segretario")
bottone(at, "Salva in Anagrafica").click().run()
assert not at.exception, at.exception
carla = c.execute("SELECT id FROM anagrafiche WHERE denominazione = 'Carla Nuova'").fetchone()[0]
assert storico(carla) == [("Segretario", None, None)], storico(carla)


def archivio():
    at = nuovo(f, "pagina_soci")
    vai(at, "soci_scheda", "Storico")
    return at


def tabella(at):
    import pandas as pd
    return pd.concat([x.value for x in at.dataframe if "Incarico" in x.value.columns], ignore_index=True)


# 7. La scheda «Storico incarichi» elenca prima quelli in corso, con le date leggibili
t = tabella(archivio())
assert list(t.columns) == ["Persona", "Incarico", "Dal", "Al", "Note", "Periodo"], list(t.columns)
assert t.iloc[0].tolist()[:4] == ["Carla Nuova", "Segretario", "da completare", "in corso"], t.iloc[0].tolist()
assert ["Ada Presidente", "Presidente", "01/07/2024", "30/06/2026"] in [r[:4] for r in t.values.tolist()]

# 8. Incarico passato aggiunto a mano; fine prima dell'inizio rifiutata
at = archivio()
campo(at.selectbox, "Persona").set_value(bruno)
campo(at.selectbox, "Incarico").select("Tesoriere")
campo(at.date_input, "Dal").set_value(datetime.date(2022, 7, 1))
campo(at.date_input, "Al").set_value(datetime.date(2021, 7, 1))
bottone(at, "💾 Aggiungi").click().run()
assert any("precedere" in e.value for e in at.error), [e.value for e in at.error]
assert storico(bruno) == []
campo(at.date_input, "Al").set_value(datetime.date(2024, 6, 30))
bottone(at, "💾 Aggiungi").click().run()
assert not at.exception, at.exception
assert storico(bruno) == [("Tesoriere", "2022-07-01", "2024-06-30")], storico(bruno)
assert c.execute("SELECT carica FROM tesserati_calcio WHERE anagrafica_id = ?", [bruno]).fetchone()[0] is None


def riga(at, nome, incarico):
    rid = c.execute("SELECT i.id FROM incarichi i JOIN anagrafiche a ON a.id = i.anagrafica_id WHERE a.denominazione = ? AND i.carica = ?",
                    [nome, incarico]).fetchone()[0]
    sel = campo(at.selectbox, "Riga da correggere")
    assert any(o.startswith(f"{nome} · {incarico} · dal ") for o in sel.options), sel.options
    sel.set_value(rid).run()
    return at


# 9. Correzione della data di inizio di un incarico in corso: non si può eliminare né chiudere da qui
at = riga(archivio(), "Carla Nuova", "Segretario")
assert not [x for x in at.date_input if x.label.startswith("Data di fine")]
assert not [b for b in at.button if b.label.startswith("Sì, elimina la riga")]
campo(at.date_input, "Data di inizio").set_value(datetime.date(2026, 6, 30))
[x for x in at.text_input if x.label == "Note"][0].input("verbale di prova")
bottone(at, "💾 Salva la correzione").click().run()
assert not at.exception, at.exception
assert c.execute("SELECT dal, al, note FROM incarichi WHERE anagrafica_id = ?", [carla]).fetchone() == ("2026-06-30", None, "verbale di prova")

# 10. Un incarico concluso sbagliato si può eliminare
at = riga(archivio(), "Bruno Semplice", "Tesoriere")
bottone(at, "Sì, elimina la riga").click().run()
assert not at.exception, at.exception
assert storico(bruno) == []
print("scheda storico OK")

# 11. Nuovo tesseramento di un dirigente
at = nuovo(f, "pagina_tesseramento")
campo(at.text_input, "Cognome e nome").input("Dino Rapido").run()
campo(at.selectbox, "Carica").select("Vicepresidente").run()
campo(at.toggle, "Incassa ora").set_value(False).run()
bottone(at, "💾 Salva").click().run()
assert not at.exception, at.exception
dino = c.execute("SELECT id FROM anagrafiche WHERE denominazione = 'Dino Rapido'").fetchone()[0]
assert storico(dino) == [("Vicepresidente", None, None)], storico(dino)

# 12. Anche la conversione dei vecchi ruoli finisce nello storico
from modules import qualifiche
from modules.db import get_connection
elia = persona("Elia Vecchio")
c.execute("UPDATE tesserati_calcio SET ruolo = 'Consigliere' WHERE anagrafica_id = ?", [elia])
c.commit()
conn = get_connection()
qualifiche.applica_conversione(conn, qualifiche.calcola_conversione(conn))
conn.commit()
conn.close()
assert storico(elia) == [("Consigliere", None, None)], storico(elia)

# 13. Eliminando la persona se ne va anche il suo storico
at = scheda("Carla Nuova")
bottone(at, "❌ Conferma Eliminazione").click().run()
assert not at.exception, at.exception
assert storico(carla) == []
print("storico incarichi OK")
