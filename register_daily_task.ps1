# Register a weekday 5:00 PM India-time scan in Windows Task Scheduler.
$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$daily = Join-Path $project 'run_daily.ps1'
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$daily`"" -WorkingDirectory $project
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At '17:00'
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName 'NSE Weekly Bullish Scanner' -Action $action -Trigger $trigger -Settings $settings -Description 'Runs the NSE bullish screener on weekdays after market close' -Force
