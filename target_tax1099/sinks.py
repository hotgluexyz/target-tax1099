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


class PayerSink(Tax1099Sink):
    """POST an array of payers to ``/api/v1/payer/save`` (sandbox only)."""

    name = "Payer"
    endpoint = "/api/v1/payer/save"
    host_config_key = "payer_base_url"
    default_host = DEFAULT_PAYER_URL

    def preprocess_record(self, record: dict, context: dict) -> dict:
        record, _ = _pop_external_id(dict(record))
        # Accept either OpenAPI PascalCase or legacy camelCase from ETL.
        aliases = {
            "clientPayerId": "ClientPayerId",
            "payerTin": "PayerTin",
            "typeOfTin": "TinType",
            "organizationName": "LastNameOrBusinessName",
            "address": "Address",
            "city": "City",
            "state": "State",
            "zipCode": "ZipCode",
            "country": "Country",
            "phoneNumber": "Phone",
            "phone": "Phone",
            "email": "Email",
            "isUpdate": "IsUpdate",
            "lastFiling": "LastFiling",
            "unMaskRecipientTin": "UnMaskRecipientTin",
        }
        for old, new in aliases.items():
            if old in record and new not in record:
                record[new] = record.pop(old)
        record.setdefault("IsUpdate", False)
        record.setdefault("LastFiling", False)
        record.setdefault("UnMaskRecipientTin", False)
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
            or record.get("ClientPayerId")
            or record.get("clientPayerId")
            or record.get("PayerTin")
            or record.get("payerTin")
        )
        return entity_id, True, {"tax1099": body if isinstance(body, dict) else {"raw": body}}


class _FormImportSink(Tax1099Sink):
    """Shared import-only form sink: wraps a single form item as ``{taxYear, items:[...]}``."""

    def preprocess_record(self, record: dict, context: dict) -> dict:
        record = dict(record)
        record, _ = _pop_external_id(record)
        if "taxYear" not in record and "TaxYear" in record:
            record["taxYear"] = record.pop("TaxYear")
        if "items" in record:
            return record
        # Allow either a full import payload or a single item with taxYear at the top level.
        tax_year = str(record.pop("taxYear"))
        is_separate = record.pop("isSeparateStateFiling", False)
        item = record.pop("item", None) or record
        return {
            "taxYear": tax_year,
            "isSeparateStateFiling": bool(is_separate),
            "items": [item],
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


class Form1099MISCSink(_FormImportSink):
    name = "Form1099MISC"
    endpoint = "/api/v2/form/importonly/1099misc"
    host_config_key = "misc_base_url"
    default_host = DEFAULT_MISC_URL
