"""PDF bülteninin üst etiketi: sitenin kendi metninde "yapay zeka destekli" yok (web: visible-copy.test.mjs);
üretim bilgisi web'deki rapor sayfasıyla aynı kurala bağlı ("Yapay zeka ile üretildi", yalnız LLM kullanıldıysa)."""
import inspect
import re

from esham import pipeline
from esham.publishing import pdf_report
from esham.turkish import tr_fold

# web/src/lib/visible-copy.test.mjs FORBIDDEN (yapay zekâ satırları), ASCII'ye katlanmış metne uygulanır.
_FORBIDDEN = re.compile(r"yapay zeka (destekli|ile analiz|tarafindan otomatik)")


def test_pdf_header_label_follows_the_web_rule():
    assert pdf_report.header_label(True) == "YAPAY ZEKA ILE URETILDI"
    assert pdf_report.header_label(False) == ""


def test_pdf_source_has_no_forbidden_ai_phrase():
    assert not _FORBIDDEN.search(tr_fold(inspect.getsource(pdf_report)))


def test_daily_report_passes_ai_flag_to_pdf():
    assert "ai_generated" in inspect.signature(pdf_report.generate_pdf).parameters
    assert re.search(r"generate_pdf\([^)]*ai_generated=ai_used", inspect.getsource(pipeline), re.S)
