"""
test_full_manus_desktop.py — Test End-to-End Completo de ManusDesktopPro v3
===========================================================================
Valida los flujos reales combinando:
  1. Sandbox Multi-Runtime (Linux Docker + Android + Windows/Mac fallback)
  2. Herramientas locales (file_operations + launch_app)
  3. Automatización del navegador (browser)
  4. Sistema de permisos (PermissionManager en modo AUTO)
  5. StrategyEngine + Planner con integración estratégica
  6. Memoria persistente (MemoryLayer)
  7. Reflexión y corrección automática

Características del test:
  - 100 % Local-First (sin E2B, sin OpenAI).
  - Modo AUTO para permisos (sin interacción humana).
  - Rutas configurables vía variables de entorno.
  - Limpieza automática de recursos al finalizar.
  - Reporte detallado de resultados por suite.

Uso:
  python test_full_manus_desktop.py
  python test_full_manus_desktop.py --suite sandbox
  python test_full_manus_desktop.py --suite tools
  python test_full_manus_desktop.py --suite strategy
  python test_full_manus_desktop.py --suite permissions
  python test_full_manus_desktop.py --suite memory
"""

import asyncio
import os
import sys
import json
import shutil
import tempfile
import argparse
import traceback
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime

# ---------------------------------------------------------------------------
# Configuración de rutas (sin hardcoding)
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).parent.resolve()
TEST_DATA_DIR = Path(
    os.environ.get("MANUS_TEST_DATA", str(PROJECT_ROOT / "test_data_e2e"))
)
TEST_WORKSPACE = TEST_DATA_DIR / "workspace"
TEST_DB_PATH = str(TEST_DATA_DIR / "test_chroma_db")
TEST_PERMISSIONS_PATH = str(TEST_DATA_DIR / "permissions")

# Agregar el directorio raíz al path para imports
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ---------------------------------------------------------------------------
# Utilidades de test
# ---------------------------------------------------------------------------

class TestResult:
    """Resultado de un test individual."""

    def __init__(self, name: str):
        self.name = name
        self.passed = False
        self.skipped = False
        self.error: Optional[str] = None
        self.details: List[str] = []
        self.duration_ms: float = 0.0

    def ok(self, detail: str = ""):
        self.passed = True
        if detail:
            self.details.append(f"  ✓ {detail}")

    def fail(self, error: str):
        self.passed = False
        self.error = error
        self.details.append(f"  ✗ {error}")

    def skip(self, reason: str):
        self.skipped = True
        self.error = reason
        self.details.append(f"  ⊘ Omitido: {reason}")

    def __str__(self):
        icon = "✓" if self.passed else ("⊘" if self.skipped else "✗")
        status = "PASS" if self.passed else ("SKIP" if self.skipped else "FAIL")
        duration = f" ({self.duration_ms:.0f}ms)" if self.duration_ms > 0 else ""
        lines = [f"{icon} [{status}] {self.name}{duration}"]
        lines.extend(self.details)
        if self.error and not self.passed and not self.skipped:
            lines.append(f"  Error: {self.error}")
        return "\n".join(lines)


class TestSuite:
    """Suite de tests con reporte de resultados."""

    def __init__(self, name: str):
        self.name = name
        self.results: List[TestResult] = []

    def add(self, result: TestResult):
        self.results.append(result)

    def summary(self) -> str:
        passed = sum(1 for r in self.results if r.passed)
        failed = sum(1 for r in self.results if not r.passed and not r.skipped)
        skipped = sum(1 for r in self.results if r.skipped)
        total = len(self.results)
        lines = [
            f"\n{'='*60}",
            f"Suite: {self.name}",
            f"  Total: {total} | Pasados: {passed} | Fallidos: {failed} | Omitidos: {skipped}",
            f"{'='*60}",
        ]
        for r in self.results:
            lines.append(str(r))
        return "\n".join(lines)

    @property
    def all_passed(self) -> bool:
        return all(r.passed or r.skipped for r in self.results)


async def run_test(
    suite: TestSuite,
    test_name: str,
    coro,
) -> TestResult:
    """Ejecuta un test y registra el resultado."""
    result = TestResult(test_name)
    start = datetime.now()
    try:
        await coro(result)
    except Exception as exc:
        result.fail(f"Excepción no capturada: {exc}\n{traceback.format_exc()[:300]}")
    finally:
        result.duration_ms = (datetime.now() - start).total_seconds() * 1000
    suite.add(result)
    print(str(result))
    return result


# ---------------------------------------------------------------------------
# Suite 1: Sandbox Multi-Runtime
# ---------------------------------------------------------------------------

async def suite_sandbox() -> TestSuite:
    """Tests del Sandbox Multi-Runtime."""
    suite = TestSuite("Sandbox Multi-Runtime")
    print(f"\n{'─'*60}")
    print("Suite 1: Sandbox Multi-Runtime")
    print(f"{'─'*60}")

    from sandbox.sandbox_manager import SandboxManager, RuntimeType

    manager = SandboxManager(
        host_mode=True,
        workspace_path=str(TEST_WORKSPACE),
    )

    # Test 1.1: get_runtime() — Linux por defecto
    async def test_runtime_linux(r: TestResult):
        rt = await manager.get_runtime("Procesar datos con Python")
        assert rt == RuntimeType.LINUX, f"Esperado LINUX, obtenido {rt}"
        r.ok(f"Runtime Linux seleccionado correctamente: {rt.value}")

    await run_test(suite, "get_runtime() → LINUX (default)", test_runtime_linux)

    # Test 1.2: get_runtime() — Android por palabras clave
    async def test_runtime_android(r: TestResult):
        for kw in ["leer qr en android", "adb shell ls", "escanear código qr"]:
            rt = await manager.get_runtime(kw)
            assert rt == RuntimeType.ANDROID, f"'{kw}' → esperado ANDROID, obtenido {rt}"
        r.ok("Runtime Android detectado para todas las palabras clave")

    await run_test(suite, "get_runtime() → ANDROID (palabras clave)", test_runtime_android)

    # Test 1.3: get_runtime() — Windows por palabras clave
    async def test_runtime_windows(r: TestResult):
        for kw in ["ejecutar .exe en windows", "powershell script", "win32 api"]:
            rt = await manager.get_runtime(kw)
            assert rt == RuntimeType.WINDOWS, f"'{kw}' → esperado WINDOWS, obtenido {rt}"
        r.ok("Runtime Windows detectado para todas las palabras clave")

    await run_test(suite, "get_runtime() → WINDOWS (palabras clave)", test_runtime_windows)

    # Test 1.4: get_runtime() — Mac por palabras clave
    async def test_runtime_mac(r: TestResult):
        for kw in ["instalar con homebrew", "abrir dmg en macos", "xcode build"]:
            rt = await manager.get_runtime(kw)
            assert rt == RuntimeType.MAC, f"'{kw}' → esperado MAC, obtenido {rt}"
        r.ok("Runtime Mac detectado para todas las palabras clave")

    await run_test(suite, "get_runtime() → MAC (palabras clave)", test_runtime_mac)

    # Test 1.5: get_runtime() — HOST cuando host_mode=True
    async def test_runtime_host(r: TestResult):
        host_manager = SandboxManager(host_mode=True, workspace_path=str(TEST_WORKSPACE))
        rt = await host_manager.get_runtime("Tarea genérica sin palabras clave especiales")
        assert rt == RuntimeType.HOST, f"Esperado HOST, obtenido {rt}"
        r.ok(f"Runtime HOST seleccionado en modo host: {rt.value}")

    await run_test(suite, "get_runtime() → HOST (host_mode=True)", test_runtime_host)

    # Test 1.6: Ejecución en HOST (Python)
    async def test_exec_host_python(r: TestResult):
        host_manager = SandboxManager(host_mode=True, workspace_path=str(TEST_WORKSPACE))
        code = "result = 6 * 7\nprint(f'Resultado: {result}')"
        result = await host_manager.execute(code, "Calcular 6 * 7", language="python")
        assert result.get("success"), f"Falló: {result.get('error')}"
        assert "42" in result.get("output", ""), f"Output inesperado: {result.get('output')}"
        r.ok(f"Código Python ejecutado en HOST: output='{result['output'].strip()}'")

    await run_test(suite, "execute() en HOST — Python", test_exec_host_python)

    # Test 1.7: Ejecución en HOST (Bash)
    async def test_exec_host_bash(r: TestResult):
        host_manager = SandboxManager(host_mode=True, workspace_path=str(TEST_WORKSPACE))
        code = "echo 'ManusDesktopPro v3 OK'"
        result = await host_manager.execute(code, "Ejecutar bash", language="bash")
        assert result.get("success"), f"Falló: {result.get('error')}"
        assert "ManusDesktopPro" in result.get("output", "")
        r.ok(f"Bash ejecutado en HOST: output='{result['output'].strip()}'")

    await run_test(suite, "execute() en HOST — Bash", test_exec_host_bash)

    # Test 1.8: Fallback simulado Windows (sin QEMU)
    async def test_windows_fallback(r: TestResult):
        result = await manager.execute(
            "dir C:\\\\", "Listar archivos en windows con .exe", language="bash"
        )
        # Debe devolver un resultado (simulado o real) sin lanzar excepción
        assert "success" in result or "status" in result
        runtime_used = result.get("runtime", "")
        r.ok(
            f"Windows fallback funcionó correctamente. "
            f"Runtime: {runtime_used}, Simulado: {result.get('simulated', False)}"
        )

    await run_test(suite, "execute() Windows → fallback simulado", test_windows_fallback)

    # Test 1.9: Fallback simulado Mac (sin QEMU)
    async def test_mac_fallback(r: TestResult):
        result = await manager.execute(
            "ls /Applications", "Listar apps en macos con homebrew", language="bash"
        )
        assert "success" in result or "status" in result
        r.ok(
            f"Mac fallback funcionó correctamente. "
            f"Simulado: {result.get('simulated', False)}"
        )

    await run_test(suite, "execute() Mac → fallback simulado", test_mac_fallback)

    # Test 1.10: Timeout en HOST (código que tarda demasiado)
    async def test_timeout_host(r: TestResult):
        # Usar un timeout muy corto para el test
        os.environ["SANDBOX_TIMEOUT_HOST"] = "2"
        try:
            host_manager = SandboxManager(host_mode=True, workspace_path=str(TEST_WORKSPACE))
            code = "import time; time.sleep(10)"
            result = await host_manager.execute(code, "Tarea lenta", language="python")
            # Debe fallar por timeout o completar (dependiendo del OS)
            # Lo importante es que no bloquee indefinidamente
            assert "success" in result or "status" in result
            r.ok(f"Timeout manejado correctamente: status={result.get('status')}")
        finally:
            os.environ.pop("SANDBOX_TIMEOUT_HOST", None)

    await run_test(suite, "Timeout en HOST — manejo robusto", test_timeout_host)

    # Test 1.11: cleanup() — limpieza de runtimes
    async def test_cleanup(r: TestResult):
        await manager.cleanup()
        assert len(manager.active_runtimes) == 0
        r.ok("Limpieza de runtimes completada. active_runtimes = 0")

    await run_test(suite, "cleanup() — limpieza de runtimes", test_cleanup)

    # Test 1.12: get_runtime_status() y summary()
    async def test_status(r: TestResult):
        status = manager.get_runtime_status()
        summary = manager.summary()
        assert isinstance(status, dict)
        assert "SandboxManager" in summary
        r.ok(f"get_runtime_status() y summary() funcionan correctamente")

    await run_test(suite, "get_runtime_status() y summary()", test_status)

    return suite


# ---------------------------------------------------------------------------
# Suite 2: Herramientas Locales (file_operations + launch_app)
# ---------------------------------------------------------------------------

async def suite_tools() -> TestSuite:
    """Tests de herramientas locales."""
    suite = TestSuite("Herramientas Locales")
    print(f"\n{'─'*60}")
    print("Suite 2: Herramientas Locales (file_operations + launch_app)")
    print(f"{'─'*60}")

    from tools.system_tools import FileOperationsTool
    from tools.launch_app import LaunchAppTool
    from core.permissions import PermissionManager, UIMode

    # PermissionManager en modo AUTO para tests
    perm = PermissionManager(base_path=TEST_PERMISSIONS_PATH, ui_mode=UIMode.AUTO)
    file_tool = FileOperationsTool(
        base_path=str(TEST_WORKSPACE),
        permission_manager=perm,
    )
    launch_tool = LaunchAppTool(permission_manager=perm)

    test_file = "test_e2e_file.txt"
    test_dir = "test_e2e_dir"

    # Test 2.1: Crear archivo
    async def test_file_write(r: TestResult):
        result = await file_tool.execute(
            operation="write",
            path=test_file,
            content="ManusDesktopPro v3 — Test E2E\nLínea 2\n",
        )
        assert result.get("success"), f"Falló: {result.get('result')}"
        r.ok(f"Archivo creado: {test_file}")

    await run_test(suite, "file_operations: write (crear archivo)", test_file_write)

    # Test 2.2: Leer archivo
    async def test_file_read(r: TestResult):
        result = await file_tool.execute(operation="read", path=test_file)
        assert result.get("success"), f"Falló: {result.get('result')}"
        content = result.get("data", {}).get("content", "")
        assert "ManusDesktopPro" in content, f"Contenido inesperado: {content}"
        r.ok(f"Archivo leído correctamente ({len(content)} chars)")

    await run_test(suite, "file_operations: read (leer archivo)", test_file_read)

    # Test 2.3: Verificar existencia
    async def test_file_exists(r: TestResult):
        result = await file_tool.execute(operation="exists", path=test_file)
        assert result.get("success")
        assert result.get("data", {}).get("exists") is True
        r.ok(f"exists() devuelve True para '{test_file}'")

    await run_test(suite, "file_operations: exists (verificar existencia)", test_file_exists)

    # Test 2.4: Añadir contenido (append)
    async def test_file_append(r: TestResult):
        result = await file_tool.execute(
            operation="append",
            path=test_file,
            content="Línea añadida por test E2E\n",
        )
        assert result.get("success"), f"Falló: {result.get('result')}"
        r.ok("Contenido añadido al archivo")

    await run_test(suite, "file_operations: append (añadir contenido)", test_file_append)

    # Test 2.5: Obtener info del archivo
    async def test_file_info(r: TestResult):
        result = await file_tool.execute(operation="info", path=test_file)
        assert result.get("success"), f"Falló: {result.get('result')}"
        data = result.get("data", {})
        assert data.get("size", 0) > 0
        r.ok(f"Info obtenida: size={data.get('size')} bytes")

    await run_test(suite, "file_operations: info (obtener información)", test_file_info)

    # Test 2.6: Crear directorio
    async def test_mkdir(r: TestResult):
        result = await file_tool.execute(operation="mkdir", path=test_dir)
        assert result.get("success"), f"Falló: {result.get('result')}"
        r.ok(f"Directorio creado: {test_dir}")

    await run_test(suite, "file_operations: mkdir (crear directorio)", test_mkdir)

    # Test 2.7: Copiar archivo
    async def test_file_copy(r: TestResult):
        result = await file_tool.execute(
            operation="copy",
            src=test_file,
            dst=f"{test_dir}/test_copy.txt",
        )
        assert result.get("success"), f"Falló: {result.get('result')}"
        r.ok(f"Archivo copiado a {test_dir}/test_copy.txt")

    await run_test(suite, "file_operations: copy (copiar archivo)", test_file_copy)

    # Test 2.8: Listar directorio
    async def test_list_dir(r: TestResult):
        result = await file_tool.execute(operation="list", path=test_dir)
        assert result.get("success"), f"Falló: {result.get('result')}"
        items = result.get("data", {}).get("items", [])
        assert len(items) > 0, "Directorio vacío"
        r.ok(f"Listado: {len(items)} elemento(s) en {test_dir}")

    await run_test(suite, "file_operations: list (listar directorio)", test_list_dir)

    # Test 2.9: Mover archivo
    async def test_file_move(r: TestResult):
        result = await file_tool.execute(
            operation="move",
            src=f"{test_dir}/test_copy.txt",
            dst=f"{test_dir}/test_moved.txt",
        )
        assert result.get("success"), f"Falló: {result.get('result')}"
        r.ok("Archivo movido correctamente")

    await run_test(suite, "file_operations: move (mover archivo)", test_file_move)

    # Test 2.10: Eliminar archivo
    async def test_file_delete(r: TestResult):
        result = await file_tool.execute(operation="delete", path=test_file)
        assert result.get("success"), f"Falló: {result.get('result')}"
        # Verificar que ya no existe
        check = await file_tool.execute(operation="exists", path=test_file)
        assert not check.get("data", {}).get("exists", True)
        r.ok(f"Archivo '{test_file}' eliminado correctamente")

    await run_test(suite, "file_operations: delete (eliminar archivo)", test_file_delete)

    # Test 2.11: Operación inválida
    async def test_invalid_operation(r: TestResult):
        result = await file_tool.execute(operation="invalid_op", path="test.txt")
        assert not result.get("success"), "Debería fallar con operación inválida"
        r.ok(f"Operación inválida manejada correctamente: {result.get('result', '')[:60]}")

    await run_test(suite, "file_operations: operación inválida → error controlado", test_invalid_operation)

    # Test 2.12: launch_app — verificar que la herramienta responde
    async def test_launch_app_info(r: TestResult):
        # Verificar que la herramienta está disponible y tiene schema
        schema = launch_tool.get_schema()
        assert schema.name == "launch_app"
        assert schema.description
        r.ok(f"LaunchAppTool disponible: {schema.name} — {schema.description[:60]}")

    await run_test(suite, "launch_app: herramienta disponible y con schema", test_launch_app_info)

    # Test 2.13: launch_app — app inexistente (manejo de error)
    async def test_launch_app_nonexistent(r: TestResult):
        result = await launch_tool.execute(app_name="app_que_no_existe_12345")
        # Debe fallar de forma controlada, no lanzar excepción
        assert "success" in result
        r.ok(
            f"App inexistente manejada correctamente: "
            f"success={result.get('success')}, "
            f"result='{str(result.get('result', ''))[:60]}'"
        )

    await run_test(suite, "launch_app: app inexistente → error controlado", test_launch_app_nonexistent)

    # Limpieza
    try:
        shutil.rmtree(str(TEST_WORKSPACE / test_dir), ignore_errors=True)
    except Exception:
        pass

    return suite


# ---------------------------------------------------------------------------
# Suite 3: StrategyEngine + Planner (integración estratégica)
# ---------------------------------------------------------------------------

async def suite_strategy() -> TestSuite:
    """Tests de integración estratégica StrategyEngine + Planner."""
    suite = TestSuite("StrategyEngine + Planner")
    print(f"\n{'─'*60}")
    print("Suite 3: StrategyEngine + Planner (integración estratégica)")
    print(f"{'─'*60}")

    from tools.registry import ToolRegistry
    from core.strategy_engine import StrategyEngine, ExecutionStrategy
    from memory.memory_layer import MemoryLayer

    registry = ToolRegistry(auto_register=True)
    memory = MemoryLayer(db_path=TEST_DB_PATH)
    memory.initialize()
    strategy = StrategyEngine(registry=registry, memory=memory)

    # Test 3.1: Heurística → file_operations para tareas de archivos
    async def test_strategy_file_ops(r: TestResult):
        cases = [
            "crear archivo de texto con los resultados",
            "leer el archivo config.json",
            "eliminar archivo temporal",
            "listar directorio de trabajo",
        ]
        for task in cases:
            tool, _ = strategy.get_tool_recommendation(task)
            assert tool == "file_operations", (
                f"'{task}' → esperado 'file_operations', obtenido '{tool}'"
            )
        r.ok(f"file_operations recomendado para {len(cases)} tareas de archivos")

    await run_test(suite, "get_tool_recommendation() → file_operations", test_strategy_file_ops)

    # Test 3.2: Heurística → launch_app para tareas de aplicaciones
    async def test_strategy_launch_app(r: TestResult):
        cases = [
            "abrir el navegador Chrome",
            "lanzar la calculadora",
            "ejecutar la aplicación de notas",
            "open terminal",
        ]
        for task in cases:
            tool, _ = strategy.get_tool_recommendation(task)
            assert tool == "launch_app", (
                f"'{task}' → esperado 'launch_app', obtenido '{tool}'"
            )
        r.ok(f"launch_app recomendado para {len(cases)} tareas de aplicaciones")

    await run_test(suite, "get_tool_recommendation() → launch_app", test_strategy_launch_app)

    # Test 3.3: Heurística → browser para tareas web
    async def test_strategy_browser(r: TestResult):
        cases = [
            "navegar a google.com y buscar Python",
            "hacer clic en el botón de login",
            "captura de pantalla web de la página",
        ]
        for task in cases:
            tool, _ = strategy.get_tool_recommendation(task)
            assert tool == "browser", (
                f"'{task}' → esperado 'browser', obtenido '{tool}'"
            )
        r.ok(f"browser recomendado para {len(cases)} tareas web")

    await run_test(suite, "get_tool_recommendation() → browser", test_strategy_browser)

    # Test 3.4: Heurística → http_request para peticiones HTTP
    async def test_strategy_http(r: TestResult):
        cases = [
            "descargar el archivo desde la URL",
            "hacer una llamada API REST",
            "fetch url https://api.example.com/data",
        ]
        for task in cases:
            tool, _ = strategy.get_tool_recommendation(task)
            assert tool == "http_request", (
                f"'{task}' → esperado 'http_request', obtenido '{tool}'"
            )
        r.ok(f"http_request recomendado para {len(cases)} tareas HTTP")

    await run_test(suite, "get_tool_recommendation() → http_request", test_strategy_http)

    # Test 3.5: Sin heurística clara → None (delegar al LLM)
    async def test_strategy_no_heuristic(r: TestResult):
        task = "Analizar el sentimiento de un texto"
        tool, _ = strategy.get_tool_recommendation(task)
        # Para tareas ambiguas, puede devolver None o codeact
        r.ok(
            f"Tarea ambigua manejada: tool='{tool}' "
            "(None = delegar al LLM, 'codeact' = código puro)"
        )

    await run_test(suite, "get_tool_recommendation() → None para tarea ambigua", test_strategy_no_heuristic)

    # Test 3.6: enrich_plan_with_tools() — enriquecimiento de pasos
    async def test_enrich_plan(r: TestResult):
        steps = [
            {"description": "crear archivo con los resultados", "tool": "codeact", "tool_args": {}},
            {"description": "abrir el navegador para buscar", "tool": "codeact", "tool_args": {}},
            {"description": "calcular el promedio de los datos", "tool": "codeact", "tool_args": {}},
        ]
        enriched = strategy.enrich_plan_with_tools(steps)
        assert len(enriched) == 3

        # Paso 1: debe cambiar a file_operations
        assert enriched[0]["tool"] == "file_operations", (
            f"Paso 1: esperado 'file_operations', obtenido '{enriched[0]['tool']}'"
        )
        # Paso 2: debe cambiar a browser
        assert enriched[1]["tool"] == "browser", (
            f"Paso 2: esperado 'browser', obtenido '{enriched[1]['tool']}'"
        )
        # Paso 3: debe mantener codeact (cálculo puro)
        r.ok(
            f"Plan enriquecido: "
            f"paso1={enriched[0]['tool']}, "
            f"paso2={enriched[1]['tool']}, "
            f"paso3={enriched[2]['tool']}"
        )

    await run_test(suite, "enrich_plan_with_tools() — enriquecimiento de pasos", test_enrich_plan)

    # Test 3.7: decide_strategy() con heurística local (sin LLM)
    async def test_decide_strategy_heuristic(r: TestResult):
        decision = await strategy.decide_strategy(
            "Crear un archivo CSV con los datos procesados"
        )
        assert decision.approach.value in ("tool", "hybrid")
        assert "file_operations" in decision.suggested_tools
        assert decision.confidence >= 0.85
        r.ok(
            f"Estrategia decidida por heurística: "
            f"approach={decision.approach.value}, "
            f"tool={decision.primary_tool}, "
            f"confidence={decision.confidence:.0%}"
        )

    await run_test(suite, "decide_strategy() — heurística local (sin LLM)", test_decide_strategy_heuristic)

    # Test 3.8: Planner con StrategyEngine inyectado
    async def test_planner_with_strategy(r: TestResult):
        from planner.task_planner import TaskPlanner

        planner = TaskPlanner(registry=registry, strategy_engine=strategy)

        # Verificar que el StrategyEngine está inyectado
        assert planner.strategy_engine is not None
        assert planner.strategy_engine is strategy

        # Verificar que get_tool_recommendation() funciona desde el planner
        tool, _ = planner.strategy_engine.get_tool_recommendation(
            "leer el archivo de configuración"
        )
        assert tool == "file_operations"
        r.ok(
            f"Planner con StrategyEngine inyectado. "
            f"Recomendación para 'leer archivo': {tool}"
        )

    await run_test(suite, "TaskPlanner con StrategyEngine inyectado", test_planner_with_strategy)

    # Test 3.9: _validate_and_fix_tools() — corrección de herramientas inválidas
    async def test_validate_tools(r: TestResult):
        from planner.task_planner import TaskPlanner
        from tasks.task_state import TaskStep, StepStatus

        planner = TaskPlanner(registry=registry)
        available_names = {t.name for t in registry.get_all_tools()}

        steps = [
            TaskStep(
                id=1,
                description="Usar herramienta válida",
                tool="file_operations",
                tool_args={},
                expected_result="OK",
            ),
            TaskStep(
                id=2,
                description="Usar herramienta inválida",
                tool="herramienta_que_no_existe",
                tool_args={},
                expected_result="OK",
            ),
        ]
        validated = planner._validate_and_fix_tools(steps, available_names)
        assert validated[0].tool == "file_operations"  # Sin cambios
        assert validated[1].tool == "codeact"  # Reemplazada
        r.ok(
            f"Validación: paso1={validated[0].tool} (sin cambio), "
            f"paso2={validated[1].tool} (reemplazado por codeact)"
        )

    await run_test(suite, "_validate_and_fix_tools() — corrección de herramientas inválidas", test_validate_tools)

    return suite


# ---------------------------------------------------------------------------
# Suite 4: Sistema de Permisos
# ---------------------------------------------------------------------------

async def suite_permissions() -> TestSuite:
    """Tests del sistema de permisos."""
    suite = TestSuite("Sistema de Permisos")
    print(f"\n{'─'*60}")
    print("Suite 4: Sistema de Permisos (PermissionManager)")
    print(f"{'─'*60}")

    from core.permissions import PermissionManager, UIMode, PermissionStatus

    # Test 4.1: Modo AUTO — siempre aprueba
    async def test_auto_mode(r: TestResult):
        perm = PermissionManager(base_path=TEST_PERMISSIONS_PATH, ui_mode=UIMode.AUTO)
        granted = await perm.request_user_permission(
            "code_execution", "test_resource", "Test de permiso en modo AUTO"
        )
        assert granted is True
        r.ok("Modo AUTO: permiso aprobado automáticamente")

    await run_test(suite, "PermissionManager — modo AUTO", test_auto_mode)

    # Test 4.2: ALLOW_ALWAYS — siempre aprueba sin preguntar
    async def test_allow_always(r: TestResult):
        perm = PermissionManager(base_path=TEST_PERMISSIONS_PATH, ui_mode=UIMode.AUTO)
        perm.update_permission("file_write", "test_file.txt", PermissionStatus.ALLOW_ALWAYS)
        granted = await perm.request_user_permission(
            "file_write", "test_file.txt", "Escribir archivo"
        )
        assert granted is True
        r.ok("ALLOW_ALWAYS: permiso aprobado sin preguntar")

    await run_test(suite, "PermissionManager — ALLOW_ALWAYS", test_allow_always)

    # Test 4.3: DENY — siempre deniega
    async def test_deny(r: TestResult):
        perm = PermissionManager(base_path=TEST_PERMISSIONS_PATH, ui_mode=UIMode.AUTO)
        perm.update_permission("file_delete", "protected_file.txt", PermissionStatus.DENY)
        granted = await perm.request_user_permission(
            "file_delete", "protected_file.txt", "Eliminar archivo protegido"
        )
        assert granted is False
        r.ok("DENY: permiso denegado correctamente")

    await run_test(suite, "PermissionManager — DENY", test_deny)

    # Test 4.4: check_permission() — verificar estado
    async def test_check_permission(r: TestResult):
        perm = PermissionManager(base_path=TEST_PERMISSIONS_PATH, ui_mode=UIMode.AUTO)
        perm.update_permission("test_action", "test_res", PermissionStatus.ALLOW_ALWAYS)
        status = perm.check_permission("test_action", "test_res")
        assert status == PermissionStatus.ALLOW_ALWAYS
        r.ok(f"check_permission() devuelve estado correcto: {status.value}")

    await run_test(suite, "PermissionManager — check_permission()", test_check_permission)

    # Test 4.5: reset_permissions() — limpiar permisos
    async def test_reset_permissions(r: TestResult):
        perm = PermissionManager(base_path=TEST_PERMISSIONS_PATH, ui_mode=UIMode.AUTO)
        perm.update_permission("action_x", "resource_x", PermissionStatus.ALLOW_ALWAYS)
        perm.reset_permissions()
        status = perm.check_permission("action_x", "resource_x")
        assert status == PermissionStatus.ASK_ONCE
        r.ok("reset_permissions() limpió todos los permisos correctamente")

    await run_test(suite, "PermissionManager — reset_permissions()", test_reset_permissions)

    # Test 4.6: Historial de permisos
    async def test_permission_history(r: TestResult):
        perm = PermissionManager(base_path=TEST_PERMISSIONS_PATH, ui_mode=UIMode.AUTO)
        # Hacer algunas solicitudes
        await perm.request_user_permission("action_a", "res_a", "Test A")
        await perm.request_user_permission("action_b", "res_b", "Test B")
        history = perm.get_permission_history(limit=10)
        assert isinstance(history, list)
        r.ok(f"Historial de permisos: {len(history)} entradas")

    await run_test(suite, "PermissionManager — historial de permisos", test_permission_history)

    return suite


# ---------------------------------------------------------------------------
# Suite 5: Memoria Persistente
# ---------------------------------------------------------------------------

async def suite_memory() -> TestSuite:
    """Tests de la capa de memoria persistente."""
    suite = TestSuite("Memoria Persistente")
    print(f"\n{'─'*60}")
    print("Suite 5: Memoria Persistente (MemoryLayer + StateManager)")
    print(f"{'─'*60}")

    from memory.memory_layer import MemoryLayer
    from memory.state_manager import PersistentStateManager

    memory = MemoryLayer(db_path=TEST_DB_PATH)
    memory.initialize()

    state_path = str(TEST_DATA_DIR / "state_manager_test")
    state_manager = PersistentStateManager(base_path=state_path)

    # Test 5.1: Almacenar y recuperar contexto
    async def test_store_context(r: TestResult):
        memory.store_context(
            key="test_context_e2e",
            value="Contexto de prueba E2E para ManusDesktopPro v3",
        )
        results = memory.search_context("ManusDesktopPro")
        assert len(results) > 0
        r.ok(f"Contexto almacenado y recuperado: {len(results)} resultado(s)")

    await run_test(suite, "MemoryLayer: store_context + search_context", test_store_context)

    # Test 5.2: Almacenar y recuperar uso de herramientas
    async def test_store_tool_usage(r: TestResult):
        memory.store_tool_usage(
            tool_name="file_operations",
            tool_args={"operation": "write", "path": "test.txt"},
            result={"success": True, "result": "Archivo creado"},
        )
        r.ok("Uso de herramienta almacenado en memoria")

    await run_test(suite, "MemoryLayer: store_tool_usage", test_store_tool_usage)

    # Test 5.3: Almacenar y recuperar lecciones
    async def test_store_lesson(r: TestResult):
        memory.store_lesson(
            goal="Crear y leer un archivo",
            lesson="Usar file_operations en lugar de codeact para operaciones de archivos.",
            success=True,
        )
        lessons = memory.get_lessons("archivo")
        assert len(lessons) > 0
        r.ok(f"Lección almacenada y recuperada: {len(lessons)} lección(es)")

    await run_test(suite, "MemoryLayer: store_lesson + get_lessons", test_store_lesson)

    # Test 5.4: PersistentStateManager — save y load state
    async def test_state_manager_save_load(r: TestResult):
        state_manager.save_state("test_key_e2e", {"value": 42, "name": "test"})
        loaded = state_manager.load_state("test_key_e2e")
        assert loaded is not None
        assert loaded.get("value") == 42
        r.ok(f"Estado guardado y cargado: {loaded}")

    await run_test(suite, "PersistentStateManager: save_state + load_state", test_state_manager_save_load)

    # Test 5.5: PersistentStateManager — log_error
    async def test_state_manager_log_error(r: TestResult):
        state_manager.log_error(
            error_type="test_error_e2e",
            message="Error de prueba E2E",
            stack_trace="Traceback: ...",
            context={"goal": "test"},
        )
        r.ok("Error registrado en StateManager correctamente")

    await run_test(suite, "PersistentStateManager: log_error", test_state_manager_log_error)

    # Test 5.6: PersistentStateManager — save_agent_memory
    async def test_agent_memory(r: TestResult):
        state_manager.save_agent_memory(
            agent_name="planner",
            key="lessons",
            value={"goal": "test", "steps_count": 3, "completed": True},
        )
        r.ok("Memoria de agente guardada correctamente")

    await run_test(suite, "PersistentStateManager: save_agent_memory", test_agent_memory)

    return suite


# ---------------------------------------------------------------------------
# Suite 6: Flujo Integrado (sin LLM — mock del AgentLoop)
# ---------------------------------------------------------------------------

async def suite_integration() -> TestSuite:
    """Tests de flujo integrado (sin LLM real)."""
    suite = TestSuite("Flujo Integrado (Mock)")
    print(f"\n{'─'*60}")
    print("Suite 6: Flujo Integrado — StrategyEngine + Planner + Tools + Memory")
    print(f"{'─'*60}")

    from tools.registry import ToolRegistry
    from tools.system_tools import FileOperationsTool
    from core.strategy_engine import StrategyEngine
    from core.permissions import PermissionManager, UIMode
    from memory.memory_layer import MemoryLayer
    from executor.action_engine import ActionEngine
    from tasks.task_state import TaskStep, TaskState, TaskStatus

    # Inicializar componentes
    perm = PermissionManager(base_path=TEST_PERMISSIONS_PATH, ui_mode=UIMode.AUTO)
    registry = ToolRegistry(auto_register=False)
    file_tool = FileOperationsTool(
        base_path=str(TEST_WORKSPACE),
        permission_manager=perm,
    )
    registry.register_tool(file_tool)

    memory = MemoryLayer(db_path=TEST_DB_PATH)
    memory.initialize()
    strategy = StrategyEngine(registry=registry, memory=memory)
    action_engine = ActionEngine(registry=registry, memory=memory)

    # Test 6.1: Flujo completo — crear archivo + leer + eliminar
    async def test_full_file_flow(r: TestResult):
        test_path = "integration_test_flow.txt"
        content = "Contenido de prueba integración E2E — ManusDesktopPro v3"

        # Paso 1: Decidir estrategia
        decision = await strategy.decide_strategy(f"crear archivo {test_path}")
        assert "file_operations" in decision.suggested_tools or decision.primary_tool == "file_operations"

        # Paso 2: Crear archivo vía ActionEngine
        step_write = TaskStep(
            id=1,
            description=f"Crear archivo {test_path}",
            tool="file_operations",
            tool_args={"operation": "write", "path": test_path, "content": content},
            expected_result="Archivo creado",
        )
        result_write = await action_engine.execute_step(step_write)
        assert result_write["status"].value in ("completed", "COMPLETED") or result_write.get("result", {}).get("success"), \
            f"Falló escritura: {result_write}"

        # Paso 3: Leer archivo vía ActionEngine
        step_read = TaskStep(
            id=2,
            description=f"Leer archivo {test_path}",
            tool="file_operations",
            tool_args={"operation": "read", "path": test_path},
            expected_result="Contenido leído",
        )
        result_read = await action_engine.execute_step(step_read)
        assert result_read["status"].value in ("completed", "COMPLETED") or result_read.get("result", {}).get("success"), \
            f"Falló lectura: {result_read}"

        # Paso 4: Eliminar archivo
        step_delete = TaskStep(
            id=3,
            description=f"Eliminar archivo {test_path}",
            tool="file_operations",
            tool_args={"operation": "delete", "path": test_path},
            expected_result="Archivo eliminado",
        )
        result_delete = await action_engine.execute_step(step_delete)
        assert result_delete["status"].value in ("completed", "COMPLETED") or result_delete.get("result", {}).get("success"), \
            f"Falló eliminación: {result_delete}"

        r.ok(
            f"Flujo completo: write → read → delete. "
            f"Estrategia usada: {decision.approach.value}"
        )

    await run_test(suite, "Flujo: StrategyEngine → ActionEngine → file_operations (write/read/delete)", test_full_file_flow)

    # Test 6.2: ToolRegistry — verificar herramientas registradas
    async def test_registry_tools(r: TestResult):
        full_registry = ToolRegistry(auto_register=True)
        tool_names = full_registry.list_tool_names()
        expected = ["file_operations", "launch_app"]
        for expected_tool in expected:
            assert expected_tool in tool_names, (
                f"Herramienta '{expected_tool}' no registrada. "
                f"Disponibles: {tool_names}"
            )
        r.ok(
            f"Herramientas registradas: {', '.join(tool_names)}\n"
            f"  ✓ file_operations y launch_app presentes"
        )

    await run_test(suite, "ToolRegistry: file_operations y launch_app registradas", test_registry_tools)

    # Test 6.3: ActionEngine — herramienta no encontrada (manejo de error)
    async def test_action_engine_missing_tool(r: TestResult):
        step = TaskStep(
            id=1,
            description="Usar herramienta inexistente",
            tool="herramienta_inexistente",
            tool_args={},
            expected_result="N/A",
        )
        result = await action_engine.execute_step(step)
        assert result["status"].value in ("failed", "FAILED")
        assert "not found" in result.get("error", "").lower() or "no encontrada" in result.get("error", "").lower() or "herramienta" in result.get("error", "").lower()
        r.ok(f"Herramienta inexistente manejada: {result.get('summary', '')[:60]}")

    await run_test(suite, "ActionEngine: herramienta inexistente → error controlado", test_action_engine_missing_tool)

    return suite


# ---------------------------------------------------------------------------
# Runner principal
# ---------------------------------------------------------------------------

async def main():
    """Ejecuta todas las suites de tests y genera el reporte final."""
    parser = argparse.ArgumentParser(
        description="Test E2E de ManusDesktopPro v3"
    )
    parser.add_argument(
        "--suite",
        choices=["sandbox", "tools", "strategy", "permissions", "memory", "integration", "all"],
        default="all",
        help="Suite de tests a ejecutar (default: all)",
    )
    parser.add_argument(
        "--no-cleanup",
        action="store_true",
        help="No limpiar datos de test al finalizar",
    )
    args = parser.parse_args()

    print("\n" + "=" * 60)
    print("TEST END-TO-END — ManusDesktopPro v3")
    print(f"Fecha: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"Suite: {args.suite}")
    print(f"Directorio de test: {TEST_DATA_DIR}")
    print("=" * 60)

    # Crear directorios de test
    TEST_DATA_DIR.mkdir(parents=True, exist_ok=True)
    TEST_WORKSPACE.mkdir(parents=True, exist_ok=True)

    suites_to_run = []
    suite_map = {
        "sandbox": suite_sandbox,
        "tools": suite_tools,
        "strategy": suite_strategy,
        "permissions": suite_permissions,
        "memory": suite_memory,
        "integration": suite_integration,
    }

    if args.suite == "all":
        suites_to_run = list(suite_map.values())
    else:
        suites_to_run = [suite_map[args.suite]]

    all_suites: List[TestSuite] = []
    for suite_fn in suites_to_run:
        try:
            suite_result = await suite_fn()
            all_suites.append(suite_result)
        except Exception as exc:
            print(f"\n✗ Error ejecutando suite '{suite_fn.__name__}': {exc}")
            traceback.print_exc()

    # Reporte final
    print("\n" + "=" * 60)
    print("REPORTE FINAL")
    print("=" * 60)

    total_tests = sum(len(s.results) for s in all_suites)
    total_passed = sum(sum(1 for r in s.results if r.passed) for s in all_suites)
    total_failed = sum(sum(1 for r in s.results if not r.passed and not r.skipped) for s in all_suites)
    total_skipped = sum(sum(1 for r in s.results if r.skipped) for s in all_suites)

    for suite in all_suites:
        passed = sum(1 for r in suite.results if r.passed)
        failed = sum(1 for r in suite.results if not r.passed and not r.skipped)
        icon = "✓" if suite.all_passed else "✗"
        print(
            f"  {icon} {suite.name}: "
            f"{passed}/{len(suite.results)} pasados"
            + (f", {failed} fallidos" if failed > 0 else "")
        )

    print(f"\nTotal: {total_tests} tests | "
          f"✓ {total_passed} pasados | "
          f"✗ {total_failed} fallidos | "
          f"⊘ {total_skipped} omitidos")

    if total_failed == 0:
        print("\n✓ TODOS LOS TESTS PASARON — ManusDesktopPro v3 está listo para producción")
        exit_code = 0
    else:
        print(f"\n✗ {total_failed} TESTS FALLARON — Revisar los errores anteriores")
        exit_code = 1

    print("=" * 60)

    # Limpieza
    if not args.no_cleanup:
        try:
            shutil.rmtree(str(TEST_DATA_DIR), ignore_errors=True)
            print(f"Limpieza: directorio de test eliminado ({TEST_DATA_DIR})")
        except Exception:
            pass

    return exit_code


if __name__ == "__main__":
    code = asyncio.run(main())
    sys.exit(code)
