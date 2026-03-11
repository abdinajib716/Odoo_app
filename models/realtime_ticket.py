# -*- coding: utf-8 -*-
import hashlib
import secrets
from datetime import timedelta

from odoo import api, fields, models


class OdooAppRealtimeTicket(models.Model):
    _name = "odoo_app.realtime_ticket"
    _description = "Odoo App Realtime WebSocket Ticket"
    _order = "id desc"

    mobile_session_id = fields.Many2one(
        "odoo_app.mobile_session",
        required=True,
        index=True,
        ondelete="cascade",
    )
    user_id = fields.Many2one("res.users", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(
        "res.company", required=True, index=True, ondelete="cascade"
    )
    ticket_hash = fields.Char(required=True, index=True)
    issued_at = fields.Datetime(required=True, index=True)
    expires_at = fields.Datetime(required=True, index=True)
    used_at = fields.Datetime(index=True)
    active = fields.Boolean(default=True, index=True)

    _ticket_hash_unique = models.Constraint(
        "unique(ticket_hash)",
        "Realtime ticket hash must be unique.",
    )

    @api.model
    def _hash_ticket(self, ticket):
        return hashlib.sha256(ticket.encode("utf-8")).hexdigest()

    @api.model
    def _generate_ticket(self):
        return secrets.token_urlsafe(40)

    @api.model
    def _ticket_ttl_seconds(self):
        params = self.env["ir.config_parameter"].sudo()
        ttl = int(params.get_param("odoo_app.realtime.ws_ticket_ttl_seconds", "120"))
        return max(ttl, 10)

    @api.model
    def issue_ticket(self, mobile_session):
        now = fields.Datetime.now()
        ttl = self._ticket_ttl_seconds()
        expires_at = now + timedelta(seconds=ttl)
        ticket = self._generate_ticket()

        rec = self.sudo().create(
            {
                "mobile_session_id": mobile_session.id,
                "user_id": mobile_session.user_id.id,
                "company_id": mobile_session.company_id.id,
                "ticket_hash": self._hash_ticket(ticket),
                "issued_at": now,
                "expires_at": expires_at,
                "active": True,
            }
        )

        return {
            "ws_ticket": ticket,
            "ws_ticket_expires_in": ttl,
            "ws_ticket_expires_at": fields.Datetime.to_string(rec.expires_at),
        }

    @api.model
    def get_valid_ticket(self, ticket):
        if not ticket:
            return self.browse()
        now = fields.Datetime.now()
        return self.sudo().search(
            [
                ("ticket_hash", "=", self._hash_ticket(ticket)),
                ("active", "=", True),
                ("used_at", "=", False),
                ("expires_at", ">", now),
            ],
            limit=1,
        )

    @api.model
    def consume_ticket(self, ticket):
        rec = self.get_valid_ticket(ticket)
        if not rec:
            return {}
        now = fields.Datetime.now()
        rec.sudo().write({"used_at": now, "active": False})
        return {
            "ticket_id": rec.id,
            "mobile_session_id": rec.mobile_session_id.id,
            "user_id": rec.user_id.id,
            "company_id": rec.company_id.id,
            "issued_at": rec.issued_at,
            "expires_at": rec.expires_at,
            "used_at": rec.used_at,
        }

    @api.model
    def cron_cleanup_realtime_tickets(self):
        now = fields.Datetime.now()
        stale = self.sudo().search(
            [
                "|",
                ("expires_at", "<", now),
                ("active", "=", False),
            ],
            limit=10000,
        )
        if stale:
            stale.unlink()

