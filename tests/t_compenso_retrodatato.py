"""Un compenso inserito o eliminato prima di altri dello stesso anno avvisa che ritenute e progressivi successivi non si ricalcolano."""
import datetime
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db, bottone, campo, vai

f = prepara("t_comp_retro")
nuovo(f, "pagina_dashboard")
c = db()
aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('COLLABORATORE_SPORTIVO', 'Mister Uno')").lastrowid
c.execute("INSERT INTO collaboratori_sportivi (anagrafica_id, mansione, tipo_contratto) VALUES (?, 'Allenatore', 'CO.CO.CO_SPORTIVO')", [aid])
c.commit()
at = nuovo(f, "pagina_lavoro_sportivo")
vai(at, "collab_scheda", "Compensi")
anno = datetime.date.today().year


def compenso(data):
    sel = campo(at.selectbox, "Seleziona Collaboratore")
    sel.set_value(sel.options[0])
    campo(at.date_input, "Data Erogazione").set_value(data)
    campo(at.number_input, "Importo Lordo").set_value(1000.0)
    bottone(at, "Eroga Compenso").click().run()
    assert not at.exception, at.exception
    return " ".join(s.value for s in at.success)


assert "successiv" not in compenso(datetime.date(anno, 3, 31))
testo = compenso(datetime.date(anno, 1, 31))
assert "successiv" in testo and "consulente del lavoro" in testo, testo


def avvisi(mov):
    at = nuovo(f, "pagina_prima_nota")
    sb = at.selectbox(key="pn_mod_sel")
    sb.set_value([o for o in sb.options if o.startswith(f"N° {mov} ")][0]).run()
    return " ".join(w.value for w in at.warning)


assert "successiv" in avvisi(2)  # quello di gennaio: dopo c'è marzo
assert "successiv" not in avvisi(1)
print("TUTTO OK")
