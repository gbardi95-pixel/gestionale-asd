"""In Prima nota data, numero e causale dell'incasso di una ricevuta non si cambiano: altrimenti la ricevuta lo perde
e correggendola nascerebbe un secondo incasso."""
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db, campo

f = prepara("t_incasso_collegato")
nuovo(f, "pagina_dashboard")
c = db()
aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', 'Ada Alfa')").lastrowid
c.execute("INSERT INTO ricevute_istituzionali (numero_ricevuta, data_emissione, anagrafica_id, causale, importo, modalita_pagamento) "
          "VALUES ('1/2026', '2026-05-02', ?, 'Quota Associativa Annua', 50, 'BONIFICO')", [aid])


def movimento(numero, causale):
    m = c.execute("INSERT INTO movimenti_prima_nota (data_registrazione, numero_documento, causale) VALUES ('2026-05-02', ?, ?)", [numero, causale]).lastrowid
    c.execute("INSERT INTO righe_prima_nota (movimento_id, sottoconto_id, dare, avere) VALUES (?, 1, 50, 0), (?, 2, 0, 50)", [m, m])
    c.commit()
    return m


def bloccati(mov):
    at = nuovo(f, "pagina_prima_nota")
    at.text_input(key="pn_mod_cerca").set_value({ricevuta: "1/2026", altro: "F9"}[mov]).run()
    assert not at.exception, at.exception
    k = f"pn_mod_{mov}_"
    return [at.date_input(key=k + "data").disabled, at.text_input(key=k + "doc").disabled, at.text_input(key=k + "causale").disabled]


ricevuta = movimento("1/2026", "Incasso Quota Associativa Annua - Ada Alfa")
altro = movimento("F9", "Affitto campo")
assert bloccati(ricevuta) == [True, True, True], bloccati(ricevuta)
assert bloccati(altro) == [False, False, False]
print("TUTTO OK")
