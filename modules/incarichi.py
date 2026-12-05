"""Storico degli incarichi nel consiglio direttivo: chi ha avuto quale carica, da quando e fino a quando.

La carica attuale resta nella scheda della persona; qui se ne conserva la storia. Un incarico senza data di fine è quello
in corso; una data di inizio vuota è «da completare» (non si inventa).
"""
import pandas as pd

# Riempimento iniziale: chi ha già una carica quando lo storico viene creato
SQL_PRIMO_RIEMPIMENTO = ("INSERT INTO incarichi (anagrafica_id, carica) SELECT anagrafica_id, carica FROM tesserati_calcio "
                         "WHERE COALESCE(carica, '') <> ''")

SQL_ELENCO = """
    SELECT i.id, i.anagrafica_id, a.denominazione AS persona, i.carica, i.dal, i.al, i.note
    FROM incarichi i JOIN anagrafiche a ON a.id = i.anagrafica_id
    ORDER BY (i.al IS NOT NULL), i.al DESC,
             CASE i.carica WHEN 'Presidente' THEN 0 WHEN 'Vicepresidente' THEN 1 WHEN 'Segretario' THEN 2 WHEN 'Tesoriere' THEN 3 ELSE 4 END,
             a.denominazione, i.dal
"""

SQL_PRESIDENTI = """
    SELECT a.denominazione FROM anagrafiche a
    WHERE EXISTS (SELECT 1 FROM incarichi i WHERE i.anagrafica_id = a.id AND i.carica = 'Presidente' AND i.al IS NULL)
    ORDER BY a.denominazione
"""


def avviso_presidenti(nomi):
    """Messaggio se risulta più di un Presidente in carica, altrimenti None (nomi = risultato di SQL_PRESIDENTI)."""
    if len(nomi) < 2:
        return None
    return f"Risultano {len(nomi)} Presidenti in carica: {', '.join(nomi)}. Se qualcuno ha lasciato, cambia la carica nella sua scheda."


def registra_carica(conn, anagrafica_id, carica, data=None):
    """Allinea lo storico alla carica scritta nella scheda (il commit spetta a chi chiama).

    Se c'è un incarico in corso diverso lo chiude alla data indicata, che in quel caso è obbligatoria; se c'è una carica
    nuova e non è già aperta la apre dalla stessa data (None = da completare). Senza cambiamenti non scrive nulla.
    """
    carica = carica or None
    if data is not None:
        data = str(data)
        conn.execute("UPDATE incarichi SET al = ? WHERE anagrafica_id = ? AND al IS NULL AND carica IS NOT ?",
                     [data, int(anagrafica_id), carica])
    if carica:
        conn.execute("INSERT INTO incarichi (anagrafica_id, carica, dal) SELECT ?, ?, ? WHERE NOT EXISTS "
                     "(SELECT 1 FROM incarichi WHERE anagrafica_id = ? AND carica = ? AND al IS NULL)",
                     [int(anagrafica_id), carica, data, int(anagrafica_id), carica])


def errore_date(dal, al):
    """Messaggio se la fine precede l'inizio, altrimenti None. Le date vuote non si confrontano."""
    if dal and al and str(al) < str(dal):
        return "La data di fine non può precedere quella di inizio."
    return None


def _data_leggibile(valore, vuoto):
    if valore is None or pd.isna(valore) or not str(valore).strip():
        return vuoto
    data = pd.to_datetime(valore, errors="coerce")
    return str(valore) if pd.isna(data) else data.strftime("%d/%m/%Y")


def tabella(df):
    """Lo storico come si legge a video e nel file Excel (df = risultato di SQL_ELENCO)."""
    return pd.DataFrame(
        [{"Persona": r.persona, "Incarico": r.carica, "Dal": _data_leggibile(r.dal, "da completare"),
          "Al": _data_leggibile(r.al, "in corso"), "Note": "" if r.note is None or pd.isna(r.note) else str(r.note)}
         for r in df.itertuples()],
        columns=["Persona", "Incarico", "Dal", "Al", "Note"])
