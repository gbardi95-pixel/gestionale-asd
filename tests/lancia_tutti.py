"""Lancia tutte le prove, più d'una insieme, e dice quali riescono. Uso: python tests/lancia_tutti.py

Ogni prova è un programma a sé, con la propria cartella e il proprio database: per questo possono girare in parallelo.
Quante insieme: una per processore (PROVE_INSIEME=1 per lanciarle una alla volta).
La copia dei dati veri, per le prove che la usano (copia_locale), si scarica una volta sola e alla fine si cancella.
"""
import glob, os, shutil, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor, as_completed

from base_test import SCR

AQUI = os.path.dirname(os.path.abspath(__file__))
ambiente = dict(os.environ, PYTHONIOENCODING="utf-8")
for k in ("TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN", "PROVE_COPIA"):
    ambiente.pop(k, None)  # le prove non devono mai toccare il database vero


def esegui(*argomenti):
    return subprocess.run([sys.executable, *argomenti], cwd=AQUI, env=ambiente, capture_output=True, text=True, encoding="utf-8", errors="replace")


inizio = time.time()
prove = sorted(glob.glob(os.path.join(AQUI, "t_*.py")) + glob.glob(os.path.join(AQUI, "test_*.py")))
insieme = max(1, int(os.environ.get("PROVE_INSIEME") or os.cpu_count() or 1))
falliti = []
with tempfile.TemporaryDirectory(dir=SCR) as cartella:
    copia = os.path.join(cartella, "copia.xlsx")
    if esegui(os.path.join(AQUI, "copia_locale.py"), copia).returncode == 0:  # senza .env ogni prova che la vuole lo dirà
        ambiente["PROVE_COPIA"] = copia
    try:
        with ThreadPoolExecutor(insieme) as gruppo:
            in_corso = {gruppo.submit(esegui, f): f for f in prove}
            for fatta in as_completed(in_corso):
                f, r = in_corso[fatta], fatta.result()
                ok = r.returncode == 0
                print(("OK      " if ok else "FALLITA ") + os.path.basename(f), flush=True)
                if not ok:
                    falliti.append(f)
                    print("\n".join((r.stdout + r.stderr).strip().splitlines()[-6:]), flush=True)
    finally:
        for d in glob.glob(os.path.join(SCR, "t_carico_*")):  # dati veri: non restano nella cartella temporanea
            shutil.rmtree(d, ignore_errors=True)
print(f"\n{len(prove) - len(falliti)} riuscite su {len(prove)} in {(time.time() - inizio) / 60:.1f} minuti ({insieme} insieme)")
if falliti:
    print("Non riuscite: " + ", ".join(sorted(os.path.basename(f) for f in falliti)))
sys.exit(1 if falliti else 0)
