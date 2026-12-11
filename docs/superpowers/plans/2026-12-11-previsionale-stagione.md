# Previsionale di stagione e infrannuali Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (esecuzione diretta, senza subagent). Steps use checkbox syntax.

**Goal:** quote e previsionale per stagione, cassa dell'esercizio ricavata dalle stagioni, infrannuali.

**Architecture:** funzioni pure in `modules/stagione.py` e `modules/infrannuale.py`; accesso ai dati in `modules/pagine/comune.py`; interfaccia nelle pagine esistenti. La competenza è una colonna facoltativa: vuota = dalla data.

**Tech Stack:** Python 3.11+, Streamlit, SQLite/Turso (libsql), pandas.

**Spec:** `docs/superpowers/specs/2026-12-11-previsionale-stagione-design.md`

## Global Constraints
- Repository pubblico: nessun nome di società, persone o luoghi in codice, prove, commit.
- Nessuna scrittura sul database vero. Prove solo su SQLite locale (`tests/base_test.py`).
- Schema: `VERSIONE_SCHEMA_DB` 24 → 25; migrazioni ripetibili, non sovrascrivono.
- Profili in sola lettura vedono, non salvano (`puo_salvare()`).
- Mese di inizio stagione: impostazione `mese_inizio_stagione`, predefinito 7.
- Date gg/mm/aaaa; testi in italiano.
- Nessun push, nessuna unione in main.

## Review Focus
- Inizio stagione a gennaio: etichetta «2026», parametri non duplicati.
- Aggiornamento dello schema lanciato due volte: nessuna riga raddoppiata o sovrascritta.
- «Chiudi le quote» premuto due volte, o dopo un incasso di arretrato: l'arretrato non raddoppia né ricompare.
- «Entro» maggiore del totale nel previsionale: rifiutato.
- Esercizio coincidente con la stagione: nessuna colonna «entro», cassa = totale.

---

### Task 1: Calcoli sulle stagioni
**Files:** Create `modules/stagione.py`, `tests/t_stagione.py`.
**Produces:**
- `periodo(data: date, mese: int) -> tuple[date, date, str]` (usa `esercizio.periodo_esercizio`)
- `periodo_da_etichetta(etichetta: str, mese: int) -> tuple[date, date, str]`
- `precedente(etichetta, mese) -> str`, `successiva(etichetta, mese) -> str`
- `di(data: str | date, competenza: str | None, mese: int) -> str`
- `fine_primo_esercizio(etichetta, mese_stagione, mese_esercizio) -> date | None` (None se l'esercizio coincide con la stagione)

- [ ] Prove: `periodo(date(2026,8,31),9)[2]=="2025/26"`; `periodo(date(2026,9,1),9)[2]=="2026/27"`; `di("2026-08-21","2026/27",9)=="2026/27"`; `di("2026-08-21",None,9)=="2025/26"`; `periodo(date(2026,5,1),1)[2]=="2026"`; `successiva("2026/27",9)=="2027/28"`; `fine_primo_esercizio("2026/27",9,1)==date(2026,12,31)`; con (9,9) → None.
- [ ] Vederle fallire, scrivere il modulo, vederle passare, commit.

### Task 2: Schema 25 e impostazione di inizio stagione
**Files:** Modify `modules/db.py`, `app.py:66`, `modules/pagine/comune.py`, `modules/pagine/parametri.py`, `modules/utenti.py` (nomi tabelle); Test `tests/t_stagione_schema.py`.
**Produces:**
- Colonne `stagione_competenza TEXT` su `ricevute_istituzionali` e `movimenti_prima_nota`.
- Tabelle `arretrati_stagione(stagione TEXT, anagrafica_id INTEGER REFERENCES anagrafiche(id) ON DELETE CASCADE, importo REAL, data_chiusura TEXT, PK(stagione, anagrafica_id))` e `preventivi_stagione(stagione TEXT, codice_conto TEXT, totale REAL, entro REAL, PK(stagione, codice_conto))`.
- `comune.mese_inizio_stagione() -> int`; `comune.stagione_sportiva(data=None)` usa l'impostazione.
- `db.copia_parametri_per_stagione(cursor)`: righe di `parametri_stagione` con etichetta di 4 cifre «AAAA» copiate in «AAAA/AA» (`ON CONFLICT DO NOTHING`), solo se il mese di stagione non è 1.
- [ ] Prove: colonne e tabelle presenti; parametri «2026» → anche «2026/27»; seconda esecuzione senza cambiamenti; valore già presente in «2026/27» non sovrascritto; backup e ripristino riportano le due tabelle nuove.
- [ ] Rosso, codice, verde, commit.

### Task 3: Quote per stagione
**Files:** Modify `comune.py` (`dati_quote`, `dividi_incasso`), `parametri.py`, `ricevute.py`, `tesseramento.py`, `dashboard.py`, `preventivo.py`; Test `tests/t_quote_stagione.py`.
**Produces:** `comune.dati_quote(etichetta: str)`: versato = ricevute non pregresse e non erogazioni la cui stagione (`stagione.di`) è `etichetta`.
- Parametri stagione: selettore delle stagioni (non più degli esercizi).
- Ricevute e Tesseramento: campo «Stagione di competenza», proposta dalla data, salvata su ricevuta e movimento.
- [ ] Prove: ricevuta di dicembre 2026 conta ancora a gennaio 2027; ricevuta del 21/08 con competenza «2026/27» conta nel 2026/27 e non nel 2025/26; pagine Parametri, Ricevute, Tesseramento, cruscotto si aprono senza errori; il parametro salvato dalla pagina ha etichetta «2026/27».
- [ ] Rosso, codice, verde, commit.

### Task 4: Chiusura delle quote e arretrati
**Files:** Modify `comune.py` (`crediti_residui`), `parametri.py`, `ricevute.py` (testo «precedenti»); Test `tests/t_arretrati.py`.
**Produces:** `comune.chiudi_quote_stagione(w_conn, etichetta, righe: list[tuple[int, float]], data: date) -> int`; `crediti_residui` SOCIO include in `addebitato` gli arretrati chiusi nell'esercizio; se l'esercizio non ha ancora la scrittura di apertura, riporta il residuo del precedente.
- [ ] Prove: chiusura con 30 € da versare → arretrato 30; ripetuta → una riga sola; incasso pregresso 30 → residuo 0; nell'esercizio successivo senza apertura il residuo 30 non sparisce; incasso pregresso non conta nella quota nuova.
- [ ] Rosso, codice, verde, commit. **Parte 1 completa.**

### Task 5: Previsionale di stagione
**Files:** Modify `modules/preventivo.py`, `modules/pagine/preventivo.py`, `comune.py`; Test `tests/t_previsionale.py`.
**Produces:**
- `comune.movimenti_stagione(etichetta: str, fino_a: date | None = None)` → colonne `codice, tipo, dare, avere` (movimenti la cui stagione è `etichetta`, senza aperture).
- `preventivo.da_trovare_sponsor(previsto: dict, tipi: dict) -> float`: uscite − entrate diverse dal conto 50.02.001.
- `preventivo.cassa_esercizio(precedente: dict | None, corrente: dict | None) -> dict`: valori `{conto: (totale, entro)}`; risultato = (totale − entro) della precedente + entro della corrente.
- `preventivo.errori_previsionale(valori: dict) -> list[str]`: conti con entro > totale.
- Pagina: vista «Stagione» / «Esercizio»; Stagione: totale ed «entro il gg/mm» (assente se coincide), proposte da parametri o stagione precedente, «soldi da trovare con gli sponsor» con sponsorizzazioni previste e registrate; Esercizio: pulsante «Riprendi dalle stagioni» con avviso se una manca; scheda per correggere la stagione di competenza di movimenti e ricevute, con in testa quelli dei due mesi prima dell'inizio stagione.
- [ ] Prove: `cassa_esercizio({"a":(300,100)}, {"a":(500,200)}) == {"a":400}`; sponsor = uscite 1000 − quote 400 = 600; entro 600 su totale 500 → errore e niente salvato; salvataggio e rilettura dalla pagina; preventivo di esercizio esistente invariato; sola lettura senza pulsanti di salvataggio.
- [ ] Rosso, codice, verde, commit. **Parte 2 completa.**

### Task 6: Infrannuale
**Files:** Create `modules/infrannuale.py`; Modify `modules/pagine/preventivo.py`; Test `tests/t_infrannuale.py`.
**Produces:**
- `infrannuale.tabella(df_conti, previsto: dict, realizzato: dict) -> DataFrame` colonne `Tipo, Conto, Voce, Previsto (€), Realizzato (€), Da qui alla fine (€), Differenza (€)`.
- Scheda «Infrannuale»: data a scelta (predefinita oggi), vista stagione o esercizio, riquadro crediti e debiti, download Excel.
- [ ] Prove: previsto 100 / realizzato 130 → da qui 0, differenza 30; arretrato incassato fuori dal realizzato di stagione; movimento dopo la data escluso; pagina aperta senza errori nelle due viste.
- [ ] Rosso, codice, verde, commit.

### Task 7: Posizione con l'ente
**Files:** Modify `modules/infrannuale.py`, `preventivo.py`, `parametri.py`; Test `tests/t_posizione_ente.py`.
**Produces:** impostazione `posizione_ente_attiva` («1»/«0», spenta di base); le voci dell'estratto dell'ente per stagione (voce, importo con segno per gli acconti, stagione precedente sì/no) salvate in `impostazioni` come JSON (`posizione_ente_<stagione>`); `infrannuale.posizione_ente(voci: list[dict], calcolo: float) -> dict` con `residuo` (somma delle voci dell'ente), `stagione`, `precedenti`, `differenza_dal_calcolo`.
- [ ] Prove: spenta → non compare; voci 850, 20 (precedente), acconto -300 → residuo 570, stagione 550, precedenti 20; il residuo non cambia se cambia il nostro calcolo.
- [ ] Rosso, codice, verde, commit. **Parte 3 completa.**

### Task 8: Verifica finale
- [ ] `env -u TURSO_DATABASE_URL -u TURSO_AUTH_TOKEN PYTHONIOENCODING=utf-8 python tests/lancia_tutti.py`
- [ ] Resoconto: cosa non è provato (online, telefono, dati veri); prima della pubblicazione serve la copia di sicurezza perché lo schema si aggiorna.
