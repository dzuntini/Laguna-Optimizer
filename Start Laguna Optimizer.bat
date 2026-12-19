@echo off
rem Starts the optimizer with whichever Python is installed.
set "APP=%~dp0laguna_optimiseur.pyw"
where pyw >nul 2>&1 && (start "" pyw "%APP%" & exit /b)
if exist "%LOCALAPPDATA%\Python\bin\pythonw.exe" (start "" "%LOCALAPPDATA%\Python\bin\pythonw.exe" "%APP%" & exit /b)
for /d %%P in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%P\pythonw.exe" (start "" "%%P\pythonw.exe" "%APP%" & exit /b)
where pythonw >nul 2>&1 && (start "" pythonw "%APP%" & exit /b)
echo Python was not found on this computer.
echo Install it from https://www.python.org/downloads/ (tick "Add python.exe to PATH"), then run this file again.
pause
