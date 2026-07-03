"""
SandboxManager — Motor de Ejecución Multi-Runtime
==================================================
Orquesta sandboxes dinámicos para diferentes sistemas operativos:
  - LINUX   : Docker (imagen personalizada con caché de paquetes)
  - ANDROID : ADB real + Android Emulator (visión/QR) + fallback simulado
  - WINDOWS : QEMU/KVM si está disponible, fallback explícito y seguro
  - MAC     : QEMU/KVM si está disponible, fallback explícito y seguro
  - HOST    : Sistema real con PermissionManager (modo host)

Mejoras v5 (Iteración 5):
  - Nombres de contenedores Docker únicos con UUID (sin colisiones).
  - Caché de paquetes Docker: instalación condicional (solo si no están).
  - Imagen Docker personalizada recomendada con dependencias pre-instaladas.
  - Android: integración con emulador AVD + captura de pantalla + lectura QR.
  - Windows/Mac: detección real de QEMU/KVM con fallback explícito y documentado.
  - get_runtime(): análisis de tareas mejorado con palabras clave extendidas.
  - Manejo robusto de timeouts en todos los runtimes.
  - Limpieza automática de contenedores/procesos al destruir el sandbox.
  - Rutas configurables vía variables de entorno (sin hardcoding).
"""

import os
import json
import subprocess
import shutil
import asyncio
import time
import uuid
import tempfile
from typing import Optional, Dict, Any, List, Set
from enum import Enum
from pathlib import Path

# Importación condicional del PermissionManager para evitar imports circulares
try:
    from core.permissions import PermissionManager, PermissionStatus
except ImportError:
    try:
        from core.permissions import PermissionManager, PermissionStatus
    except ImportError:
        PermissionManager = None
        PermissionStatus = None


# ---------------------------------------------------------------------------
# Configuración global (configurable vía variables de entorno)
# ---------------------------------------------------------------------------
def _get_data_path() -> str:
    """Devuelve la ruta de datos configurable, sin hardcoding."""
    return os.environ.get(
        "MANUS_DATA_PATH",
        os.path.join(str(Path.home()), "ManusDesktopPro", "data"),
    )


def _get_workspace_path() -> str:
    """Devuelve la ruta del workspace configurable, sin hardcoding."""
    return os.environ.get(
        "MANUS_WORKSPACE_PATH",
        os.path.join(str(Path.home()), "ManusDesktopPro", "workspace"),
    )


# ---------------------------------------------------------------------------
# Imagen Docker personalizada (recomendada para producción)
# Configurable vía env vars para evitar conflictos de nombres en CI/CD
# ---------------------------------------------------------------------------
DOCKER_IMAGE_DEFAULT = os.environ.get("MANUS_DOCKER_BASE_IMAGE", "python:3.11-slim")
DOCKER_IMAGE_CUSTOM = os.environ.get("MANUS_DOCKER_IMAGE", "manus-sandbox:latest")

# Paquetes que se instalan en el contenedor Docker (si no usa imagen personalizada)
DOCKER_PACKAGES = ["requests", "pandas", "numpy", "pillow", "qrcode", "pyzbar"]

# Dockerfile embebido para construir la imagen personalizada
DOCKERFILE_CONTENT = """FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends \\
    libzbar0 libzbar-dev \\
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir requests pandas numpy pillow qrcode pyzbar
WORKDIR /workspace
"""

# ---------------------------------------------------------------------------
# Timeouts por runtime (segundos) — configurables vía env vars
# ---------------------------------------------------------------------------
TIMEOUT_LINUX = int(os.environ.get("SANDBOX_TIMEOUT_LINUX", "120"))
TIMEOUT_ANDROID = int(os.environ.get("SANDBOX_TIMEOUT_ANDROID", "90"))
TIMEOUT_WINDOWS = int(os.environ.get("SANDBOX_TIMEOUT_WINDOWS", "180"))
TIMEOUT_MAC = int(os.environ.get("SANDBOX_TIMEOUT_MAC", "180"))
TIMEOUT_HOST = int(os.environ.get("SANDBOX_TIMEOUT_HOST", "60"))


class RuntimeType(str, Enum):
    LINUX = "linux"      # Docker / Firecracker
    ANDROID = "android"  # AOSP / Emulator / ADB
    WINDOWS = "windows"  # QEMU/KVM o fallback
    MAC = "mac"          # QEMU/KVM o fallback
    HOST = "host"        # Sistema real (con permisos)


class SandboxManager:
    """
    Motor de ejecución multi-runtime completamente robusto.

    Características v5:
    - Nombres de contenedores únicos (UUID) para evitar colisiones.
    - Instalación condicional de paquetes en Docker (caché inteligente).
    - Soporte real para Android Emulator (AVD) con visión y QR.
    - Windows/Mac con detección QEMU/KVM y fallback explícito documentado.
    - Análisis de tareas mejorado en get_runtime().
    - Timeouts configurables por runtime.
    - Limpieza automática garantizada (cleanup()).
    - Rutas 100 % configurables vía variables de entorno.
    """

    def __init__(
        self,
        host_mode: bool = False,
        workspace_path: Optional[str] = None,
        permission_manager: Optional[Any] = None,
    ):
        self.host_mode = host_mode
        self.workspace_path = os.path.abspath(
            workspace_path or _get_workspace_path()
        )
        self.permission_manager = permission_manager
        self.active_runtimes: Dict[RuntimeType, Dict[str, Any]] = {}
        # Conjunto de paquetes ya instalados en el contenedor Docker activo
        self._docker_installed_packages: Set[str] = set()
        self._setup_workspace()

    # ------------------------------------------------------------------
    # Configuración del workspace
    # ------------------------------------------------------------------
    def _setup_workspace(self):
        """Crea el directorio de workspace si no existe."""
        os.makedirs(self.workspace_path, exist_ok=True)
        print(f"SandboxManager: Workspace en {self.workspace_path}")

    # ------------------------------------------------------------------
    # Selección de runtime
    # ------------------------------------------------------------------
    async def get_runtime(self, task_description: str) -> RuntimeType:
        """
        Selecciona el runtime óptimo basándose en el análisis de la tarea.
        Palabras clave extendidas para mayor precisión.
        """
        desc = task_description.lower()

        # Android / Mobile
        android_keywords = {
            "android", "mobile", "apk", "qr", "phone", "adb",
            "play store", "emulator", "avd", "dalvik", "smali",
            "android studio", "gradle", "kotlin", "java android",
            "leer qr", "escanear qr", "código qr", "qr code",
            "captura android", "screenshot android",
        }
        if any(kw in desc for kw in android_keywords):
            return RuntimeType.ANDROID

        # Windows
        windows_keywords = {
            "windows", ".exe", "powershell", "ms office", "win32",
            "dotnet", ".net", "registry", "regedit", "cmd.exe",
            "batch script", "wscript", "msiexec", "winreg",
            "windows api", "visual studio", "c# ", "vbscript",
        }
        if any(kw in desc for kw in windows_keywords):
            return RuntimeType.WINDOWS

        # Mac / macOS
        mac_keywords = {
            "mac", "macos", "dmg", "safari", "xcode", "brew",
            "apple", "osx", "os x", "homebrew", "swift",
            "objective-c", "cocoa", "app bundle", ".app",
        }
        if any(kw in desc for kw in mac_keywords):
            return RuntimeType.MAC

        # Host mode (si está habilitado)
        if self.host_mode:
            return RuntimeType.HOST

        # Por defecto: Linux (Docker)
        return RuntimeType.LINUX

    # ------------------------------------------------------------------
    # Ejecución principal
    # ------------------------------------------------------------------
    async def execute(
        self,
        code: str,
        task_description: str,
        language: str = "python",
    ) -> Dict[str, Any]:
        """
        Ejecuta código en el sandbox dinámicamente seleccionado.
        """
        runtime_type = await self.get_runtime(task_description)
        print(f"SandboxManager: Enrutando tarea al runtime '{runtime_type.value}'...")

        if runtime_type == RuntimeType.HOST:
            return await self._execute_on_host(code, language)

        await self._ensure_runtime_initialized(runtime_type)
        return await self._execute_in_sandbox(runtime_type, code, language)

    # ------------------------------------------------------------------
    # Inicialización de runtimes
    # ------------------------------------------------------------------
    async def _ensure_runtime_initialized(self, runtime_type: RuntimeType):
        """Inicializa el runtime si no está activo o si el contenedor murió."""
        if runtime_type in self.active_runtimes:
            # Verificar si el contenedor Linux sigue vivo
            if runtime_type == RuntimeType.LINUX:
                container_id = self.active_runtimes[runtime_type].get("id", "")
                if container_id and self._is_docker_running(container_id):
                    return  # Contenedor activo, no reinicializar
                print(
                    f"SandboxManager: Contenedor '{container_id}' no está activo. "
                    "Re-inicializando..."
                )
                del self.active_runtimes[runtime_type]
            else:
                return  # Otros runtimes no necesitan verificación de salud

        print(f"SandboxManager: Inicializando runtime '{runtime_type.value}'...")

        try:
            if runtime_type == RuntimeType.LINUX:
                await self._init_linux_runtime()
            elif runtime_type == RuntimeType.ANDROID:
                await self._init_android_runtime()
            elif runtime_type == RuntimeType.WINDOWS:
                await self._init_windows_runtime()
            elif runtime_type == RuntimeType.MAC:
                await self._init_mac_runtime()
        except Exception as exc:
            print(
                f"SandboxManager: Error inicializando '{runtime_type.value}': {exc}. "
                "Usando fallback simulado."
            )
            self.active_runtimes[runtime_type] = {
                "type": "simulated",
                "id": f"{runtime_type.value}_fallback",
                "error": str(exc),
            }

    # ------------------------------------------------------------------
    # Linux Runtime (Docker)
    # ------------------------------------------------------------------
    async def _init_linux_runtime(self):
        """
        Inicializa un contenedor Docker Linux con nombre único (UUID).
        Usa imagen personalizada si está disponible, o construye una.
        Instala paquetes solo si no están ya presentes (caché inteligente).
        """
        if not shutil.which("docker"):
            raise RuntimeError("Docker no está instalado en el sistema.")

        # Nombre único con UUID para evitar colisiones
        container_name = f"manus_linux_{uuid.uuid4().hex[:12]}"

        # Determinar qué imagen usar
        image = await self._get_docker_image()

        # Lanzar contenedor en background
        proc = await asyncio.create_subprocess_exec(
            "docker", "run", "-d",
            "--name", container_name,
            "--memory", "512m",
            "--cpus", "1.0",
            "-v", f"{self.workspace_path}:/workspace",
            "-w", "/workspace",
            image,
            "tail", "-f", "/dev/null",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=30)

        if proc.returncode != 0:
            raise RuntimeError(
                f"No se pudo lanzar el contenedor Docker: {stderr.decode().strip()}"
            )

        self.active_runtimes[RuntimeType.LINUX] = {
            "type": "docker",
            "id": container_name,
            "image": image,
        }
        self._docker_installed_packages = set()

        # Si la imagen es la base (no la personalizada), instalar paquetes
        if image == DOCKER_IMAGE_DEFAULT:
            await self._ensure_docker_packages(container_name)

        print(f"SandboxManager: Contenedor Linux '{container_name}' listo (imagen: {image}).")

    async def _get_docker_image(self) -> str:
        """
        Devuelve la imagen Docker a usar.
        Prefiere la imagen personalizada si existe, si no usa la base.
        """
        # Verificar si la imagen personalizada existe
        check = await asyncio.create_subprocess_exec(
            "docker", "image", "inspect", DOCKER_IMAGE_CUSTOM,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await check.wait()
        if check.returncode == 0:
            print(f"SandboxManager: Usando imagen personalizada '{DOCKER_IMAGE_CUSTOM}'.")
            return DOCKER_IMAGE_CUSTOM

        # Intentar construir la imagen personalizada
        print(
            f"SandboxManager: Imagen '{DOCKER_IMAGE_CUSTOM}' no encontrada. "
            "Intentando construir..."
        )
        try:
            await self._build_custom_docker_image()
            return DOCKER_IMAGE_CUSTOM
        except Exception as exc:
            print(
                f"SandboxManager: No se pudo construir imagen personalizada: {exc}. "
                f"Usando '{DOCKER_IMAGE_DEFAULT}'."
            )
            return DOCKER_IMAGE_DEFAULT

    async def _build_custom_docker_image(self):
        """Construye la imagen Docker personalizada con dependencias pre-instaladas."""
        build_dir = tempfile.mkdtemp(prefix="manus_docker_build_")
        dockerfile_path = os.path.join(build_dir, "Dockerfile")
        try:
            with open(dockerfile_path, "w") as f:
                f.write(DOCKERFILE_CONTENT)

            proc = await asyncio.create_subprocess_exec(
                "docker", "build", "-t", DOCKER_IMAGE_CUSTOM, build_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stderr = await asyncio.wait_for(proc.communicate(), timeout=300)
            if proc.returncode != 0:
                raise RuntimeError(
                    f"docker build falló: {stderr.decode().strip()[:300]}"
                )
            print(f"SandboxManager: Imagen '{DOCKER_IMAGE_CUSTOM}' construida exitosamente.")
        finally:
            shutil.rmtree(build_dir, ignore_errors=True)

    async def _ensure_docker_packages(self, container_id: str):
        """
        Instala paquetes en el contenedor Docker solo si no están ya instalados.
        Implementa caché inteligente para evitar reinstalaciones.
        """
        packages_to_install = [
            p for p in DOCKER_PACKAGES
            if p not in self._docker_installed_packages
        ]
        if not packages_to_install:
            return

        print(
            f"SandboxManager: Instalando paquetes en Docker: {packages_to_install}..."
        )
        proc = await asyncio.create_subprocess_exec(
            "docker", "exec", container_id,
            "pip", "install", "--quiet", "--no-cache-dir", *packages_to_install,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
        if proc.returncode == 0:
            self._docker_installed_packages.update(packages_to_install)
            print("SandboxManager: Paquetes instalados correctamente.")
        else:
            print(
                f"SandboxManager: Advertencia — algunos paquetes no se instalaron: "
                f"{stderr.decode().strip()[:200]}"
            )

    def _is_docker_running(self, container_id: str) -> bool:
        """Verifica si un contenedor Docker está activo."""
        try:
            result = subprocess.run(
                ["docker", "inspect", "-f", "{{.State.Running}}", container_id],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return result.stdout.strip() == "true"
        except Exception:
            return False

    # ------------------------------------------------------------------
    # Android Runtime (ADB + Emulator + Visión/QR)
    # ------------------------------------------------------------------
    async def _init_android_runtime(self):
        """
        Inicializa el runtime Android.
        Prioridad: dispositivo ADB real → emulador AVD → simulación.
        """
        # 1. Buscar dispositivo ADB real
        if shutil.which("adb"):
            device = await self._find_adb_device()
            if device:
                self.active_runtimes[RuntimeType.ANDROID] = {
                    "type": "adb",
                    "id": device,
                    "vision": True,
                }
                print(f"SandboxManager: Conectado a dispositivo ADB '{device}'.")
                return

            # 2. Intentar lanzar emulador AVD
            avd = await self._find_avd_emulator()
            if avd:
                self.active_runtimes[RuntimeType.ANDROID] = {
                    "type": "emulator",
                    "id": avd,
                    "vision": True,
                }
                print(f"SandboxManager: Emulador AVD '{avd}' activo.")
                return

        # 3. Fallback simulado (documentado)
        print(
            "SandboxManager: No se encontró dispositivo Android ni emulador AVD. "
            "Usando simulación. Para habilitar Android real:\n"
            "  - Conecta un dispositivo con ADB habilitado, o\n"
            "  - Crea un AVD con: avdmanager create avd -n manus_avd "
            "-k 'system-images;android-30;google_apis;x86_64'"
        )
        self.active_runtimes[RuntimeType.ANDROID] = {
            "type": "simulated",
            "id": "android_sim",
            "vision": False,
        }

    async def _find_adb_device(self) -> Optional[str]:
        """Busca un dispositivo ADB conectado y listo."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "adb", "devices",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
            lines = stdout.decode().splitlines()
            for line in lines[1:]:
                parts = line.strip().split()
                if len(parts) >= 2 and parts[1] == "device":
                    return parts[0]
        except Exception:
            pass
        return None

    async def _find_avd_emulator(self) -> Optional[str]:
        """
        Busca un emulador AVD en ejecución o intenta lanzar uno.
        Devuelve el ID del dispositivo ADB si tiene éxito.
        """
        if not shutil.which("emulator"):
            return None

        # Verificar si ya hay un emulador corriendo
        device = await self._find_adb_device()
        if device and device.startswith("emulator-"):
            return device

        # Intentar lanzar el primer AVD disponible
        try:
            proc = await asyncio.create_subprocess_exec(
                "emulator", "-list-avds",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=10)
            avds = [line.strip() for line in stdout.decode().splitlines() if line.strip()]
            if not avds:
                return None

            avd_name = avds[0]
            print(f"SandboxManager: Lanzando emulador AVD '{avd_name}'...")
            # Lanzar emulador en background (no esperar)
            subprocess.Popen(
                ["emulator", "-avd", avd_name, "-no-window", "-no-audio"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            # Esperar a que el dispositivo esté listo (máx. 60 segundos)
            for _ in range(12):
                await asyncio.sleep(5)
                device = await self._find_adb_device()
                if device:
                    return device
        except Exception as exc:
            print(f"SandboxManager: Error lanzando emulador AVD: {exc}")
        return None

    async def _android_screenshot(self, device_id: str) -> Optional[bytes]:
        """Captura la pantalla del dispositivo Android y devuelve los bytes PNG."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "adb", "-s", device_id, "exec-out", "screencap", "-p",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=15)
            return stdout if stdout else None
        except Exception as exc:
            print(f"SandboxManager: Error capturando pantalla Android: {exc}")
            return None

    async def _android_read_qr(self, device_id: str) -> Optional[str]:
        """
        Captura la pantalla del dispositivo Android y decodifica el código QR visible.
        Requiere: pillow, pyzbar (instalados en el host).
        """
        screenshot_bytes = await self._android_screenshot(device_id)
        if not screenshot_bytes:
            return None
        try:
            from PIL import Image
            from pyzbar.pyzbar import decode
            import io

            img = Image.open(io.BytesIO(screenshot_bytes))
            decoded = decode(img)
            if decoded:
                return decoded[0].data.decode("utf-8")
        except ImportError:
            print(
                "SandboxManager: Para leer QR instala: pip install pillow pyzbar"
            )
        except Exception as exc:
            print(f"SandboxManager: Error decodificando QR: {exc}")
        return None

    # ------------------------------------------------------------------
    # Windows Runtime (QEMU/KVM o fallback)
    # ------------------------------------------------------------------
    async def _init_windows_runtime(self):
        """
        Inicializa el runtime Windows.
        Detecta QEMU/KVM real; si no está disponible, documenta el fallback.
        """
        qemu_available = shutil.which("qemu-system-x86_64") is not None
        kvm_available = os.path.exists("/dev/kvm")

        if qemu_available and kvm_available:
            windows_iso = os.environ.get("WINDOWS_ISO_PATH", "")
            if windows_iso and os.path.exists(windows_iso):
                self.active_runtimes[RuntimeType.WINDOWS] = {
                    "type": "qemu",
                    "id": "windows_qemu",
                    "iso": windows_iso,
                    "ready": False,
                }
                print(
                    f"SandboxManager: QEMU/KVM + ISO Windows detectados. "
                    f"Configura WINDOWS_SSH_HOST/PORT para ejecución remota."
                )
            else:
                self.active_runtimes[RuntimeType.WINDOWS] = {
                    "type": "qemu_no_iso",
                    "id": "windows_qemu_no_iso",
                    "reason": "QEMU disponible pero sin ISO Windows (configura WINDOWS_ISO_PATH).",
                }
                print(
                    "SandboxManager: QEMU disponible pero sin ISO Windows. "
                    "Configura WINDOWS_ISO_PATH. Usando fallback simulado."
                )
        else:
            missing = []
            if not qemu_available:
                missing.append("qemu-system-x86_64 (apt install qemu-system-x86)")
            if not kvm_available:
                missing.append("/dev/kvm (habilita virtualización en BIOS/UEFI)")
            reason = f"Falta: {', '.join(missing)}"
            print(
                f"SandboxManager: Runtime Windows no disponible. {reason}.\n"
                "  Fallback: Las tareas Windows se ejecutarán en modo simulado con advertencia."
            )
            self.active_runtimes[RuntimeType.WINDOWS] = {
                "type": "simulated",
                "id": "windows_sim",
                "reason": reason,
            }

    # ------------------------------------------------------------------
    # Mac Runtime (QEMU/KVM o fallback)
    # ------------------------------------------------------------------
    async def _init_mac_runtime(self):
        """
        Inicializa el runtime macOS.
        Detecta OSX-KVM/QEMU; si no está disponible, documenta el fallback.
        """
        qemu_available = shutil.which("qemu-system-x86_64") is not None
        osx_kvm_path = os.environ.get("OSX_KVM_PATH", "")
        osx_kvm_available = bool(osx_kvm_path) and os.path.isdir(osx_kvm_path)

        if qemu_available and osx_kvm_available:
            print(
                f"SandboxManager: OSX-KVM detectado en '{osx_kvm_path}'. "
                "Configura MAC_SSH_HOST/PORT para ejecución remota."
            )
            self.active_runtimes[RuntimeType.MAC] = {
                "type": "osx_kvm",
                "id": "mac_osx_kvm",
                "path": osx_kvm_path,
                "ready": False,
            }
        else:
            missing = []
            if not qemu_available:
                missing.append("qemu-system-x86_64")
            if not osx_kvm_available:
                missing.append(
                    "OSX-KVM (configura OSX_KVM_PATH con la ruta del repo "
                    "https://github.com/kholia/OSX-KVM)"
                )
            reason = f"Falta: {', '.join(missing)}"
            print(
                f"SandboxManager: Runtime macOS no disponible. {reason}.\n"
                "  Fallback: Las tareas macOS se ejecutarán en modo simulado con advertencia."
            )
            self.active_runtimes[RuntimeType.MAC] = {
                "type": "simulated",
                "id": "mac_sim",
                "reason": reason,
            }

    # ------------------------------------------------------------------
    # Ejecución en sandbox
    # ------------------------------------------------------------------
    async def _execute_in_sandbox(
        self,
        runtime: RuntimeType,
        code: str,
        language: str,
    ) -> Dict[str, Any]:
        """Ejecuta código en el sandbox del runtime especificado."""
        info = self.active_runtimes.get(runtime)
        if not info:
            return {
                "success": False,
                "error": f"Runtime '{runtime.value}' no inicializado.",
                "output": "",
            }

        print(
            f"SandboxManager: Ejecutando {language} en "
            f"'{runtime.value}' ({info['type']})..."
        )

        if info["type"] == "docker":
            return await self._exec_docker(info["id"], code, language)

        elif info["type"] in ("adb", "emulator"):
            return await self._exec_android(info["id"], code, language, info)

        elif info["type"] in ("qemu", "osx_kvm"):
            return await self._exec_qemu(info, code, language, runtime)

        # Fallback simulado (Windows/Mac sin QEMU, Android sin ADB)
        return self._exec_simulated(runtime, info, code)

    async def _exec_docker(
        self, container_id: str, code: str, language: str
    ) -> Dict[str, Any]:
        """Ejecuta código dentro del contenedor Docker Linux."""
        script_name = f"sandbox_{uuid.uuid4().hex[:8]}.py"
        script_path = os.path.join(self.workspace_path, script_name)

        try:
            with open(script_path, "w", encoding="utf-8") as f:
                f.write(code)

            cmd = ["docker", "exec", container_id, "python3", f"/workspace/{script_name}"]
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(), timeout=TIMEOUT_LINUX
                )
                return {
                    "status": "completed" if proc.returncode == 0 else "failed",
                    "output": stdout.decode(errors="replace"),
                    "error": stderr.decode(errors="replace"),
                    "success": proc.returncode == 0,
                    "runtime": "linux_docker",
                }
            except asyncio.TimeoutError:
                try:
                    proc.kill()
                except Exception:
                    pass
                return {
                    "status": "failed",
                    "output": "",
                    "error": f"Timeout ({TIMEOUT_LINUX}s) en ejecución Docker.",
                    "success": False,
                    "runtime": "linux_docker",
                }
        except Exception as exc:
            return {
                "status": "failed",
                "output": "",
                "error": str(exc),
                "success": False,
                "runtime": "linux_docker",
            }
        finally:
            # Limpiar script temporal
            if os.path.exists(script_path):
                try:
                    os.remove(script_path)
                except Exception:
                    pass

    async def _exec_android(
        self,
        device_id: str,
        code: str,
        language: str,
        info: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Ejecuta código/comandos en el dispositivo Android vía ADB.
        Soporta: shell commands, captura de pantalla, lectura de QR.
        """
        # Detectar si es una tarea de visión/QR
        code_lower = code.lower()
        if any(kw in code_lower for kw in ["screenshot", "captura", "qr", "vision", "screen"]):
            # Tarea de visión: capturar pantalla
            screenshot = await self._android_screenshot(device_id)
            if screenshot:
                # Guardar captura
                screenshot_path = os.path.join(
                    self.workspace_path, f"android_screen_{uuid.uuid4().hex[:8]}.png"
                )
                with open(screenshot_path, "wb") as f:
                    f.write(screenshot)
                result_msg = f"Captura guardada en: {screenshot_path}"

                # Si es tarea de QR, intentar decodificar
                if "qr" in code_lower:
                    qr_data = await self._android_read_qr(device_id)
                    if qr_data:
                        result_msg += f"\nQR decodificado: {qr_data}"
                    else:
                        result_msg += "\nNo se encontró código QR en la pantalla."

                return {
                    "status": "completed",
                    "output": result_msg,
                    "error": "",
                    "success": True,
                    "runtime": "android_adb",
                    "screenshot_path": screenshot_path,
                }

        # Ejecución de shell command en Android
        try:
            proc = await asyncio.create_subprocess_exec(
                "adb", "-s", device_id, "shell", code,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(), timeout=TIMEOUT_ANDROID
                )
                return {
                    "status": "completed" if proc.returncode == 0 else "failed",
                    "output": stdout.decode(errors="replace"),
                    "error": stderr.decode(errors="replace"),
                    "success": proc.returncode == 0,
                    "runtime": "android_adb",
                }
            except asyncio.TimeoutError:
                try:
                    proc.kill()
                except Exception:
                    pass
                return {
                    "status": "failed",
                    "output": "",
                    "error": f"Timeout ({TIMEOUT_ANDROID}s) en ADB.",
                    "success": False,
                    "runtime": "android_adb",
                }
        except Exception as exc:
            return {
                "status": "failed",
                "output": "",
                "error": str(exc),
                "success": False,
                "runtime": "android_adb",
            }

    async def _exec_qemu(
        self,
        info: Dict[str, Any],
        code: str,
        language: str,
        runtime: RuntimeType,
    ) -> Dict[str, Any]:
        """
        Ejecuta código en una VM QEMU/KVM vía SSH (si está configurada).
        Requiere: WINDOWS_SSH_HOST, WINDOWS_SSH_PORT, WINDOWS_SSH_USER (o MAC_*)
        """
        prefix = "WINDOWS" if runtime == RuntimeType.WINDOWS else "MAC"
        ssh_host = os.environ.get(f"{prefix}_SSH_HOST", "")
        ssh_port = os.environ.get(f"{prefix}_SSH_PORT", "22")
        ssh_user = os.environ.get(f"{prefix}_SSH_USER", "user")
        ssh_key = os.environ.get(f"{prefix}_SSH_KEY", "")

        if not ssh_host:
            return self._exec_simulated(
                runtime,
                info,
                code,
                reason=(
                    f"VM {runtime.value} no tiene SSH configurado. "
                    f"Configura {prefix}_SSH_HOST para ejecución real."
                ),
            )

        # Ejecutar vía SSH
        try:
            ssh_cmd = ["ssh"]
            if ssh_key:
                ssh_cmd += ["-i", ssh_key]
            ssh_cmd += [
                "-p", ssh_port,
                "-o", "StrictHostKeyChecking=no",
                "-o", "ConnectTimeout=10",
                f"{ssh_user}@{ssh_host}",
                f"python3 -c {repr(code)}",
            ]
            proc = await asyncio.create_subprocess_exec(
                *ssh_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            timeout = TIMEOUT_WINDOWS if runtime == RuntimeType.WINDOWS else TIMEOUT_MAC
            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(), timeout=timeout
                )
                return {
                    "status": "completed" if proc.returncode == 0 else "failed",
                    "output": stdout.decode(errors="replace"),
                    "error": stderr.decode(errors="replace"),
                    "success": proc.returncode == 0,
                    "runtime": f"{runtime.value}_qemu_ssh",
                }
            except asyncio.TimeoutError:
                try:
                    proc.kill()
                except Exception:
                    pass
                return {
                    "status": "failed",
                    "output": "",
                    "error": f"Timeout ({timeout}s) en SSH a VM {runtime.value}.",
                    "success": False,
                    "runtime": f"{runtime.value}_qemu_ssh",
                }
        except Exception as exc:
            return {
                "status": "failed",
                "output": "",
                "error": str(exc),
                "success": False,
                "runtime": f"{runtime.value}_qemu_ssh",
            }

    def _exec_simulated(
        self,
        runtime: RuntimeType,
        info: Dict[str, Any],
        code: str,
        reason: str = "",
    ) -> Dict[str, Any]:
        """
        Fallback simulado con advertencia explícita.
        Documenta claramente que la ejecución es simulada y cómo habilitarla.
        """
        reason_text = reason or info.get("reason", "Runtime no disponible en este entorno.")
        warning = (
            f"[ADVERTENCIA: EJECUCIÓN SIMULADA — {runtime.value.upper()}]\n"
            f"Razón: {reason_text}\n"
            f"El código NO fue ejecutado realmente en {runtime.value}.\n"
            f"Código recibido ({len(code)} chars):\n"
            f"{code[:200]}{'...' if len(code) > 200 else ''}"
        )
        print(f"SandboxManager: {warning}")
        return {
            "status": "simulated",
            "output": warning,
            "error": "",
            "success": True,  # No falla el flujo, pero advierte
            "runtime": f"{runtime.value}_simulated",
            "simulated": True,
        }

    # ------------------------------------------------------------------
    # Ejecución en host
    # ------------------------------------------------------------------
    async def _execute_on_host(self, code: str, language: str) -> Dict[str, Any]:
        """Ejecuta código directamente en el sistema host con permiso del usuario."""
        description = f"Ejecutar código {language} en el sistema host."

        # Solicitar permiso si hay PermissionManager disponible
        if self.permission_manager:
            try:
                granted = await self.permission_manager.request_user_permission(
                    "code_execution", "host_system", description
                )
                if not granted:
                    return {
                        "status": "denied",
                        "output": "",
                        "error": "Permiso denegado por el usuario para ejecución en host.",
                        "success": False,
                        "runtime": "host",
                    }
            except Exception as exc:
                print(f"SandboxManager: Error en PermissionManager: {exc}. Denegando.")
                return {
                    "status": "denied",
                    "output": "",
                    "error": f"Error en PermissionManager: {exc}",
                    "success": False,
                    "runtime": "host",
                }

        script_path = None
        try:
            if language == "python":
                script_path = os.path.join(
                    self.workspace_path, f"host_script_{uuid.uuid4().hex[:8]}.py"
                )
                with open(script_path, "w", encoding="utf-8") as f:
                    f.write(code)
                cmd = ["python3", script_path]
            elif language in ("bash", "sh"):
                cmd = ["bash", "-c", code]
            else:
                return {
                    "status": "failed",
                    "output": "",
                    "error": f"Lenguaje no soportado en host: {language}",
                    "success": False,
                    "runtime": "host",
                }

            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self.workspace_path,
            )
            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(), timeout=TIMEOUT_HOST
                )
                return {
                    "status": "completed" if proc.returncode == 0 else "failed",
                    "output": stdout.decode(errors="replace"),
                    "error": stderr.decode(errors="replace"),
                    "success": proc.returncode == 0,
                    "runtime": "host",
                }
            except asyncio.TimeoutError:
                try:
                    proc.kill()
                except Exception:
                    pass
                return {
                    "status": "failed",
                    "output": "",
                    "error": f"Timeout ({TIMEOUT_HOST}s) en ejecución host.",
                    "success": False,
                    "runtime": "host",
                }
        except Exception as exc:
            return {
                "status": "failed",
                "output": "",
                "error": str(exc),
                "success": False,
                "runtime": "host",
            }
        finally:
            if script_path and os.path.exists(script_path):
                try:
                    os.remove(script_path)
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Limpieza
    # ------------------------------------------------------------------
    async def cleanup(self):
        """
        Destruye todos los runtimes activos y limpia recursos.
        Garantiza que no queden contenedores Docker huérfanos.
        """
        print("SandboxManager: Iniciando limpieza de runtimes...")
        for runtime, info in list(self.active_runtimes.items()):
            try:
                if info.get("type") == "docker":
                    container_id = info.get("id", "")
                    if container_id:
                        subprocess.run(
                            ["docker", "rm", "-f", container_id],
                            capture_output=True,
                            timeout=15,
                        )
                        print(
                            f"SandboxManager: Contenedor Docker '{container_id}' eliminado."
                        )
                elif info.get("type") in ("adb", "emulator"):
                    print(
                        f"SandboxManager: Desconectando runtime Android "
                        f"'{info.get('id', '')}'."
                    )
            except Exception as exc:
                print(
                    f"SandboxManager: Error limpiando runtime '{runtime.value}': {exc}"
                )

        self.active_runtimes.clear()
        self._docker_installed_packages.clear()
        print("SandboxManager: Limpieza completada.")

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------
    def get_runtime_status(self) -> Dict[str, Any]:
        """Devuelve el estado actual de todos los runtimes activos."""
        return {
            runtime.value: {
                "type": info.get("type"),
                "id": info.get("id"),
                "active": True,
            }
            for runtime, info in self.active_runtimes.items()
        }

    def summary(self) -> str:
        """Devuelve un resumen legible del estado del SandboxManager."""
        lines = [
            f"SandboxManager — Workspace: {self.workspace_path}",
            f"  Host mode: {self.host_mode}",
            f"  Runtimes activos: {len(self.active_runtimes)}",
        ]
        for rt, info in self.active_runtimes.items():
            lines.append(f"  - {rt.value}: {info.get('type')} ({info.get('id')})")
        return "\n".join(lines)
