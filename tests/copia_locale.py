"""Prepara una copia LOCALE dei dati veri (Turso in sola lettura) per provare l'app su dati realistici.

Ogni prova che la usa ha la propria cartella. Se PROVE_COPIA indica un file già scaricato (lo fa lancia_tutti) si usa quello,
così i dati si leggono da Turso una volta sola. Lanciato da solo con un percorso, scarica la copia in quel file.
"""
import os, sys, warnings, sqlite3
warnings.filterwarnings("ignore")
RADICE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def segreti_da_env():
    for r in open(os.path.join(RADICE, ".env"), encoding="utf-8"):
        if "=" in r and not r.startswith("#"):
            k, v = r.strip().split("=", 1); os.environ[k] = v.strip().strip('"')


def scarica():
    """La copia completa (byte del file Excel): solo letture."""
    import libsql
    from modules import backup
    t = libsql.connect(os.environ["TURSO_DATABASE_URL"], auth_token=os.environ["TURSO_AUTH_TOKEN"])
    return backup.backup_completo(t, 13)[0]


def togli_turso():
    for k in ("TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN"):
        os.environ.pop(k, None)


if __name__ == "__main__":
    sys.path.insert(0, RADICE)
    segreti_da_env()
    dati = scarica()
    with open(sys.argv[1], "wb") as file_copia:
        file_copia.write(dati)
else:
    from base_test import prepara, nuovo
    f = prepara("t_carico_" + os.path.splitext(os.path.basename(sys.argv[0]))[0])
    nuovo(f, "pagina_dashboard")
    sys.path.insert(0, RADICE)
    from modules import backup
    segreti_da_env()
    scaricata = os.environ.get("PROVE_COPIA")
    if scaricata:
        with open(scaricata, "rb") as file_copia:
            dati = file_copia.read()
    else:
        dati = scarica()
    loc = sqlite3.connect(os.path.join("data", "contabilita_asd.db"))
    _, tab = backup.leggi_copia(dati)
    script, attese = backup.script_ripristino(loc, tab); loc.executescript(script)
    print("copia locale:", sum(attese.values()), "righe")
    togli_turso()  # da qui in poi la prova usa solo la copia locale
