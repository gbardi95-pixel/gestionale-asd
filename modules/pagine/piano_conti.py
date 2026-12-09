"""Pagina «Piano dei conti»."""
import streamlit as st
from modules.db import PIANO_DEI_CONTI_ASD
from modules.pagine.comune import (tabella, db_write, leggi_df)

# ---------------------------------------------------------
# 8. PIANO DEI CONTI ASD
# ---------------------------------------------------------
def pagina_piano_conti():
    st.subheader(":material/account_tree: Struttura del piano dei conti (Legge 398/91)")

    if st.button("🔄 Ripopola / Aggiorna Piano dei Conti Predefinito"):
        try:
            with db_write() as w_conn:
                for row in PIANO_DEI_CONTI_ASD:
                    w_conn.execute(
                        """
                        INSERT INTO piano_dei_conti (codice, nome, tipo, livello) VALUES (?, ?, ?, ?)
                        ON CONFLICT(codice) DO UPDATE SET nome = excluded.nome, tipo = excluded.tipo, livello = excluded.livello
                        """,
                        [str(row[0]), str(row[1]), str(row[2]), int(row[3])]
                    )
            st.session_state["flash"] = "Piano dei Conti ripopolato ed aggiornato con successo senza perdita di storico!"
            st.rerun()
        except Exception as ex_pdc:
            st.error(f"Errore durante il ripopolamento del Piano dei Conti: {ex_pdc}")

    df_pdc = leggi_df("SELECT codice, nome, tipo, livello FROM piano_dei_conti ORDER BY codice")
    df_pdc["tipo"] = df_pdc["tipo"].map(lambda s: str(s).replace("_", " ").capitalize() if s else s)
    tabella(df_pdc.rename(columns={"codice": "Codice", "nome": "Nome", "tipo": "Tipo", "livello": "Livello"}))
