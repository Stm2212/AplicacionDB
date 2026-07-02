# Changelog

## [1.4.0] - 2026-06-23

### Added
- Feature "Información Empresarial": `CompanyInfoModel`, `CompanyInfoRepository`, `CompanyInfoResponse`/`CompanyInfoUpdate`
- `GET /api/v1/admin/company-info` y `PUT /api/v1/admin/company-info` (admin/super_admin only)
- Frontend: card dinámica con datos de la empresa + modal de edición para administradores
- Funciones `loadCompanyInfo`, `editCompanyInfo`, `saveCompanyInfo`, `closeCompanyModal` en script.js

### Changed
- Documentación actualizada: README.md, CHANGELOG.md, docs/implementation.md, docs/architecture.md

## [1.3.0] - 2026-06-23

### Added
- 15 backend tests: 6 WebSocket integration (/dashboard/ws) + 9 AuthService (update_profile, change_password, delete_account)
- 30 frontend tests (vitest + jsdom): api.test.js, utils.test.js, realtime.test.js
- mypy type checker configuration (pyproject.toml + pre-commit hook)
- Frontend test scripts: `npm test` (vitest run), `npm run test:watch`

### Changed
- `MessageResponse` no longer includes `status_code` field — simplified API responses
- Ruff target-version updated to `py314` (Python 3.14)
- Ruff 0.6.0 → 0.15.14, pre-commit-hooks 4.6.0 → 5.0.0
- `python:3.12-slim` → `python:3.14-slim` in Dockerfiles
- `.pre-commit-config.yaml`: added mypy hook, updated hook versions
- Removed `AsyncGenerator[X, None]` — default type arguments no longer needed (UP043)
- 4 empty `catch {}` blocks replaced with `console.warn` in frontend JS files

### Removed
- Dead method `AuthService.create_user_as_admin()` and its orphaned imports
- Redundant `status_code` field from `MessageResponse` schema
- Duplicated batch loop in `DataRepository.purge()` — now delegates to `purge_filtered()`

### Fixed
- Generic `except Exception` narrowed to `except SQLAlchemyError` (3x in user_repository.py) and `except PyMongoError` (2x in migrator.py)
- WebSocket heartbeat keeps `except Exception` with explicit logging (critical path)

## [1.2.0] - 2026-06-17

### Added
- Device ownership with `owner_id`: viewers manage only their own devices; admins manage all.
- Soft delete for devices via `deleted_at` and `deleted_by`; historical readings are preserved.
- `sensor_audit_logs` collection for create/update/delete audit events.
- MongoDB migrations for sensor ownership and audit indexes.
- Authenticated WebSocket validation against active PostgreSQL users.
- Rate limiting and Prometheus `/metrics` implementation.
- Expanded tests for ownership, soft delete and audit behavior: total 121 tests.

### Changed
- Frontend shows `Mis Dispositivos` for viewers and `Gestionar Dispositivos` for admins.
- Protected API calls now consistently use bearer authentication.
- Device deletion no longer removes MongoDB documents physically.
- Documentation updated across README, docs and document sources.

## [1.1.0] - 2026-06-16

### Added
- 26 new tests (MQTT client, WebSocket manager): total 77 tests, 73% coverage
- WebSocket exponential backoff (1s→30s + jitter) replaces fixed 3s retry
- Custom entrypoint script for Mosquitto to auto-generate password file at startup
- docs/architecture.md with 4 Mermaid diagrams (system, data flow, request flow, layers)
- Configuration files: .editorconfig, .pre-commit-config.yaml, Makefile, .gitattributes
- Prometheus + Grafana under `profiles: ["monitoring"]` in docker-compose.yml
- docker/prometheus.yml scrape config
- CSP (Content-Security-Policy) and HSTS headers in nginx.conf

### Changed
- ruff format applied to all 55 Python files for consistent code style
- mosquitto service: custom entrypoint via volume mount for auto-generated password file
- .env MQTT_USERNAME/MQTT_PASSWORD defaults: "" → "iot_device"/"iot_pass"
- Backend config MQTT defaults set in backend/core/config.py
- CI pipeline: added ruff format --check and --cov=backend
- Frontend build verified with Vite 6 + Chart.js
- Mosquitto healthcheck fixed with -u/-P authentication flags
- All documentation files audited and updated (README, docs/, document/)

### Removed
- - `entrypoint:` override and volume mount for entrypoint (now in entrypoint script)

## [1.0.1] - 2025-07-15

### Added
- MQTT authentication: broker now requires username/password (iot_device/iot_pass)
- Password file auto-generated via entrypoint script at container start
- .editorconfig, .pre-commit-config.yaml, Makefile, LICENSE, CONTRIBUTING.md
- GitHub issue templates (bug report + feature request)
- pytest-cov configuration in pyproject.toml
- CSP (Content-Security-Policy) and HSTS headers in nginx.conf

### Changed
- XSS sanitization: replaced innerHTML with DOM API + dataset attributes in
  renderSensorList() (frontend/script.js)
- MQTT_USERNAME/MQTT_PASSWORD defaults set to iot_device/iot_pass
- .env.example updated with default MQTT credentials
- Documentation updated to reflect authenticated MQTT

### Fixed
- README/docs discrepancies after code audit (MQTT topics, PostgreSQL schema,
  CORS origins, auth levels, project tree)

## [1.0.0] - 2025-06-30

### Added
- Initial release: FastAPI backend, ESP32 MQTT ingestion, MongoDB + PostgreSQL,
  WebSocket real-time updates, SPA frontend (Chart.js), Docker Compose setup
