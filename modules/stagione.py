"""Stagione sportiva: periodi, etichette e stagione di competenza di ricevute e movimenti."""
import datetime

from modules import esercizio


def periodo(data, mese):
    """(inizio, fine, etichetta) della stagione che contiene la data."""
    return esercizio.periodo_esercizio(data, mese)


def periodo_da_etichetta(etichetta, mese):
    """(inizio, fine, etichetta) della stagione indicata («2026/27», o «2026» se parte a gennaio)."""
    return periodo(datetime.date(int(str(etichetta)[:4]), int(mese or 1), 1), mese)


def precedente(etichetta, mese):
    return periodo(periodo_da_etichetta(etichetta, mese)[0] - datetime.timedelta(days=1), mese)[2]


def successiva(etichetta, mese):
    return periodo(periodo_da_etichetta(etichetta, mese)[1] + datetime.timedelta(days=1), mese)[2]


def di(data, competenza, mese):
    """Stagione di competenza: quella scritta sul documento, altrimenti quella della sua data."""
    if isinstance(competenza, str) and competenza.strip():
        return competenza.strip()
    if isinstance(data, str):
        data = datetime.date.fromisoformat(data[:10])
    return periodo(data, mese)[2]


def fine_primo_esercizio(etichetta, mese_stagione, mese_esercizio):
    """Ultimo giorno dell'esercizio in corso a inizio stagione, o None se stagione ed esercizio coincidono."""
    inizio, fine, _ = periodo_da_etichetta(etichetta, mese_stagione)
    fine_es = esercizio.periodo_esercizio(inizio, mese_esercizio)[1]
    return fine_es if fine_es < fine else None
