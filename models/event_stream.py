# -*- coding: utf-8 -*-
import json
import logging
import socket
from datetime import timedelta

from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class OdooAppEventStream(models.Model):
    _name = "odoo_app.event_stream"
    _description = "Odoo App Event Stream"
    _order = "id desc"

    model_name = fields.Char(required=True, index=True)
    res_id = fields.Integer(required=True, index=True)
    company_id = fields.Many2one(
        "res.company", required=True, index=True, ondelete="cascade"
    )
    event_type = fields.Char(required=True, index=True)
    changed_fields_json = fields.Text()
    payload_json = fields.Text(required=True)
    redis_channels_json = fields.Text()
    published_to_redis = fields.Boolean(default=False, index=True)
    published_at = fields.Datetime(index=True)
    publish_attempts = fields.Integer(default=0)
    publish_error = fields.Char()

    @api.model
    def _channel_prefix(self):
        return (
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("odoo_app.realtime.redis_channel_prefix", "")
            .strip()
        )

    @api.model
    def _redis_settings(self):
        params = self.env["ir.config_parameter"].sudo()
        host = (params.get_param("odoo_app.realtime.redis_host", "redis") or "").strip()
        port = int(params.get_param("odoo_app.realtime.redis_port", "6379"))
        db = int(params.get_param("odoo_app.realtime.redis_db", "0"))
        password = params.get_param("odoo_app.realtime.redis_password", "") or ""
        timeout_seconds = float(
            params.get_param("odoo_app.realtime.redis_timeout_seconds", "1.0")
        )
        return {
            "host": host,
            "port": max(port, 1),
            "db": max(db, 0),
            "password": password,
            "timeout_seconds": max(timeout_seconds, 0.2),
        }

    @api.model
    def _model_channels(self, model_name, payload):
        company_id = payload.get("company_id")
        if not company_id:
            return []

        channels = ["company:%s" % company_id]
        if model_name in ("pos.order", "sale.order"):
            channels.append("company:%s:sales" % company_id)
        elif model_name == "account.move":
            move_type = payload.get("summary", {}).get("move_type")
            if move_type in ("out_invoice", "out_refund"):
                channels.append("company:%s:sales" % company_id)
            channels.append("company:%s:finance" % company_id)
        elif model_name in ("stock.quant", "purchase.order"):
            channels.append("company:%s:inventory" % company_id)
        else:
            channels.append("company:%s:alerts" % company_id)

        prefix = self._channel_prefix()
        if prefix:
            channels = ["%s:%s" % (prefix, c) for c in channels]
        return sorted(set(channels))

    @api.model
    def _record_summary(self, record):
        model_name = record._name
        if model_name == "pos.order":
            return {
                "name": record.name,
                "state": record.state,
                "amount_total": record.amount_total,
                "partner_id": record.partner_id.id or False,
            }
        if model_name == "account.move":
            return {
                "name": record.name,
                "state": record.state,
                "move_type": record.move_type,
                "payment_state": record.payment_state,
                "amount_total": record.amount_total,
                "amount_residual": record.amount_residual,
            }
        if model_name == "stock.quant":
            return {
                "product_id": record.product_id.id or False,
                "location_id": record.location_id.id or False,
                "quantity": record.quantity,
                "reserved_quantity": record.reserved_quantity,
            }
        if model_name == "sale.order":
            return {
                "name": record.name,
                "state": record.state,
                "amount_total": record.amount_total,
                "partner_id": record.partner_id.id or False,
            }
        return {"display_name": record.display_name}

    @api.model
    def _build_payload(self, record, event_type, changed_fields=None, extra=None):
        company = getattr(record, "company_id", False)
        if not company:
            company = self.env.company or self.env["res.company"].sudo().search([], limit=1)
        if not company:
            raise RuntimeError("Unable to resolve company for event payload.")
        payload = {
            "event_id": None,
            "timestamp": fields.Datetime.now(),
            "db": self.env.cr.dbname,
            "company_id": company.id,
            "model": record._name,
            "record_id": record.id,
            "event_type": event_type,
            "changed_fields": sorted(set(changed_fields or [])),
            "summary": self._record_summary(record),
        }
        if extra:
            payload["extra"] = extra
        return payload

    @api.model
    def _encode_redis_cmd(self, parts):
        encoded = []
        for part in parts:
            if isinstance(part, bytes):
                encoded.append(part)
            else:
                encoded.append(str(part).encode("utf-8"))
        chunks = [("*%s\r\n" % len(encoded)).encode("utf-8")]
        for part in encoded:
            chunks.append(("$%s\r\n" % len(part)).encode("utf-8"))
            chunks.append(part + b"\r\n")
        return b"".join(chunks)

    @api.model
    def _send_redis_command(self, sock, parts, label):
        sock.sendall(self._encode_redis_cmd(parts))
        reply = sock.recv(4096).decode("utf-8", "ignore")
        if reply.startswith("-"):
            raise RuntimeError("%s failed: %s" % (label, reply.strip()))
        return reply

    @api.model
    def _redis_publish(self, channels, payload_text):
        if not channels:
            return False, "No channels resolved for event."

        cfg = self._redis_settings()
        sock = None
        try:
            sock = socket.create_connection(
                (cfg["host"], cfg["port"]),
                timeout=cfg["timeout_seconds"],
            )
            sock.settimeout(cfg["timeout_seconds"])

            if cfg["password"]:
                self._send_redis_command(sock, ["AUTH", cfg["password"]], "AUTH")

            if cfg["db"]:
                self._send_redis_command(sock, ["SELECT", cfg["db"]], "SELECT")

            for channel in channels:
                self._send_redis_command(
                    sock,
                    ["PUBLISH", channel, payload_text],
                    "PUBLISH[%s]" % channel,
                )

            return True, ""
        except Exception as exc:
            return False, str(exc)[:180]
        finally:
            if sock:
                try:
                    sock.close()
                except Exception:
                    pass

    @api.model
    def publish_record_event(self, record, event_type, changed_fields=None, extra=None):
        payload = self._build_payload(
            record=record,
            event_type=event_type,
            changed_fields=changed_fields,
            extra=extra,
        )
        channels = self._model_channels(record._name, payload)

        event = self.sudo().create(
            {
                "model_name": record._name,
                "res_id": record.id,
                "company_id": payload["company_id"],
                "event_type": event_type,
                "changed_fields_json": json.dumps(payload.get("changed_fields") or []),
                "payload_json": "{}",
                "redis_channels_json": json.dumps(channels),
                "published_to_redis": False,
            }
        )

        payload["event_id"] = event.id
        payload_text = json.dumps(payload, default=str)

        values = {"payload_json": payload_text, "publish_attempts": event.publish_attempts + 1}
        ok, error = self._redis_publish(channels, payload_text)
        if ok:
            values.update(
                {
                    "published_to_redis": True,
                    "published_at": fields.Datetime.now(),
                    "publish_error": False,
                }
            )
        else:
            values.update({"publish_error": error})
            _logger.warning(
                "odoo_app event publish failed model=%s res_id=%s error=%s",
                record._name,
                record.id,
                error,
            )
        event.sudo().write(values)
        return event

    @api.model
    def publish_records(self, records, event_type, changed_fields=None, extra=None):
        events = self.browse()
        for rec in records.sudo():
            events |= self.publish_record_event(
                record=rec,
                event_type=event_type,
                changed_fields=changed_fields,
                extra=extra,
            )
        return events

    @api.model
    def cron_republish_failed_events(self):
        backlog = self.sudo().search(
            [
                ("published_to_redis", "=", False),
                ("publish_attempts", "<", 20),
            ],
            order="id asc",
            limit=500,
        )
        for ev in backlog:
            channels = json.loads(ev.redis_channels_json or "[]")
            payload_text = ev.payload_json or "{}"
            ok, error = self._redis_publish(channels, payload_text)
            values = {"publish_attempts": ev.publish_attempts + 1}
            if ok:
                values.update(
                    {
                        "published_to_redis": True,
                        "published_at": fields.Datetime.now(),
                        "publish_error": False,
                    }
                )
            else:
                values.update({"publish_error": error})
            ev.sudo().write(values)

    @api.model
    def cron_cleanup_events(self):
        keep_days = int(
            self.env["ir.config_parameter"]
            .sudo()
            .get_param("odoo_app.realtime.event_retention_days", "7")
        )
        keep_days = max(keep_days, 1)
        threshold = fields.Datetime.now() - timedelta(days=keep_days)
        old_events = self.sudo().search([("create_date", "<", threshold)], limit=20000)
        if old_events:
            old_events.unlink()

    @api.model
    def redis_health(self):
        cfg = self._redis_settings()
        sock = None
        try:
            sock = socket.create_connection(
                (cfg["host"], cfg["port"]),
                timeout=cfg["timeout_seconds"],
            )
            sock.settimeout(cfg["timeout_seconds"])
            if cfg["password"]:
                self._send_redis_command(sock, ["AUTH", cfg["password"]], "AUTH")
            if cfg["db"]:
                self._send_redis_command(sock, ["SELECT", cfg["db"]], "SELECT")
            self._send_redis_command(sock, ["PING"], "PING")
            return {
                "ok": True,
                "host": cfg["host"],
                "port": cfg["port"],
                "db": cfg["db"],
            }
        except Exception as exc:
            return {
                "ok": False,
                "host": cfg["host"],
                "port": cfg["port"],
                "db": cfg["db"],
                "error": str(exc),
            }
        finally:
            if sock:
                try:
                    sock.close()
                except Exception:
                    pass
