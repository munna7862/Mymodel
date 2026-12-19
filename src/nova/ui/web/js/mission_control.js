/**
 * Project NOVA 2.0 - Mission Command Center
 * Handles autonomous research mission launching, step-by-step ReAct DAG progress monitoring, and abort controls.
 */

export class MissionControlManager {
  constructor(toastCallback = null) {
    this.showToast = toastCallback || console.log;
    this.activeMissionId = null;
    this.pollInterval = null;

    this._bindEvents();
    this.fetchRecentMissions();
  }

  _bindEvents() {
    const btnLaunch = document.getElementById("btn-launch-mission");
    if (btnLaunch) {
      btnLaunch.addEventListener("click", () => this.launchMission());
    }

    const btnStop = document.getElementById("btn-stop-mission");
    if (btnStop) {
      btnStop.addEventListener("click", () => this.stopActiveMission());
    }
  }

  async launchMission() {
    const goalInput = document.getElementById("mission-goal-input");
    const maxStepsInput = document.getElementById("mission-max-steps");
    const goal = goalInput ? goalInput.value.trim() : "";
    const maxSteps = maxStepsInput ? parseInt(maxStepsInput.value, 10) || 4 : 4;

    if (!goal) {
      this.showToast("Please enter a research goal first.", "error");
      return;
    }

    try {
      const res = await fetch("/api/v1/missions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ goal, max_steps: maxSteps }),
      });

      if (!res.ok) {
        const err = await res.json();
        this.showToast(`Failed to launch mission: ${err.error?.message || res.statusText}`, "error");
        return;
      }

      const data = await res.json();
      this.activeMissionId = data.mission_id;
      this.showToast(`Mission launched: ${data.mission_id}`, "success");

      // Update UI
      const btnStop = document.getElementById("btn-stop-mission");
      if (btnStop) btnStop.style.display = "inline-flex";

      this.fetchMissionDetails(this.activeMissionId);
      this.startPollingMission(this.activeMissionId);
      this.fetchRecentMissions();
    } catch (err) {
      this.showToast(`Error launching mission: ${err.message}`, "error");
    }
  }

  async stopActiveMission() {
    if (!this.activeMissionId) return;

    try {
      const res = await fetch(`/api/v1/missions/${this.activeMissionId}/stop`, {
        method: "POST",
      });
      if (res.ok) {
        this.showToast(`Mission ${this.activeMissionId} stopped.`, "info");
        this.fetchMissionDetails(this.activeMissionId);
        const btnStop = document.getElementById("btn-stop-mission");
        if (btnStop) btnStop.style.display = "none";
      }
    } catch (err) {
      this.showToast(`Failed to stop mission: ${err.message}`, "error");
    }
  }

  startPollingMission(missionId) {
    if (this.pollInterval) clearInterval(this.pollInterval);
    this.pollInterval = setInterval(async () => {
      await this.fetchMissionDetails(missionId);
    }, 2500);
  }

  async fetchMissionDetails(missionId) {
    try {
      const res = await fetch(`/api/v1/missions/${missionId}`);
      if (!res.ok) return;
      const data = await res.json();

      if (missionId !== this.activeMissionId) return;
      const report = document.getElementById("mission-report");
      if (report) {
        report.textContent = [
          data.summary,
          ...(data.sources || []).map((url, i) => `[${i + 1}] ${url}`),
          ...(data.artifacts || []),
        ].filter(Boolean).join("\n");
      }
      const titleEl = document.getElementById("active-mission-title");
      const statusEl = document.getElementById("active-mission-status");
      const idEl = document.getElementById("active-mission-id");
      const dagList = document.getElementById("dag-step-list");

      if (titleEl) titleEl.textContent = data.goal ? `Goal: ${data.goal}` : "Active Mission";
      if (statusEl) {
        statusEl.textContent = data.status;
        statusEl.className = `category-tag ${data.status.toLowerCase()}`;
      }
      if (idEl) idEl.textContent = data.mission_id;

      if (dagList && data.steps) {
        dagList.innerHTML = "";
        data.steps.forEach(step => {
          const card = document.createElement("div");
          card.className = `dag-step-card ${step.status}`;
          card.innerHTML = `
            <div class="dag-step-header">
              <strong style="font-size: 0.9rem;">${step.step_id}: ${step.action}</strong>
              <span class="step-status-pill ${step.status}">${step.status}</span>
            </div>
            <div style="font-size: 0.8rem; color: var(--text-secondary); display: flex; gap: 0.5rem;">
              <span>Tool: <strong style="color: #38bdf8;">${step.tool_name}</strong></span>
            </div>
          `;
          if (step.output) {
            const output = document.createElement("div");
            output.textContent = step.output;
            output.style.whiteSpace = "pre-wrap";
            card.appendChild(output);
          }
          dagList.appendChild(card);
        });
      }

      const stopButton = document.getElementById("btn-stop-mission");
      if (stopButton) stopButton.style.display = data.status === "RUNNING" ? "inline-flex" : "none";
      if (data.status === "PLANNED" || data.status === "COMPLETED" || data.status === "STOPPED" || data.status === "FAILED") {
        if (this.pollInterval) {
          clearInterval(this.pollInterval);
          this.pollInterval = null;
          this.fetchRecentMissions();
        }
        const btnStop = document.getElementById("btn-stop-mission");
        if (btnStop) btnStop.style.display = "none";
      }
    } catch (err) {
      console.warn("[MissionControl] Failed to fetch details:", err);
    }
  }

  async fetchRecentMissions() {
    try {
      const res = await fetch("/api/v1/missions");
      if (!res.ok) return;
      const missions = await res.json();
      const listEl = document.getElementById("mission-history-list");
      if (!listEl) return;

      listEl.innerHTML = "";
      missions.slice(-5).reverse().forEach(m => {
        const item = document.createElement("div");
        item.style.padding = "0.4rem 0.6rem";
        item.style.background = "rgba(255,255,255,0.03)";
        item.style.borderRadius = "4px";
        item.style.cursor = "pointer";
        item.innerHTML = `
          <div style="display: flex; justify-content: space-between;">
            <span style="font-weight: 600; color: #38bdf8;">${m.mission_id}</span>
            <span class="step-status-pill ${m.status}">${m.status}</span>
          </div>
          <div style="color: var(--text-muted); font-size: 0.75rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;"></div>
        `;
        item.lastElementChild.textContent = m.goal;
        item.addEventListener("click", () => {
          this.activeMissionId = m.mission_id;
          this.fetchMissionDetails(m.mission_id);
          this.startPollingMission(m.mission_id);
        });
        listEl.appendChild(item);
      });
    } catch (err) {
      console.warn("[MissionControl] Failed to fetch history:", err);
    }
  }
}
