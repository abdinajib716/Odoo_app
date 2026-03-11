# Odoo App - Phase 4 Gateway Ops Contract

Base URL:
- `https://demo.mrk.so/odoo/apps`

Purpose:
- Operational checks for dedicated WebSocket gateway.
- Validate Redis connectivity and publish flow from Odoo.
- Inspect recent event delivery status.

Security:
- All endpoints in this phase require:
- Header `X-Gateway-Secret: <gateway secret>`

## 1) Realtime Health

- Method: `GET`
- URL: `/api/v1/mobile/realtime/health?db=demo`

Success response:
```json
{
  "success": true,
  "data": {
    "redis": {
      "ok": true,
      "host": "redis",
      "port": 6379,
      "db": 0
    },
    "metrics": {
      "events_total": 25,
      "events_pending": 0,
      "mobile_sessions_active": 3,
      "ws_tickets_active": 1
    }
  }
}
```

## 2) Publish Probe Event

- Method: `POST`
- URL: `/api/v1/mobile/realtime/publish-probe`
- Body:
```json
{
  "db": "demo",
  "message": "phase4 manual probe"
}
```

Success response:
```json
{
  "success": true,
  "data": {
    "event_id": 88,
    "published_to_redis": true,
    "publish_error": "",
    "channels": [
      "prod:company:1",
      "prod:company:1:alerts"
    ]
  }
}
```

## 3) Recent Events

- Method: `GET`
- URL: `/api/v1/mobile/realtime/events/recent?db=demo&limit=20`

Success response:
```json
{
  "success": true,
  "data": {
    "events": [],
    "count": 0
  }
}
```

Recommended usage sequence:
1. Call `/realtime/health`.
2. Call `/realtime/publish-probe`.
3. Call `/realtime/events/recent` and confirm the probe event appears with `published_to_redis=true`.

