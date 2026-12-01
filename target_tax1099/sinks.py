"""Payer, Form1099NEC and Form1099MISC sinks (create-only, import-only drafts)."""

from __future__ import annotations

from typing import Any

from target_tax1099.client import Tax1099Sink, envelope_errors
from target_tax1099.common import DEFAULT_MISC_URL, DEFAULT_NEC_URL, DEFAULT_PAYER_URL


def _pop_external_id(record: dict) -> tuple[dict, str | None]:
    external_id = record.pop("externalId", None) or record.pop("externalid", None)
    return record, external_id


def _first_id(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return str(int(value)) if float(value).is_integer() else str(value)
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, dict):
        for key in (
            "id",
            "formId",
            "FormId",
            "payerId",
            "PayerId",
            "recipientId",
            "form_id",
            "payer_id",
        ):
            found = _first_id(value.get(key))
            if found:
                return found
        for nested in value.values():
            found = _first_id(nested)
            if found:
                return found
    if isinstance(value, list):
        for item in value:
            found = _first_id(item)
            if found:
                return found
    return None


def _extract_success_id(body: Any) -> str | None:
    """Pull a Tax1099 entity/form id out of the usual response envelopes."""
    if not isinstance(body, dict):
        return _first_id(body)
    for key in ("result", "Result", "data", "Data"):
        found = _first_id(body.get(key))
        if found:
            return found
    return _first_id(body)


_PAYER_INFO_KEYS = (
    "tinType",
    "payerTin",
    "clientPayerId",
    "lastNameOrBusinessName",
    "address",
    "city",
    "state",
    "zipCode",
    "country",
)
_RECIPIENT_INFO_KEYS = (
    "recipientTin",
    "clientRecipientId",
    "tinType",
    "lastNameOrBusinessName",
    "address",
    "city",
    "state",
    "zipCode",
    "country",
)
_NEC_FORM_KEYS = ("nonEmployeeComp", "federalTax")
_MISC_FORM_KEYS = (
    "rents",
    "royalties",
    "otherIncome",
    "fedIncome",
    "medicalHealth",
    "attorneyProceeds",
)


def _pick(src: dict, keys: tuple[str, ...]) -> dict:
    return {k: src[k] for k in keys if k in src and src[k] is not None}


def _normalize_import_item(item: dict, *, form_keys: tuple[str, ...]) -> dict:
    """Emit only import-only OpenAPI names; drop aliases / payerId / item-level recipient."""
    item = dict(item)
    for key in (
        "Recipient",
        "RecipientInfo",
        "recipientInfo",
        "PayerId",
        "payerId",
        "accountNumber",
        "isSeparateStateFiling",
    ):
        item.pop(key, None)

    payer = dict(item.pop("payerInfo", None) or item.pop("PayerInfo", None) or {})
    payer_info = _pick(payer, _PAYER_INFO_KEYS)

    forms_out = []
    for form in item.pop("forms", None) or item.pop("Forms", None) or []:
        form = dict(form)
        recipient = dict(form.pop("recipientInfo", None) or form.pop("RecipientInfo", None) or {})
        form_out: dict[str, Any] = {
            "formId": int(form.get("formId") if form.get("formId") is not None else 0),
            "recipientInfo": _pick(recipient, _RECIPIENT_INFO_KEYS),
        }
        form_out.update(_pick(form, form_keys))
        forms_out.append(form_out)

    return {"payerInfo": payer_info, "forms": forms_out}


class PayerSink(Tax1099Sink):
    """POST an array of payers to ``/api/v1/payer/save`` (sandbox only)."""

    name = "Payer"
    endpoint = "/api/v1/payer/save"
    host_config_key = "payer_base_url"
    default_host = DEFAULT_PAYER_URL

    def preprocess_record(self, record: dict, context: dict) -> dict:
        record, _ = _pop_external_id(dict(record))
        # Single spelling for payer/save street line.
        if "address" not in record:
            record["address"] = record.pop("address1", None) or record.pop("Address", None)
        else:
            record.pop("address1", None)
            record.pop("Address", None)
        record.pop("payerId", None)
        record.pop("PayerId", None)
        record.setdefault("isUpdate", False)
        record.setdefault("lastFiling", False)
        record.setdefault("unMaskRecipientTin", False)
        return record

    def upsert_record(self, record: dict, context: dict):
        payload = [record]
        response = self.request_api("POST", request_data=payload)
        body = response.json() if response.content else {}
        errors = envelope_errors(body)
        if errors:
            raise Exception("; ".join(errors))
        entity_id = (
            _extract_success_id(body)
            or record.get("clientPayerId")
            or record.get("payerTin")
        )
        return entity_id, True, {"tax1099": body if isinstance(body, dict) else {"raw": body}}


class _FormImportSink(Tax1099Sink):
    """Shared import-only form sink: ``{taxYear, items:[{payerInfo, forms:[...]}]}``."""

    form_box_keys: tuple[str, ...] = ()

    def preprocess_record(self, record: dict, context: dict) -> dict:
        record = dict(record)
        record, _ = _pop_external_id(record)
        if "taxYear" not in record and "TaxYear" in record:
            record["taxYear"] = record.pop("TaxYear")
        form_keys = self.form_box_keys
        if "items" in record:
            items = [
                _normalize_import_item(dict(item), form_keys=form_keys)
                for item in record["items"]
            ]
            return {"taxYear": str(record["taxYear"]), "items": items}
        tax_year = str(record.pop("taxYear"))
        record.pop("isSeparateStateFiling", None)
        item = record.pop("item", None) or record
        return {
            "taxYear": tax_year,
            "items": [_normalize_import_item(dict(item), form_keys=form_keys)],
        }

    def upsert_record(self, record: dict, context: dict):
        response = self.request_api("POST", request_data=record)
        body = response.json() if response.content else {}
        errors = envelope_errors(body)
        if errors:
            raise Exception("; ".join(errors))
        form_id = _extract_success_id(body)
        return form_id, True, {"tax1099": body if isinstance(body, dict) else {"raw": body}}


class Form1099NECSink(_FormImportSink):
    name = "Form1099NEC"
    endpoint = "/api/v2/form/importonly/1099nec"
    host_config_key = "nec_base_url"
    default_host = DEFAULT_NEC_URL
    form_box_keys = _NEC_FORM_KEYS


class Form1099MISCSink(_FormImportSink):
    name = "Form1099MISC"
    endpoint = "/api/v2/form/importonly/1099misc"
    host_config_key = "misc_base_url"
    default_host = DEFAULT_MISC_URL
    form_box_keys = _MISC_FORM_KEYS
