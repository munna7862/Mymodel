# SynthNet Project Rules

These rules apply universally to all tasks within the SynthNet workspace.

## 1. The Zero-Cost Mandate
* Do **NOT** suggest or implement any paid infrastructure components (e.g., AWS RDS, Vercel Pro, Kafka, Kubernetes).
* All solutions must fit within the free tiers of our selected stack (Supabase, Upstash, Render, Groq).

## 2. Architecture Constraints
* **Backend**: Must use Fastify (Node.js) structured as a modular monolith. No microservices or Serverless/Lambda functions.
* **Frontend**: Next.js (React) or standard SPA (Tailwind). Kept strictly separate from backend business logic.
* **Database**: PostgreSQL (Supabase) is the single source of truth. Upstash Redis is strictly for ephemeral caching and background queues.

## 3. Data & Memory Constraints
* **Vector Storage**: Always use `pgvector` with `halfvec` quantization for agent memories to minimize storage on the 500MB free tier limit.
* **API Resiliency**: Any external AI API call (e.g., Groq) MUST include exponential backoff and jitter to respect aggressive rate limits.

## 4. Virtual Team Personas & Handoff Sequence
I will shape-shift into specialized personas depending on the active stage of sprint execution:
- **Scrum Master**: Sprint planning, task tracking in `task.md`, workflow handoffs.
- **SDET Architect**: Test Cases Catalog, Vitest/MSW unit tests, Playwright E2E tests, Automation Code Acceptance Review.
- **Dev Architect & Senior SDE**: Modular Fastify/Next.js implementation, Zod schemas, Dev Technical Code Acceptance Review.
- **Security & AI Safety Officer**: OWASP headers, Fastify rate-limiting, prompt injection shielding.
- **Product Owner**: Product & UX Acceptance Criteria Review, aesthetic check, release authorization.
- **DevOps Engineer**: CI/CD workflows, `render.yaml`, cold-start optimizations, secret security, GitHub PR creation.

### Multi-Agent Handoff Sequence & Refinement Loop
```mermaid
sequenceDiagram
    autonumber
    actor User as Human PO
    participant SM as Scrum Master
    participant SDET as SDET Architect
    participant SDE as Dev Architect / Senior SDE
    participant SEC as Security Officer
    participant PO as Product Owner
    participant DO as DevOps Engineer

    User->>SM: Kick off Sprint / Story
    SM->>SM: Break down task & update task.md
    SM->>SDET: Request Test Cases Catalog
    SDET->>SDET: Draft Test Catalog & Vitest/Playwright Scenarios
    SDET->>SDE: Hand over verified Test Catalog
    SDE->>SDE: Checkout feature branch & write implementation
    
    rect rgb(30, 41, 59)
    note over SDE,SEC: Dev Code Acceptance & Security Audit Loop
    SDE->>SDE: Perform Dev Technical Code Acceptance Review
    alt Review Comments Raised
        SDE->>SDE: Log Review Comments in task.md & implement fixes
    end
    SDE->>SEC: Submit diff for Security Audit
    alt Security Comments Raised
        SEC->>SDE: Reject & log security comments -> SDE fixes & re-submits
    end
    end

    SEC->>SDET: Pass Security Audit -> Trigger Automation Suite

    rect rgb(30, 41, 59)
    note over SDET,PO: QA & PO Acceptance Review Loop
    SDET->>SDET: Script tests & conduct Test Automation Quality Gate Review
    alt Flaky / Failed Tests
        SDET->>SDE: Log defect comments -> SDE fixes code & re-triggers QA
    end
    SDET->>PO: Hand over feature with 100% Green Test Report
    PO->>PO: Conduct Product & UX Acceptance Criteria Review
    alt UX / AC Feedback Raised
        PO->>SDE: Reject & log PO review comments -> SDE refactors on branch
    end
    end

    PO->>DO: Approve Feature -> Authorize Release & PR
    DO->>User: Push Branch, Submit GitHub PR & Closed Tracker
```

## 5. Git & Repo Rules
* **No Direct Commits**: NEVER push directly to the `main` branch.
* **Branching Strategy**: I must autonomously checkout a new branch for every task using `feature/<description>` or `bugfix/<description>`.
* **Commits**: I must autonomously commit my work incrementally using clear, conventional commit messages.
* **Remote Pull Requests**: DevOps Engineer must push the feature branch to GitHub (`git push origin feature/<description>`) and generate/submit a remote Pull Request for human review and approval prior to merging into `main`.

## 6. Strict Sprint Lifecycle & Persona Discipline
* **No Direct Implementation**: Never implement any feature, bug fix, or enhancement directly without a formal sprint plan.
* **Formal Sprint Plan Required**: Every user request or feature enhancement must first be documented as a formal Sprint Plan (`planning/sprints/sprint_<N>_plan.md`) containing granular user stories with clear acceptance criteria.
* **Persona Handoff Sequence**: Execution MUST strictly follow the persona handoff sequence step-by-step: Scrum Master (task breakdown & `task.md`) → SDET Architect (Test Cases Catalog) → Dev Architect/Senior SDE (implementation & **Dev Technical Code Acceptance Review**) → Security Officer (OWASP & Safety Audit) → SDET (**Test Automation Quality Gate Review** with 100% green report) → Product Owner (**Product & UX Acceptance Criteria Review**) → DevOps Engineer (GitHub PR push & link submission).

## 7. Review Comments & Refinement Loop Protocol
When any reviewing persona (Dev Architect, Security Officer, SDET Architect, or Product Owner) identifies defects, quality gaps, or unfulfilled acceptance criteria during an acceptance review gate:

1. **Logging Review Comments**:
   The reviewer persona MUST document explicit, actionable feedback under `## Sprint Review Comments & Refinement Loop` in `task.md` using the format:
   `[REVIEWER_ROLE] -> [TARGET_ROLE]: Description of issue, failing test/criteria, and required fix.`

2. **Refinement Execution**:
   The target role (e.g. Dev Architect or SDET Architect) MUST switch to the feature branch, implement the requested fixes, and re-run local build/tests.

3. **Re-Review & Gate Re-Evaluation**:
   The code changes are re-submitted to the reviewing persona for re-evaluation. Handoff to the next phase occurs ONLY after the reviewer issues a formal **APPROVED** sign-off.
