"""La copia di sicurezza conserva per intero anche i testi più lunghi di una cella di Excel (XML delle fatture, logo)."""
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara, nuovo, db

f = prepara("t_backup_lunghi")
nuovo(f, "pagina_dashboard")
from modules import backup

c = db()
lungo = "=inizio\r\n" + "AbC+/=è " * 12000 + "fine="
formula = "='" * 20000
c.execute("INSERT INTO impostazioni (chiave, valore) VALUES ('prova_lunga', ?)", [lungo])
c.execute("INSERT INTO impostazioni (chiave, valore) VALUES ('prova_formule', ?)", [formula])
al_limite = "=" + "a" * (backup.LIMITE_CELLA - 1)  # con l'apostrofo davanti non starebbe in una cella
c.execute("INSERT INTO impostazioni (chiave, valore) VALUES ('prova_limite', ?)", [al_limite])
c.commit()
copia, _ = backup.backup_completo(c, 27)
c.execute("DELETE FROM impostazioni"); c.commit()
_, tabelle = backup.leggi_copia(copia)
script, _ = backup.script_ripristino(c, tabelle)
c.executescript(script)
valori = dict(c.execute("SELECT chiave, valore FROM impostazioni"))
assert valori["prova_lunga"] == lungo, (len(valori["prova_lunga"]), len(lungo))
assert valori["prova_formule"] == formula, len(valori["prova_formule"])
assert valori["prova_limite"] == al_limite, len(valori["prova_limite"])
print("TUTTO OK")
