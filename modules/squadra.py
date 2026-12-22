"""Convocazioni per le partite e presenze agli allenamenti: testo della convocazione e statistiche di presenza."""
import re
import pandas as pd



def _data_it(data):
    return "/".join(reversed(str(data)[:10].split("-")))


# L'ultimo certificato medico di ogni persona, uno solo per persona: quello con la scadenza più lontana e,
# a parità di scadenza, quello registrato dopo. Si usa come tabella: «LEFT JOIN {SQL_ULTIMI_CERTIFICATI} c ON …»
SQL_ULTIMI_CERTIFICATI = ("(SELECT * FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY anagrafica_id ORDER BY data_scadenza DESC, id DESC) AS posto "
                          "FROM certificati_medici) WHERE posto = 1)")


def motivo_certificato(scadenza, idoneita, giorno):
    """Perché il certificato non permette di giocare in quel giorno ('' se è in regola). Date AAAA-MM-GG."""
    if not isinstance(scadenza, str) or not scadenza:
        return "certificato medico mancante"
    if scadenza[:10] < str(giorno)[:10]:
        return f"certificato medico scaduto il {_data_it(scadenza)}"
    if idoneita in ("NON_IDONEO", "IN_ATTESA"):
        return f"certificato medico: {idoneita.replace('_', ' ').lower()}"
    return ""


TESTO_CONVOCAZIONE = (
    "⚽ CONVOCAZIONE - {societa}\nPartita del {data} ore {ora} contro {avversario}\n📍 Campo: {campo}\n"
    "🕐 Ritrovo: {ritrovo}\n\nConvocati ({numero}):\n{convocati}\n\n{note}"
)
SEGNAPOSTO_CONVOCAZIONE = {
    "{societa}": "nome della società", "{data}": "data della partita", "{ora}": "ora", "{avversario}": "avversario",
    "{campo}": "campo di gioco", "{ritrovo}": "ora e luogo del ritrovo", "{numero}": "quanti sono i convocati",
    "{convocati}": "elenco dei convocati", "{note}": "note della convocazione",
}


def testo_convocazione(evento, convocati, societa="", modello=None):
    """Messaggio da incollare nel gruppo WhatsApp della squadra.

    evento: dict con data (AAAA-MM-GG), ora, avversario, luogo, ritrovo_ora, ritrovo_luogo, note.
    convocati: elenco di nomi. Un dato mancante fa sparire la riga che non ne ha altri.
    """
    valori = {
        "societa": societa, "data": _data_it(evento["data"]), "ora": evento.get("ora"), "avversario": evento.get("avversario"),
        "campo": evento.get("luogo"), "ritrovo": " – ".join(x for x in (evento.get("ritrovo_ora"), evento.get("ritrovo_luogo")) if x),
        "numero": len(convocati), "convocati": "\n".join(f"{i}. {nome}" for i, nome in enumerate(sorted(convocati), start=1)),
        "note": evento.get("note"),
    }
    valori = {k: str(v) if v else "" for k, v in valori.items()}
    righe = []
    for riga in (modello or TESTO_CONVOCAZIONE).replace("\r", "").split("\n"):
        presenti = [k for k in re.findall(r"\{(\w+)\}", riga) if k in valori]
        if presenti and not any(valori[k] for k in presenti) and "CONVOCAZIONE" not in riga:
            continue
        # il pezzo di frase legato a un dato che manca (« ore », « contro », « - ») va via con lui
        for k, prima in (("societa", " - "), ("ora", " ore "), ("avversario", " contro ")):
            if not valori[k]:
                riga = riga.replace(prima + "{" + k + "}", "")
        righe.append(re.sub(r"\{(\w+)\}", lambda m: valori.get(m.group(1), m.group(0)), riga))
    return "\n".join(righe).rstrip()


def statistiche(df_presenze):
    """Presenze agli allenamenti e convocazioni per persona.

    df_presenze: anagrafica_id, nome, tipo (ALLENAMENTO/PARTITA), stato.
    """
    colonne = ["Giocatore", "Allenamenti", "Presenze", "Assenze giustificate", "Assenze", "Presenza (%)", "Convocazioni"]
    if df_presenze.empty:
        return pd.DataFrame(columns=colonne)
    righe = []
    for (aid, nome), g in df_presenze.groupby(["anagrafica_id", "nome"]):
        all_ = g[g["tipo"] == "ALLENAMENTO"]
        n_all = len(all_)
        pres = int((all_["stato"] == "PRESENTE").sum())
        righe.append({
            "Giocatore": nome, "Allenamenti": n_all, "Presenze": pres,
            "Assenze giustificate": int((all_["stato"] == "GIUSTIFICATO").sum()),
            "Assenze": int((all_["stato"] == "ASSENTE").sum()),
            "Presenza (%)": round(pres / n_all * 100) if n_all else None,
            "Convocazioni": int(((g["tipo"] == "PARTITA") & (g["stato"] == "CONVOCATO")).sum()),
        })
    return pd.DataFrame(righe, columns=colonne).sort_values(["Presenza (%)", "Giocatore"], ascending=[False, True], na_position="last")
