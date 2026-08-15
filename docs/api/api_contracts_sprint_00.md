# API Contracts: Sprint 00 (Local Inference & Telemetry)

## 1. Overview
This document specifies the internal interface contracts and data models for local model discovery, health checking, and inference streaming with Ollama on `http://127.0.0.1:11434`.

---

## 2. Endpoints & Payloads

### A. Health & Version Discovery
- **Endpoint:** `GET /api/version`
- **Headers:** `User-Agent: Mymodel-Verifier/1.0`
- **Response Contract (200 OK):**
```json
{
  "version": "0.32.13"
}
```

---

### B. Local Model Tags & Metadata
- **Endpoint:** `GET /api/tags`
- **Response Contract (200 OK):**
```json
{
  "models": [
    {
      "name": "nchapman/dolphin3.0-qwen2.5:3b",
      "model": "nchapman/dolphin3.0-qwen2.5:3b",
      "modified_at": "2026-08-15T04:20:00Z",
      "size": 1928374112,
      "digest": "sha256:0cb1908c5f44...",
      "details": {
        "parent_model": "",
        "format": "gguf",
        "family": "qwen2",
        "families": ["qwen2"],
        "parameter_size": "3.09B",
        "quantization_level": "Q4_K_M"
      }
    }
  ]
}
```

---

### C. Streaming Inference Generation
- **Endpoint:** `POST /api/generate`
- **Request Contract:**
```json
{
  "model": "nchapman/dolphin3.0-qwen2.5:3b",
  "prompt": "Explain concurrent vs parallel execution.",
  "stream": true,
  "options": {
    "num_ctx": 2048,
    "num_predict": 350,
    "temperature": 0.7
  }
}
```

- **Streaming Chunk Contract:**
```json
{
  "model": "nchapman/dolphin3.0-qwen2.5:3b",
  "created_at": "2026-08-15T04:20:01.123Z",
  "response": "Concurrent",
  "done": false
}
```

- **Final Chunk Contract (`done: true`):**
```json
{
  "model": "nchapman/dolphin3.0-qwen2.5:3b",
  "created_at": "2026-08-15T04:20:05.456Z",
  "response": "",
  "done": true,
  "total_duration": 4333000000,
  "load_duration": 12000000,
  "prompt_eval_count": 48,
  "prompt_eval_duration": 180000000,
  "eval_count": 185,
  "eval_duration": 4141000000
}
```
