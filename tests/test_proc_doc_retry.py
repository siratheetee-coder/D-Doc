import zipfile
import pytest
from app.routers import pages


def test_render_retry_then_friendly(monkeypatch):
    calls = []
    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise zipfile.BadZipFile("Bad magic number for file header")
        return "ok"
    assert pages._render_retry(flaky) == "ok" and len(calls) == 2
    monkeypatch.setattr("app.services.error_alert.report_background", lambda *a: None)
    def broken():
        raise zipfile.BadZipFile("x")
    with pytest.raises(pages.DocGenError):
        pages._render_retry(broken)
    r = pages._doc_error_page(5, "ข้อความ")
    assert r.status_code == 503 and "/procurement/5" in r.body.decode()


def test_all_templates_are_valid_zip():
    from app.services.build_templates import ensure_templates
    from app.services.render import TEMPLATES_DIR, TEMPLATE_FILES
    ensure_templates()
    for fn in TEMPLATE_FILES.values():
        with zipfile.ZipFile(TEMPLATES_DIR / fn) as z:
            assert z.testzip() is None
