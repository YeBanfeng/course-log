@echo off
cd /d "%~dp0"
echo Starting USB serial bridge on COM12...
python serial_bridge.py --port COM12 --url http://127.0.0.1:8787/api/state
pause
