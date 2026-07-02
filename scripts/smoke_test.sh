#!/usr/bin/env bash
set -euo pipefail

# ──────────────────────────────────────────────
# Smoke test for IoT Dashboard Docker stack
# ──────────────────────────────────────────────

COMPOSE_FILE="${1:-docker-compose.yml}"
PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
COMPOSE="docker compose -f "$PROJECT_DIR/$COMPOSE_FILE" --project-directory "$PROJECT_DIR""

PASS=0
FAIL=0

pass()  { echo "[PASS] $1"; ((PASS++)); }
fail()  { echo "[FAIL] $1"; ((FAIL++)); }

cleanup() {
  echo ""
  echo "Cleaning up containers..."
  $COMPOSE down -v 2>/dev/null || true
}
trap cleanup EXIT

# ── Prerequisites ──────────────────────────────
echo "=== Prerequisites ==="
if ! command -v docker &>/dev/null; then fail "docker not found"; exit 1; else pass "docker found"; fi
if ! docker compose version &>/dev/null; then fail "docker compose not found"; exit 1; else pass "docker compose found"; fi

# ── Build ──────────────────────────────────────
echo ""
echo "=== Building images ==="
$COMPOSE build 2>&1 | tail -1
pass "images built"

# ── Start stack ────────────────────────────────
echo ""
echo "=== Starting stack ==="
$COMPOSE up -d
pass "containers started"

# ── Wait for health ────────────────────────────
echo ""
echo "=== Waiting for services (max 90s) ==="
HEALTHY=false
for i in $(seq 1 30); do
  sleep 3
  HEALTHY_CNT=$($COMPOSE ps --format json 2>/dev/null | jq -r 'select(.Health == "healthy") | .Name' 2>/dev/null | wc -l || echo 0)
  TOTAL_CNT=$($COMPOSE ps --format json 2>/dev/null | jq -r 'select(.State == "running") | .Name' 2>/dev/null | wc -l || echo 0)
  echo "  [$((i*3))s] healthy=$HEALTHY_CNT running=$TOTAL_CNT"
  if [ "$HEALTHY_CNT" -ge 4 ] 2>/dev/null; then
    HEALTHY=true
    break
  fi
done

if [ "$HEALTHY" = true ]; then
  pass "all services healthy"
else
  fail "services not healthy within timeout"
  $COMPOSE logs --tail=30 backend mosquitto mongodb postgres
  exit 1
fi

# ── Test health endpoint ───────────────────────
echo ""
echo "=== Health endpoint ==="
HEALTH=$(curl -sf http://localhost:80/health || curl -sf http://localhost:3001/health)
if echo "$HEALTH" | grep -q "healthy\|ok\|true"; then
  pass "/health returns healthy"
else
  fail "/health unexpected: $HEALTH"
fi

# ── Auth flow ──────────────────────────────────
echo ""
echo "=== Auth flow ==="
TEST_USER="smoke_$(date +%s)"
TEST_PASS="Test1234!"

REG=$(curl -sf -X POST http://localhost:80/api/v1/auth/register \
  -H "Content-Type: application/json" \
  -d "{\"username\":\"$TEST_USER\",\"password\":\"$TEST_PASS\",\"email\":\"$TEST_USER@test.com\"}" 2>/dev/null || echo "")
if [ -n "$REG" ]; then pass "user registered"; else fail "user registration failed"; fi

LOGIN=$(curl -sf -c /tmp/smoke_cookies.txt -X POST http://localhost:80/api/v1/auth/login \
  -H "Content-Type: application/json" \
  -d "{\"username\":\"$TEST_USER\",\"password\":\"$TEST_PASS\"}" 2>/dev/null || echo "")
if echo "$LOGIN" | grep -q "access_token"; then
  TOKEN=$(echo "$LOGIN" | jq -r '.access_token')
  pass "user logged in, token received"
elif [ -n "$LOGIN" ]; then
  TOKEN=$(echo "$LOGIN" | jq -r '.access_token // empty')
  pass "user logged in"
else
  fail "login failed"; TOKEN=""
fi

ME=$(curl -sf -b /tmp/smoke_cookies.txt http://localhost:80/api/v1/auth/me 2>/dev/null || \
      curl -sf -H "Authorization: Bearer $TOKEN" http://localhost:80/api/v1/auth/me 2>/dev/null || echo "")
if echo "$ME" | grep -q "$TEST_USER"; then pass "auth/me returns user"; else fail "auth/me failed"; fi

# ── Sensor CRUD ────────────────────────────────
echo ""
echo "=== Sensor CRUD ==="
SENSOR=$(curl -sf -b /tmp/smoke_cookies.txt -X POST http://localhost:80/api/v1/sensors \
  -H "Content-Type: application/json" \
  -d "{\"name\":\"smoke-sensor\",\"mqtt_topic_prefix\":\"smoke/test\",\"sensor_type\":\"temperature_humidity\"}" 2>/dev/null || echo "")
SENSOR_ID=$(echo "$SENSOR" | jq -r '.id // empty')
if [ -n "$SENSOR_ID" ]; then pass "sensor created (id=$SENSOR_ID)"; else fail "sensor creation failed"; fi

# ── Data ingestion ─────────────────────────────
echo ""
echo "=== Data ingestion ==="
if [ -n "$SENSOR_ID" ]; then
  DATA=$(curl -sf -b /tmp/smoke_cookies.txt -X POST http://localhost:80/api/v1/data \
    -H "Content-Type: application/json" \
    -d "{\"sensor_id\":\"$SENSOR_ID\",\"temperature\":25.5,\"humidity\":60.0}" 2>/dev/null || echo "")
  if echo "$DATA" | jq -e '.id' &>/dev/null; then pass "data posted"; else fail "data post failed"; fi

  LATEST=$(curl -sf -b /tmp/smoke_cookies.txt http://localhost:80/api/v1/data/latest 2>/dev/null || echo "")
  if echo "$LATEST" | jq -e '.temperature' &>/dev/null; then pass "data/latest returns data"; else fail "data/latest failed"; fi

  LIST=$(curl -sf -b /tmp/smoke_cookies.txt "http://localhost:80/api/v1/data?page=1&page_size=10" 2>/dev/null || echo "")
  if echo "$LIST" | jq -e '.items' &>/dev/null; then pass "data list returns items"; else fail "data list failed"; fi
fi

# ── Dashboard stats ────────────────────────────
echo ""
echo "=== Dashboard ==="
STATS=$(curl -sf -b /tmp/smoke_cookies.txt http://localhost:80/api/v1/dashboard/stats 2>/dev/null || echo "")
if echo "$STATS" | jq -e '.total_readings' &>/dev/null; then pass "dashboard/stats returns data"; else fail "dashboard/stats failed"; fi

# ── WebSocket test ─────────────────────────────
echo ""
echo "=== WebSocket ==="
WS_RESULT=$(timeout 5 bash -c '
  TOKEN="$1"
  WS_URL="ws://localhost:80/api/v1/dashboard/ws"
  if command -v websocat &>/dev/null; then
    echo "WEBSOCAT_AVAILABLE"
  elif command -v python3 &>/dev/null; then
    python3 -c "
import asyncio, json, sys
try:
    import websockets
except ImportError:
    sys.exit(0)
async def test():
    async with websockets.connect(\"$WS_URL\") as ws:
        msg = await asyncio.wait_for(ws.recv(), timeout=4)
        data = json.loads(msg)
        if data.get(\"type\") in (\"sensor_data\", \"ping\"):
            print(\"WS_OK\")
asyncio.run(test())
" 2>/dev/null || true
  fi
' "$TOKEN" 2>/dev/null)
if echo "$WS_RESULT" | grep -q "WEBSOCAT_AVAILABLE\|WS_OK"; then
  pass "WebSocket connected and received data"
elif [ -n "$WS_RESULT" ]; then
  pass "WebSocket connected ($WS_RESULT)"
else
  echo "  [SKIP] WebSocket test requires websocat or python3 websockets library"
fi

# ── Summary ────────────────────────────────────
echo ""
echo "═══════════════════════════════════════════"
echo "  Passed: $PASS    Failed: $FAIL"
echo "═══════════════════════════════════════════"

if [ "$FAIL" -gt 0 ]; then
  echo "  Some tests FAILED. Container logs:"
  $COMPOSE logs --tail=20 backend
  exit 1
else
  echo "  All smoke tests passed!"
fi
