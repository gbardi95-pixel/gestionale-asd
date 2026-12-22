"""Dopo 5 tentativi sbagliati la password generale si blocca per qualche minuto."""
import warnings
warnings.filterwarnings("ignore")
from streamlit.testing.v1 import AppTest
from base_test import prepara, db, campo

f = prepara("t_blocco_generale")
at = AppTest.from_file(f, default_timeout=120)
at.run()


def entra(password):
    campo(at.text_input, "Password").set_value(password)
    at.button[0].click().run()
    assert not at.exception, at.exception
    return "autenticato" in at.session_state and at.session_state["autenticato"]


for _ in range(5):
    assert not entra("sbagliata")
assert not entra("prova"), "la password giusta entra anche dopo 5 errori"
assert any("bloccato" in e.value for e in at.error), [e.value for e in at.error]
c = db()
c.execute("UPDATE registro_attivita SET quando = datetime(quando, '-11 minutes')")
c.commit()
assert entra("prova"), "passato il blocco non si entra"
print("TUTTO OK")
