# -*- coding: utf-8 -*-
from contextlib import ExitStack
from datetime import date, datetime, time, timedelta
from collections import defaultdict

from odoo import fields, http
from odoo.http import request

from .auth_controller import OdooAppAuthController


class OdooAppFeatureController(OdooAppAuthController):
    """MVP read-only business feature APIs for dashboard, sales, inventory, reports."""

    def _has_model(self, env, model_name):
        return bool(env.registry.models.get(model_name))

    def _int_param(self, raw, default_value, min_value=0, max_value=None):
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = default_value
        value = max(value, min_value)
        if max_value is not None:
            value = min(value, max_value)
        return value

    def _bool_param(self, raw, default=False):
        if raw is None:
            return default
        if isinstance(raw, bool):
            return raw
        return str(raw).strip().lower() in ("1", "true", "yes", "y", "on")

    def _float_param(self, raw, default_value=0.0):
        try:
            return float(raw)
        except (TypeError, ValueError):
            return float(default_value)

    def _float_sum(self, env, model, domain, sum_field):
        if not self._has_model(env, model):
            return 0.0
        rows = env[model].sudo().read_group(domain, [f"{sum_field}:sum"], [])
        if not rows:
            return 0.0
        return float(rows[0].get(f"{sum_field}_sum") or 0.0)

    def _safe_search_count(self, env, model, domain):
        if not self._has_model(env, model):
            return 0
        return int(env[model].sudo().search_count(domain))

    def _low_stock_product_count(self, env, company_id, threshold=0.0):
        if not self._has_model(env, "stock.quant"):
            return 0
        rows = env["stock.quant"].sudo().read_group(
            [
                ("company_id", "=", company_id),
                ("location_id.usage", "=", "internal"),
                ("product_id", "!=", False),
            ],
            ["product_id", "quantity:sum"],
            ["product_id"],
        )
        return sum(1 for row in rows if float(row.get("quantity_sum") or 0.0) <= threshold)

    def _to_date_key(self, value):
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, str) and value:
            return value[:10]
        return False

    def _parse_date(self, raw_value, fallback):
        if not raw_value:
            return fallback
        if isinstance(raw_value, date):
            return raw_value
        try:
            return datetime.strptime(str(raw_value), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            return fallback

    def _date_range(self, body):
        today = date.today()
        date_from = self._parse_date(
            (body or {}).get("date_from") or request.params.get("date_from"),
            today,
        )
        date_to = self._parse_date(
            (body or {}).get("date_to") or request.params.get("date_to"),
            today,
        )
        if date_from > date_to:
            date_from, date_to = date_to, date_from
        dt_from = datetime.combine(date_from, time.min)
        dt_to = datetime.combine(date_to, time.max)
        return date_from, date_to, fields.Datetime.to_string(dt_from), fields.Datetime.to_string(dt_to)

    def _this_month_range(self):
        today = date.today()
        first = today.replace(day=1)
        return first, today

    def _require_mobile_session(self, env):
        access_token = self._extract_bearer()
        if not access_token:
            return None, self._error(
                "UNAUTHORIZED",
                "Bearer access token is required.",
                status=401,
            )
        session = env["odoo_app.mobile_session"].sudo().get_valid_access_session(
            access_token
        )
        if not session:
            return None, self._error(
                "INVALID_ACCESS_TOKEN",
                "Access token is invalid or expired.",
                status=401,
            )
        return session, None

    def _detect_business_mode(self, env, company_id):
        forced_mode = request.params.get("business_mode")
        if forced_mode in ("pos", "invoice"):
            return forced_mode, "forced"

        pos_installed = bool(
            env["ir.module.module"]
            .sudo()
            .search_count([("name", "=", "point_of_sale"), ("state", "=", "installed")])
        )
        invoice_installed = bool(
            env["ir.module.module"]
            .sudo()
            .search_count([("name", "=", "account"), ("state", "=", "installed")])
        )
        pos_count = 0
        invoice_count = 0

        if pos_installed:
            pos_count = env["pos.order"].sudo().search_count(
                [
                    ("company_id", "=", company_id),
                    ("state", "in", ["paid", "done", "invoiced"]),
                ]
            )
        if invoice_installed:
            invoice_count = env["account.move"].sudo().search_count(
                [
                    ("company_id", "=", company_id),
                    ("state", "=", "posted"),
                    ("move_type", "in", ["out_invoice", "out_refund"]),
                ]
            )

        if pos_installed and pos_count >= invoice_count and pos_count > 0:
            return "pos", "activity"
        return "invoice", "activity"

    def _sales_domain(self, company_id, mode, dt_from, dt_to):
        if mode == "pos":
            return [
                ("company_id", "=", company_id),
                ("date_order", ">=", dt_from),
                ("date_order", "<=", dt_to),
                ("state", "in", ["paid", "done", "invoiced"]),
            ]
        return [
            ("company_id", "=", company_id),
            ("state", "=", "posted"),
            ("move_type", "in", ["out_invoice", "out_refund"]),
            ("invoice_date", ">=", dt_from[:10]),
            ("invoice_date", "<=", dt_to[:10]),
        ]

    def _sales_customer_groups(self, env, company_id, mode, dt_from, dt_to):
        items = []
        if mode == "pos":
            if not self._has_model(env, "pos.order"):
                return items
            rows = env["pos.order"].sudo().read_group(
                self._sales_domain(company_id, mode, dt_from, dt_to),
                ["partner_id", "amount_total:sum", "id:count"],
                ["partner_id"],
            )
            for row in rows:
                partner = row.get("partner_id") or False
                items.append(
                    {
                        "partner_id": partner[0] if partner else False,
                        "partner_name": partner[1] if partner else "Walk-in Customer",
                        "total": float(row.get("amount_total_sum") or 0.0),
                        "count": int(row.get("id_count") or row.get("__count") or 0),
                    }
                )
            return items

        if not self._has_model(env, "account.move"):
            return items
        rows = env["account.move"].sudo().read_group(
            self._sales_domain(company_id, mode, dt_from, dt_to),
            ["partner_id", "amount_total_signed:sum", "id:count"],
            ["partner_id"],
        )
        for row in rows:
            partner = row.get("partner_id") or False
            items.append(
                {
                    "partner_id": partner[0] if partner else False,
                    "partner_name": partner[1] if partner else "Unknown",
                    "total": float(row.get("amount_total_signed_sum") or 0.0),
                    "count": int(row.get("id_count") or row.get("__count") or 0),
                }
            )
        return items

    def _sales_product_groups(self, env, company_id, mode, dt_from, dt_to):
        items = []
        if mode == "pos":
            if not self._has_model(env, "pos.order.line"):
                return items
            rows = env["pos.order.line"].sudo().read_group(
                [
                    ("order_id.company_id", "=", company_id),
                    ("order_id.date_order", ">=", dt_from),
                    ("order_id.date_order", "<=", dt_to),
                    ("order_id.state", "in", ["paid", "done", "invoiced"]),
                ],
                ["product_id", "qty:sum", "price_subtotal_incl:sum"],
                ["product_id"],
            )
            for row in rows:
                product = row.get("product_id") or False
                items.append(
                    {
                        "product_id": product[0] if product else False,
                        "product_name": product[1] if product else "",
                        "quantity": float(row.get("qty_sum") or 0.0),
                        "amount": float(row.get("price_subtotal_incl_sum") or 0.0),
                    }
                )
            return items

        if not self._has_model(env, "account.move.line"):
            return items
        rows = env["account.move.line"].sudo().read_group(
            [
                ("company_id", "=", company_id),
                ("display_type", "=", False),
                ("product_id", "!=", False),
                ("move_id.state", "=", "posted"),
                ("move_id.move_type", "in", ["out_invoice", "out_refund"]),
                ("move_id.invoice_date", ">=", dt_from[:10]),
                ("move_id.invoice_date", "<=", dt_to[:10]),
            ],
            ["product_id", "quantity:sum", "price_subtotal:sum"],
            ["product_id"],
        )
        for row in rows:
            product = row.get("product_id") or False
            items.append(
                {
                    "product_id": product[0] if product else False,
                    "product_name": product[1] if product else "",
                    "quantity": float(row.get("quantity_sum") or 0.0),
                    "amount": float(row.get("price_subtotal_sum") or 0.0),
                }
            )
        return items

    @http.route(
        ["/api/v1/mobile/app/context", "/odoo/apps/api/v1/mobile/app/context"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def app_context(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            mode, source = self._detect_business_mode(env, session.company_id.id)
            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "business_mode": mode,
                        "business_mode_source": source,
                        "user": self._serialize_user(session.user_id.sudo(), session.company_id.sudo()),
                        "read_only": True,
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/sales/top-customers", "/odoo/apps/api/v1/mobile/sales/top-customers"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def sales_top_customers(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        _date_from, _date_to, dt_from, dt_to = self._date_range(body)
        raw_limit = (body or {}).get("limit") or request.params.get("limit")
        limit = self._int_param(raw_limit, default_value=10, min_value=1, max_value=100)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            company_id = session.company_id.id
            mode, _source = self._detect_business_mode(env, company_id)
            items = self._sales_customer_groups(env, company_id, mode, dt_from, dt_to)
            items.sort(key=lambda item: item["total"], reverse=True)
            payload = [
                {
                    "partner_id": item["partner_id"],
                    "partner_name": item["partner_name"],
                    "total": round(float(item["total"]), 2),
                    "count": int(item["count"]),
                }
                for item in items[:limit]
            ]
            return self._json_response(
                {"success": True, "data": {"business_mode": mode, "items": payload, "count": len(payload)}},
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/sales/customer-ranking", "/odoo/apps/api/v1/mobile/sales/customer-ranking"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def sales_customer_ranking(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        _date_from, _date_to, dt_from, dt_to = self._date_range(body)
        raw_limit = (body or {}).get("limit") or request.params.get("limit")
        limit = self._int_param(raw_limit, default_value=5, min_value=1, max_value=50)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            company_id = session.company_id.id
            mode, _source = self._detect_business_mode(env, company_id)
            groups = self._sales_customer_groups(env, company_id, mode, dt_from, dt_to)
            groups_desc = sorted(groups, key=lambda item: item["total"], reverse=True)
            groups_asc = sorted(groups, key=lambda item: item["total"])
            top_items = [
                {
                    "partner_id": item["partner_id"],
                    "partner_name": item["partner_name"],
                    "total": round(float(item["total"]), 2),
                    "count": int(item["count"]),
                }
                for item in groups_desc[:limit]
            ]
            least_items = [
                {
                    "partner_id": item["partner_id"],
                    "partner_name": item["partner_name"],
                    "total": round(float(item["total"]), 2),
                    "count": int(item["count"]),
                }
                for item in groups_asc[:limit]
            ]
            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "business_mode": mode,
                        "top_customers": top_items,
                        "least_customers": least_items,
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/inventory/purchase-orders", "/odoo/apps/api/v1/mobile/inventory/purchase-orders"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def inventory_purchase_orders(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        date_from, date_to, dt_from, dt_to = self._date_range(body)
        raw_limit = (body or {}).get("limit") or request.params.get("limit")
        raw_offset = (body or {}).get("offset") or request.params.get("offset")
        status_filter = (body or {}).get("status") or request.params.get("status")
        limit = self._int_param(raw_limit, default_value=30, min_value=1, max_value=200)
        offset = self._int_param(raw_offset, default_value=0, min_value=0)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            if not self._has_model(env, "purchase.order"):
                return self._json_response(
                    {
                        "success": True,
                        "data": {
                            "module_available": False,
                            "records": [],
                            "count": 0,
                        },
                    },
                    status=200,
                )

            company_id = session.company_id.id
            domain = [
                ("company_id", "=", company_id),
                ("date_order", ">=", dt_from),
                ("date_order", "<=", dt_to),
            ]
            if status_filter:
                domain.append(("state", "=", status_filter))

            records = env["purchase.order"].sudo().search(
                domain,
                order="date_order desc,id desc",
                limit=limit,
                offset=offset,
            )
            payload = []
            for rec in records:
                bill_count = 0
                bill_paid_count = 0
                bill_unpaid_count = 0
                bill_status = "no_bill"
                if "invoice_ids" in rec._fields and self._has_model(env, "account.move"):
                    bills = rec.invoice_ids.filtered(lambda inv: inv.move_type in ("in_invoice", "in_refund"))
                    bill_count = len(bills)
                    bill_paid_count = len(bills.filtered(lambda inv: inv.payment_state == "paid"))
                    bill_unpaid_count = max(bill_count - bill_paid_count, 0)
                    if bill_count:
                        if bill_paid_count == bill_count:
                            bill_status = "paid"
                        elif bill_paid_count == 0:
                            bill_status = "unpaid"
                        else:
                            bill_status = "partial"

                payload.append(
                    {
                        "id": rec.id,
                        "name": rec.name,
                        "vendor": rec.partner_id.name or "",
                        "state": rec.state,
                        "invoice_status": rec.invoice_status,
                        "date_order": rec.date_order,
                        "amount_total": round(float(rec.amount_total or 0.0), 2),
                        "bills": {
                            "count": bill_count,
                            "paid": bill_paid_count,
                            "unpaid": bill_unpaid_count,
                            "status": bill_status,
                        },
                    }
                )

            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "module_available": True,
                        "date_from": fields.Date.to_string(date_from),
                        "date_to": fields.Date.to_string(date_to),
                        "limit": limit,
                        "offset": offset,
                        "records": payload,
                        "count": len(payload),
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/inventory/products", "/odoo/apps/api/v1/mobile/inventory/products"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def inventory_products(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        raw_limit = (body or {}).get("limit") or request.params.get("limit")
        raw_offset = (body or {}).get("offset") or request.params.get("offset")
        low_only_raw = (body or {}).get("low_only")
        if low_only_raw is None:
            low_only_raw = request.params.get("low_only")
        search_term = ((body or {}).get("search") or request.params.get("search") or "").strip().lower()
        threshold_raw = (body or {}).get("threshold")
        if threshold_raw is None:
            threshold_raw = request.params.get("threshold")
        threshold = self._float_param(threshold_raw, default_value=0.0)
        low_only = self._bool_param(low_only_raw, default=False)
        limit = self._int_param(raw_limit, default_value=50, min_value=1, max_value=200)
        offset = self._int_param(raw_offset, default_value=0, min_value=0)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            if not self._has_model(env, "stock.quant"):
                return self._json_response(
                    {"success": True, "data": {"module_available": False, "records": [], "count": 0}},
                    status=200,
                )

            company_id = session.company_id.id
            quant_fields = ["product_id", "quantity:sum"]
            reserved_field = None
            if "reserved_quantity" in env["stock.quant"]._fields:
                quant_fields.append("reserved_quantity:sum")
                reserved_field = "reserved_quantity_sum"

            rows = env["stock.quant"].sudo().read_group(
                [
                    ("company_id", "=", company_id),
                    ("location_id.usage", "=", "internal"),
                    ("product_id", "!=", False),
                ],
                quant_fields,
                ["product_id"],
                limit=2000,
            )

            product_ids = [row["product_id"][0] for row in rows if row.get("product_id")]
            products = env["product.product"].sudo().browse(product_ids)
            product_map = {product.id: product for product in products}

            all_items = []
            for row in rows:
                if not row.get("product_id"):
                    continue
                product_id, product_name = row["product_id"]
                product = product_map.get(product_id)
                default_code = (product.default_code if product else "") or ""
                qty = float(row.get("quantity_sum") or 0.0)
                reserved_qty = float(row.get(reserved_field) or 0.0) if reserved_field else 0.0
                available_qty = qty - reserved_qty
                low_stock = qty <= threshold
                if low_only and not low_stock:
                    continue
                if search_term and search_term not in (product_name or "").lower() and search_term not in default_code.lower():
                    continue

                all_items.append(
                    {
                        "product_id": product_id,
                        "name": product_name or "",
                        "default_code": default_code,
                        "qty_on_hand": round(qty, 2),
                        "qty_reserved": round(reserved_qty, 2),
                        "qty_available": round(available_qty, 2),
                        "low_stock": low_stock,
                    }
                )

            all_items.sort(key=lambda item: item["qty_on_hand"])
            payload = all_items[offset : offset + limit]
            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "module_available": True,
                        "limit": limit,
                        "offset": offset,
                        "threshold": threshold,
                        "low_only": low_only,
                        "records": payload,
                        "count": len(payload),
                        "total": len(all_items),
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/inventory/product-detail", "/odoo/apps/api/v1/mobile/inventory/product-detail"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def inventory_product_detail(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        raw_product_id = (body or {}).get("product_id")
        if raw_product_id is None:
            raw_product_id = request.params.get("product_id")
        raw_limit = (body or {}).get("move_limit")
        if raw_limit is None:
            raw_limit = request.params.get("move_limit")
        move_limit = self._int_param(raw_limit, default_value=20, min_value=1, max_value=100)
        threshold_raw = (body or {}).get("threshold")
        if threshold_raw is None:
            threshold_raw = request.params.get("threshold")
        threshold = self._float_param(threshold_raw, default_value=0.0)
        product_id = self._int_param(raw_product_id, default_value=0, min_value=0)
        if not product_id:
            return self._error("BAD_REQUEST", "Field 'product_id' is required.", status=400)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            if not self._has_model(env, "product.product"):
                return self._json_response(
                    {"success": True, "data": {"module_available": False}},
                    status=200,
                )

            company_id = session.company_id.id
            product = env["product.product"].sudo().browse(product_id)
            if not product.exists():
                return self._error("NOT_FOUND", "Product not found.", status=404)

            on_hand = self._float_sum(
                env,
                "stock.quant",
                [
                    ("company_id", "=", company_id),
                    ("location_id.usage", "=", "internal"),
                    ("product_id", "=", product.id),
                ],
                "quantity",
            )
            incoming_qty = self._float_sum(
                env,
                "stock.move",
                [
                    ("company_id", "=", company_id),
                    ("product_id", "=", product.id),
                    ("state", "in", ["confirmed", "assigned", "waiting", "partially_available"]),
                    ("location_id.usage", "!=", "internal"),
                    ("location_dest_id.usage", "=", "internal"),
                ],
                "product_uom_qty",
            )
            outgoing_qty = self._float_sum(
                env,
                "stock.move",
                [
                    ("company_id", "=", company_id),
                    ("product_id", "=", product.id),
                    ("state", "in", ["confirmed", "assigned", "waiting", "partially_available"]),
                    ("location_id.usage", "=", "internal"),
                    ("location_dest_id.usage", "!=", "internal"),
                ],
                "product_uom_qty",
            )

            movement_payload = []
            if self._has_model(env, "stock.move.line"):
                move_lines = env["stock.move.line"].sudo().search(
                    [
                        ("company_id", "=", company_id),
                        ("product_id", "=", product.id),
                        ("state", "=", "done"),
                    ],
                    order="date desc,id desc",
                    limit=move_limit,
                )
                for rec in move_lines:
                    source_usage = rec.location_id.usage
                    dest_usage = rec.location_dest_id.usage
                    direction = "external"
                    if source_usage != "internal" and dest_usage == "internal":
                        direction = "incoming"
                    elif source_usage == "internal" and dest_usage != "internal":
                        direction = "outgoing"
                    elif source_usage == "internal" and dest_usage == "internal":
                        direction = "internal"
                    movement_payload.append(
                        {
                            "id": rec.id,
                            "date": rec.date,
                            "direction": direction,
                            "qty_done": round(float(rec.qty_done or 0.0), 2),
                            "source": rec.location_id.display_name,
                            "destination": rec.location_dest_id.display_name,
                            "reference": rec.picking_id.name or rec.move_id.reference or rec.move_id.origin or "",
                        }
                    )

            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "module_available": self._has_model(env, "stock.quant"),
                        "product": {
                            "id": product.id,
                            "name": product.display_name,
                            "default_code": product.default_code or "",
                        },
                        "qty_on_hand": round(on_hand, 2),
                        "incoming_qty": round(incoming_qty, 2),
                        "outgoing_qty": round(outgoing_qty, 2),
                        "low_stock": bool(on_hand <= threshold),
                        "movement_history": movement_payload,
                        "movement_count": len(movement_payload),
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/inventory/stock-movements", "/odoo/apps/api/v1/mobile/inventory/stock-movements"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def inventory_stock_movements(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        _date_from, _date_to, dt_from, dt_to = self._date_range(body)
        movement_type = (body or {}).get("movement_type") or request.params.get("movement_type") or "all"
        raw_limit = (body or {}).get("limit") or request.params.get("limit")
        raw_offset = (body or {}).get("offset") or request.params.get("offset")
        raw_product_id = (body or {}).get("product_id")
        if raw_product_id is None:
            raw_product_id = request.params.get("product_id")
        product_id = self._int_param(raw_product_id, default_value=0, min_value=0)
        limit = self._int_param(raw_limit, default_value=50, min_value=1, max_value=200)
        offset = self._int_param(raw_offset, default_value=0, min_value=0)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            if not self._has_model(env, "stock.move.line"):
                return self._json_response(
                    {"success": True, "data": {"module_available": False, "records": [], "count": 0}},
                    status=200,
                )

            company_id = session.company_id.id
            domain = [
                ("company_id", "=", company_id),
                ("state", "=", "done"),
                ("date", ">=", dt_from),
                ("date", "<=", dt_to),
            ]
            if product_id:
                domain.append(("product_id", "=", product_id))
            if movement_type == "incoming":
                domain.extend([("location_id.usage", "!=", "internal"), ("location_dest_id.usage", "=", "internal")])
            elif movement_type == "outgoing":
                domain.extend([("location_id.usage", "=", "internal"), ("location_dest_id.usage", "!=", "internal")])
            elif movement_type == "internal":
                domain.extend([("location_id.usage", "=", "internal"), ("location_dest_id.usage", "=", "internal")])

            move_lines = env["stock.move.line"].sudo().search(
                domain,
                order="date desc,id desc",
                limit=limit,
                offset=offset,
            )
            payload = []
            for rec in move_lines:
                source_usage = rec.location_id.usage
                dest_usage = rec.location_dest_id.usage
                direction = "external"
                if source_usage != "internal" and dest_usage == "internal":
                    direction = "incoming"
                elif source_usage == "internal" and dest_usage != "internal":
                    direction = "outgoing"
                elif source_usage == "internal" and dest_usage == "internal":
                    direction = "internal"
                payload.append(
                    {
                        "id": rec.id,
                        "date": rec.date,
                        "product_id": rec.product_id.id,
                        "product_name": rec.product_id.display_name,
                        "qty_done": round(float(rec.qty_done or 0.0), 2),
                        "direction": direction,
                        "source": rec.location_id.display_name,
                        "destination": rec.location_dest_id.display_name,
                        "reference": rec.picking_id.name or rec.move_id.reference or rec.move_id.origin or "",
                    }
                )

            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "module_available": True,
                        "movement_type": movement_type,
                        "limit": limit,
                        "offset": offset,
                        "records": payload,
                        "count": len(payload),
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/inventory/low-stock", "/odoo/apps/api/v1/mobile/inventory/low-stock"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def inventory_low_stock(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        threshold_raw = (body or {}).get("threshold")
        if threshold_raw is None:
            threshold_raw = request.params.get("threshold")
        raw_limit = (body or {}).get("limit") or request.params.get("limit")
        threshold = self._float_param(threshold_raw, default_value=0.0)
        limit = self._int_param(raw_limit, default_value=100, min_value=1, max_value=300)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            if not self._has_model(env, "stock.quant"):
                return self._json_response(
                    {"success": True, "data": {"module_available": False, "records": [], "count": 0}},
                    status=200,
                )

            company_id = session.company_id.id
            rows = env["stock.quant"].sudo().read_group(
                [
                    ("company_id", "=", company_id),
                    ("location_id.usage", "=", "internal"),
                    ("product_id", "!=", False),
                ],
                ["product_id", "quantity:sum"],
                ["product_id"],
                limit=3000,
            )
            rows = sorted(rows, key=lambda row: float(row.get("quantity_sum") or 0.0))
            payload = []
            for row in rows:
                if not row.get("product_id"):
                    continue
                qty = float(row.get("quantity_sum") or 0.0)
                if qty > threshold:
                    continue
                payload.append(
                    {
                        "product_id": row["product_id"][0],
                        "product_name": row["product_id"][1],
                        "qty_on_hand": round(qty, 2),
                    }
                )
                if len(payload) >= limit:
                    break
            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "module_available": True,
                        "threshold": threshold,
                        "records": payload,
                        "count": len(payload),
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/finance/aged-payables", "/odoo/apps/api/v1/mobile/finance/aged-payables"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def finance_aged_payables(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        raw_limit = (body or {}).get("limit") or request.params.get("limit")
        as_of_raw = (body or {}).get("as_of") or request.params.get("as_of")
        limit = self._int_param(raw_limit, default_value=50, min_value=1, max_value=200)
        as_of = self._parse_date(as_of_raw, date.today())

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            if not self._has_model(env, "account.move"):
                return self._json_response(
                    {
                        "success": True,
                        "data": {
                            "module_available": False,
                            "as_of": fields.Date.to_string(as_of),
                            "total_outstanding": 0.0,
                            "buckets": {},
                            "records": [],
                            "count": 0,
                        },
                    },
                    status=200,
                )

            company_id = session.company_id.id
            invoices = env["account.move"].sudo().search(
                [
                    ("company_id", "=", company_id),
                    ("state", "=", "posted"),
                    ("move_type", "in", ["in_invoice", "in_refund"]),
                    ("amount_residual", ">", 0),
                ],
                order="invoice_date_due asc,id desc",
            )

            bucket_totals = {
                "current": 0.0,
                "1_30": 0.0,
                "31_60": 0.0,
                "61_90": 0.0,
                "90_plus": 0.0,
            }
            vendor_totals = defaultdict(float)
            payload = []
            for rec in invoices:
                due_date = rec.invoice_date_due or rec.invoice_date or as_of
                days_overdue = (as_of - due_date).days
                amount = float(rec.amount_residual or 0.0)

                if days_overdue <= 0:
                    bucket = "current"
                elif days_overdue <= 30:
                    bucket = "1_30"
                elif days_overdue <= 60:
                    bucket = "31_60"
                elif days_overdue <= 90:
                    bucket = "61_90"
                else:
                    bucket = "90_plus"
                bucket_totals[bucket] += amount
                vendor_totals[rec.partner_id.id] += amount

                if len(payload) < limit:
                    payload.append(
                        {
                            "invoice_id": rec.id,
                            "invoice": rec.name,
                            "vendor_id": rec.partner_id.id,
                            "vendor_name": rec.partner_id.name or "",
                            "invoice_date": rec.invoice_date,
                            "due_date": due_date,
                            "days_overdue": int(days_overdue),
                            "residual": round(amount, 2),
                            "bucket": bucket,
                            "payment_state": rec.payment_state,
                        }
                    )

            partners = env["res.partner"].sudo().browse(list(vendor_totals.keys()))
            partner_map = {partner.id: (partner.name or "") for partner in partners}
            top_vendors = sorted(vendor_totals.items(), key=lambda item: item[1], reverse=True)[:10]
            top_vendor_payload = [
                {"vendor_id": partner_id, "vendor_name": partner_map.get(partner_id, ""), "residual": round(total, 2)}
                for partner_id, total in top_vendors
            ]

            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "module_available": True,
                        "as_of": fields.Date.to_string(as_of),
                        "total_outstanding": round(sum(bucket_totals.values()), 2),
                        "buckets": {key: round(value, 2) for key, value in bucket_totals.items()},
                        "top_vendors": top_vendor_payload,
                        "records": payload,
                        "count": len(payload),
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/reports/products", "/odoo/apps/api/v1/mobile/reports/products"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def report_products(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        _date_from, _date_to, dt_from, dt_to = self._date_range(body)
        top_limit_raw = (body or {}).get("top_limit") or request.params.get("top_limit")
        least_limit_raw = (body or {}).get("least_limit") or request.params.get("least_limit")
        top_limit = self._int_param(top_limit_raw, default_value=10, min_value=1, max_value=100)
        least_limit = self._int_param(least_limit_raw, default_value=10, min_value=1, max_value=100)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            company_id = session.company_id.id
            mode, _source = self._detect_business_mode(env, company_id)
            groups = self._sales_product_groups(env, company_id, mode, dt_from, dt_to)
            top_sorted = sorted(groups, key=lambda item: (item["amount"], item["quantity"]), reverse=True)
            least_sorted = sorted(groups, key=lambda item: (item["amount"], item["quantity"]))
            top_items = [
                {
                    "product_id": item["product_id"],
                    "product_name": item["product_name"],
                    "quantity": round(float(item["quantity"]), 2),
                    "amount": round(float(item["amount"]), 2),
                }
                for item in top_sorted[:top_limit]
            ]
            least_items = [
                {
                    "product_id": item["product_id"],
                    "product_name": item["product_name"],
                    "quantity": round(float(item["quantity"]), 2),
                    "amount": round(float(item["amount"]), 2),
                }
                for item in least_sorted[:least_limit]
            ]
            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "business_mode": mode,
                        "top_selling": top_items,
                        "least_selling": least_items,
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/reports/customers", "/odoo/apps/api/v1/mobile/reports/customers"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def report_customers(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        _date_from, _date_to, dt_from, dt_to = self._date_range(body)
        raw_limit = (body or {}).get("limit") or request.params.get("limit")
        limit = self._int_param(raw_limit, default_value=10, min_value=1, max_value=100)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            company_id = session.company_id.id
            mode, _source = self._detect_business_mode(env, company_id)
            groups = self._sales_customer_groups(env, company_id, mode, dt_from, dt_to)
            top_customers = sorted(groups, key=lambda item: item["total"], reverse=True)[:limit]
            top_payload = [
                {
                    "partner_id": item["partner_id"],
                    "partner_name": item["partner_name"],
                    "total": round(float(item["total"]), 2),
                    "count": int(item["count"]),
                }
                for item in top_customers
            ]

            outstanding_payload = []
            if self._has_model(env, "account.move"):
                rows = env["account.move"].sudo().read_group(
                    [
                        ("company_id", "=", company_id),
                        ("state", "=", "posted"),
                        ("move_type", "=", "out_invoice"),
                        ("amount_residual", ">", 0),
                    ],
                    ["partner_id", "amount_residual:sum"],
                    ["partner_id"],
                )
                rows = sorted(
                    rows,
                    key=lambda row: float(row.get("amount_residual_sum") or 0.0),
                    reverse=True,
                )[:limit]
                for row in rows:
                    partner = row.get("partner_id") or False
                    if not partner:
                        continue
                    outstanding_payload.append(
                        {
                            "partner_id": partner[0],
                            "partner_name": partner[1],
                            "residual": round(float(row.get("amount_residual_sum") or 0.0), 2),
                        }
                    )

            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "business_mode": mode,
                        "top_customers": top_payload,
                        "outstanding_by_customer": outstanding_payload,
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/reports/aged-payables", "/odoo/apps/api/v1/mobile/reports/aged-payables"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def report_aged_payables(self, **kwargs):
        return self.finance_aged_payables(**kwargs)

    @http.route(
        ["/api/v1/mobile/dashboard/summary", "/odoo/apps/api/v1/mobile/dashboard/summary"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def dashboard_summary(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        date_from, date_to, dt_from, dt_to = self._date_range(body)
        month_start, month_end = self._this_month_range()

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            company_id = session.company_id.id
            mode, source = self._detect_business_mode(env, company_id)
            sales_domain = self._sales_domain(company_id, mode, dt_from, dt_to)
            if mode == "pos":
                today_sales = self._float_sum(env, "pos.order", sales_domain, "amount_total")
            else:
                today_sales = self._float_sum(env, "account.move", sales_domain, "amount_total_signed")

            outstanding = self._float_sum(
                env,
                "account.move",
                [
                    ("company_id", "=", company_id),
                    ("state", "=", "posted"),
                    ("move_type", "=", "out_invoice"),
                    ("amount_residual", ">", 0),
                ],
                "amount_residual",
            )
            purchases_month = self._float_sum(
                env,
                "purchase.order",
                [
                    ("company_id", "=", company_id),
                    ("state", "in", ["purchase", "done"]),
                    ("date_approve", ">=", fields.Date.to_string(month_start)),
                    ("date_approve", "<=", fields.Date.to_string(month_end)),
                ],
                "amount_total",
            )
            stock_on_hand = self._float_sum(
                env,
                "stock.quant",
                [
                    ("company_id", "=", company_id),
                    ("location_id.usage", "=", "internal"),
                ],
                "quantity",
            )
            low_stock_count = self._low_stock_product_count(env, company_id, threshold=0.0)
            expenses_paid = self._float_sum(
                env,
                "account.move",
                [
                    ("company_id", "=", company_id),
                    ("state", "=", "posted"),
                    ("move_type", "=", "in_invoice"),
                    ("payment_state", "=", "paid"),
                    ("invoice_date", ">=", fields.Date.to_string(month_start)),
                    ("invoice_date", "<=", fields.Date.to_string(month_end)),
                ],
                "amount_total",
            )
            cash_in = self._float_sum(
                env,
                "account.payment",
                [
                    ("company_id", "=", company_id),
                    ("state", "=", "posted"),
                    ("payment_type", "=", "inbound"),
                    ("date", ">=", fields.Date.to_string(month_start)),
                    ("date", "<=", fields.Date.to_string(month_end)),
                ],
                "amount",
            )
            cash_out = self._float_sum(
                env,
                "account.payment",
                [
                    ("company_id", "=", company_id),
                    ("state", "=", "posted"),
                    ("payment_type", "=", "outbound"),
                    ("date", ">=", fields.Date.to_string(month_start)),
                    ("date", "<=", fields.Date.to_string(month_end)),
                ],
                "amount",
            )

            gross_margin = None
            if self._has_model(env, "sale.order") and "margin" in env["sale.order"]._fields:
                gross_margin = self._float_sum(
                    env,
                    "sale.order",
                    [
                        ("company_id", "=", company_id),
                        ("date_order", ">=", dt_from),
                        ("date_order", "<=", dt_to),
                        ("state", "in", ["sale", "done"]),
                    ],
                    "margin",
                )

            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "business_mode": mode,
                        "business_mode_source": source,
                        "date_from": fields.Date.to_string(date_from),
                        "date_to": fields.Date.to_string(date_to),
                        "today_sales": round(today_sales, 2),
                        "outstanding_invoices": round(outstanding, 2),
                        "purchases_this_month": round(purchases_month, 2),
                        "stock_on_hand": round(stock_on_hand, 2),
                        "low_stock_count": int(low_stock_count),
                        "expenses_paid": round(expenses_paid, 2),
                        "cash_flow": {
                            "cash_in": round(cash_in, 2),
                            "cash_out": round(cash_out, 2),
                        },
                        "gross_margin": round(gross_margin, 2) if gross_margin is not None else None,
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/sales/list", "/odoo/apps/api/v1/mobile/sales/list"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def sales_list(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        date_from, date_to, dt_from, dt_to = self._date_range(body)
        raw_limit = (body or {}).get("limit") or request.params.get("limit")
        raw_offset = (body or {}).get("offset") or request.params.get("offset")
        limit = self._int_param(raw_limit, default_value=50, min_value=1, max_value=200)
        offset = self._int_param(raw_offset, default_value=0, min_value=0)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            company_id = session.company_id.id
            mode, _source = self._detect_business_mode(env, company_id)
            records = []
            if mode == "pos":
                orders = env["pos.order"].sudo().search(
                    self._sales_domain(company_id, mode, dt_from, dt_to),
                    order="date_order desc,id desc",
                    limit=limit,
                    offset=offset,
                ) if self._has_model(env, "pos.order") else []
                for rec in orders:
                    records.append(
                        {
                            "id": rec.id,
                            "name": rec.name,
                            "date": rec.date_order,
                            "customer": rec.partner_id.name or "",
                            "state": rec.state,
                            "total": round(float(rec.amount_total or 0.0), 2),
                        }
                    )
            else:
                moves = env["account.move"].sudo().search(
                    self._sales_domain(company_id, mode, dt_from, dt_to),
                    order="invoice_date desc,id desc",
                    limit=limit,
                    offset=offset,
                ) if self._has_model(env, "account.move") else []
                for rec in moves:
                    records.append(
                        {
                            "id": rec.id,
                            "name": rec.name,
                            "date": rec.invoice_date,
                            "customer": rec.partner_id.name or "",
                            "state": rec.state,
                            "payment_state": rec.payment_state,
                            "total": round(float(rec.amount_total_signed or 0.0), 2),
                        }
                    )

            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "business_mode": mode,
                        "date_from": fields.Date.to_string(date_from),
                        "date_to": fields.Date.to_string(date_to),
                        "limit": limit,
                        "offset": offset,
                        "records": records,
                        "count": len(records),
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/sales/top-products", "/odoo/apps/api/v1/mobile/sales/top-products"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def sales_top_products(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        _date_from, _date_to, dt_from, dt_to = self._date_range(body)
        raw_limit = (body or {}).get("limit") or request.params.get("limit")
        limit = self._int_param(raw_limit, default_value=10, min_value=1, max_value=50)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            company_id = session.company_id.id
            mode, _source = self._detect_business_mode(env, company_id)
            groups = self._sales_product_groups(env, company_id, mode, dt_from, dt_to)
            groups.sort(key=lambda item: (item["quantity"], item["amount"]), reverse=True)
            items = [
                {
                    "product_id": item["product_id"],
                    "product_name": item["product_name"],
                    "quantity": round(float(item["quantity"]), 2),
                    "amount": round(float(item["amount"]), 2),
                }
                for item in groups[:limit]
            ]

            return self._json_response(
                {"success": True, "data": {"business_mode": mode, "items": items, "count": len(items)}},
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/inventory/overview", "/odoo/apps/api/v1/mobile/inventory/overview"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def inventory_overview(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            company_id = session.company_id.id
            stock_domain = [
                ("company_id", "=", company_id),
                ("location_id.usage", "=", "internal"),
            ]
            on_hand = self._float_sum(env, "stock.quant", stock_domain, "quantity")
            low_count = self._low_stock_product_count(env, company_id, threshold=0.0)
            month_start, month_end = self._this_month_range()
            po_count = self._safe_search_count(
                env,
                "purchase.order",
                [
                    ("company_id", "=", company_id),
                    ("state", "in", ["purchase", "done"]),
                    ("date_approve", ">=", fields.Date.to_string(month_start)),
                    ("date_approve", "<=", fields.Date.to_string(month_end)),
                ],
            )
            po_amount = self._float_sum(
                env,
                "purchase.order",
                [
                    ("company_id", "=", company_id),
                    ("state", "in", ["purchase", "done"]),
                    ("date_approve", ">=", fields.Date.to_string(month_start)),
                    ("date_approve", "<=", fields.Date.to_string(month_end)),
                ],
                "amount_total",
            )

            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "stock_on_hand": round(on_hand, 2),
                        "low_stock_count": int(low_count),
                        "purchase_orders_this_month": int(po_count),
                        "purchase_orders_amount_this_month": round(po_amount, 2),
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/reports/sales-daily", "/odoo/apps/api/v1/mobile/reports/sales-daily"],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def sales_daily_report(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        date_from, date_to, dt_from, dt_to = self._date_range(body)
        max_days = 92
        if (date_to - date_from).days + 1 > max_days:
            date_from = date_to - timedelta(days=max_days - 1)
            dt_from = fields.Datetime.to_string(datetime.combine(date_from, time.min))

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            company_id = session.company_id.id
            mode, _source = self._detect_business_mode(env, company_id)
            daily_totals = {}

            if mode == "pos":
                rows = env["pos.order"].sudo().search_read(
                    self._sales_domain(company_id, mode, dt_from, dt_to),
                    fields=["date_order", "amount_total"],
                    order="date_order asc,id asc",
                ) if self._has_model(env, "pos.order") else []
                for row in rows:
                    day = self._to_date_key(row.get("date_order"))
                    if not day:
                        continue
                    daily_totals[day] = daily_totals.get(day, 0.0) + float(row.get("amount_total") or 0.0)
            else:
                rows = env["account.move"].sudo().search_read(
                    self._sales_domain(company_id, mode, dt_from, dt_to),
                    fields=["invoice_date", "amount_total_signed"],
                    order="invoice_date asc,id asc",
                ) if self._has_model(env, "account.move") else []
                for row in rows:
                    day = self._to_date_key(row.get("invoice_date"))
                    if not day:
                        continue
                    daily_totals[day] = daily_totals.get(day, 0.0) + float(
                        row.get("amount_total_signed") or 0.0
                    )

            points = [
                {"date": day, "total": round(total, 2)}
                for day, total in sorted(daily_totals.items(), key=lambda item: item[0])
            ]

            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "business_mode": mode,
                        "date_from": fields.Date.to_string(date_from),
                        "date_to": fields.Date.to_string(date_to),
                        "points": points,
                        "count": len(points),
                    },
                },
                status=200,
            )
