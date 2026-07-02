import Chart from "chart.js/auto";

import { fetchWithAuth } from "./api.js";

const MAX_CHART_POINTS = 100;

let chartInstance = null;
let chartData = [];
let resolveSensorName = (sensorId) => sensorId;

function formatChartTime(timestamp) {
  return new Date(timestamp).toLocaleTimeString("es-AR", { hour12: false });
}

function renderChartData() {
  if (!chartInstance) return;
  chartInstance.data.labels = chartData.map((item) => formatChartTime(item.timestamp));
  chartInstance.data.datasets[0].data = chartData.map((item) => item.temperature);
  chartInstance.data.datasets[1].data = chartData.map((item) => item.humidity);
  chartInstance.update("none");
}

export function initSensorChart(canvasId, sensorNameResolver) {
  resolveSensorName = sensorNameResolver;
  const ctx = document.getElementById(canvasId).getContext("2d");
  chartInstance = new Chart(ctx, {
    type: "line",
    data: {
      labels: [],
      datasets: [
        {
          label: "Temperatura (°C)",
          data: [],
          borderColor: "#ff7b00",
          backgroundColor: "rgba(255,123,0,0.1)",
          yAxisID: "y",
          tension: 0.3,
          fill: true,
          pointRadius: 0,
        },
        {
          label: "Humedad (%)",
          data: [],
          borderColor: "#22c55e",
          backgroundColor: "rgba(34,197,94,0.1)",
          yAxisID: "y1",
          tension: 0.3,
          fill: true,
          pointRadius: 0,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: { duration: 300 },
      interaction: { intersect: false, mode: "index" },
      plugins: {
        legend: {
          labels: { color: "#a1a1aa" },
        },
        tooltip: {
          callbacks: {
            afterBody(items) {
              const raw = chartData[items[0].dataIndex];
              if (raw && raw.sensor_id) return "Sensor: " + resolveSensorName(raw.sensor_id);
              return "";
            },
          },
        },
      },
      scales: {
        x: {
          ticks: { color: "#a1a1aa", maxTicksLimit: 10 },
          grid: { color: "rgba(255,255,255,0.05)" },
        },
        y: {
          type: "linear",
          display: true,
          position: "left",
          title: { display: true, text: "°C", color: "#ff7b00" },
          ticks: { color: "#a1a1aa" },
          grid: { color: "rgba(255,255,255,0.05)" },
        },
        y1: {
          type: "linear",
          display: true,
          position: "right",
          title: { display: true, text: "%", color: "#22c55e" },
          ticks: { color: "#a1a1aa" },
          grid: { drawOnChartArea: false },
        },
      },
    },
  });
}

export function appendChartPoint(record) {
  chartData.push(record);
  const isOverflow = chartData.length > MAX_CHART_POINTS;
  if (isOverflow) chartData.shift();

  if (!chartInstance) return;
  chartInstance.data.labels.push(formatChartTime(record.timestamp));
  chartInstance.data.datasets[0].data.push(record.temperature);
  chartInstance.data.datasets[1].data.push(record.humidity);
  if (isOverflow) {
    chartInstance.data.labels.shift();
    chartInstance.data.datasets[0].data.shift();
    chartInstance.data.datasets[1].data.shift();
  }
  chartInstance.update("none");
}

export function clearChart() {
  chartData = [];
  renderChartData();
}

export async function loadInitialChartData() {
  try {
    const response = await fetchWithAuth("/api/v1/data?page=1&page_size=" + MAX_CHART_POINTS);
    if (!response.ok) return;
    const data = await response.json();
    const items = data.items || [];
    chartData = items.slice(0, MAX_CHART_POINTS).reverse();
    renderChartData();
  } catch {
    console.warn("loadInitialChartData: falló la carga del gráfico");
  }
}
