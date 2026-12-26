@echo off
setlocal
cd /d "%~dp0"
py -3.12 -m venv .venv
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe make_english.py
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -m unittest discover -s . -q
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm --onefile --windowed --name krite-account-manager --icon assets\krite.ico --add-data "assets;assets" --collect-data customtkinter app.py
if errorlevel 1 exit /b 1
.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm --onefile --windowed --name krite-account-manager-en --icon assets\krite.ico --add-data "assets;assets" --collect-data customtkinter app_en.py
if errorlevel 1 exit /b 1
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" installer.iss
exit /b %errorlevel%

