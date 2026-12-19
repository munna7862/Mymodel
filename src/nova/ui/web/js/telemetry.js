/**
 * Project NOVA 2.0 - Hardware Telemetry & Training Loss Visualizer
 * Polls REST endpoints and updates circular dials and interactive loss curves on HTML5 Canvas.
 */

export class TelemetryManager {
  constructor() {
    this.chartCanvas = document.getElementById("training-chart-canvas");
    this.chartCtx = this.chartCanvas ? this.chartCanvas.getContext("2d") : null;
    this.metricsData = [];
    this.pollTimer = null;

    this._bindEvents();
    this._initChartCanvas();
  }

  _bindEvents() {
    const btnRefresh = document.getElementById("btn-telemetry-refresh");
    if (btnRefresh) {
      btnRefresh.addEventListener("click", () => {
        this.fetchHardwareTelemetry();
        this.fetchTrainingMetrics();
      });
    }
  }

  _initChartCanvas() {
    if (!this.chartCanvas) return;
    const parent = this.chartCanvas.parentElement;
    if (parent) {
      this.chartCanvas.width = parent.clientWidth - 40;
      this.chartCanvas.height = 220;
    }
  }

  startPolling(intervalMs = 4000) {
    this.fetchHardwareTelemetry();
    this.fetchTrainingMetrics();
    this.pollTimer = setInterval(() => {
      this.fetchHardwareTelemetry();
      this.fetchTrainingMetrics();
    }, intervalMs);
  }

  stopPolling() {
    if (this.pollTimer) {
      clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
  }

  async fetchHardwareTelemetry() {
    try {
      const res = await fetch("/api/v1/telemetry/hardware");
      if (!res.ok) return;
      const data = await res.json();
      this.updateDials(data);
    } catch (err) {
      console.warn("[Telemetry] Failed to fetch hardware metrics:", err);
    }
  }

  updateDials(data) {
    const circumference = 339.29; // 2 * pi * 54

    // VRAM Dial
    const vramCircle = document.getElementById("vram-progress-circle");
    const vramText = document.getElementById("vram-val-text");
    const vramSub = document.getElementById("vram-subtext");
    const vramBadge = document.getElementById("vram-device-badge");
    if (vramCircle && vramText) {
      const pct = Math.min(100, Math.max(0, data.vram_utilization_pct || 0));
      const offset = circumference - (pct / 100) * circumference;
      vramCircle.style.strokeDashoffset = offset;
      vramText.textContent = data.vram_utilization_pct == null ? "—" : `${Math.round(pct)}%`;
      if (vramSub) vramSub.textContent = data.vram_allocated_mb == null ? "Unavailable" : `${Math.round(data.vram_allocated_mb)} MB / ${Math.round(data.vram_total_mb)} MB`;
      if (vramBadge) vramBadge.textContent = data.device_name ? data.device_name.slice(0, 16) : "CUDA GPU";
    }

    // GPU Temp Dial
    const tempCircle = document.getElementById("temp-progress-circle");
    const tempText = document.getElementById("temp-val-text");
    const tempBadge = document.getElementById("temp-status-badge");
    if (tempCircle && tempText) {
      const temp = data.gpu_temperature_c;
      const tempPct = Math.min(100, Math.max(0, (temp / 90) * 100));
      const offset = circumference - (tempPct / 100) * circumference;
      tempCircle.style.strokeDashoffset = offset;
      tempText.textContent = temp == null ? "—" : `${Math.round(temp)}°C`;
      if (tempBadge) {
        if (temp == null) {
          tempBadge.textContent = "UNAVAILABLE";
          tempBadge.style.background = "transparent";
          tempBadge.style.color = "inherit";
        } else if (temp > 80) {
          tempBadge.textContent = "HOT";
          tempBadge.style.background = "rgba(244, 63, 94, 0.15)";
          tempBadge.style.color = "#f43f5e";
        } else if (temp > 70) {
          tempBadge.textContent = "WARM";
          tempBadge.style.background = "rgba(245, 158, 11, 0.15)";
          tempBadge.style.color = "#f59e0b";
        } else {
          tempBadge.textContent = "OPTIMAL";
          tempBadge.style.background = "rgba(16, 185, 129, 0.15)";
          tempBadge.style.color = "#10b981";
        }
      }
    }

    // System RAM Dial
    const ramCircle = document.getElementById("ram-progress-circle");
    const ramText = document.getElementById("ram-val-text");
    const ramSub = document.getElementById("ram-subtext");
    if (ramCircle && ramText) {
      const pct = Math.min(100, Math.max(0, data.ram_utilization_pct || 0));
      const offset = circumference - (pct / 100) * circumference;
      ramCircle.style.strokeDashoffset = offset;
      ramText.textContent = `${Math.round(pct)}%`;
      if (ramSub) ramSub.textContent = `${data.ram_used_gb.toFixed(1)} GB / ${data.ram_total_gb.toFixed(1)} GB`;
    }

    // Host CPU Dial
    const cpuCircle = document.getElementById("cpu-progress-circle");
    const cpuText = document.getElementById("cpu-val-text");
    if (cpuCircle && cpuText) {
      const pct = Math.min(100, Math.max(0, data.cpu_utilization_pct || 0));
      const offset = circumference - (pct / 100) * circumference;
      cpuCircle.style.strokeDashoffset = offset;
      cpuText.textContent = `${Math.round(pct)}%`;
    }
  }

  async fetchTrainingMetrics() {
    try {
      const res = await fetch("/api/v1/training/metrics");
      if (!res.ok) return;
      const data = await res.json();
      this.metricsData = data.metrics || [];
      const runInfo = document.getElementById("training-run-info");
      if (runInfo) {
        runInfo.textContent = data.simulated
          ? `Simulation · ${data.run_id} · ${data.model_name} · ${data.status}`
          : data.status === "idle" ? "No saved runs" : "Metrics unavailable";
      }
      this.renderTrainingChart();
    } catch (err) {
      console.warn("[Telemetry] Failed to fetch training metrics:", err);
    }
  }

  renderTrainingChart() {
    if (!this.chartCtx || !this.chartCanvas) return;
    const ctx = this.chartCtx;
    const w = this.chartCanvas.width;
    const h = this.chartCanvas.height;
    const padX = 45;
    const padY = 25;

    ctx.clearRect(0, 0, w, h);
    if (!this.metricsData.length) return;

    // Find min & max
    const maxLoss = Math.max(...this.metricsData.map(m => m.loss), 3.0);
    const minLoss = 0.0;
    const totalSteps = Math.max(...this.metricsData.map(m => m.step), 25);

    // Draw Grid Lines
    ctx.strokeStyle = "rgba(255, 255, 255, 0.06)";
    ctx.lineWidth = 1;
    ctx.font = "10px 'JetBrains Mono', monospace";
    ctx.fillStyle = "rgba(148, 163, 184, 0.6)";

    const numRows = 4;
    for (let i = 0; i <= numRows; i++) {
      const y = padY + (i / numRows) * (h - padY * 2);
      const val = (maxLoss - (i / numRows) * (maxLoss - minLoss)).toFixed(1);
      ctx.beginPath();
      ctx.moveTo(padX, y);
      ctx.lineTo(w - 20, y);
      ctx.stroke();
      ctx.fillText(val, 10, y + 3);
    }

    // Step labels on X axis
    const numCols = 5;
    for (let i = 0; i <= numCols; i++) {
      const x = padX + (i / numCols) * (w - padX - 20);
      const stepVal = Math.round((i / numCols) * totalSteps);
      ctx.fillText(`s${stepVal}`, x - 8, h - 8);
    }

    // Draw Training Loss Curve (Cyan)
    ctx.beginPath();
    this.metricsData.forEach((pt, i) => {
      const x = padX + (pt.step / totalSteps) * (w - padX - 20);
      const y = padY + ((maxLoss - pt.loss) / (maxLoss - minLoss)) * (h - padY * 2);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2.5;
    ctx.shadowColor = "#38bdf8";
    ctx.shadowBlur = 10;
    ctx.stroke();
    ctx.shadowBlur = 0;

    // Draw Validation Perplexity Curve (Purple, scaled)
    ctx.beginPath();
    const perpPoints = this.metricsData.filter(m => m.validation_perplexity !== null);
    if (perpPoints.length > 0) {
      const maxPerp = 12.0;
      perpPoints.forEach((pt, i) => {
        const x = padX + (pt.step / totalSteps) * (w - padX - 20);
        const y = padY + ((maxPerp - pt.validation_perplexity) / maxPerp) * (h - padY * 2);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.strokeStyle = "#a855f7";
      ctx.lineWidth = 2;
      ctx.stroke();
    }

    // Draw Data Point Circles
    this.metricsData.forEach(pt => {
      const x = padX + (pt.step / totalSteps) * (w - padX - 20);
      const y = padY + ((maxLoss - pt.loss) / (maxLoss - minLoss)) * (h - padY * 2);
      ctx.beginPath();
      ctx.arc(x, y, 4, 0, Math.PI * 2);
      ctx.fillStyle = "#38bdf8";
      ctx.fill();
      ctx.strokeStyle = "#fff";
      ctx.lineWidth = 1;
      ctx.stroke();
    });
  }
}
