@echo off
cd /d "%~dp0"
python -B -c "import threading,webbrowser,runpy; threading.Timer(1.5,webbrowser.open,args=['http://127.0.0.1:8790/']).start(); runpy.run_path('bot.py',run_name='__main__')"
pause
