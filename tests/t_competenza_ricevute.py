"""La stagione di competenza di un movimento che non è l'incasso di una ricevuta non tocca la ricevuta con stesso numero e data."""
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db

f = prepara("t_competenza_ric")
nuovo(f, "pagina_dashboard")
from modules.pagine.comune import salva_competenza

c = db()
aid = c.execute("INSERT INTO anagrafiche (tipo, denominazione) VALUES ('SOCIO_CALCIATORE', 'Ada Alfa')").lastrowid
c.execute("INSERT INTO ricevute_istituzionali (numero_ricevuta, data_emissione, anagrafica_id, causale, importo, modalita_pagamento) "
          "VALUES ('1/2026', '2026-05-02', ?, 'Quota Associativa Annua', 50, 'BONIFICO')", [aid])
movimento = lambda causale: c.execute("INSERT INTO movimenti_prima_nota (data_registrazione, numero_documento, causale) "
                                      "VALUES ('2026-05-02', '1/2026', ?)", [causale]).lastrowid
incasso, altro = movimento("Incasso Quota Associativa Annua - Ada Alfa"), movimento("Fattura Sponsor Ditta")
della_ricevuta = lambda: c.execute("SELECT stagione_competenza FROM ricevute_istituzionali").fetchone()[0]
salva_competenza(c, {altro: "2026/2027"})
assert della_ricevuta() is None, della_ricevuta()
salva_competenza(c, {incasso: "2025/2026"})
assert della_ricevuta() == "2025/2026"
print("TUTTO OK")
