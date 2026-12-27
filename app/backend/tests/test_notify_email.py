# SPDX-License-Identifier: AGPL-3.0-only
# SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
"""SMTP delivery: the footer mark travels inside the message."""
from backend.notify import email as mail
from backend.notify.payload import from_alert


class _FakeSMTP:
    sent: list = []

    def __init__(self, *_a, **_k): pass
    def starttls(self, **_k): pass
    def send_message(self, msg): self.sent.append(msg)
    def quit(self): pass


_SMTP = {"from_addr": "a@b.c", "host": "h", "port": 25, "security": "none"}


def test_footer_logo_is_embedded_not_linked(monkeypatch):
    """页脚产品标走 CID 内嵌：离线的邮件客户端拉不到外链图片。"""
    _FakeSMTP.sent = []
    monkeypatch.setattr(mail.smtplib, "SMTP", _FakeSMTP)
    body = mail.render(from_alert({"rule_name": "x", "severity": "low"}))
    mail._send_blocking(_SMTP, ["d@e.f"], body)
    html_part = _FakeSMTP.sent[0].get_payload()[1]
    assert html_part.get_content_type() == "multipart/related"
    img = html_part.get_payload()[1]
    assert img.get_content_type() == "image/png" and img["Content-ID"] == "<rst-logo>"
    assert 'src="cid:rst-logo"' in html_part.get_payload()[0].get_content()


def test_body_queued_before_logo_is_sent_without_it(monkeypatch):
    _FakeSMTP.sent = []
    monkeypatch.setattr(mail.smtplib, "SMTP", _FakeSMTP)
    mail._send_blocking(_SMTP, ["d@e.f"], {"subject": "s", "text": "t", "html": "<p>old</p>"})
    assert _FakeSMTP.sent[0].get_payload()[1].get_content_type() == "text/html"
