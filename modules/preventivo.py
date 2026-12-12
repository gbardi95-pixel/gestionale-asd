"""Preventivo dell'esercizio: importi previsti per conto di costo e di ricavo, a confronto con il consuntivo della prima nota."""
import pandas as pd

from modules import quote

CONTO_QUOTE = quote.CONTO_RICAVO_QUOTE


def proposta_da_parametri(df_tesserati, df_parametri):
    """Importi suggeriti dai parametri della stagione: quote dovute dai tesserati attivi e costi dei tesseramenti.
    La cauzione non c'è perché è un deposito che torna indietro, non un costo."""
    proposta = {}
    df_sit = quote.situazione_quote(df_tesserati, df_parametri, None)
    if not df_sit.empty:
        proposta[CONTO_QUOTE] = round(float(df_sit["Dovuto (€)"].sum()), 2)
    df_costo = quote.costo_tesseramenti(df_tesserati, df_parametri)
    for conto, totale in df_costo.groupby("Conto")["Totale (€)"].sum().items():
        if conto != quote.CONTO_VOCE["CAUZIONE"] and totale:
            proposta[conto] = round(float(proposta.get(conto, 0.0)) + float(totale), 2)
    return proposta


def consuntivo(df_movimenti):
    """Importo realizzato per conto dai totali dare/avere: costi = dare - avere, ricavi = avere - dare.

    df_movimenti: codice, tipo, dare, avere.
    """
    if df_movimenti.empty:
        return {}
    segno = df_movimenti["tipo"].map({"COSTO": 1, "RICAVO": -1}).fillna(0)
    valori = (df_movimenti["dare"] - df_movimenti["avere"]) * segno
    return {c: round(float(v), 2) for c, v in zip(df_movimenti["codice"], valori)}


def confronto(df_conti, previsto, realizzato):
    """Tabella preventivo / consuntivo con differenze. df_conti: codice, nome, tipo (COSTO o RICAVO)."""
    righe = []
    for c in df_conti.itertuples():
        prev = float(previsto.get(c.codice, 0.0))
        cons = float(realizzato.get(c.codice, 0.0))
        if not prev and not cons:
            continue
        righe.append({
            "Tipo": "Entrata" if c.tipo == "RICAVO" else "Uscita",
            "Codice conto": c.codice,
            "Voce": c.nome,
            "Preventivo (€)": round(prev, 2),
            "Realizzato (€)": round(cons, 2),
            "Rispetto al preventivo (€)": round(cons - prev, 2),
            "% del preventivo raggiunta": round(cons / prev * 100, 1) if prev else None,
        })
    return pd.DataFrame(righe, columns=["Tipo", "Codice conto", "Voce", "Preventivo (€)", "Realizzato (€)", "Rispetto al preventivo (€)", "% del preventivo raggiunta"])


def totali(df_confronto):
    """(entrate previste, uscite previste, entrate realizzate, uscite realizzate)."""
    if df_confronto.empty:
        return 0.0, 0.0, 0.0, 0.0
    e = df_confronto[df_confronto["Tipo"] == "Entrata"]
    u = df_confronto[df_confronto["Tipo"] == "Uscita"]
    return (float(e["Preventivo (€)"].sum()), float(u["Preventivo (€)"].sum()),
            float(e["Realizzato (€)"].sum()), float(u["Realizzato (€)"].sum()))


CONTO_SPONSOR = "50.02.001"


def errori_previsionale(valori):
    """Conti in cui la parte «entro fine esercizio» supera il totale di stagione. valori: {conto: (totale, entro)}."""
    return [c for c, (totale, entro) in valori.items() if float(entro) > float(totale) + 0.005]


def cassa_esercizio(precedente, corrente):
    """Preventivo di cassa dell'esercizio: «dopo» della stagione precedente + «entro» di quella che inizia.
    precedente, corrente: {conto: (totale, entro)} oppure None se la stagione non è stata preventivata."""
    cassa = {}
    for conto, (totale, entro) in (precedente or {}).items():
        cassa[conto] = cassa.get(conto, 0.0) + float(totale) - float(entro)
    for conto, (_, entro) in (corrente or {}).items():
        cassa[conto] = cassa.get(conto, 0.0) + float(entro)
    return {c: round(v, 2) for c, v in cassa.items() if round(v, 2)}


def da_trovare_sponsor(previsto, tipi):
    """Uscite previste meno entrate previste diverse dalle sponsorizzazioni. previsto: {conto: importo}; tipi: {conto: COSTO/RICAVO}."""
    uscite = sum(float(v) for c, v in previsto.items() if tipi.get(c) == "COSTO")
    altre = sum(float(v) for c, v in previsto.items() if tipi.get(c) == "RICAVO" and c != CONTO_SPONSOR)
    return round(uscite - altre, 2)
