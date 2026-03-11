# Odoo App - Phase 5 Gateway Runtime

Phase 5 delivers a dedicated WebSocket gateway service that:
- authenticates client `ws_ticket` with Odoo,
- subscribes Redis channels,
- forwards events to connected mobile clients.

## Runtime Components

- WebSocket gateway container: `odoo-demo-ws-gateway`
- Redis container: `odoo-demo-redis`
- Odoo backend container: `odoo-demo-app`

Gateway code:
- `/srv/odoo-demo/scripts/realtime_gateway/gateway.py`

End-to-end probe script:
- `/srv/odoo-demo/scripts/realtime_gateway/e2e_probe.py`

## Public Endpoint

- WebSocket URL: `wss://demo.mrk.so/realtime/ws`

Nginx route on VPS proxies:
- `demo.mrk.so/realtime/ws -> 127.0.0.1:8091/ws`

## Required Environment

From `/srv/odoo-demo/.env`:
- `ODOO_REDIS_PASSWORD`
- `ODOO_GATEWAY_SECRET`

From Odoo settings:
- `odoo_app.realtime.ws_url = wss://demo.mrk.so/realtime/ws`
- `odoo_app.realtime.redis_host = redis`
- `odoo_app.realtime.redis_port = 6379`
- `odoo_app.realtime.redis_db = 0`
- `odoo_app.realtime.redis_password = <same as ODOO_REDIS_PASSWORD>`
- `odoo_app.realtime.redis_channel_prefix = prod`

## Health and Validation

1. Gateway ops health:
- `GET /odoo/apps/api/v1/mobile/realtime/health?db=demo`
- Header: `X-Gateway-Secret`

2. Publish probe:
- `POST /odoo/apps/api/v1/mobile/realtime/publish-probe`
- Header: `X-Gateway-Secret`

3. End-to-end websocket probe:
```bash
docker exec \
  -e ODOO_BASE_URL=https://demo.mrk.so \
  -e ODOO_API_PREFIX=/odoo/apps \
  -e E2E_WS_URL=wss://demo.mrk.so/realtime/ws \
  -e GATEWAY_SECRET=mrk-phase2-gateway-secret-change \
  odoo-demo-ws-gateway \
  python /app/e2e_probe.py
```

Expected result:
- `phase5_e2e_status=PASS`

