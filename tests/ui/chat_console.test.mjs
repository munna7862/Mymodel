import assert from "node:assert/strict";
import test from "node:test";
import { AgentChatConsole } from "../../src/nova/ui/web/js/chat_console.js";

test("only stream after the current socket confirms delivery", async (t) => {
  const previous = { document: globalThis.document, WebSocket: globalThis.WebSocket };
  t.after(() => Object.assign(globalThis, previous));
  globalThis.document = { getElementById: () => null };
  globalThis.WebSocket = { OPEN: 1 };
  const chat = Object.create(AgentChatConsole.prototype);
  const events = {};
  const routes = [];
  Object.assign(chat, {
    inputBox: { addEventListener() {} },
    requestSequence: 0, conversationHistory: [],
    wsClient: {
      socket: { readyState: WebSocket.OPEN },
      on(event, handler) { (events[event] ??= []).push(handler); },
      send(frame) { routes.push(frame.action); return true; },
    },
    _appendMessage: () => ({ querySelector: () => ({ textContent: "" }) }),
    _fallbackHttpChat() { routes.push("http"); this._finishStreaming(); },
  });
  chat._bindEvents();
  const emit = (event) => events[event]?.forEach((handler) => handler({}));
  async function ask() {
    chat.inputBox.value = "Saturn rings";
    await chat.sendMessage();
    chat._finishStreaming();
  }
  await ask();
  emit("connected");
  await ask();
  emit("close");
  await ask();
  emit("pong");
  await ask();
  assert.deepEqual(routes, ["http", "chat", "http", "chat"]);
});
