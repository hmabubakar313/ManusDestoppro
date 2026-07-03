"""Generate ManusDesktopPro_Gaps.docx — gap analysis document."""
from docx import Document
from docx.shared import Pt, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.oxml import OxmlElement


def shade_cell(cell, hex_color):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), hex_color)
    tc_pr.append(shd)


def add_heading(doc, text, level=1, color=None):
    h = doc.add_heading(text, level=level)
    if color:
        for run in h.runs:
            run.font.color.rgb = color
    return h


def add_para(doc, text, bold=False, italic=False, size=11, color=None):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.bold = bold
    run.italic = italic
    run.font.size = Pt(size)
    if color:
        run.font.color.rgb = color
    return p


def add_bullet(doc, text, level=0):
    p = doc.add_paragraph(text, style="List Bullet")
    p.paragraph_format.left_indent = Inches(0.25 + level * 0.25)
    return p


def add_code(doc, text):
    p = doc.add_paragraph()
    run = p.add_run(text)
    run.font.name = "Courier New"
    run.font.size = Pt(9)
    p.paragraph_format.left_indent = Inches(0.3)
    return p


def add_status_table(doc, rows, header_fill="1F4E79"):
    table = doc.add_table(rows=1, cols=len(rows[0]))
    table.style = "Light Grid Accent 1"
    hdr = table.rows[0].cells
    for i, name in enumerate(rows[0]):
        hdr[i].text = name
        shade_cell(hdr[i], header_fill)
        for p in hdr[i].paragraphs:
            for r in p.runs:
                r.bold = True
                r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for row in rows[1:]:
        tr = table.add_row().cells
        for i, val in enumerate(row):
            tr[i].text = val
    return table


# ============================================================
doc = Document()

# ---------- Default style ----------
style = doc.styles["Normal"]
style.font.name = "Calibri"
style.font.size = Pt(11)

# ============================================================
# TITLE PAGE
# ============================================================
title = doc.add_heading("ManusDesktopPro", level=0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER

subtitle = doc.add_paragraph()
subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = subtitle.add_run("Gap Analysis — What Remains to Build")
r.bold = True
r.font.size = Pt(16)
r.font.color.rgb = RGBColor(0x1F, 0x4E, 0x79)

meta = doc.add_paragraph()
meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = meta.add_run(
    "Audit target: Manus-style 5-layer architecture (Router / Chat / Planner / Executor / Critic)\n"
    "Scope: Gaps between current code (update_6) and target architecture\n"
    "Date: 2026-04-13"
)
r.italic = True
r.font.size = Pt(10)

doc.add_paragraph()

# ============================================================
# EXECUTIVE SUMMARY
# ============================================================
add_heading(doc, "1. Executive Summary", level=1, color=RGBColor(0x1F, 0x4E, 0x79))

add_para(
    doc,
    "The ManusDesktopPro repository is a functional local-first autonomous agent "
    "prototype. A Phase 2 orchestration layer (core/orchestration/) has been "
    "partially introduced and already runs as the default path in the Chainlit UI "
    "(ui/app.py). However, it does not yet meet the strict Manus-style target on "
    "five critical dimensions: missing Router layer, cosmetic (non-enforced) "
    "Pydantic contracts, one-shot pipeline instead of multi-loop, flat memory, "
    "and model mismatch.",
)

add_para(
    doc,
    "Estimated overall similarity to target Manus Desktop architecture: ~55–60%.",
    bold=True,
)

add_para(
    doc,
    "This document lists, in priority order, the concrete gaps that remain and "
    "must be closed to reach the 9.9/10 target architecture.",
)

# Top-level summary table
add_heading(doc, "1.1 At-a-Glance Gap Matrix", level=2)
rows = [
    ["Dimension", "Target", "Current", "Gap"],
    ["Layer separation", "5 decoupled layers", "4 of 5 (Router missing)", "Missing Router agent"],
    ["Inter-layer contract", "Pydantic + runtime validation", "Raw dicts + json.loads", "Contracts are cosmetic"],
    ["Execution model", "Multi-loop (exec↔critic, planner↔critic)", "One-shot pipeline", "No bidirectional loops in Phase 2"],
    ["Anti-loop", "Stagnation + iteration cap", "Iteration cap only", "No stagnation detection"],
    ["Memory", "Episodic / Semantic / Tool", "Flat SQLite store", "No structural separation"],
    ["Models", "Qwen2.5-3B / Dolphin / DeepSeek-R1 / Qwen2.5-Coder", "SmolLM3 / Qwen2.5-14B / Qwen3 / Gemma3", "Full model swap needed"],
    ["Sandbox", "Docker + MicroVM + Colab", "Docker skeleton only", "Hardening + MicroVM missing"],
    ["Search", "SearxNG + research agent", "None", "Fully missing"],
    ["UI", "Desktop product GUI", "Chainlit technical chat", "Product-grade UI missing"],
    ["Infra", "CI/CD, tests, metrics, packaging", "Test scripts only", "CI/CD and metrics missing"],
]
add_status_table(doc, rows)

doc.add_page_break()

# ============================================================
# 2. WHAT ALREADY EXISTS (Do Not Rebuild)
# ============================================================
add_heading(doc, "2. What Already Exists — Do Not Rebuild", level=1, color=RGBColor(0x2E, 0x75, 0x35))

add_para(
    doc,
    "Before listing gaps, it is essential to record what is already functional, "
    "so that implementation work reuses rather than duplicates.",
    italic=True,
)

items = [
    ("Phase 2 orchestration agents", "core/orchestration/ — intent_agent.py, planner_agent.py, tool_router_agent.py, dag_executor.py, refiner_agent.py. All wired into ui/app.py:28-87."),
    ("DAG parallel execution", "core/orchestration/dag_executor.py — dependency resolution and parallel node execution are solid."),
    ("CodeAct executor", "executor/codeact_executor.py — dynamic Python execution with stdout/stderr capture."),
    ("Tool registry", "tools/registry.py — dynamic tool registration with working tools (file ops, HTTP, browser, launch_app, python)."),
    ("SQLite persistence", "memory/state_manager.py — durable workflow state across restarts."),
    ("Permission + audit system", "core/permissions.py — CLI / Chainlit / Auto modes with audit trail."),
    ("Chainlit UI backbone", "ui/app.py + ui/terminal_stream.py — session management, live streaming, approval buttons."),
    ("Sandbox skeleton", "sandbox/sandbox_manager.py — Docker / ADB / QEMU class structure in place."),
    ("Correction + reflection subsystems", "core/correction_engine.py and core/reflection.py — usable as internal helpers for a unified Critic."),
]
for title_text, desc in items:
    p = doc.add_paragraph(style="List Bullet")
    r1 = p.add_run(title_text + " — ")
    r1.bold = True
    p.add_run(desc)

doc.add_page_break()

# ============================================================
# 3. GAPS — DETAILED
# ============================================================
add_heading(doc, "3. Gaps That Remain (Detailed)", level=1, color=RGBColor(0xC0, 0x39, 0x2B))

# ---------- 3.1 Router ----------
add_heading(doc, "3.1 Missing Router / Meta-Controller Layer", level=2)
add_para(doc, "Severity: CRITICAL", bold=True, color=RGBColor(0xC0, 0x39, 0x2B))

add_para(
    doc,
    "There is no dedicated Router layer that classifies a task as simple "
    "(→ Executor), complex (→ Planner), or ambiguous (→ clarify). "
    "IntentAgent produces intent metadata but does not make the routing decision. "
    "ToolRouterAgent routes within a plan node (tool vs LLM vs memory), not at the "
    "top level.",
)

add_para(doc, "What's missing:", bold=True)
add_bullet(doc, "A dedicated router_agent.py under core/orchestration/")
add_bullet(doc, "Model: Qwen2.5-3B-Instruct")
add_bullet(doc, "Output schema: { route: 'planner|executor|clarify', reason: str, confidence: float }")
add_bullet(doc, "Integration point: ui/app.py run_agent_task(), between Chat (IntentAgent) and Planner")

add_para(doc, "Evidence:", bold=True)
add_code(doc, "core/orchestration/intent_agent.py:13-72 — produces intent only, no routing")
add_code(doc, "core/orchestration/tool_router_agent.py:22-69 — routes within nodes, not globally")

# ---------- 3.2 Pydantic ----------
add_heading(doc, "3.2 Pydantic Contracts Are Cosmetic", level=2)
add_para(doc, "Severity: CRITICAL", bold=True, color=RGBColor(0xC0, 0x39, 0x2B))

add_para(
    doc,
    "Pydantic BaseModel classes are defined but are not enforced at layer "
    "boundaries. LLM responses are parsed with json.loads() and regex extraction, "
    "then assigned to state as raw dicts. If an LLM emits malformed JSON, the "
    "system silently carries bad data forward.",
)

add_para(doc, "What's missing:", bold=True)
add_bullet(doc, "core/orchestration/schemas.py — strict Pydantic models for every inter-layer payload")
add_bullet(doc, "IntentOutput / RouterDecision / PlannerOutput / ExecutorOutput / CriticOutput")
add_bullet(doc, "Runtime validation with .model_validate() at every layer boundary")
add_bullet(doc, "Retry-on-validation-failure policy (re-prompt the LLM if schema invalid)")

add_para(doc, "Evidence:", bold=True)
add_code(doc, "core/orchestration/state_engine.py:9-11 — GraphState defined but .model_dump() only, no validation")
add_code(doc, "core/orchestration/intent_agent.py:56-68 — raw json.loads() + regex, no schema check")
add_code(doc, "core/orchestration/planner_agent.py:63-79 — same manual JSON extraction pattern")

# ---------- 3.3 Multi-Loop ----------
add_heading(doc, "3.3 Multi-Loop Missing (System Is a Pipeline)", level=2)
add_para(doc, "Severity: CRITICAL", bold=True, color=RGBColor(0xC0, 0x39, 0x2B))

add_para(
    doc,
    "The active Phase 2 orchestration runs a one-shot pipeline: Intent → Planner "
    "→ DAGExec → Refiner. There is no bidirectional validation loop between "
    "Executor and Critic, and no loop between Planner and Critic. The Phase 1 "
    "LangGraph flow (core/langgraph_flow.py) does contain an executor↔critic "
    "loop but it is not wired to the UI.",
)

add_para(doc, "What's missing:", bold=True)
add_bullet(doc, "Executor ↔ Critic loop in Phase 2 run_agent_task() — repeat until validated=true or N iterations")
add_bullet(doc, "Planner ↔ Critic loop — plan reviewed for soundness before execution")
add_bullet(doc, "Unified CriticAgent that wraps correction_engine + reflection + refiner_agent under a single contract")

add_para(doc, "Evidence:", bold=True)
add_code(doc, "ui/app.py:209-276 — run_agent_task() pipeline, no loops")
add_code(doc, "core/langgraph_flow.py:217-310 — loop exists but path is unused")

# ---------- 3.4 Anti-loop ----------
add_heading(doc, "3.4 No Stagnation Detection", level=2)
add_para(doc, "Severity: HIGH", bold=True, color=RGBColor(0xD6, 0x8A, 0x00))

add_para(
    doc,
    "The agent only has a hard max_iterations=20 counter. There is no detection "
    "of stagnation (same output, same error, no score improvement), which means "
    "the agent may spin on unsolvable problems until the cap is reached.",
)

add_para(doc, "What's missing:", bold=True)
add_bullet(doc, "Output-hash comparison across iterations")
add_bullet(doc, "Critic score delta tracking (break if no improvement over 2 iterations)")
add_bullet(doc, "Repeated-error detection (break if same error signature twice)")

add_para(doc, "Evidence:", bold=True)
add_code(doc, "core/langgraph_flow.py:346-377 — iteration_count >= 20 check, nothing else")

# ---------- 3.5 Memory ----------
add_heading(doc, "3.5 Memory Is Flat, Not Tri-Layered", level=2)
add_para(doc, "Severity: HIGH", bold=True, color=RGBColor(0xD6, 0x8A, 0x00))

add_para(
    doc,
    "memory/memory_layer.py uses a single SQLite table 'memories' with a 'type' "
    "column used as a label (interaction / experience / tool_usage / context). "
    "There are no separate retrieval paths for episodic, semantic, or tool memory. "
    "Tool-usage is logged but never queried during decision-making.",
)

add_para(doc, "What's missing:", bold=True)
add_bullet(doc, "Explicit Episodic memory: past tasks, errors, full trajectories")
add_bullet(doc, "Explicit Semantic memory: learned solutions, reusable patterns")
add_bullet(doc, "Explicit Tool memory: per-tool success/failure stats, parameter patterns")
add_bullet(doc, "Each type with distinct retrieval API used by planner and critic")

add_para(doc, "Evidence:", bold=True)
add_code(doc, "memory/memory_layer.py:29-313 — single 'memories' table, no separation")
add_code(doc, "store_tool_usage() at lines 140-176 — writes but never reads")

# ---------- 3.6 Models ----------
add_heading(doc, "3.6 Model Configuration Does Not Match Target", level=2)
add_para(doc, "Severity: MEDIUM", bold=True, color=RGBColor(0xD6, 0x8A, 0x00))

add_para(
    doc,
    "The models currently defined in core/ollama_client.py:21-31 do not match "
    "the specified target stack. The Critic is Gemma3 (general-purpose) rather "
    "than Qwen2.5-Coder (code-specialized), and the Planner is Qwen3-4B rather "
    "than DeepSeek-R1 (strong reasoning).",
)

rows = [
    ["Role", "Current model", "Target model"],
    ["Router", "smollm3:3b", "qwen2.5:3b-instruct"],
    ["Chat", "qwen2.5:14b", "dolphin-mistral:7b"],
    ["Planner", "qwen3:4b", "deepseek-r1:7b (distilled)"],
    ["Executor", "qwen3:4b", "qwen2.5-coder:7b"],
    ["Critic", "gemma3:4b", "qwen2.5-coder:7b (2nd instance)"],
]
add_status_table(doc, rows)

add_para(doc, "What's missing:", bold=True)
add_bullet(doc, "ollama pull commands for all five target models")
add_bullet(doc, "Update AGENT_MODELS dict in core/ollama_client.py")
add_bullet(doc, "Conditional fallback if target models are not pulled (graceful degradation)")

# ---------- 3.7 Sandbox ----------
add_heading(doc, "3.7 Sandbox Hardening", level=2)
add_para(doc, "Severity: MEDIUM", bold=True, color=RGBColor(0xD6, 0x8A, 0x00))

add_para(
    doc,
    "sandbox/sandbox_manager.py has class structure for Docker/ADB/QEMU but the "
    "execute() paths are not production-verified. There is no MicroVM integration, "
    "no E2B integration, and no Colab/GPU offloading.",
)

add_para(doc, "What's missing:", bold=True)
add_bullet(doc, "End-to-end verification of Docker execute() path (real container, real code, capture output)")
add_bullet(doc, "MicroVM (firecracker/cloud-hypervisor) integration — stretch goal")
add_bullet(doc, "Colab offloading via ngrok (sandbox/ngrok_colab.py is stub)")
add_bullet(doc, "Timeout + resource quota enforcement per runtime")

# ---------- 3.8 Search ----------
add_heading(doc, "3.8 Advanced Search / Research Agent", level=2)
add_para(doc, "Severity: MEDIUM", bold=True, color=RGBColor(0xD6, 0x8A, 0x00))

add_para(
    doc,
    "There is no dedicated research sub-agent. The browser tool can navigate "
    "pages but there is no SearxNG integration, no structured search-result "
    "ingestion into reasoning context, and no source-citation tracking.",
)

add_para(doc, "What's missing:", bold=True)
add_bullet(doc, "SearxNG self-hosted instance or client")
add_bullet(doc, "Research agent that queries, summarizes, and injects into planner context")
add_bullet(doc, "Citation tracking (which source produced which fact)")

# ---------- 3.9 Self-improvement ----------
add_heading(doc, "3.9 Self-Improvement / Self-Refactor", level=2)
add_para(doc, "Severity: LOW (stretch)", bold=True, color=RGBColor(0x80, 0x80, 0x80))

add_para(
    doc,
    "The agent cannot read or refactor its own codebase. This is a stretch goal "
    "beyond the 5-layer foundation but is called out in the target spec.",
)

add_para(doc, "What's missing:", bold=True)
add_bullet(doc, "A code-understanding tool that can index the repo")
add_bullet(doc, "Safe refactor workflow: branch → change → test → merge")
add_bullet(doc, "Self-test hooks before merging agent-authored changes")

# ---------- 3.10 UI ----------
add_heading(doc, "3.10 Product-Grade UI", level=2)
add_para(doc, "Severity: LOW (stretch)", bold=True, color=RGBColor(0x80, 0x80, 0x80))

add_para(
    doc,
    "Chainlit is a technical chat UI. A Manus-style product experience requires "
    "a desktop shell, persistent project/task management, a My-Computer-like file "
    "browser, and a timeline of agent actions.",
)

add_para(doc, "What's missing:", bold=True)
add_bullet(doc, "Desktop shell (Electron / Tauri / native)")
add_bullet(doc, "Project and task persistence with named workspaces")
add_bullet(doc, "Visual action timeline with rollback")

# ---------- 3.11 Infrastructure ----------
add_heading(doc, "3.11 Infrastructure — CI/CD, Tests, Metrics, Packaging", level=2)
add_para(doc, "Severity: MEDIUM", bold=True, color=RGBColor(0xD6, 0x8A, 0x00))

add_para(doc, "What's missing:", bold=True)
add_bullet(doc, "CI pipeline (GitHub Actions) running pytest on each PR")
add_bullet(doc, "Real test coverage targets; current tests are E2E scripts, not pytest-native")
add_bullet(doc, "Metrics collection (latency per layer, token usage, success rate)")
add_bullet(doc, "Packaging: pip-installable, versioned releases, Docker image for the whole stack")

doc.add_page_break()

# ============================================================
# 4. PRIORITIZED BACKLOG
# ============================================================
add_heading(doc, "4. Prioritized Implementation Backlog", level=1, color=RGBColor(0x1F, 0x4E, 0x79))

add_para(
    doc,
    "Ordered by criticality for reaching the Manus-style target. Phases A–D are "
    "the architectural foundation and should be completed before product-level "
    "work (Phases E+).",
)

# Phase A
add_heading(doc, "Phase A — Contracts & Layer Separation (foundation)", level=2)
add_bullet(doc, "Create core/orchestration/schemas.py with strict Pydantic models for all five layers")
add_bullet(doc, "Add runtime .model_validate() at every layer boundary with retry-on-failure")
add_bullet(doc, "Build new core/orchestration/router_agent.py (Qwen2.5-3B)")
add_bullet(doc, "Insert Router between Chat and Planner in ui/app.py run_agent_task()")
add_bullet(doc, "Unify Critic surface: new core/orchestration/critic_agent.py wrapping correction_engine + reflection + refiner_agent")

# Phase B
add_heading(doc, "Phase B — Multi-Loop", level=2)
add_bullet(doc, "Add Executor ↔ Critic loop in Phase 2 with validated=true termination")
add_bullet(doc, "Add Planner ↔ Critic loop for plan review before execution")
add_bullet(doc, "Implement stagnation detection (output hash, score delta, repeated errors)")

# Phase C
add_heading(doc, "Phase C — Structured Memory", level=2)
add_bullet(doc, "Split memory_layer.py into episodic / semantic / tool retrieval paths")
add_bullet(doc, "Wire tool memory into planner and router decisions")
add_bullet(doc, "Add context-budget manager (token-aware retrieval)")

# Phase D
add_heading(doc, "Phase D — Models", level=2)
add_bullet(doc, "Update AGENT_MODELS in core/ollama_client.py to target stack")
add_bullet(doc, "Document ollama pull commands and VRAM requirements in README")
add_bullet(doc, "Add graceful fallback when target models are not available locally")

# Phase E
add_heading(doc, "Phase E — Sandbox, Search, UI, Infra (stretch)", level=2)
add_bullet(doc, "Harden Docker sandbox execute() path, add MicroVM support")
add_bullet(doc, "Integrate SearxNG and dedicated research agent")
add_bullet(doc, "Build product-grade desktop UI")
add_bullet(doc, "Add CI/CD, metrics, packaging")

doc.add_page_break()

# ============================================================
# 5. CONSTRAINTS & GROUND RULES
# ============================================================
add_heading(doc, "5. Ground Rules (from user)", level=1, color=RGBColor(0x1F, 0x4E, 0x79))

add_bullet(doc, "DO NOT remove existing functionality — only improve, reorganize, complete.")
add_bullet(doc, "Reuse existing code as much as possible (correction_engine, reflection, refiner_agent all remain as internal helpers).")
add_bullet(doc, "100% local-first: no cloud dependencies.")
add_bullet(doc, "All inter-layer communication must be JSON with Pydantic validation.")
add_bullet(doc, "Strict role separation — no layer may invade another's responsibility.")

# ============================================================
# 6. OPEN QUESTIONS
# ============================================================
add_heading(doc, "6. Open Questions (require user decision before coding)", level=1, color=RGBColor(0x1F, 0x4E, 0x79))

questions = [
    ("Critic unification approach",
     "Keep correction_engine.py and reflection.py as internal modules called by a new unified CriticAgent, OR merge their code into CriticAgent and delete the originals?"),
    ("Model availability",
     "Are the five target models (qwen2.5:3b, dolphin-mistral:7b, deepseek-r1:7b, qwen2.5-coder:7b ×2) already pulled locally? If not, should we implement conditional fallback to current models?"),
    ("Phase 1 LangGraph flow",
     "core/langgraph_flow.py is defined but no longer wired. Leave as-is, delete, or retrofit to call the new layered agents?"),
    ("Session scope",
     "Tackle all of Phases A–D in one session, or land Phase A first as a self-contained PR and review before continuing?"),
    ("Test strategy",
     "Write Pydantic-schema and layer-boundary tests as each layer lands, or land the architecture first and add tests after?"),
]
for title_text, q in questions:
    p = doc.add_paragraph(style="List Number")
    r1 = p.add_run(title_text + " — ")
    r1.bold = True
    p.add_run(q)

# ============================================================
# APPENDIX
# ============================================================
doc.add_page_break()
add_heading(doc, "Appendix A — Key File References", level=1, color=RGBColor(0x1F, 0x4E, 0x79))

refs = [
    ("Entry point (Phase 2)", "ui/app.py:28-87, 209-276"),
    ("Intent / Chat layer", "core/orchestration/intent_agent.py:13-72"),
    ("Planner layer", "core/orchestration/planner_agent.py:13-79"),
    ("Tool router (intra-plan)", "core/orchestration/tool_router_agent.py:12-69"),
    ("DAG executor", "core/orchestration/dag_executor.py:13-21"),
    ("Refiner (partial Critic)", "core/orchestration/refiner_agent.py:13-59"),
    ("Correction engine (Critic helper)", "core/correction_engine.py:40-217"),
    ("Reflection (Critic helper)", "core/reflection.py:8-106"),
    ("Model configuration", "core/ollama_client.py:21-31"),
    ("Memory layer (flat)", "memory/memory_layer.py:29-313"),
    ("State persistence", "memory/state_manager.py"),
    ("Phase 1 LangGraph (unused)", "core/langgraph_flow.py:217-377"),
    ("Sandbox skeleton", "sandbox/sandbox_manager.py:1-60"),
    ("Tools registry", "tools/registry.py"),
    ("CodeAct executor", "executor/codeact_executor.py"),
    ("Permissions / audit", "core/permissions.py"),
]
table = doc.add_table(rows=1, cols=2)
table.style = "Light Grid Accent 1"
hdr = table.rows[0].cells
hdr[0].text = "Component"
hdr[1].text = "Location"
for c in hdr:
    shade_cell(c, "1F4E79")
    for p in c.paragraphs:
        for r in p.runs:
            r.bold = True
            r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
for comp, loc in refs:
    tr = table.add_row().cells
    tr[0].text = comp
    tr[1].text = loc

# End
out = "/Users/bakar/Desktop/codebase/ManusDestoppro/ManusDesktopPro_Gaps.docx"
doc.save(out)
print(f"Saved: {out}")
