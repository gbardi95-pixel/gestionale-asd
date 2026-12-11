"""Pagina «Dashboard e scadenze»."""
from modules.pagine import comune
from modules.pagine.comune import tabella
import datetime
import pandas as pd
import streamlit as st
from modules import f24, qualifiche, quote, scadenze, solleciti, utenti
from modules.pagine.comune import (utente_corrente, pagine_menu, CATEGORIE_LISTA, nome_squadra, db_write, leggi_df, valore_pulito,
    leggi_impostazione, salva_impostazioni, SQL_NON_EROGAZIONE, esercizio_corrente, stagione_sportiva, saldi_conti_prima_del,
    parametri_esercizio, dati_quote, puo_salvare, situazione_disciplinare)

def conta(n, uno, tanti):
    """«1 spesa», «3 spese»."""
    return f"{n} {uno if n == 1 else tanti}"

def proventi_commerciali_soglia_398(anno):
    """Proventi commerciali dell'anno per la soglia del regime 398, senza IVA, con criterio prudente: per ogni sponsor conta
    il maggiore tra le fatture emesse nell'anno (si presumono incassate all'emissione) e gli incassi dell'anno (che possono
    riguardare fatture degli anni prima); in più i ricavi commerciali registrati direttamente con banca, cassa o PayPal."""
    sponsor = leggi_df(
        """
        SELECT COALESCE(SUM(MAX(fatturato, incassato)), 0.0) AS tot FROM (
            SELECT s.sponsor_id,
                   (SELECT COALESCE(SUM(f.imponibile), 0) FROM fatture_sponsor_398 f
                    WHERE f.sponsor_id = s.sponsor_id AND strftime('%Y', f.data_fattura) = ?) AS fatturato,
                   (SELECT COALESCE(SUM(i.importo), 0) FROM incassi_sponsor i
                    WHERE i.sponsor_id = s.sponsor_id AND strftime('%Y', i.data_incasso) = ?) * COALESCE(
                       (SELECT SUM(f.imponibile) / SUM(f.totale_fattura) FROM fatture_sponsor_398 f WHERE f.sponsor_id = s.sponsor_id),
                       100.0 / 122) AS incassato
            FROM (SELECT sponsor_id FROM fatture_sponsor_398 UNION SELECT sponsor_id FROM incassi_sponsor) s)
        """, [str(anno), str(anno)])["tot"].iloc[0]
    diretti = leggi_df(
        """
        SELECT COALESCE(SUM(r.avere - r.dare), 0.0) AS tot
        FROM righe_prima_nota r
        JOIN movimenti_prima_nota m ON m.id = r.movimento_id
        JOIN piano_dei_conti p ON p.id = r.sottoconto_id
        WHERE p.codice LIKE '50.02.%' AND strftime('%Y', m.data_registrazione) = ?
          AND EXISTS (SELECT 1 FROM righe_prima_nota c JOIN piano_dei_conti pc ON pc.id = c.sottoconto_id
                      WHERE c.movimento_id = m.id AND pc.codice LIKE '10.01.%')
        """, [str(anno)])["tot"].iloc[0]
    return round(float(sponsor) + float(diretti), 2)


# ---------------------------------------------------------
# 1. DASHBOARD & ALERT SCADENZE
# ---------------------------------------------------------
def dashboard_allenatore():
    """Dashboard ridotta dell'allenatore: certificati prima della prossima partita, situazione disciplinare, statistiche aggregate della squadra."""
    st.subheader(":material/dashboard: La tua squadra")
    proprie = [c for c in CATEGORIE_LISTA if c in utente_corrente()["squadre"] and c != "STAFF"]
    if not proprie:
        st.info("Non hai ancora squadre assegnate: chiedi all'amministratore di indicarle nella pagina «Utenti e registro».")
        return
    cat = st.selectbox("Squadra", proprie, format_func=nome_squadra, key="dash_all_squadra") if len(proprie) > 1 else proprie[0]
    oggi = datetime.date.today().isoformat()
    gioc = leggi_df(
        "SELECT a.id, a.denominazione AS nome, c.data_scadenza AS scad, c.stato_idoneita AS idoneita FROM tesserati_calcio t "
        "JOIN anagrafiche a ON a.id = t.anagrafica_id "
        "LEFT JOIN certificati_medici c ON c.id = (SELECT id FROM certificati_medici WHERE anagrafica_id = a.id ORDER BY data_scadenza DESC, id DESC LIMIT 1) "
        "WHERE t.stato = 'ATTIVO' AND t.gioca = 1 AND t.categoria IN (?, 'STAFF') ORDER BY a.denominazione", [cat])
    nomi = {int(r.id): r.nome for r in gioc.itertuples()}
    prossima = leggi_df("SELECT data, ora, avversario, squadra_casa, squadra_ospite FROM eventi_squadra WHERE tipo = 'PARTITA' AND categoria = ? AND data >= ? "
                        "ORDER BY data, id LIMIT 1", [cat, oggi])
    if prossima.empty:
        limite = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
        st.caption("Nessuna partita in calendario: controllo i certificati che scadono entro 30 giorni.")
    else:
        p = prossima.iloc[0]
        limite = str(p["data"])
        contro = f"{p['squadra_casa']} - {p['squadra_ospite']}" if valore_pulito(p["squadra_casa"]) else (f"contro {p['avversario']}" if valore_pulito(p["avversario"]) else "")
        st.markdown(f"**Prossima partita:** {pd.to_datetime(limite).strftime('%d/%m/%Y')}" + (f" ore {p['ora']}" if valore_pulito(p["ora"]) else "") + (f" · {contro}" if contro else ""))

    st.markdown("**🩺 Visite mediche da sistemare prima della partita**")
    righe_cert = []
    for r in gioc.itertuples():
        if pd.isna(r.scad):
            righe_cert.append((r.nome, "⛔ mancante", None))
        elif str(r.scad) < oggi:
            righe_cert.append((r.nome, "⛔ scaduto", pd.to_datetime(r.scad).date()))
        elif r.idoneita in ("NON_IDONEO", "IN_ATTESA"):
            righe_cert.append((r.nome, f"⛔ {r.idoneita.replace('_', ' ').lower()}", pd.to_datetime(r.scad).date()))
        elif str(r.scad) < limite:
            righe_cert.append((r.nome, "⚠️ scade prima della partita", pd.to_datetime(r.scad).date()))
    if righe_cert:
        tabella(pd.DataFrame(righe_cert, columns=["Giocatore", "Situazione", "Scadenza"]), width="stretch", hide_index=True)
    else:
        st.success("Tutti i certificati sono validi fino alla prossima partita.")

    ini, fin, etich = stagione_sportiva()
    tab = leggi_df("SELECT t.evento_id, t.reti, t.assist, t.ammonizioni, t.espulso, t.anagrafica_id FROM tabellino_giocatori t JOIN eventi_squadra e ON e.id = t.evento_id "
                   "WHERE e.categoria = ? AND e.data BETWEEN ? AND ?", [cat, str(ini), str(fin)])
    st.markdown("**⚖️ Situazione disciplinare**")
    # anche allenatori e dirigenti possono essere squalificati: oltre ai giocatori si controllano gli altri della squadra e lo staff
    persone_sq = leggi_df("SELECT a.id, a.denominazione AS nome FROM tesserati_calcio t JOIN anagrafiche a ON a.id = t.anagrafica_id "
                          "WHERE t.stato = 'ATTIVO' AND t.categoria IN (?, 'STAFF') ORDER BY a.denominazione", [cat])
    nomi_disc = {int(r.id): r.nome for r in persone_sq.itertuples()}
    data_rif = datetime.date.today() if prossima.empty else datetime.date.fromisoformat(str(prossima.iloc[0]["data"])[:10])
    situazioni = situazione_disciplinare(set(nomi_disc), cat, data_rif)
    squalificati = [(nomi_disc[a], t) for a, (stato, t) in situazioni.items() if stato == "SQUALIFICATO"]
    diffidati = [(nomi_disc[a], t) for a, (stato, t) in situazioni.items() if stato == "DIFFIDATO"]
    # regolamento di partecipazione: la 3ª ammonizione in partite diverse della stessa manifestazione comporta la squalifica per una giornata
    # si contano sulla stagione sportiva (1/7-30/6): il cambio di anno o di esercizio contabile non le azzera
    ini_stag, fin_stag, _ = stagione_sportiva(data_rif)
    ammonizioni = leggi_df("SELECT t.anagrafica_id, SUM(t.ammonizioni) AS n FROM tabellino_giocatori t JOIN eventi_squadra e ON e.id = t.evento_id "
                           "WHERE e.categoria = ? AND e.data BETWEEN ? AND ? GROUP BY t.anagrafica_id", [cat, str(ini_stag), str(fin_stag)])
    for r in ammonizioni.itertuples():
        aid, n_amm = int(r.anagrafica_id), int(r.n or 0)
        if aid in nomi and aid not in situazioni and n_amm % 3 == 2:
            diffidati.append((nomi[aid], f"{n_amm} ammonizioni nelle partite registrate: alla prossima scatta la squalifica per una giornata"))
    if squalificati:
        tabella(pd.DataFrame(squalificati, columns=["⛔ Squalificati (non disponibili)", "Dettaglio"]), width="stretch", hide_index=True)
    if diffidati:
        tabella(pd.DataFrame(diffidati, columns=["⚠️ A rischio: alla prossima ammonizione scatta la squalifica", "Dettaglio"]), width="stretch", hide_index=True)
    if not squalificati and not diffidati:
        st.success("Nessuno squalificato o diffidato. (Dipende dai comunicati importati nella pagina «Convocazioni e presenze».)")

    st.markdown("**📈 Statistiche della squadra**")
    pres = leggi_df("SELECT p.stato FROM presenze_evento p JOIN eventi_squadra e ON e.id = p.evento_id WHERE e.tipo = 'ALLENAMENTO' AND e.categoria = ? "
                    "AND e.data BETWEEN ? AND ?", [cat, str(ini), str(fin)])
    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Partite con tabellino", int(tab["evento_id"].nunique()) if not tab.empty else 0)
    m2.metric("Reti", int(tab["reti"].sum()) if not tab.empty else 0)
    m3.metric("Ammonizioni", int(tab["ammonizioni"].sum()) if not tab.empty else 0)
    m4.metric("Espulsioni", int(tab["espulso"].sum()) if not tab.empty else 0)
    m5.metric("Presenza agli allenamenti", f"{round((pres['stato'] == 'PRESENTE').mean() * 100)}%" if not pres.empty else "da completare")
    if not tab.empty and tab["reti"].sum() > 0:
        marcatori = tab.groupby("anagrafica_id")["reti"].sum().sort_values(ascending=False).head(3)
        st.caption("Migliori marcatori: " + ", ".join(f"{nomi.get(int(a), 'ex giocatore')} ({int(n)})" for a, n in marcatori.items() if n > 0))
    st.caption(f"Stagione sportiva {etich} (1/7-30/6). Il dettaglio per giocatore è nella pagina «Convocazioni e presenze».")


def pagina_dashboard():
    if utenti.limita_squadre(utente_corrente()["ruolo"]):
        dashboard_allenatore()
        return
    st.subheader(":material/dashboard: Dashboard e scadenze")
    con_persone = utenti.vede_persone(utente_corrente()["ruolo"])

    today = datetime.date.today().strftime("%Y-%m-%d")
    current_year = str(datetime.date.today().year)
    in_30_days = (datetime.date.today() + datetime.timedelta(days=30)).strftime("%Y-%m-%d")

    # Solo chi gioca (tesserato attivo) ha l'obbligo del certificato: mancante, scaduto o in scadenza entro 30 giorni
    df_cert_alert = leggi_df(
        """
        SELECT a.denominazione as 'Tesserato', t.categoria as Categoria, t.carica, t.ruolo_campo, t.ruolo_staff,
               c.tipo as Tipo, c.data_scadenza as 'Scadenza', c.stato_idoneita as Idoneità, a.telefono, a.email
        FROM tesserati_calcio t
        JOIN anagrafiche a ON t.anagrafica_id = a.id
        LEFT JOIN (
            SELECT anagrafica_id, MAX(data_scadenza) as data_scadenza, tipo, stato_idoneita
            FROM certificati_medici
            GROUP BY anagrafica_id
        ) c ON c.anagrafica_id = a.id
        WHERE t.gioca = 1 AND t.stato = 'ATTIVO'
          AND (c.data_scadenza IS NULL OR c.data_scadenza <= ?)
        ORDER BY c.data_scadenza IS NOT NULL, c.data_scadenza ASC, a.denominazione
        """, [in_30_days]
    )
    df_cert_alert = df_cert_alert.copy()
    df_cert_alert.insert(2, "Ruoli", [qualifiche.descrizione(*v) for v in zip(
        df_cert_alert.pop("carica"), df_cert_alert.pop("ruolo_campo"), df_cert_alert.pop("ruolo_staff"))])

    num_tesserati = leggi_df(
        "SELECT COUNT(*) as tot FROM tesserati_calcio WHERE stato='ATTIVO'")["tot"].iloc[0]
    num_giocatori = leggi_df(
        "SELECT COUNT(*) as tot FROM tesserati_calcio WHERE stato='ATTIVO' AND gioca = 1")["tot"].iloc[0]

    tot_sponsor = leggi_df(
        "SELECT COALESCE(SUM(imponibile), 0.0) as tot FROM fatture_sponsor_398 WHERE strftime('%Y', data_fattura) = ?", [current_year]
    )["tot"].iloc[0]

    # IVA ancora da versare: la parte non coperta dalla detrazione forfettaria del debito IVA rimasto aperto (si chiude con l'F24)
    debito_iva = -leggi_df(
        "SELECT COALESCE(SUM(r.dare - r.avere), 0.0) as saldo FROM righe_prima_nota r JOIN piano_dei_conti p ON p.id = r.sottoconto_id "
        "WHERE p.codice = ?", [f24.CONTO_IVA]
    )["saldo"].iloc[0]
    iva_50_versare = round(max(debito_iva, 0.0) * (100 - f24.PERCENTUALE_DETRAZIONE_398) / 100, 2)

    tot_quote = leggi_df(
        "SELECT COALESCE(SUM(importo), 0.0) as tot FROM ricevute_istituzionali WHERE strftime('%Y', data_emissione) = ? AND " + SQL_NON_EROGAZIONE,
        [current_year]
    )["tot"].iloc[0]

    # Scadenze fiscali dai debiti ancora aperti in prima nota (IVA, ritenute, contributi) e adempimenti annuali
    oggi_sc = datetime.date.today()
    saldi_sc = saldi_conti_prima_del(oggi_sc + datetime.timedelta(days=1))
    df_accrediti = leggi_df(
        "SELECT p.codice, m.data_registrazione AS data, r.avere FROM righe_prima_nota r "
        "JOIN movimenti_prima_nota m ON m.id = r.movimento_id JOIN piano_dei_conti p ON p.id = r.sottoconto_id "
        "WHERE p.codice IN (?, ?, ?) AND r.avere > 0", [f24.CONTO_IVA, f24.CONTO_RITENUTE, "20.02.004"])

    def accrediti(codice):
        return [(datetime.date.fromisoformat(str(d)[:10]), float(a)) for c, d, a in df_accrediti.itertuples(index=False) if c == codice]

    def attivita_anno(anno):
        r = leggi_df(
            "SELECT (SELECT COUNT(*) FROM compensi_sportivi WHERE strftime('%Y', data_erogazione) = ?) AS compensi, "
            "(SELECT COALESCE(SUM(ritenuta_irpef), 0) FROM compensi_sportivi WHERE strftime('%Y', data_erogazione) = ?) AS ritenute, "
            "(SELECT COALESCE(SUM(r.avere - r.dare), 0) FROM righe_prima_nota r JOIN movimenti_prima_nota m ON m.id = r.movimento_id "
            " JOIN piano_dei_conti p ON p.id = r.sottoconto_id WHERE p.codice LIKE '50.02.%' AND strftime('%Y', m.data_registrazione) = ?) AS commerciali",
            [str(anno)] * 3).iloc[0]
        return int(r["compensi"]), float(r["ritenute"]), round(float(r["commerciali"]), 2)

    att_prec, att_corr = attivita_anno(oggi_sc.year - 1), attivita_anno(oggi_sc.year)
    elenco_sc = (scadenze.scadenze_iva_398(accrediti(f24.CONTO_IVA), -saldi_sc.get(f24.CONTO_IVA, 0.0), f24.PERCENTUALE_DETRAZIONE_398)
                 + scadenze.scadenze_mensili(accrediti(f24.CONTO_RITENUTE), -saldi_sc.get(f24.CONTO_RITENUTE, 0.0), "Ritenute IRPEF sui compensi")
                 + scadenze.scadenze_mensili(accrediti("20.02.004"), -saldi_sc.get("20.02.004", 0.0), "Contributi INPS sui compensi")
                 + scadenze.scadenze_annuali(oggi_sc.year, *att_prec) + scadenze.scadenze_annuali(oggi_sc.year + 1, *att_corr))
    vicine_sc = scadenze.da_mostrare(elenco_sc, oggi_sc)
    # Cose da fare oggi: poche voci con il collegamento alla pagina giusta (solo quelle che il profilo può aprire)
    da_fare = []
    sp_aperte = leggi_df("SELECT COUNT(*) AS n, COALESCE(SUM(totale), 0) AS tot, "
                         "COALESCE(SUM(CASE WHEN data_scadenza IS NOT NULL AND data_scadenza < ? THEN 1 ELSE 0 END), 0) AS scadute "
                         "FROM fatture_passive WHERE data_pagamento IS NULL", [today]).iloc[0]
    if int(sp_aperte["n"]):
        da_fare.append(("spese", f"💳 {conta(int(sp_aperte['n']), 'spesa', 'spese')} da pagare, {solleciti.euro(float(sp_aperte['tot']))}"
                        + (f" ({conta(int(sp_aperte['scadute']), 'già scaduta', 'già scadute')})" if int(sp_aperte["scadute"]) else "")))
    amm_aperte = int(leggi_df("SELECT COUNT(*) AS n FROM provvedimenti_disciplinari WHERE tipo = 'AMMENDA' AND spesa_id IS NULL AND importo IS NOT NULL")["n"].iloc[0])
    if amm_aperte:
        da_fare.append(("convocazioni", f"⚖️ {conta(amm_aperte, 'ammenda', 'ammende')} da registrare come debito (scheda Disciplina)"))
    if con_persone and not df_cert_alert.empty:
        da_fare.append(("soci", f"🚑 {conta(len(df_cert_alert), 'certificato medico mancante, scaduto', 'certificati medici mancanti, scaduti')} o in scadenza (elenco più sotto)"))
    senza_conv = leggi_df(
        "SELECT e.data, e.avversario FROM eventi_squadra e WHERE e.tipo = 'PARTITA' AND e.data BETWEEN ? AND ? "
        "AND NOT EXISTS (SELECT 1 FROM presenze_evento p WHERE p.evento_id = e.id AND p.stato = 'CONVOCATO') ORDER BY e.data LIMIT 1",
        [today, (datetime.date.today() + datetime.timedelta(days=14)).strftime("%Y-%m-%d")])
    if con_persone and not senza_conv.empty:
        r_sc = senza_conv.iloc[0]
        da_fare.append(("convocazioni", f"📣 Partita del {pd.to_datetime(r_sc['data']).strftime('%d/%m/%Y')}"
                        + (f" contro {r_sc['avversario']}" if r_sc["avversario"] else "") + " senza convocazione"))
    # In alto le cifre principali (riquadri che sul telefono vanno a capo), poi la soglia 398, le cose da fare e le scadenze
    ini_dash, fin_dash, etich_dash = esercizio_corrente()
    etich_stag_dash = stagione_sportiva()[2]
    df_tess_dash, df_vers_dash = dati_quote(etich_stag_dash)
    da_incassare_dash = quote.situazione_quote(df_tess_dash, parametri_esercizio(etich_stag_dash), df_vers_dash)["Da versare (€)"].clip(lower=0).sum()
    cifre = []
    if con_persone:
        cifre.append(("Anagrafiche attive", int(num_tesserati), f"{int(num_giocatori)} giocano"))
    cifre.append((f"Quote incassate ({current_year})", solleciti.euro(tot_quote),
                  f"{solleciti.euro(da_incassare_dash)} da incassare (stagione {etich_dash})" if da_incassare_dash else None))
    cifre.append((f"Ricavi sponsor 398 ({current_year})", solleciti.euro(tot_sponsor), None))
    cifre.append(("IVA 398 ancora da versare", solleciti.euro(iva_50_versare),
                  f"su {solleciti.euro(debito_iva)} di IVA delle fatture non ancora chiusa con F24" if debito_iva > 0 else None))
    for riga_k in range(0, len(cifre), 2):  # due riquadri per riga: i valori restano leggibili anche su schermi stretti
        for colonna_k, (etichetta_k, valore_k, nota_k) in zip(st.columns(2), cifre[riga_k:riga_k + 2]):
            with colonna_k:
                st.metric(etichetta_k, valore_k, nota_k, delta_color="off", border=True)

    # Soglia del regime 398/91: proventi commerciali dell'anno al netto dell'IVA, fatture non ancora incassate comprese
    incassati_398 = proventi_commerciali_soglia_398(oggi_sc.year)
    quota_soglia = incassati_398 / scadenze.SOGLIA_398
    st.progress(min(max(quota_soglia, 0.0), 1.0),
                text=f"Regime 398: proventi commerciali {oggi_sc.year} (fatture emesse o incassi) {solleciti.euro(incassati_398)} su {solleciti.euro(scadenze.SOGLIA_398, 0)} ({f'{quota_soglia:.1%}'.replace('.', ',')})")
    if quota_soglia >= 1:
        st.error("⛔ Soglia del regime 398 superata: dal mese successivo si applica il regime ordinario. Contatta subito il commercialista.")
    elif quota_soglia >= 0.8:
        st.warning("⚠️ Proventi commerciali oltre l'80% della soglia del regime 398: tieni d'occhio le prossime sponsorizzazioni.")

    with st.container(border=True):
        st.markdown(f"#### ✅ Da fare ({len(da_fare)})" if da_fare else "#### ✅ Da fare")
        if not da_fare:
            st.success("Niente di urgente: nessuna spesa da pagare, ammenda da registrare"
                       + (" o certificato da sistemare." if con_persone else "."))
        for url_df, testo_df in da_fare:
            c_testo, c_link = st.columns([5, 1], vertical_alignment="center")
            c_testo.markdown(testo_df)
            if url_df in pagine_menu():
                c_link.page_link(pagine_menu()[url_df], label="Apri →")

    with st.container(border=True):
        scadute_sc = [s for s in vicine_sc if s["scadenza"] < oggi_sc]
        vicine15_sc = [s for s in vicine_sc if s["scadenza"] >= oggi_sc and (s["scadenza"] - oggi_sc).days <= 15]
        riassunto_sc = ", ".join(x for x in (f"{len(scadute_sc)} scadut{'a' if len(scadute_sc) == 1 else 'e'}" if scadute_sc else "",
                                              f"{len(vicine15_sc)} entro 15 giorni" if vicine15_sc else "") if x)
        st.markdown("#### 🗓️ Scadenze fiscali" + (f": {riassunto_sc}" if riassunto_sc else ""))
        if not vicine_sc:
            st.success(f"Nessuna scadenza fiscale nei prossimi {scadenze.GIORNI_PREAVVISO} giorni.")
        for s in vicine_sc:
            testo_sc = f"**{s['scadenza']:%d/%m/%Y}** – {s['cosa']}" + (f": **{solleciti.euro(s['importo'])}**" if s["importo"] is not None else "")
            if s["scadenza"] < oggi_sc:
                st.markdown(f":red-badge[:material/error: Scaduta, ancora da versare] {testo_sc}")
            elif (s["scadenza"] - oggi_sc).days <= 15:
                giorni_sc = (s["scadenza"] - oggi_sc).days
                quando_sc = "Oggi" if giorni_sc == 0 else ("Domani" if giorni_sc == 1 else f"Tra {giorni_sc} giorni")
                st.markdown(f":orange-badge[:material/schedule: {quando_sc}] {testo_sc}")
            else:
                st.markdown(f":blue-badge[:material/event: Prossima] {testo_sc}")
        st.caption("Calcolate da IVA, ritenute e contributi registrati in prima nota e non ancora chiusi con un F24: quando registri l'F24 la scadenza sparisce. "
                   "Date e codici da confermare con il commercialista e il consulente del lavoro.")

    if not con_persone:
        return
    st.markdown("#### 🚑 Certificati medici (solo tesserati che giocano)")
    st.caption("Chi non svolge attività sportiva (es. dirigenti che non giocano) non ha l'obbligo del certificato e non compare qui.")
    if not df_cert_alert.empty:
        # Un riepilogo con i conteggi al posto di un avviso per persona; l'elenco si apre a richiesta
        senza_data = df_cert_alert["Scadenza"].isna() | (df_cert_alert["Scadenza"].fillna("") == "")
        n_mancanti = int(senza_data.sum())
        n_scaduti = int((~senza_data & (df_cert_alert["Scadenza"].fillna("") < today)).sum())
        n_in_scadenza = len(df_cert_alert) - n_mancanti - n_scaduti
        if n_mancanti or n_scaduti:
            st.error(f"⛔ Non schierabili in gara: **{n_mancanti}** senza certificato, **{n_scaduti}** con certificato scaduto.")
        if n_in_scadenza:
            st.warning(f"⏰ **{n_in_scadenza}** " + ("certificato scade" if n_in_scadenza == 1 else "certificati scadono") + " nei prossimi 30 giorni.")
        with st.expander(f"📋 Elenco dei tesserati ({len(df_cert_alert)})"):
            elenco_cert = df_cert_alert.drop(columns=["telefono", "email"]).copy()
            elenco_cert["Categoria"] = elenco_cert["Categoria"].map(nome_squadra)
            elenco_cert["Scadenza"] = [pd.Timestamp(d).date() if qualifiche.testo(d) else None for d in elenco_cert["Scadenza"]]
            for colonna in ("Tipo", "Idoneità"):
                elenco_cert[colonna] = [qualifiche.testo(v).replace("_", " ").capitalize() or "—" for v in elenco_cert[colonna]]
            elenco_cert.insert(1, "Situazione", [
                "Mancante" if m else ("Scaduto" if str(d) < today else "In scadenza")
                for m, d in zip(senza_data, df_cert_alert["Scadenza"].fillna(""))])
            tabella(elenco_cert, width="stretch", hide_index=True)
        with st.expander(f"📣 Avvisi da inviare ({len(df_cert_alert)}): messaggio pronto per WhatsApp o email"):
            modello_cert = leggi_impostazione("testo_avviso_certificato", solleciti.TESTO_CERTIFICATO)
            if puo_salvare():
                with st.form("form_testo_certificato"):
                    nuovo_modello_cert = st.text_area("Testo del messaggio", value=modello_cert, height=100)
                    st.caption("Parole tra graffe sostituite in automatico: " +
                               "; ".join(f"{k} = {v}" for k, v in solleciti.SEGNAPOSTO_CERTIFICATO.items()))
                    if st.form_submit_button("💾 Salva il testo"):
                        with db_write() as w_conn:
                            salva_impostazioni(w_conn, {"testo_avviso_certificato": nuovo_modello_cert.strip() or solleciti.TESTO_CERTIFICATO})
                        st.session_state["flash"] = "Testo degli avvisi sui certificati salvato."
                        st.rerun()
            for _, r in df_cert_alert.iterrows():
                scad_r = r["Scadenza"] if pd.notna(r["Scadenza"]) and r["Scadenza"] else ""
                testo_cert = solleciti.componi_certificato(modello_cert, r["Tesserato"], scad_r, today, comune.NOME_SOCIETA)
                with st.container(border=True):
                    st.markdown(f"**{r['Tesserato']}** – {solleciti.situazione_certificato(scad_r, today)}")
                    st.code(testo_cert, language=None, wrap_lines=True)
                    w1, w2, _ = st.columns([1, 1, 2])
                    link_wa = solleciti.link_whatsapp(r["telefono"] if pd.notna(r["telefono"]) else "", testo_cert)
                    link_mail = solleciti.link_email(r["email"] if pd.notna(r["email"]) else "", "Certificato medico sportivo", testo_cert)
                    if link_wa:
                        w1.link_button("💬 WhatsApp", link_wa)
                    else:
                        w1.caption("Telefono mancante")
                    if link_mail:
                        w2.link_button("✉️ Email", link_mail)
                    else:
                        w2.caption("Email mancante")
    else:
        st.success("✅ Tutti i tesserati che giocano risultano con certificato medico in corso di validità.")
