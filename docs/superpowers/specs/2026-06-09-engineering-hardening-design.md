# Engineering Hardening Design

## Goal

Improve maintainability and security without breaking the current deployed behavior.

The project must remain runnable after every implementation phase. Refactoring must be incremental, tested, and reversible.

## Non-Goals

- No full backend rewrite.
- No database schema rewrite unless a bug requires it.
- No UI redesign.
- No changes to runtime data or uploaded files.
- No Amvera behavior changes without explicit verification.

## Safety Rules

- Make small commits after verified phases.
- Keep existing public API paths stable unless explicitly migrated.
- Prefer extracting code behind the same route behavior before changing behavior.
- Run backend tests after backend changes.
- Run frontend build after frontend changes.
- Do not remove `deploy_frontend` until the active deployment source is confirmed.
- Do not commit `.env`, runtime databases, uploads, exports, backups, virtualenvs, `node_modules`, or generated `dist`.

## Current Risks

- `backend/app/main.py` is over 6600 lines and mixes routes, authorization, file storage, notifications, exports, converter logic, tasks, chat, and admin tools.
- `backend/app/converter.py` is over 1400 lines and combines extraction, heuristics, normalization, and export logic.
- `frontend` and `deploy_frontend` duplicate app code, creating deployment drift risk.
- Legacy admin access via `X-Admin-Password` still exists as a compatibility path.
- Login has no rate limiting.
- Upload/download logic needs stronger size, extension, MIME, and safe-path checks.
- Error handling uses broad `except Exception` in several critical flows.
- Tests cover parser/converter basics but not enough auth, permissions, uploads, downloads, and CORS behavior.

## Recommended Approach

Use an incremental hardening/refactor sequence:

1. Add safety utilities and tests without moving routes.
2. Harden auth, upload, and download boundaries.
3. Extract low-risk routes from `main.py`, starting with health/admin/auth helpers.
4. Extract converter routes only after compatibility tests cover current behavior.
5. Clean frontend API/auth handling.
6. Mark or remove legacy duplicate frontend only after confirming deployment source.

This avoids a high-risk big-bang refactor while steadily improving code quality.

## Backend Design

Target structure:

```text
backend/app/core/config.py
backend/app/core/security.py
backend/app/core/rate_limit.py
backend/app/core/files.py
backend/app/api/deps.py
backend/app/api/routes/health.py
backend/app/api/routes/auth.py
backend/app/api/routes/converter.py
backend/app/services/*
backend/app/utils/*
```

Initial extraction should preserve route paths and response schemas.

`main.py` should remain the app assembly point while routes are moved gradually.

## Security Design

Add:

- In-memory login rate limiter suitable for single-container deployment.
- Configurable `MAX_UPLOAD_BYTES`.
- Allowed extension checks per upload endpoint.
- Safe path validation before every `FileResponse`.
- Production config validation for dangerous combinations:
  - wildcard CORS with credentials;
  - default `ADMIN_PASSWORD`;
  - default `DEFAULT_USER_PASSWORD`;
  - missing `APP_BASE_URL` in production.

Keep compatibility:

- Do not remove `X-Admin-Password` immediately.
- Keep it disabled by default.
- Add tests proving it is disabled by default.

## Frontend Design

Keep `frontend` as the primary app.

Improve:

- Centralize 401/403 handling in API client.
- Keep auth token and admin password session-only.
- Avoid hardcoded production backend URLs.

For `deploy_frontend`:

- Treat as legacy unless confirmed active.
- Do not delete in the first phase.

## Testing Plan

Backend tests:

- config validation;
- login rate limit;
- admin header disabled by default;
- safe path helper;
- upload size/extension validation;
- parser/converter regression tests.

Frontend checks:

- production build;
- API client behavior by static/unit test if practical.

Verification commands:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

```powershell
cd frontend
npm run build
```

## Rollout Plan

Phase 1: Add core security utilities and tests.

Phase 2: Apply upload/download guards to the highest-risk endpoints.

Phase 3: Add login rate limiting.

Phase 4: Extract low-risk routes from `main.py`.

Phase 5: Extract converter routes after coverage is sufficient.

Phase 6: Frontend API/auth cleanup and deployment-source cleanup.

Each phase ends with tests and a git commit.
