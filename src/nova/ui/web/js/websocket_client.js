/**
 * Project NOVA 2.0 - Resilient WebSocket Client
 * Manages bi-directional WebSocket streaming with auto-reconnect, exponential backoff, and heartbeat.
 */

export class NovaWebSocketClient {
  constructor(endpoint = "/ws/live", options = {}) {
    this.endpoint = endpoint;
    this.options = Object.assign({
      reconnectInterval: 1500,
      maxReconnectInterval: 10000,
      reconnectDecay: 1.5,
      pingInterval: 10000,
    }, options);

    this.socket = null;
    this.reconnectAttempts = 0;
    this.reconnectTimer = null;
    this.pingTimer = null;
    this.listeners = new Map();
    this.isExplicitlyClosed = false;
    this.lastPingSent = 0;
    this.latencyMs = 0;
  }

  connect() {
    this.isExplicitlyClosed = false;
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const host = window.location.host;
    const url = `${protocol}//${host}${this.endpoint}`;

    try {
      this.socket = new WebSocket(url);
      this.socket.onopen = this._onOpen.bind(this);
      this.socket.onmessage = this._onMessage.bind(this);
      this.socket.onclose = this._onClose.bind(this);
      this.socket.onerror = this._onError.bind(this);
    } catch (err) {
      console.error("[WebSocket] Connection error:", err);
      this._scheduleReconnect();
    }
  }

  _onOpen(event) {
    console.log(`[WebSocket] Connected to ${this.endpoint}`);
    this.reconnectAttempts = 0;
    this._startPing();
    this.emit("open", event);
  }

  _onMessage(event) {
    try {
      const data = JSON.parse(event.data);
      if (data.type === "pong") {
        if (this.lastPingSent > 0) {
          this.latencyMs = Math.max(1, Math.round(performance.now() - this.lastPingSent));
          this.emit("latency", this.latencyMs);
        }
      }
      this.emit("message", data);
      if (data.type) {
        this.emit(data.type, data);
      }
    } catch (e) {
      console.warn("[WebSocket] Failed to parse message:", event.data);
    }
  }

  _onClose(event) {
    this._stopPing();
    this.emit("close", event);
    if (!this.isExplicitlyClosed) {
      this._scheduleReconnect();
    }
  }

  _onError(error) {
    console.error("[WebSocket] Error occurred:", error);
    this.emit("error", error);
  }

  _scheduleReconnect() {
    if (this.reconnectTimer) return;
    const timeout = Math.min(
      this.options.reconnectInterval * Math.pow(this.options.reconnectDecay, this.reconnectAttempts),
      this.options.maxReconnectInterval
    );
    this.reconnectAttempts++;
    console.log(`[WebSocket] Reconnecting in ${Math.round(timeout)}ms (Attempt ${this.reconnectAttempts})...`);
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.connect();
    }, timeout);
  }

  _startPing() {
    this._stopPing();
    if (this.socket && this.socket.readyState === WebSocket.OPEN) {
      this.lastPingSent = performance.now();
      this.send({ action: "ping" });
    }
    this.pingTimer = setInterval(() => {
      if (this.socket && this.socket.readyState === WebSocket.OPEN) {
        this.lastPingSent = performance.now();
        this.send({ action: "ping" });
      }
    }, this.options.pingInterval);
  }

  _stopPing() {
    if (this.pingTimer) {
      clearInterval(this.pingTimer);
      this.pingTimer = null;
    }
  }

  send(data) {
    if (this.socket && this.socket.readyState === WebSocket.OPEN) {
      this.socket.send(typeof data === "string" ? data : JSON.stringify(data));
      return true;
    }
    return false;
  }

  close() {
    this.isExplicitlyClosed = true;
    this._stopPing();
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.socket) {
      this.socket.close();
      this.socket = null;
    }
  }

  on(event, callback) {
    if (!this.listeners.has(event)) {
      this.listeners.set(event, new Set());
    }
    this.listeners.get(event).add(callback);
    return () => this.off(event, callback);
  }

  off(event, callback) {
    if (this.listeners.has(event)) {
      this.listeners.get(event).delete(callback);
    }
  }

  emit(event, data) {
    if (this.listeners.has(event)) {
      for (const cb of this.listeners.get(event)) {
        try {
          cb(data);
        } catch (e) {
          console.error(`[WebSocket] Listener error on '${event}':`, e);
        }
      }
    }
  }
}
