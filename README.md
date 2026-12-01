# target-tax1099

Hotglue Singer target for the [Tax1099](https://www.tax1099.com) sandbox API.

Creates payers and **import-only** draft 1099-NEC / 1099-MISC forms. Production
filing, payment, and IRS transmit endpoints are refused.

## Streams

| Stream | Endpoint |
|--------|----------|
| `Payer` | `POST /api/v1/payer/save` |
| `Form1099NEC` | `POST /api/v2/form/importonly/1099nec` |
| `Form1099MISC` | `POST /api/v2/form/importonly/1099misc` |

## Config

- `username` / `login`, `password`, `app_key` — or a pre-issued `session_id`
- `environment` — must be `sandbox`

## Local run

```bash
uv venv --python 3.10 --seed .venv
uv pip install --python .venv/bin/python -e .
mkdir -p .secrets
# write sandbox config to .secrets/config.json (gitignored)
.venv/bin/target-tax1099 --config .secrets/config.json < sample.singer
```
