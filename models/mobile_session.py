# -*- coding: utf-8 -*-
import hashlib
import secrets
from datetime import timedelta

from odoo import api, fields, models


class OdooAppMobileSession(models.Model):
    _name = "odoo_app.mobile_session"
    _description = "Odoo App Mobile Session"
    _order = "id desc"

    user_id = fields.Many2one("res.users", required=True, index=True, ondelete="cascade")
    company_id = fields.Many2one(
        "res.company", required=True, index=True, ondelete="cascade"
    )

    device_uid = fields.Char(index=True)
    device_name = fields.Char()
    platform = fields.Char()
    app_version = fields.Char()

    access_token_hash = fields.Char(required=True, index=True)
    refresh_token_hash = fields.Char(required=True, index=True)
    access_expires_at = fields.Datetime(required=True, index=True)
    refresh_expires_at = fields.Datetime(required=True, index=True)
    last_seen_at = fields.Datetime(index=True)
    active = fields.Boolean(default=True, index=True)

    _access_token_hash_unique = models.Constraint(
        "unique(access_token_hash)",
        "Access token hash must be unique.",
    )
    _refresh_token_hash_unique = models.Constraint(
        "unique(refresh_token_hash)",
        "Refresh token hash must be unique.",
    )

    @api.model
    def _hash_token(self, token):
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @api.model
    def _generate_token(self):
        return secrets.token_urlsafe(48)

    @api.model
    def _token_ttls(self):
        params = self.env["ir.config_parameter"].sudo()
        access_minutes = int(params.get_param("odoo_app.auth.access_ttl_minutes", "15"))
        refresh_days = int(params.get_param("odoo_app.auth.refresh_ttl_days", "30"))
        access_minutes = max(access_minutes, 1)
        refresh_days = max(refresh_days, 1)
        return access_minutes * 60, refresh_days * 24 * 60 * 60

    @api.model
    def issue_tokens(self, user, company, device_payload=None):
        device_payload = device_payload or {}
        now = fields.Datetime.now()
        access_ttl, refresh_ttl = self._token_ttls()
        access_expires_at = now + timedelta(seconds=access_ttl)
        refresh_expires_at = now + timedelta(seconds=refresh_ttl)

        access_token = self._generate_token()
        refresh_token = self._generate_token()

        self.sudo().create(
            {
                "user_id": user.id,
                "company_id": company.id,
                "device_uid": (device_payload.get("uid") or "").strip(),
                "device_name": (device_payload.get("name") or "").strip(),
                "platform": (device_payload.get("platform") or "").strip(),
                "app_version": (device_payload.get("app_version") or "").strip(),
                "access_token_hash": self._hash_token(access_token),
                "refresh_token_hash": self._hash_token(refresh_token),
                "access_expires_at": access_expires_at,
                "refresh_expires_at": refresh_expires_at,
                "last_seen_at": now,
                "active": True,
            }
        )

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "Bearer",
            "expires_in": access_ttl,
            "refresh_expires_in": refresh_ttl,
            "access_expires_at": fields.Datetime.to_string(access_expires_at),
            "refresh_expires_at": fields.Datetime.to_string(refresh_expires_at),
        }

    @api.model
    def get_valid_access_session(self, access_token):
        if not access_token:
            return self.browse()
        now = fields.Datetime.now()
        return self.sudo().search(
            [
                ("access_token_hash", "=", self._hash_token(access_token)),
                ("active", "=", True),
                ("access_expires_at", ">", now),
            ],
            limit=1,
        )

    @api.model
    def rotate_from_refresh_token(self, refresh_token):
        if not refresh_token:
            return {}

        now = fields.Datetime.now()
        session = self.sudo().search(
            [
                ("refresh_token_hash", "=", self._hash_token(refresh_token)),
                ("active", "=", True),
                ("refresh_expires_at", ">", now),
            ],
            limit=1,
        )
        if not session:
            return {}

        access_ttl, refresh_ttl = self._token_ttls()
        access_expires_at = now + timedelta(seconds=access_ttl)
        refresh_expires_at = now + timedelta(seconds=refresh_ttl)
        access_token = self._generate_token()
        new_refresh_token = self._generate_token()

        session.sudo().write(
            {
                "access_token_hash": self._hash_token(access_token),
                "refresh_token_hash": self._hash_token(new_refresh_token),
                "access_expires_at": access_expires_at,
                "refresh_expires_at": refresh_expires_at,
                "last_seen_at": now,
            }
        )

        return {
            "access_token": access_token,
            "refresh_token": new_refresh_token,
            "expires_in": access_ttl,
            "refresh_expires_in": refresh_ttl,
            "access_expires_at": fields.Datetime.to_string(access_expires_at),
            "refresh_expires_at": fields.Datetime.to_string(refresh_expires_at),
            "user_id": session.user_id.id,
            "company_id": session.company_id.id,
        }

    @api.model
    def revoke_access_token(self, access_token):
        if not access_token:
            return False
        session = self.sudo().search(
            [("access_token_hash", "=", self._hash_token(access_token))], limit=1
        )
        if not session:
            return False
        session.sudo().write({"active": False})
        return True

    @api.model
    def cron_cleanup_mobile_sessions(self):
        now = fields.Datetime.now()
        stale_sessions = self.sudo().search(
            [
                "|",
                ("refresh_expires_at", "<", now),
                ("active", "=", False),
            ],
            limit=5000,
        )
        if stale_sessions:
            stale_sessions.unlink()
