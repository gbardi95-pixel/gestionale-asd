"""Chi ha quote arretrate da pagare non si elimina: il debito sparirebbe senza avviso."""
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db, bottone, campo, vai

f = prepara("t_elimina_arretrati")
nuovo(f, "pagina_dashboard")
c = db()
aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', 'Ada Alfa')").lastrowid
c.execute("INSERT INTO tesserati_calcio (anagrafica_id, numero_tessera, categoria, stato) VALUES (?, 'T', 'STAFF', 'ATTIVO')", [aid])
c.execute("INSERT INTO arretrati_stagione (stagione, anagrafica_id, importo, data_chiusura) VALUES ('2025/2026', ?, 80, '2026-06-30')", [aid])
c.commit()

at = nuovo(f, "pagina_soci")
vai(at, "soci_scheda", "Modifica")
sel = campo(at.selectbox, "Seleziona Persona")
sel.select([o for o in sel.options if o.startswith("Ada")][0]).run()
bottone(at, "❌ Conferma Eliminazione").click().run()
assert not at.exception, at.exception
assert c.execute("SELECT COUNT(*) FROM anagrafiche WHERE id = ?", [aid]).fetchone()[0] == 1, "persona eliminata"
assert any("arretrat" in e.value for e in at.error), [e.value for e in at.error]
print("TUTTO OK")
