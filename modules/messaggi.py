"""Messaggi che il gestionale prepara: testo predefinito, parole automatiche ed esempio per l'anteprima."""
from modules import solleciti, squadra

MODELLI = {
    "testo_sollecito": {
        "scheda": "💶 Sollecito quote", "predefinito": solleciti.TESTO_PREDEFINITO, "segnaposto": solleciti.SEGNAPOSTO,
        "dove": "Parametri stagione → Solleciti",
        "esempio": lambda m, societa, pagamento: solleciti.componi(m, "Mario Rossi", 30.0, 20.0, "2026/27", pagamento, societa),
    },
    "testo_avviso_certificato": {
        "scheda": "🩺 Certificato medico", "predefinito": solleciti.TESTO_CERTIFICATO, "segnaposto": solleciti.SEGNAPOSTO_CERTIFICATO,
        "dove": "Dashboard e scadenze → Avvisi da inviare",
        "esempio": lambda m, societa, pagamento: solleciti.componi_certificato(m, "Mario Rossi", "2026-10-31", "2026-10-01", societa),
    },
    "testo_ricevuta": {
        "scheda": "🧾 Ricevuta", "predefinito": solleciti.TESTO_RICEVUTA, "segnaposto": solleciti.SEGNAPOSTO_RICEVUTA,
        "dove": "dopo l'emissione di una ricevuta (Ricevute e quote, Nuovo tesseramento)",
        "esempio": lambda m, societa, pagamento: solleciti.testo_ricevuta("Mario Rossi", [("1/2026", "Quota associativa", 20.0)], societa, m),
    },
    "testo_convocazione": {
        "scheda": "⚽ Convocazione", "predefinito": squadra.TESTO_CONVOCAZIONE, "segnaposto": squadra.SEGNAPOSTO_CONVOCAZIONE,
        "dove": "Convocazioni e presenze",
        "esempio": lambda m, societa, pagamento: squadra.testo_convocazione(
            {"data": "2026-10-03", "ora": "15:00", "avversario": "Squadra B", "luogo": "Campo comunale", "ritrovo_ora": "14:00",
             "ritrovo_luogo": "al campo", "note": "Portare un documento."}, ["Mario Rossi", "Luca Bianchi"], societa, m),
    },
}
