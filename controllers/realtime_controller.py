# -*- coding: utf-8 -*-
import json
import secrets as py_secrets
from contextlib import ExitStack

from odoo import http

from .auth_controller import OdooAppAuthController


class OdooAppRealtimeController(OdooAppAuthController):
    """Phase 2 realtime bootstrap and WebSocket gateway handshake endpoints."""

    def _channels_for(self, company_id, user_id, env=None):
        channels = [
            "company:%s" % company_id,
            "company:%s:sales" % company_id,
            "company:%s:inventory" % company_id,
            "company:%s:finance" % company_id,
            "user:%s" % user_id,
            "user:%s:alerts" % user_id,
        ]
        if env is not None:
            prefix = (
                env["ir.config_parameter"]
                .sudo()
                .get_param("odoo_app.realtime.redis_channel_prefix", "")
                .strip()
            )
            if prefix:
                channels = ["%s:%s" % (prefix, c) for c in channels]
        return channels

    def _realtime_settings(self, env):
        params = env["ir.config_parameter"].sudo()
        url_root = http.request.httprequest.url_root.rstrip("/")
        ws_url = params.get_param("odoo_app.realtime.ws_url", "%s/realtime/ws" % url_root)
        heartbeat_seconds = int(
            params.get_param("odoo_app.realtime.heartbeat_seconds", "30")
        )
        reconnect_min_ms = int(
            params.get_param("odoo_app.realtime.reconnect_min_ms", "1000")
        )
        reconnect_max_ms = int(
            params.get_param("odoo_app.realtime.reconnect_max_ms", "15000")
        )
        return {
            "ws_url": ws_url,
            "heartbeat_seconds": max(heartbeat_seconds, 5),
            "reconnect_min_ms": max(reconnect_min_ms, 250),
            "reconnect_max_ms": max(reconnect_max_ms, 1000),
        }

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

    def _int_param(self, raw, default_value, min_value=0, max_value=None):
        try:
            value = int(raw)
        except (TypeError, ValueError):
            value = default_value
        value = max(value, min_value)
        if max_value is not None:
            value = min(value, max_value)
        return value

    def _require_gateway_secret(self, env):
        provided_secret = (
            http.request.httprequest.headers.get("X-Gateway-Secret", "") or ""
        ).strip()
        expected_secret = (
            env["ir.config_parameter"]
            .sudo()
            .get_param("odoo_app.realtime.gateway_secret", "")
        ).strip()
        if not expected_secret:
            return self._error(
                "GATEWAY_SECRET_NOT_SET",
                "Gateway secret is not configured.",
                status=503,
            )
        if not provided_secret or not py_secrets.compare_digest(
            provided_secret, expected_secret
        ):
            return self._error(
                "FORBIDDEN",
                "Invalid gateway secret.",
                status=403,
            )
        return None

    @http.route(
        [
            "/api/v1/mobile/realtime/bootstrap",
            "/odoo/apps/api/v1/mobile/realtime/bootstrap",
        ],
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def realtime_bootstrap(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            ticket_payload = env["odoo_app.realtime_ticket"].sudo().issue_ticket(session)
            settings = self._realtime_settings(env)
            channels = self._channels_for(
                session.company_id.id,
                session.user_id.id,
                env=env,
            )

            data = {
                "provider": "dedicated_websocket_gateway",
                "ws_url": settings["ws_url"],
                "auth": {
                    "type": "ws_ticket",
                    **ticket_payload,
                },
                "channels": channels,
                "heartbeat_seconds": settings["heartbeat_seconds"],
                "reconnect_policy": {
                    "min_ms": settings["reconnect_min_ms"],
                    "max_ms": settings["reconnect_max_ms"],
                    "jitter": True,
                },
                "user_id": session.user_id.id,
                "company_id": session.company_id.id,
            }
            return self._json_response({"success": True, "data": data}, status=200)

    @http.route(
        [
            "/api/v1/mobile/realtime/ws-ticket",
            "/odoo/apps/api/v1/mobile/realtime/ws-ticket",
        ],
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def issue_ws_ticket(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            ticket_payload = env["odoo_app.realtime_ticket"].sudo().issue_ticket(session)
            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "auth": {
                            "type": "ws_ticket",
                            **ticket_payload,
                        }
                    },
                },
                status=200,
            )

    @http.route(
        [
            "/api/v1/mobile/realtime/ws-ticket/verify",
            "/odoo/apps/api/v1/mobile/realtime/ws-ticket/verify",
        ],
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def verify_ws_ticket(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)
        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            auth_error = self._require_gateway_secret(env)
            if auth_error:
                return auth_error

            ws_ticket = (body.get("ws_ticket") or "").strip()
            if not ws_ticket:
                return self._error(
                    "BAD_REQUEST",
                    "Field 'ws_ticket' is required.",
                    status=400,
                )

            consume = body.get("consume", True)
            if consume:
                ticket_data = (
                    env["odoo_app.realtime_ticket"].sudo().consume_ticket(ws_ticket)
                )
            else:
                ticket = env["odoo_app.realtime_ticket"].sudo().get_valid_ticket(ws_ticket)
                ticket_data = (
                    {
                        "ticket_id": ticket.id,
                        "mobile_session_id": ticket.mobile_session_id.id,
                        "user_id": ticket.user_id.id,
                        "company_id": ticket.company_id.id,
                        "issued_at": ticket.issued_at,
                        "expires_at": ticket.expires_at,
                        "used_at": ticket.used_at,
                    }
                    if ticket
                    else {}
                )

            if not ticket_data:
                return self._error(
                    "INVALID_WS_TICKET",
                    "WebSocket ticket is invalid or expired.",
                    status=401,
                )

            channels = self._channels_for(
                ticket_data["company_id"],
                ticket_data["user_id"],
                env=env,
            )
            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "ticket_id": ticket_data["ticket_id"],
                        "mobile_session_id": ticket_data["mobile_session_id"],
                        "user_id": ticket_data["user_id"],
                        "company_id": ticket_data["company_id"],
                        "channels": channels,
                        "issued_at": ticket_data["issued_at"],
                        "expires_at": ticket_data["expires_at"],
                        "used_at": ticket_data.get("used_at"),
                    },
                },
                status=200,
            )

    @http.route(
        [
            "/api/v1/mobile/realtime/health",
            "/odoo/apps/api/v1/mobile/realtime/health",
        ],
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def realtime_health(self, **kwargs):
        db = self._resolve_db()
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            auth_error = self._require_gateway_secret(env)
            if auth_error:
                return auth_error

            redis_health = env["odoo_app.event_stream"].sudo().redis_health()
            total_events = env["odoo_app.event_stream"].sudo().search_count([])
            pending_events = env["odoo_app.event_stream"].sudo().search_count(
                [("published_to_redis", "=", False)]
            )
            total_sessions = env["odoo_app.mobile_session"].sudo().search_count(
                [("active", "=", True)]
            )
            total_tickets = env["odoo_app.realtime_ticket"].sudo().search_count(
                [("active", "=", True)]
            )
            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "redis": redis_health,
                        "metrics": {
                            "events_total": total_events,
                            "events_pending": pending_events,
                            "mobile_sessions_active": total_sessions,
                            "ws_tickets_active": total_tickets,
                        },
                    },
                },
                status=200,
            )

    @http.route(
        [
            "/api/v1/mobile/realtime/publish-probe",
            "/odoo/apps/api/v1/mobile/realtime/publish-probe",
        ],
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def realtime_publish_probe(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            auth_error = self._require_gateway_secret(env)
            if auth_error:
                return auth_error

            company = env.company or env["res.company"].sudo().search([], limit=1)
            event = env["odoo_app.event_stream"].sudo().publish_record_event(
                company,
                "probe_event",
                changed_fields=["name"],
                extra={
                    "probe_source": "phase4",
                    "probe_message": (body.get("message") or "").strip()
                    or "manual probe",
                },
            )
            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "event_id": event.id,
                        "published_to_redis": event.published_to_redis,
                        "publish_error": event.publish_error or "",
                        "channels": json.loads(event.redis_channels_json or "[]"),
                    },
                },
                status=200,
            )

    @http.route(
        [
            "/api/v1/mobile/realtime/events/recent",
            "/odoo/apps/api/v1/mobile/realtime/events/recent",
        ],
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def realtime_events_recent(self, **kwargs):
        db = self._resolve_db()
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)
        raw_limit = http.request.params.get("limit")
        limit = self._int_param(raw_limit, default_value=20, min_value=1, max_value=200)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            auth_error = self._require_gateway_secret(env)
            if auth_error:
                return auth_error

            events = env["odoo_app.event_stream"].sudo().search([], order="id desc", limit=limit)
            items = []
            for ev in events:
                items.append(
                    {
                        "event_id": ev.id,
                        "model": ev.model_name,
                        "record_id": ev.res_id,
                        "event_type": ev.event_type,
                        "company_id": ev.company_id.id,
                        "published_to_redis": ev.published_to_redis,
                        "publish_attempts": ev.publish_attempts,
                        "publish_error": ev.publish_error or "",
                        "channels": json.loads(ev.redis_channels_json or "[]"),
                        "created_at": ev.create_date,
                        "published_at": ev.published_at,
                    }
                )
            return self._json_response(
                {"success": True, "data": {"events": items, "count": len(items)}},
                status=200,
            )

    @http.route(
        [
            "/api/v1/mobile/realtime/delta",
            "/odoo/apps/api/v1/mobile/realtime/delta",
        ],
        type="http",
        auth="none",
        methods=["GET", "POST"],
        csrf=False,
    )
    def realtime_delta(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        raw_since = (
            body.get("since_event_id")
            if body
            else http.request.params.get("since_event_id")
        )
        raw_limit = body.get("limit") if body else http.request.params.get("limit")
        since_event_id = self._int_param(raw_since, default_value=0, min_value=0)
        limit = self._int_param(raw_limit, default_value=100, min_value=1, max_value=500)

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session, error = self._require_mobile_session(env)
            if error:
                return error

            events = (
                env["odoo_app.event_stream"]
                .sudo()
                .search(
                    [
                        ("id", ">", since_event_id),
                        ("company_id", "=", session.company_id.id),
                    ],
                    order="id asc",
                    limit=limit,
                )
            )

            payloads = []
            for ev in events:
                payload = json.loads(ev.payload_json or "{}")
                payload["event_id"] = ev.id
                payloads.append(payload)

            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "events": payloads,
                        "next_since_event_id": payloads[-1]["event_id"] if payloads else since_event_id,
                        "count": len(payloads),
                    },
                },
                status=200,
            )
