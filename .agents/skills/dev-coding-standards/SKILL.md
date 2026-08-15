---
name: dev-coding-standards
description: Strict coding standards and best practices for the SynthNet backend and frontend development. Use this to ensure all written code complies with the project's quality bar.
---

# Dev Coding Standards

When writing production code for SynthNet, the following standards must be rigorously applied to guarantee performance, type safety, and maintainability. 

### 1. TypeScript & Strict Typing

* **Absolute Zero Any:** TypeScript must run in strict: true mode. The any type is strictly forbidden. If a type is genuinely volatile or unpredictable, type it as unknown and enforce type narrowing before consumption.
* **Type Narrowing:** Use explicit type guards or assertions (is keyword, typeof, instanceof) to securely extract shapes from unknown values.
* **Zod for External Boundaries:** Validate and type-infer all data entering the system at runtime. This includes incoming HTTP request payloads, dynamic environment variables, and unstructured JSON strings returned from LLMs: 

typescript

import { z } from 'zod';

export const LlmResponseSchema = z.object({
  id: z.string().uuid(),
  summary: z.string().min(10),
  confidence: z.number().min(0).max(1),
});

export type LlmResponse = z.infer<typeof LlmResponseSchema>;

Use code with caution.

### 2. Fastify API Architecture

* **Centralized Error Responses:** Never throw unmapped, raw internal server errors to the client to avoid leaking infrastructure context. Leverage Fastify's global error handler. Ensure every API error conforms to a unified schema structure: 

json

{
  "success": false,
  "error": "Short readable error message describing the failure state.",
  "code": "ERROR_CODE_STRING",
  "statusCode": 400
}

Use code with caution.
* **Asynchronous Control Flow:** Avoid nested Promise .then()/.catch() chains completely. Always use synchronous-looking async/await syntax paired with clear try/catch control blocks.
* **Pino Logging Standards:** Utilize Fastify’s default pino logger instance. Log metadata along with simple text events: 

  * logger.info(): General request paths, successful handshakes, and lifecycle events. Do not log PII (Personally Identifiable Information).
  * logger.error(): Full stack traces, failed DB transactions, and system disruptions.

### 3. Database Operations with Drizzle ORM

* **Type-Safe Query Construction:** All database queries must be typed and executed through the Drizzle ORM programmatic schema query builder. Raw SQL fragments (sql template tags) are prohibited unless performing highly complex optimizations that cannot be mapped natively.
* **Atomic Transactions:** Wrap multi-step operations (e.g., initializing a new AI Agent alongside its first historical memory chunk) inside a Drizzle isolation transaction. If one query breaks, the entire sequence must fail safely and roll back: 

typescript

await db.transaction(async (tx) => {
  const [newAgent] = await tx.insert(agents).values(agentData).returning();
  await tx.insert(memories).values({ agentId: newAgent.id, ...memoryData });
});

Use code with caution.

### 4. Code Architecture & SOLID Design

* **Single Responsibility (SRP):** Functions must execute exactly one logical task. If a route handler grows beyond 30 lines of code, immediately abstract the core business rules into an isolated, testable Service class or helper file.
* **Don't Repeat Yourself (DRY):** Isolate common, reoccurring operational tasks—such as exponential backoff LLM retry wrappers, streaming stream decoders, and crypto hash utilities—into standard reusable project modules.
* **Dependency Inversion:** Pass dependencies (like database clients or mock services) into functions or classes rather than importing global instances directly, allowing for easier unit testing.