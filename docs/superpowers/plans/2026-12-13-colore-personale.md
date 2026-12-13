# Colore personale: piano

> Esecuzione: in questa sessione (superpowers:executing-plans), senza subagenti.

**Goal:** ogni utente sceglie in «Il mio account» il colore delle parti principali dell'interfaccia.
**Spec:** `docs/superpowers/specs/2026-12-13-colore-personale-design.md`
**Tech:** Streamlit 1.61 (tema unico in `config.toml`; il colore personale è CSS aggiunto).

## Vincoli
- Nessuna lettura in più: `colore` si aggiunge al `SELECT ... FROM utenti` di `_verifica_accesso`.
- `VERSIONE_SCHEMA_DB` 26 → 27; colonna `utenti.colore TEXT`, vuota = associazione.
- Valore sconosciuto o vuoto = nessun CSS.
- Il salvataggio vale anche per i profili di sola consultazione.

## Review Focus
- Utente di sola consultazione che salva il colore.
- Dopo «Salva» il colore cambia subito (letture in memoria svuotate).
- Ritorno a «Come l'associazione»: torna l'aspetto di prima.
- Password generale: nessuna scelta, nessun errore.
- Scelta che vince su «Tutto grigio» e su «Icone e titoli rossi».

### Task 1: colori e schema
**Files:** `modules/colori.py` (nuovo), `modules/db.py`, `app.py`, `tests/t_colore.py`
**Produces:** `colori.COLORI: dict[str, tuple[str, str]]` (chiave → nome, esadecimale): blu, verde, bordeaux, viola, arancio, grigio;
`colori.PREDEFINITO = "#1F5A96"`; `colori.tinta(chiave: str | None) -> str`; `colori.css_personale(chiave: str | None) -> str`.
- [ ] Test che fallisce: CSS vuoto per `None`, `""`, `"boh"`; per `"verde"` contiene la tinta e i selettori di menu, pulsanti, pillole, barra laterale, testata; tutte le tinte hanno contrasto ≥ 4,5 col bianco; la colonna esiste dopo l'avvio.
- [ ] Implementazione, test verde, commit.

### Task 2: app e pagina account
**Files:** `app.py`, `modules/pagine/account.py`, `modules/pagine/comune.py` (`pulsante_condividi`), `tests/t_colore.py`
- `app.py`: `colore` nel SELECT e in `utente.update`; `st.html` del CSS personale dopo quello di «Aspetto».
- `account.py`: `st.radio("Il tuo colore", ..., key="colore_scelta")` e pulsante «💾 Salva il colore»; `scrivi_accesso` + `sincronizza_letture()` + `st.cache_data.clear()` + `st.rerun()`.
- [ ] Test che fallisce (pagina account): utente `CONSULTAZIONE` salva «Verde» → database `verde` e CSS verde nella pagina; torna ad «associazione» → `NULL`, niente CSS; password generale → nessun radio.
- [ ] Implementazione, test verde, `python tests/lancia_tutti.py`, commit.

### Task 3: prova a occhio
- [ ] App su dati inventati, schermo largo e telefono; controllare i selettori grafici e correggerli se non colpiscono.
