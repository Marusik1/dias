# EDO specification/procurement app

В проекте два основных приложения:

- `backend` - FastAPI API, хранение данных в PostgreSQL или локальном файле.
- `frontend` - React/Vite интерфейс.

Отдельный мини-сайт распознавания спецификаций находится в `spec_recognizer_site`.

## Локальный запуск

Backend:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Frontend:

```powershell
cd frontend
npm ci
npm run dev
```

## Переменные окружения

Создай локальный `.env` из `.env.example` и заполни реальные значения только локально или в панели деплоя:

```powershell
Copy-Item .env.example .env
```

Ключевые переменные:

- `DATABASE_URL` - PostgreSQL URL, если используется Postgres.
- `ADMIN_PASSWORD` - пароль пользователя `admin`.
- `DEFAULT_USER_PASSWORD` - временный пароль для новых дефолтных пользователей.
- `CORS_ORIGINS` - список разрешённых frontend origin через запятую.
- `APP_BASE_URL` - публичный URL frontend.
- `SMTP_*`, `TELEGRAM_*` - внешние интеграции.

## GitHub hygiene

Не коммитить:

- `.env`
- `.backups`
- `node_modules`
- `.venv`
- runtime data: uploads, exports, trash, db snapshots
- пользовательские PDF/XLSX/ZIP из корня проекта

Перед публикацией проверь:

```powershell
rg -n "PASSWORD|TOKEN|SECRET|DATABASE_URL|SMTP_PASS|TELEGRAM_BOT_TOKEN" . --glob "!frontend/node_modules/**" --glob "!backend/.venv/**" --glob "!.venv/**" --glob "!.backups/**"
```

## Amvera

Backend Docker config использует `backend/Dockerfile`, порт контейнера `8000`.

Frontend Docker config использует `frontend/Dockerfile`, порт контейнера `80`.

Для frontend обязательно задай runtime env:

```text
VITE_API_URL=https://your-backend-domain
```

Для backend задай:

```text
APP_ENV=production
DATABASE_URL=postgresql://user:password@host:5432/dbname?sslmode=require
CORS_ORIGINS=https://your-frontend-domain
APP_BASE_URL=https://your-frontend-domain
ADMIN_PASSWORD=change-this
DEFAULT_USER_PASSWORD=change-this-too
ALLOW_ADMIN_HEADER=false
MAX_UPLOAD_BYTES=26214400
LOGIN_RATE_LIMIT_ATTEMPTS=10
LOGIN_RATE_LIMIT_WINDOW_SECONDS=60
```

Production startup fails fast when `APP_ENV=production` and unsafe defaults are used:

- `CORS_ORIGINS=*`
- `ADMIN_PASSWORD=admin` or `ADMIN_PASSWORD=change-me`
- `DEFAULT_USER_PASSWORD=change-me`
