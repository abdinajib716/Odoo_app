# Odoo Mobile App Client-Safe API Contract

Status: Active
Generated: 2026-03-11
Audience: Mobile client implementation only

## Purpose

This document is the mobile-safe contract for the Odoo companion app MVP.

It intentionally includes:
- endpoints the mobile app can call directly
- request parameters and response expectations relevant to the client
- client behavior rules needed for a correct implementation

It intentionally excludes:
- gateway secrets
- Redis details
- internal runtime topology
- gateway-only operational endpoints
- environment secrets

## Scope

Included phases:
- Phase 1: Auth
- Phase 2: Realtime bootstrap for mobile client
- Phase 3: Delta recovery for mobile client
- Phase 6: Core feature APIs
- Phase 7: Remaining MVP feature APIs

Excluded from client use:
- `POST /api/v1/mobile/realtime/ws-ticket/verify`
- `GET /api/v1/mobile/realtime/health`
- `POST /api/v1/mobile/realtime/publish-probe`
- `GET /api/v1/mobile/realtime/events/recent`

## Base URL

Recommended mobile path style:
- `https://<host>/odoo/apps/api/v1/mobile/...`

Short path aliases also exist in backend:
- `/api/v1/mobile/...`

Client recommendation:
- standardize on one configured base URL in the app
- do not mix both path styles inside the client

## Common Response Envelope

Success:
```json
{
  "success": true,
  "data": {}
}
```

Error:
```json
{
  "success": false,
  "error": {
    "code": "ERROR_CODE",
    "message": "Human readable message"
  }
}
```

## Common Client Rules

- All authenticated endpoints require `Authorization: Bearer <access_token>`.
- All endpoints must include `db` either in query string or JSON body.
- This MVP is read-only.
- Business mode is auto-detected by backend. The client must not ask the user to choose it.
- Date-based endpoints should receive explicit client-selected ranges. Do not rely on backend defaulting to today unless that is the intended UX.
- Optional modules may be missing. The client must handle empty, zero-value, or `module_available=false` fallback responses gracefully.

## 1. Auth

### 1.1 Login

- Method: `POST`
- URL: `/api/v1/mobile/auth/login`
- Auth: none

Request body:
```json
{
  "db": "demo",
  "login": "mobile.monitor",
  "password": "...",
  "company_id": 1,
  "device": {
    "uid": "flutter-device-001",
    "name": "Pixel 8",
    "platform": "android",
    "app_version": "1.0.0"
  }
}
```

Response data keys:
- `access_token`
- `refresh_token`
- `token_type`
- `expires_in`
- `refresh_expires_in`
- `access_expires_at`
- `refresh_expires_at`
- `user`

User object keys:
- `id`
- `name`
- `login`
- `email`
- `lang`
- `tz`
- `company_id`
- `company_name`

Common errors:
- `401 INVALID_CREDENTIALS`
- `403 MFA_REQUIRED`
- `403 FORBIDDEN_COMPANY`
- `403 USER_INACTIVE`
- `404 DB_NOT_FOUND`

### 1.2 Refresh Token

- Method: `POST`
- URL: `/api/v1/mobile/auth/refresh`
- Auth: none

Request body:
```json
{
  "db": "demo",
  "refresh_token": "..."
}
```

Response data keys:
- `access_token`
- `refresh_token`
- `token_type`
- `expires_in`
- `refresh_expires_in`
- `access_expires_at`
- `refresh_expires_at`
- `user`

Common errors:
- `401 INVALID_REFRESH_TOKEN`
- `404 DB_NOT_FOUND`

### 1.3 Me

- Method: `GET`
- URL: `/api/v1/mobile/auth/me?db=<db>`
- Auth: Bearer token

Response data keys:
- `user`
- `session`

Session object keys:
- `device_uid`
- `device_name`
- `platform`
- `app_version`
- `access_expires_at`
- `refresh_expires_at`
- `last_seen_at`

### 1.4 Logout

- Method: `POST`
- URL: `/api/v1/mobile/auth/logout`
- Auth: Bearer token

Request body:
```json
{
  "db": "demo"
}
```

Response data keys:
- `message`

## 2. App Context

### 2.1 App Context

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/app/context`
- Auth: Bearer token

Purpose:
- load business mode and current user/company context after login

Request:
- include `db`

Response data keys:
- `business_mode`
- `business_mode_source`
- `user`
- `read_only`

Notes:
- `business_mode` is currently `pos` or `invoice`
- `business_mode_source` may be `activity` or `forced`
- mobile UI should use this to label the experience, not to expose technical setup details

## 3. Realtime Client Endpoints

### 3.1 Realtime Bootstrap

- Method: `POST`
- URL: `/api/v1/mobile/realtime/bootstrap`
- Auth: Bearer token

Request body:
```json
{
  "db": "demo"
}
```

Response data keys:
- `provider`
- `ws_url`
- `auth`
- `channels`
- `heartbeat_seconds`
- `reconnect_policy`
- `user_id`
- `company_id`

`auth` keys:
- `type`
- `ws_ticket`
- `ws_ticket_expires_in`
- `ws_ticket_expires_at`

Use:
- initial WebSocket setup in foreground

### 3.2 Issue New WebSocket Ticket

- Method: `POST`
- URL: `/api/v1/mobile/realtime/ws-ticket`
- Auth: Bearer token

Request body:
```json
{
  "db": "demo"
}
```

Response data keys:
- `auth.type`
- `auth.ws_ticket`
- `auth.ws_ticket_expires_in`
- `auth.ws_ticket_expires_at`

Use:
- reconnect or refresh WebSocket authentication

### 3.3 Delta Recovery

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/realtime/delta`
- Auth: Bearer token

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

Response data keys:
- `events`
- `next_since_event_id`
- `count`

Rules:
- events are sorted ascending by `event_id`
- `limit` max is `500`
- client should persist `last_event_id`
- use this for reconnect and missed-update recovery

Event payload common keys:
- `event_id`
- `timestamp`
- `db`
- `company_id`
- `model`
- `record_id`
- `event_type`
- `changed_fields`
- `summary`

Current business event models may include:
- `pos.order`
- `account.move`
- `stock.quant`
- `sale.order`
- `purchase.order`

## 4. Dashboard and Home Data

### 4.1 Dashboard Summary

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/dashboard/summary`
- Auth: Bearer token

Inputs:
- `db`
- `date_from` optional, `YYYY-MM-DD`
- `date_to` optional, `YYYY-MM-DD`

Response data keys:
- `business_mode`
- `business_mode_source`
- `date_from`
- `date_to`
- `today_sales`
- `outstanding_invoices`
- `purchases_this_month`
- `stock_on_hand`
- `low_stock_count`
- `expenses_paid`
- `cash_flow.cash_in`
- `cash_flow.cash_out`
- `gross_margin`

Client notes:
- `gross_margin` may be `null`
- treat `null` as unavailable, not as zero

### 4.2 Sales Top Products

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/sales/top-products`
- Auth: Bearer token

Inputs:
- `db`
- `date_from`
- `date_to`
- `limit` optional

Response data keys:
- `business_mode`
- `items`
- `count`

Item keys:
- `product_id`
- `product_name`
- `quantity`
- `amount`

### 4.3 Sales Top Customers

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/sales/top-customers`
- Auth: Bearer token

Inputs:
- `db`
- `date_from`
- `date_to`
- `limit` optional

Response data keys:
- `business_mode`
- `items`
- `count`

Item keys:
- `partner_id`
- `partner_name`
- `total`
- `count`

### 4.4 Inventory Low Stock

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/inventory/low-stock`
- Auth: Bearer token

Inputs:
- `db`
- `threshold` optional
- `limit` optional

Response data keys:
- `module_available`
- `threshold`
- `records`
- `count`

Record keys:
- `product_id`
- `product_name`
- `qty_on_hand`

## 5. Activity Data

There is no dedicated unified activity-feed endpoint in the current backend.

The mobile `Operational Activity` screen must be composed from these endpoints:
- `GET /api/v1/mobile/sales/list`
- `GET /api/v1/mobile/inventory/stock-movements`
- `GET /api/v1/mobile/inventory/purchase-orders`

### 5.1 Sales List

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/sales/list`
- Auth: Bearer token

Inputs:
- `db`
- `date_from`
- `date_to`
- `limit` optional
- `offset` optional

Response data keys:
- `business_mode`
- `date_from`
- `date_to`
- `limit`
- `offset`
- `records`
- `count`

POS-mode sale record keys:
- `id`
- `name`
- `date`
- `customer`
- `state`
- `total`

Invoice-mode sale record keys:
- `id`
- `name`
- `date`
- `customer`
- `state`
- `payment_state`
- `total`

Client note:
- no dedicated sale-detail endpoint exists in MVP
- use this payload for lightweight quick-detail sheets only

### 5.2 Inventory Stock Movements

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/inventory/stock-movements`
- Auth: Bearer token

Inputs:
- `db`
- `date_from`
- `date_to`
- `movement_type` optional: `all`, `incoming`, `outgoing`, `internal`
- `product_id` optional
- `limit` optional
- `offset` optional

Response data keys:
- `module_available`
- `movement_type`
- `limit`
- `offset`
- `records`
- `count`

Record keys:
- `id`
- `date`
- `product_id`
- `product_name`
- `qty_done`
- `direction`
- `source`
- `destination`
- `reference`

### 5.3 Inventory Purchase Orders

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/inventory/purchase-orders`
- Auth: Bearer token

Inputs:
- `db`
- `date_from`
- `date_to`
- `status` optional
- `limit` optional
- `offset` optional

Response data keys:
- `module_available`
- `date_from`
- `date_to`
- `limit`
- `offset`
- `records`
- `count`

Record keys:
- `id`
- `name`
- `vendor`
- `state`
- `invoice_status`
- `date_order`
- `amount_total`
- `bills.count`
- `bills.paid`
- `bills.unpaid`
- `bills.status`

## 6. Inventory Data

### 6.1 Inventory Overview

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/inventory/overview`
- Auth: Bearer token

Inputs:
- `db`

Response data keys:
- `stock_on_hand`
- `low_stock_count`
- `purchase_orders_this_month`
- `purchase_orders_amount_this_month`

Client note:
- this endpoint currently returns numeric values only
- it does not include `module_available`
- do not assume that zero values always mean the module is unavailable

### 6.2 Inventory Products

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/inventory/products`
- Auth: Bearer token

Inputs:
- `db`
- `limit` optional
- `offset` optional
- `search` optional
- `threshold` optional
- `low_only` optional

Response data keys:
- `module_available`
- `limit`
- `offset`
- `threshold`
- `low_only`
- `records`
- `count`
- `total`

Record keys:
- `product_id`
- `name`
- `default_code`
- `qty_on_hand`
- `qty_reserved`
- `qty_available`
- `low_stock`

### 6.3 Inventory Product Detail

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/inventory/product-detail`
- Auth: Bearer token

Inputs:
- `db`
- `product_id` required
- `move_limit` optional
- `threshold` optional

Response data keys:
- `module_available`
- `product`
- `qty_on_hand`
- `incoming_qty`
- `outgoing_qty`
- `low_stock`
- `movement_history`
- `movement_count`

Product keys:
- `id`
- `name`
- `default_code`

Movement history item keys:
- `id`
- `date`
- `direction`
- `qty_done`
- `source`
- `destination`
- `reference`

## 7. Reports Data

### 7.1 Sales Daily Report

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/reports/sales-daily`
- Auth: Bearer token

Inputs:
- `db`
- `date_from`
- `date_to`

Response data keys:
- `business_mode`
- `date_from`
- `date_to`
- `points`
- `count`

Point keys:
- `date`
- `total`

Client rule:
- backend auto-caps requested range to 92 days
- client should also enforce or communicate that rule before request

### 7.2 Reports Products

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/reports/products`
- Auth: Bearer token

Inputs:
- `db`
- `date_from`
- `date_to`
- `top_limit` optional
- `least_limit` optional

Response data keys:
- `business_mode`
- `top_selling`
- `least_selling`

Item keys:
- `product_id`
- `product_name`
- `quantity`
- `amount`

### 7.3 Reports Customers

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/reports/customers`
- Auth: Bearer token

Inputs:
- `db`
- `date_from`
- `date_to`
- `limit` optional

Response data keys:
- `business_mode`
- `top_customers`
- `outstanding_by_customer`

Top customer item keys:
- `partner_id`
- `partner_name`
- `total`
- `count`

Outstanding item keys:
- `partner_id`
- `partner_name`
- `residual`

### 7.4 Reports Aged Payables

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/reports/aged-payables`
- Auth: Bearer token

Behavior:
- alias of finance aged payables

## 8. Finance Data

### 8.1 Finance Aged Payables

- Method: `GET` or `POST`
- URL: `/api/v1/mobile/finance/aged-payables`
- Auth: Bearer token

Inputs:
- `db`
- `limit` optional
- `as_of` optional, `YYYY-MM-DD`

Response data keys:
- `module_available`
- `as_of`
- `total_outstanding`
- `buckets`
- `top_vendors`
- `records`
- `count`

Bucket keys:
- `current`
- `1_30`
- `31_60`
- `61_90`
- `90_plus`

Top vendor item keys:
- `vendor_id`
- `vendor_name`
- `residual`

Record keys:
- `invoice_id`
- `invoice`
- `vendor_id`
- `vendor_name`
- `invoice_date`
- `due_date`
- `days_overdue`
- `residual`
- `bucket`
- `payment_state`

## 9. Pagination and Range Notes

Pagination behavior today:
- list endpoints accept `limit` and `offset`
- many responses return `count` as the number of records in the current payload
- do not assume `count` is the total number of matching rows across all pages

Practical client rule:
- use load-more UX
- if returned rows are fewer than requested `limit`, assume the end of the list

## 10. Screen Mapping Guidance

Recommended screen-to-endpoint mapping:
- Splash / bootstrap: `auth/me`, `app/context`
- Login: `auth/login`
- Home: `dashboard/summary` + optional preview endpoints
- Operational Activity: `sales/list`, `inventory/stock-movements`, `inventory/purchase-orders`
- Profile: `app/context`, `auth/me`, `auth/logout`
- Sales screens: sales endpoints
- Inventory screens: inventory endpoints
- Reports screens: reports endpoints
- Finance screen: `finance/aged-payables`
- Realtime foreground sync: `realtime/bootstrap`, `realtime/ws-ticket`, `realtime/delta`

## 11. Do Not Use From Mobile Client

The mobile client must not call or embed:
- `X-Gateway-Secret`
- gateway verification endpoints
- Redis connection settings
- health or probe endpoints
- server runtime secrets or environment values

The WebSocket gateway itself uses secrets server-side. The mobile app should only consume:
- `ws_url`
- `ws_ticket`
- reconnect policy
- delta recovery endpoint

## 12. Final Implementation Summary

This contract is safe for mobile implementation because it:
- excludes secrets and operational internals
- keeps only mobile-consumable routes
- reflects current backend behavior
- preserves the approved UX rule that `Activity` is a section-based operational screen, not a unified feed
