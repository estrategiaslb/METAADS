import subprocess
import sys
import os

try:
    sys.stdout.reconfigure(encoding='utf-8')
except:
    pass

def build():
    print("==================================================")
    print("🚀 COMPILADOR DEL CLIPEADOR FINANCIERO GUI")
    print("==================================================")
    
    # 1. Asegurar la instalación de PyInstaller
    print("\n[1/2] Verificando dependencias de compilación...")
    try:
        import PyInstaller
        print("   ✓ PyInstaller ya está instalado.")
    except ImportError:
        print("   Instalando PyInstaller...")
        subprocess.run([sys.executable, "-m", "pip", "install", "pyinstaller"], check=True)

    # 2. Comando de empaquetado
    # --noconfirm: Sobrescribir builds anteriores sin preguntar.
    # --onefile: Empaquetar en un ejecutable único.
    # --windowed: No mostrar consola negra en segundo plano.
    print("\n[2/2] Iniciando compilación de PyInstaller...")
    
    comando = [
        "pyinstaller",
        "--noconfirm",
        "--onefile",
        "--windowed",
        "--name", "Clipeador_Financiero_Pro_GUI",
        "Clipeador_GUI.py"
    ]
    
    try:
        subprocess.run(comando, check=True)
        print("\n🎉 ¡Proceso completado exitosamente!")
        print("--------------------------------------------------")
        print("⭐ Tu ejecutable listo para usar está en:")
        print(f"   📂 {os.path.join(os.getcwd(), 'dist', 'Clipeador_Financiero_Pro_GUI.exe')}")
        print("--------------------------------------------------")
        print("💡 NOTA: Deja el ejecutable en la carpeta raíz del proyecto")
        print("         para que pueda leer y ejecutar 'Clipeador_Financiero_Pro.py' correctamente.")
        print("--------------------------------------------------")
    except subprocess.CalledProcessError as e:
        print(f"\n❌ Error durante la compilación: {e}")
        sys.exit(1)

if __name__ == "__main__":
    build()
