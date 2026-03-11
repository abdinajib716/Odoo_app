# Odoo App - Phase 7 Remaining MVP Feature APIs

Base URL:
- `https://demo.mrk.so/odoo/apps`

Auth:
- `Authorization: Bearer <access_token>`
- Body or query must include `db`

All endpoints are read-only.

## Sales

- `GET/POST /api/v1/mobile/sales/top-customers`
- `GET/POST /api/v1/mobile/sales/customer-ranking`

## Inventory

- `GET/POST /api/v1/mobile/inventory/purchase-orders`
- `GET/POST /api/v1/mobile/inventory/products`
- `GET/POST /api/v1/mobile/inventory/product-detail` (requires `product_id`)
- `GET/POST /api/v1/mobile/inventory/stock-movements`
- `GET/POST /api/v1/mobile/inventory/low-stock`

## Finance / Reports

- `GET/POST /api/v1/mobile/finance/aged-payables`
- `GET/POST /api/v1/mobile/reports/products`
- `GET/POST /api/v1/mobile/reports/customers`
- `GET/POST /api/v1/mobile/reports/aged-payables` (alias to finance aged payables)

## Compatibility

- Optional modules may not exist in all DBs (`purchase`, `stock`, `sale`).
- API returns safe fallback payloads (`module_available=false` or empty arrays) instead of HTTP 500.
