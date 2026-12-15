@echo off
rem Start the mobile backend on this computer.
rem The phone talks to http://<this-PC-LAN-IP>:8000
cd /d "%~dp0"
py -m uvicorn main:app --host 0.0.0.0 --port 8000
