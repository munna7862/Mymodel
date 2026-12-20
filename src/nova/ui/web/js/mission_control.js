/**
 * Project NOVA 2.0 - Mission Command Center
 * Handles autonomous research mission launching, step-by-step ReAct DAG progress monitoring, and abort controls.
 */

export function renderVerification(element, report) {
  if (!element) return;
  element.replaceChildren();
  element.hidden = !report;
  if (!report) return;

  function line(parent, tag, value) {
    const node = document.createElement(tag);
    node.textContent = value;
    parent.appendChild(node);
    return node;
  }

  const verified = report.claims.filter(c => c.state === "VERIFIED").length;
  const heading = line(element, "strong",
    `Evidence · ${report.status} · ${verified}/${report.claims.length} claims verified (${(report.coverage * 100).toFixed(1)}%)`);
  heading.style.color = report.status === "verified" ? "#34d399" : "#fbbf24";
  for (const [title, claims] of [["Claim review", report.claims], ["Before revision", report.prior_conflicts]]) {
    if (!claims.length) continue;
    line(element, "div", title).style.color = "var(--text-muted)";
    for (const claim of claims) {
      const panel = line(element, "details", "");
      const citations = claim.citations.map(id => `[${id}]`).join(" ");
      line(panel, "summary", `${claim.state} · ${claim.text} ${citations}`).style.cursor = "pointer";
      panel.open = claim.conflicts.length > 0;
      line(panel, "div", `${claim.independent.length} independent sources`);
      if (claim.reasons.length) line(panel, "div", claim.reasons.join(", "));
      for (const [label, matches] of [["Support", claim.support], ["Conflict", claim.conflicts]]) {
        for (const match of matches) line(panel, "div", `${label} [${match.index}] “${match.quote}”`);
      }
    }
  }

  const sources = line(element, "details", "");
  line(sources, "summary", `Sources (${report.sources.length})`).style.cursor = "pointer";
  sources.open = true;
  for (const source of report.sources) {
    line(sources, "div", `[${source.index}] ${source.url}`);
    const age = source.age_days == null ? "unknown ingestion age" : `ingested ${source.age_days} days ago`;
    line(sources, "small", `${age} · risk ${source.risk ?? "unknown"} · ${source.exclusions.join(", ") || "eligible"}`);
  }
}

export function renderResearchTrace(element, trace) {
  if (!element) return;
  element.hidden = !trace;
  element.replaceChildren();
  if (!trace) return;

  const add = (tag, value) => {
    const row = document.createElement(tag);
    row.textContent = value;
    element.appendChild(row);
  };
  add("strong", `Web research · ${trace.engine}`);
  if (trace.note) add("div", trace.note);
  if (!trace.queries.length && !trace.note) add("div", "Checking local evidence first…");
  for (const search of trace.queries) add("div", `Search · ${search.status} · ${search.query}`);
  for (const page of trace.pages) {
    const citation = page.source_id ? ` [${page.source_id}]` : "";
    const redirect = page.final_url && page.final_url !== page.url ? ` → ${page.final_url}` : "";
    add("div", `Page${citation} · ${page.status} · ${page.url}${redirect}`);
  }
  trace.checks.forEach((check, index) => {
    add("div", `Verification ${index + 1} · ${check.status} · ${(check.coverage * 100).toFixed(1)}%`);
  });
}

export class MissionControlManager {
  constructor(toastCallback = null) {
    this.showToast = toastCallback || console.log;
    this.activeMissionId = null;
    this.pollInterval = null;

    this._bindEvents();
    this.fetchRecentMissions();
  }

  _bindEvents() {
    document.getElementById("maintenance-read")?.addEventListener("click", () => this.readMaintenance());
    document.getElementById("nav-tab-missions")?.addEventListener("click", () => this.readMaintenance());
    const btnLaunch = document.getElementById("btn-launch-mission");
    if (btnLaunch) {
      btnLaunch.addEventListener("click", () => this.launchMission());
    }

    const btnStop = document.getElementById("btn-stop-mission");
    if (btnStop) {
      btnStop.addEventListener("click", () => this.stopActiveMission());
    }
  }

  async readMaintenance() {
    const label = document.getElementById("maintenance-status");
    const details = document.getElementById("maintenance-details");
    const list = document.getElementById("maintenance-attempts");
    if (!label || !details || !list) return;
    try {
      const response = await fetch("/api/v1/maintenance", { cache: "no-store" });
      if (!response.ok) throw new Error();
      const { last, recent } = await response.json();
      const when = value => new Date(value).toLocaleString();
      label.textContent = last
        ? `${when(last.checked)} · ${last.state.replaceAll("_", " ")} · ${last.due} due · ${last.attempts} attempted` +
          (last.web_deferred ? ` · ${last.web_deferred} deferred by web budget` : "") +
          (last.reasons.length ? " · " + last.reasons.join(", ") : "")
        : "No recorded cycles. Start the local worker with nova maintenance watch.";
      list.replaceChildren();
      for (const entry of recent) {
        const row = document.createElement("li");
        const changes = entry.changes;
        row.textContent = `${when(entry.started)} · ${entry.reason} · ${entry.outcome.replaceAll("_", " ")} · ` +
          (entry.online ? `web · ${entry.queries} queries · ${entry.pages} pages · ${entry.discovered} discovered · ` : "") +
          `${changes.corrected} corrected, ${changes.reconfirmed} reconfirmed, ${changes.disputed} disputed, ${changes.skipped} skipped`;
        list.appendChild(row);
      }
      details.hidden = recent.length === 0;
    } catch {
      details.hidden = true;
      label.textContent = "Maintenance report unavailable.";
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
        body: JSON.stringify({
          goal, max_steps: maxSteps,
          from_chat: goalInput.dataset.fromChat === "true",
          refresh: document.getElementById("mission-refresh")?.checked === true,
          online: document.getElementById("mission-online")?.checked === true,
        }),
      });

      if (!res.ok) {
        const err = await res.json();
        this.showToast(`Failed to launch mission: ${err.error?.message || res.statusText}`, "error");
        return;
      }

      const data = await res.json();
      const online = document.getElementById("mission-online");
      if (online) online.checked = false;
      const refresh = document.getElementById("mission-refresh");
      if (refresh) refresh.checked = false;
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
      renderResearchTrace(document.getElementById("mission-web-progress"), data.web);
      renderVerification(document.getElementById("mission-evidence"), data.verification);
      const report = document.getElementById("mission-report");
      if (report) {
        report.textContent = [
          data.summary,
          data.changes ? `Refresh: ${data.changes.reconfirmed} reconfirmed, ${data.changes.corrected} corrected, ${data.changes.disputed} disputed, ${data.changes.skipped} skipped.` : "",
          data.memories_saved != null ? `Verified memories saved: ${data.memories_saved}` : "",
          ...(data.verification ? [] : data.sources || []).map((url, i) => `[${i + 1}] ${url}`),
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
