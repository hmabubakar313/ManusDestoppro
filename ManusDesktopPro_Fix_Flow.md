# ManusDesktopPro — Gap Fix Flow

**Purpose:** Step-by-step implementation roadmap to transform the current `update_6` codebase into the target Manus-style 5-layer architecture (Router / Chat / Planner / Executor / Critic) with strict JSON+Pydantic contracts, multi-loop execution, and structured memory.

**Ground rules (non-negotiable):**
- ❌ Do **not** remove existing functionality.
- ✅ Only improve, reorganize, complete.
- ✅ Reuse existing code as much as possible.
- ✅ 100% local-first (no cloud).
- ✅ All inter-layer communication **must** be validated Pydantic + JSON.
- ✅ Strict role separation — no layer invades another.

---

## 0. Pre-Flight (Before Writing Any Code)

**Goal:** Lock in decisions and make sure the environment is ready so implementation is friction-free.

### Step 0.1 — Answer architectural open questions
Decide up front so mid-implementation rework is avoided:
1. **Critic unification:** Keep `core/correction_engine.py` and `core/reflection.py` as internal helpers called by a new unified `CriticAgent`? *(Recommended: yes — zero functionality loss.)*
2. **Model fallback:** If target Ollama models aren't pulled, fall back to current models gracefully? *(Recommended: yes — system must always boot.)*
3. **Phase 1 LangGraph flow (`core/langgraph_flow.py`):** Leave as-is (dead but intact), delete, or retrofit? *(Recommended: leave as-is — lowest risk.)*
4. **Session scope:** Ship Phase A alone first, or A–D together? *(Recommended: A alone — reviewable PR.)*
5. **Test strategy:** Write schema tests alongside each layer, or after architecture lands? *(Recommended: alongside — contracts are the whole point.)*

### Step 0.2 — Environment check
```bash
# Verify Ollama is running
ollama list

# Target model pulls (if decision is to swap)
ollama pull qwen2.5:3b-instruct
ollama pull dolphin-mistral:7b
ollama pull deepseek-r1:7b
ollama pull qwen2.5-coder:7b

# Verify Python env
python3 -c "import pydantic, langgraph, chainlit, ollama; print('OK')"
```

### Step 0.3 — Branch + baseline
```bash
git checkout -b feat/manus-5-layer
python test_full_manus_desktop.py --suite integration  # capture current pass rate
```
Keep the baseline test output. Every phase must leave it ≥ baseline.

---

## PHASE A — Contracts & Layer Separation (Foundation)

**Why first:** Every other phase depends on strict contracts. If contracts are cosmetic, multi-loop and memory routing cannot be trusted.

**Exit criteria:**
- Pydantic models exist for all 5 layer I/Os.
- `.model_validate()` runs at every layer boundary.
- Router layer exists and is wired into the Chainlit entry point.
- Unified `CriticAgent` exposes a single contract (internals still delegate to `correction_engine` + `reflection` + `refiner_agent`).

### Step A.1 — Create the schema module
**File:** `core/orchestration/schemas.py` *(new)*

Define strict Pydantic v2 `BaseModel` classes with `model_config = ConfigDict(extra="forbid")`:

| Schema | Fields |
|---|---|
| `IntentOutput` | `objective: str`, `task_type: str`, `requirements: list[str]`, `constraints: list[str]`, `context: str`, `confidence: float`, `requires_clarification: bool` |
| `RouterDecision` | `route: Literal["planner","executor","clarify"]`, `reason: str`, `confidence: float` |
| `PlanStep` | `id: str`, `task: str`, `agent: str`, `depends_on: list[str]`, `tool_name: str \| None`, `input_data: dict` |
| `PlannerOutput` | `steps: list[PlanStep]`, `execution_type: Literal["code","tool","hybrid"]`, `dependencies: list[str]`, `tools: list[str]`, `complexity: Literal["low","medium","high"]` |
| `ExecutorOutput` | `code: str \| None`, `logs: str`, `artifacts: list[dict]`, `status: Literal["success","failure"]`, `output: Any` |
| `CriticIssue` | `description: str`, `severity: Literal["low","med","high","critical"]`, `fix_hint: str \| None` |
| `CriticOutput` | `issues: list[CriticIssue]`, `fixes: list[str]`, `validated: bool`, `score: float`, `decision: Literal["continue","retry","replan","stop"]` |

**Description:** These are the *only* formats allowed between layers. Every LLM response must be validated into one of these. Any extra fields raise an error — forcing the LLM to behave.

### Step A.2 — Create a validation helper
**File:** `core/orchestration/validation.py` *(new)*

Add one utility used by every layer:
```python
def validate_llm_json(raw: str, schema: type[BaseModel], retries: int = 2, llm=None, repair_prompt=None) -> BaseModel:
    """Parse + validate LLM output. On failure, re-prompt the LLM up to `retries` times with the pydantic error message."""
```
**Description:** Central place for JSON extraction (regex strip of code fences), `model_validate()`, and retry-on-failure. No layer is allowed to call `json.loads()` directly anymore.

### Step A.3 — Retrofit existing agents to emit validated output
Apply to each in turn, **not** in parallel:

1. [core/orchestration/intent_agent.py](core/orchestration/intent_agent.py) — return `IntentOutput`, not a dict.
2. [core/orchestration/planner_agent.py](core/orchestration/planner_agent.py) — return `PlannerOutput`.
3. [core/orchestration/tool_router_agent.py](core/orchestration/tool_router_agent.py) — keep as-is (it's an intra-plan utility, not a layer).
4. [core/orchestration/dag_executor.py](core/orchestration/dag_executor.py) — wrap each node result in `ExecutorOutput`.
5. [core/orchestration/refiner_agent.py](core/orchestration/refiner_agent.py) — becomes internal helper of `CriticAgent`.

**Description:** Each agent's public method signature changes from `-> dict` to `-> IntentOutput` etc. Downstream consumers that used dict keys must switch to attribute access (`intent.objective`). This is mechanical but touches `ui/app.py`.

### Step A.4 — Build the Router layer (currently missing)
**File:** `core/orchestration/router_agent.py` *(new)*

```
class RouterAgent:
    def __init__(self, llm_client, model="qwen2.5:3b-instruct"): ...
    async def decide(self, intent: IntentOutput, context: dict) -> RouterDecision: ...
```

**Description:** Classifies the task on three axes: complexity, ambiguity, tool-requirement. Returns `RouterDecision`:
- `planner` — multi-step work, requires decomposition.
- `executor` — single-shot, no planning required (e.g. "run `ls /tmp`").
- `clarify` — missing info; bounce back to Chat.

Inserted in `ui/app.py` between Chat (Intent) and Planner.

### Step A.5 — Build the unified CriticAgent
**File:** `core/orchestration/critic_agent.py` *(new)*

```
class CriticAgent:
    def __init__(self, llm_client, correction_engine, reflection_system, refiner): ...
    async def review_plan(self, plan: PlannerOutput, intent: IntentOutput) -> CriticOutput: ...
    async def review_execution(self, exec_out: ExecutorOutput, plan: PlannerOutput) -> CriticOutput: ...
```

**Description:** One contract surface, two methods. Internally delegates to the existing helpers:
- `review_plan` calls a lightweight LLM prompt for plan soundness.
- `review_execution` reuses `correction_engine._invoke_critic()` for root-cause analysis and `reflection.reflect()` for decision-making, merging results into a single `CriticOutput`.

Nothing is deleted — just wrapped.

### Step A.6 — Wire the new pipeline in `ui/app.py`
Edit [ui/app.py](ui/app.py) `run_agent_task()`:

```
IntentAgent → RouterAgent → (if planner) PlannerAgent → DAGExecutor → CriticAgent → refine → user
                        ↘ (if executor) DAGExecutor → CriticAgent → refine → user
                        ↘ (if clarify) ask user, return
```

**Description:** Every arrow above carries a validated Pydantic object, never a raw dict. If validation fails three times in a row, surface a clean error to the user.

### Step A.7 — Tests for Phase A
**File:** `tests/test_phase_a_contracts.py` *(new)*

- Round-trip tests: feed malformed JSON into `validate_llm_json`, assert retry fires.
- Boundary tests: mock LLM returning extra fields → assert `ValidationError`.
- Router tests: three scenarios (simple/complex/ambiguous) → assert correct route.

---

## PHASE B — Multi-Loop

**Why now:** Contracts exist; loops can now pass typed objects safely.

**Exit criteria:**
- Executor ↔ Critic loop repeats until `CriticOutput.validated == True` or iteration cap.
- Planner ↔ Critic loop repeats until plan passes critic review.
- Stagnation detection terminates early when no progress is being made.

### Step B.1 — Executor ↔ Critic loop
Edit `ui/app.py` `run_agent_task()`:

```
for i in range(MAX_EXEC_ITERS):
    exec_out = await dag_executor.run(plan)
    critic_out = await critic.review_execution(exec_out, plan)
    if critic_out.validated:
        break
    if stagnation_detector.is_stuck(exec_out, critic_out):
        break
    plan = planner.apply_fixes(plan, critic_out.fixes)  # light replan
```

**Description:** The critic's `fixes` feed back into planner input for the next round. The loop is bounded and stagnation-aware.

### Step B.2 — Planner ↔ Critic loop
Before executing, let the critic review the plan itself:

```
for i in range(MAX_PLAN_ITERS):
    plan = await planner.create_plan(intent)
    critic_out = await critic.review_plan(plan, intent)
    if critic_out.validated:
        break
    planner.ingest_feedback(critic_out)
```

**Description:** Catches obvious bad plans (missing steps, wrong tools) before expensive execution begins.

### Step B.3 — Stagnation detector
**File:** `core/orchestration/stagnation.py` *(new)*

```
class StagnationDetector:
    def is_stuck(self, exec_out, critic_out) -> bool:
        # (1) same output hash as previous iteration
        # (2) score delta < EPSILON for 2 iterations
        # (3) same error signature twice
```

**Description:** Replaces the naive `max_iterations=20` cap with a content-aware brake. Cap remains as hard backstop.

### Step B.4 — Tests for Phase B
- Loop termination on validated=True.
- Loop termination on stagnation.
- Loop termination on max-iter cap.
- Plan-level loop rejects an intentionally bad plan.

---

## PHASE C — Structured Memory

**Why now:** Multi-loop generates rich trajectory data — memory must capture and replay it.

**Exit criteria:**
- Three explicit memory types with distinct retrieval APIs.
- Tool memory is **queried**, not just written.
- Planner and Critic consume memory context in their prompts.

### Step C.1 — Split the memory layer
Edit [memory/memory_layer.py](memory/memory_layer.py):

Add three tables (keep existing `memories` table for backward compat):
- `episodic` — full task trajectories (goal, steps, outcome, duration).
- `semantic` — reusable solutions and patterns (problem signature → solution snippet).
- `tool_usage` — per-tool stats (tool_name, input_pattern, success_rate, avg_latency).

Each with its own retrieval method:
```
async def recall_episodic(query, k=5) -> list[EpisodicRecord]
async def recall_semantic(query, k=5) -> list[SemanticRecord]
async def recall_tool_stats(tool_name) -> ToolStats
```

**Description:** Keep the old flat API untouched so nothing breaks. New code uses the typed methods.

### Step C.2 — Inject memory into Planner and Critic prompts
- Planner prompt receives top-k relevant `semantic` + `episodic` records.
- Critic prompt receives prior `tool_usage` stats for the tools the plan is about to use.
- Router prompt receives `episodic` hits for similar past tasks (to bias simple-vs-complex routing).

**Description:** This is the difference between "memory exists" and "memory influences decisions." Without this step, structured memory is storage, not cognition.

### Step C.3 — Tests for Phase C
- Seed the DB with a known episodic record; assert it appears in planner context.
- Assert failed-tool stats bias the planner away from that tool.

---

## PHASE D — Models

**Why now:** Architecture is stable; it's safe to swap the brains.

**Exit criteria:**
- Target models configured and running.
- Fallback to current models if a target model is missing.
- README documents the full pull + VRAM requirements.

### Step D.1 — Update model config
Edit [core/ollama_client.py:21-31](core/ollama_client.py):

```python
AGENT_MODELS = {
    "router":     os.getenv("MANUS_MODEL_ROUTER",   "qwen2.5:3b-instruct"),
    "chat":       os.getenv("MANUS_MODEL_CHAT",     "dolphin-mistral:7b"),
    "planner":    os.getenv("MANUS_MODEL_PLANNER",  "deepseek-r1:7b"),
    "executor":   os.getenv("MANUS_MODEL_EXECUTOR", "qwen2.5-coder:7b"),
    "critic":     os.getenv("MANUS_MODEL_CRITIC",   "qwen2.5-coder:7b"),
}
```

**Description:** Every model is env-overridable so experimentation doesn't require code edits.

### Step D.2 — Availability check + graceful fallback
At startup, `OllamaClient` queries `/api/tags`. For any target model not present:
1. Log a clear warning (`target X missing, falling back to Y`).
2. Use a documented fallback map to current models.

### Step D.3 — Update README
Add a "Model Setup" section:
```
ollama pull qwen2.5:3b-instruct   # ~2 GB
ollama pull dolphin-mistral:7b    # ~4 GB
ollama pull deepseek-r1:7b        # ~4 GB
ollama pull qwen2.5-coder:7b      # ~4 GB  (loaded twice: executor + critic)
# Total VRAM (hot): ~16 GB with Q4_K_M
```

---

## PHASE E — Sandbox Hardening

**Exit criteria:**
- Docker execute() path is end-to-end verified.
- Resource quotas enforced.
- MicroVM integration as optional runtime.

### Step E.1 — Verify + test Docker path
Run a real integration test: build image → run Python → capture stdout/stderr/exit.
Fix any gaps found in [sandbox/sandbox_manager.py](sandbox/sandbox_manager.py).

### Step E.2 — Resource quotas
Per-runtime: CPU cap, memory cap, wall-clock timeout, disk quota. Enforced via Docker `--cpus`, `--memory`, `--pids-limit`.

### Step E.3 — MicroVM (stretch)
Add `FirecrackerSandbox` implementing the same interface. Opt-in via env var `MANUS_RUNTIME=firecracker`.

---

## PHASE F — Advanced Search / Research Agent

### Step F.1 — SearxNG
Add a docker-compose service for SearxNG. Create `tools/searxng_search.py` implementing the standard Tool interface.

### Step F.2 — Research agent
**File:** `core/orchestration/research_agent.py` *(new)*
Composes: query → SearxNG → fetch top-k → summarize → cite. Output schema `ResearchResult` in `schemas.py`.

### Step F.3 — Wire into Planner
When `PlannerOutput.execution_type` includes research, DAGExecutor dispatches to research agent before other steps.

---

## PHASE G — Product UI (Stretch)

### Step G.1 — Choose shell
Tauri (Rust + web) is recommended for desktop feel with low footprint. Alternative: Electron.

### Step G.2 — Core screens
- Chat (reuse Chainlit back-end via WebSocket).
- Projects/Tasks list with persistence.
- Action timeline with rollback.
- File explorer scoped to workspace.

### Step G.3 — Embed existing Chainlit
Short-term: Tauri window that loads `http://localhost:8000`. Long-term: native UI calling the Python API directly.

---

## PHASE H — Infrastructure

### Step H.1 — CI/CD
`.github/workflows/ci.yml`:
- Lint (`ruff`), type-check (`mypy`), tests (`pytest`).
- Run on every PR to `master`.

### Step H.2 — Metrics
Per-layer latency, token usage, loop iteration count, validation-retry count. Dump to SQLite + optional OpenTelemetry export.

### Step H.3 — Packaging
- `pyproject.toml` (already minimal).
- `Dockerfile` for the whole stack.
- `setup.sh` that checks Ollama + pulls models + launches Chainlit.

---

## Ordered Checklist (Execution Order)

```
[A] Phase A — Contracts & Layer Separation        ← START HERE
    [A.1] schemas.py (Pydantic models)
    [A.2] validation.py (validate_llm_json)
    [A.3] Retrofit intent / planner / dag / refiner to typed output
    [A.4] router_agent.py
    [A.5] critic_agent.py (unified)
    [A.6] Rewire ui/app.py run_agent_task()
    [A.7] Tests

[B] Phase B — Multi-Loop
    [B.1] Executor ↔ Critic loop
    [B.2] Planner ↔ Critic loop
    [B.3] StagnationDetector
    [B.4] Tests

[C] Phase C — Structured Memory
    [C.1] Split memory_layer into episodic / semantic / tool
    [C.2] Inject memory into planner/critic/router prompts
    [C.3] Tests

[D] Phase D — Models
    [D.1] Update AGENT_MODELS with env overrides
    [D.2] Availability check + fallback
    [D.3] README updates

[E] Phase E — Sandbox hardening (stretch)
[F] Phase F — Research agent (stretch)
[G] Phase G — Product UI (stretch)
[H] Phase H — Infra / CI-CD (stretch)
```

---

## Verification After Each Phase

Every phase ends with the same three checks:
1. `python test_full_manus_desktop.py` passes ≥ baseline.
2. New phase-specific tests pass.
3. The Chainlit UI starts and completes a sample task end-to-end.

If any of the three fails, **do not start the next phase** — fix first.

---

## Risk / Rollback Strategy

- Every phase is a separate commit (or PR).
- Phase A through D are each independently revertible.
- Existing Phase 1 (`core/langgraph_flow.py`) stays intact throughout — it is a safety net.
- Old flat memory API remains during Phase C — the new APIs are additive.
- Model fallbacks mean a bad model choice cannot brick the system.

---

## Done Definition

The project is "Manus-style complete" when:
- ✅ 5 layers, each in its own file, each with a Pydantic contract.
- ✅ Every layer boundary runs `.model_validate()`.
- ✅ Executor and Planner each have a critic loop.
- ✅ Memory has three typed retrieval paths, used in prompts.
- ✅ Five target models configured (with fallback).
- ✅ Full baseline test suite passes.
- ✅ Chainlit UI end-to-end demo works.

Everything beyond that (microVM, Colab offload, product UI, CI/CD) is additive polish, not architecture.
