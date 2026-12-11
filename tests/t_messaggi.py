"""Modelli dei messaggi: predefiniti identici ai testi di prima, modificabili da una pagina sola."""
import base_test as b

f = b.prepara("messaggi")
b.nuovo(f, "pagina_parametri")
from modules import solleciti, squadra, messaggi

ev = {"data": "2026-10-03", "ora": "15:00", "avversario": "Squadra B", "luogo": "Campo A", "ritrovo_ora": "14:00", "ritrovo_luogo": None, "note": None}
assert squadra.testo_convocazione(ev, ["Rossi", "Bianchi"], "ASD Prova") == (
    "⚽ CONVOCAZIONE - ASD Prova\nPartita del 03/10/2026 ore 15:00 contro Squadra B\n📍 Campo: Campo A\n🕐 Ritrovo: 14:00\n\n"
    "Convocati (2):\n1. Bianchi\n2. Rossi")
nudo = {"data": "2026-10-03"}
assert squadra.testo_convocazione(nudo, ["Rossi"]) == "⚽ CONVOCAZIONE\nPartita del 03/10/2026\n\nConvocati (1):\n1. Rossi"
assert squadra.testo_convocazione(ev, ["Rossi"], "ASD Prova", "{data} {sconosciuta}\nRitrovo {ritrovo}\n{note}\n{convocati}") == (
    "03/10/2026 {sconosciuta}\nRitrovo 14:00\n1. Rossi")
assert solleciti.testo_ricevuta("Mario", [("1/2026", "Quota", 20)], "ASD Prova") == (
    f"Ciao Mario, grazie per il versamento: ti mandiamo la ricevuta n. 1/2026 (Quota) di {solleciti.euro(20)}. ASD Prova")
assert solleciti.testo_ricevuta("Mario", [("1", "Q", 1), ("2", "E", 2)], "", "{nome}: {ricevute}").startswith("Mario: le ricevute n. 1")

c = b.db()
at = b.nuovo(f, "pagina_messaggi")
for chiave, inizio in (("testo_sollecito", "Sollecito"), ("testo_avviso_certificato", "Certificato"),
                       ("testo_ricevuta", "Ricevuta"), ("testo_convocazione", "Convocazione")):
    b.vai(at, "messaggi_scheda", inizio)
    at.text_area(key=f"msg_{chiave}").set_value("Prova {societa}").run()
    assert any("Prova ASD Prova" in x.value for x in at.code), (chiave, [x.value for x in at.code])
    at.button(key=f"msg_{chiave}_salva").click().run()
    assert not at.exception, at.exception
    assert c.execute("SELECT valore FROM impostazioni WHERE chiave = ?", [chiave]).fetchone()[0] == "Prova {societa}"
    at.button(key=f"msg_{chiave}_ripristina").click().run()
    assert not at.exception, at.exception
    assert c.execute("SELECT valore FROM impostazioni WHERE chiave = ?", [chiave]).fetchone()[0] == messaggi.MODELLI[chiave]["predefinito"]
    assert at.text_area(key=f"msg_{chiave}").value == messaggi.MODELLI[chiave]["predefinito"]
b.vai(at, "messaggi_scheda", "Sollecito")
at.text_input(key="msg_istruzioni_pagamento").set_value("Paga al campo.")
at.button(key="msg_testo_sollecito_salva").click().run()
assert c.execute("SELECT valore FROM impostazioni WHERE chiave = 'istruzioni_pagamento'").fetchone()[0] == "Paga al campo."

# il riquadro di modifica non è più nei Parametri
at = b.nuovo(f, "pagina_parametri")
b.vai(at, "tariffe_scheda", "Solleciti")
assert not [x for x in at.text_area if x.label.startswith("Testo del messaggio")]
assert any("Modelli messaggi" in x.value for x in at.caption)
print("OK")
