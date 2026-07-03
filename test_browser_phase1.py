import asyncio
import os
from browser.browser_automation import BrowserAutomation
from tools.browser_tool import BrowserTool


async def test_browser_automation():
    """
    Prueba la automatización del navegador con funcionalidades básicas.
    """
    print("=== TEST FASE 1: BROWSER AUTOMATION ===\n")
    
    # Inicializar navegador
    browser = BrowserAutomation(headless=True, screenshots_dir="./test_screenshots")
    
    try:
        # Test 1: Lanzar navegador
        print("Test 1: Lanzando navegador...")
        success = await browser.launch_browser()
        assert success, "Error al lanzar navegador"
        print("✓ Navegador lanzado exitosamente\n")
        
        # Test 2: Crear contexto
        print("Test 2: Creando contexto...")
        success = await browser.create_context()
        assert success, "Error al crear contexto"
        print("✓ Contexto creado exitosamente\n")
        
        # Test 3: Navegar a una URL
        print("Test 3: Navegando a ejemplo.com...")
        success = await browser.navigate_to("https://example.com", wait_until="load")
        assert success, "Error al navegar"
        print(f"✓ Navegación exitosa")
        print(f"  URL: {browser.state.current_url}")
        print(f"  Título: {browser.state.title}\n")
        
        # Test 4: Captura de pantalla
        print("Test 4: Tomando captura de pantalla...")
        screenshot_path = await browser.take_screenshot("example_page")
        assert screenshot_path, "Error al tomar captura"
        print(f"✓ Captura guardada en: {screenshot_path}\n")
        
        # Test 5: Obtener contenido HTML
        print("Test 5: Obteniendo contenido HTML...")
        content = await browser.get_page_content()
        assert content, "Error al obtener contenido"
        print(f"✓ Contenido obtenido ({len(content)} caracteres)\n")
        
        # Test 6: Obtener texto visible
        print("Test 6: Obteniendo texto visible...")
        text = await browser.get_page_text()
        assert text, "Error al obtener texto"
        print(f"✓ Texto obtenido ({len(text)} caracteres)")
        print(f"  Primeros 100 caracteres: {text[:100]}...\n")
        
        # Test 7: Buscar elementos
        print("Test 7: Buscando elementos...")
        elements = await browser.find_elements("h1")
        print(f"✓ Elementos encontrados: {len(elements) if elements else 0}")
        if elements:
            for i, elem in enumerate(elements[:3]):
                print(f"  - {elem}\n")
        
        # Test 8: Obtener captura en base64
        print("Test 8: Obteniendo captura en base64...")
        base64_screenshot = await browser.get_screenshot_base64()
        assert base64_screenshot, "Error al obtener captura en base64"
        print(f"✓ Captura en base64 obtenida ({len(base64_screenshot)} caracteres)\n")
        
        # Test 9: Historial de acciones
        print("Test 9: Verificando historial de acciones...")
        history = browser.get_action_history()
        print(f"✓ Acciones registradas: {len(history)}")
        for action in history:
            print(f"  - {action['action']} ({action['timestamp']})\n")
        
        # Test 10: Estado del navegador
        print("Test 10: Verificando estado del navegador...")
        state = browser.get_state()
        print(f"✓ Estado del navegador:")
        print(f"  URL: {state.current_url}")
        print(f"  Título: {state.title}")
        print(f"  Conectado: {browser.is_connected}\n")
        
        # Test 11: Cerrar navegador
        print("Test 11: Cerrando navegador...")
        success = await browser.close_browser()
        assert success, "Error al cerrar navegador"
        assert not browser.is_connected, "Navegador no se desconectó"
        print("✓ Navegador cerrado exitosamente\n")
        
        print("=== TODOS LOS TESTS PASARON ===\n")
        
    except AssertionError as e:
        print(f"✗ Test fallido: {e}\n")
        return False
    except Exception as e:
        print(f"✗ Error inesperado: {e}\n")
        return False
    finally:
        # Asegurar que el navegador se cierre
        if browser.is_connected:
            await browser.close_browser()
    
    return True


async def test_browser_tool():
    """
    Prueba la integración de la herramienta de navegador con el sistema.
    """
    print("=== TEST HERRAMIENTA DE NAVEGADOR ===\n")
    
    tool = BrowserTool()
    
    try:
        # Test 1: Navegación
        print("Test 1: Navegando con herramienta...")
        result = await tool.execute(action="navigate", url="https://example.com")
        assert result["success"], f"Error: {result.get('error')}"
        print(f"✓ {result['result']}\n")
        
        # Test 2: Captura
        print("Test 2: Tomando captura con herramienta...")
        result = await tool.execute(action="screenshot", filename="tool_test")
        assert result["success"], f"Error: {result.get('error')}"
        print(f"✓ {result['result']}\n")
        
        # Test 3: Obtener texto
        print("Test 3: Obteniendo texto con herramienta...")
        result = await tool.execute(action="get_text")
        assert result["success"], f"Error: {result.get('error')}"
        print(f"✓ {result['result']}\n")
        
        # Test 4: Cerrar
        print("Test 4: Cerrando navegador con herramienta...")
        result = await tool.execute(action="close")
        assert result["success"], f"Error: {result.get('error')}"
        print(f"✓ {result['result']}\n")
        
        print("=== TESTS DE HERRAMIENTA PASARON ===\n")
        
    except AssertionError as e:
        print(f"✗ Test fallido: {e}\n")
        return False
    except Exception as e:
        print(f"✗ Error inesperado: {e}\n")
        return False
    finally:
        # Asegurar limpieza
        try:
            await tool.execute(action="close")
        except:
            pass
    
    return True


async def main():
    """Ejecuta todos los tests."""
    print("\n" + "="*50)
    print("PRUEBAS FASE 1: AUTOMATIZACIÓN DE NAVEGADOR")
    print("="*50 + "\n")
    
    # Verificar que Playwright está instalado
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        print("ERROR: Playwright no está instalado.")
        print("Instala con: pip install playwright")
        print("Luego ejecuta: playwright install")
        return
    
    # Ejecutar tests
    test1_passed = await test_browser_automation()
    print("\n" + "-"*50 + "\n")
    test2_passed = await test_browser_tool()
    
    print("\n" + "="*50)
    if test1_passed and test2_passed:
        print("✓ FASE 1 COMPLETADA EXITOSAMENTE")
    else:
        print("✗ ALGUNOS TESTS FALLARON")
    print("="*50 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
