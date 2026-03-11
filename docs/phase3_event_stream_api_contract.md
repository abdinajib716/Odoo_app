# Odoo App - Phase 3 Event Stream Contract

Base URL:
- `https://demo.mrk.so/odoo/apps`

Phase 3 scope:
- Publish business-change events to Redis for WebSocket gateway delivery.
- Persist events in Odoo for reliability and missed-update recovery.
- Provide mobile delta endpoint for reconnect sync.

## Admin Setup (No Hardcode)

Configure from:
- Settings -> General Settings -> Odoo App Mobile API

Best-practice baseline:
- Keep `Gateway Shared Secret` long and random, rotate regularly.
- Set `Redis Host` to a private network hostname/IP reachable from the Odoo container.
- Use Redis auth (`Redis Password`) and a non-empty channel prefix per environment.
- Keep WS ticket TTL short (for example `60-180` seconds).
- Keep event retention based on mobile reconnect window (for example `7-14` days).

## Event Sources (Current)

- `pos.order`
- `account.move` (invoice/vendor bill types)
- `stock.quant`
- `sale.order`

## Redis Publish Channels

Base:
- `company:{company_id}`

Scoped:
- `company:{company_id}:sales`
- `company:{company_id}:inventory`
- `company:{company_id}:finance`

Optional prefix:
- Configure `odoo_app.realtime.redis_channel_prefix` to publish as:
- `{prefix}:company:{company_id}:sales` (and similar)

## Event Payload Shape

```json
{
  "event_id": 1204,
  "timestamp": "2026-03-01 16:10:00",
  "db": "demo",
  "company_id": 1,
  "model": "account.move",
  "record_id": 987,
  "event_type": "invoice_updated",
  "changed_fields": ["payment_state", "state"],
  "summary": {
    "name": "INV/2026/0031",
    "state": "posted",
    "move_type": "out_invoice",
    "payment_state": "in_payment",
    "amount_total": 500.0,
    "amount_residual": 200.0
  }
}
```

## Delta Sync Endpoint

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/realtime/delta`
- Auth: `Authorization: Bearer ACCESS_TOKEN`

GET query example:
- `/api/v1/mobile/realtime/delta?db=demo&since_event_id=1200&limit=100`

POST body example:
```json
{
  "db": "demo",
  "since_event_id": 1200,
  "limit": 100
}
```

Success response:
```json
{
  "success": true,
  "data": {
    "events": [],
    "next_since_event_id": 1200,
    "count": 0
  }
}
```

Rules:
- Events are returned sorted ascending by `event_id`.
- `limit` max is `500`.
- Company isolation is enforced using mobile session company.

## Required Redis Params

- `odoo_app.realtime.redis_host` default `127.0.0.1`
- `odoo_app.realtime.redis_port` default `6379`
- `odoo_app.realtime.redis_db` default `0`
- `odoo_app.realtime.redis_password` default empty
- `odoo_app.realtime.redis_timeout_seconds` default `1.0`

## Reliability Params

- `odoo_app.realtime.event_retention_days` default `7`
- Cron: republish failed events every minute
- Cron: cleanup old events daily
