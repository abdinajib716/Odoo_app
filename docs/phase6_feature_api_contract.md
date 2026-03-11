# Odoo App - Phase 6 MVP Feature APIs

Base URL:
- `https://demo.mrk.so/odoo/apps`

Auth:
- `Authorization: Bearer <access_token>`
- Body or query must include `db` (example: `demo`)

All endpoints are read-only.

Compatibility notes:
- If optional modules are not installed (example: `purchase`, `stock`, `sale`), related KPIs return `0`/`null` instead of failing.
- Sales daily report is capped to max 92 days and aggregated by date server-side.

## 1) App Context

- `GET/POST /api/v1/mobile/app/context`
- Returns user/company context + detected business mode.

## 2) Dashboard Summary

- `GET/POST /api/v1/mobile/dashboard/summary`
- Inputs:
- `date_from` (`YYYY-MM-DD`, optional)
- `date_to` (`YYYY-MM-DD`, optional)
- Outputs:
- `today_sales`
- `outstanding_invoices`
- `purchases_this_month`
- `stock_on_hand`
- `low_stock_count`
- `expenses_paid`
- `cash_flow.cash_in`
- `cash_flow.cash_out`
- `gross_margin` (if available)

## 3) Sales List

- `GET/POST /api/v1/mobile/sales/list`
- Inputs:
- `date_from`, `date_to`
- `limit` (default 50, max 200)
- `offset` (default 0)

## 4) Top Products

- `GET/POST /api/v1/mobile/sales/top-products`
- Inputs:
- `date_from`, `date_to`
- `limit` (default 10, max 50)

## 5) Inventory Overview

- `GET/POST /api/v1/mobile/inventory/overview`
- Outputs:
- `stock_on_hand`
- `low_stock_count`
- `purchase_orders_this_month`
- `purchase_orders_amount_this_month`

## 6) Sales Daily Report

- `GET/POST /api/v1/mobile/reports/sales-daily`
- Inputs:
- `date_from`, `date_to`
- Max range auto-capped to 92 days for performance.
