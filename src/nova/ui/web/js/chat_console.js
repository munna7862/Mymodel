/**
 * Project NOVA 2.0 - Interactive Agent Chat Console
 * Handles token-by-token WebSocket chat streaming with latency timing and cancellation.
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
    this.isStreaming = false;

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
        if (this.historyEl) {
          this.historyEl.innerHTML = `
            <div class="chat-msg assistant">
              <strong>Nova:</strong> Conversation history cleared. Ready for your next query.
            </div>
          `;
        }
      });
    }

    // Handle WebSocket token events
    this.wsClient.on("token", (data) => {
      if (this.currentResponseEl && data.delta !== undefined && data.delta !== null) {
        this.currentResponseEl.textContent += data.delta;
        if (this.historyEl) this.historyEl.scrollTop = this.historyEl.scrollHeight;
      }
    });

    this.wsClient.on("done", (data) => {
      const responseEl = this.currentResponseEl;
      if (data.metadata && responseEl && responseEl.parentElement) {
        const meta = document.createElement("div");
        meta.style.fontSize = "0.75rem";
        meta.style.color = "var(--text-muted)";
        meta.style.marginTop = "0.3rem";
        meta.style.fontFamily = "var(--font-mono)";
        meta.textContent = `${data.metadata.total_tokens || 0} tokens · ${data.metadata.elapsed_ms || 0}ms · ${data.metadata.model || "dolphin3.0"}`;
        responseEl.parentElement.appendChild(meta);
      }
      this._finishStreaming();
    });

    this.wsClient.on("aborted", () => {
      if (this.currentResponseEl) {
        this.currentResponseEl.textContent += " [Generation Aborted]";
      }
      this._finishStreaming();
    });

    this.wsClient.on("error", (err) => {
      this.showToast(err.message || "Chat stream error.", "error");
      this._finishStreaming();
    });
  }

  async sendMessage() {
    if (!this.inputBox) return;
    const text = this.inputBox.value.trim();
    if (!text || this.isStreaming) return;

    this.inputBox.value = "";
    this._appendMessage("user", text);

    // Create container for assistant answer
    const assistantBubble = this._appendMessage("assistant", "");
    const responseEl = assistantBubble.querySelector(".msg-content");
    this.currentResponseEl = responseEl;
    this.isStreaming = true;

    if (this.btnAbort) this.btnAbort.style.display = "inline-flex";

    // Attempt WebSocket send if ready
    let sent = false;
    if (this.wsClient.socket && this.wsClient.socket.readyState === WebSocket.OPEN) {
      sent = this.wsClient.send({
        action: "chat",
        message: text,
      });
    }

    if (!sent) {
      // Direct REST fallback
      await this._fallbackHttpChat(text, responseEl, assistantBubble);
    }
  }

  async _fallbackHttpChat(text, targetEl = null, parentEl = null) {
    const el = targetEl || this.currentResponseEl;
    const parent = parentEl || (el ? el.parentElement : null);
    try {
      const res = await fetch("/api/v1/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, stream: false }),
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || errData.message || `HTTP ${res.status}`);
      }
      const data = await res.json();
      if (el) {
        el.textContent = data.response || "No response received.";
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
    } catch (e) {
      if (el) {
        el.textContent = `Error: ${e.message}`;
      }
      this.showToast(`Chat error: ${e.message}`, "error");
    } finally {
      this._finishStreaming();
    }
  }

  abortGeneration() {
    if (!this.isStreaming) return;
    this.wsClient.send({ action: "abort" });
    this._finishStreaming();
  }

  _finishStreaming() {
    this.isStreaming = false;
    if (this.btnAbort) this.btnAbort.style.display = "none";
    this.currentResponseEl = null;
  }

  _appendMessage(role, text) {
    if (!this.historyEl) return null;
    const msg = document.createElement("div");
    msg.className = `chat-msg ${role}`;
    msg.innerHTML = `<strong>${role === "user" ? "You" : "Nova"}:</strong> <span class="msg-content">${text}</span>`;
    this.historyEl.appendChild(msg);
    this.historyEl.scrollTop = this.historyEl.scrollHeight;
    return msg;
  }
}
