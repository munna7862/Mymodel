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
      if (this.currentResponseEl && data.delta) {
        this.currentResponseEl.textContent += data.delta;
        if (this.historyEl) this.historyEl.scrollTop = this.historyEl.scrollHeight;
      }
    });

    this.wsClient.on("done", (data) => {
      this._finishStreaming();
      if (data.metadata) {
        const meta = document.createElement("div");
        meta.style.fontSize = "0.75rem";
        meta.style.color = "var(--text-muted)";
        meta.style.marginTop = "0.3rem";
        meta.style.fontFamily = "var(--font-mono)";
        meta.textContent = `${data.metadata.total_tokens || 0} tokens · ${data.metadata.elapsed_ms || 0}ms · ${data.metadata.model || "dolphin3.0"}`;
        if (this.currentResponseEl && this.currentResponseEl.parentElement) {
          this.currentResponseEl.parentElement.appendChild(meta);
        }
      }
    });

    this.wsClient.on("aborted", () => {
      this._finishStreaming();
      if (this.currentResponseEl) {
        this.currentResponseEl.textContent += " [Generation Aborted]";
      }
    });

    this.wsClient.on("error", (err) => {
      this._finishStreaming();
      this.showToast(err.message || "Chat stream error.", "error");
    });
  }

  sendMessage() {
    if (!this.inputBox) return;
    const text = this.inputBox.value.trim();
    if (!text || this.isStreaming) return;

    this.inputBox.value = "";
    this._appendMessage("user", text);

    // Create container for assistant answer
    const assistantBubble = this._appendMessage("assistant", "");
    this.currentResponseEl = assistantBubble.querySelector(".msg-content");
    this.isStreaming = true;

    if (this.btnAbort) this.btnAbort.style.display = "inline-flex";

    const sent = this.wsClient.send({
      action: "chat",
      message: text,
    });

    if (!sent) {
      // Fallback to HTTP POST /api/v1/chat
      this._fallbackHttpChat(text);
    }
  }

  async _fallbackHttpChat(text) {
    try {
      const res = await fetch("/api/v1/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, stream: false }),
      });
      if (!res.ok) throw new Error("HTTP chat failed");
      const data = await res.json();
      if (this.currentResponseEl) {
        this.currentResponseEl.textContent = data.response;
      }
    } catch (e) {
      if (this.currentResponseEl) {
        this.currentResponseEl.textContent = `Error: ${e.message}`;
      }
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
