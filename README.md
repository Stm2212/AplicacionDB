# IoT Dashboard

Dashboard de monitoreo ambiental IoT. ESP32 publica lecturas de temperatura y humedad vía MQTT a un broker Mosquitto. Un backend FastAPI consume, almacena datos de sensores en MongoDB, gestiona usuarios en PostgreSQL y expone API REST + WebSocket. Frontend SPA servido por Nginx con proxy reverso.

## Tabla de Contenidos

- [Arquitectura](#arquitectura)
- [Tech Stack](#tech-stack)
- [Quick Start](#quick-start)
- [Estructura del Proyecto](#estructura-del-proyecto)
- [Base de Datos](#base-de-datos)
- [API Reference](#api-reference)
- [MQTT Pipeline](#mqtt-pipeline)
- [WebSocket](#websocket)
- [Autenticación y Roles](#autenticación-y-roles)
- [Monitoreo](#monitoreo)
- [Seguridad](#seguridad)
- [Docker](#docker)
- [Variables de Entorno](#variables-de-entorno)
- [Scripts](#scripts)
- [Desarrollo](#desarrollo)
- [Troubleshooting](#troubleshooting)

---

## Arquitectura

```
┌──────────────┐     ┌───────────────┐     ┌────────────┐     ┌──────────────────┐
│   ESP32      │────▶│   Mosquitto   │────▶│  Backend   │◀───▶│   Nginx          │
│  (sensors)   │MQTT │   (MQTT v5)   │     │ (FastAPI)  │     │ (frontend:80)    │
└──────────────┘     └───────────────┘     └──┬──┬───────┘     └──────┬───────────┘
                                                │  │                   │
                                        ┌───────▼──▼───────┐    ┌─────▼──────┐
                                        │  MongoDB 7       │    │  Browser   │
                                        │  (sensores/datos) │    │ (WebSocket)│
                                        │                  │    └────────────┘
                                        │  PostgreSQL 16   │
                                        │  (usuarios/auth) │
                                        └──────────────────┘
```

### Flujo de datos

1. **ESP32** lee sensores y publica JSON por MQTT en topics separados (`{sensor_id}/report/temperature`, `{sensor_id}/report/humidity`)
2. **Mosquitto** recibe y reenvía a suscriptores
3. **Backend** (asyncio-mqtt) consume los mensajes, los valida con Pydantic y los persiste en MongoDB (`sensor_data`)
4. **Backend** transmite en vivo vía WebSocket a los clientes conectados
5. **Frontend** consulta REST API y recibe updates por WebSocket
6. **Nginx** sirve el frontend estático y redirige `/api/*` + WebSocket al backend
7. **Base de datos híbrida:** PostgreSQL almacena usuarios y autenticación; MongoDB almacena sensores y lecturas

---

## Tech Stack

| Componente | Tecnología |
|------------|------------|
| Framework | FastAPI (Python ≥3.14) |
| Base de datos (usuarios) | PostgreSQL 16 / SQLAlchemy 2.0 (async) + asyncpg |
| Base de datos (sensores) | MongoDB 7 / Motor (async) |
| Broker MQTT | Eclipse Mosquitto 2 |
| Cliente MQTT | asyncio-mqtt + paho-mqtt |
| Autenticación | JWT (python-jose) + bcrypt |
| Rate Limiting | slowapi |
| Logging | loguru |
| Validación | Pydantic v2 |
| Frontend | Nginx + Vite + HTML/CSS/JS ES modules |
| Gráficos | Chart.js 4 (líneas, tiempo real) |
| Bundler | Vite 6 |
| Testing (frontend) | Vitest 3 + jsdom |
| Type checker | mypy 1.15 |
| Monitoreo | Prometheus (/metrics) |
| Contenedores | Docker / docker-compose |

---

## Quick Start

```bash
# 1. Clonar y configurar
git clone <repo> && cd iot-dashboard
cp .env.example .env

# 2. Lanzar servicios (MongoDB + PostgreSQL + Mosquitto + Backend + Frontend)
docker compose up -d

# 3. Sembrar datos de ejemplo
docker compose exec backend python /app/scripts/seed_data.py

# 4. Abrir
start http://localhost
```

| URL | Descripción |
|-----|-------------|
| `http://localhost` | Dashboard IoT |
| `http://localhost/docs` | Swagger UI (solo con DEBUG=true) |
| `http://localhost/redoc` | ReDoc (solo con DEBUG=true) |
| `http://localhost/health` | Health check |
| `http://localhost/metrics` | Prometheus metrics |

### Setup manual (sin Docker)

```bash
python -m venv venv && venv/Scripts/activate
pip install -e ".[dev]"
cp .env.example .env
# Editar .env: MONGODB_URL=mongodb://localhost:27017, DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/iot_users, MQTT_BROKER=localhost
python -m scripts.seed_data
python -m backend.main
```

---

## Estructura del Proyecto

```
.
├── backend/
│   ├── main.py                     # Entry point FastAPI + lifespan
│   ├── api/
│   │   ├── deps.py                 # Dependency injection container
│   │   ├── v1/
│   │   │   ├── auth.py             # POST /auth/register, login, refresh, me
│   │   │   ├── sensors.py          # CRUD /sensors + stats
│   │   │   ├── data.py             # POST+GET /data, latest, export, trigger
│   │   │   ├── dashboard.py        # GET /dashboard/stats, WS /dashboard/ws
│   │   │   └── admin.py            # POST /admin/purge, GET users, disable, GET/PUT /admin/company-info
│   │   └── websocket/
│   │       └── manager.py          # WebSocket broadcast + heartbeat
│   ├── core/
│   │   ├── config.py               # Settings + Docker secrets support
│   │   ├── exceptions.py           # Manejadores globales de errores
│   │   ├── logging.py              # loguru (stdout/file según IN_DOCKER)
│   │   ├── roles.py                # Jerarquía de roles y permisos
│   │   └── security.py             # JWT + bcrypt
│   ├── domain/
│   │   ├── models.py               # UserModel, SensorModel, SensorAuditLogModel, SensorDataModel, CompanyInfoModel
│   │   ├── schemas.py              # Pydantic request/response schemas
│   │   └── services/
│   │       ├── admin_service.py    # Gestión de usuarios por admin
│   │       ├── auth_service.py     # Registro, login, tokens, perfil
│   │       ├── sensor_service.py   # CRUD dispositivos + ownership + audit
│   │       └── data_service.py     # CRUD datos, dashboard, export, purge
│   └── infrastructure/
│       ├── database/
│       │   ├── mongo.py            # Motor async connection manager (MongoDB)
│       │   ├── sql.py              # SQLAlchemy async engine + session (PostgreSQL)
│       │   ├── sql_models.py       # ORM models (UserTable)
│       │   ├── migrator.py         # Sistema de migraciones MongoDB
│       │   └── migrations/
│       │       └── 001_initial_indexes.py
│       ├── mqtt/
│       │   └── client.py           # MQTT con reconexión + sanitización
│       └── repositories/
│           ├── base.py             # BaseRepository genérico (MongoDB)
│           ├── user_repository.py  # SQLAlchemy async (PostgreSQL)
│           ├── sensor_repository.py
│           ├── sensor_audit_repository.py
│           ├── data_repository.py
│           └── company_info_repository.py
├── tests/
│   ├── conftest.py                 # Fixtures compartidos
│   ├── test_api/                   # Tests de API (httpx + asgi-lifespan)
│   │   ├── test_admin.py
│   │   ├── test_auth.py
│   │   ├── test_data.py
│   │   ├── test_dashboard.py
│   │   ├── test_sensors.py
│   │   └── test_websocket.py
│   └── test_services/              # Tests de servicios (mocks)
│       ├── test_admin_service.py
│       ├── test_auth_service.py
│       ├── test_sensor_service.py
│       ├── test_data_service.py
│       └── test_mqtt_client.py
├── frontend/
│   ├── index.html                  # SPA dashboard (login, tabla, chart, filtros)
│   ├── api.js                      # Sesión HttpOnly, refresh, logout, fetch autenticado
│   ├── chart.js                    # Chart.js, carga inicial y actualizaciones en tiempo real
│   ├── realtime.js                 # WebSocket connection management + reconnect
│   ├── sensors.js                  # CRUD sensores, modal, render list
│   ├── utils.js                    # Utilidades: escHtml, showToast, formatFecha
│   ├── script.js                   # ES module: UI, auth, modales, stats, paginación
│   ├── style.css                   # Tema oscuro con acentos naranja
│   ├── nginx.conf                  # Proxy reverso + security headers (dev)
│   ├── nginx.prod.conf             # Proxy reverso + security headers (producción)
│   ├── package.json                # Vite + Chart.js + Vitest
│   ├── vite.config.js              # Build config + dev proxy + vitest
│   ├── api.test.js                 # Tests: sesión, fetchWithAuth, logout
│   ├── utils.test.js               # Tests: escHtml, formatFecha, showToast
│   ├── realtime.test.js            # Tests: WS connect, onmessage, reconnect
│   ├── vite.config.js              # Build config + dev proxy
│   ├── dist/                       # Build output (generated)
│   └── static/img/
│       └── logo.png
├── docker/
│   ├── Dockerfile                  # Backend multi-stage build
│   ├── Dockerfile.frontend         # Multi-stage: node build → nginx serve
│   ├── mosquitto.conf              # Configuración personalizada del broker MQTT
│   ├── mosquitto-entrypoint.sh     # Entrypoint que genera password file
│   └── prometheus.yml              # Scrape config para Prometheus
├── docs/
│   ├── architecture.md             # Diagramas Mermaid de arquitectura
│   ├── implementation.md           # Documento de implementación detallado
│   ├── mqtt.md                     # Manual de configuración MQTT
│   └── ieee_report.md              # Reporte estilo IEEE
├── document/
│   ├── contenido.md                # Documento técnico completo (fuente)
│   └── generate_pdf.py             # Script para generar PDF
├── scripts/
│   ├── seed_data.py                # Siembra datos de ejemplo
│   ├── create_admin.py             # Crea usuario admin
│   ├── test_mqtt.py                # Test pipeline MQTT → MongoDB
│   └── smoke_test.sh               # Smoke test Docker compose
├── .editorconfig                   # Configuración de editor
├── .pre-commit-config.yaml         # Hooks de pre-commit
├── .gitattributes                  # Atributos git
├── Makefile                        # Comandos comunes (dev, lint, test, docker)
├── CHANGELOG.md                    # Historial de versiones
├── CONTRIBUTING.md                 # Guía de contribución
├── LICENSE                         # MIT License
├── docker-compose.yml              # Servicios con healthchecks + monitoring profile
├── docker-compose.prod.yml         # Despliegue producción
├── pyproject.toml                  # Dependencias y tooling
├── .env.example                    # Template de variables de entorno
├── .dockerignore
├── .gitignore
└── README.md
```

---

## Base de Datos

El sistema usa dos motores de base de datos:

| Datos | Motor | Propósito |
|-------|-------|-----------|
| Usuarios y autenticación | **PostgreSQL 16** | Tabla `users` con SQLAlchemy 2.0 async |
| Sensores, lecturas y auditoría | **MongoDB 7** | Colecciones `sensors`, `sensor_data`, `sensor_audit_logs`, `company_info` |

---

### PostgreSQL — `users`

Almacena cuentas del sistema (autenticación y roles).

| Columna | Tipo | Constraint |
|---------|------|------------|
| `id` | UUID | `PRIMARY KEY`, default Python `uuid.uuid4()` |
| `full_name` | VARCHAR(255) | `NOT NULL`, default `''` — nombre completo del usuario |
| `username` | VARCHAR(50) | **UNIQUE**, `NOT NULL`, indexado |
| `email` | VARCHAR(255) | **UNIQUE**, `NOT NULL`, indexado |
| `hashed_password` | VARCHAR(255) | `NOT NULL` — bcrypt |
| `role` | VARCHAR(20) | `NOT NULL`, default `'viewer'`, CHECK constraint `ck_user_role` |
| `disabled` | BOOLEAN | `NOT NULL`, default `false` |
| `created_at` | TIMESTAMPTZ | `NOT NULL`, default Python UTC now |
| `updated_at` | TIMESTAMPTZ | `NOT NULL`, default Python UTC now, actualizado en cada update |

**Migraciones:** SQLAlchemy (`Base.metadata.create_all`) o Alembic.

---

### MongoDB — `IoT`

Base de datos MongoDB: **`IoT`**

#### `sensors`

Registro de sensores disponibles.

| Campo | Tipo | Constraint |
|-------|------|------------|
| `_id` | ObjectId | |
| `name` | string | **índice único** |
| `mqtt_topic_prefix` | string | **índice único** — ej: `"esp32-01"` |
| `owner_id` | string | ID del usuario dueño; sensores legacy usan `"system"` |
| `location` | string? | ej: `"Oficina A"` |
| `sensor_type` | string | `"temperature_humidity"` por defecto |
| `active` | bool | `true` por defecto |
| `created_at` | datetime | |
| `updated_at` | datetime | |
| `deleted_at` | datetime? | soft delete; `null` si está activo |
| `deleted_by` | string? | usuario que eliminó el dispositivo |

**Índices:** `name` (único), `mqtt_topic_prefix` (único), `owner_id`, `deleted_at`

#### `sensor_data`

Lecturas de temperatura y humedad (colección principal de datos).

| Campo | Tipo | Constraint |
|-------|------|------------|
| `_id` | ObjectId | |
| `sensor_id` | string | Referencia al sensor |
| `temperature` | float | Validado -50..150 |
| `humidity` | float | Validado 0..100 |
| `timestamp` | datetime | |

**Índices:** `timestamp` (descendente), `(sensor_id, timestamp)` (compuesto descendente)

#### `sensor_audit_logs`

Auditoría de cambios sobre dispositivos.

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `_id` | ObjectId | |
| `sensor_id` | string | Dispositivo afectado |
| `user_id` | string | Usuario que ejecutó la acción |
| `action` | string | `created`, `updated`, `deleted` |
| `changes` | object | Snapshot `before`/`after` cuando aplica |
| `created_at` | datetime | Fecha UTC del evento |

**Índices:** `(sensor_id, created_at)`, `(user_id, created_at)`

#### `_migrations`

Registro de migraciones aplicadas (sistema interno).

| Campo | Tipo |
|-------|------|
| `name` | string |
| `applied_at` | string (ISO datetime) |

#### `company_info`

Documento único con la información de la empresa (actualizable por administradores).

| Campo | Tipo | Descripción |
|-------|------|-------------|
| `_id` | ObjectId | |
| `address` | string | Dirección |
| `manager` | string | Jefe a cargo |
| `branch` | string | Sucursal |
| `company_name` | string | Nombre de la empresa |
| `updated_at` | datetime | Última actualización |
| `updated_by` | string | ID del usuario que actualizó |

### Modelos Pydantic

Los modelos se definen en `backend/domain/models.py`:

```python
class UserModel(BaseModel):
    id: str | None = None
    username: str
    email: str
    hashed_password: str
    role: str = "viewer"
    disabled: bool = False
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)

class SensorModel(BaseModel):
    id: str | None = None
    name: str
    mqtt_topic_prefix: str
    owner_id: str = "system"
    location: str | None = None
    sensor_type: str = "temperature_humidity"
    active: bool = True
    created_at: datetime = Field(default_factory=_utc_now)
    updated_at: datetime = Field(default_factory=_utc_now)
    deleted_at: datetime | None = None
    deleted_by: str | None = None

class SensorAuditLogModel(BaseModel):
    id: str | None = None
    sensor_id: str
    user_id: str
    action: str
    changes: dict = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=_utc_now)

class SensorDataModel(BaseModel):
    id: str | None = None
    sensor_id: str
    temperature: float
    humidity: float
    timestamp: datetime = Field(default_factory=_utc_now)

class CompanyInfoModel(BaseModel):
    id: str | None = None
    address: str = ""
    manager: str = ""
    branch: str = ""
    company_name: str = ""
    updated_at: datetime = Field(default_factory=_utc_now)
    updated_by: str = ""
```

### Sistema de Migraciones

#### MongoDB

Las migraciones se ejecutan automáticamente al iniciar el backend (en el lifespan de FastAPI).

- **Ubicación:** `backend/infrastructure/database/migrations/`
- **Formato:** `NNN_nombre.py` con función `async def up(db: AsyncIOMotorDatabase)`
- **Control:** colección `_migrations` que registra las aplicadas
- **Ejecución:** `backend/infrastructure/database/migrator.py`

Las migraciones se aplican en orden alfabético. Si una falla, se loguea el error y se detiene la inicialización.

#### PostgreSQL

Las tablas se crean automáticamente al iniciar el backend mediante `SQLDatabaseManager.init_tables()`. Para producción se recomienda usar Alembic.

---

## API Reference

Todos los endpoints bajo `/api/v1/`. Prefijo base: `http://localhost` (o el host del frontend).

### Health

```
GET /health
```

Respuesta:
```json
{"status": "healthy", "mongodb": "connected", "postgresql": "connected", "version": "1.0.0"}
```

### Prometheus Metrics

```
GET /metrics
```

Expone métricas estándar de Prometheus para el backend (request count, latency, etc).

### Autenticación

#### `POST /api/v1/auth/register`

Registra un nuevo usuario. **El primer usuario registrado se convierte automáticamente en `admin`.** Una vez que existe al menos un usuario, el registro se cierra y solo un admin puede crear usuarios desde el panel.

El backend devuelve los tokens en la respuesta para clientes externos y también configura cookies HttpOnly (`access_token`, `refresh_token`) para el frontend.

```json
// Request
{"full_name": "Juan Perez", "username": "juan", "email": "juan@ejemplo.com", "password": "secreta123"}
// Response 200
{"access_token": "eyJ...", "refresh_token": "eyJ...", "token_type": "bearer"}
// Error 403 (registro cerrado)
{"detail": "Registration is closed. Contact your administrator."}
```

#### `POST /api/v1/auth/login`

Inicia sesión.

El frontend usa las cookies HttpOnly configuradas por el backend; no guarda JWT en `localStorage`.

```json
// Request
{"username": "juan", "password": "secreta123"}
// Response 200
{"access_token": "eyJ...", "refresh_token": "eyJ...", "token_type": "bearer"}
// Error 401
{"detail": "Invalid username or password"}
```

#### `POST /api/v1/auth/refresh`

Refresca el token de acceso usando la cookie HttpOnly `refresh_token` o, para clientes externos, un `refresh_token` en el body.

```json
// Request
{"refresh_token": "eyJ..."}
// Response 200
{"access_token": "eyJ...", "refresh_token": "eyJ...", "token_type": "bearer"}
```

#### `GET /api/v1/auth/me`

Devuelve el perfil del usuario autenticado.

```
Authorization: Bearer <token>
```

El frontend normalmente no envía este header: autentica por cookie HttpOnly.

```json
// Response 200
{"id": "...", "full_name": "Juan Perez", "username": "juan", "email": "juan@ejemplo.com", "role": "admin", "disabled": false}
```

#### `POST /api/v1/auth/logout`

Cierra sesión y limpia cookies HttpOnly.

```json
// Response 200
{"message": "Logged out"}
```

#### `PUT /api/v1/auth/me`

Actualiza el perfil del usuario autenticado (full_name, username y/o email).

```
Authorization: Bearer <token>
```

```json
// Request
{"full_name": "Nuevo Nombre", "username": "nuevo_nombre", "email": "nuevo@email.com"}
// Response 200
{"id": "...", "full_name": "Nuevo Nombre", "username": "nuevo_nombre", "email": "nuevo@email.com", "role": "viewer", "disabled": false}
```

#### `POST /api/v1/auth/change-password`

Cambia la contraseña del usuario autenticado. Requiere la contraseña actual.

```
Authorization: Bearer <token>
```

```json
// Request
{"current_password": "vieja123", "new_password": "nueva456"}
// Response 200
{"message": "Password changed successfully"}
```

#### `DELETE /api/v1/auth/me`

Elimina la cuenta del usuario autenticado.

```
Authorization: Bearer <token>
```

```json
// Response 200
{"message": "Account deleted successfully"}
```

### Sensores

#### `POST /api/v1/sensors`

Crea un nuevo dispositivo para el usuario autenticado. Admin también puede crear dispositivos; el backend asigna `owner_id` automáticamente.

```
Authorization: Bearer <token>
```

```json
// Request
{"name": "Sensor Garage", "location": "Garage", "sensor_type": "temperature_humidity", "mqtt_topic_prefix": "esp32-garage"}
// Response 200
{"id": "...", "name": "Sensor Garage", "owner_id": "...", "location": "Garage", "sensor_type": "temperature_humidity", "mqtt_topic_prefix": "esp32-garage", "active": true, "created_at": "...", "updated_at": "..."}
```

Efecto adicional: inserta un evento `created` en `sensor_audit_logs`.

#### `GET /api/v1/sensors`

Lista dispositivos. Viewer ve solo sus propios dispositivos no eliminados; admin ve todos los no eliminados.

```
Authorization: Bearer <token>
GET /api/v1/sensors?active_only=true
```

```json
// Response 200
[{"id": "...", "name": "Sensor Garage", ...}]
```

#### `GET /api/v1/sensors/{sensor_id}`

Obtiene un dispositivo por ID. Viewer solo puede acceder a dispositivos propios; admin puede acceder a todos.

```json
// Response 200
{"id": "...", "name": "Sensor Garage", ...}
// Error 404
{"detail": "Sensor '...' not found"}
```

#### `PATCH /api/v1/sensors/{sensor_id}`

Actualiza un dispositivo. Viewer puede editar dispositivos propios; admin puede editar cualquiera.

```
Authorization: Bearer <token>
```

```json
// Request
{"name": "Nuevo Nombre", "active": false}
// Response 200
{"id": "...", "name": "Nuevo Nombre", "active": false, ...}
```

Efecto adicional: inserta un evento `updated` en `sensor_audit_logs` con `before` y `after`.

#### `DELETE /api/v1/sensors/{sensor_id}`

Elimina un dispositivo mediante soft delete. Viewer puede eliminar dispositivos propios; admin puede eliminar cualquiera. No borra lecturas históricas.

```
Authorization: Bearer <token>
```

```json
// Response 200
{"message": "Sensor '...' deleted"}
```

Efecto adicional: marca `active=false`, `deleted_at`, `deleted_by` en `sensors` e inserta evento `deleted` en `sensor_audit_logs`.

#### `GET /api/v1/sensors/{sensor_id}/stats`

Estadísticas de un dispositivo. Viewer solo puede consultar dispositivos propios; admin puede consultar cualquiera.

```json
// Response 200
{"sensor_id": "...", "sensor_name": "...", "total_readings": 42, "latest_temperature": 25.5, "latest_humidity": 60.0}
```

### Datos

#### `POST /api/v1/data`

Registra una lectura de sensor. Requiere autenticación JWT.

```
Authorization: Bearer <token>
```

```json
// Request
{"sensor_id": "sensor-1", "temperature": 25.5, "humidity": 60.0}
// Response 200
{"id": "...", "sensor_id": "sensor-1", "temperature": 25.5, "humidity": 60.0, "timestamp": "..."}
```

#### `GET /api/v1/data`

Obtiene lecturas paginadas.

```
GET /api/v1/data?sensor_id=sensor-1&page=1&page_size=20&start_date=2025-01-01&end_date=2025-12-31
```

```json
// Response 200
{"items": [{"id": "...", "sensor_id": "sensor-1", "temperature": 25.5, "humidity": 60.0, "timestamp": "..."}, ...], "total": 100, "page": 1, "page_size": 20, "total_pages": 5}
```

#### `GET /api/v1/data/latest`

Última lectura registrada.

```
GET /api/v1/data/latest?sensor_id=sensor-1
```

```json
// Response 200
{"id": "...", "sensor_id": "sensor-1", "temperature": 25.5, "humidity": 60.0, "timestamp": "..."}
// Response 404 (sin datos)
{"detail": "No data found"}
```

#### `GET /api/v1/data/export`

Exporta datos en JSON o CSV.

```
GET /api/v1/data/export?format=csv&sensor_id=sensor-1
GET /api/v1/data/export?format=json
```

#### `POST /api/v1/data/trigger`

Fuerza una lectura del ESP32 vía MQTT (envía comando al topic `MQTT_TOPIC_SEND`). Requiere autenticación JWT.

```json
// Request
{"action": "force"}
// Response 200
{"message": "Data collection triggered"}
```

### Dashboard

#### `GET /api/v1/dashboard/stats`

Estadísticas globales para el dashboard.

```json
// Response 200
{"latest_temperature": 25.5, "latest_humidity": 60.0, "avg_temperature": 24.8, "avg_humidity": 58.3, "total_readings": 1000, "active_sensors": 3, "last_update": "..."}
```

#### `WS /api/v1/dashboard/ws`

Conexión WebSocket autenticada para actualizaciones en tiempo real.

```
ws://host/api/v1/dashboard/ws
```

El servidor valida firma, expiración, existencia del usuario y que la cuenta no esté deshabilitada. Si falta o falla el token, cierra la conexión con `1008 Policy Violation`.

Mensajes que recibe el cliente:

```json
// Ping (keepalive)
{"type": "ping"}
// Nuevos datos de sensor
{"type": "sensor_data", "payload": {"id": "...", "sensor_id": "...", "temperature": 25.5, "humidity": 60.0, "timestamp": "..."}}
```

### Admin (requiere rol admin o super_admin)

#### `POST /api/v1/admin/purge`

Purga datos viejos, manteniendo los últimos N registros. Puede filtrar por `sensor_id`, `start_date` y `end_date`.

```
Authorization: Bearer <admin_token>
```

```json
// Request
{"keep_last": 5, "sensor_id": "...", "start_date": "2026-01-01T00:00:00", "end_date": "2026-01-31T23:59:59"}
// Response 200
{"message": "Purged 100 records (kept last 5)"}
```

#### `GET /api/v1/admin/users`

Lista todos los usuarios del sistema.

```
Authorization: Bearer <admin_token>
```

```json
// Response 200
[{"id": "...", "full_name": "Juan Perez", "username": "juan", "email": "juan@ejemplo.com", "role": "admin", "disabled": false, "created_at": "..."}, ...]
```

#### `GET /api/v1/admin/users/{user_id}`

Obtiene un usuario por ID.

```
Authorization: Bearer <admin_token>
```

```json
// Response 200
{"id": "...", "full_name": "Juan Perez", "username": "juan", "email": "juan@ejemplo.com", "role": "viewer", "disabled": false, "created_at": "..."}
```

#### `POST /api/v1/admin/users`

Crea un nuevo usuario con rol específico (admin/super_admin puede crear usuarios).

```
Authorization: Bearer <admin_token>
```

```json
// Request
{"full_name": "Nuevo Usuario", "username": "nuevo", "email": "nuevo@ejemplo.com", "password": "pass123", "role": "operator"}
// Response 200
{"id": "...", "full_name": "Nuevo Usuario", "username": "nuevo", "email": "nuevo@ejemplo.com", "role": "operator", "disabled": false}
```

#### `PUT /api/v1/admin/users/{user_id}`

Actualiza los datos de un usuario (username, email, role, disabled).

```
Authorization: Bearer <admin_token>
```

```json
// Request
{"full_name": "Juan Actualizado", "role": "operator", "disabled": false}
// Response 200
{"id": "...", "full_name": "Juan Actualizado", "username": "juan", "email": "juan@ejemplo.com", "role": "operator", "disabled": false}
// Error 400 (si se intenta modificar un super_admin sin ser super_admin)
```

#### `POST /api/v1/admin/users/{user_id}/disable`

Deshabilita un usuario.

```
Authorization: Bearer <admin_token>
```

```json
// Response 200
{"id": "...", "full_name": "Juan Perez", "username": "juan", "email": "juan@ejemplo.com", "role": "viewer", "disabled": true}
// Error 404
{"detail": "User '...' not found"}
```

#### `DELETE /api/v1/admin/users/{user_id}` (solo super_admin)

Elimina permanentemente un usuario.

```
Authorization: Bearer <super_admin_token>
```

```json
// Response 200
{"message": "User '...' deleted"}
// Error 400 (autoeliminación)
{"detail": "Cannot delete your own account"}
```

#### `GET /api/v1/admin/company-info`

Obtiene la información empresarial. Si no hay información guardada, devuelve los valores por defecto.

```
Authorization: Bearer <admin_token>
```

```json
// Response 200
{"address": "Cochabamba 1422", "manager": "Ing. Petroff", "branch": "San Cristobal", "company_name": "DesingTools", "updated_at": null, "updated_by": ""}
```

#### `PUT /api/v1/admin/company-info`

Actualiza la información empresarial (solo campos enviados).

```
Authorization: Bearer <admin_token>
```

```json
// Request
{"address": "Nueva Dirección 123", "company_name": "Nueva Empresa"}
// Response 200
{"address": "Nueva Dirección 123", "manager": "Ing. Petroff", "branch": "San Cristobal", "company_name": "Nueva Empresa", "updated_at": "...", "updated_by": "..."}
// Error 400 (sin campos)
{"detail": "No fields to update"}
```

---

## MQTT Pipeline

### Suscripciones

El backend se suscribe a los topics configurados en `MQTT_TOPICS` (array JSON, ej: `["+/report/temperature","+/report/humidity"]`). Se puede especificar un topic de envío para comandos con `MQTT_TOPIC_SEND`.

### Formato de mensajes

Los sensores publican en topics separados para temperatura y humedad:

```
{sensor_id}/report/temperature  →  {"value": 25.5}
{sensor_id}/report/humidity     →  {"value": 60.0}
```

### Procesamiento

1. El mensaje se parsea como JSON
2. Se valida con `SensorDataCreate` (temperatura -50..150, humedad 0..100)
3. Se acumulan temperatura y humedad del mismo sensor
4. Si ambos valores llegan dentro de 30 segundos, se persisten en MongoDB
5. Si pasa el timeout sin el segundo valor, se descarta el primero (log warning)
6. Se transmite por WebSocket a los clientes conectados

### Configuración del Broker

Se utiliza una configuración personalizada (`docker/mosquitto.conf`) con la imagen oficial `eclipse-mosquitto:2` y un entrypoint personalizado (`docker/mosquitto-entrypoint.sh`) que:
- Escucha en puerto **1883** para MQTT estándar
- Escucha en puerto **9001** para MQTT sobre WebSocket
- Habilita `sys_interval 10` para que Mosquitto publique métricas internas en `$SYS` topics (necesario para el healthcheck)
- **Autenticación obligatoria** (usuario `iot_device`, contraseña `iot_pass` por defecto)
- La contraseña se genera automáticamente al iniciar el contenedor vía entrypoint (`mosquitto-entrypoint.sh`)
- El Dockerfile asegura permisos correctos en `/mosquitto/config` para que el entrypoint pueda escribir el archivo de contraseñas

### Reconexión automática

El cliente MQTT implementa reconexión con reintento cada `MQTT_RECONNECT_DELAY` segundos ante pérdida de conexión con el broker.

### Test del pipeline

```bash
# Publicar datos de prueba y verificar en MongoDB
python scripts/test_mqtt.py --count 3

# Solo publicar (sin verificación)
python scripts/test_mqtt.py --count 5 --seed-only

# Valores personalizados
python scripts/test_mqtt.py --temp 30 --hum 70
```

---

## WebSocket

Endpoint: `ws://host/api/v1/dashboard/ws`

### Comportamiento

- **Conexión:** requiere cookie HttpOnly `access_token`; el frontend no envía tokens en query string
- **Heartbeat:** El servidor envía `{"type": "ping"}` cada 30 segundos
- **Desconexión:** El servidor limpia conexiones muertas automáticamente
- **Reconexión:** El frontend reconecta automáticamente con backoff exponencial (1s→30s + jitter) si se pierde la conexión
- **Indicador visual:** Una bolita en la barra superior muestra el estado: verde (conectado), rojo (desconectado), ámbar pulsante (conectando)
- **Broadcast:** Cuando llega un nuevo dato MQTT o se registra via API, se transmite solo a clientes autorizados para ese sensor; admin recibe todos

### Mensajes del servidor

```json
// Heartbeat
{"type": "ping"}
// Nuevo dato
{"type": "sensor_data", "payload": {"temperature": 25.5, "humidity": 60.0, "timestamp": "..."}}
```

---

## Autenticación y Roles

### JWT

- **Access token:** Expira en 30 minutos (configurable via `ACCESS_TOKEN_EXPIRE_MINUTES`)
- **Refresh token:** Expira en 7 días (configurable via `REFRESH_TOKEN_EXPIRE_DAYS`)
- **Algoritmo:** HS256

### Roles

| Rol | Jerarquía | Permisos |
|-----|-----------|----------|
| `super_admin` | 100 | Acceso total: gestiona admins, elimina usuarios, todo |
| `admin` | 80 | Gestiona dispositivos y datos de todos, purga, administra usuarios (excepto super_admin) |
| `operator` | 60 | Ve datos de TODOS los sensores, pero solo edita/elimina los suyos. No administra usuarios |
| `viewer` | 40 | Ve y gestiona solo sus propios dispositivos y datos |
| `maintenance` | 20 | Solo lectura: ve dashboard, tabla, gráfico y puede trigger ESP32. No crea/edita/elimina dispositivos |

### Ownership y soft delete de dispositivos

- Al crear un dispositivo, el backend asigna `owner_id=current_user.id`; el cliente no puede falsificar el dueño.
- `viewer`, `operator` y `maintenance` solo listan, consultan, editan y eliminan dispositivos cuyo `owner_id` coincide con su usuario (salvo que `maintenance` no puede editar/eliminar).
- `admin` y `super_admin` acceden a todos los dispositivos, incluidos los legacy con `owner_id="system"`.
- `operator` puede **ver** todos los datos de todos los sensores (como admin), pero solo puede crear/editar/eliminar los suyos.
- Las lecturas, exportaciones, estadísticas y eventos WebSocket también se filtran por ownership.
- Eliminar un dispositivo no borra el documento: marca `active=false`, `deleted_at` y `deleted_by`.
- Las lecturas históricas en `sensor_data` se conservan.
- Cada alta, edición y eliminación crea un registro en `sensor_audit_logs`.

### Frontend

El frontend usa **Vite** como bundler y **Chart.js** para gráficos en tiempo real. Es un ES module servido por Nginx (build multi-stage).

> **Nota:** Como `type="module"` no expone funciones al scope global, las funciones usadas en `onclick="..."` se exportan explícitamente a `window.*` al final de `script.js`.

#### Funcionalidades

| Feature | Descripción |
|---------|-------------|
| **Gráfico de tendencia** | Línea temporal con temperatura (°C) y humedad (%) usando Chart.js con ejes duales, tooltip con nombre del sensor. Actualización en tiempo real vía WebSocket (push/shift parcial) y 100 puntos iniciales al cargar |
| **Tabla paginada** | Datos recientes con 4 columnas (Fecha, Sensor, Temperatura, Humedad), paginación servidor-cliente, skeleton loading |
| **Filtros** | Filtro por sensor (dropdown con nombres), rango de fechas (start/end). Los datos WS respetan el filtro activo |
| **Estadísticas** | Card con total lecturas, sensores activos, temp y humedad promedio. Se actualiza automáticamente al recibir nuevos datos. Skeleton mientras carga |
| **Gestión de dispositivos** | Modal CRUD para dispositivos propios; admin ve y administra todos |
| **Información Empresarial** | Card con datos de la empresa; admin/super_admin puede editarla vía modal |
| **Toast notifications** | Feedback visual con throttling (máx 1 cada 5s para datos WS). Tipos: info, success, error |
| **Gestión de perfil** | Modal para editar username/email, cambiar contraseña y eliminar cuenta propia |
| **Panel de administración** | Admin/super_admin: tabla de usuarios, crear, editar, deshabilitar/habilitar. Solo super_admin puede eliminar |
| **Refresh token automático** | Si expira el access token (401), se refresca silenciosamente. Si falla, redirige al login |
| **Indicador WebSocket** | Bolita en la barra: verde (conectado), rojo (desconectado), ámbar pulsante (conectando) |
| **Carga inicial temp/hum** | Tarjetas se cargan desde `GET /data/latest` al iniciar, no dependen solo del WS |
| **Actualizar sin recargar** | `refreshData()` refresca chart, stats y tabla vía API sin `location.reload()` |
| **Errores visibles** | Fallos de conexión WS y errores de API se muestran como toasts al usuario |
| **Responsive** | Columnas flexibles, scroll horizontal en tablas, botones apilables en mobile |
| **Tecla Escape** | Cierra cualquier modal abierto (perfil, admin, sensores, login o empresa) en orden de prioridad |

### Validación de roles

El campo `role` se valida en **dos niveles** para mantener la integridad de los datos:

| Nivel | Implementación |
|-------|---------------|
| **Pydantic (schemas de API)** | `@field_validator("role")` en `CreateUserByAdmin` y `UpdateUserByAdmin` rechaza cualquier valor fuera de `ALL_ROLES` antes de llegar a la base de datos |
| **SQLAlchemy (base de datos)** | `CheckConstraint("role IN ('super_admin','admin','operator','viewer','maintenance')", name="ck_user_role")` en `UserTable.__table_args__` — protege incluso si se inserta directamente en SQL |

Esto garantiza que ningún valor de rol inválido pueda persistir, ya sea a través de la API, scripts de administración, o consultas SQL directas.

#### Control de acceso por rol

El login/registro usa un modal. Al iniciar sesión, obtiene el rol vía `GET /auth/me` y adapta la UI:

| Estado | Botones visibles |
|--------|-----------------|
| Sin sesión | Solo **Iniciar Sesión**; dashboard muestra estado de sesión requerida |
| `viewer` | Actualizar, Agregar Random, Leer ESP32, **Mis Dispositivos** (solo ve sus propios sensores), user-info, **Cerrar Sesión** |
| `operator` | Actualizar, Agregar Random, Leer ESP32, **Dispositivos** (ve todos los sensores, solo edita/elimina los suyos), user-info, **Cerrar Sesión** |
| `maintenance` | Actualizar, Leer ESP32, user-info, **Cerrar Sesión** (sin Agregar Random ni Mis Dispositivos) |
| `admin` | Todos + **Gestionar Dispositivos**, **Purgar Tabla**, **Editar Empresa**, **Admin** (panel de usuarios), user-info, **Cerrar Sesión** |
| `super_admin` | Todos + **Editar Empresa**, **Admin** (con permisos para eliminar usuarios), user-info, **Cerrar Sesión** |

### Creación de usuarios y roles

| Método | Roles disponibles | Cómo |
|--------|-----------------|------|
| **Auto-registro** (modal "Registrarse") | `admin` (solo el primer registro) | El primer usuario en registrarse se convierte en admin automáticamente. Una vez que existe al menos un usuario, el registro se cierra |
| **Admin crea usuario** (panel Admin → "+ Nuevo Usuario") | viewer, operator, maintenance (admin solo si el creador es super_admin) | Admin/super_admin desde el panel de administración |
| **Admin edita rol** (panel Admin → "Editar") | viewer, operator, maintenance (admin solo si el editor es super_admin) | Admin/super_admin edita usuario existente |
| **Seed script** (`scripts/seed_data.py`) | `admin` | `docker compose exec backend python /app/scripts/seed_data.py` — crea `admin` / `admin123` |
| **CLI script** (`scripts/create_admin.py`) | `admin` (interactivo) | `docker compose exec -it backend python /app/scripts/create_admin.py` |

> **Nota:** Un admin solo puede crear usuarios con roles viewer, operator o maintenance. Para crear/editar un usuario con rol admin se requiere ser super_admin. El rol `super_admin` solo puede crearse mediante scripts o acceso directo a base de datos por seguridad.

### Endpoints protegidos

Usan `Depends(get_current_user)` (any role), `Depends(require_admin)` (admin/super_admin), o `Depends(require_super_admin)` (solo super_admin):

| Endpoint | Protección |
|----------|-----------|
| `GET /api/v1/auth/me` | JWT (cualquier rol) |
| `PUT /api/v1/auth/me` | JWT (cualquier rol) — editar perfil propio |
| `POST /api/v1/auth/change-password` | JWT (cualquier rol) — cambiar contraseña |
| `DELETE /api/v1/auth/me` | JWT (cualquier rol) — eliminar cuenta propia |
| `GET /api/v1/sensors` | JWT; viewer/maintenance ven propios; operator/admin/super_admin ven todos |
| `GET /api/v1/sensors/{id}` | JWT; dueño o admin/super_admin |
| `POST /api/v1/sensors` | JWT; maintenance no puede crear |
| `PATCH /api/v1/sensors/{id}` | JWT; dueño o admin/super_admin; maintenance no puede editar |
| `DELETE /api/v1/sensors/{id}` | JWT; dueño o admin/super_admin; maintenance no puede eliminar |
| `GET /api/v1/sensors/{id}/stats` | JWT; dueño o admin/super_admin/operator |
| `GET /api/v1/data` | JWT; viewer/maintenance ven propios; operator/admin/super_admin ven todo |
| `GET /api/v1/data/latest` | JWT; viewer/maintenance ven propia; operator/admin/super_admin ven global |
| `GET /api/v1/data/export` | JWT; viewer/maintenance exportan propios; operator/admin/super_admin exportan todo |
| `POST /api/v1/data` | JWT; maintenance no puede registrar datos |
| `GET /api/v1/dashboard/stats` | JWT; viewer/maintenance ven propias; operator/admin/super_admin ven globales |
| `WS /api/v1/dashboard/ws` | JWT por cookie HttpOnly; eventos filtrados por ownership |
| `POST /api/v1/admin/purge` | Admin o super_admin |
| `GET /api/v1/admin/users` | Admin o super_admin |
| `GET /api/v1/admin/users/{id}` | Admin o super_admin |
| `POST /api/v1/admin/users` | Admin o super_admin — crear usuario |
| `PUT /api/v1/admin/users/{id}` | Admin o super_admin — editar usuario |
| `POST /api/v1/admin/users/{id}/disable` | Admin o super_admin |
| `DELETE /api/v1/admin/users/{id}` | Solo super_admin |
| `GET /api/v1/admin/company-info` | Admin o super_admin |
| `PUT /api/v1/admin/company-info` | Admin o super_admin |
| `POST /api/v1/data/trigger` | JWT (cualquier rol) |

---

## Monitoreo

### Prometheus

El backend expone métricas en `/metrics` a través de `prometheus-fastapi-instrumentator`:

- `http_request_duration_seconds` (histograma)
- `http_requests_total` (contador por método/status/endpoint)
- Métricas estándar de proceso (CPU, memoria, GC)

### Healthcheck

```json
GET /health
{"status": "healthy", "mongodb": "connected", "postgresql": "connected", "version": "1.0.0"}
```

Los healthchecks de Docker monitorean:
- **MongoDB:** `mongosh` ejecuta `db.runCommand("ping")`
- **Mosquitto:** `mosquitto_pub` publica al topic `/health` para verificar conectividad
- **Backend:** `curl` a `http://localhost:3001/health`

---

## Seguridad

### HTTP Security Headers (Nginx)

```nginx
X-Content-Type-Options: nosniff
X-Frame-Options: DENY
X-XSS-Protection: 1; mode=block
Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self' ws: wss:; img-src 'self' data:; font-src 'self' data:; frame-ancestors 'none';
Strict-Transport-Security: max-age=63072000; includeSubDomains; preload
Referrer-Policy: strict-origin-when-cross-origin
Permissions-Policy: camera=(), microphone=(), geolocation=()
```

### Docker Secrets

El backend soporta variables `*_FILE` para leer secretos desde archivos (Docker Swarm):

| Variable | Archivo alternativo |
|----------|-------------------|
| `JWT_SECRET_KEY` | `JWT_SECRET_KEY_FILE` |
| `MQTT_PASSWORD` | `MQTT_PASSWORD_FILE` |

Si el archivo existe, se lee su contenido. Si no, se usa la variable de entorno regular.

### Contraseñas

- Hash con **bcrypt** (costo por defecto de la librería)
- Validación de longitud mínima (6 caracteres) en registro

### Rate Limiting

- slowapi: límite configurable via `RATE_LIMIT_PER_MINUTE`
- Key por IP del cliente (respeta `X-Forwarded-For`)

### CORS

Configurable via `CORS_ORIGINS`. En producción, Nginx actúa como edge, el backend no está expuesto directamente.

---

## Docker

El proyecto incluye dos modos:

- `docker-compose.yml`: entorno de desarrollo/demo, expone bases de datos y MQTT al host para facilitar pruebas.
- `docker-compose.prod.yml`: entorno productivo base, expone solo el frontend, mantiene bases de datos/MQTT internos y usa Docker secrets.

### Desarrollo

```bash
docker compose up -d --build
```

### Producción base

Crear secretos locales fuera de Git:

```bash
mkdir -p secrets
python -c "import secrets; print(secrets.token_hex(32))" > secrets/jwt_secret.txt
printf "MqStr0ng!Pass" > secrets/mqtt_password.txt
printf "PgStr0ng!Pass" > secrets/postgres_password.txt
printf "postgresql+asyncpg://postgres:PgStr0ng!Pass@postgres:5432/iot_users" > secrets/database_url.txt
```

Levantar el stack productivo:

```bash
docker compose -f docker-compose.prod.yml up -d --build
```

En producción, `/metrics` no se expone por Nginx. Prometheus lo consulta internamente contra `backend:3001` si se habilita el perfil `monitoring`.

### Servicios

| Servicio | Imagen | Puerto dev | Puerto prod | Healthcheck | Depende de |
|----------|--------|------------|-------------|-------------|------------|
| `frontend` | nginx:alpine | **80** | **80** | — | backend |
| `backend` | python:3.14-slim | 3001 interno | 3001 interno | curl /health | mongodb, mosquitto, postgres |
| `mongodb` | mongo:7 | 27017 host | interno | mongosh ping | — |
| `mosquitto` | eclipse-mosquitto:2 | 1883/9001 host | interno | mosquitto_pub | — |
| `postgres` | postgres:16 | 5432 host | interno | pg_isready | — |

En producción, solo el puerto 80 queda expuesto al host. El backend escucha en 3001 pero es accesible solo vía red Docker.

### Volúmenes

| Volumen / Montaje | Ruta |
|-------------------|------|
| `mongo_data` | `/data/db` |
| `postgres_data` | `/var/lib/postgresql/data` |
| `mosquitto_data` | `/mosquitto/data` |
| `mosquitto_log` | `/mosquitto/log` |
| `docker/mosquitto.conf` | `/mosquitto/config/mosquitto.conf` |

### Dockerfile (Backend)

Multi-stage build:

1. **Builder** (python:3.14-slim): instala dependencias, genera wheels
2. **Runtime** (python:3.14-slim): copia wheels + código, expone 3001, healthcheck

Variable `IN_DOCKER=1` para que loguerue solo escriba a stdout (principio 12-factor).

### Dockerfile.frontend

Multi-stage build con Vite:

1. **Builder** (node:20-alpine): `npm ci` + `npm run build` → genera `dist/`
2. **Runtime** (nginx:alpine): copia `dist/` a `/usr/share/nginx/html`, copia `nginx.conf`

### .dockerignore

Excluye: `__pycache__/`, `*.py[cod]`, `.env`, `venv/`, `.venv/`, `.git/`, `.github/`, `.pytest_cache/`, `.ruff_cache/`, `logs/`, `*.log`, `secrets/`, `.DS_Store`, `dist/`, `build/`, `*.egg-info/`, `node_modules/`.

---

## Variables de Entorno

| Variable | Default (Docker) | Descripción |
|----------|-----------------|-------------|
| `DEBUG` | `true` | Modo debug (habilita docs Swagger) |
| `LOG_LEVEL` | `INFO` | Nivel de logging |
| `LOG_FORMAT` | `text` | Formato: `text` o `json` |
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@postgres:5432/iot_users` | URI de conexión PostgreSQL; soporta `DATABASE_URL_FILE` |
| `MONGODB_URL` | `mongodb://mongodb:27017` | URI de conexión MongoDB (sensores/datos) |
| `MONGODB_DB_NAME` | `IoT` | Nombre de la base de datos MongoDB |
| `MQTT_BROKER` | `mosquitto` | Host del broker MQTT |
| `MQTT_PORT` | `1883` | Puerto MQTT |
| `MQTT_USERNAME` | `"iot_device"` | Usuario MQTT |
| `MQTT_PASSWORD` | `"iot_pass"` | Contraseña MQTT (soporta `MQTT_PASSWORD_FILE`) |
| `MQTT_TOPIC_SEND` | `""` | Topic para publicar comandos (ej: `sensor-id/directive/getdata`) |
| `MQTT_TOPICS` | `["+/report/temperature", "+/report/humidity"]` | Topics a suscribirse (array JSON) |
| `MQTT_RECONNECT_DELAY` | `5` | Segundos entre reintentos MQTT |
| `JWT_SECRET_KEY` | `"change-me-to-a-random-secret"` | Clave secreta JWT (soporta `JWT_SECRET_KEY_FILE`) |
| `JWT_ALGORITHM` | `HS256` | Algoritmo JWT |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | `30` | Expiración del access token |
| `REFRESH_TOKEN_EXPIRE_DAYS` | `7` | Expiración del refresh token |
| `CORS_ORIGINS` | `[]` | Orígenes CORS permitidos (vacío = restringido) |
| `RATE_LIMIT_PER_MINUTE` | `60` | Límite de requests por minuto por IP |
| `METRICS_ENABLED` | `true` | Habilita `/metrics` en el backend |
| `EXPORT_MAX_ROWS` | `50000` | Máximo de filas permitidas en una exportación |
| `DATABASE_POOL_SIZE` | `5` | Tamaño del pool de conexiones PostgreSQL |
| `DATABASE_MAX_OVERFLOW` | `10` | Overflow máximo del pool PostgreSQL |
| `WS_HEARTBEAT_INTERVAL` | `30` | Intervalo de heartbeat WebSocket (segundos) |

> **Importante:** Para Docker los hosts deben ser nombres de servicio (`mongodb`, `mosquitto`, `postgres`). Para desarrollo local usar `localhost`.

---

## Scripts

### `seed_data.py` — Siembra de datos de ejemplo

Crea un usuario admin en PostgreSQL (`admin` / `admin123`), un sensor `ESP32-01` en MongoDB y 10 lecturas de temperatura/humedad.

```bash
# Docker
docker compose exec backend python /app/scripts/seed_data.py

# Local
python -m scripts.seed_data

# Conexión personalizada
python -m scripts.seed_data --mongo-url mongodb://localhost:27017 --db-name IoT --database-url postgresql+asyncpg://postgres:postgres@localhost:5432/iot_users
```

### `create_admin.py` — Crear usuario administrador

Crea un usuario con rol `admin`.

```bash
# Interactivo (Docker)
docker compose exec -it backend python /app/scripts/create_admin.py

# Con flags
docker compose exec backend python /app/scripts/create_admin.py \
    --username jefe --password miPass123 --email jefe@iot.local
```

### `test_mqtt.py` — Test del pipeline MQTT

Publica datos de prueba en Mosquitto y verifica la inserción en MongoDB.

```bash
python scripts/test_mqtt.py --count 3
python scripts/test_mqtt.py --temp 30 --hum 70 --count 5 --seed-only
```

---

## Desarrollo

### Requisitos

- Python ≥3.14
- PostgreSQL 16 (o Docker)
- MongoDB 7 (o Docker)
- Mosquitto 2 (o Docker)

### Setup

```bash
python -m venv venv
venv\Scripts\activate    # Windows
# source venv/bin/activate  # Linux/Mac

pip install -e ".[dev]"
cp .env.example .env
# Editar: MONGODB_URL=mongodb://localhost:27017, DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/iot_users, MQTT_BROKER=localhost
```

### Comandos

```bash
# Tests (backend)
python -m pytest tests/ -v

# Linter (backend)
python -m ruff check backend/ tests/

# Linter con auto-fix (backend)
python -m ruff check --fix backend/ tests/

# Type checker (backend)
python -m mypy backend/

# Ejecutar backend
python -m backend.main

# Frontend (dev server con proxy)
cd frontend
npm run dev     # http://localhost:5173 con proxy a backend

# Frontend (build)
cd frontend
npm run build   # genera dist/
```

### Tests

166 tests: 136 de backend (API/integración httpx + servicios unitarios) + 30 de frontend (vitest). Incluye ownership por usuario, soft delete, auditoría de dispositivos, WebSocket autenticado, perfil y gestión de contraseña.

```bash
# Backend — todos
python -m pytest tests/ -v

# Backend — con cobertura
python -m pytest tests/ --cov=backend --cov-report=term-missing

# Solo API
python -m pytest tests/test_api/ -v

# Solo servicios
python -m pytest tests/test_services/ -v

# Frontend
npm --prefix frontend test            # una vez
npm --prefix frontend run test:watch  # modo watch

# Con output detallado
python -m pytest tests/ -v --tb=long
```

---

## Troubleshooting

### Error: No se puede conectar a PostgreSQL

```
sqlalchemy.exc.OperationalError: could not connect to server
```

**Solución:** Verificar que PostgreSQL esté corriendo. En Docker: `docker compose ps postgres`. En local: `pg_isready`. Verificar `DATABASE_URL` en `.env`.

### Error: No se puede conectar a MongoDB

```
pymongo.errors.ServerSelectionTimeoutError: localhost:27017
```

**Solución:** Verificar que MongoDB esté corriendo. En Docker: `docker compose ps mongodb`. En local: `mongosh`.

### Error: MQTT no conecta

```
MQTT connection lost — reconnecting in 5 seconds
```

**Solución:** Verificar que Mosquitto esté corriendo. En Docker: `docker compose ps mosquitto`. Verificar las credenciales en `.env`.

### Error: 401 en endpoints de datos

Las rutas de datos requieren sesión activa. El frontend usa cookies HttpOnly; clientes externos pueden usar `Authorization: Bearer <token>`. Si devuelve 401, iniciar sesión de nuevo o renovar sesión.

### Error: 404 al editar/eliminar un dispositivo

Para usuarios `viewer`, el backend devuelve 404 si el dispositivo no existe, fue eliminado con soft delete o pertenece a otro usuario. Admin puede acceder a todos.

### No veo un dispositivo eliminado en la UI

Es esperado: los dispositivos eliminados quedan en MongoDB con `deleted_at` y `deleted_by`, pero se excluyen de listados y del pipeline MQTT. La auditoría queda en `sensor_audit_logs`.

### Error: "User not found or disabled" en login

Verificar que el usuario existe en PostgreSQL. Usar `scripts/seed_data.py` para sembrar el admin por defecto.

### Error de migración

Si una migración falla, revisar los logs del backend. La colección `_migrations` registra cuáles se aplicaron. Se puede forzar la re-aplicación eliminando el documento correspondiente en `_migrations`.

### Error: "Purge" devuelve 403

El endpoint `/api/v1/admin/purge` requiere rol admin. Iniciar sesión como admin; clientes externos también pueden enviar `Authorization: Bearer <token>`.

### Error: WebSocket no conecta

Verificar que Nginx esté configurado con upgrade de WebSocket (confirmar en `frontend/nginx.conf` o `frontend/nginx.prod.conf`) y que exista una cookie `access_token` vigente. El frontend usa el protocolo adecuado (`ws:` o `wss:`) según el protocolo de la página.

### Error: `__pycache__` o `.pytest_cache` causan conflictos

```bash
# Limpiar caches
Get-ChildItem -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
Remove-Item -Recurse -Force .pytest_cache
Remove-Item -Recurse -Force .ruff_cache
```

---

## Monitoreo (Prometheus + Grafana)

Para iniciar los servicios de monitoreo:

```bash
docker compose --profile monitoring up -d prometheus grafana
```

| Servicio | URL | Credenciales |
|----------|-----|-------------|
| Prometheus | `http://localhost:9090` | — |
| Grafana | `http://localhost:3000` | `admin` / `admin` |

Grafana viene sin dashboards precargados. Para importar:

1. Ir a **Connections → Add data source → Prometheus**
2. URL: `http://prometheus:9090`
3. **Save & Test**
4. Crear dashboard con métricas como `http_requests_total`, `http_request_duration_seconds`

## Pre-commit Hooks

```bash
pip install pre-commit
pre-commit install
```

Los hooks ejecutan ruff (lint + format), mypy, verifican whitespace, archivos grandes y conflictos de merge antes de cada commit.
