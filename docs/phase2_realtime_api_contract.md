# Odoo App - Phase 2 Realtime API Contract

Base URL:
- `https://demo.mrk.so/odoo/apps`

Auth model:
- Mobile app authenticates with Phase 1 access token.
- Gateway authenticates to verify WS tickets using `X-Gateway-Secret`.

## 1) Realtime Bootstrap

- Method: `POST`
- URL: `/api/v1/mobile/realtime/bootstrap`
- Headers:
- `Content-Type: application/json`
- `Authorization: Bearer ACCESS_TOKEN`

Request payload:
```json
{
  "db": "demo"
}
```

Success response:
```json
{
  "success": true,
  "data": {
    "provider": "dedicated_websocket_gateway",
    "ws_url": "wss://demo.mrk.so/realtime/ws",
    "auth": {
      "type": "ws_ticket",
      "ws_ticket": "TICKET_VALUE",
      "ws_ticket_expires_in": 120,
      "ws_ticket_expires_at": "2026-03-01 15:30:00"
    },
    "channels": [
      "company:1",
      "company:1:sales",
      "company:1:inventory",
      "company:1:finance",
      "user:7",
      "user:7:alerts"
    ],
    "heartbeat_seconds": 30,
    "reconnect_policy": {
      "min_ms": 1000,
      "max_ms": 15000,
      "jitter": true
    },
    "user_id": 7,
    "company_id": 1
  }
}
```

## 2) Issue New WebSocket Ticket

- Method: `POST`
- URL: `/api/v1/mobile/realtime/ws-ticket`
- Headers:
- `Content-Type: application/json`
- `Authorization: Bearer ACCESS_TOKEN`

Request payload:
```json
{
  "db": "demo"
}
```

Success response:
```json
{
  "success": true,
  "data": {
    "auth": {
      "type": "ws_ticket",
      "ws_ticket": "TICKET_VALUE",
      "ws_ticket_expires_in": 120,
      "ws_ticket_expires_at": "2026-03-01 15:32:00"
    }
  }
}
```

## 3) Gateway Verify WebSocket Ticket

- Method: `POST`
- URL: `/api/v1/mobile/realtime/ws-ticket/verify`
- Headers:
- `Content-Type: application/json`
- `X-Gateway-Secret: <gateway secret>`

Request payload:
```json
{
  "db": "demo",
  "ws_ticket": "TICKET_VALUE",
  "consume": true
}
```

Success response:
```json
{
  "success": true,
  "data": {
    "ticket_id": 41,
    "mobile_session_id": 12,
    "user_id": 7,
    "company_id": 1,
    "channels": [
      "company:1",
      "company:1:sales",
      "company:1:inventory",
      "company:1:finance",
      "user:7",
      "user:7:alerts"
    ],
    "issued_at": "2026-03-01 15:28:00",
    "expires_at": "2026-03-01 15:30:00",
    "used_at": "2026-03-01 15:28:10"
  }
}
```

## Required Config Params

Set in Odoo System Parameters:
- `odoo_app.realtime.ws_url`
- `odoo_app.realtime.gateway_secret`

Optional tuning:
- `odoo_app.realtime.ws_ticket_ttl_seconds` (default `120`)
- `odoo_app.realtime.heartbeat_seconds` (default `30`)
- `odoo_app.realtime.reconnect_min_ms` (default `1000`)
- `odoo_app.realtime.reconnect_max_ms` (default `15000`)

