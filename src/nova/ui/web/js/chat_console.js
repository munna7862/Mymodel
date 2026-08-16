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

    // Handle WebSocket token events
    this.wsClient.on("token", (data) => {
      this._clearStreamWatchdog();
      if (this.currentResponseEl && data.delta !== undefined && data.delta !== null) {
        this.currentResponseEl.textContent += data.delta;
        if (this.historyEl) this.historyEl.scrollTop = this.historyEl.scrollHeight;
      }
    });

    this.wsClient.on("done", (data) => {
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
        }
      }
      this._finishStreaming();
    });

    this.wsClient.on("aborted", () => {
      this._clearStreamWatchdog();
      if (this.currentResponseEl) {
        this.currentResponseEl.textContent += " [Generation Aborted]";
        const fullText = this.currentResponseEl.textContent || "";
        this.conversationHistory.push({ role: "assistant", content: fullText });
      }
      this._finishStreaming();
    });

    this.wsClient.on("error", async (err) => {
      this._clearStreamWatchdog();
      const targetEl = this.currentResponseEl;
      const targetBubble = this.currentBubbleEl;
      const lastText = this.lastSentMessage;

      if (this.isStreaming && targetEl && !targetEl.textContent && lastText) {
        console.warn("[Chat] WebSocket error; triggering HTTP POST fallback...");
        await this._fallbackHttpChat(lastText, targetEl, targetBubble);
      } else {
        this._finishStreaming();
      }
    });
  }

  async sendMessage() {
    if (!this.inputBox) return;
    const text = this.inputBox.value.trim();
    if (!text) return;

    // Reset stream state if previous was stuck
    this.isStreaming = false;
    this.lastSentMessage = text;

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

    // Set watchdog timer for 12 seconds
    this._setStreamWatchdog(text, responseEl, assistantBubble);

    // Attempt WebSocket send with conversation history
    let sent = false;
    if (this.wsClient.socket && this.wsClient.socket.readyState === WebSocket.OPEN) {
      try {
        sent = this.wsClient.send({
          action: "chat",
          message: text,
          history: historyPayload,
        });
      } catch (e) {
        sent = false;
      }
    }

    if (!sent) {
      console.log("[Chat] WebSocket not open; executing direct HTTP POST.");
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
    const history = historyPayload || this.conversationHistory.slice(0, -1);
    try {
      const res = await fetch("/api/v1/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text, history: history, stream: false }),
      });
      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || errData.message || `HTTP ${res.status}`);
      }
      const data = await res.json();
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
    this._clearStreamWatchdog();
    this.wsClient.send({ action: "abort" });
    this._finishStreaming();
  }

  _finishStreaming() {
    this._clearStreamWatchdog();
    this.isStreaming = false;
    if (this.btnAbort) this.btnAbort.style.display = "none";
    this.currentResponseEl = null;
    this.currentBubbleEl = null;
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
