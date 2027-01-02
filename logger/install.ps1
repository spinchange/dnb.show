# Runs the logger every three minutes on a Windows machine that stays on, signed in or not.
# From an elevated PowerShell: .\install.ps1      To stop it: Unregister-ScheduledTask dnb.show-listeners
$ErrorActionPreference = 'Stop'
$folder = Join-Path $HOME 'dnb-listening'
New-Item -ItemType Directory -Force $folder | Out-Null
$python = (& python -c "import sys; print(sys.executable)").Trim()
$script = Join-Path $PSScriptRoot 'listen.py'
$command = "/d /c `"`"$python`" -X utf8 `"$script`" run `"$folder\listening.db`" > `"$folder\last-run.txt`" 2>&1`""
$action = New-ScheduledTaskAction -Execute "$env:SystemRoot\System32\cmd.exe" -Argument $command
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 3)
$user = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType S4U -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 2) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'dnb.show-listeners' -Action $action -Trigger $trigger -Principal $user -Settings $settings -Description 'Logs public listener counts for dnb.show' -Force | Out-Null
Start-ScheduledTask 'dnb.show-listeners'
"Logging to $folder\listening.db every three minutes."
