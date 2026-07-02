import { fetchWithAuth } from "./api.js";
import { escHtml, showToast } from "./utils.js";

let sensorsList = [];
let currentUser = null;
let _onSensorsChanged = null;

export function onSensorsChanged(cb) {
  _onSensorsChanged = typeof cb === "function" ? cb : null;
}

export function getSensors() {
  return sensorsList;
}

export async function loadSensors() {
  try {
    const r = await fetchWithAuth("/api/v1/sensors");
    if (r.ok) sensorsList = await r.json();
  } catch { sensorsList = []; }
}

export function getSensorName(sensorId) {
  if (sensorId === "manual") return "Manual";
  const s = sensorsList.find((x) => x.id === sensorId);
  return s ? s.name : sensorId;
}

export async function openSensorModal(userInfo) {
  currentUser = userInfo;
  await loadSensors();
  renderSensorList();
  document.getElementById("modal-sensores").style.display = "flex";
  document.getElementById("sensor-form").style.display = "none";
  document.getElementById("sensor-list-view").style.display = "block";
  const role = userInfo?.role;
  if (role === "admin" || role === "super_admin") {
    document.getElementById("sensor-modal-title").textContent = "Gestionar Dispositivos";
  } else if (role === "operator") {
    document.getElementById("sensor-modal-title").textContent = "Dispositivos";
  } else {
    document.getElementById("sensor-modal-title").textContent = "Mis Dispositivos";
  }
}

export function closeSensorModal() {
  document.getElementById("modal-sensores").style.display = "none";
}

function canEditSensor(sensor) {
  if (!currentUser) return false;
  const role = currentUser.role;
  if (role === "admin" || role === "super_admin") return true;
  return sensor.owner_id === currentUser.id;
}

function renderSensorList() {
  const tbody = document.getElementById("sensor-tabla-body");
  tbody.innerHTML = "";
  for (const s of sensorsList) {
    const tr = document.createElement("tr");
    const editable = canEditSensor(s);
    tr.innerHTML =
      "<td>" + escHtml(s.name) + "</td>" +
      "<td>" + escHtml(s.location || "-") + "</td>" +
      "<td>" + escHtml(s.sensor_type) + "</td>" +
      "<td>" + (s.active ? "Activo" : "Inactivo") + "</td>" +
      "<td></td>";
    const actionTd = tr.lastElementChild;
    if (editable) {
      const editBtn = document.createElement("button");
      editBtn.className = "btn btn-small btn-blue";
      editBtn.textContent = "Editar";
      editBtn.dataset.sensorId = s.id;
      editBtn.addEventListener("click", () => {
        const found = sensorsList.find(x => x.id === editBtn.dataset.sensorId);
        if (found) showSensorForm(found);
      });
      actionTd.appendChild(editBtn);
      actionTd.appendChild(document.createTextNode(" "));
      const delBtn = document.createElement("button");
      delBtn.className = "btn btn-small btn-red";
      delBtn.textContent = "Eliminar";
      delBtn.dataset.sensorId = s.id;
      delBtn.addEventListener("click", () => deleteSensorById(delBtn.dataset.sensorId));
      actionTd.appendChild(delBtn);
    }
    tbody.appendChild(tr);
  }
}

export function showSensorForm(sensor) {
  document.getElementById("sensor-list-view").style.display = "none";
  document.getElementById("sensor-form").style.display = "block";
  document.getElementById("sensor-modal-title").textContent = sensor ? "Editar Dispositivo" : "Nuevo Dispositivo";
  document.getElementById("sensor-id").value = sensor ? sensor.id : "";
  document.getElementById("sensor-name").value = sensor ? sensor.name : "";
  document.getElementById("sensor-location").value = sensor ? sensor.location || "" : "";
  document.getElementById("sensor-topic").value = sensor ? sensor.mqtt_topic_prefix : "";
  document.getElementById("sensor-type").value = sensor ? sensor.sensor_type : "temperature_humidity";
  document.getElementById("sensor-active").checked = sensor ? sensor.active : true;
}

export function cancelSensorForm() {
  openSensorModal(currentUser);
}

export async function saveSensor() {
  const id = document.getElementById("sensor-id").value;
  const body = {
    name: document.getElementById("sensor-name").value.trim(),
    location: document.getElementById("sensor-location").value.trim() || null,
    mqtt_topic_prefix: document.getElementById("sensor-topic").value.trim(),
    sensor_type: document.getElementById("sensor-type").value,
  };
  if (id) body.active = document.getElementById("sensor-active").checked;
  if (!body.name || !body.mqtt_topic_prefix) {
    showToast("Nombre y topic son requeridos", "error");
    return;
  }
  try {
    const method = id ? "PATCH" : "POST";
    const url = id ? "/api/v1/sensors/" + id : "/api/v1/sensors";
    const r = await fetchWithAuth(url, { method, body: JSON.stringify(body) });
    if (r.ok) {
      showToast(id ? "Sensor actualizado" : "Sensor creado", "success");
      closeSensorModal();
      await loadSensors();
      if (_onSensorsChanged) _onSensorsChanged();
    } else {
      const d = await r.json();
      showToast(d.detail || "Error al guardar sensor", "error");
    }
  } catch {
    showToast("Error de conexión", "error");
  }
}

export async function deleteSensorById(id) {
  if (!confirm("¿Eliminar sensor?")) return;
  try {
    const r = await fetchWithAuth("/api/v1/sensors/" + id, { method: "DELETE" });
    if (r.ok) {
      showToast("Sensor eliminado", "success");
      await loadSensors();
      renderSensorList();
      if (_onSensorsChanged) _onSensorsChanged();
    } else {
      showToast("Error al eliminar sensor", "error");
    }
  } catch {
    showToast("Error de conexión", "error");
  }
}

export async function populateSensorFilter() {
  const sel = document.getElementById("filter-sensor");
  const current = sel.value;
  sel.innerHTML = '<option value="">Todos los sensores</option>';
  for (const s of sensorsList) {
    const opt = document.createElement("option");
    opt.value = s.id;
    opt.textContent = s.name;
    sel.appendChild(opt);
  }
  sel.value = current;
}
