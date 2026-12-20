/**
 * Project NOVA 2.0 - Master SPA Application Controller
 * Orchestrates views, live streams, graph explorer, telemetry polling, and mission controls.
 */

import { NovaWebSocketClient } from "./websocket_client.js";
import { CognitiveStreamViewer } from "./cognitive_stream.js";
import { CognitiveKnowledgeGraph } from "./knowledge_graph.js";
import { TelemetryManager } from "./telemetry.js";
import { MissionControlManager } from "./mission_control.js";
import { AgentChatConsole } from "./chat_console.js";

class NovaDashboardApp {
  constructor() {
    this.streamViewer = null;
    this.knowledgeGraph = null;
    this.telemetryManager = null;
    this.missionControl = null;
    this.chatConsole = null;
    this.liveWsClient = null;

    this.activeTab = "tab-stream";
    this.statusTimer = null;
  }

  init() {
    console.log("[Nova Dashboard] Initializing Web GUI SPA Application...");

    // 1. Initialize Toast System
    this._initToastSystem();

    // 2. Initialize Subsystems
    this.streamViewer = new CognitiveStreamViewer("stream-feed", "stream-event-count");
    this.knowledgeGraph = new CognitiveKnowledgeGraph("graph-canvas");
    this.telemetryManager = new TelemetryManager();
    this.missionControl = new MissionControlManager((msg, type) => this.showToast(msg, type));
    this.chatConsole = new AgentChatConsole((msg, type) => this.showToast(msg, type));

    // 3. Bind Navigation Tabs
    this._bindNavigation();

    // 4. Connect Live Stream WebSocket
    this._initLiveWebSocket();

    // 5. Load Initial Knowledge Graph & System Status
    this._loadInitialGraphData();
    this._startStatusPolling();

    // 6. Bind Simulation Button
    const btnSim = document.getElementById("btn-stream-simulate");
    if (btnSim) {
      btnSim.addEventListener("click", () => this._simulateEvent());
    }

    const btnGraphRefresh = document.getElementById("btn-graph-refresh");
    if (btnGraphRefresh) {
      btnGraphRefresh.addEventListener("click", () => this._loadInitialGraphData());
    }

    // Start background telemetry polling
    this.telemetryManager.startPolling(4000);
    this.showToast("Nova Command Center online and ready.", "info");
  }

  _bindNavigation() {
    const navItems = document.querySelectorAll(".nav-item");
    const views = document.querySelectorAll(".tab-view");

    navItems.forEach(item => {
      item.addEventListener("click", () => {
        const targetTab = item.getAttribute("data-tab");
        if (!targetTab) return;

        navItems.forEach(n => n.classList.remove("active"));
        views.forEach(v => v.classList.remove("active"));

        item.classList.add("active");
        const activeView = document.getElementById(targetTab);
        if (activeView) {
          activeView.classList.add("active");
          this.activeTab = targetTab;

          // Trigger graph canvas resize/fit if switching to graph tab
          if (targetTab === "tab-graph" && this.knowledgeGraph) {
            setTimeout(() => {
              this.knowledgeGraph._resizeCanvas();
              this.knowledgeGraph.fitView();
            }, 100);
          }
          // Trigger chart render if switching to telemetry tab
          if (targetTab === "tab-telemetry" && this.telemetryManager) {
            setTimeout(() => {
              this.telemetryManager._initChartCanvas();
              this.telemetryManager.renderTrainingChart();
            }, 100);
          }
        }
      });
    });
  }

  _initLiveWebSocket() {
    this.liveWsClient = new NovaWebSocketClient("/ws/live");

    const statusDot = document.getElementById("ws-status-dot");
    const statusText = document.getElementById("ws-status-text");
    const latencyVal = document.getElementById("ws-latency-val");

    this.liveWsClient.on("open", () => {
      if (statusDot) statusDot.classList.remove("disconnected");
      if (statusText) statusText.textContent = "Live Stream Active";
    });

    this.liveWsClient.on("close", () => {
      if (statusDot) statusDot.classList.add("disconnected");
      if (statusText) statusText.textContent = "Reconnecting...";
    });

    this.liveWsClient.on("latency", (ms) => {
      if (latencyVal) latencyVal.textContent = `${ms} ms`;
    });

    this.liveWsClient.on("connected", (data) => {
      if (data.history && Array.isArray(data.history)) {
        data.history.forEach(evt => this.streamViewer.addEvent(evt));
      }
    });

    this.liveWsClient.on("live_event", (data) => {
      if (data.event) {
        this.streamViewer.addEvent(data.event);
      }
    });

    this.liveWsClient.connect();
  }

  async _loadInitialGraphData() {
    try {
      const res = await fetch("/api/v1/graph");
      if (!res.ok) return;
      const data = await res.json();
      if (this.knowledgeGraph && data.nodes) {
        this.knowledgeGraph.loadData(data.nodes, data.edges || []);
      }
    } catch (err) {
      console.warn("[App] Failed to load graph data:", err);
    }
  }

  _startStatusPolling() {
    const poll = async () => {
      try {
        const res = await fetch("/api/v1/status");
        if (res.ok) {
          const data = await res.json();
          const online = document.getElementById("mission-online");
          const hint = document.getElementById("mission-web-hint");
          if (online && hint) {
            online.disabled = !data.web_engine;
            if (online.disabled) online.checked = false;
            hint.textContent = data.web_engine
              ? `If needed, send queries from this goal to ${data.web_engine} and fetch public pages. Keep private information out of the goal.`
              : "Offline only. Live search needs a real model and --enable-web-research.";
          }
          const modelBadge = document.getElementById("active-model-name");
          const uptimeVal = document.getElementById("server-uptime-val");
          const verBadge = document.getElementById("agent-version-badge");

          if (modelBadge && data.active_model) modelBadge.textContent = data.active_model;
          if (uptimeVal && data.uptime_seconds !== undefined) {
            uptimeVal.textContent = this._formatUptime(data.uptime_seconds);
          }
          if (verBadge && data.agent_version) verBadge.textContent = `v${data.agent_version}`;
        }
      } catch (err) {
        // quiet error
      }
    };
    poll();
    this.statusTimer = setInterval(poll, 5000);
  }

  _formatUptime(seconds) {
    const s = Math.floor(seconds);
    const m = Math.floor(s / 60);
    const h = Math.floor(m / 60);
    if (h > 0) return `${h}h ${m % 60}m`;
    if (m > 0) return `${m}m ${s % 60}s`;
    return `${s}s`;
  }

  _simulateEvent() {
    const categories = ["thought", "critique", "dream", "verification", "mission"];
    const cat = categories[Math.floor(Math.random() * categories.length)];
    const titles = {
      thought: "Epistemic Goal Deconstruction",
      critique: "Metacognitive Coherence Verification",
      dream: "Offline Synthetic Memory Consolidation",
      verification: "Truth Maintenance Defeasible Check",
      mission: "Autonomous Research Step Completed",
    };
    const contents = {
      thought: "Decomposing user inquiry into topological sub-goals: Grounding definitions in **KnowledgeGraphStore** and computing k-hop neighborhood.",
      critique: "Reflective check: Confidence score $0.94$ exceeds verification threshold ($0.85$). Contradiction check: 0 cycles detected in reasoning graph.",
      dream: "Simulating counterfactual edge permutations across memory clusters. Distilling 14 high-confidence triplets into authoritative SQLite store.",
      verification: "Evaluated truth maintenance status for active propositions: All predicates valid under temporal bounds `2026-08-16T14:45:00Z`.",
      mission: "Executed sandboxed tool step `web_search`: Extracted 4 canonical citations and generated structured markdown synthesis artifact.",
    };

    const simulated = {
      id: `sim-${Date.now()}`,
      category: cat,
      title: titles[cat],
      content: contents[cat],
      timestamp: Date.now() / 1000,
    };

    if (this.liveWsClient && this.liveWsClient.socket && this.liveWsClient.socket.readyState === WebSocket.OPEN) {
      this.liveWsClient.send({ action: "emit", event: simulated });
    } else {
      this.streamViewer.addEvent(simulated);
    }
    this.showToast(`Simulated ${cat.toUpperCase()} event broadcasted.`, "info");
  }

  _initToastSystem() {
    this.toastContainer = document.getElementById("toast-container");
  }

  showToast(message, type = "info") {
    if (!this.toastContainer) return;
    const toast = document.createElement("div");
    toast.className = `toast ${type}`;
    const icon = type === "success" ? "✓" : type === "error" ? "⚠" : "ℹ";
    toast.innerHTML = `<span style="font-weight: bold;">${icon}</span> <span>${message}</span>`;
    this.toastContainer.appendChild(toast);

    setTimeout(() => {
      toast.style.opacity = "0";
      toast.style.transform = "translateY(8px)";
      toast.style.transition = "all 0.3s ease";
      setTimeout(() => toast.remove(), 300);
    }, 4000);
  }
}

// Instantiate on DOM ready
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", () => {
    window.novaApp = new NovaDashboardApp();
    window.novaApp.init();
  });
} else {
  window.novaApp = new NovaDashboardApp();
  window.novaApp.init();
}
