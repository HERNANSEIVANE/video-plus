@echo off
rem Arranca el servidor de "Video Plus" (127.0.0.1:8780) en segundo plano, sin ventana.
rem Si ya esta corriendo, no hace nada. Lo que pasa queda en servidor\local\servidor.log
netstat -ano | findstr /R /C:"127.0.0.1:8780 .*LISTENING" >nul && (echo Video Plus ya esta corriendo. & ping -n 4 127.0.0.1 >nul & exit /b)
cd /d "%~dp0servidor"
start "" pythonw.exe -X utf8 servidor.py
echo Video Plus iniciado en http://127.0.0.1:8780
ping -n 4 127.0.0.1 >nul
