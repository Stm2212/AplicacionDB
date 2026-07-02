import {
  clearSession,
  fetchWithAuth,
  hasSession,
  logoutSession,
  markSessionActive,
  setAuthFailureHandler,
} from "./api.js";
import {
  appendChartPoint,
  clearChart,
  initSensorChart,
  loadInitialChartData,
} from "./chart.js";
import {
  startWebSocket,
  reconnectWebSocket,
  disconnectWebSocket,
  isWsConnected,
} from "./realtime.js";
import {
  getSensors,
  getSensorName,
  loadSensors,
  onSensorsChanged,
  openSensorModal,
  closeSensorModal,
  showSensorForm,
  cancelSensorForm,
  saveSensor,
  deleteSensorById,
  populateSensorFilter,
} from "./sensors.js";
import { escHtml, formatFecha, showToast } from "./utils.js";

let paginaActual = 1;
let totalPaginas = 1;
const PAGE_SIZE = 20;
let userInfo = null;
let _loadingData = false;
let _wsDataPending = false;
let lastWSToastTime = 0;

function crearFilaHtml(registro) {
  const sensorName = getSensorName(registro.sensor_id);
  const fechaStr = formatFecha(registro.timestamp);
  return (
    "<td>" + fechaStr + "</td>" +
    "<td>" + escHtml(sensorName) + "</td>" +
    '<td>' + registro.temperature + '<span class="unit">°C</span></td>' +
    '<td>' + registro.humidity + '<span class="unit">%</span></td>'
  );
}

function showSkeleton() {
  const tbody = document.getElementById("tabla-datos");
  tbody.innerHTML = "";
  for (let i = 0; i < 5; i++) {
    const tr = document.createElement("tr");
    tr.className = "skeleton-row";
    tr.innerHTML =
      '<td><div class="skeleton skeleton-text"></div></td>' +
      '<td><div class="skeleton skeleton-text"></div></td>' +
      '<td><div class="skeleton skeleton-text"></div></td>' +
      '<td><div class="skeleton skeleton-text"></div></td>';
    tbody.appendChild(tr);
  }
}

function hideSkeleton() {
  document.querySelectorAll(".skeleton-row").forEach((e) => e.remove());
}

async function loadDashboardStats() {
  const el = document.getElementById("stats-content");
  el.innerHTML =
    "<div class='stat-item'><span class='stat-label'>Total Lecturas</span><div class='skeleton skeleton-text' style='width:60px;height:20px'></div></div>" +
    "<div class='stat-item'><span class='stat-label'>Sensores Activos</span><div class='skeleton skeleton-text' style='width:40px;height:20px'></div></div>" +
    "<div class='stat-item'><span class='stat-label'>Temp Promedio</span><div class='skeleton skeleton-text' style='width:80px;height:20px'></div></div>" +
    "<div class='stat-item'><span class='stat-label'>Humedad Promedio</span><div class='skeleton skeleton-text' style='width:80px;height:20px'></div></div>";
  try {
    const r = await fetchWithAuth("/api/v1/dashboard/stats");
    if (!r.ok) return;
    const stats = await r.json();
    el.innerHTML =
      "<div class='stat-item'><span class='stat-label'>Total Lecturas</span><span class='stat-value'>" +
      (stats.total_readings ?? 0) +
      "</span></div>" +
      "<div class='stat-item'><span class='stat-label'>Sensores Activos</span><span class='stat-value'>" +
      (stats.active_sensors ?? 0) +
      "</span></div>" +
      "<div class='stat-item'><span class='stat-label'>Temp Promedio</span><span class='stat-value'>" +
      (stats.avg_temperature != null ? stats.avg_temperature.toFixed(1) + "°C" : "-") +
      "</span></div>" +
      "<div class='stat-item'><span class='stat-label'>Humedad Promedio</span><span class='stat-value'>" +
      (stats.avg_humidity != null ? stats.avg_humidity.toFixed(1) + "%" : "-") +
      "</span></div>";
  } catch {
    el.innerHTML =
      "<div class='stat-item'><span class='stat-label'>Total Lecturas</span><span class='stat-value'>-</span></div>" +
      "<div class='stat-item'><span class='stat-label'>Sensores Activos</span><span class='stat-value'>-</span></div>" +
      "<div class='stat-item'><span class='stat-label'>Temp Promedio</span><span class='stat-value'>-</span></div>" +
      "<div class='stat-item'><span class='stat-label'>Humedad Promedio</span><span class='stat-value'>-</span></div>";
  }
}

async function applyFilters() {
  paginaActual = 1;
  await cargarDatos(1);
}

async function resetFilters() {
  document.getElementById("filter-sensor").value = "";
  document.getElementById("filter-start").value = "";
  document.getElementById("filter-end").value = "";
  paginaActual = 1;
  await cargarDatos(1);
}

function isAdminOrAbove(role) {
  return role === "admin" || role === "super_admin";
}

async function loadCompanyInfo() {
  try {
    const r = await fetchWithAuth("/api/v1/admin/company-info");
    if (!r.ok) return;
    const data = await r.json();
    document.getElementById("ci-address").textContent = data.address || "-";
    document.getElementById("ci-manager").textContent = data.manager || "-";
    document.getElementById("ci-branch").textContent = data.branch || "-";
    document.getElementById("ci-company").textContent = data.company_name || "-";
  } catch {
    // not critical
  }
}

function editCompanyInfo() {
  document.getElementById("ci-input-company").value = document.getElementById("ci-company").textContent;
  document.getElementById("ci-input-address").value = document.getElementById("ci-address").textContent;
  document.getElementById("ci-input-manager").value = document.getElementById("ci-manager").textContent;
  document.getElementById("ci-input-branch").value = document.getElementById("ci-branch").textContent;
  document.getElementById("modal-company").style.display = "flex";
}

function closeCompanyModal() {
  document.getElementById("modal-company").style.display = "none";
}

async function saveCompanyInfo() {
  const body = {
    company_name: document.getElementById("ci-input-company").value.trim(),
    address: document.getElementById("ci-input-address").value.trim(),
    manager: document.getElementById("ci-input-manager").value.trim(),
    branch: document.getElementById("ci-input-branch").value.trim(),
  };
  try {
    const r = await fetchWithAuth("/api/v1/admin/company-info", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!r.ok) {
      const err = await r.json().catch(() => ({}));
      showToast(err.detail || "Error al guardar", "error");
      return;
    }
    showToast("Información empresarial actualizada", "success");
    closeCompanyModal();
    loadCompanyInfo();
  } catch {
    showToast("Error de conexión", "error");
  }
}

function actualizarUIPorRol() {
  const groupPublic = document.getElementById("group-public");
  const groupAdmin = document.getElementById("group-admin");
  const purgeBtn = document.getElementById("btn-purge");
  const sensorsBtn = document.getElementById("btn-sensors");
  const userInfoEl = document.getElementById("user-info");
  const adminPanelBtn = document.getElementById("btn-admin-panel");
  if (userInfo) {
    const role = userInfo.role;
    const roleLabels = {
      super_admin: "Super Admin",
      admin: "Admin",
      operator: "Operador",
      viewer: "Visor",
      maintenance: "Mantenimiento",
    };
    userInfoEl.textContent = userInfo.username + " (" + (roleLabels[role] || role) + ")";
    userInfoEl.style.display = "inline";
    groupPublic.style.display = "flex";

    if (isAdminOrAbove(role)) {
      adminPanelBtn.style.display = "inline-block";
      purgeBtn.style.display = "inline-block";
      sensorsBtn.style.display = "inline-block";
      sensorsBtn.textContent = "Gestionar Dispositivos";
      document.getElementById("btn-edit-company").style.display = "inline-block";
    } else if (role === "maintenance") {
      adminPanelBtn.style.display = "none";
      purgeBtn.style.display = "none";
      sensorsBtn.style.display = "none";
      document.getElementById("btn-edit-company").style.display = "none";
    } else {
      // viewer / operator
      adminPanelBtn.style.display = "none";
      purgeBtn.style.display = "none";
      sensorsBtn.style.display = "inline-block";
      sensorsBtn.textContent = role === "operator" ? "Dispositivos" : "Mis Dispositivos";
      document.getElementById("btn-edit-company").style.display = "none";
    }

    if (role === "maintenance") {
      document.getElementById("btn-add-random").style.display = "none";
    } else {
      document.getElementById("btn-add-random").style.display = "inline-block";
    }

    groupAdmin.style.display = "flex";
  } else {
    userInfoEl.style.display = "none";
    adminPanelBtn.style.display = "none";
    document.getElementById("btn-edit-company").style.display = "none";
    groupPublic.style.display = "none";
    groupAdmin.style.display = "none";
  }
}

function actualizarUI() {
  const active = Boolean(userInfo || hasSession());
  document.getElementById("btn-login").style.display = active ? "none" : "inline-block";
  document.getElementById("btn-logout").style.display = active ? "inline-block" : "none";
  actualizarUIPorRol();
}

function mostrarEstadoSinSesion() {
  document.getElementById("temp-actual").textContent = "--°C";
  document.getElementById("hum-actual").textContent = "--%";
  document.getElementById("stats-content").innerHTML =
    '<div class="stat-item"><span class="stat-label">Estado</span><span class="stat-value">Inicia sesión</span></div>';
  document.getElementById("tabla-datos").innerHTML =
    '<tr><td colspan="4" class="status-msg">Inicia sesión para ver tus datos.</td></tr>';
  clearChart();
  populateSensorFilter();
}

function mostrarLogin() {
  document.getElementById("modal-login").style.display = "flex";
  document.getElementById("login-error").style.display = "none";
  document.getElementById("register-fields").style.display = "none";
  document.getElementById("modal-title").textContent = "Iniciar Sesión";
  document.getElementById("btn-toggle-register").textContent = "Registrarse";
  document.getElementById("btn-login-submit").textContent = "Ingresar";
  document.getElementById("btn-login-submit").disabled = false;
}

function cerrarLogin() {
  document.getElementById("modal-login").style.display = "none";
}

function toggleRegistro() {
  const registerFields = document.getElementById("register-fields");
  const modalTitle = document.getElementById("modal-title");
  const btnSubmit = document.getElementById("btn-login-submit");
  const btnToggle = document.getElementById("btn-toggle-register");
  if (registerFields.style.display === "none") {
    registerFields.style.display = "block";
    modalTitle.textContent = "Registrarse";
    btnSubmit.textContent = "Crear Cuenta";
    btnToggle.textContent = "Ya tengo cuenta";
  } else {
    registerFields.style.display = "none";
    modalTitle.textContent = "Iniciar Sesión";
    btnSubmit.textContent = "Ingresar";
    btnToggle.textContent = "Registrarse";
  }
  document.getElementById("login-error").style.display = "none";
}

async function fetchUserInfo() {
  if (!hasSession()) {
    userInfo = null;
    actualizarUI();
    return;
  }
  try {
    const response = await fetchWithAuth("/api/v1/auth/me");
    if (response.ok) {
      userInfo = await response.json();
    } else {
      userInfo = null;
      clearSession();
    }
  } catch {
    userInfo = null;
  }
  actualizarUI();
}

async function loginUsuario() {
  const username = document.getElementById("login-username").value.trim();
  const password = document.getElementById("login-password").value;
  const email = document.getElementById("login-email").value.trim();
  const fullname = document.getElementById("login-fullname").value.trim();
  const errorEl = document.getElementById("login-error");
  const isRegister = document.getElementById("register-fields").style.display !== "none";
  const btn = document.getElementById("btn-login-submit");

  if (!username || !password) {
    errorEl.textContent = "Usuario y contraseña son requeridos";
    errorEl.style.display = "block";
    return;
  }

  btn.disabled = true;
  btn.textContent = "Procesando...";

  try {
    let response;
    if (isRegister) {
      if (!email) {
        errorEl.textContent = "Email es requerido para registrarse";
        errorEl.style.display = "block";
        btn.disabled = false;
        btn.textContent = "Crear Cuenta";
        return;
      }
      if (!fullname) {
        errorEl.textContent = "Nombre completo es requerido para registrarse";
        errorEl.style.display = "block";
        btn.disabled = false;
        btn.textContent = "Crear Cuenta";
        return;
      }
      response = await fetch("/api/v1/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ full_name: fullname, username, password, email }),
      });
    } else {
      response = await fetch("/api/v1/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
    }

    const data = await response.json();

    if (!response.ok) {
      errorEl.textContent = data.detail || "Error de autenticación";
      errorEl.style.display = "block";
      btn.disabled = false;
      btn.textContent = isRegister ? "Crear Cuenta" : "Ingresar";
      if (isRegister && (response.status === 403 || response.status === 400)) {
        document.getElementById("btn-toggle-register").style.display = "none";
        document.getElementById("register-fields").style.display = "none";
        document.getElementById("modal-title").textContent = "Iniciar Sesión";
        btn.textContent = "Ingresar";
      }
      return;
    }

    markSessionActive();

    cerrarLogin();
    showToast("Sesión iniciada como " + username, "success");
    await fetchUserInfo();
    await loadCompanyInfo();
    await loadSensors();
    await populateSensorFilter();
    refreshData();
    reconnectWebSocket();
  } catch {
    errorEl.textContent = "Error de conexión";
    errorEl.style.display = "block";
    btn.disabled = false;
    btn.textContent = isRegister ? "Crear Cuenta" : "Ingresar";
  }
}

async function cerrarSesion() {
  const name = userInfo ? userInfo.username : "";
  await logoutSession();
  userInfo = null;
  disconnectWebSocket();
  actualizarUI();
  mostrarEstadoSinSesion();
  if (name) showToast("Sesión cerrada", "info");
}

function insertarFilaEnTabla(registro) {
  const tabla = document.getElementById("tabla-datos");
  const placeholder = tabla.querySelector(".status-msg");
  if (placeholder && tabla.children.length === 1) tabla.innerHTML = "";
  const fila = document.createElement("tr");
  fila.innerHTML = crearFilaHtml(registro);
  tabla.insertBefore(fila, tabla.firstChild);
}

async function leerESP32() {
  showToast("Enviando comando al ESP32...", "info");
  try {
    const r = await fetchWithAuth("/api/v1/data/trigger", {
      method: "POST",
      body: JSON.stringify({ action: "force" }),
    });
    const data = await r.json();
    if (r.ok) {
      showToast(data.message || "ESP32: comando recibido", "success");
    } else {
      showToast(data.detail || "Error al leer ESP32", "error");
    }
  } catch {
    showToast("Error de conexión con el servidor", "error");
  }
}

async function agregarRandom() {
  const activeSensors = getSensors().filter(s => s.active);
  if (activeSensors.length === 0) {
    showToast("Crea un dispositivo activo antes de generar datos", "info");
    return;
  }
  const sensorId = activeSensors[Math.floor(Math.random() * activeSensors.length)].id;
  const temp = Math.round(Math.random() * 50 * 10) / 10;
  const hum = Math.round(Math.random() * 100 * 10) / 10;
  try {
    const r = await fetchWithAuth("/api/v1/data", {
      method: "POST",
      body: JSON.stringify({ sensor_id: sensorId, temperature: temp, humidity: hum }),
    });
    if (r.ok) {
      const data = await r.json();
      showToast("Dato generado (" + getSensorName(sensorId) + "): " + temp + "°C / " + hum + "%", "success");
      appendChartPoint(data);
      insertarFilaEnTabla(data);
      loadDashboardStats();
    } else {
      showToast("Error al generar dato", "error");
    }
  } catch {
    showToast("Error de conexión", "error");
  }
}

async function purgarTabla() {
  if (!confirm("¿Deseas borrar los datos?")) return;
  try {
    const r = await fetchWithAuth("/api/v1/admin/purge", {
      method: "POST",
      body: JSON.stringify({ keep_last: 5 }),
    });
    const data = await r.json();
    showToast(data.message || "Datos purgados", "success");
    refreshData();
  } catch {
    showToast("Error al purgar", "error");
  }
}

async function cambiarPagina(delta) {
  const nueva = paginaActual + delta;
  if (nueva < 1 || nueva > totalPaginas) return;
  paginaActual = nueva;
  await cargarDatos(paginaActual);
}

function actualizarPaginacion() {
  document.getElementById("page-info").textContent =
    "Página " + paginaActual + " de " + totalPaginas;
  document.getElementById("btn-prev").disabled = paginaActual <= 1;
  document.getElementById("btn-next").disabled = paginaActual >= totalPaginas;
}

async function cargarDatos(pagina) {
  const tabla = document.getElementById("tabla-datos");
  _loadingData = true;
  showSkeleton();

  try {
    const params = new URLSearchParams({ page: pagina, page_size: PAGE_SIZE });
    const sid = document.getElementById("filter-sensor").value;
    if (sid) params.set("sensor_id", sid);
    const startDate = document.getElementById("filter-start").value;
    if (startDate) params.set("start_date", startDate + "T00:00:00");
    const endDate = document.getElementById("filter-end").value;
    if (endDate) params.set("end_date", endDate + "T23:59:59");

    const response = await fetchWithAuth("/api/v1/data?" + params.toString());
    if (!response.ok) throw new Error("Error del servidor");
    const data = await response.json();
    const items = data.items || [];

    totalPaginas = data.total_pages || 1;
    actualizarPaginacion();

    hideSkeleton();

    if (items.length === 0) {
      tabla.innerHTML =
        '<tr><td colspan="4" class="status-msg">No hay mediciones registradas.</td></tr>';
      return;
    }

    tabla.innerHTML = "";

    for (const registro of items) {
      const fila = document.createElement("tr");
      fila.innerHTML = crearFilaHtml(registro);
      tabla.appendChild(fila);
    }
    _loadingData = false;
    if (_wsDataPending) {
      _wsDataPending = false;
      await cargarDatos(pagina);
    }
  } catch {
    hideSkeleton();
    _loadingData = false;
    tabla.innerHTML =
      '<tr><td colspan="4" class="status-msg error-msg">Error al cargar datos del servidor</td></tr>';
  }
}

async function loadLatestData() {
  try {
    const r = await fetchWithAuth("/api/v1/data/latest");
    if (r.ok) {
      const d = await r.json();
      document.getElementById("temp-actual").innerHTML = d.temperature + "°C";
      document.getElementById("hum-actual").innerHTML = d.humidity + "%";
    }
  } catch {
    console.warn("loadLatestData: falló la carga del último dato");
  }
}

function refreshData() {
  if (!hasSession()) {
    mostrarEstadoSinSesion();
    showToast("Inicia sesión para ver los datos", "info");
    return;
  }
  showToast("Actualizando datos...", "info");
  loadLatestData();
  loadInitialChartData();
  loadDashboardStats();
  cargarDatos(paginaActual);
}

/* Profile Management */
function openProfileModal() {
  document.getElementById("profile-fullname").value = userInfo ? userInfo.full_name || "" : "";
  document.getElementById("profile-username").value = userInfo ? userInfo.username : "";
  document.getElementById("profile-email").value = userInfo ? userInfo.email : "";
  document.getElementById("profile-current-password").value = "";
  document.getElementById("profile-new-password").value = "";
  document.getElementById("modal-profile").style.display = "flex";
}

function closeProfileModal() {
  document.getElementById("modal-profile").style.display = "none";
}

async function updateProfile() {
  const fullname = document.getElementById("profile-fullname").value.trim();
  const username = document.getElementById("profile-username").value.trim();
  const email = document.getElementById("profile-email").value.trim();
  const body = {};
  if (fullname && fullname !== (userInfo.full_name || "")) body.full_name = fullname;
  if (username && username !== userInfo.username) body.username = username;
  if (email && email !== userInfo.email) body.email = email;
  if (Object.keys(body).length === 0) {
    showToast("No hay cambios para guardar", "info");
    return;
  }
  try {
    const r = await fetchWithAuth("/api/v1/auth/me", {
      method: "PUT",
      body: JSON.stringify(body),
    });
    if (r.ok) {
      const data = await r.json();
      userInfo = data;
      actualizarUI();
      showToast("Perfil actualizado", "success");
      closeProfileModal();
    } else {
      const d = await r.json();
      showToast(d.detail || "Error al actualizar perfil", "error");
    }
  } catch {
    showToast("Error de conexión", "error");
  }
}

async function changePassword() {
  const current = document.getElementById("profile-current-password").value;
  const newPass = document.getElementById("profile-new-password").value;
  if (!current || !newPass) {
    showToast("Ambos campos de contraseña son requeridos", "error");
    return;
  }
  if (newPass.length < 6) {
    showToast("La nueva contraseña debe tener al menos 6 caracteres", "error");
    return;
  }
  try {
    const r = await fetchWithAuth("/api/v1/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password: current, new_password: newPass }),
    });
    if (r.ok) {
      showToast("Contraseña cambiada exitosamente", "success");
      document.getElementById("profile-current-password").value = "";
      document.getElementById("profile-new-password").value = "";
    } else {
      const d = await r.json();
      showToast(d.detail || "Error al cambiar contraseña", "error");
    }
  } catch {
    showToast("Error de conexión", "error");
  }
}

async function deleteOwnAccount() {
  if (!confirm("¿Estás seguro de eliminar tu cuenta? Esta acción no se puede deshacer.")) return;
  try {
    const r = await fetchWithAuth("/api/v1/auth/me", { method: "DELETE" });
    if (r.ok) {
      showToast("Cuenta eliminada", "info");
      await cerrarSesion();
      closeProfileModal();
    } else {
      const d = await r.json();
      showToast(d.detail || "Error al eliminar cuenta", "error");
    }
  } catch {
    showToast("Error de conexión", "error");
  }
}

/* Admin Panel */
let adminUsersCache = [];

function openAdminPanel() {
  document.getElementById("modal-admin").style.display = "flex";
  document.getElementById("admin-user-form").style.display = "none";
  loadAdminUsers();
}

function closeAdminPanel() {
  document.getElementById("modal-admin").style.display = "none";
}

async function loadAdminUsers() {
  const tbody = document.getElementById("admin-users-tbody");
    tbody.innerHTML = '<tr><td colspan="6" class="status-msg">Cargando usuarios...</td></tr>';
  try {
    const r = await fetchWithAuth("/api/v1/admin/users");
    if (!r.ok) return;
    adminUsersCache = await r.json();
    tbody.innerHTML = "";
    for (const u of adminUsersCache) {
      const tr = document.createElement("tr");
      const isSelf = userInfo && userInfo.id === u.id;
      const roleLabels = {
        super_admin: "Super Admin",
        admin: "Admin",
        operator: "Operador",
        viewer: "Visor",
        maintenance: "Mantenimiento",
      };
      tr.innerHTML =
        "<td>" + escHtml(u.full_name || "") + "</td>" +
        "<td>" + escHtml(u.username) + "</td>" +
        "<td>" + escHtml(u.email) + "</td>" +
        "<td>" + (roleLabels[u.role] || u.role) + "</td>" +
        "<td>" + (u.disabled ? "Deshabilitado" : "Activo") + "</td>" +
        "<td></td>";
      const actionTd = tr.lastElementChild;
      if (!isSelf) {
        const editBtn = document.createElement("button");
        editBtn.className = "btn btn-small btn-blue";
        editBtn.textContent = "Editar";
        editBtn.addEventListener("click", () => showEditUserForm(u));
        actionTd.appendChild(editBtn);
        actionTd.appendChild(document.createTextNode(" "));
        const toggleBtn = document.createElement("button");
        toggleBtn.className = "btn btn-small " + (u.disabled ? "btn-green" : "btn-gray");
        toggleBtn.textContent = u.disabled ? "Habilitar" : "Deshabilitar";
        toggleBtn.addEventListener("click", () => toggleUserStatus(u.id, u.disabled));
        actionTd.appendChild(toggleBtn);
        actionTd.appendChild(document.createTextNode(" "));
        if (userInfo && (userInfo.role === "super_admin")) {
          const delBtn = document.createElement("button");
          delBtn.className = "btn btn-small btn-red";
          delBtn.textContent = "Eliminar";
          delBtn.addEventListener("click", () => adminDeleteUser(u.id));
          actionTd.appendChild(delBtn);
          actionTd.appendChild(document.createTextNode(" "));
        }
      } else {
        const selfSpan = document.createElement("span");
        selfSpan.className = "stat-label";
        selfSpan.textContent = "(tú)";
        actionTd.appendChild(selfSpan);
      }
      tbody.appendChild(tr);
    }
  } catch {
    tbody.innerHTML = '<tr><td colspan="6" class="status-msg error-msg">Error al cargar usuarios</td></tr>';
  }
}

function populateAdminRoleSelect(selectedRole) {
  const sel = document.getElementById("admin-user-role");
  sel.innerHTML = "";
  const allowedRoles = userInfo && userInfo.role === "super_admin"
    ? ["viewer", "operator", "maintenance", "admin"]
    : ["viewer", "operator", "maintenance"];
  for (const r of allowedRoles) {
    const opt = document.createElement("option");
    opt.value = r;
    opt.textContent = r.charAt(0).toUpperCase() + r.slice(1);
    if (r === selectedRole) opt.selected = true;
    sel.appendChild(opt);
  }
}

function showEditUserForm(user) {
  document.getElementById("admin-user-id").value = user.id;
  document.getElementById("admin-user-fullname").value = user.full_name || "";
  document.getElementById("admin-user-username").value = user.username;
  document.getElementById("admin-user-email").value = user.email;
  populateAdminRoleSelect(user.role);
  document.getElementById("admin-user-password").value = "";
  document.getElementById("admin-user-password-group").style.display = "none";
  document.getElementById("admin-user-form").style.display = "block";
}

function showCreateUserForm() {
  document.getElementById("admin-user-id").value = "";
  document.getElementById("admin-user-fullname").value = "";
  document.getElementById("admin-user-username").value = "";
  document.getElementById("admin-user-email").value = "";
  populateAdminRoleSelect("viewer");
  document.getElementById("admin-user-password").value = "";
  document.getElementById("admin-user-password-group").style.display = "block";
  document.getElementById("admin-user-form").style.display = "block";
}

function cancelAdminUserForm() {
  document.getElementById("admin-user-form").style.display = "none";
}

async function saveAdminUser() {
  const id = document.getElementById("admin-user-id").value;
  const fullname = document.getElementById("admin-user-fullname").value.trim();
  const username = document.getElementById("admin-user-username").value.trim();
  const email = document.getElementById("admin-user-email").value.trim();
  const role = document.getElementById("admin-user-role").value;
  const password = document.getElementById("admin-user-password").value;

  if (id) {
    // Update existing user
    const body = {};
    if (fullname) body.full_name = fullname;
    if (username) body.username = username;
    if (email) body.email = email;
    if (role) body.role = role;
    try {
      const r = await fetchWithAuth("/api/v1/admin/users/" + id, {
        method: "PUT",
        body: JSON.stringify(body),
      });
      if (r.ok) {
        showToast("Usuario actualizado", "success");
        cancelAdminUserForm();
        loadAdminUsers();
      } else {
        const d = await r.json();
        showToast(d.detail || "Error al actualizar usuario", "error");
      }
    } catch {
      showToast("Error de conexión", "error");
    }
  } else {
    // Create new user
    if (!fullname || !username || !email || !password) {
      showToast("Todos los campos son requeridos", "error");
      return;
    }
    if (password.length < 6) {
      showToast("La contraseña debe tener al menos 6 caracteres", "error");
      return;
    }
    try {
      const r = await fetchWithAuth("/api/v1/admin/users", {
        method: "POST",
        body: JSON.stringify({ full_name: fullname, username, email, password, role }),
      });
      if (r.ok) {
        showToast("Usuario creado", "success");
        cancelAdminUserForm();
        loadAdminUsers();
      } else {
        const d = await r.json();
        showToast(d.detail || "Error al crear usuario", "error");
      }
    } catch {
      showToast("Error de conexión", "error");
    }
  }
}

async function toggleUserStatus(userId, currentlyDisabled) {
  const action = currentlyDisabled ? "habilitar" : "deshabilitar";
  if (currentlyDisabled) {
    // Enable - update via PUT
    try {
      const r = await fetchWithAuth("/api/v1/admin/users/" + userId, {
        method: "PUT",
        body: JSON.stringify({ disabled: false }),
      });
      if (r.ok) {
        showToast("Usuario habilitado", "success");
        loadAdminUsers();
      } else {
        const d = await r.json();
        showToast(d.detail || "Error", "error");
      }
    } catch {
      showToast("Error de conexión", "error");
    }
  } else {
    // Disable via POST /disable
    try {
      const r = await fetchWithAuth("/api/v1/admin/users/" + userId + "/disable", {
        method: "POST",
      });
      if (r.ok) {
        showToast("Usuario deshabilitado", "success");
        loadAdminUsers();
      } else {
        const d = await r.json();
        showToast(d.detail || "Error", "error");
      }
    } catch {
      showToast("Error de conexión", "error");
    }
  }
}

async function adminDeleteUser(userId) {
  if (!confirm("¿Eliminar este usuario permanentemente?")) return;
  try {
    const r = await fetchWithAuth("/api/v1/admin/users/" + userId, { method: "DELETE" });
    if (r.ok) {
      showToast("Usuario eliminado", "success");
      loadAdminUsers();
    } else {
      const d = await r.json();
      showToast(d.detail || "Error al eliminar usuario", "error");
    }
  } catch {
    showToast("Error de conexión", "error");
  }
}

window.agregarRandom = agregarRandom;
window.leerESP32 = leerESP32;
window.purgarTabla = purgarTabla;
window.mostrarLogin = mostrarLogin;
window.cerrarSesion = cerrarSesion;
window.loginUsuario = loginUsuario;
window.toggleRegistro = toggleRegistro;
window.cerrarLogin = cerrarLogin;
window.closeSensorModal = closeSensorModal;
window.openSensorModal = () => openSensorModal(userInfo);
window.showSensorForm = showSensorForm;
window.cancelSensorForm = cancelSensorForm;
window.saveSensor = saveSensor;
window.applyFilters = applyFilters;
window.resetFilters = resetFilters;
window.cambiarPagina = cambiarPagina;
window.refreshData = refreshData;
window.openProfileModal = openProfileModal;
window.closeProfileModal = closeProfileModal;
window.updateProfile = updateProfile;
window.changePassword = changePassword;
window.deleteOwnAccount = deleteOwnAccount;
window.openAdminPanel = openAdminPanel;
window.closeAdminPanel = closeAdminPanel;
window.showCreateUserForm = showCreateUserForm;
window.saveAdminUser = saveAdminUser;
window.cancelAdminUserForm = cancelAdminUserForm;
window.editCompanyInfo = editCompanyInfo;
window.saveCompanyInfo = saveCompanyInfo;
window.closeCompanyModal = closeCompanyModal;

setAuthFailureHandler(() => {
  userInfo = null;
  disconnectWebSocket();
  actualizarUI();
  mostrarEstadoSinSesion();
  mostrarLogin();
});

onSensorsChanged(() => {
  populateSensorFilter();
  actualizarUIPorRol();
});

document.addEventListener("DOMContentLoaded", async function () {
  actualizarUI();
  initSensorChart("chart-canvas", getSensorName);
  await fetchUserInfo();
  if (userInfo) {
    await loadSensors();
    await populateSensorFilter();
    startWebSocket(
      () => hasSession(),
      function onSensorData(p) {
        document.getElementById("temp-actual").textContent = p.temperature + "°C";
        document.getElementById("hum-actual").textContent = p.humidity + "%";

        appendChartPoint(p);

        if (_loadingData) {
          _wsDataPending = true;
        } else {
          const filterSensor = document.getElementById("filter-sensor").value;
          if (!filterSensor || filterSensor === p.sensor_id) {
            const tabla = document.getElementById("tabla-datos");
            const placeholder = tabla.querySelector(".status-msg");
            if (placeholder && tabla.children.length === 1) tabla.innerHTML = "";
            const fila = document.createElement("tr");
            fila.innerHTML = crearFilaHtml(p);
            tabla.insertBefore(fila, tabla.firstChild);
          }
        }

        const now = Date.now();
        if (now - lastWSToastTime > 5000) {
          showToast("Nuevo dato: " + p.temperature + "°C / " + p.humidity + "%", "info");
          lastWSToastTime = now;
        }

        loadDashboardStats();
      }
    );
    await loadInitialChartData();
    loadDashboardStats();
    loadCompanyInfo();
    loadLatestData();
    cargarDatos(1);
  } else {
    mostrarEstadoSinSesion();
  }

  ["login-username", "login-password"].forEach((id) => {
    document.getElementById(id).addEventListener("keydown", function (e) {
      if (e.key === "Enter") loginUsuario();
    });
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      const profileModal = document.getElementById("modal-profile");
      const adminModal = document.getElementById("modal-admin");
      const sensorModal = document.getElementById("modal-sensores");
      const loginModal = document.getElementById("modal-login");
      const companyModal = document.getElementById("modal-company");
      if (profileModal.style.display === "flex") closeProfileModal();
      else if (adminModal.style.display === "flex") closeAdminPanel();
      else if (sensorModal.style.display === "flex") closeSensorModal();
      else if (loginModal.style.display === "flex") cerrarLogin();
      else if (companyModal.style.display === "flex") closeCompanyModal();
    }
  });
});
