@echo off
title Servidor SIGMA EMSE
echo [1/3] Creando entorno virtual local...
if not exist venv (
    python -m venv venv
)
echo [2/3] Instalando dependencias...
call venv\Scripts\activate.bat
pip install -r requirements.txt
echo [3/3] Levantando SIGMA EMSE en http://127.0.0.1:8000 ...
start http://127.0.0.1:8000
python manage.py runserver 127.0.0.1:8000
pause