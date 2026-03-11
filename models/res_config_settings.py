# -*- coding: utf-8 -*-
import socket

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    odoo_app_auth_access_ttl_minutes = fields.Integer(
        string="Access Token TTL (minutes)",
        config_parameter="odoo_app.auth.access_ttl_minutes",
        default=15,
    )
    odoo_app_auth_refresh_ttl_days = fields.Integer(
        string="Refresh Token TTL (days)",
        config_parameter="odoo_app.auth.refresh_ttl_days",
        default=30,
    )

    odoo_app_realtime_ws_url = fields.Char(
        string="WebSocket URL",
        config_parameter="odoo_app.realtime.ws_url",
    )
    odoo_app_realtime_gateway_secret = fields.Char(
        string="Gateway Shared Secret",
        config_parameter="odoo_app.realtime.gateway_secret",
    )
    odoo_app_realtime_ws_ticket_ttl_seconds = fields.Integer(
        string="WS Ticket TTL (seconds)",
        config_parameter="odoo_app.realtime.ws_ticket_ttl_seconds",
        default=120,
    )
    odoo_app_realtime_heartbeat_seconds = fields.Integer(
        string="Heartbeat Interval (seconds)",
        config_parameter="odoo_app.realtime.heartbeat_seconds",
        default=30,
    )
    odoo_app_realtime_reconnect_min_ms = fields.Integer(
        string="Reconnect Min (ms)",
        config_parameter="odoo_app.realtime.reconnect_min_ms",
        default=1000,
    )
    odoo_app_realtime_reconnect_max_ms = fields.Integer(
        string="Reconnect Max (ms)",
        config_parameter="odoo_app.realtime.reconnect_max_ms",
        default=15000,
    )

    odoo_app_realtime_redis_host = fields.Char(
        string="Redis Host",
        config_parameter="odoo_app.realtime.redis_host",
        default="redis",
    )
    odoo_app_realtime_redis_port = fields.Integer(
        string="Redis Port",
        config_parameter="odoo_app.realtime.redis_port",
        default=6379,
    )
    odoo_app_realtime_redis_db = fields.Integer(
        string="Redis DB",
        default=0,
    )
    odoo_app_realtime_redis_password = fields.Char(
        string="Redis Password",
        config_parameter="odoo_app.realtime.redis_password",
    )
    odoo_app_realtime_redis_channel_prefix = fields.Char(
        string="Redis Channel Prefix",
        config_parameter="odoo_app.realtime.redis_channel_prefix",
    )
    odoo_app_realtime_redis_timeout_seconds = fields.Float(
        string="Redis Timeout (seconds)",
        config_parameter="odoo_app.realtime.redis_timeout_seconds",
        default=1.0,
    )

    odoo_app_realtime_event_retention_days = fields.Integer(
        string="Event Retention (days)",
        config_parameter="odoo_app.realtime.event_retention_days",
        default=7,
    )

    @api.constrains(
        "odoo_app_auth_access_ttl_minutes",
        "odoo_app_auth_refresh_ttl_days",
        "odoo_app_realtime_ws_ticket_ttl_seconds",
        "odoo_app_realtime_heartbeat_seconds",
        "odoo_app_realtime_reconnect_min_ms",
        "odoo_app_realtime_reconnect_max_ms",
        "odoo_app_realtime_redis_port",
        "odoo_app_realtime_redis_db",
        "odoo_app_realtime_redis_timeout_seconds",
        "odoo_app_realtime_event_retention_days",
    )
    def _check_odoo_app_settings_values(self):
        for rec in self:
            if rec.odoo_app_auth_access_ttl_minutes < 1:
                raise ValidationError(_("Access token TTL must be at least 1 minute."))
            if rec.odoo_app_auth_refresh_ttl_days < 1:
                raise ValidationError(_("Refresh token TTL must be at least 1 day."))
            if rec.odoo_app_realtime_ws_ticket_ttl_seconds < 10:
                raise ValidationError(_("WS ticket TTL must be at least 10 seconds."))
            if rec.odoo_app_realtime_heartbeat_seconds < 5:
                raise ValidationError(_("Heartbeat interval must be at least 5 seconds."))
            if rec.odoo_app_realtime_reconnect_min_ms < 250:
                raise ValidationError(_("Reconnect min must be at least 250 ms."))
            if rec.odoo_app_realtime_reconnect_max_ms < rec.odoo_app_realtime_reconnect_min_ms:
                raise ValidationError(
                    _("Reconnect max must be greater than or equal to reconnect min.")
                )
            if not (1 <= rec.odoo_app_realtime_redis_port <= 65535):
                raise ValidationError(_("Redis port must be between 1 and 65535."))
            if rec.odoo_app_realtime_redis_db < 0:
                raise ValidationError(_("Redis DB index cannot be negative."))
            if rec.odoo_app_realtime_redis_timeout_seconds <= 0:
                raise ValidationError(_("Redis timeout must be greater than 0 seconds."))
            if rec.odoo_app_realtime_event_retention_days < 1:
                raise ValidationError(_("Event retention must be at least 1 day."))

    @api.model
    def get_values(self):
        values = super().get_values()
        params = self.env["ir.config_parameter"].sudo()
        raw_redis_host = params.get_param("odoo_app.realtime.redis_host", "redis")
        raw_redis_port = params.get_param("odoo_app.realtime.redis_port", "6379")
        raw_redis_db = params.get_param("odoo_app.realtime.redis_db", "0")
        raw_redis_timeout = params.get_param(
            "odoo_app.realtime.redis_timeout_seconds", "1.0"
        )
        raw_channel_prefix = params.get_param("odoo_app.realtime.redis_channel_prefix", "")
        raw_redis_password = params.get_param("odoo_app.realtime.redis_password", "")
        try:
            redis_port = int(raw_redis_port)
        except (TypeError, ValueError):
            redis_port = 6379
        try:
            redis_db = int(raw_redis_db)
        except (TypeError, ValueError):
            redis_db = 0
        try:
            redis_timeout = float(raw_redis_timeout)
        except (TypeError, ValueError):
            redis_timeout = 1.0
        values.update(
            {
                "odoo_app_realtime_redis_host": (raw_redis_host or "redis").strip(),
                "odoo_app_realtime_redis_port": max(redis_port, 1),
                "odoo_app_realtime_redis_db": max(redis_db, 0),
                "odoo_app_realtime_redis_password": raw_redis_password or "",
                "odoo_app_realtime_redis_channel_prefix": raw_channel_prefix or "",
                "odoo_app_realtime_redis_timeout_seconds": max(redis_timeout, 0.2),
            }
        )
        return values

    def set_values(self):
        super().set_values()
        params = self.env["ir.config_parameter"].sudo()
        for rec in self:
            params.set_param(
                "odoo_app.realtime.redis_db",
                str(max(rec.odoo_app_realtime_redis_db, 0)),
            )

    def action_test_odoo_app_redis_connection(self):
        self.ensure_one()
        host = (self.odoo_app_realtime_redis_host or "").strip()
        port = int(self.odoo_app_realtime_redis_port or 6379)
        db = int(self.odoo_app_realtime_redis_db or 0)
        password = self.odoo_app_realtime_redis_password or ""
        timeout = float(self.odoo_app_realtime_redis_timeout_seconds or 1.0)

        def _encode(parts):
            chunks = [("*%s\r\n" % len(parts)).encode("utf-8")]
            for p in parts:
                b = p if isinstance(p, bytes) else str(p).encode("utf-8")
                chunks.append(("$%s\r\n" % len(b)).encode("utf-8"))
                chunks.append(b + b"\r\n")
            return b"".join(chunks)

        if not host:
            raise ValidationError(_("Redis host is required for connection test."))

        sock = None
        try:
            sock = socket.create_connection((host, port), timeout=max(timeout, 0.2))
            sock.settimeout(max(timeout, 0.2))

            if password:
                sock.sendall(_encode(["AUTH", password]))
                auth_reply = sock.recv(256).decode("utf-8", "ignore")
                if auth_reply.startswith("-"):
                    raise ValidationError(_("Redis AUTH failed: %s") % auth_reply.strip())

            if db:
                sock.sendall(_encode(["SELECT", db]))
                db_reply = sock.recv(256).decode("utf-8", "ignore")
                if db_reply.startswith("-"):
                    raise ValidationError(_("Redis SELECT DB failed: %s") % db_reply.strip())

            sock.sendall(_encode(["PING"]))
            ping_reply = sock.recv(256).decode("utf-8", "ignore")
            if not ping_reply.startswith("+PONG"):
                raise ValidationError(_("Unexpected Redis response: %s") % ping_reply.strip())

            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Redis Connection"),
                    "message": _(
                        "Connection successful to %s:%s (db=%s)."
                    ) % (host, port, db),
                    "type": "success",
                    "sticky": False,
                },
            }
        except Exception as exc:
            return {
                "type": "ir.actions.client",
                "tag": "display_notification",
                "params": {
                    "title": _("Redis Connection Failed"),
                    "message": str(exc),
                    "type": "danger",
                    "sticky": True,
                },
            }
        finally:
            if sock:
                try:
                    sock.close()
                except Exception:
                    pass
