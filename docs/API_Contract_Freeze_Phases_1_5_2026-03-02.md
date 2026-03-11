# API Contract Freeze - Phases 1 to 5

Freeze date: `2026-03-02`
Status: `ACTIVE`

Scope:
- Phase 1 auth endpoints
- Phase 2 websocket ticket/bootstrap endpoints
- Phase 3 event stream/delta endpoints
- Phase 4 gateway operations endpoints
- Phase 5 websocket gateway runtime handshake contract

Frozen rule:
- No breaking changes to existing request/response keys, status semantics, or auth headers.
- Any breaking change must be introduced under a new API version path.

Current base path:
- `/odoo/apps/api/v1/mobile/...`

Versioning policy:
- Backward-compatible additions only in `v1` (new optional fields/endpoints).
- Breaking changes require `v2` path and migration notes.

Deprecation policy:
- Keep old endpoint/version active for minimum 60 days after `v2` release.
- Publish migration mapping before old version retirement.



ctive values now:

ODOO_REDIS_PASSWORD: alcrBInJwve_xBffHOs8iE8GEoNEjXd7KArTJZ1YHHVX0l6h
ODOO_GATEWAY_SECRET: VL1OJpkVEBxKjJGK-9eZ0e9HrxnDqmsYG8uDVQKS-fTCraTxODFW5mczAIJ3-r2z