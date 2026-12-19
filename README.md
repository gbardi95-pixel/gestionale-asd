# Gestionale A.S.D. Calcio – Regime Legge 398/91

Applicazione web (Streamlit) per la gestione amministrativa e sportiva di un'associazione sportiva dilettantistica di calcio in regime forfettario Legge 398/91.

## Funzioni

- **Dashboard**: riquadro «Da fare» in cima (spese da pagare, ammende da registrare, certificati medici da sistemare, prossima partita senza convocazione, ciascuno con il collegamento alla pagina giusta); tesserati attivi, quote incassate, ricavi sponsor e IVA 398 ancora da versare; **scadenze fiscali** calcolate dalla prima nota (IVA trimestrale, ritenute e contributi non ancora versati, Certificazione Unica, IRES, Redditi ENC, 770; le fonti sono in `modules/scadenze.py`) e **soglia del regime 398** sui proventi commerciali dell'anno (fatture emesse o incassi, il maggiore); avvisi sui certificati medici di chi gioca con messaggio pronto per WhatsApp o email (il profilo revisore non li vede).
- **Soci, atleti e dirigenza**: anagrafica con tessera e scheda attività, tipo di tessera, maglia abituale, documento d'identità, certificato medico (obbligatorio solo per chi gioca: per gli altri, se è segnato, resta visibile e modificabile), qualifiche su due livelli indipendenti, che si possono cumulare: **in società** la carica nel consiglio direttivo (presidente, vicepresidente, segretario, tesoriere, consigliere), **nello sport** se gioca, il ruolo in campo e il ruolo nello staff; elenco filtrabile per consiglio direttivo, giocatori e staff; importazione da Excel e aggiornamento dall'export CSV dell'ente di tesseramento con anteprima. Le sezioni di tutte le pagine (soci, parametri, distinte, collaboratori, prima nota, preventivo, squadra, utenti) si scelgono con un selettore che ricorda dove sei, anche dopo un salvataggio o se il telefono ricarica la pagina. **Libro soci** per esercizio (data di ammissione, eventuale uscita, quote versate) scaricabile in Excel: ne fanno parte solo i titolari di tessera della società, con qualifica uguale alla carica oppure «Socio». Nella scheda della persona basta il CAP o il comune: l'altro si completa da solo (elenco dei comuni scaricato al bisogno da [comuni-json](https://github.com/matteocontrini/comuni-json), non incluso nel repository perché i CAP non hanno una licenza chiara).
- **Storico degli incarichi**: ogni cambio di carica nel consiglio direttivo resta in archivio con le date di inizio e fine; si aggiungono gli incarichi passati, si correggono le date e si scarica in Excel (Soci → «🏛️ Storico incarichi»). Chi è in carica oggi è elencato a parte, con il Presidente in cima; se risultano due Presidenti in carica il programma lo segnala. Le date non note restano «da completare» (una data di inizio sbagliata si può svuotare). Le eliminazioni di un incarico o di una convocazione chiedono conferma.
- **Parametri della stagione**: costo di ogni tesseramento per la società (atleta, dirigente, dirigente/atleta, scheda attività, affiliazione) e quota chiesta alle persone, per tutte le squadre o per singola squadra; situazione delle quote versate e da versare; solleciti per chi deve ancora pagare (quota e arretrati) con testo personalizzabile, da copiare o aprire in WhatsApp o nella posta; iscrizione e cauzione del campionato per ogni squadra; costo dovuto all'ente con registrazione in prima nota (la cauzione come deposito da recuperare) e restituzione della cauzione. Chi è socio di un'altra società può essere tesserato solo con la scheda attività.
- **Convocazioni e presenze**: **calendario delle partite** importabile da Excel (le partite compaiono già pronte per convocazioni e distinte), convocazione della partita con messaggio pronto per il gruppo WhatsApp (si può convocare solo chi ha un certificato medico valido il giorno della gara: gli altri sono elencati con il segnale 🛑 e il motivo; chi è registrato nello Staff ma gioca, come i dirigenti/atleti, è tra i convocabili; la prossima partita del calendario ancora senza convocati è già proposta; se la data ha già una convocazione, quella nuova non si somma: la sostituisce solo se lo si chiede; una convocazione salvata si modifica da «✏️ Modifica convocazione»: si aggiungono e si tolgono giocatori (aggiungibili solo quelli con certificato valido il giorno della gara) e si cambiano ora, avversario, campo, ritrovo e note; la partita del giorno resta visibile e modificabile fino a fine giornata: il blocco dell'eliminazione, per le partite con la distinta, scatta dal giorno dopo), ruolo in campo compilabile nella scheda «Rosa» anche dall'allenatore, presenze agli allenamenti, **tabellino** della partita (risultato; per ogni giocatore titolare, minuti, reti, assist, ammonizioni, espulsione) e **statistiche per giocatore** (presenze, convocazioni, partite in distinta, reti, assist, cartellini, squalifiche), calcolate sulla stagione sportiva 1/7-30/6 anche se la contabilità segue l'anno solare. **Squadre e limiti** (Impostazioni generali → «⚽ Squadre»): ogni squadra si attiva da sola (all'inizio solo la prima squadra; le altre spariscono dalle scelte ma i dati restano) e ha il proprio massimo di giocatori e di dirigenti, predefiniti 18 e 4, come nel calcio a 11 (0 = nessun limite; vanno adeguati al regolamento della propria lega). Convocazioni e distinte mostrano il conteggio «17 su 18» e avvisano quando si arriva al massimo o lo si supera, ma non bloccano mai il salvataggio. Giocatori squalificati o diffidati sono segnalati nelle convocazioni, nelle distinte e nella rosa; nelle distinte e nella dashboard dell'allenatore sono segnalati anche allenatori e dirigenti. La squalifica è valutata alla data della partita e resta visibile fino alla gara che la sconta, compresa (si contano le partite in calendario); la diffida resta, nella stagione sportiva (1/7-30/6), finché non arriva la squalifica per somma di ammonizioni. Il tabellino si può precompilare dalla pagina pubblica della partita su **Sportbit** (si incolla il link: risultato, reti, ammonizioni ed espulsioni della propria squadra, da controllare prima di applicarli; minuti, titolari e assist restano a mano). La lettura dipende dall'impaginazione di Sportbit: se cambia, il programma lo segnala e va adattato `modules/sportbit.py`.
- **Disciplina** (anche la parte sportiva; l'allenatore vede le proprie squadre): importazione del **comunicato ufficiale in PDF**; il programma legge solo ciò che riguarda la propria società (ammonizioni, diffide, squalifiche, ammende, reti dei marcatori), mostra cosa ha letto e fa abbinare i nomi alle persone prima di registrare. Se un comunicato successivo al 1° gennaio contiene squalifiche per somma di ammonizioni, avvisa di controllare il conteggio (il programma non azzera diffide e ammonizioni a gennaio). Le ammende diventano un debito «da pagare» (conto multe e sanzioni sportive) registrato da amministratore o segreteria e da chiudere dalla pagina Spese. La lettura è scritta per comunicati a sezioni («PRIME AMMONIZIONI», «DIFFIDATI», «SQUALIFICHE», «AMMENDE», classifica marcatori); le righe che l'ente ripete in cima a ogni pagina si indicano in Impostazioni → Associazione («Intestazioni di pagina dei comunicati da ignorare»). Se la lega usa un formato diverso il programma lo segnala con degli avvisi e non registra nulla di dubbio: in quel caso va adattato `modules/disciplina.py` (la prova `tests/t_disciplina.py` mostra il formato atteso).
- **Distinte di gara**: selezione dei giocatori che possono giocare alla data della gara (tessera e certificato valido), staff, archivio delle distinte, giocatori in ordine alfabetico, avvio da una convocazione o da una partita del calendario (squadre, data, ora e campo già compilati; l'elenco «Dal calendario» propone le partite senza distinta degli ultimi 30 giorni e dei prossimi 14 giorni, come ricorda una nota in grigio nella pagina: il ramo `variante/distinte-tutte-le-partite` le mostra invece tutte, anche quelle più lontane); la distinta e la convocazione restano allineate nei due sensi (una distinta fatta per prima crea la partita e la convocazione con gli stessi giocatori, e se la modifichi la convocazione la segue) e stampa su modello Word personalizzabile, scaricabile anche in PDF.
- **Nuovo tesseramento da telefono**: una pagina a colonna unica con persona, certificato medico e quota; l'importo dovuto è proposto dai parametri della stagione, la ricevuta si emette subito e si invia con un messaggio già scritto su WhatsApp o per email (il PDF va allegato a mano).
- **Ricevute istituzionali** (art. 4 DPR 633/72) con **PDF da consegnare** (dati dell'associazione, di chi pratica lo sport e di chi paga, utili per la detrazione delle spese sportive dei ragazzi), **fatture sponsor 398/91** e **incassi dagli sponsor** con registrazione automatica in prima nota. Le ricevute si possono **correggere o eliminare** dal registro (data, importo, tipologia, pagamento, persona): la prima nota e il PDF si aggiornano da soli. Nel rendiconto si apre il **mastrino** di ogni conto di costo o ricavo, con le registrazioni che lo compongono.
- **Spese e fornitori**: registro delle spese per categoria con scrittura automatica in prima nota; ogni spesa si corregge o si elimina dalla stessa pagina, insieme alle sue scritture (totale lordo: l'IVA sugli acquisti è un costo e resta come dato informativo), spese da pagare con scadenza e registrazione del pagamento (si può fare anche dalla prima nota).
- **Importazione delle fatture elettroniche** (XML o firmate .p7m, anche dal cassetto fiscale): le ricevute diventano spese, le emesse fatture sponsor 398/91; fornitori e sponsor nuovi entrano in anagrafica da soli, le fatture già caricate si saltano e il file resta salvato con la fattura.
- **Lavoro sportivo** (D.Lgs. 36/2021): registro dei collaboratori, compensi con stima di contributi INPS (quota del collaboratore e della società) e ritenute IRPEF sul progressivo dell'anno, riepilogo annuale per collaboratore (base per la Certificazione Unica) scaricabile in Excel e rimborsi trasferta. Ogni compenso va in prima nota (costo lordo, quota INPS della società, netto pagato, ritenute da versare) e il versamento F24 chiude il debito. Soglie e aliquote, con le fonti, sono in `modules/lavoro_sportivo.py`: sono una stima da verificare con il proprio consulente.
- **Prima nota in partita doppia** divisa in tre sezioni (movimenti, controlli del mese, fine anno), con i saldi di banca, cassa contanti e PayPal in alto, il giornale in ordine di data leggibile una riga per registrazione e filtrabile per conto, con la spesa collegata a ogni registrazione e la possibilità di segnare come pagata una spesa da pagare, **registrazione manuale guidata** (spesa pagata, incasso, spostamento tra banca, cassa e PayPal; i conti DARE e AVERE restano per i casi particolari) (registrazioni modificabili ed eliminabili, con controllo del bilanciamento), rendiconto economico per esercizio e piano dei conti (i costi verso l'ente sono separati in Tesseramenti, Affiliazione, Iscrizione ai campionati e Multe e sanzioni sportive; pronti anche i conti per assicurazioni, arbitri e tasse gara, rimborsi chilometrici, lavanderia, 5 per mille, contributi pubblici, feste ed eventi e quote di tesseramento); **versamenti F24** per codice tributo (l'IVA del regime 398 chiude tutto il debito IVA e registra la detrazione forfettaria come sopravvenienza attiva); **chiusura dell'esercizio** dopo l'approvazione del rendiconto (solo l'amministratore; l'esercizio resta consultabile ma il database rifiuta registrazioni, modifiche ed eliminazioni nel periodo); **controllo dell'estratto conto** di banca (Excel) e PayPal (CSV) con i movimenti mancanti da una parte o dall'altra e la registrazione delle commissioni con un clic; **rendiconto annuale in PDF** per l'assemblea dei soci (confronto con esercizio precedente e preventivo, disponibilità liquide, situazione patrimoniale, spazio per firme e approvazione).
- **Preventivo e consuntivo** per esercizio: importi previsti per ogni voce di entrata e di uscita, proposti dai parametri della stagione o copiati dal consuntivo dell'esercizio precedente, a confronto con la prima nota; scaricabile in Excel.
- **Esercizio sociale** su anno solare o stagione sportiva (mese di inizio impostabile) e **apertura dell'esercizio**: saldi di banca, PayPal e cassa, debiti, quote dei soci e sponsorizzazioni ancora da incassare; i valori si possono riprendere dai saldi di chiusura dell'esercizio precedente.
- **Registro attività** (Impostazioni): annota accessi e salvataggi con data, pagina e tabelle modificate. Con la password unica non distingue chi ha fatto cosa.
- **«Ricordami su questo dispositivo»** all'accesso: per 30 giorni si rientra senza password, anche ricaricando la pagina, finché non si preme «Esci». Nel browser resta una chiave casuale, nel database solo la sua impronta; smette di valere se cambia la password o se l'utente viene disattivato.
- **Utenti e ruoli (spenti finché non si scrive `ACCESSI_PERSONALI = true` nei Secrets)**: accesso personale con password cifrate (cambio obbligatorio al primo accesso, blocco dopo 5 tentativi errati) e cinque ruoli: amministratore, segreteria/tesoriere, allenatore/dirigente di squadra (solo convocazioni, presenze, rosa e distinte delle proprie squadre, con una dashboard ridotta: visite mediche da sistemare prima della prossima partita, squalificati e a rischio: diffidati dai comunicati o con 2 ammonizioni registrate nella stagione sportiva, perché la 3ª comporta la squalifica secondo il regolamento; statistiche aggregate della squadra), consigliere (sola lettura) e revisore (sola lettura della sola parte contabile e fiscale: scadenze, numeri contabili, prima nota, rendiconto e preventivo; niente elenchi di tesserati, certificati medici o messaggi). A consigliere e revisore l'app non mostra moduli né pulsanti che salvano: consultano giornale, saldi, F24, controllo dell'estratto conto, rendiconto, aperture e preventivo; possono cambiare la propria password. Al consigliere che allena si possono assegnare le squadre: per quelle gestisce convocazioni, presenze, tabellini e distinte come un allenatore, e per il resto resta in sola lettura. Ogni utente si abbina a un socio (facoltativo solo per il revisore): chi non è più socio non entra, salvo l'unico amministratore, che non si può nemmeno disattivare; gli utenti non ancora abbinati continuano a entrare e l'app li segnala. Chi aveva il vecchio profilo di consultazione risulta consigliere: i revisori vanno cambiati dalla pagina «Utenti e registro». Il registro annota accessi e salvataggi con utente, pagina e tabelle modificate. La password generale `APP_PASSWORD` resta l'accesso d'emergenza dell'amministratore.
- **Backup ed esportazioni in Excel**: copia di sicurezza completa (un foglio per ogni tabella) con **ripristino** dalla copia (prima viene salvata la situazione attuale), promemoria nella barra laterale se l'ultima copia scaricata ha 7 giorni o più, ed esportazione leggibile di un esercizio per il commercialista (prima nota, totali per conto, ricevute, sponsor, spese, compensi e rimborsi).

## Installazione

1. Database: crea un database su [Turso](https://turso.tech) (senza Turso l'app usa un file SQLite locale, adatto solo alle prove).
2. Pubblica il repository su [Streamlit Community Cloud](https://streamlit.io/cloud) con `app.py` come file principale.
3. Nei **Secrets** dell'app imposta:

```toml
APP_PASSWORD = "password di accesso all'app"
TURSO_DATABASE_URL = "libsql://nome-database.turso.io"
TURSO_AUTH_TOKEN = "token del database"

# Facoltativi
APP_TITLE = "Gestionale della tua società"
ENTE_TESSERAMENTO = "Nome della federazione o dell'ente di promozione"
NOME_SOCIETA = "Nome della società stampato nelle distinte"
SPORTBIT_URL = "https://sito-della-tua-lega.example/Page/GameDetails.aspx?GameCompleteCode={codice}"  # vedi «Importazioni da Sportbit»
```

Le tabelle vengono create e aggiornate automaticamente all'avvio.

Per provarla sul proprio computer: `pip install -r requirements.txt`, poi `streamlit run app.py` (le credenziali vanno in `.streamlit/secrets.toml` o in variabili d'ambiente, mai nel codice).

### Importazioni da Sportbit (calendario e tabellino)

Due funzioni leggono i dati pubblicati dalla lega su **Sportbit** (sportbit.it), la piattaforma usata da molte leghe amatoriali. Sono pensate per
l'impaginazione e l'indirizzo di Sportbit; **chi usa il programma per un'altra lega o un altro sito deve adattare questi parametri**:

- **Calendario delle partite** (scheda Convocazioni → «Importa il calendario»): si carica il file Excel «Calendario per singola squadra» scaricato dal
  sito (pagina «Calendario PDF-XLS»). Il modello atteso ha un blocco di due righe per partita (giornata, squadra di casa, squadra ospite e data; numero
  gara, campo e ora). Con un altro modello il programma segnala che non trova le partite: la lettura è in `modules/calendario.py`.
- **Tabellino da una partita** (scheda Tabellino → «Importa da Sportbit»): si incolla il link della partita e il programma legge risultato, reti,
  ammonizioni ed espulsioni. Dal link usa **solo il codice** della partita (forma `campionato-partita`, per esempio `2321-180498`: `C=2321` è il
  campionato della lega, `180498` la partita) e apre sempre l'indirizzo configurato, mai quello incollato.
  - L'indirizzo predefinito è `https://www.sportbit.it/Page/GameDetails.aspx?GameCompleteCode={codice}`. Per un altro sito impostare nei Secrets
    `SPORTBIT_URL` con lo stesso schema (deve iniziare con `https://` e contenere `{codice}`).
  - Se Sportbit cambia l'impaginazione della pagina partita, la lettura (`modules/sportbit.py`) segnala l'errore e va adattata; i dati di una lega diversa
    possono richiedere modifiche anche lì.
  - Le pagine sono pubbliche e vengono lette come farebbe un browser; non si salvano i dati delle altre squadre.

### Modello Word della distinta

Il progetto include un modello generico (`modelli/distinta_gara.docx`). Il modello del proprio ente si carica dall'app (Distinte di Gara → Modello Word) e resta salvato nel database, non nel repository. L'elenco dei segnaposto utilizzabili è nella stessa pagina dell'app.

Il PDF si ottiene convertendo il Word con LibreOffice: online lo installa `packages.txt` (`libreoffice-writer`, `fonts-liberation`); sul proprio computer serve LibreOffice installato, altrimenti resta il solo file Word.

## Istruzioni di sviluppo

Regole da seguire per modificare il codice (anche quando il codice viene generato con un assistente IA: allegare questa sezione alla richiesta).

### Pagine e menu

Ogni pagina è una funzione `pagina_...()` in `app.py`; il menu laterale è costruito in fondo al file con `st.navigation`, diviso in sezioni (Associazione, Attività sportiva, Tesoreria, Impostazioni). Per aggiungere una pagina: scrivere la funzione e aggiungerla con `st.Page(...)` nella sezione giusta.

### Database: letture e scritture

Il database Turso è remoto: ogni query costa 0,1–0,5 secondi e Streamlit riesegue tutta la pagina a ogni clic. Per questo:

- **Letture** per mostrare dati: usare sempre `leggi_df(sql, params)`, che tiene il risultato in memoria (fino a 6 ore, svuotata a ogni salvataggio). Con Turso le letture avvengono su una copia locale del database (embedded replica di libsql, nella cartella temporanea del server): l'archivio resta su Turso, le scritture vanno sempre lì e `db_write()` riallinea la copia subito dopo ogni salvataggio (`sincronizza_letture()`); le modifiche fatte fuori dall'app arrivano entro 5 minuti o con «Ricarica dati». Per i file da scaricare usare `excel_da_fogli()`, che non ricrea il file a ogni clic. Non usare `pd.read_sql_query` con una connessione propria.

  ```python
  df = leggi_df("SELECT id, denominazione FROM anagrafiche WHERE tipo = ?", ["SPONSOR"])
  ```

- **Scritture**: sempre dentro `db_write()`. Il blocco salva tutto insieme (o niente in caso di errore) e svuota la memoria delle letture, così la pagina mostra subito i dati aggiornati.

  ```python
  with db_write() as w_conn:
      w_conn.execute("UPDATE tesserati_calcio SET stato = ? WHERE id = ?", ["INATTIVO", tid])
  st.session_state["flash"] = "Salvato."
  st.rerun()
  ```

- **Controlli subito prima di salvare** (numero documento già usato, progressivi, totali dell'anno): leggere dati sempre aggiornati con `get_ro_conn()`, non con `leggi_df`, e chiudere la connessione in un `finally`. Lo stesso vale per i file del backup, che devono contenere i dati del momento. Una nuova tabella finisce da sola nella copia completa; per averla anche nell'esportazione dell'esercizio va aggiunta una query in `FOGLI_ESERCIZIO` (`modules/backup.py`).
- Query sempre con parametri `?`, mai valori inseriti nel testo SQL.

### Modifiche alla struttura del database

- Le tabelle si creano in `init_db()` (`modules/db.py`) con `CREATE TABLE IF NOT EXISTS`; le colonne nuove con `ALTER TABLE ... ADD COLUMN` dentro `try/except` (se la colonna esiste già l'errore viene ignorato).
- A ogni modifica della struttura incrementare `VERSIONE_SCHEMA_DB` in `app.py`: Streamlit Cloud aggiorna il codice senza riavviare il server e senza questo numero le migrazioni non vengono eseguite. La versione viene registrata nella tabella `impostazioni` (`versione_schema`): ai riavvii successivi, se coincide, `init_db()` non viene rieseguito e l'avvio è immediato.
- Se cambiano i file in `modules/`, `app.py` li ricarica da sé alla prima apertura dopo la pubblicazione (`_ricarica_moduli_cambiati`): non serve riavviare l'app. Il riavvio resta utile se cambiano `requirements.txt` o `packages.txt` e l'app non si aggiorna da sola.

### Contenuti del repository

- Il codice è generico: nessun nome di società, ente, lega o persona nel codice, nei testi o nei valori predefiniti. I nomi specifici vanno nei Secrets (`APP_TITLE`, `ENTE_TESSERAMENTO`, `NOME_SOCIETA`) o nel database (es. modello Word della distinta).
- Mai nel repository: credenziali (`.env`, `.streamlit/secrets.toml`), file con dati personali (Excel, CSV, documenti Word con dati), database locali. Il `.gitignore` li esclude già.

### Prima di pubblicare una modifica

- Provare la modifica in locale con il database SQLite di prova (senza credenziali Turso).
- Controllare che ogni pagina toccata si apra senza errori e che i salvataggi compaiano subito dopo il clic.
- Lanciare le prove automatiche con `python tests/lancia_tutti.py`: usano un database locale vuoto e non toccano mai Turso. Alcune prove leggono in sola lettura i dati reali tramite `.env`; poi si scollegano.

### Cartelle

- `modules/`: la logica (database, documenti, calcoli); `app.py`: le schermate.
- `tests/`: le prove automatiche.
- Il piano dei conti predefinito sta in `modules/db.py` e si aggiorna da solo all'avvio: i conti mancanti vengono aggiunti, quelli esistenti non si toccano.
- Chi aggiorna da una versione con il campo unico «Ruolo» converte i dati con `python converti_qualifiche.py --database-reale` (solo anteprima; con `--applica` salva prima la copia di sicurezza e poi scrive). Il vecchio campo resta nel database come riserva.
- `modelli/`: modelli di documento generici.

## Licenza

Distribuito con licenza MIT: vedi il file [LICENSE](LICENSE).
