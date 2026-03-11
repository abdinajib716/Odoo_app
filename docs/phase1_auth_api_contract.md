# Odoo App - Phase 1 Authentication API Contract

Base URL example:
- `https://demo.mrk.so/odoo/apps`

All endpoints return JSON with this shape:

Success:
```json
{
  "success": true,
  "data": {}
}
```

Error:
```json
{
  "success": false,
  "error": {
    "code": "ERROR_CODE",
    "message": "Human readable message"
  }
}
```

## 1) Login

- Method: `POST`
- URL: `/api/v1/mobile/auth/login`
- Auth: none
- Headers:
- `Content-Type: application/json`

Request payload:
```json
{
  "db": "demo",
  "login": "admin",
  "password": "admin",
  "company_id": 1,
  "device": {
    "uid": "flutter-device-001",
    "name": "Pixel 8",
    "platform": "android",
    "app_version": "1.0.0"
  }
}
```

Success response example:
```json
{
  "success": true,
  "data": {
    "access_token": "ACCESS_TOKEN_VALUE",
    "refresh_token": "REFRESH_TOKEN_VALUE",
    "token_type": "Bearer",
    "expires_in": 900,
    "refresh_expires_in": 2592000,
    "access_expires_at": "2026-03-01 09:30:00",
    "refresh_expires_at": "2026-03-31 09:15:00",
    "user": {
      "id": 2,
      "name": "Administrator",
      "login": "admin",
      "email": "admin@example.com",
      "lang": "en_US",
      "tz": "Africa/Mogadishu",
      "company_id": 1,
      "company_name": "My Company"
    }
  }
}
```

Common errors:
- `401 INVALID_CREDENTIALS`
- `403 MFA_REQUIRED`
- `403 FORBIDDEN_COMPANY`
- `404 DB_NOT_FOUND`

## 2) Refresh Token

- Method: `POST`
- URL: `/api/v1/mobile/auth/refresh`
- Auth: none
- Headers:
- `Content-Type: application/json`

Request payload:
```json
{
  "db": "demo",
  "refresh_token": "REFRESH_TOKEN_VALUE"
}
```

Success response:
```json
{
  "success": true,
  "data": {
    "access_token": "NEW_ACCESS_TOKEN",
    "refresh_token": "NEW_REFRESH_TOKEN",
    "token_type": "Bearer",
    "expires_in": 900,
    "refresh_expires_in": 2592000,
    "access_expires_at": "2026-03-01 10:00:00",
    "refresh_expires_at": "2026-03-31 09:45:00",
    "user": {
      "id": 2,
      "name": "Administrator",
      "login": "admin",
      "email": "admin@example.com",
      "lang": "en_US",
      "tz": "Africa/Mogadishu",
      "company_id": 1,
      "company_name": "My Company"
    }
  }
}
```

Common errors:
- `401 INVALID_REFRESH_TOKEN`
- `404 DB_NOT_FOUND`

## 3) Current User (Me)

- Method: `GET`
- URL: `/api/v1/mobile/auth/me?db=demo`
- Auth: `Bearer <access_token>`
- Headers:
- `Authorization: Bearer ACCESS_TOKEN_VALUE`

Success response:
```json
{
  "success": true,
  "data": {
    "user": {
      "id": 2,
      "name": "Administrator",
      "login": "admin",
      "email": "admin@example.com",
      "lang": "en_US",
      "tz": "Africa/Mogadishu",
      "company_id": 1,
      "company_name": "My Company"
    },
    "session": {
      "device_uid": "flutter-device-001",
      "device_name": "Pixel 8",
      "platform": "android",
      "app_version": "1.0.0",
      "access_expires_at": "2026-03-01 10:00:00",
      "refresh_expires_at": "2026-03-31 09:45:00",
      "last_seen_at": "2026-03-01 09:50:00"
    }
  }
}
```

Common errors:
- `401 UNAUTHORIZED`
- `401 INVALID_ACCESS_TOKEN`
- `404 DB_NOT_FOUND`

## 4) Logout

- Method: `POST`
- URL: `/api/v1/mobile/auth/logout`
- Auth: `Bearer <access_token>`
- Headers:
- `Content-Type: application/json`
- `Authorization: Bearer ACCESS_TOKEN_VALUE`

Request payload:
```json
{
  "db": "demo"
}
```

Success response:
```json
{
  "success": true,
  "data": {
    "message": "Logged out successfully."
  }
}
```

Common errors:
- `401 UNAUTHORIZED`
- `401 INVALID_ACCESS_TOKEN`
- `404 DB_NOT_FOUND`

## Configurable TTL

System parameters (optional):
- `odoo_app.auth.access_ttl_minutes` (default: `15`)
- `odoo_app.auth.refresh_ttl_days` (default: `30`)
