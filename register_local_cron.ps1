param(
    [string]$TaskName = "DataExtraccion Local Cron",
    [string]$At = "06:00",
    [string]$Job = "daily_data_preparation",
    [string]$PythonPath = "",
    [switch]$Remove
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$RunnerPath = Join-Path $RepoRoot "run_local_cron.py"

if ($Remove) {
    $existingTask = Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($null -eq $existingTask) {
        Write-Host "No existe la tarea: $TaskName"
        exit 0
    }

    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false
    Write-Host "Tarea eliminada: $TaskName"
    exit 0
}

if (-not (Test-Path -LiteralPath $RunnerPath)) {
    throw "No existe el runner: $RunnerPath"
}

if ($At -notmatch '^\d{1,2}:\d{2}$') {
    throw "Usa formato HH:mm para -At. Ejemplo: -At 06:00"
}

$timeParts = $At.Split(":")
$hour = [int]$timeParts[0]
$minute = [int]$timeParts[1]
if ($hour -lt 0 -or $hour -gt 23 -or $minute -lt 0 -or $minute -gt 59) {
    throw "Hora invalida: $At"
}

if ([string]::IsNullOrWhiteSpace($PythonPath)) {
    $PythonPath = (Get-Command python -ErrorAction Stop).Source
}

$triggerAt = [datetime]::Today.AddHours($hour).AddMinutes($minute)
$arguments = "-u `"$RunnerPath`" --job `"$Job`""

$action = New-ScheduledTaskAction `
    -Execute $PythonPath `
    -Argument $arguments `
    -WorkingDirectory $RepoRoot

$trigger = New-ScheduledTaskTrigger -Daily -At $triggerAt
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 6)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "Ejecuta scripts locales de DataExtraccion con run_local_cron.py" `
    -Force | Out-Null

Write-Host "Tarea registrada: $TaskName"
Write-Host "Horario diario: $At"
Write-Host "Job: $Job"
Write-Host "Python: $PythonPath"
