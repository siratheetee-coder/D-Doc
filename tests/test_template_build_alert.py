from app.services import build_templates as bt, error_alert as ea


def test_template_build_failure_is_reported(monkeypatch):
    calls = []
    monkeypatch.setattr(bt, "build_all", lambda: (_ for _ in ()).throw(NameError("boom")))
    monkeypatch.setattr(ea, "report_background", lambda where, e: calls.append((where, type(e).__name__)))
    assert bt.ensure_templates(force=True) is False
    assert calls and calls[0][1] == "NameError"


def test_background_email_subject():
    subj, html = ea.build_email({"time": "t", "method": "SYSTEM", "path": "สร้างแม่แบบ", "school": "-",
                                 "user": "ระบบ", "type": "NameError", "message": "boom", "trace": "x"}, 0)
    assert "งานเบื้องหลังล้มเหลว" in subj and "boom" in html


def test_dev_machine_tag(monkeypatch):
    monkeypatch.setenv("DDOC_ENV", "dev")
    subj, _ = ea.build_email({"time": "t", "method": "GET", "path": "/x", "school": "-",
                              "user": "-", "type": "E", "message": "m", "trace": ""}, 0)
    assert subj.startswith("[DEV ")
