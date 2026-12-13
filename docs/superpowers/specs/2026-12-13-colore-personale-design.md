# Colore personale dell'interfaccia: disegno

## Scopo
Ogni utente sceglie il proprio colore, che lo segue su computer e telefono.

## Cosa vede l'utente
In «Il mio account», un riquadro «Il tuo colore» con la scelta e il pulsante «Salva»:
Come l'associazione (predefinito), Blu, Verde, Bordeaux, Viola, Arancio scuro, Grigio.
Sono colori scuri, leggibili con il testo bianco sopra.

Con un colore scelto si colorano:
- icone e titoli delle sezioni del menu e icone dei titoli di pagina (vince sull'impostazione generale «Aspetto», anche «Tutto grigio»);
- pulsanti di conferma (compreso «Condividi ricevuta») e linguette aperte;
- sfondo tenue del menu laterale;
- una riga colorata in cima alla pagina, visibile anche sul telefono.

Con «Come l'associazione» non cambia nulla rispetto a oggi.

Restano blu: caselle, interruttori, bordo del campo in uso, tabelle. La pagina di accesso non cambia.
Chi entra con la password generale non ha la scelta.

## Fuori dal disegno
Tema completo per utente, tema scuro, colori liberi scelti a mano, scelta del colore di un altro utente.

## Vincoli
- Nessuna lettura in più dal database: il colore si aggiunge alla lettura di `utenti` già fatta a ogni clic.
- Colonna nuova `utenti.colore` (vuota = associazione): `VERSIONE_SCHEMA_DB` 26 → 27, aggiunta automatica senza toccare i dati.
- Un valore sconosciuto vale come «Come l'associazione».
- I ritocchi grafici dipendono da come Streamlit disegna la pagina: un aggiornamento può toglierne qualcuno, senza bloccare l'app.
- La correzione di velocità in `main` tocca le stesse righe di `app.py`: va unita prima dell'unione di questo lavoro.

## Strade considerate
- **A. Ritocchi sulle parti principali (scelta).** Differenza ben visibile, anche sul telefono; qualche parte resta blu.
- **B. Solo icone e titoli del menu.** Più solida, ma si nota poco, soprattutto sul telefono.
- **C. Tema completo.** Streamlit non lo permette per utente; servirebbero copie separate dell'app. Scartata.

## Lasciato a chi implementa
Tonalità esatte, selettori grafici, come è diviso il codice.

## Prove
Test sulla scelta e sul salvataggio; prova nel browser con dati inventati, largo e a misura di telefono.
