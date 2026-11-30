"""Chi non gioca non ha l'obbligo del certificato medico, ma se è segnato si tiene e si vede."""
import datetime
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db, bottone, campo, vai

f = prepara("t_cert_non_gioca")
nuovo(f, "pagina_dashboard")
c = db()
anno = datetime.date.today().year
tra_un_anno = datetime.date.today() + datetime.timedelta(days=365)
for i, nome in ((1, "Bianchi Con Certificato"), (2, "Verdi Senza Certificato")):
    c.execute("INSERT INTO anagrafiche (id, tipo, denominazione) VALUES (?, 'SOCIO_CALCIATORE', ?)", [i, nome])
    c.execute("INSERT INTO tesserati_calcio (anagrafica_id, categoria, ruolo, gioca) VALUES (?, 'STAFF', 'Dirigente', 0)", [i])
c.execute("INSERT INTO certificati_medici (anagrafica_id, data_rilascio, data_scadenza) VALUES (1, '', ?)", [str(tra_un_anno)])
c.commit()

scadenze = lambda i: [r[0] for r in c.execute("SELECT data_scadenza FROM certificati_medici WHERE anagrafica_id = ? ORDER BY id", [i])]
id_di = lambda nome: c.execute("SELECT id FROM anagrafiche WHERE denominazione = ?", [nome]).fetchone()[0]

# 1. Elenco: la data segnata si vede; chi non gioca e non l'ha non risulta «mancante»
at = nuovo(f, "pagina_soci")
vai(at, "soci_scheda", "Elenco")
elenco = at.dataframe[0].value.set_index("Nome")["Certificato fino al"]
assert elenco["Bianchi Con Certificato"] == tra_un_anno.strftime("%d/%m/%Y"), elenco.to_dict()
assert elenco["Verdi Senza Certificato"] == "", elenco.to_dict()


def scheda(nome):
    at = nuovo(f, "pagina_soci")
    vai(at, "soci_scheda", "Modifica")
    sel = campo(at.selectbox, "Seleziona Persona")
    sel.select([o for o in sel.options if o.startswith(nome)][0]).run()
    assert not at.exception, at.exception
    return at


# 2. Scheda di chi non gioca con certificato: la data si vede, si può cambiare e resta salvata
at = scheda("Bianchi Con Certificato")
d = campo(at.date_input, "Data Scadenza Certificato")
assert d.value == tra_un_anno, d.value
nuova_data = tra_un_anno + datetime.timedelta(days=10)
d.set_value(nuova_data)
bottone(at, "💾 Salva Modifiche Scheda").click().run()
assert not at.exception, at.exception
assert scadenze(1) == [str(nuova_data)], scadenze(1)

# 3. Scheda di chi non gioca senza certificato: salvando senza data non se ne crea uno, con la data sì
at = scheda("Verdi Senza Certificato")
bottone(at, "💾 Salva Modifiche Scheda").click().run()
assert not at.exception, at.exception
assert scadenze(2) == [], scadenze(2)
at = scheda("Verdi Senza Certificato")
campo(at.date_input, "Data Scadenza Certificato").set_value(tra_un_anno)
bottone(at, "💾 Salva Modifiche Scheda").click().run()
assert not at.exception, at.exception
assert scadenze(2) == [str(tra_un_anno)], scadenze(2)

# 4. Nuova anagrafica di chi non gioca: il certificato inserito viene salvato
at = nuovo(f, "pagina_soci")
vai(at, "soci_scheda", "Inserimento")
campo(at.text_input, "Cognome e Nome").input("Neri Nuovo Dirigente")
campo(at.checkbox, "⚽ Gioca").uncheck()
campo(at.date_input, "Data Scadenza Certificato").set_value(tra_un_anno)
bottone(at, "Salva in Anagrafica").click().run()
assert not at.exception, at.exception
assert scadenze(id_di("Neri Nuovo Dirigente")) == [str(tra_un_anno)]

# 5. Nuovo tesseramento di un dirigente: certificato facoltativo, se inserito viene salvato
at = nuovo(f, "pagina_tesseramento")
campo(at.text_input, "Cognome e nome").input("Gialli Dirigente Tessera").run()
campo(at.selectbox, "Tesseramento").select("Dirigente").run()
campo(at.date_input, "Scade il").set_value(tra_un_anno).run()
campo(at.toggle, "Incassa").set_value(False).run()
bottone(at, "💾 Salva").click().run()
assert not at.exception, at.exception
assert scadenze(id_di("Gialli Dirigente Tessera")) == [str(tra_un_anno)]

# 6. Nessun obbligo: chi non gioca non compare tra gli avvisi della dashboard
at = nuovo(f, "pagina_dashboard")
testi = " ".join([m.value for m in at.markdown] + [str(d.value.to_dict()) for d in at.dataframe])
assert "Verdi Senza Certificato" not in testi
print("ok")
