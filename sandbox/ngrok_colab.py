"""
NgrokColabIntegration — Túneles Reversos y Offload a Colab
===========================================================
Proporciona:
  - NgrokTunnel: Túneles reversos seguros con pyngrok.
  - ColabOffloader: Offload automático de tareas pesadas a Google Colab
    cuando la GPU local es insuficiente.

Uso:
    # Exponer la UI de Chainlit públicamente
    tunnel = NgrokTunnel()
    url = tunnel.start(port=8000)

    # Offload automático si GPU < 8GB VRAM
    offloader = ColabOffloader()
    if offloader.should_offload():
        result = await offloader.run_on_colab(task_code)
"""

import asyncio
import os
import subprocess
import json
from typing import Optional, Dict, Any

from tools.system_tools import GPUDetector


# ---------------------------------------------------------------------------
# NgrokTunnel
# ---------------------------------------------------------------------------

class NgrokTunnel:
    """
    Gestiona túneles reversos seguros con pyngrok.

    Permite exponer servicios locales (Chainlit, API) a través de una URL pública.
    """

    def __init__(self, auth_token: Optional[str] = None):
        self.auth_token = auth_token or os.environ.get("NGROK_AUTH_TOKEN")
        self._tunnel = None
        self._public_url: Optional[str] = None

    def start(self, port: int = 8000, protocol: str = "http") -> Optional[str]:
        """
        Inicia un túnel ngrok para el puerto especificado.

        Args:
            port: Puerto local a exponer.
            protocol: Protocolo ('http' o 'tcp').

        Returns:
            URL pública del túnel o None si falla.
        """
        try:
            from pyngrok import ngrok, conf

            # Configurar auth token si está disponible
            if self.auth_token:
                conf.get_default().auth_token = self.auth_token

            # Cerrar túneles anteriores
            self.stop()

            # Iniciar nuevo túnel
            if protocol == "http":
                self._tunnel = ngrok.connect(port, "http")
            else:
                self._tunnel = ngrok.connect(port, "tcp")

            self._public_url = self._tunnel.public_url
            print(f"NgrokTunnel: Túnel activo → {self._public_url}")
            return self._public_url

        except ImportError:
            print("NgrokTunnel: pyngrok no instalado. Ejecuta: pip install pyngrok")
            return None
        except Exception as exc:
            print(f"NgrokTunnel: Error iniciando túnel: {exc}")
            return None

    def stop(self):
        """Cierra el túnel activo."""
        try:
            from pyngrok import ngrok
            ngrok.kill()
            self._tunnel = None
            self._public_url = None
            print("NgrokTunnel: Túnel cerrado.")
        except Exception:
            pass

    @property
    def url(self) -> Optional[str]:
        """URL pública del túnel activo."""
        return self._public_url

    def is_active(self) -> bool:
        """Verifica si el túnel está activo."""
        return self._tunnel is not None and self._public_url is not None

    def get_status(self) -> Dict[str, Any]:
        """Devuelve el estado del túnel."""
        return {
            "active": self.is_active(),
            "public_url": self._public_url,
            "auth_token_configured": self.auth_token is not None,
        }


# ---------------------------------------------------------------------------
# ColabOffloader
# ---------------------------------------------------------------------------

class ColabOffloader:
    """
    Gestiona el offload automático de tareas pesadas a Google Colab.

    Detecta si la GPU local es insuficiente y redirige la ejecución a Colab
    mediante un notebook pre-configurado o una API REST.

    Estrategias de offload:
    1. ColabCode: Servidor de código en Colab con túnel ngrok.
    2. Colab API: Llamada REST a un notebook de Colab con API habilitada.
    3. Simulación: Modo de desarrollo sin Colab real.
    """

    def __init__(
        self,
        min_vram_mb: int = 8000,
        colab_api_url: Optional[str] = None,
        colab_api_key: Optional[str] = None,
    ):
        self.gpu_detector = GPUDetector()
        self.min_vram_mb = min_vram_mb
        self.colab_api_url = colab_api_url or os.environ.get("COLAB_API_URL")
        self.colab_api_key = colab_api_key or os.environ.get("COLAB_API_KEY")
        self._offload_count = 0

    def should_offload(self) -> bool:
        """
        Determina si se debe hacer offload a Colab.

        Returns:
            True si la GPU local es insuficiente o no está disponible.
        """
        return self.gpu_detector.should_offload_to_colab(self.min_vram_mb)

    async def run_on_colab(
        self,
        task_code: str,
        task_description: str = "",
        timeout: int = 300,
    ) -> Dict[str, Any]:
        """
        Ejecuta código en Google Colab mediante offload.

        Args:
            task_code: Código Python a ejecutar en Colab.
            task_description: Descripción de la tarea para logging.
            timeout: Tiempo máximo de espera en segundos.

        Returns:
            Dict con 'success', 'result', 'output'.
        """
        self._offload_count += 1
        print(f"ColabOffloader: Offload #{self._offload_count} — {task_description[:60]}")

        # Intentar offload real si hay API configurada
        if self.colab_api_url:
            return await self._offload_via_api(task_code, task_description, timeout)

        # Fallback: simulación de offload (para desarrollo)
        return self._simulate_offload(task_code, task_description)

    async def _offload_via_api(
        self,
        task_code: str,
        task_description: str,
        timeout: int,
    ) -> Dict[str, Any]:
        """Envía la tarea a la API de Colab."""
        try:
            import aiohttp

            headers = {"Content-Type": "application/json"}
            if self.colab_api_key:
                headers["Authorization"] = f"Bearer {self.colab_api_key}"

            payload = {
                "code": task_code,
                "description": task_description,
                "timeout": timeout,
            }

            async with aiohttp.ClientSession() as session:
                async with session.post(
                    f"{self.colab_api_url}/execute",
                    json=payload,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=timeout),
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        return {
                            "success": True,
                            "result": data.get("output", ""),
                            "output": data.get("output", ""),
                            "execution_time": data.get("execution_time", 0),
                            "offloaded": True,
                        }
                    else:
                        error = await response.text()
                        return {
                            "success": False,
                            "result": f"Colab API error {response.status}: {error[:200]}",
                            "offloaded": True,
                        }

        except ImportError:
            print("ColabOffloader: aiohttp no instalado. Usando simulación.")
            return self._simulate_offload(task_code, task_description)
        except Exception as exc:
            return {
                "success": False,
                "result": f"Error en offload a Colab: {exc}",
                "offloaded": True,
            }

    def _simulate_offload(
        self, task_code: str, task_description: str
    ) -> Dict[str, Any]:
        """Simula el offload para desarrollo/testing."""
        print(f"ColabOffloader: [SIMULACIÓN] Offload de: {task_description[:60]}")
        return {
            "success": True,
            "result": (
                f"[SIMULACIÓN DE OFFLOAD A COLAB]\n"
                f"Tarea: {task_description}\n"
                f"Código ({len(task_code)} chars) enviado a Colab.\n"
                f"En producción, configura COLAB_API_URL y COLAB_API_KEY."
            ),
            "output": "Simulación completada.",
            "offloaded": True,
            "simulated": True,
        }

    def get_gpu_summary(self) -> str:
        """Devuelve un resumen de la GPU y la recomendación de offload."""
        gpu_info = self.gpu_detector.detect()
        should = self.should_offload()
        return (
            f"{self.gpu_detector.summary()}\n"
            f"Offload a Colab recomendado: {'Sí' if should else 'No'}\n"
            f"VRAM mínima requerida: {self.min_vram_mb} MB\n"
            f"Offloads realizados: {self._offload_count}"
        )


# ---------------------------------------------------------------------------
# Función de conveniencia
# ---------------------------------------------------------------------------

def start_public_ui(port: int = 8000, auth_token: Optional[str] = None) -> Optional[str]:
    """
    Inicia la UI de Chainlit y la expone públicamente con ngrok.

    Args:
        port: Puerto donde corre Chainlit.
        auth_token: Token de autenticación de ngrok (opcional).

    Returns:
        URL pública o None si falla.
    """
    tunnel = NgrokTunnel(auth_token=auth_token)
    url = tunnel.start(port=port)
    if url:
        print(f"\n{'='*60}")
        print(f"ManusDesktopPro disponible públicamente en:")
        print(f"  {url}")
        print(f"{'='*60}\n")
    return url
