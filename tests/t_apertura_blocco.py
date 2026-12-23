"""L'apertura dell'esercizio si salva solo se prima non ci sono già registrazioni: altrimenti i saldi si conterebbero due volte."""
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db


f = prepara("t_ap_blocco")
nuovo(f, "pagina_dashboard")  # crea il database e rende importabili i moduli
from modules import esercizio

def apri():
    at = nuovo(f, "pagina_prima_nota")
    at.session_state["pn_sezione"] = "anno"
    at.session_state["pn_anno_scheda"] = "📂 Apertura e chiusura esercizio"
    at.run()
    scelta = [s for s in at.selectbox if s.label == "Esercizio da aprire"][0].value
    at.number_input(key=f"ap_{scelta}_{esercizio.CONTI_APERTURA[0][0]}").set_value(100.0).run()
    assert not at.exception, at.exception
    salva = [b for b in at.button if "Salva apertura" in b.label][0]
    return salva.disabled, [w.value for w in at.warning if "li conterebbe due volte" in w.value]

disabilitato, avviso = apri()
assert not disabilitato and not avviso, (disabilitato, avviso)

c = db()
c.execute("INSERT INTO movimenti_prima_nota (data_registrazione, numero_documento, causale) VALUES ('2020-01-10', 'V1', 'vecchia registrazione')")
c.commit()
disabilitato, avviso = apri()
assert disabilitato and avviso, (disabilitato, avviso)
print("TUTTO OK")
