@echo off
setlocal
set "VS_ROOT=%~dp0"
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $root=$env:VS_ROOT; $shell=New-Object -ComObject WScript.Shell; $link=$shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'VoiceShift.lnk')); $pyw=Join-Path $root '.venv\Scripts\pythonw.exe'; if (-not (Test-Path $pyw)) { $pyw=Join-Path $root 'pythonw.exe' }; $link.TargetPath=$pyw; $link.Arguments='-X utf8 app.py'; $link.WorkingDirectory=$root; $link.IconLocation=(Join-Path $root 'assets\VoiceShift.ico')+',0'; $link.Save()"
if errorlevel 1 pause
