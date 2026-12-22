"""Il modello Word delle distinte non può eseguire codice sul server; il modello del progetto continua a funzionare."""
import io
import warnings
warnings.filterwarnings("ignore")
from base_test import prepara

prepara("t_modello_protetto")
from docx import Document
from jinja2.exceptions import SecurityError
from modules import distinte

doc = Document()
doc.add_paragraph("{{ ''.__class__.__mro__[1].__subclasses__() }}")
buffer = io.BytesIO()
doc.save(buffer)
try:
    distinte.genera_docx(buffer.getvalue(), distinte.contesto_distinta({}, [], "Prova"))
    raise AssertionError("il modello ha eseguito codice")
except SecurityError:
    pass
with open(distinte.MODELLO_GENERICO, "rb") as fm:
    righe = [{"sezione": "GIOCATORE", "nominativo": "Ada Alfa"}, {"sezione": "DIRIGENTE", "nominativo": "Bo Beta"}]
    assert distinte.genera_docx(fm.read(), distinte.contesto_distinta({"data_gara": "2026-05-01", "colori_maglie": "Bianca"}, righe, "Prova"))
print("TUTTO OK")
