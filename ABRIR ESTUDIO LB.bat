@echo off
chcp 65001 >nul
setlocal EnableExtensions
title Estudio LB - Tablero Local (Puerto 8510)
cd /d "%~dp0"

echo.
echo =======================================================
echo   ESTUDIO LB - RADAR Y PRODUCCION INSTAGRAM (100%% LOCAL)
echo   Servidor: http://localhost:8510
echo =======================================================
echo.

set "PY_EXE="
if exist "C:\Users\kevin\AppData\Local\Programs\Python\Python313\python.exe" (
    set "PY_EXE=C:\Users\kevin\AppData\Local\Programs\Python\Python313\python.exe"
)
if not defined PY_EXE (
    for /f "delims=" %%I in ('where python 2^>nul') do (
        echo %%I | findstr /i "WindowsApps" >nul
        if errorlevel 1 (
            if not defined PY_EXE set "PY_EXE=%%I"
        )
    )
)
if not defined PY_EXE goto :NO_PYTHON

echo [OK] Python: %PY_EXE%

"%PY_EXE%" -u -c "import importlib.util as u, sys; ok = bool(u.find_spec('fastapi') and u.find_spec('uvicorn') and (u.find_spec('python_multipart') or u.find_spec('multipart'))); sys.exit(0 if ok else 1)"
if errorlevel 1 goto :INSTALL_DEPS
goto :CHECK_PORT

:NO_PYTHON
echo [ERROR] Python no encontrado en el PATH ni en Python313.
echo Instala Python 3.11+ desde https://www.python.org y volve a intentar.
pause
exit /b 1

:INSTALL_DEPS
echo [INFO] Instalando dependencias web faltantes...
"%PY_EXE%" -m pip install fastapi "uvicorn[standard]" python-multipart
if errorlevel 1 (
    echo [ERROR] No se pudieron instalar las dependencias web.
    pause
    exit /b 1
)

:CHECK_PORT
"%PY_EXE%" -u -c "import urllib.request, sys; r=urllib.request.urlopen('http://127.0.0.1:8510/api/health', timeout=0.25); sys.exit(0 if r.status==200 else 1)" >nul 2>nul
if not errorlevel 1 goto :ALREADY_RUNNING

echo [OK] Iniciando servidor local... ^(Cerra esta ventana o presiona Ctrl+C para detener^)
echo.
if not defined ESTUDIO_LB_AUTO_OPEN set "ESTUDIO_LB_AUTO_OPEN=1"
set "ESTUDIO_LB_PORT=8510"
set "PYTHONUNBUFFERED=1"
"%PY_EXE%" -u -m uvicorn estudio_web.server:app --host 127.0.0.1 --port 8510 --log-level info
set "EXIT_CODE=%errorlevel%"
echo.
if not "%EXIT_CODE%"=="0" (
    echo [ERROR] El servidor termino con codigo %EXIT_CODE%. Revisa el mensaje de arriba.
)
pause
exit /b %EXIT_CODE%

:ALREADY_RUNNING
echo [OK] Estudio LB ya estaba corriendo en http://localhost:8510
echo [OK] Abriendo el navegador...
start "" "http://localhost:8510"
timeout /t 2 /nobreak >nul
exit /b 0
