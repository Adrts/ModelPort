@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul && pythonw -c "import tkinter, sys; assert sys.version_info >= (3, 10)" >nul 2>nul && (pythonw -m modelport & exit /b)
where python >nul 2>nul && python -c "import tkinter, sys; assert sys.version_info >= (3, 10)" >nul 2>nul && (python -m modelport & exit /b)
where pyw >nul 2>nul && pyw -3 -c "import tkinter, sys; assert sys.version_info >= (3, 10)" >nul 2>nul && (pyw -3 -m modelport & exit /b)
where py >nul 2>nul && py -3 -c "import tkinter, sys; assert sys.version_info >= (3, 10)" >nul 2>nul && (py -3 -m modelport & exit /b)
echo [ModelPort] Python 3 with Tkinter was not found. Install Python 3.10+ from https://www.python.org/
exit /b 1
