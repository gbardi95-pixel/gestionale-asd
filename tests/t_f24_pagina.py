"""La scheda dei versamenti F24 si apre e dice che non ce ne sono ancora."""
from base_test import prepara, nuovo

f = prepara("t_f24pag")
at = nuovo(f, "pagina_prima_nota")
at.session_state["pn_sezione"] = "mese"
at.session_state["pn_mese_scheda"] = "🧾 Versamenti F24"
at.run()
assert not at.exception, at.exception
assert any("Versamenti con modello F24" in m.value for m in at.markdown)
assert any("Nessun F24 registrato" in i.value for i in at.info), [i.value for i in at.info]
print("TUTTO OK")
