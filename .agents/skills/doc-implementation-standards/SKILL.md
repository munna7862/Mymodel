---
name: doc-implementation-standards
description: Enforces documentation standards for all completed features. Use this skill when wrapping up a story or sprint to generate the required documentation.
---

# Documentation Implementation Standards

Every completed feature must be thoroughly documented in the repository **`docs/`** directory before a pull request can be merged or a sprint story closed.

### 1. Mandatory Repository Artifacts
When a feature is marked as complete, the following four artifacts MUST be updated or generated within the repository's `docs/` directory:

#### A. API Contracts (`docs/api/sprint_X_api_contracts.md`)
Every new or modified Fastify route MUST be committed to `docs/api/`. The API contract must explicitly outline:
* **Endpoint Details:** HTTP Method, absolute path, and authentication/authorization scopes required.
* **Request Specifications:** Complete Zod validation schemas for headers, query parameters, and body payloads.
* **Response Mapping:** Exact JSON response structures for both success (2xx) and failure (4xx/5xx) states with explicit HTTP status codes.
* **Example Payloads:** Raw, copy-pasteable JSON examples for both requests and responses.

#### B. Environment Configuration (`.env.example`)
* **Zero Missing Variables:** Any newly introduced environment variables (`.env`) must be immediately appended to `.env.example` with fallback defaults or clear instructions.
* **Inline Explanations:** Include a descriptive comment above the variable explaining its purpose, data type, and where to obtain the credential.

#### C. Database & Schema Updates (`docs/db/`)
All changes managed by Drizzle ORM must be visually and textually recorded:
* **Structural Delta:** List new tables, modified columns, foreign key constraints, and cascading rules.
* **Vector Indices:** If adding specific vector search capabilities (e.g., pgvector fields for agent embeddings), explicitly state the distance metric used and dimensions.

#### D. Walkthrough & Release Engineering (`walkthrough.md`)
A user-facing document created in the root of the feature branch summarizing the changes, testing proof, and manual verification instructions.

### 2. Technical Best Practices
* **Syntactic Perfection:** Keep markdown perfectly clean. Always use exact language tags for code blocks (`typescript`, `json`, `bash`) to enforce precise syntax highlighting.
* **Architectural Visualization:** Embed native **Mermaid.js** diagrams to visually map out state mutations or asynchronous event flows.