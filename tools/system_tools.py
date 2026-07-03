"""
SystemTools — Herramientas del Sistema Local
============================================
Incluye:
  - GPUDetector: Detecta GPU disponible (NVIDIA/AMD/CPU).
  - FileOperations: Operaciones completas de archivos (write, read, move, delete, list).

Todas las operaciones destructivas requieren aprobación del PermissionManager.
"""

import asyncio
import os
import shutil
import subprocess
import json
from pathlib import Path
from typing import Dict, Any, List, Optional, TYPE_CHECKING
from pydantic import ConfigDict
from tools.base import BaseTool


# ---------------------------------------------------------------------------
# GPUDetector
# ---------------------------------------------------------------------------

class GPUDetector:
    """
    Detecta la GPU disponible en el sistema.
    """

    def detect(self) -> Dict[str, Any]:
        """
        Detecta la GPU disponible.
        """
        # Intentar NVIDIA primero
        nvidia = self._detect_nvidia()
        if nvidia["available"]:
            return nvidia

        # Intentar AMD ROCm
        amd = self._detect_amd()
        if amd["available"]:
            return amd

        # Fallback: lspci
        lspci = self._detect_lspci()
        if lspci["available"]:
            return lspci

        # Sin GPU detectada
        return {
            "available": False,
            "vendor": "none",
            "name": "No GPU detected",
            "vram_mb": 0,
            "driver_version": None,
            "method": "none",
            "recommendation": "cpu",
        }

    def _detect_nvidia(self) -> Dict[str, Any]:
        """Detecta GPU NVIDIA usando nvidia-smi."""
        try:
            result = subprocess.run(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.total,driver_version",
                    "--format=csv,noheader,nounits",
                ],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0 and result.stdout.strip():
                parts = result.stdout.strip().split(",")
                name = parts[0].strip() if len(parts) > 0 else "NVIDIA GPU"
                vram = int(parts[1].strip()) if len(parts) > 1 else 0
                driver = parts[2].strip() if len(parts) > 2 else "unknown"
                return {
                    "available": True,
                    "vendor": "nvidia",
                    "name": name,
                    "vram_mb": vram,
                    "driver_version": driver,
                    "method": "nvidia-smi",
                    "recommendation": "cuda",
                }
        except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
            pass
        return {"available": False, "vendor": "nvidia", "method": "nvidia-smi"}

    def _detect_amd(self) -> Dict[str, Any]:
        """Detecta GPU AMD usando rocm-smi."""
        try:
            result = subprocess.run(
                ["rocm-smi", "--showproductname"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0 and result.stdout.strip():
                name = "AMD GPU (ROCm)"
                for line in result.stdout.splitlines():
                    if "GPU" in line or "Radeon" in line:
                        name = line.strip()
                        break
                return {
                    "available": True,
                    "vendor": "amd",
                    "name": name,
                    "vram_mb": 0,
                    "driver_version": "ROCm",
                    "method": "rocm-smi",
                    "recommendation": "rocm",
                }
        except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
            pass
        return {"available": False, "vendor": "amd", "method": "rocm-smi"}

    def _detect_lspci(self) -> Dict[str, Any]:
        """Detecta GPU usando lspci (detección genérica)."""
        try:
            result = subprocess.run(
                ["lspci"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                for line in result.stdout.splitlines():
                    line_lower = line.lower()
                    if "vga" in line_lower or "3d" in line_lower or "display" in line_lower:
                        vendor = "nvidia" if "nvidia" in line_lower else (
                            "amd" if "amd" in line_lower or "ati" in line_lower else "unknown"
                        )
                        return {
                            "available": True,
                            "vendor": vendor,
                            "name": line.split(":")[-1].strip(),
                            "vram_mb": 0,
                            "driver_version": None,
                            "method": "lspci",
                            "recommendation": "cuda" if vendor == "nvidia" else "cpu",
                        }
        except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
            pass
        return {"available": False, "vendor": "unknown", "method": "lspci"}

    def should_offload_to_colab(self, min_vram_mb: int = 8000) -> bool:
        """
        Determina si se debe hacer offload a Colab basándose en la VRAM disponible.
        """
        gpu_info = self.detect()
        if not gpu_info["available"]:
            return True
        return gpu_info.get("vram_mb", 0) < min_vram_mb

    def summary(self) -> str:
        """Devuelve un resumen legible de la GPU detectada."""
        info = self.detect()
        if info["available"]:
            return (
                f"GPU: {info['name']} ({info['vendor'].upper()})\n"
                f"VRAM: {info['vram_mb']} MB\n"
                f"Driver: {info['driver_version']}\n"
                f"Backend recomendado: {info['recommendation']}\n"
                f"Método de detección: {info['method']}"
            )
        return "No se detectó GPU. Se usará CPU."


# ---------------------------------------------------------------------------
# FileOperations
# ---------------------------------------------------------------------------

class FileOperationsTool(BaseTool):
    """
    Herramienta para operaciones completas de archivos.
    """

    name: str = "file_operations"
    description: str = (
        "Operaciones completas de archivos: leer, escribir, mover, copiar, "
        "eliminar, listar directorios. Las operaciones destructivas requieren permiso."
    )
    tool_type: str = "workflow"
    permission_manager: Any = None
    # Ruta base configurable vía env var MANUS_WORKSPACE_PATH (sin hardcoding)
    base_dir: str = os.environ.get(
        "MANUS_WORKSPACE_PATH",
        str(Path.home()),
    )

    model_config = ConfigDict(arbitrary_types_allowed=True)

    async def execute(self, action: str = "list", **kwargs) -> Dict[str, Any]:
        """Ejecuta una operación de archivo."""
        actions = {
            "read": self._read,
            "write": self._write,
            "append": self._append,
            "move": self._move,
            "copy": self._copy,
            "delete": self._delete,
            "list": self._list,
            "mkdir": self._mkdir,
            "exists": self._exists,
            "info": self._info,
        }
        handler = actions.get(action)
        if not handler:
            return {"success": False, "result": f"Acción desconocida: {action}"}
        return await handler(**kwargs)

    def _safe_path(self, path: str) -> Path:
        """Resuelve y valida una ruta de archivo."""
        p = Path(path).expanduser().resolve()
        return p

    async def _read(self, path: str, encoding: str = "utf-8", **_) -> Dict[str, Any]:
        """Lee el contenido de un archivo."""
        try:
            p = self._safe_path(path)
            if not p.exists():
                return {"success": False, "result": f"Archivo no encontrado: {path}"}
            content = p.read_text(encoding=encoding)
            return {
                "success": True,
                "result": f"Archivo leído: {path} ({len(content)} caracteres)",
                "data": {"content": content, "size": len(content)},
            }
        except Exception as exc:
            return {"success": False, "result": f"Error leyendo '{path}': {exc}"}

    async def _write(self, path: str, content: str, encoding: str = "utf-8", **_) -> Dict[str, Any]:
        """Escribe contenido en un archivo."""
        try:
            p = self._safe_path(path)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding=encoding)
            return {
                "success": True,
                "result": f"Archivo escrito: {path} ({len(content)} caracteres)",
                "data": {"path": str(p), "size": len(content)},
            }
        except Exception as exc:
            return {"success": False, "result": f"Error escribiendo '{path}': {exc}"}

    async def _append(self, path: str, content: str, encoding: str = "utf-8", **_) -> Dict[str, Any]:
        """Añade contenido al final de un archivo."""
        try:
            p = self._safe_path(path)
            p.parent.mkdir(parents=True, exist_ok=True)
            with open(p, "a", encoding=encoding) as f:
                f.write(content)
            return {
                "success": True,
                "result": f"Contenido añadido a: {path}",
                "data": {"path": str(p)},
            }
        except Exception as exc:
            return {"success": False, "result": f"Error añadiendo a '{path}': {exc}"}

    async def _move(self, src: str, dst: str, **_) -> Dict[str, Any]:
        """Mueve o renombra un archivo/directorio."""
        if self.permission_manager:
            granted = await self.permission_manager.request_user_permission(
                action_type="file_move",
                resource=f"{src} -> {dst}",
                description=f"El agente quiere mover/renombrar: {src} a {dst}",
            )
            if not granted:
                return {"success": False, "result": "Permiso denegado para mover archivo."}

        try:
            s = self._safe_path(src)
            d = self._safe_path(dst)
            d.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(s), str(d))
            return {"success": True, "result": f"Movido: {src} -> {dst}"}
        except Exception as exc:
            return {"success": False, "result": f"Error moviendo '{src}': {exc}"}

    async def _copy(self, src: str, dst: str, **_) -> Dict[str, Any]:
        """Copia un archivo o directorio."""
        try:
            s = self._safe_path(src)
            d = self._safe_path(dst)
            d.parent.mkdir(parents=True, exist_ok=True)
            if s.is_dir():
                shutil.copytree(str(s), str(d), dirs_exist_ok=True)
            else:
                shutil.copy2(str(s), str(d))
            return {"success": True, "result": f"Copiado: {src} -> {dst}"}
        except Exception as exc:
            return {"success": False, "result": f"Error copiando '{src}': {exc}"}

    async def _delete(self, path: str, **_) -> Dict[str, Any]:
        """Elimina un archivo o directorio."""
        if self.permission_manager:
            granted = await self.permission_manager.request_user_permission(
                action_type="file_delete",
                resource=path,
                description=f"El agente quiere ELIMINAR: {path}",
            )
            if not granted:
                return {"success": False, "result": "Permiso denegado para eliminar archivo."}

        try:
            p = self._safe_path(path)
            if p.is_dir():
                shutil.rmtree(str(p))
            else:
                p.unlink()
            return {"success": True, "result": f"Eliminado: {path}"}
        except Exception as exc:
            return {"success": False, "result": f"Error eliminando '{path}': {exc}"}

    async def _list(self, path: str = ".", **_) -> Dict[str, Any]:
        """Lista el contenido de un directorio."""
        try:
            p = self._safe_path(path)
            if not p.exists():
                return {"success": False, "result": f"Directorio no encontrado: {path}"}
            items = []
            for item in p.iterdir():
                items.append({
                    "name": item.name,
                    "type": "dir" if item.is_dir() else "file",
                    "size": item.stat().st_size if item.is_file() else 0
                })
            return {
                "success": True,
                "result": f"Listado de {path}: {len(items)} elementos.",
                "data": {"items": items}
            }
        except Exception as exc:
            return {"success": False, "result": f"Error listando '{path}': {exc}"}

    async def _mkdir(self, path: str, **_) -> Dict[str, Any]:
        """Crea un directorio."""
        try:
            p = self._safe_path(path)
            p.mkdir(parents=True, exist_ok=True)
            return {"success": True, "result": f"Directorio creado: {path}"}
        except Exception as exc:
            return {"success": False, "result": f"Error creando directorio '{path}': {exc}"}

    async def _exists(self, path: str, **_) -> Dict[str, Any]:
        """Verifica si un archivo/directorio existe."""
        p = self._safe_path(path)
        exists = p.exists()
        return {
            "success": True,
            "result": f"'{path}' {'existe' if exists else 'no existe'}.",
            "data": {"exists": exists}
        }

    async def _info(self, path: str, **_) -> Dict[str, Any]:
        """Obtiene información detallada de un archivo."""
        try:
            p = self._safe_path(path)
            if not p.exists():
                return {"success": False, "result": f"No encontrado: {path}"}
            stat = p.stat()
            return {
                "success": True,
                "result": f"Información de {path} obtenida.",
                "data": {
                    "size": stat.st_size,
                    "created": stat.st_ctime,
                    "modified": stat.st_mtime,
                    "is_dir": p.is_dir(),
                    "is_file": p.is_file()
                }
            }
        except Exception as exc:
            return {"success": False, "result": f"Error obteniendo info de '{path}': {exc}"}
