from llm_guard_gateway.guards.pii import redact


def test_redacts_email_and_ssn():
    r = redact("contact john.doe@example.com ssn 123-45-6789")
    assert "[EMAIL]" in r.text and "[SSN]" in r.text
    assert r.redacted and r.counts == {"EMAIL": 1, "SSN": 1}


def test_no_pii_is_untouched():
    r = redact("summarize the design document")
    assert not r.redacted and r.text == "summarize the design document"


def test_phone_and_ip():
    r = redact("call +1 (206) 775-9199 from host 10.0.0.5")
    assert "[PHONE]" in r.text and "[IP]" in r.text
