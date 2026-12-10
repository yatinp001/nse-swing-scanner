$project = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $project '.venv\Scripts\python.exe'
$script = Join-Path $project 'screener.py'
$output = Join-Path $project 'output'
New-Item -ItemType Directory -Path $output -Force | Out-Null
$log = Join-Path $output 'last_run.log'
"Started: $(Get-Date -Format o)" | Set-Content -LiteralPath $log -Encoding UTF8
for ($attempt = 1; $attempt -le 5; $attempt++) {
    "Attempt $attempt at $(Get-Date -Format o)" | Out-File -LiteralPath $log -Append -Encoding UTF8
    & $python $script --output-dir $output 2>&1 | Out-File -LiteralPath $log -Append -Encoding UTF8
    $scanExitCode = $LASTEXITCODE
    if ($scanExitCode -ne 75) {
        exit $scanExitCode
    }
    if ($attempt -lt 5) {
        "Completed benchmark candle unavailable; retrying in 10 minutes." | Out-File -LiteralPath $log -Append -Encoding UTF8
        Start-Sleep -Seconds 600
    }
}
exit 75
