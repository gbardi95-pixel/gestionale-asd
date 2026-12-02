"""Qualifiche separate: carica in società, ruolo in campo e ruolo nello staff; conversione del vecchio campo «Ruolo»."""
import datetime
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db, bottone, campo, vai

f = prepara("t_qualifiche")
from modules import qualifiche, libro_soci, tesseramento

# 1. Conversione di un vecchio «Ruolo»: (carica, ruolo in campo, ruolo nello staff)
casi = {
    "Calciatore": (None, None, None), "Socio": (None, None, None), "": (None, None, None), None: (None, None, None),
    "Portiere": (None, "Portiere", None), "Attaccante": (None, "Attaccante", None),
    "Allenatore": (None, None, "Allenatore"), "Dirigente": (None, None, "Dirigente"),
    "Dirigente Accompagnatore": (None, None, "Dirigente accompagnatore"),
    "Presidente": ("Presidente", None, None), "Vice Presidente": ("Vicepresidente", None, None),
    "Segretario": ("Segretario", None, None), "Consigliere": ("Consigliere", None, None),
}
for vecchio, atteso in casi.items():
    r = qualifiche.da_ruolo(vecchio)
    assert (r["carica"], r["ruolo_campo"], r["ruolo_staff"]) == atteso, (vecchio, r)
    assert qualifiche.riconosciuto(vecchio), vecchio
assert not qualifiche.riconosciuto("Magazziniere")

assert qualifiche.descrizione("Presidente", None, "Allenatore") == "Presidente · Allenatore"
assert qualifiche.descrizione(None, float("nan"), "") == ""
assert qualifiche.ruolo_in_distinta("Allenatore", "Presidente") == "Allenatore"
assert qualifiche.ruolo_in_distinta(None, "Vicepresidente") == "Vice presidente"
assert qualifiche.ruolo_in_distinta(None, None) == "Dirigente accompagnatore"

# 2. Anteprima della conversione: riempie solo i campi vuoti; le correzioni indicate a mano prevalgono
nuovo(f, "pagina_dashboard")  # crea il database con la struttura nuova
c = db()
persone = [(1, "Uno Calciatore", "Calciatore", "PRIMA_SQUADRA", 1), (2, "Due Presidente", "Presidente", "STAFF", 0),
           (3, "Tre Mister", "Allenatore", "STAFF", 1), (4, "Quattro Strano", "Magazziniere", "STAFF", 0),
           (5, "Cinque Accompagnatore", "Dirigente Accompagnatore", "STAFF", 0)]
for i, nome, ruolo, categoria, gioca in persone:
    c.execute("INSERT INTO anagrafiche (id, tipo, denominazione) VALUES (?, 'SOCIO_CALCIATORE', ?)", [i, nome])
    c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, ruolo, data_tesseramento, gioca) "
              "VALUES (?, ?, ?, ?, ?, ?)", [i, f"T{i}", categoria, ruolo, datetime.date.today().isoformat(), gioca])
c.commit()

correzioni = {1: {"carica": "Tesoriere"}, 5: {"carica": "Consigliere"}}
piano = qualifiche.calcola_conversione(c, correzioni)
per_id = {p["anagrafica_id"]: p for p in piano}
assert per_id[1]["nuovo"] == {"carica": "Tesoriere"}, per_id[1]
assert per_id[2]["nuovo"] == {"carica": "Presidente"}, per_id[2]
assert per_id[3]["nuovo"] == {"ruolo_staff": "Allenatore"}, per_id[3]
assert per_id[4]["nuovo"] == {} and "non riconosciuto" in per_id[4]["nota"], per_id[4]
assert per_id[5]["nuovo"] == {"carica": "Consigliere", "ruolo_staff": "Dirigente accompagnatore"}, per_id[5]
assert c.execute("SELECT COUNT(*) FROM tesserati_calcio WHERE carica IS NOT NULL").fetchone()[0] == 0, "l'anteprima non scrive"
for sbagliata in ({99: {"carica": "Tesoriere"}}, {1: {"carica": "Capo"}}, {1: {"squadra": "x"}}):
    try:
        qualifiche.calcola_conversione(c, sbagliata)
    except ValueError:
        pass
    else:
        raise AssertionError(f"correzione sbagliata accettata: {sbagliata}")

qualifiche.applica_conversione(c, piano)
c.commit()
leggi = lambda i: c.execute("SELECT carica, ruolo_campo, ruolo_staff, ruolo, gioca FROM tesserati_calcio WHERE anagrafica_id = ?", [i]).fetchone()
assert leggi(1) == ("Tesoriere", None, None, "Calciatore", 1), leggi(1)
assert leggi(5) == ("Consigliere", None, "Dirigente accompagnatore", "Dirigente Accompagnatore", 0), leggi(5)
assert all(not p["nuovo"] for p in qualifiche.calcola_conversione(c, correzioni)), "ripetendo la conversione non cambia nulla"
c.execute("UPDATE tesserati_calcio SET carica = 'Consigliere' WHERE anagrafica_id = 2")
c.commit()
assert {p["anagrafica_id"]: p for p in qualifiche.calcola_conversione(c, {})}[2]["nuovo"] == {}, "un valore già scelto non si sovrascrive"
c.execute("UPDATE tesserati_calcio SET carica = 'Presidente' WHERE anagrafica_id = 2")
c.commit()

# 3. Libro soci: la qualifica è la carica, altrimenti «Socio»
import pandas as pd
oggi = datetime.date.today()
libro = libro_soci.elenco(pd.read_sql_query(libro_soci.SQL_SOCI, c), pd.DataFrame(columns=["anagrafica_id", "versato"]),
                          datetime.date(oggi.year, 1, 1), datetime.date(oggi.year, 12, 31)).set_index("Cognome e nome")["Qualifica"]
assert libro["Due Presidente"] == "Presidente" and libro["Uno Calciatore"] == "Tesoriere" and libro["Tre Mister"] == "Socio", libro.to_dict()

# 4. Elenco anagrafiche: colonne separate e filtro
at = nuovo(f, "pagina_soci")
vai(at, "soci_scheda", "Elenco")
tabella = at.dataframe[0].value.set_index("Nome")
assert tabella.loc["Due Presidente", "Carica"] == "Presidente"
assert tabella.loc["Tre Mister", "Ruolo staff"] == "Allenatore"
assert "Ruolo" not in tabella.columns and "Ruolo in campo" in tabella.columns


def filtrati(voce):
    a = nuovo(f, "pagina_soci")
    vai(a, "soci_scheda", "Elenco")
    campo(a.selectbox, "Mostra").select(voce).run()
    assert not a.exception, a.exception
    return set(a.dataframe[0].value["Nome"])


assert filtrati("Consiglio direttivo") == {"Uno Calciatore", "Due Presidente", "Cinque Accompagnatore"}
assert filtrati("Giocatori") == {"Uno Calciatore", "Tre Mister"}
assert filtrati("Staff") == {"Tre Mister", "Cinque Accompagnatore"}

# 5. Modifica scheda: i tre campi si salvano insieme, il vecchio «Ruolo» resta com'era
at = nuovo(f, "pagina_soci")
vai(at, "soci_scheda", "Modifica")
sel = campo(at.selectbox, "Seleziona Persona")
sel.select([o for o in sel.options if o.startswith("Tre Mister")][0]).run()
campo(at.selectbox, "Carica").select("Vicepresidente")
campo(at.selectbox, "Ruolo in campo").select("Difensore")
assert campo(at.selectbox, "Ruolo nello staff").value == "Allenatore"
bottone(at, "💾 Salva Modifiche Scheda").click().run()
assert not at.exception, at.exception
assert leggi(3) == ("Vicepresidente", "Difensore", "Allenatore", "Allenatore", 1), leggi(3)

# 6. Nuova anagrafica
at = nuovo(f, "pagina_soci")
vai(at, "soci_scheda", "Inserimento")
campo(at.text_input, "Cognome e Nome").input("Sei Nuovo")
campo(at.selectbox, "Carica").select("Segretario")
campo(at.selectbox, "Ruolo in campo").select("Portiere")
bottone(at, "Salva in Anagrafica").click().run()
assert not at.exception, at.exception
nuovo_id = lambda nome: c.execute("SELECT id FROM anagrafiche WHERE denominazione = ?", [nome]).fetchone()[0]
assert leggi(nuovo_id("Sei Nuovo")) == ("Segretario", "Portiere", None, None, 1), leggi(nuovo_id("Sei Nuovo"))

# 7. Nuovo tesseramento di un dirigente: niente ruolo in campo, carica e staff insieme
at = nuovo(f, "pagina_tesseramento")
campo(at.text_input, "Cognome e nome").input("Sette Dirigente").run()
campo(at.selectbox, "Tesseramento").select("Dirigente").run()
assert not [x for x in at.selectbox if x.label.startswith("Ruolo in campo")]
campo(at.selectbox, "Carica").select("Consigliere").run()
campo(at.selectbox, "Ruolo nello staff").select("Massaggiatore").run()
campo(at.toggle, "Incassa").set_value(False).run()
bottone(at, "💾 Salva").click().run()
assert not at.exception, at.exception
assert leggi(nuovo_id("Sette Dirigente")) == ("Consigliere", None, "Massaggiatore", None, 0), leggi(nuovo_id("Sette Dirigente"))

# 8. Distinta: il ruolo proposto viene dallo staff, in mancanza dalla carica di presidente
at = nuovo(f, "pagina_distinte")
sel = campo(at.multiselect, "Allenatori e dirigenti")
sel.set_value([2, 3]).run()
assert not at.exception, at.exception
ruoli = [x.value for x in at.selectbox if x.label == "Ruolo"]
assert ruoli == ["Presidente", "Allenatore"], ruoli

# 9. Importazione da Excel: nuove colonne, e il vecchio «Ruolo» ancora leggibile
riga = qualifiche.da_riga({"Carica": "tesoriere", "Ruolo_In_Campo": "", "Ruolo_Staff": float("nan")})
assert riga == {"carica": "Tesoriere", "ruolo_campo": None, "ruolo_staff": None}, riga
assert qualifiche.da_riga({"Ruolo": "Allenatore"})["ruolo_staff"] == "Allenatore"
try:
    qualifiche.da_riga({"Carica": "Capo"})
except ValueError:
    pass
else:
    raise AssertionError("carica sconosciuta accettata")

# 10. Aggiornamento dall'ente di tesseramento: i nuovi entrano come giocatori con le qualifiche da completare
csv = "COGNOME;NOME;CODICE FISCALE;N. TESSERA\nOtto;Nuovo;;999\n".encode()
piano_u, _ = tesseramento.calcola_piano(tesseramento.leggi_csv_tesseramento(csv),
                                        pd.DataFrame(columns=["id", "denominazione", "codice_fiscale", "tid", "numero_tessera", "numero_scheda_attivita", "stato"]),
                                        pd.DataFrame(columns=["anagrafica_id", "scad"]))
tesseramento.applica_piano(c, piano_u, {"nuovi": True})
c.commit()
assert leggi(nuovo_id("Otto Nuovo")) == (None, None, None, None, 1), leggi(nuovo_id("Otto Nuovo"))

# 11. Comando di conversione: da solo mostra l'anteprima; con --applica fa prima la copia di sicurezza e poi scrive
import glob
import json
import os
import sys
from base_test import SRC
sys.path.append(SRC)
import converti_qualifiche

c.execute("UPDATE tesserati_calcio SET ruolo = 'Allenatore' WHERE anagrafica_id = ?", [nuovo_id("Otto Nuovo")])
c.commit()
with open("correzioni.json", "w", encoding="utf-8") as fc:
    json.dump({str(nuovo_id("Otto Nuovo")): {"carica": "Consigliere"}}, fc)
assert converti_qualifiche.main(["--correzioni", "correzioni.json"]) == 0
assert leggi(nuovo_id("Otto Nuovo"))[:3] == (None, None, None), "l'anteprima non scrive"
assert not glob.glob(os.path.join("backup", "*.xlsx"))
assert converti_qualifiche.main(["--correzioni", "correzioni.json", "--applica"]) == 0
assert leggi(nuovo_id("Otto Nuovo"))[:3] == ("Consigliere", None, "Allenatore")
assert len(glob.glob(os.path.join("backup", "backup_prima_delle_qualifiche_*.xlsx"))) == 1
print("ok")
