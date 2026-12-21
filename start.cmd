@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul && (start "" pythonw -m modelport & exit /b 0)
where python >nul 2>nul && (start "" python -m modelport & exit /b 0)
where pyw >nul 2>nul && (start "" pyw -3 -m modelport & exit /b 0)
where py >nul 2>nul && (start "" py -3 -m modelport & exit /b 0)
echo [ModelPort] Python 3 with Tkinter was not found. Install Python 3.10+ from https://www.python.org/
exit /b 1
