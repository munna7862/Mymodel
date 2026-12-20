/**
 * Project NOVA 2.0 - Interactive Agent Chat Console
 * Handles multi-turn conversational history and token-by-token WebSocket chat streaming.
 */

import { NovaWebSocketClient } from "./websocket_client.js";

export class AgentChatConsole {
  constructor(toastCallback = null) {
    this.showToast = toastCallback || console.log;
    this.historyEl = document.getElementById("chat-history");
    this.inputBox = document.getElementById("chat-input-box");
    this.btnSend = document.getElementById("btn-chat-send");
    this.btnAbort = document.getElementById("btn-chat-abort");
    this.btnClear = document.getElementById("btn-chat-clear");

    this.wsClient = new NovaWebSocketClient("/api/v1/ws/chat");
    this.currentResponseEl = null;
    this.currentBubbleEl = null;
    this.isStreaming = false;
    this.streamWatchdog = null;
    this.lastSentMessage = "";
    this.useMemory = true;
    this.requestSequence = 0;
    this.httpController = null;
    this.conversationHistory = []; // Multi-turn history buffer: [{role: "user"|"assistant", content: "..."}]

    this._bindEvents();
    this.wsClient.connect();
  }

  _bindEvents() {
    if (this.btnSend) {
      this.btnSend.addEventListener("click", () => this.sendMessage());
    }

    if (this.inputBox) {
      this.inputBox.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey) {
          e.preventDefault();
          this.sendMessage();
        }
      });
    }

    if (this.btnAbort) {
      this.btnAbort.addEventListener("click", () => this.abortGeneration());
    }

    if (this.btnClear) {
      this.btnClear.addEventListener("click", () => {
        this.abortGeneration();
        this.conversationHistory = [];
        if (this.historyEl) {
          this.historyEl.innerHTML = `
            <div class="chat-msg assistant">
              <strong>Nova:</strong> Conversation history cleared. Ready for your next query.
            </div>
          `;
        }
      });
    }

    // A browser can open the socket before it can receive application frames.
    this.chatReady = false;
    const ready = () => { this.chatReady = true; };
    this.wsClient.on("connected", ready);
    this.wsClient.on("pong", ready);
    this.wsClient.on("close", () => { this.chatReady = false; });

    // Handle WebSocket token events
    this.wsClient.on("token", (data) => {
      if (!this._currentFrame(data)) return;
      this._clearStreamWatchdog();
      if (this.currentResponseEl && data.delta !== undefined && data.delta !== null) {
        this.currentResponseEl.textContent += data.delta;
        if (this.historyEl) this.historyEl.scrollTop = this.historyEl.scrollHeight;
      }
    });

    this.wsClient.on("done", (data) => {
      if (!this._currentFrame(data)) return;
      this._clearStreamWatchdog();
      const responseEl = this.currentResponseEl;
      if (responseEl) {
        const fullText = responseEl.textContent || "";
        if (fullText) {
          this.conversationHistory.push({ role: "assistant", content: fullText });
        }
        if (data.metadata && responseEl.parentElement) {
          const meta = document.createElement("div");
          meta.style.fontSize = "0.75rem";
          meta.style.color = "var(--text-muted)";
          meta.style.marginTop = "0.3rem";
          meta.style.fontFamily = "var(--font-mono)";
          meta.textContent = `${data.metadata.total_tokens || 0} tokens · ${data.metadata.elapsed_ms || 0}ms · ${data.metadata.model || "dolphin3.0"}`;
          responseEl.parentElement.appendChild(meta);
          this._showRecall(responseEl.parentElement, data.metadata.recall);
        }
      }
      this._finishStreaming();
    });

    const disconnected = async (event) => {
      if (!this._currentFrame(event)) return;
      this._clearStreamWatchdog();
      const target = this.currentResponseEl;
      if (target && !target.textContent) {
        await this._fallbackHttpChat(this.lastSentMessage, target, this.currentBubbleEl);
      } else {
        this._finishStreaming();
      }
    };
    this.wsClient.on("error", disconnected);
    this.wsClient.on("close", disconnected);
  }

  _currentFrame(data) {
    return this.isStreaming && !this.httpController &&
      (!data?.request_id || data.request_id === String(this.requestSequence));
  }

  async sendMessage() {
    if (!this.inputBox || this.isStreaming) return;
    const text = this.inputBox.value.trim();
    if (!text) return;

    this.useMemory = document.getElementById("chat-use-memory")?.checked === true;
    this.lastSentMessage = text;
    this.requestSequence += 1;

    // Capture history before appending current user message
    const historyPayload = this.conversationHistory.slice(-12);

    // Append to UI and history buffer
    this.inputBox.value = "";
    this._appendMessage("user", text);
    this.conversationHistory.push({ role: "user", content: text });

    // Create container for assistant answer
    const assistantBubble = this._appendMessage("assistant", "");
    const responseEl = assistantBubble.querySelector(".msg-content");
    this.currentResponseEl = responseEl;
    this.currentBubbleEl = assistantBubble;
    this.isStreaming = true;

    if (this.btnAbort) this.btnAbort.style.display = "inline-flex";

    // Allow one HTTP fallback if the socket produces no tokens.
    this._setStreamWatchdog(text, responseEl, assistantBubble);

    // Attempt WebSocket send with conversation history
    let sent = false;
    if (this.chatReady && this.wsClient.socket?.readyState === WebSocket.OPEN) {
      try {
        sent = this.wsClient.send({
          action: "chat",
          request_id: String(this.requestSequence),
          message: text,
          use_memory: this.useMemory,
          history: historyPayload,
        });
      } catch (e) {
        sent = false;
      }
    }

    if (!sent) {
      console.log("[Chat] WebSocket not ready; executing direct HTTP POST.");
      this._clearStreamWatchdog();
      await this._fallbackHttpChat(text, responseEl, assistantBubble, historyPayload);
    }
  }

  _setStreamWatchdog(text, responseEl, bubbleEl) {
    this._clearStreamWatchdog();
    this.streamWatchdog = setTimeout(async () => {
      if (this.isStreaming && responseEl && !responseEl.textContent) {
        console.warn("[Chat] WebSocket stream watchdog timed out; executing fallback HTTP POST.");
        await this._fallbackHttpChat(text, responseEl, bubbleEl, this.conversationHistory.slice(0, -1));
      }
    }, 10000);
  }

  _clearStreamWatchdog() {
    if (this.streamWatchdog) {
      clearTimeout(this.streamWatchdog);
      this.streamWatchdog = null;
    }
  }

  async _fallbackHttpChat(text, targetEl = null, parentEl = null, historyPayload = null) {
    const el = targetEl || this.currentResponseEl;
    const parent = parentEl || (el ? el.parentElement : null);
    if (!this.isStreaming || this.httpController || el !== this.currentResponseEl) return;
    const controller = new AbortController();
    this.httpController = controller;
    if (this.chatReady) this.wsClient.send({ action: "abort" });
    const history = (historyPayload || this.conversationHistory.slice(0, -1)).slice(-12);
    try {
      const res = await fetch("/api/v1/chat", {
        method: "POST",
        signal: controller.signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, history, stream: false, use_memory: this.useMemory }),
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || errData.message || `HTTP ${res.status}`);
      }
      const data = await res.json();
      if (controller.signal.aborted || controller !== this.httpController) return;
      if (el) {
        el.textContent = data.response || "No response received.";
        this.conversationHistory.push({ role: "assistant", content: data.response || "" });
      }
      if (parent && data.usage) {
        const meta = document.createElement("div");
        meta.style.fontSize = "0.75rem";
        meta.style.color = "var(--text-muted)";
        meta.style.marginTop = "0.3rem";
        meta.style.fontFamily = "var(--font-mono)";
        meta.textContent = `${data.usage.completion_tokens || 0} tokens · ${data.timing?.total_duration_ms || 0}ms · ${data.model || "dolphin3.0"}`;
        parent.appendChild(meta);
      }
      this._showRecall(parent, data.recall);
    } catch (e) {
      if (controller.signal.aborted || controller !== this.httpController) return;
      if (el) {
        el.textContent = `Error: ${e.message}`;
      }
      this.showToast(`Chat error: ${e.message}`, "error");
    } finally {
      if (controller === this.httpController) this._finishStreaming();
    }
  }

  abortGeneration() {
    if (!this.isStreaming) return;
    if (this.currentResponseEl) this.currentResponseEl.textContent += " [Generation aborted]";
    this.httpController?.abort();
    this.wsClient.send({ action: "abort" });
    this._finishStreaming();
  }

  _finishStreaming() {
    this.httpController = null;
    this._clearStreamWatchdog();
    this.isStreaming = false;
    if (this.btnAbort) this.btnAbort.style.display = "none";
    this.currentResponseEl = null;
    this.currentBubbleEl = null;
  }

  _showRecall(parent, report) {
    if (!parent || !report || report.status === "disabled") return;
    const missing = report.status === "empty" && this.lastSentMessage.trim().endsWith("?");
    if (report.status === "empty" && !missing) return;
    const box = document.createElement("div");
    box.className = "chat-recall";
    const line = (container, tag, label) => {
      const node = document.createElement(tag);
      node.textContent = label;
      container.appendChild(node);
      return node;
    };
    if (report.items.length) {
      const details = document.createElement("details");
      line(details, "summary", `Research supplied to the model (${report.items.length})`);
      report.items.forEach((item, i) => {
        const label = item.match_type === "concept" ? " (Concept match)" : "";
        line(details, "p", `[M${i + 1}] ${item.claim}${label}`);
        for (const source of item.sources) {
          line(details, "small", `Ingested ${source.fetched_at.slice(0, 10)} · ${source.url}`);
        }
      });
      box.appendChild(details);
    }
    if (missing || report.refresh_reasons.length) {
      const reasons = report.refresh_reasons.join(", ");
      line(box, "p", missing ? "No verified research matched this question." :
        `Refresh needed (${reasons}).`).className = "refresh";
      const question = this.lastSentMessage;
      const prepare = line(box, "button", missing ? "Prepare research mission" : "Prepare refresh mission");
      prepare.type = "button";
      prepare.className = "btn btn-secondary";
      prepare.addEventListener("click", () => {
        const goal = document.getElementById("mission-goal-input");
        if (!goal) return;
        if (goal.value.trim() && goal.value !== question &&
            !window.confirm("Replace the current mission goal with this question?")) return;
        goal.value = question;
        goal.dataset.fromChat = "true";
        document.getElementById("mission-refresh").checked = !missing;
        document.getElementById("mission-online").checked = false;
        document.getElementById("nav-tab-missions").click();
        goal.focus();
      });
    }
    if (report.status === "unavailable") line(box, "p", "Research memory unavailable.");
    parent.appendChild(box);
    if (this.historyEl) this.historyEl.scrollTop = this.historyEl.scrollHeight;
  }

  _appendMessage(role, text) {
    if (!this.historyEl) return null;
    const msg = document.createElement("div");
    msg.className = `chat-msg ${role}`;
    const author = document.createElement("strong");
    author.textContent = role === "user" ? "You: " : "Nova: ";
    const content = document.createElement("span");
    content.className = "msg-content";
    content.textContent = text;
    msg.append(author, content);
    this.historyEl.appendChild(msg);
    this.historyEl.scrollTop = this.historyEl.scrollHeight;
    return msg;
  }
}
