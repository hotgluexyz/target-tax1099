"""Offline unit tests — no Tax1099 network calls."""

from target_tax1099.client import envelope_errors
from target_tax1099.common import assert_import_only, assert_sandbox_url
from target_tax1099.sinks import _extract_success_id, _FormImportSink, _pop_external_id


def test_pop_external_id():
    record, external = _pop_external_id({"externalId": "x", "a": 1})
    assert external == "x"
    assert record == {"a": 1}


def test_extract_success_id():
    assert _extract_success_id({"result": {"formId": 99}}) == "99"
    assert _extract_success_id({"result": [{"id": "abc"}]}) == "abc"
    assert _extract_success_id({"data": {"payerId": "p1"}}) == "p1"


def test_envelope_errors():
    assert envelope_errors({"isError": False}) == []
    errs = envelope_errors(
        {"isError": True, "validationErrors": [{"field": "tin", "message": "required"}]}
    )
    assert errs == ["tin: required"]


def test_sandbox_guards():
    assert assert_sandbox_url("https://apiformnec.1099cloud.com/api/v2/form/importonly/1099nec")
    try:
        assert_sandbox_url("https://api.tax1099.com/v1/login")
        raise AssertionError("expected refusal")
    except ValueError:
        pass
    for bad in (
        "https://apiformnec.1099cloud.com/api/v2/form/submit/1099nec",
        "https://apiformnec.1099cloud.com/api/v2/form/transmit/1099nec",
        "https://apiformnec.1099cloud.com/api/v2/form/email/1099nec",
    ):
        try:
            assert_import_only(bad)
            raise AssertionError(f"expected refusal for {bad}")
        except ValueError:
            pass


def test_form_preprocess_wrap():
    class _Sink(_FormImportSink):
        name = "Form1099NEC"
        endpoint = "/api/v2/form/importonly/1099nec"
        form_box_keys = ("nonEmployeeComp", "federalTax")

    # Bypass HotglueSink.__init__; only exercise preprocess_record.
    sink = object.__new__(_Sink)
    out = sink.preprocess_record(
        {
            "externalId": "n1",
            "taxYear": "2025",
            "item": {
                "payerInfo": {
                    "tinType": "Business",
                    "payerTin": "123456789",
                    "clientPayerId": "p1",
                    "lastNameOrBusinessName": "Payer Co",
                    "address": "1 Main",
                    "city": "Austin",
                    "state": "TX",
                    "zipCode": "78701",
                    "country": "US",
                    "payerId": 99,
                },
                "forms": [
                    {
                        "formId": 0,
                        "recipientInfo": {
                            "recipientTin": "987654321",
                            "clientRecipientId": "r1",
                            "tinType": "Business",
                            "lastNameOrBusinessName": "Payee Co",
                            "address": "2 Main",
                            "city": "Austin",
                            "state": "TX",
                            "zipCode": "78702",
                            "country": "US",
                        },
                        "nonEmployeeComp": 10,
                    }
                ],
            },
        },
        {},
    )
    assert out["taxYear"] == "2025"
    assert list(out.keys()) == ["taxYear", "items"]
    item = out["items"][0]
    assert set(item.keys()) == {"payerInfo", "forms"}
    assert "payerId" not in item["payerInfo"]
    assert item["forms"][0]["formId"] == 0
    assert item["forms"][0]["nonEmployeeComp"] == 10
    assert "recipientInfo" in item["forms"][0]
