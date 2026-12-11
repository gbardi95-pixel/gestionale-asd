# Previsionale di stagione, cassa dell'esercizio e infrannuali

## Scopo
Tra giugno e luglio si prepara il previsionale della stagione, per capire quanti soldi servono dagli sponsor. Il bilancio di esercizio resta sull'anno solare.

- **Stagione**: per competenza. Il mese di inizio si sceglie nei Parametri (predefinito luglio; es. settembre se si segue l'ente).
- **Esercizio**: per cassa. Il mese di inizio lo sceglie l'amministratore (c'è già): anno solare o stagione, secondo lo statuto. Dove sotto si legge «31/12» si intende la fine dell'esercizio; se esercizio e stagione coincidono non c'è nulla da dividere.
- Durante l'anno servono situazioni infrannuali per vedere l'avanzamento, compresi crediti e debiti legati al campionato.

## Inizio della stagione e competenza
- Una sola impostazione «mese di inizio della stagione», usata ovunque il gestionale parla di stagione (quote, previsionale, disciplina). Il previsionale si può preparare prima che la stagione cominci.
- Ogni ricevuta di quota e ogni movimento di costo o ricavo ha una **stagione di competenza**: proposta dalla data, modificabile. Serve per chi paga ad agosto una stagione che inizia a settembre.
- I dati già registrati nei due mesi prima dell'inizio stagione si mostrano in un elenco, da assegnare con conferma: niente assegnazioni automatiche.

## Alternative considerate
- **A. Totale di stagione, diviso tra «entro il 31/12» e «dopo».** Poche caselle, la cassa dell'anno si compone da sola. **Scelta.**
- **B. Mese per mese.** Più precisa, ma dodici caselle per voce.
- **C. Due preventivi separati.** La più semplice da fare, ma doppio inserimento e numeri che non combaciano.

## Parte 1 — Quote per stagione (per prima, entro il 31/12)
Oggi le quote seguono l'esercizio: dal 1° gennaio si ripartirebbe da zero a metà campionato.

- Parametri e quote passano alla stagione (etichetta «2026/27»). I parametri salvati con l'anno «2026» diventano «2026/27» con un aggiornamento automatico che non sovrascrive nulla.
- Versato = ricevute con quella stagione di competenza, escluse erogazioni liberali e incassi di arretrati.
- Vale in tutti i punti che calcolano la quota: Parametri, Ricevute, Tesseramento, cruscotto, divisione automatica quota/erogazione, solleciti, proposta del preventivo.
- La registrazione contabile non cambia: la quota è un ricavo dell'anno in cui si incassa.
- **Cambio di stagione (1/7):** un pulsante «Chiudi le quote della stagione» salva chi deve ancora e quanto. Quegli arretrati restano visibili finché non sono incassati. La ricevuta di arretrato si segna come oggi con «quota degli esercizi precedenti» (testo aggiornato in «precedenti»), e non conta nella quota nuova.
- Limite: la quota è calcolata sui tesserati di oggi: chiudere le quote prima di disattivare chi lascia.

## Parte 2 — Previsionale di stagione
- Nella pagina «Preventivo e consuntivo» si sceglie la vista **Stagione** o **Esercizio**.
- Stagione: per ogni voce di entrata e uscita, **totale** e **di cui entro il 31/12**. Il «dopo» è la differenza.
- Proposte di partenza: dai parametri della stagione (quote e costi di tesseramento, come oggi) oppure dal realizzato della stagione precedente. Con il realizzato, «entro il 31/12» è quanto registrato fino a quella data; con i parametri è il totale, da correggere.
- In evidenza: **soldi da trovare con gli sponsor** = uscite previste − entrate previste diverse dalle sponsorizzazioni (conto 50.02.001), accanto alle sponsorizzazioni già previste e già registrate. La cassa già disponibile a inizio stagione non è contata.
- Esercizio: pulsante «Riprendi dalle stagioni»: preventivo dell'anno N = «dopo» della stagione N-1/N + «entro» della stagione N/N+1. Se una delle due manca, avviso che la cifra è parziale. Si salva come oggi, e resta modificabile.
- Il preventivo 2026 già salvato non viene toccato.

## Parte 3 — Infrannuale
Si sceglie una data e la vista (stagione o esercizio):

| Voce | Previsto | Realizzato alla data | Da qui alla fine | Differenza dal previsto |
|---|---|---|---|---|

- «Da qui alla fine» = previsto meno realizzato, mai sotto zero.
- Stagione: realizzato = costi e ricavi con quella stagione di competenza, registrati fino alla data. Gli arretrati incassati o pagati non entrano, perché chiudono crediti e debiti.
- Esercizio: realizzato = prima nota dal 1/1 alla data.
- Sotto, un riquadro «Crediti e debiti aperti alla data»: quote da incassare (solo alla data di oggi), arretrati, sponsor da incassare, debiti dai saldi della prima nota.
- **Posizione con l'ente** (uso interno, attivabile nei Parametri, spenta di base; le voci della stagione precedente si indicano a parte): dovuto della stagione (tessere e schede per i tesserati × costo, iscrizione, cauzione, affiliazione, ammende, eventuali arretrati inseriti a mano) meno pagato = ancora da versare, voce per voce, da confrontare con l'estratto che manda l'ente.
- Scaricabile in Excel.

## Fuori da questo lavoro
Previsione mese per mese, calendario delle rate verso l'ente (c'è lo scadenzario), modifiche alla scrittura di apertura, bilancio per competenza a fine anno.

## Vincoli e prove
- Nuove tabelle: previsionale di stagione (stagione, conto, totale, entro dicembre), stagione di competenza su ricevute e movimenti, e arretrati di stagione (stagione, persona, importo). Entrano nel backup e nel ripristino.
- Profili in sola lettura: vedono, non salvano.
- Prove scritte prima del codice, con dati generici.
- Nessuna scrittura sul database vero senza approvazione e copia in `backup/`. L'aggiornamento dello schema parte alla pubblicazione: prima si fa la copia.
