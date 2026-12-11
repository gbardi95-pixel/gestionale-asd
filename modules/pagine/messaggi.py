"""Pagina «Modelli messaggi»: i testi che il gestionale prepara, in un posto solo."""
import streamlit as st
from modules.pagine import comune
from modules.pagine.comune import db_write, leggi_impostazione, salva_impostazioni, scheda_attiva, dati_societa
from modules.messaggi import MODELLI


def pagina_messaggi():
    st.subheader(":material/chat: Modelli messaggi")
    st.caption("Sono i testi pronti che si copiano o si aprono in WhatsApp e nella posta. Le parole tra graffe si compilano da sole.")
    schede_messaggi = ["💶 Sollecito quote", "🩺 Certificato medico", "🧾 Ricevuta", "⚽ Convocazione"]
    scheda = scheda_attiva(schede_messaggi, "messaggi_scheda")
    chiave, modello = next((k, v) for k, v in MODELLI.items() if v["scheda"] == scheda)
    st.caption(f"Si usa in: {modello['dove']}.")

    campo, campo_pag = f"msg_{chiave}", "msg_istruzioni_pagamento"
    for k, valore in st.session_state.pop("msg_da_riscrivere", {}).items():
        st.session_state[k] = valore
    st.session_state.setdefault(campo, leggi_impostazione(chiave, "") or modello["predefinito"])
    testo = st.text_area("Testo", key=campo, height=240 if chiave == "testo_convocazione" else 120)
    st.caption("Parole automatiche: " + "; ".join(f"{k} = {v}" for k, v in modello["segnaposto"].items()))
    pagamento = ""
    if chiave == "testo_sollecito":
        st.session_state.setdefault(campo_pag, leggi_impostazione("istruzioni_pagamento", ""))
        pagamento = st.text_input("Istruzioni di pagamento", key=campo_pag,
                                  placeholder="es. Puoi pagare con bonifico all'IBAN IT00 X000 0000 0000 0000 0000 000 o in contanti al campo")

    st.markdown("**Anteprima** (nomi e cifre di esempio)")
    societa = (dati_societa().get("denominazione") if chiave == "testo_ricevuta" else None) or comune.NOME_SOCIETA
    st.code(modello["esempio"](testo.strip() or modello["predefinito"], societa, pagamento.strip()), language=None, wrap_lines=True)

    c1, c2 = st.columns(2)
    if c1.button("💾 Salva", type="primary", key=f"{campo}_salva"):
        valori = {chiave: testo.strip() or modello["predefinito"]}
        if chiave == "testo_sollecito":
            valori["istruzioni_pagamento"] = pagamento.strip()
        with db_write() as w_conn:
            salva_impostazioni(w_conn, valori)
        st.session_state["flash"] = "Testo salvato."
        st.rerun()
    if c2.button("↩️ Ripristina il testo originale", key=f"{campo}_ripristina"):
        with db_write() as w_conn:
            salva_impostazioni(w_conn, {chiave: modello["predefinito"]})
        st.session_state["msg_da_riscrivere"] = {campo: modello["predefinito"]}
        st.session_state["flash"] = "Ripristinato il testo originale."
        st.rerun()
