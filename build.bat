@echo off
REM Builds NetSpeed.exe (single file, no console). Requires Python 3.9+ from python.org
python -m pip install --upgrade pyinstaller || goto :err
python -m PyInstaller --noconfirm --onefile --windowed --name NetSpeed app.py || goto :err
echo.
echo Done: dist\NetSpeed.exe
pause
exit /b 0
:err
echo Build failed.
pause
