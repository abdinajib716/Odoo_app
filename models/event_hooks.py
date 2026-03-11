# -*- coding: utf-8 -*-
from odoo import api, models


def _skip_event_publish(env):
    return bool(
        env.context.get("install_mode")
        or env.context.get("module_uninstall")
        or env.context.get("odoo_app_skip_events")
    )


class OdooAppPosOrder(models.Model):
    _inherit = "pos.order"

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if _skip_event_publish(self.env):
            return records
        changed = sorted({k for vals in vals_list for k in vals.keys()})
        self.env["odoo_app.event_stream"].sudo().publish_records(
            records, event_type="sale_created", changed_fields=changed
        )
        return records

    def write(self, vals):
        tracked = {"state", "amount_total", "partner_id", "session_id", "date_order"}
        changed = sorted(set(vals.keys()))
        res = super().write(vals)
        if _skip_event_publish(self.env):
            return res
        if tracked.intersection(changed):
            self.env["odoo_app.event_stream"].sudo().publish_records(
                self, event_type="sale_updated", changed_fields=changed
            )
        return res


class OdooAppAccountMove(models.Model):
    _inherit = "account.move"

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if _skip_event_publish(self.env):
            return records
        changed = sorted({k for vals in vals_list for k in vals.keys()})
        invoice_like = records.filtered(
            lambda r: r.move_type in ("out_invoice", "out_refund", "in_invoice", "in_refund")
        )
        if invoice_like:
            self.env["odoo_app.event_stream"].sudo().publish_records(
                invoice_like, event_type="invoice_created", changed_fields=changed
            )
        return records

    def write(self, vals):
        tracked = {
            "state",
            "payment_state",
            "amount_total",
            "amount_residual",
            "invoice_date",
            "invoice_date_due",
        }
        changed = sorted(set(vals.keys()))
        res = super().write(vals)
        if _skip_event_publish(self.env):
            return res
        if not tracked.intersection(changed):
            return res

        invoice_like = self.filtered(
            lambda r: r.move_type in ("out_invoice", "out_refund", "in_invoice", "in_refund")
        )
        if invoice_like:
            self.env["odoo_app.event_stream"].sudo().publish_records(
                invoice_like, event_type="invoice_updated", changed_fields=changed
            )
        return res


class OdooAppStockQuant(models.Model):
    _inherit = "stock.quant"

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if _skip_event_publish(self.env):
            return records
        changed = sorted({k for vals in vals_list for k in vals.keys()})
        self.env["odoo_app.event_stream"].sudo().publish_records(
            records, event_type="stock_created", changed_fields=changed
        )
        return records

    def write(self, vals):
        tracked = {"quantity", "reserved_quantity", "in_date", "location_id", "product_id"}
        changed = sorted(set(vals.keys()))
        res = super().write(vals)
        if _skip_event_publish(self.env):
            return res
        if tracked.intersection(changed):
            self.env["odoo_app.event_stream"].sudo().publish_records(
                self, event_type="stock_updated", changed_fields=changed
            )
        return res


class OdooAppSaleOrder(models.Model):
    _inherit = "sale.order"

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        if _skip_event_publish(self.env):
            return records
        changed = sorted({k for vals in vals_list for k in vals.keys()})
        self.env["odoo_app.event_stream"].sudo().publish_records(
            records, event_type="sale_order_created", changed_fields=changed
        )
        return records

    def write(self, vals):
        tracked = {"state", "amount_total", "partner_id", "date_order"}
        changed = sorted(set(vals.keys()))
        res = super().write(vals)
        if _skip_event_publish(self.env):
            return res
        if tracked.intersection(changed):
            self.env["odoo_app.event_stream"].sudo().publish_records(
                self, event_type="sale_order_updated", changed_fields=changed
            )
        return res


class OdooAppPurchaseOrderEventPatch(models.AbstractModel):
    _name = "odoo_app.purchase_order_event_patch"
    _description = "Odoo App Optional Purchase Order Event Patch"

    def _register_hook(self):
        res = super()._register_hook()
        purchase_order_model = self.env.registry.models.get("purchase.order")
        if not purchase_order_model or getattr(
            purchase_order_model, "_odoo_app_purchase_events_patched", False
        ):
            return res

        @api.model_create_multi
        def create_with_odoo_app_events(model_self, vals_list):
            records = super(purchase_order_model, model_self).create(vals_list)
            if _skip_event_publish(model_self.env):
                return records
            changed = sorted({k for vals in vals_list for k in vals.keys()})
            model_self.env["odoo_app.event_stream"].sudo().publish_records(
                records,
                event_type="purchase_order_created",
                changed_fields=changed,
            )
            return records

        def write_with_odoo_app_events(model_self, vals):
            tracked = {
                "state",
                "partner_id",
                "date_order",
                "date_approve",
                "invoice_status",
                "amount_total",
            }
            changed = sorted(set(vals.keys()))
            res_write = super(purchase_order_model, model_self).write(vals)
            if _skip_event_publish(model_self.env):
                return res_write
            if tracked.intersection(changed):
                model_self.env["odoo_app.event_stream"].sudo().publish_records(
                    model_self,
                    event_type="purchase_order_updated",
                    changed_fields=changed,
                )
            return res_write

        purchase_order_model.create = create_with_odoo_app_events
        purchase_order_model.write = write_with_odoo_app_events
        purchase_order_model._odoo_app_purchase_events_patched = True
        return res
