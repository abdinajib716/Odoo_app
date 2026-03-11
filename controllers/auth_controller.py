# -*- coding: utf-8 -*-
import json
from contextlib import ExitStack

import odoo
from odoo import api, http
from odoo.exceptions import AccessDenied
from odoo.http import Response, request


class OdooAppAuthController(http.Controller):
    """Phase 1 mobile auth endpoints for centralized odoo_app module."""

    def _json_response(self, payload, status=200):
        return Response(
            json.dumps(payload, default=str),
            status=status,
            headers=[
                ("Content-Type", "application/json"),
                ("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0"),
                ("Pragma", "no-cache"),
            ],
        )

    def _error(self, code, message, status=400):
        return self._json_response(
            {
                "success": False,
                "error": {
                    "code": code,
                    "message": message,
                },
            },
            status=status,
        )

    def _parse_body(self):
        body = request.httprequest.get_json(silent=True)
        return body if isinstance(body, dict) else {}

    def _resolve_db(self, body=None):
        body = body or {}
        db = body.get("db") or request.params.get("db") or request.db
        if not db:
            return None
        if not http.db_filter([db]):
            return None
        return db

    def _env_for_db(self, stack, db):
        if request.db and request.db == db and request.env:
            return request.env
        cr = stack.enter_context(odoo.modules.registry.Registry(db).cursor())
        return api.Environment(cr, None, {})

    def _extract_bearer(self):
        auth_header = request.httprequest.headers.get("Authorization", "")
        if not auth_header:
            return None
        parts = auth_header.split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer":
            return None
        token = parts[1].strip()
        return token or None

    def _serialize_user(self, user, company):
        return {
            "id": user.id,
            "name": user.name,
            "login": user.login,
            "email": user.email or "",
            "lang": user.lang or "",
            "tz": user.tz or "",
            "company_id": company.id if company else False,
            "company_name": company.name if company else "",
        }

    @http.route(
        ["/api/v1/mobile/auth/login", "/odoo/apps/api/v1/mobile/auth/login"],
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def login(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        login = (body.get("login") or "").strip()
        password = body.get("password") or ""
        if not login or not password:
            return self._error(
                "BAD_REQUEST",
                "Fields 'login' and 'password' are required.",
                status=400,
            )

        raw_company_id = body.get("company_id")
        try:
            company_id = int(raw_company_id) if raw_company_id is not None else None
        except (TypeError, ValueError):
            return self._error(
                "BAD_REQUEST",
                "Field 'company_id' must be an integer.",
                status=400,
            )

        device_payload = body.get("device")
        if not isinstance(device_payload, dict):
            device_payload = {}

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            credentials = {
                "login": login,
                "password": password,
                "type": "password",
            }
            try:
                auth_info = request.session.authenticate(env, credentials)
            except AccessDenied:
                return self._error(
                    "INVALID_CREDENTIALS",
                    "Invalid login or password.",
                    status=401,
                )

            uid = auth_info.get("uid")
            if not uid or request.session.uid != uid:
                return self._error(
                    "MFA_REQUIRED",
                    "This account requires additional authentication not supported by this endpoint.",
                    status=403,
                )

            request.session.db = db
            request._save_session(env)

            user = env["res.users"].sudo().browse(uid)
            if not user.exists() or not user.active:
                return self._error(
                    "USER_INACTIVE",
                    "User account is inactive.",
                    status=403,
                )

            if company_id is None:
                company = user.company_id
            elif company_id in user.company_ids.ids:
                company = env["res.company"].sudo().browse(company_id)
            else:
                return self._error(
                    "FORBIDDEN_COMPANY",
                    "User has no access to requested company.",
                    status=403,
                )

            tokens = env["odoo_app.mobile_session"].sudo().issue_tokens(
                user=user,
                company=company,
                device_payload=device_payload,
            )

            return self._json_response(
                {
                    "success": True,
                    "data": {
                        **tokens,
                        "user": self._serialize_user(user, company),
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/auth/refresh", "/odoo/apps/api/v1/mobile/auth/refresh"],
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def refresh(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        refresh_token = (body.get("refresh_token") or "").strip()
        if not refresh_token:
            return self._error(
                "BAD_REQUEST",
                "Field 'refresh_token' is required.",
                status=400,
            )

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            token_data = env["odoo_app.mobile_session"].sudo().rotate_from_refresh_token(
                refresh_token
            )
            if not token_data:
                return self._error(
                    "INVALID_REFRESH_TOKEN",
                    "Refresh token is invalid or expired.",
                    status=401,
                )

            user = env["res.users"].sudo().browse(token_data["user_id"])
            company = env["res.company"].sudo().browse(token_data["company_id"])
            payload = {
                "access_token": token_data["access_token"],
                "refresh_token": token_data["refresh_token"],
                "token_type": "Bearer",
                "expires_in": token_data["expires_in"],
                "refresh_expires_in": token_data["refresh_expires_in"],
                "access_expires_at": token_data["access_expires_at"],
                "refresh_expires_at": token_data["refresh_expires_at"],
                "user": self._serialize_user(user, company),
            }
            return self._json_response({"success": True, "data": payload}, status=200)

    @http.route(
        ["/api/v1/mobile/auth/me", "/odoo/apps/api/v1/mobile/auth/me"],
        type="http",
        auth="none",
        methods=["GET"],
        csrf=False,
    )
    def me(self, **kwargs):
        db = self._resolve_db()
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        access_token = self._extract_bearer()
        if not access_token:
            return self._error(
                "UNAUTHORIZED",
                "Bearer access token is required.",
                status=401,
            )

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            session = env["odoo_app.mobile_session"].sudo().get_valid_access_session(
                access_token
            )
            if not session:
                return self._error(
                    "INVALID_ACCESS_TOKEN",
                    "Access token is invalid or expired.",
                    status=401,
                )

            session.sudo().write({"last_seen_at": odoo.fields.Datetime.now()})
            user = session.user_id.sudo()
            company = session.company_id.sudo()
            return self._json_response(
                {
                    "success": True,
                    "data": {
                        "user": self._serialize_user(user, company),
                        "session": {
                            "device_uid": session.device_uid or "",
                            "device_name": session.device_name or "",
                            "platform": session.platform or "",
                            "app_version": session.app_version or "",
                            "access_expires_at": session.access_expires_at,
                            "refresh_expires_at": session.refresh_expires_at,
                            "last_seen_at": session.last_seen_at,
                        },
                    },
                },
                status=200,
            )

    @http.route(
        ["/api/v1/mobile/auth/logout", "/odoo/apps/api/v1/mobile/auth/logout"],
        type="http",
        auth="none",
        methods=["POST"],
        csrf=False,
    )
    def logout(self, **kwargs):
        body = self._parse_body()
        db = self._resolve_db(body)
        if not db:
            return self._error("DB_NOT_FOUND", "Database not found.", status=404)

        access_token = self._extract_bearer()
        if not access_token:
            return self._error(
                "UNAUTHORIZED",
                "Bearer access token is required.",
                status=401,
            )

        with ExitStack() as stack:
            env = self._env_for_db(stack, db)
            revoked = env["odoo_app.mobile_session"].sudo().revoke_access_token(
                access_token
            )
            if not revoked:
                return self._error(
                    "INVALID_ACCESS_TOKEN",
                    "Access token is invalid or already revoked.",
                    status=401,
                )

            return self._json_response(
                {"success": True, "data": {"message": "Logged out successfully."}},
                status=200,
            )
