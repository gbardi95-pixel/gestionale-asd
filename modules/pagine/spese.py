"""Pagina «Spese e fornitori»."""
import datetime
import pandas as pd
import streamlit as st
from modules import solleciti
from modules.pagine.comune import (db_write, leggi_df, get_conto_id, riscrivi_movimento, esercizio_corrente, CONTI_PAGAMENTO_SPESE,
    _righe_segno, registra_spesa, registra_pagamento_spesa, importa_fatture_elettroniche)

def pagina_spese():
    st.subheader("🧾 Spese e fornitori")
    st.caption("Registra ogni spesa (affitto campi, materiale, visite mediche, utenze…): l'app la scrive in prima nota da sola. "
               "Se non è ancora pagata resta come debito verso il fornitore finché non registri il pagamento.")
    CONTI_PAGAMENTO = CONTI_PAGAMENTO_SPESE
    importa_fatture_elettroniche("spese")
    df_cat = leggi_df("SELECT id, codice, nome FROM piano_dei_conti WHERE livello = 3 AND tipo = 'COSTO' ORDER BY codice")
    categorie = {f"{r.nome} ({r.codice})": r.codice for r in df_cat.itertuples()}
    df_forn = leggi_df("SELECT id, denominazione, partita_iva, codice_fiscale FROM anagrafiche WHERE tipo = 'FORNITORE' ORDER BY denominazione")
    NUOVO = "— Nuovo fornitore —"
    fornitori = {NUOVO: None}
    fornitori.update({r.denominazione: int(r.id) for r in df_forn.itertuples()})

    with st.form("nuova_spesa", clear_on_submit=True):
        st.markdown("**➕ Nuova spesa**")
        f1, f2, f3 = st.columns(3)
        data_sp = f1.date_input("Data del documento", format="DD/MM/YYYY")
        forn_sel = f2.selectbox("Fornitore", list(fornitori))
        num_sp = f3.text_input("N° fattura / scontrino / ricevuta")
        n1, n2 = st.columns(2)
        nuovo_forn = n1.text_input("Nome del nuovo fornitore (solo se nuovo)")
        nuovo_piva = n2.text_input("Partita IVA o codice fiscale del nuovo fornitore")
        d1, d2 = st.columns([2, 1])
        descr_sp = d1.text_input("Descrizione", placeholder="es. Affitto campo ottobre, 20 palloni, visite mediche")
        cat_sp = d2.selectbox("Categoria", list(categorie))
        i1, i2, i3 = st.columns(3)
        totale_sp = i1.number_input("Totale pagato o da pagare (€)", min_value=0.0, step=10.0,
                                    help="IVA compresa: per l'associazione l'IVA sugli acquisti è un costo.")
        iva_sp = i2.number_input("di cui IVA (€)", min_value=0.0, step=1.0)
        stato_sp = i3.selectbox("Pagamento", [f"Pagata con {m}" for m in CONTI_PAGAMENTO] + ["Da pagare"])
        if st.form_submit_button("💾 Registra la spesa", type="primary"):
            nome_forn = nuovo_forn.strip() if fornitori[forn_sel] is None else forn_sel
            if not nome_forn:
                st.error("Scegli il fornitore o scrivi il nome di quello nuovo.")
            elif totale_sp <= 0:
                st.error("Indica l'importo della spesa.")
            elif iva_sp > totale_sp:
                st.error("L'IVA non può superare il totale.")
            else:
                modo_sp = None if stato_sp == "Da pagare" else stato_sp.replace("Pagata con ", "")
                try:
                    with db_write() as w_conn:
                        id_forn = fornitori[forn_sel]
                        if id_forn is None:
                            codice_id = nuovo_piva.strip().upper()
                            id_forn = w_conn.execute(
                                "INSERT INTO anagrafiche (tipo, denominazione, partita_iva, codice_fiscale) VALUES ('FORNITORE', ?, ?, ?)",
                                [nome_forn, codice_id if codice_id.isdigit() else None, None if codice_id.isdigit() else (codice_id or None)]).lastrowid
                        registra_spesa(w_conn, id_forn, nome_forn, num_sp.strip(), data_sp, descr_sp.strip() or cat_sp.split(" (")[0],
                                       categorie[cat_sp], totale_sp, iva_sp, modo_sp)
                    st.session_state["flash"] = f"Spesa di {solleciti.euro(totale_sp)} registrata" + (" e pagata." if modo_sp else ": risulta da pagare.")
                    st.rerun()
                except Exception as ex_sp:
                    st.error(f"Errore nella registrazione della spesa: {ex_sp}")

    df_sp = leggi_df(
        "SELECT f.id, f.data_doc, a.denominazione AS fornitore, f.numero_doc, f.causale_spesa, f.categoria_spesa, f.totale, f.iva, "
        "f.modalita_pagamento, f.data_pagamento, f.data_scadenza FROM fatture_passive f JOIN anagrafiche a ON a.id = f.fornitore_id ORDER BY f.data_doc DESC, f.id DESC")
    nomi_cat = {r.codice: r.nome for r in df_cat.itertuples()}
    da_pagare = df_sp[df_sp["data_pagamento"].isna()] if not df_sp.empty else df_sp
    if not da_pagare.empty:
        with st.expander(f"⏳ Spese da pagare: {len(da_pagare)}, totale {solleciti.euro(da_pagare['totale'].sum())}", expanded=True):
            st.caption("Il pagamento si può registrare anche dalla «Prima nota».")
            opz_pag = {f"{r.fornitore} · {r.numero_doc or 's.n.'} del {pd.to_datetime(r.data_doc).strftime('%d/%m/%Y')} · {solleciti.euro(float(r.totale))}"
                       + (f" · scade il {pd.to_datetime(r.data_scadenza).strftime('%d/%m/%Y')}" if pd.notna(r.data_scadenza) and r.data_scadenza else ""): int(r.id)
                       for r in da_pagare.itertuples()}
            scadute = da_pagare[da_pagare["data_scadenza"].notna() & (da_pagare["data_scadenza"] < datetime.date.today().isoformat())]
            if not scadute.empty:
                st.warning(f"⚠️ {len(scadute)} spese con la scadenza di pagamento già passata: {solleciti.euro(scadute['totale'].sum())}")
            with st.form("paga_spesa"):
                q1, q2, q3 = st.columns([3, 1, 1])
                sp_sel = q1.selectbox("Spesa", list(opz_pag))
                data_pag_sp = q2.date_input("Pagata il", format="DD/MM/YYYY")
                modo_pag_sp = q3.selectbox("Con", list(CONTI_PAGAMENTO))
                if st.form_submit_button("✅ Registra il pagamento"):
                    riga_sp = da_pagare[da_pagare["id"] == opz_pag[sp_sel]].iloc[0]
                    try:
                        with db_write() as w_conn:
                            registra_pagamento_spesa(w_conn, riga_sp, data_pag_sp, modo_pag_sp)
                        st.session_state["flash"] = f"Pagamento a {riga_sp['fornitore']} registrato."
                        st.rerun()
                    except Exception as ex_pag:
                        st.error(f"Errore nella registrazione del pagamento: {ex_pag}")

    st.markdown("**📒 Registro delle spese**")
    if df_sp.empty:
        st.info("Nessuna spesa registrata.")
    else:
        ini_s, fin_s, etich_s = esercizio_corrente()
        nell_es = df_sp[(df_sp["data_doc"] >= str(ini_s)) & (df_sp["data_doc"] <= str(fin_s))]
        if not nell_es.empty:
            per_cat = nell_es.groupby("categoria_spesa")["totale"].sum().sort_values(ascending=False)
            st.caption(f"Esercizio {etich_s}: {solleciti.euro(nell_es['totale'].sum())} — " +
                       " · ".join(f"{nomi_cat.get(c, c)} {solleciti.euro(v)}" for c, v in per_cat.items()))
        st.dataframe(pd.DataFrame({
            "Data": pd.to_datetime(df_sp["data_doc"]).dt.strftime("%d/%m/%Y"), "Fornitore": df_sp["fornitore"], "Documento": df_sp["numero_doc"],
            "Descrizione": df_sp["causale_spesa"], "Categoria": df_sp["categoria_spesa"].map(lambda c: nomi_cat.get(c, c)),
            "Totale (€)": df_sp["totale"], "IVA (€)": df_sp["iva"],
            "Pagata": df_sp.apply(lambda r: f"{pd.to_datetime(r['data_pagamento']).strftime('%d/%m/%Y')} ({r['modalita_pagamento']})"
                                  if pd.notna(r["data_pagamento"]) else "⏳ da pagare", axis=1)}), width="stretch", hide_index=True)
        correggi_spesa(df_sp, categorie)


def correggi_spesa(df_sp, categorie):
    """Correzione o eliminazione di una spesa dal registro: si aggiornano insieme il registro e le scritture di prima nota
    (acquisto e, se pagata a parte, pagamento)."""
    with st.expander("✏️ Correggi o elimina una spesa"):
        etichette_sp = {f"{pd.to_datetime(r.data_doc).strftime('%d/%m/%Y')} · {r.fornitore} · {r.numero_doc or 's.n.'} · {r.causale_spesa} · {solleciti.euro(float(r.totale))}": int(r.id)
                        for r in df_sp.itertuples()}
        sp_id = st.selectbox("Spesa da correggere", list(etichette_sp.values()), index=None, placeholder="Scrivi per cercare (fornitore, descrizione…)",
                             format_func=lambda i: next(k for k, v in etichette_sp.items() if v == i), key="sp_corr_sel")
        if sp_id is None:
            return
        r = leggi_df("SELECT * FROM fatture_passive WHERE id = ?", [sp_id]).iloc[0]
        mov_acq = int(r["movimento_id"]) if pd.notna(r["movimento_id"]) else None
        mov_pag = int(r["movimento_pagamento_id"]) if pd.notna(r["movimento_pagamento_id"]) else None
        pagata_insieme = mov_pag is not None and mov_pag == mov_acq
        if mov_acq is None:
            st.warning("Questa spesa non ha una scrittura di prima nota collegata: la correzione cambia solo il registro.")
        codici_cat = list(categorie.values())
        with st.form(f"correggi_spesa_{sp_id}"):
            c1, c2 = st.columns(2)
            data_c = c1.date_input("Data del documento", value=pd.to_datetime(r["data_doc"]).date(), format="DD/MM/YYYY")
            num_c = c2.text_input("N° documento", value=str(r["numero_doc"] or ""))
            descr_c = st.text_input("Descrizione", value=str(r["causale_spesa"] or ""))
            cat_c = st.selectbox("Categoria", codici_cat, index=codici_cat.index(r["categoria_spesa"]) if r["categoria_spesa"] in codici_cat else 0,
                                 format_func=lambda c: next(k for k, v in categorie.items() if v == c))
            i1, i2 = st.columns(2)
            tot_c = i1.number_input("Totale (€)", value=float(r["totale"]), step=10.0, help="Negativo per una nota di credito.")
            iva_c = i2.number_input("di cui IVA (€)", value=float(r["iva"] or 0), step=1.0)
            if st.form_submit_button("💾 Salva la correzione", type="primary"):
                if not tot_c:
                    st.error("Il totale non può essere zero: per togliere la spesa usa «Elimina».")
                elif abs(iva_c) > abs(tot_c):
                    st.error("L'IVA non può superare il totale.")
                else:
                    try:
                        with db_write() as w_conn:
                            nome_f = w_conn.execute("SELECT denominazione FROM anagrafiche WHERE id = ?", [int(r["fornitore_id"])]).fetchone()[0]
                            w_conn.execute("UPDATE fatture_passive SET data_doc = ?, numero_doc = ?, causale_spesa = ?, categoria_spesa = ?, totale = ?, iva = ?, "
                                           "imponibile = ? WHERE id = ?",
                                           [str(data_c), num_c.strip(), descr_c.strip(), cat_c, round(float(tot_c), 2), round(float(iva_c), 2),
                                            round(float(tot_c) - float(iva_c), 2), int(sp_id)])
                            if mov_acq is not None:
                                conto_av = CONTI_PAGAMENTO_SPESE.get(r["modalita_pagamento"], "10.01.001") if pagata_insieme else "20.01.001"
                                righe_c = _righe_segno(get_conto_id(w_conn, cat_c), get_conto_id(w_conn, conto_av), descr_c.strip(),
                                                       "Pagamento" if pagata_insieme else "Debito verso fornitore", tot_c)
                                riscrivi_movimento(w_conn, mov_acq, righe_c, data_c, num_c.strip() or "Spesa", f"{descr_c.strip()} - {nome_f}")
                            if mov_pag is not None and not pagata_insieme:
                                # pagamento registrato a parte: cambia solo l'importo, data e conto restano quelli del pagamento
                                cassa = w_conn.execute("SELECT sottoconto_id FROM righe_prima_nota WHERE movimento_id = ? AND sottoconto_id <> ? LIMIT 1",
                                                      [mov_pag, get_conto_id(w_conn, "20.01.001")]).fetchone()
                                if cassa:
                                    riscrivi_movimento(w_conn, mov_pag, _righe_segno(get_conto_id(w_conn, "20.01.001"), int(cassa[0]),
                                                                                     "Chiusura debito verso fornitore", "Pagamento", tot_c))
                        st.session_state["flash"] = "Spesa corretta, anche in prima nota."
                        st.rerun()
                    except Exception as ex_c:
                        st.error(f"Errore nella correzione: {ex_c}")
        conferma_c = st.checkbox("Confermo di voler eliminare questa spesa" + (" e il suo pagamento" if mov_pag and not pagata_insieme else ""),
                                 key=f"sp_corr_conf_{sp_id}")
        if st.button("🗑️ Elimina la spesa", disabled=not conferma_c, key=f"sp_corr_del_{sp_id}"):
            try:
                with db_write() as w_conn:
                    w_conn.execute("DELETE FROM fatture_passive WHERE id = ?", [int(sp_id)])
                    for m in {x for x in (mov_acq, mov_pag) if x is not None}:
                        w_conn.execute("DELETE FROM righe_prima_nota WHERE movimento_id = ?", [m])
                        w_conn.execute("DELETE FROM movimenti_prima_nota WHERE id = ?", [m])
                st.session_state["flash"] = "Spesa eliminata, con le sue scritture di prima nota."
                st.rerun()
            except Exception as ex_d:
                st.error(f"Errore nell'eliminazione: {ex_d}")
