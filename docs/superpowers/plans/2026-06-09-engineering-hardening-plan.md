# Engineering Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Improve backend/frontend security and maintainability while keeping the project runnable after every phase.

**Architecture:** Add focused core utilities and tests first, then apply them to high-risk boundaries before extracting routes. Keep existing public API paths stable and use small commits after verified changes.

**Tech Stack:** FastAPI, SQLAlchemy/openpyxl, pytest, React/Vite, nginx, Docker, Amvera.

---

## Safety Constraints

- Do not change runtime data.
- Do not remove existing API paths.
- Do not delete `deploy_frontend` until active deployment source is confirmed.
- Do not refactor all of `backend/app/main.py` in one task.
- After backend changes run `cd backend; .venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider`.
- After frontend changes run `cd frontend; npm run build`.
- Commit after each verified task.

## File Structure Target

- Create `backend/app/core/rate_limit.py`: small in-memory fixed-window limiter.
- Create `backend/app/core/file_security.py`: upload size, extension, safe path helpers.
- Create `backend/tests/test_rate_limit.py`: limiter behavior.
- Create `backend/tests/test_file_security.py`: file safety behavior.
- Modify `backend/app/config.py`: add security-related env values.
- Modify `backend/app/main.py`: wire limiter and file guards without moving routes first.
- Modify `frontend/src/lib/api.ts`: centralize auth error handling.
- Modify README after behavior/config changes.

---

### Task 1: Add File Security Helpers

**Files:**
- Create: `backend/app/core/file_security.py`
- Test: `backend/tests/test_file_security.py`
- Modify: `backend/app/config.py`

- [ ] **Step 1: Write failing tests**

Create `backend/tests/test_file_security.py`:

```python
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.core.file_security import (
    ensure_allowed_suffix,
    ensure_safe_child_path,
    validate_upload_size,
)


def test_validate_upload_size_rejects_large_payload():
    with pytest.raises(HTTPException) as exc:
        validate_upload_size(b"x" * 11, max_bytes=10)
    assert exc.value.status_code == 413


def test_validate_upload_size_allows_boundary_size():
    validate_upload_size(b"x" * 10, max_bytes=10)


def test_ensure_allowed_suffix_rejects_unknown_suffix():
    with pytest.raises(HTTPException) as exc:
        ensure_allowed_suffix("payload.exe", {".pdf"})
    assert exc.value.status_code == 400


def test_ensure_safe_child_path_blocks_path_escape(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"

    with pytest.raises(HTTPException) as exc:
        ensure_safe_child_path(root, outside)
    assert exc.value.status_code == 404


def test_ensure_safe_child_path_allows_child(tmp_path):
    root = tmp_path / "root"
    child = root / "nested" / "file.txt"
    child.parent.mkdir(parents=True)
    child.write_text("ok")

    assert ensure_safe_child_path(root, child) == child.resolve()
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests\test_file_security.py -q -p no:cacheprovider
```

Expected: FAIL because `app.core.file_security` does not exist.

- [ ] **Step 3: Implement helpers**

Create `backend/app/core/file_security.py`:

```python
from __future__ import annotations

from pathlib import Path
from typing import Iterable

from fastapi import HTTPException


def validate_upload_size(content: bytes, max_bytes: int) -> None:
    if len(content) > max_bytes:
        raise HTTPException(status_code=413, detail="File is too large")


def ensure_allowed_suffix(filename: str, allowed_suffixes: Iterable[str]) -> str:
    suffix = Path(filename or "").suffix.lower()
    allowed = {item.lower() for item in allowed_suffixes}
    if suffix not in allowed:
        allowed_list = ", ".join(sorted(allowed))
        raise HTTPException(status_code=400, detail=f"Unsupported file type. Allowed: {allowed_list}")
    return suffix


def ensure_safe_child_path(root: Path, candidate: Path) -> Path:
    root_resolved = root.resolve()
    candidate_resolved = candidate.resolve()
    if candidate_resolved == root_resolved:
        return candidate_resolved
    if root_resolved not in candidate_resolved.parents:
        raise HTTPException(status_code=404, detail="File not found")
    return candidate_resolved
```

Modify `backend/app/config.py`:

```python
max_upload_bytes: int = int(os.getenv("MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))
```

- [ ] **Step 4: Verify tests pass**

Run:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests\test_file_security.py -q -p no:cacheprovider
```

Expected: PASS.

- [ ] **Step 5: Run full backend tests**

Run:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

Expected: PASS.

- [ ] **Step 6: Commit**

```powershell
git add backend/app/core/file_security.py backend/app/config.py backend/tests/test_file_security.py
git commit -m "Add backend file security helpers"
```

---

### Task 2: Add Login Rate Limiter

**Files:**
- Create: `backend/app/core/rate_limit.py`
- Test: `backend/tests/test_rate_limit.py`
- Modify: `backend/app/config.py`
- Modify: `backend/app/main.py`

- [ ] **Step 1: Write failing tests**

Create `backend/tests/test_rate_limit.py`:

```python
from app.core.rate_limit import FixedWindowRateLimiter


def test_rate_limiter_allows_within_limit():
    limiter = FixedWindowRateLimiter(max_attempts=2, window_seconds=60)

    assert limiter.hit("user", now=100.0) is True
    assert limiter.hit("user", now=101.0) is True


def test_rate_limiter_blocks_after_limit():
    limiter = FixedWindowRateLimiter(max_attempts=2, window_seconds=60)

    assert limiter.hit("user", now=100.0) is True
    assert limiter.hit("user", now=101.0) is True
    assert limiter.hit("user", now=102.0) is False


def test_rate_limiter_resets_after_window():
    limiter = FixedWindowRateLimiter(max_attempts=2, window_seconds=10)

    assert limiter.hit("user", now=100.0) is True
    assert limiter.hit("user", now=101.0) is True
    assert limiter.hit("user", now=111.0) is True
```

- [ ] **Step 2: Run test to verify it fails**

Run:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests\test_rate_limit.py -q -p no:cacheprovider
```

Expected: FAIL because `app.core.rate_limit` does not exist.

- [ ] **Step 3: Implement limiter**

Create `backend/app/core/rate_limit.py`:

```python
from __future__ import annotations

from dataclasses import dataclass
from threading import Lock
from time import time


@dataclass
class _Bucket:
    started_at: float
    count: int = 0


class FixedWindowRateLimiter:
    def __init__(self, max_attempts: int, window_seconds: int) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._buckets: dict[str, _Bucket] = {}
        self._lock = Lock()

    def hit(self, key: str, now: float | None = None) -> bool:
        current = time() if now is None else now
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None or current - bucket.started_at >= self.window_seconds:
                self._buckets[key] = _Bucket(started_at=current, count=1)
                return True
            if bucket.count >= self.max_attempts:
                return False
            bucket.count += 1
            return True
```

Modify `backend/app/config.py`:

```python
login_rate_limit_attempts: int = int(os.getenv("LOGIN_RATE_LIMIT_ATTEMPTS", "10"))
login_rate_limit_window_seconds: int = int(os.getenv("LOGIN_RATE_LIMIT_WINDOW_SECONDS", "60"))
```

- [ ] **Step 4: Wire limiter to `/auth/login`**

In `backend/app/main.py`:

```python
from .core.rate_limit import FixedWindowRateLimiter

login_rate_limiter = FixedWindowRateLimiter(
    settings.login_rate_limit_attempts,
    settings.login_rate_limit_window_seconds,
)
```

In `auth_login()` before reading users:

```python
username = payload.username.strip().lower()
if not login_rate_limiter.hit(username or "unknown"):
    raise HTTPException(status_code=429, detail="Too many login attempts")
```

Remove duplicate later `username = ...` assignment if present.

- [ ] **Step 5: Verify targeted and full tests**

Run:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests\test_rate_limit.py -q -p no:cacheprovider
.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

Expected: PASS.

- [ ] **Step 6: Commit**

```powershell
git add backend/app/core/rate_limit.py backend/app/config.py backend/app/main.py backend/tests/test_rate_limit.py
git commit -m "Add login rate limiting"
```

---

### Task 3: Apply Upload Guards to Converter Preview

**Files:**
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_converter_upload_security.py`

- [ ] **Step 1: Write failing tests**

Create `backend/tests/test_converter_upload_security.py` with direct calls to `converter_preview()` using `UploadFile`.

Test cases:

- rejects `.exe`;
- rejects file above `settings.max_upload_bytes` using monkeypatch;
- still accepts minimal `.xlsx` by using an in-memory workbook if practical.

- [ ] **Step 2: Run tests to verify failure**

Run:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests\test_converter_upload_security.py -q -p no:cacheprovider
```

Expected: FAIL because current route lacks guards.

- [ ] **Step 3: Apply guards in `converter_preview()`**

In `backend/app/main.py`, import:

```python
from .core.file_security import ensure_allowed_suffix, validate_upload_size
```

In `converter_preview()`:

```python
content = file.file.read()
validate_upload_size(content, settings.max_upload_bytes)
suffix = ensure_allowed_suffix(file.filename or "", {".pdf", ".xlsx", ".xlsm"})
```

Keep the rest of the function behavior unchanged.

- [ ] **Step 4: Verify**

Run:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests\test_converter_upload_security.py -q -p no:cacheprovider
.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add backend/app/main.py backend/tests/test_converter_upload_security.py
git commit -m "Guard converter uploads"
```

---

### Task 4: Add Safe FileResponse Helper and Apply to High-Risk Downloads

**Files:**
- Modify: `backend/app/core/file_security.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_file_security.py`

- [ ] **Step 1: Extend tests**

Add a test for a helper:

```python
def test_safe_file_response_path_requires_existing_child(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    missing = root / "missing.txt"

    with pytest.raises(HTTPException) as exc:
        ensure_existing_safe_file(root, missing)
    assert exc.value.status_code == 404
```

- [ ] **Step 2: Implement `ensure_existing_safe_file()`**

In `backend/app/core/file_security.py`:

```python
def ensure_existing_safe_file(root: Path, candidate: Path) -> Path:
    safe = ensure_safe_child_path(root, candidate)
    if not safe.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return safe
```

- [ ] **Step 3: Apply to focused endpoints**

Apply first only to endpoints already returning stored upload paths:

- `/supply-report/documents/{doc_id}`;
- `/assignments/{assignment_id}/file`;
- `/assignments/{assignment_id}/result`;
- `/chat/messages/{message_id}/file/{file_id}`;

Before `FileResponse(stored_path, ...)`:

```python
stored_path = ensure_existing_safe_file(settings.uploads_dir, Path(stored_path))
```

- [ ] **Step 4: Verify**

Run:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add backend/app/core/file_security.py backend/app/main.py backend/tests/test_file_security.py
git commit -m "Guard stored file downloads"
```

---

### Task 5: Production Config Validation

**Files:**
- Modify: `backend/app/config.py`
- Test: `backend/tests/test_security_config.py`
- Modify: `.env.example`
- Modify: `README.md`

- [ ] **Step 1: Add failing tests**

Add tests for:

- wildcard CORS with credentials rejected in production;
- default admin password rejected in production;
- default user password rejected in production.

- [ ] **Step 2: Implement validation helper**

In `backend/app/config.py`:

```python
environment: str = os.getenv("APP_ENV", "development").lower()

def validate_production_settings(settings: Settings) -> None:
    if settings.environment != "production":
        return
    if "*" in parse_cors_origins(settings.cors_origins):
        raise RuntimeError("CORS_ORIGINS cannot be '*' in production")
    if settings.admin_password in {"admin", "change-me"}:
        raise RuntimeError("ADMIN_PASSWORD must be changed in production")
    if settings.default_user_password == "change-me":
        raise RuntimeError("DEFAULT_USER_PASSWORD must be changed in production")
```

Call after `settings = Settings()`:

```python
validate_production_settings(settings)
```

- [ ] **Step 3: Update docs**

Add `APP_ENV=production` to Amvera README section.

- [ ] **Step 4: Verify**

Run:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

Expected: PASS.

- [ ] **Step 5: Commit**

```powershell
git add backend/app/config.py backend/tests/test_security_config.py .env.example README.md
git commit -m "Validate production security config"
```

---

### Task 6: Frontend API Error Handling

**Files:**
- Modify: `frontend/src/lib/api.ts`
- Test/Verify: `npm run build`

- [ ] **Step 1: Add typed API error**

In `frontend/src/lib/api.ts`, add:

```ts
export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}
```

Throw `ApiError` instead of `Error`.

- [ ] **Step 2: Centralize 401 cleanup**

If response status is `401`, clear session auth token/admin password before throwing.

Keep this local to API client first; do not redirect globally in this task.

- [ ] **Step 3: Verify build**

Run:

```powershell
cd frontend
npm run build
```

Expected: PASS.

- [ ] **Step 4: Commit**

```powershell
git add frontend/src/lib/api.ts
git commit -m "Improve frontend API error handling"
```

---

### Task 7: Route Extraction Pilot

**Files:**
- Create: `backend/app/api/__init__.py`
- Create: `backend/app/api/routes/__init__.py`
- Create: `backend/app/api/routes/health.py`
- Modify: `backend/app/main.py`
- Test: backend tests

- [ ] **Step 1: Create route module**

Create `backend/app/api/routes/health.py`:

```python
from __future__ import annotations

from typing import Dict

from fastapi import APIRouter

router = APIRouter()


@router.get("/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}
```

- [ ] **Step 2: Wire router in `main.py`**

Import:

```python
from .api.routes.health import router as health_router
```

After app/middleware setup:

```python
app.include_router(health_router)
```

Remove the old inline `/health` function only.

Do not move `/health/db` yet because it depends on current `settings`.

- [ ] **Step 3: Verify**

Run:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

Expected: PASS.

- [ ] **Step 4: Commit**

```powershell
git add backend/app/api backend/app/main.py
git commit -m "Extract health route"
```

---

## Final Verification

After all tasks:

```powershell
cd backend
.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider
```

```powershell
cd frontend
npm run build
```

```powershell
git status --short --ignored
```

Expected:

- tests pass;
- frontend builds;
- only ignored runtime/generated files remain outside git;
- no `.env`, uploads, databases, backups, `node_modules`, `.venv`, or `dist` are tracked.
