from base_test import prepara, nuovo, db
import datetime
f = prepara("t_prom_bk")
def avvisi(at):
    return [w.value for w in at.sidebar.warning if "copia di sicurezza" in w.value], [t.value for t in at.toast]
at = nuovo(f, "pagina_dashboard")
barra, toast = avvisi(at)
assert barra and "Nessuna copia" in barra[0] and toast, (barra, toast)
at.run(); barra, toast = avvisi(at)
assert barra and not toast, ("il toast compare una sola volta", barra, toast)
c = db()
c.execute("INSERT INTO impostazioni (chiave, valore) VALUES ('ultimo_backup', ?) ON CONFLICT(chiave) DO UPDATE SET valore = excluded.valore",
          [(datetime.date.today() - datetime.timedelta(days=10)).isoformat()]); c.commit()
barra, toast = avvisi(nuovo(f, "pagina_dashboard"))
assert barra and "10 giorni" in barra[0] and toast, (barra, toast)
c.execute("UPDATE impostazioni SET valore = ? WHERE chiave = 'ultimo_backup'", [(datetime.date.today() - datetime.timedelta(days=6)).isoformat()]); c.commit()
assert avvisi(nuovo(f, "pagina_dashboard")) == ([], [])
nuovo(f, "registra_backup")
assert c.execute("SELECT valore FROM impostazioni WHERE chiave = 'ultimo_backup'").fetchone()[0] == datetime.date.today().isoformat()
at = nuovo(f, "pagina_backup")
assert any(datetime.date.today().strftime("%d/%m/%Y") in x.value for x in at.caption if "Ultima copia" in x.value)
assert avvisi(at) == ([], [])
print("TUTTO OK")
