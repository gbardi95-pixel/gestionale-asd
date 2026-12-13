"""Colore personale dell'interfaccia.

Streamlit ha un tema unico per tutta l'app (.streamlit/config.toml): il colore scelto dal singolo utente
è un ritocco grafico aggiunto sopra. Se un aggiornamento di Streamlit cambia la pagina, quel punto torna blu.
"""
PREDEFINITO = "#1F5A96"  # il blu di config.toml
# chiave salvata nel database -> (nome mostrato, tinta: scura, leggibile con il testo bianco)
COLORI = {
    "blu": ("Blu", PREDEFINITO),
    "verde": ("Verde", "#1B6B3A"),
    "bordeaux": ("Bordeaux", "#A6192E"),  # lo stesso rosso di «Impostazioni generali > Aspetto»
    "viola": ("Viola", "#5B3A8E"),
    "arancio": ("Arancio scuro", "#A34700"),
    "grigio": ("Grigio", "#495057"),
}

_PULSANTI = ("[data-testid='stBaseButton-primary'],[data-testid='stBaseButton-primaryFormSubmit']")
# st.pills e st.segmented_control: il pulsante scelto ha data-selected
_LINGUETTE = "[data-testid='stButtonGroup'] button[data-selected='true']"


def tinta(chiave):
    """Il colore esadecimale della scelta; il blu dell'app se non c'è o non è riconosciuta."""
    return COLORI[chiave][1] if chiave in COLORI else PREDEFINITO


def css_personale(chiave):
    """CSS del colore scelto; vuoto = «Come l'associazione», cioè nessun ritocco."""
    if chiave not in COLORI:
        return ""
    c = tinta(chiave)
    return (
        "[data-testid='stHeadingWithActionElements'] span[role='img'],[data-testid='stSidebarNav'] [data-testid='stIconMaterial'],"
        f"[data-testid='stNavSectionHeader'],[data-testid='stNavSectionHeader'] p {{color: {c} !important;}}"
        f"{_PULSANTI} {{background-color: {c} !important; border-color: {c} !important;}}"
        f"{_PULSANTI.replace(',', ':hover,')}:hover {{filter: brightness(1.15);}}"
        f"{_PULSANTI.replace(',', ':disabled,')}:disabled {{opacity: 0.45;}}"
        f"{_LINGUETTE} {{color: {c} !important; border-color: {c} !important; background-color: {c}1A !important;}}"
        f"[data-testid='stSidebar'] {{background-color: color-mix(in srgb, {c} 9%, white) !important;}}"
        f"[data-testid='stHeader'] {{border-top: 4px solid {c};}}"
    )
