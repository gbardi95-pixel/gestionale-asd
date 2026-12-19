"""Regole per squadra: quali squadre sono attive e quanti giocatori e dirigenti si possono mettere in convocazione e in distinta.

I valori stanno nella tabella `impostazioni` (chiavi `squadra_<CODICE>_attiva`, `..._max_giocatori`, `..._max_dirigenti`): non serve
cambiare la struttura del database. Le funzioni lavorano su un dizionario {chiave: valore}, così si provano senza database.
Il limite è solo un avviso: non blocca mai un salvataggio. Un limite vuoto o 0 significa «nessun limite»."""

# Predefiniti: regolamento UISP calcio a 11, massimo 18 giocatori (11 titolari e 7 riserve) e 4 dirigenti in distinta
MAX_GIOCATORI_PREDEFINITO = 18
MAX_DIRIGENTI_PREDEFINITO = 4
SQUADRE_ATTIVE_PREDEFINITE = {"PRIMA_SQUADRA"}
PREFISSO = "squadra_"


def chiave(codice, campo):
    return f"{PREFISSO}{codice}_{campo}"


def _intero(valore, predefinito):
    """Numero intero >= 0 dal valore salvato; testo vuoto o non numerico = predefinito; 0 = nessun limite (restituisce None)."""
    if valore is None or str(valore).strip() == "":
        return predefinito
    try:
        n = int(float(str(valore).strip().replace(",", ".")))
    except ValueError:
        return predefinito
    return n if n > 0 else None


def squadra_attiva(valori, codice):
    salvato = valori.get(chiave(codice, "attiva"))
    if salvato is None or str(salvato).strip() == "":
        return codice in SQUADRE_ATTIVE_PREDEFINITE
    return str(salvato).strip() == "1"


def squadre_attive(valori, codici):
    """Le squadre attive tra quelle date, nello stesso ordine."""
    return [c for c in codici if squadra_attiva(valori, c)]


def max_giocatori(valori, codice):
    return _intero(valori.get(chiave(codice, "max_giocatori")), MAX_GIOCATORI_PREDEFINITO)


def max_dirigenti(valori, codice):
    return _intero(valori.get(chiave(codice, "max_dirigenti")), MAX_DIRIGENTI_PREDEFINITO)


def stato_limite(n, massimo):
    """('ok'|'raggiunto'|'oltre'|'libero', testo) per il conteggio n rispetto al massimo."""
    if not massimo:
        return "libero", f"{n} selezionati (nessun limite impostato)"
    if n > massimo:
        return "oltre", f"{n} su {massimo}: oltre il massimo di {massimo}"
    if n == massimo:
        return "raggiunto", f"{n} su {massimo}: raggiunto il massimo"
    return "ok", f"{n} su {massimo}"
