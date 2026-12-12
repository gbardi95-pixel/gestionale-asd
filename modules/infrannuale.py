"""Situazione infrannuale: previsto, realizzato e quanto manca; posizione con l'ente secondo il suo estratto."""
import pandas as pd

COLONNE = ["Tipo", "Codice conto", "Voce", "Previsto in stagione (€)", "Già incassato o pagato (€)", "Ancora da incassare o pagare (€)", "Rispetto al previsto (€)"]


def tabella(df_conti, previsto, realizzato):
    """df_conti: codice, nome, tipo (COSTO o RICAVO). «Ancora da incassare o pagare» non scende sotto zero."""
    righe = []
    for c in df_conti.itertuples():
        prev = round(float(previsto.get(c.codice, 0.0)), 2)
        fatto = round(float(realizzato.get(c.codice, 0.0)), 2)
        if prev or fatto:
            righe.append(["Entrata" if c.tipo == "RICAVO" else "Uscita", c.codice, c.nome, prev, fatto,
                          round(max(prev - fatto, 0.0), 2), round(fatto - prev, 2)])
    return pd.DataFrame(righe, columns=COLONNE)


def posizione_ente(voci, calcolo):
    """Residuo verso l'ente dalle voci del suo estratto (gli acconti sono negativi): fanno fede le sue cifre.
    calcolo: il residuo che risulterebbe al gestionale, usato solo come controllo."""
    precedenti = round(sum(float(v["importo"]) for v in voci if v.get("precedente")), 2)
    residuo = round(sum(float(v["importo"]) for v in voci), 2)
    return {"residuo": residuo, "stagione": round(residuo - precedenti, 2), "precedenti": precedenti,
            "differenza_dal_calcolo": round(residuo - float(calcolo), 2)}
