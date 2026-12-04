"""Qualifiche delle persone, su due livelli indipendenti.

In società: sono soci (dalla tessera, vedi libro_soci) ed eventualmente hanno una carica nel consiglio direttivo.
Nello sport: giocano (colonna «gioca») con un ruolo in campo e/o fanno parte dello staff.
Il vecchio campo unico «ruolo» resta nel database come riserva: da qui si ricavano i tre campi nuovi.
"""
import pandas as pd

from modules import incarichi

CARICHE = ["Presidente", "Vicepresidente", "Segretario", "Tesoriere", "Consigliere"]  # tutte nel consiglio direttivo
RUOLI_CAMPO = ["Portiere", "Difensore", "Centrocampista", "Attaccante"]
RUOLI_STAFF = ["Allenatore", "Allenatore in seconda", "Preparatore atletico", "Massaggiatore", "Medico", "Dirigente",
               "Dirigente accompagnatore"]
CAMPI = {"carica": CARICHE, "ruolo_campo": RUOLI_CAMPO, "ruolo_staff": RUOLI_STAFF}
NOMI_CAMPI = {"carica": "carica", "ruolo_campo": "ruolo in campo", "ruolo_staff": "ruolo nello staff"}

# Vecchi valori che non danno né carica né ruolo
_SENZA_QUALIFICA = {"", "calciatore", "socio"}
_ALTRI_NOMI = {"vice presidente": ("carica", "Vicepresidente")}
_DA_VECCHIO = {valore.casefold(): (campo, valore) for campo, valori in CAMPI.items() for valore in valori} | _ALTRI_NOMI

# Nella distinta di gara il vicepresidente si scrive in due parole
_CARICHE_IN_DISTINTA = {"Presidente": "Presidente", "Vicepresidente": "Vice presidente"}


def testo(valore):
    """Valore di una cella come testo: vuoto per None e per le celle mancanti di pandas."""
    return "" if valore is None or pd.isna(valore) else str(valore).strip()


def riconosciuto(vecchio):
    chiave = testo(vecchio).casefold()
    return chiave in _SENZA_QUALIFICA or chiave in _DA_VECCHIO


def da_ruolo(vecchio):
    """I tre campi nuovi ricavati dal vecchio «ruolo»."""
    nuovi = dict.fromkeys(CAMPI)
    trovato = _DA_VECCHIO.get(testo(vecchio).casefold())
    if trovato:
        nuovi[trovato[0]] = trovato[1]
    return nuovi


def _valore_ammesso(campo, valore):
    """Il valore scritto come nell'elenco (maiuscole indifferenti); None se vuoto. Solleva ValueError se non esiste."""
    scritto = testo(valore)
    if not scritto:
        return None
    for ammesso in CAMPI[campo]:
        if ammesso.casefold() == scritto.casefold():
            return ammesso
    altro = _ALTRI_NOMI.get(scritto.casefold())
    if altro and altro[0] == campo:
        return altro[1]
    raise ValueError(f"{NOMI_CAMPI[campo]} non riconosciuto: «{scritto}» (valori ammessi: {', '.join(CAMPI[campo])})")


def da_riga(riga):
    """I tre campi di una riga del file Excel di importazione: colonne Carica, Ruolo_In_Campo, Ruolo_Staff e,
    per i file vecchi, la colonna unica Ruolo, usata solo dove le nuove sono vuote."""
    vecchi = da_ruolo(riga.get("Ruolo"))
    colonne = {"carica": "Carica", "ruolo_campo": "Ruolo_In_Campo", "ruolo_staff": "Ruolo_Staff"}
    return {campo: _valore_ammesso(campo, riga.get(colonna)) or vecchi[campo] for campo, colonna in colonne.items()}


def descrizione(carica, ruolo_campo, ruolo_staff):
    return " · ".join(t for t in (testo(carica), testo(ruolo_campo), testo(ruolo_staff)) if t)


def ruolo_in_distinta(ruolo_staff, carica):
    """Ruolo proposto per chi entra in distinta tra gli autorizzati ad accedere al terreno di gioco."""
    return testo(ruolo_staff) or _CARICHE_IN_DISTINTA.get(testo(carica), "Dirigente accompagnatore")


def calcola_conversione(conn, correzioni=None):
    """Anteprima della conversione, una riga per scheda, senza scrivere nulla.

    correzioni: {anagrafica_id: {campo: valore}} indicate a mano; prevalgono su quanto ricavato dal vecchio «ruolo».
    Quanto ricavato dal vecchio «ruolo» riempie solo i campi ancora vuoti. Funziona anche prima che il database
    abbia le colonne nuove.
    """
    df = pd.read_sql_query("SELECT t.*, a.denominazione AS persona FROM tesserati_calcio t "
                           "JOIN anagrafiche a ON a.id = t.anagrafica_id ORDER BY a.denominazione", conn)
    manuali = {}
    for chiave, valori in (correzioni or {}).items():
        anagrafica_id = int(chiave)
        if anagrafica_id not in set(df["anagrafica_id"].astype(int)):
            raise ValueError(f"correzione per una persona che non ha una scheda: {anagrafica_id}")
        sconosciuti = set(valori) - set(CAMPI)
        if sconosciuti:
            raise ValueError(f"correzione con campi non riconosciuti: {', '.join(sorted(sconosciuti))}")
        manuali[anagrafica_id] = {campo: _valore_ammesso(campo, v) for campo, v in valori.items()}

    piano = []
    for r in df.to_dict("records"):
        ricavati = da_ruolo(r.get("ruolo"))
        scelti = manuali.get(int(r["anagrafica_id"]), {})
        nuovo = {}
        for campo in CAMPI:
            attuale = testo(r.get(campo))
            if scelti.get(campo):
                if scelti[campo] != attuale:
                    nuovo[campo] = scelti[campo]
            elif ricavati[campo] and not attuale:
                nuovo[campo] = ricavati[campo]
        piano.append({
            "id": int(r["id"]), "anagrafica_id": int(r["anagrafica_id"]), "persona": r["persona"],
            "ruolo_attuale": testo(r.get("ruolo")), "gioca": bool(r.get("gioca")), "nuovo": nuovo,
            "finale": {campo: nuovo.get(campo) or testo(r.get(campo)) or None for campo in CAMPI},
            "nota": "" if riconosciuto(r.get("ruolo")) else "vecchio ruolo non riconosciuto: da completare a mano",
        })
    return piano


def applica_conversione(conn, piano):
    """Scrive le modifiche del piano (il salvataggio definitivo, commit, spetta a chi chiama)."""
    for p in piano:
        campi = [c for c in p["nuovo"] if c in CAMPI]
        if campi:
            assegnazioni = ", ".join(f"{c} = ?" for c in campi)
            conn.execute(f"UPDATE tesserati_calcio SET {assegnazioni} WHERE id = ?", [p["nuovo"][c] for c in campi] + [p["id"]])
        if p["nuovo"].get("carica"):
            incarichi.registra_carica(conn, p["anagrafica_id"], p["nuovo"]["carica"])
