# Utenti: consigliere che allena e abbinamento ai soci

## Scopo
Un solo accesso per chi è consigliere e allena; ogni utente (tranne il Revisore) è un socio, e chi non lo è più non entra.

## Regole
- **Consigliere con squadre**: modifica convocazioni, presenze, tabellini e distinte delle sue squadre, con i limiti dell'allenatore
  (compreso il caricamento del comunicato). Dashboard completa; prima nota, preventivo e previsionale di stagione in sola lettura.
  Senza squadre resta com'è.
- **Socio**: tessera di questa società (non solo scheda attività), stato non inattivo, non uscito. In prestito resta socio.
- **Nuovi utenti**: scelti dall'elenco dei soci; facoltativo solo per il Revisore.
- **Non più socio**: non entra (accesso, sessione aperta, «Ricordami»). Tornando socio rientra da solo: si calcola al momento, non si scrive nulla.
- **Utenti esistenti non abbinati**: continuano a entrare; l'app li segnala.
- **Unico amministratore**: mai bloccato, né a mano (disattivazione o cambio ruolo) né in automatico.
- La password generale d'emergenza resta com'è.

## Dati
Colonna `utenti.anagrafica_id` (vuota = non abbinato). Schema 26, aggiunta automatica; copia di sicurezza prima della pubblicazione.

## Alternative considerate
- Due utenti per la stessa persona: nessuna modifica, ma due password. Scartata.
- Più ruoli liberi per utente: più complessa, non serve. Scartata.
- Scelta: squadre assegnabili al Consigliere.

## Fuori portata
Modifica del previsionale da parte dei consiglieri; blocco automatico degli utenti non abbinati.
