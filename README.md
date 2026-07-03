# ManusDesktopPro v3 — Agente Autónomo Local-First

Agente autónomo de escritorio 100 % local, sin dependencias de OpenAI ni servicios en la nube.
Potenciado por LangGraph, Ollama y herramientas nativas del sistema operativo.

---

## Arquitectura

```
Usuario (Chainlit UI / CLI)
           │
        AgentLoop
           │
    TaskDivider (SmolLM3)
           │
    LangGraph Flow
    ┌──────┴──────┐
 Planner       Executor
(Qwen3-4B)   (Qwen3-4B)
    └──────┬──────┘
         Critic
       (Gemma3-4B)
           │
    CorrectionEngine
           │
    PersistentStateManager
      (SQLite + MemoryLayer)
           │
    StrategyEngine ←→ ToolRegistry
    (Heurísticas + LLM)
           │
    ┌──────┼──────┬──────────┐
 launch_app  file_ops  browser  http_request
```

---

## Modelos Ollama

| Agente    | Modelo       | Rol                                      |
|-----------|--------------|------------------------------------------|
| Planner   | `qwen3:4b`   | Planificación y orquestación             |
| Executor  | `qwen3:4b`   | Escritura y ejecución de código          |
| Critic    | `gemma3:4b`  | Verificación, crítica y corrección       |
| Router    | `smollm3:3b` | Clasificación y división de tareas       |

---

## Novedades v3 — Iteración 5

### Sandbox Multi-Runtime robusto
- **Linux**: Docker con imagen personalizada (`manus-sandbox:latest`), nombres UUID únicos, caché de paquetes.
- **Android**: ADB real + Android Emulator (AVD) con captura de pantalla y lectura de QR. Fallback simulado si no hay emulador.
- **Windows/Mac**: Detección real de QEMU/KVM. Fallback explícito y documentado si no está disponible.
- **HOST**: Ejecución directa en el sistema con `PermissionManager`.
- Timeouts configurables por runtime vía variables de entorno.
- Limpieza automática garantizada (`cleanup()`).

### Integración estratégica StrategyEngine + Planner
- **Heurísticas locales** (sin LLM) para detección rápida de `launch_app` y `file_operations`.
- El Planner consulta al StrategyEngine antes de generar el plan.
- `enrich_plan_with_tools()`: enriquece pasos del plan con herramientas específicas.
- `_validate_and_fix_tools()`: corrige herramientas inválidas en el plan.

### Test E2E completo
- `test_full_manus_desktop.py`: 6 suites, 40+ casos de prueba.
- Cubre: Sandbox, file_operations, launch_app, StrategyEngine, Planner, Permisos, Memoria.
- Sin LLM real (modo mock para CI/CD).
- Limpieza automática de datos de test.

### Portabilidad total
- **Sin rutas hardcodeadas** en ningún archivo Python.
- Todas las rutas usan `Path.home()` como base o variables de entorno.
- Imagen Docker configurable vía `MANUS_DOCKER_IMAGE`.

---

## Instalación

```bash
# 1. Clonar el repositorio
git clone <repo> && cd ManusDesktopPro_v3

# 2. Copiar y configurar variables de entorno
cp .env.example .env
# Editar .env según tu sistema

# 3. Instalar dependencias
pip install -r requirements.txt

# 4. Instalar Ollama y descargar modelos
ollama pull qwen3:4b
ollama pull gemma3:4b
ollama pull smollm3:3b

# 5. Instalar Playwright
playwright install chromium

# 6. (Opcional) Construir imagen Docker personalizada
docker build -t manus-sandbox:latest -f- . <<'EOF'
FROM python:3.11-slim
RUN apt-get update && apt-get install -y libzbar0 libzbar-dev && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir requests pandas numpy pillow qrcode pyzbar
WORKDIR /workspace
EOF

# 7. Iniciar la UI
chainlit run ui/app.py --port 8000
```

---

## Variables de Entorno

| Variable                  | Descripción                                      | Por defecto                          |
|---------------------------|--------------------------------------------------|--------------------------------------|
| `OLLAMA_HOST`             | URL del servidor Ollama                          | `http://localhost:11434`             |
| `MANUS_DATA_PATH`         | Directorio de datos (permisos, estado, memoria)  | `~/ManusDesktopPro/data`             |
| `MANUS_WORKSPACE_PATH`    | Directorio de trabajo del agente                 | `~/ManusDesktopPro/workspace`        |
| `MANUS_MEMORY_DB`         | Ruta de la base de datos de memoria SQLite       | `~/ManusDesktopPro/data/memory.db`   |
| `MANUS_DOCKER_IMAGE`      | Imagen Docker personalizada para sandbox Linux   | `manus-sandbox:latest`               |
| `MANUS_DOCKER_BASE_IMAGE` | Imagen Docker base (fallback)                    | `python:3.11-slim`                   |
| `SANDBOX_TIMEOUT_LINUX`   | Timeout sandbox Linux (segundos)                 | `120`                                |
| `SANDBOX_TIMEOUT_ANDROID` | Timeout sandbox Android (segundos)               | `90`                                 |
| `SANDBOX_TIMEOUT_WINDOWS` | Timeout sandbox Windows (segundos)               | `180`                                |
| `SANDBOX_TIMEOUT_MAC`     | Timeout sandbox Mac (segundos)                   | `180`                                |
| `SANDBOX_TIMEOUT_HOST`    | Timeout ejecución en HOST (segundos)             | `60`                                 |
| `HOST_MODE`               | Habilitar herramientas locales                   | `false`                              |
| `NGROK_AUTH_TOKEN`        | Token de autenticación de ngrok                  | (vacío)                              |
| `COLAB_API_URL`           | URL de la API de offload a Colab                 | (vacío)                              |
| `COLAB_API_KEY`           | Clave de la API de Colab                         | (vacío)                              |
| `CHAINLIT_PORT`           | Puerto de la UI Chainlit                         | `8000`                               |
| `MANUS_TEST_DATA`         | Directorio para datos temporales de tests        | `./test_data_e2e`                    |

---

## Comandos de Chat

| Comando    | Descripción                              |
|------------|------------------------------------------|
| `/help`    | Muestra la ayuda                         |
| `/memory`  | Historial de memoria por agente          |
| `/audit`   | Audit log de permisos                    |
| `/errors`  | Errores recientes                        |
| `/models`  | Modelos activos                          |
| `/clear`   | Limpia la memoria de todos los agentes   |
| `/status`  | Estado del sistema                       |

---

## Tests

```bash
# Ejecutar todos los tests E2E
python test_full_manus_desktop.py

# Ejecutar una suite específica
python test_full_manus_desktop.py --suite sandbox
python test_full_manus_desktop.py --suite tools
python test_full_manus_desktop.py --suite strategy
python test_full_manus_desktop.py --suite permissions
python test_full_manus_desktop.py --suite memory
python test_full_manus_desktop.py --suite integration

# Mantener datos de test para inspección
python test_full_manus_desktop.py --no-cleanup
```

---

## Estructura del Proyecto

```
ManusDesktopPro_v3/
├── core/
│   ├── agent_loop.py          # Bucle principal del agente (LangGraph)
│   ├── correction_engine.py   # Autocorrección con Critic (Gemma3-4B)
│   ├── langgraph_flow.py      # Flujo LangGraph con TaskDivider integrado
│   ├── multi_agent_system.py  # Sistema multi-agente con modelos específicos
│   ├── ollama_client.py       # Cliente Ollama con mapa de agentes
│   ├── permissions.py         # Gestor de permisos (CLI/Chainlit/Auto) — portable
│   ├── reflection.py          # Sistema de reflexión
│   └── strategy_engine.py     # ⭐ v5: Motor de estrategia con heurísticas locales
├── planner/
│   ├── task_divider.py        # División inteligente de tareas (SmolLM3)
│   ├── task_planner.py        # ⭐ v5: Planner con integración StrategyEngine
│   └── task_router.py         # Router de tareas
├── memory/
│   ├── memory_layer.py        # ⭐ v5: Memoria SQLite portable + store_context/lesson
│   └── state_manager.py       # ⭐ v5: Estado persistente portable (SQLite)
├── tools/
│   ├── base.py                # Interfaz base de herramientas (Pydantic)
│   ├── browser_tool.py        # Automatización del navegador (Playwright)
│   ├── file_reader.py         # Lector de archivos
│   ├── http_request.py        # Peticiones HTTP
│   ├── launch_app.py          # Lanzador de aplicaciones locales
│   ├── python_interpreter.py  # Intérprete Python
│   ├── registry.py            # Registro de herramientas (auto-registro)
│   └── system_tools.py        # ⭐ v5: FileOperations con base_dir portable
├── sandbox/
│   ├── ngrok_colab.py         # Túneles ngrok + offload a Colab
│   └── sandbox_manager.py     # ⭐ v5: Multi-Runtime robusto (Linux/Android/Win/Mac/Host)
├── executor/
│   ├── action_engine.py       # Motor de acciones
│   ├── code_executor.py       # Ejecutor de código
│   └── codeact_executor.py    # Ejecutor CodeAct
├── tasks/
│   ├── task_manager.py        # Gestor de tareas
│   └── task_state.py          # Estado de tareas
├── ui/
│   ├── app.py                 # ⭐ v5: Chainlit UI con DATA_PATH portable
│   ├── cli.py                 # Interfaz CLI
│   └── terminal_stream.py     # Terminal en vivo vía WebSocket
├── browser/
│   └── browser_automation.py  # Automatización de navegador
├── .chainlit/
│   └── config.toml            # Configuración de Chainlit
├── .env.example               # ⭐ v5: Variables de entorno completas y portables
├── requirements.txt           # Dependencias (sin OpenAI)
├── test_full_manus_desktop.py # ⭐ v5: Test E2E completo (6 suites, 40+ casos)
├── test_browser_phase1.py     # Tests de automatización del navegador
└── README.md                  # Este archivo
```

---

## Licencia

MIT License — Uso libre para proyectos personales y comerciales.
