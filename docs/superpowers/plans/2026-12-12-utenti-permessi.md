# Utenti e permessi: piano

**Spec:** ../specs/2026-12-12-utenti-permessi-design.md
**Vincoli:** repository pubblico (solo nomi inventati); nessuna scrittura sul database vero; prove prima del codice; niente unione né push.

## 1. Regole (`modules/utenti.py`, `tests/t_permessi.py`)
- `pagina_permessa(ruolo, url, squadre=())`, `puo_scrivere(ruolo, squadre=(), area_sportiva=False)`, `limita_squadre(ruolo, squadre=(), area_sportiva=False)`
- `soci(conn, oggi=None) -> list[(anagrafica_id, denominazione, codice_fiscale)]`
- `sospeso(conn, utente_id, oggi=None) -> bool` (abbinato, non revisore, non socio, non unico amministratore)
- `unico_amministratore(conn, utente_id, oggi=None) -> bool`
- `verifica_accesso`: se sospeso, rifiuta solo dopo password corretta.

## 2. Pagine (`app.py`, `modules/pagine/comune.py`, `squadra.py`, `distinte.py`, `account.py`, `modules/db.py`)
- `comune.area_sportiva()` chiamata da `pagina_squadra` e `pagina_distinte`; `comune.solo_proprie_squadre()`; `db_write`/`puo_salvare` la usano.
- Menu e avviso di sola lettura secondo le squadre; sessione aperta e «Ricordami» controllano `sospeso`.
- Schema 26: `utenti.anagrafica_id INTEGER`.

## 3. Pagina Utenti (`modules/pagine/utenti.py`)
- Campo «Socio» in creazione e modifica; squadre anche per il Consigliere; colonna «Socio»; avviso dei non abbinati.
- Ultimo amministratore non disattivabile né declassabile.

## Casi da controllare
Due amministratori entrambi non più soci (nessuno resta chiuso fuori); socio con due righe di tesseramento; anagrafica cancellata
(utente sospeso); consigliere con squadre su prima nota (resta in sola lettura); revisore con squadre salvate (ignorate).
