# Guía de Compartición del Clipeador Financiero 🚀

Para compartir esta herramienta con una persona que no sabe de programación, existen dos caminos. A continuación, te explico el paso a paso para el método actual y te propongo una solución automatizada para que sea aún más fácil.

---

## Opción 1: Método Actual (Carpeta Compartida)
Dado que el ejecutable actual llama al script de Python externo, el usuario receptor necesita tener Python y las dependencias instaladas.

### Paso a paso para el destinatario:
1. **Instalar Python:**
   - Descargar e instalar [Python 3.10 o superior](https://www.python.org/downloads/) para Windows.
   - > [!IMPORTANT]
     > Durante la instalación, debe marcar la casilla **"Add Python to PATH"** (Agregar Python al PATH).

2. **Instalar FFmpeg y yt-dlp:**
   - Para que Windows reconozca estos comandos, deben descargarse y agregarse a las Variables de Entorno del sistema. *(Este paso suele ser el más complejo para un no programador)*.

3. **Descargar la carpeta del proyecto:**
   - Debes enviarle la carpeta completa (puedes comprimirla en un archivo `.zip`), la cual debe incluir:
     - El archivo `Clipeador_Financiero_Pro_GUI.exe`
     - El archivo `Clipeador_Financiero_Pro.py`
     - Las carpetas `config`, `assets`, `scripts`

4. **Instalar dependencias:**
   - El usuario debe abrir la terminal de Windows en esa carpeta y ejecutar:
     ```bash
     pip install -r requirements.txt
     ```

5. **Configurar la API Key:**
   - Debe editar el archivo `config/.env` con su propia clave de Gemini.

6. **Ejecutar:**
   - Hacer doble clic en `Clipeador_Financiero_Pro_GUI.exe`.

---

## Opción 2: Carpeta Portable Autocontenida (Recomendada)
Para evitar que la otra persona tenga que instalar Python, librerías, FFmpeg o yt-dlp, podemos empaquetar todo en una **carpeta portable ZIP**. El usuario final solo tendrá que descomprimir y hacer doble clic.

### Cómo lo estructuraremos:
```text
Clipeador_Financiero/
  ├── Clipeador_Financiero_Pro_GUI.exe   # GUI con todo el código de Python compilado adentro (sin dependencias de Python externas)
  ├── ffmpeg.exe                         # Binario incluido para que Windows lo use directamente
  ├── ffprobe.exe                        # Binario incluido
  ├── yt-dlp.exe                         # Binario incluido
  ├── config/
  │    └── .env                          # Para que coloque su GEMINI_API_KEY
  └── assets/                            # Fondos, logos y video de cierre
```

### Ventajas de la Opción 2:
* **Cero instalaciones**: El destinatario no necesita instalar Python, ni ejecutar comandos en la terminal (`pip install`).
* **FFmpeg y yt-dlp incluidos**: Los ejecutables auxiliares se colocan en la misma carpeta y el programa los detecta automáticamente sin configurar variables de entorno en Windows.
* **Privacidad**: El código de Python queda empaquetado y protegido dentro del ejecutable.
