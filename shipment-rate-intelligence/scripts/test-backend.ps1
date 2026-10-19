$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ComposeFile = Join-Path $ProjectRoot 'docker-compose.yml'
$Stamp = (Get-Date -Format 'yyyyMMddHHmmss') + '_' + (Get-Random -Minimum 10000 -Maximum 99999)
$Database = "shipment_backend_test_$Stamp"
$MigrationUrl = "postgresql://migrator:change_me@db:5432/$Database"
$AppUrl = "postgresql://app_user:change_me@db:5432/$Database"
$PassCount = 0
$FailCount = 0
$Created = $false

function Invoke-PsqlFile([string]$Path) {
  $PreviousPreference = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    $Output = @(Get-Content -Raw -LiteralPath $Path | & docker compose -f $ComposeFile exec -T db psql -U migrator -d $Database -v ON_ERROR_STOP=1 2>&1)
    $ExitCode = $LASTEXITCODE
  }
  finally {
    $ErrorActionPreference = $PreviousPreference
  }
  Write-Output ($Output -join "`n")
  if ($ExitCode -ne 0) { throw "psql failed while applying $(Split-Path -Leaf $Path)." }
}

try {
  & docker compose -f $ComposeFile exec -T db psql -U migrator -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE `"$Database`";"
  if ($LASTEXITCODE -ne 0) { throw 'Could not create backend test database.' }
  $Created = $true

  $Migrations = Get-ChildItem -LiteralPath (Join-Path $ProjectRoot 'db/migrations') -Filter '*.sql' | Sort-Object Name
  foreach ($Migration in $Migrations) {
    Write-Host "Applying $($Migration.Name)"
    Invoke-PsqlFile $Migration.FullName
  }

  Invoke-PsqlFile (Join-Path $ProjectRoot 'db/dev-setup.sql')

  $PreviousPreference = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    $Output = @(& docker compose -f $ComposeFile run --rm -T `
      -e "DATABASE_URL=$AppUrl" `
      -e "DATABASE_MIGRATION_URL=$MigrationUrl" `
      backend pytest -q backend/tests 2>&1)
    $TestExitCode = $LASTEXITCODE
  }
  finally {
    $ErrorActionPreference = $PreviousPreference
  }
  $Text = $Output -join "`n"
  Write-Output $Text
  if ($Text -match '(\d+) passed') { $PassCount = [int]$Matches[1] }
  if ($Text -match '(\d+) failed') { $FailCount = [int]$Matches[1] }
  if ($TestExitCode -ne 0 -and $FailCount -eq 0) { $FailCount = 1 }
  Write-Host "PASS: $PassCount"
  Write-Host "FAILED: $FailCount"
  if ($TestExitCode -ne 0 -or $FailCount -ne 0) { exit 1 }
}
catch {
  Write-Error $_
  if ($FailCount -eq 0) { $FailCount = 1 }
  Write-Host "PASS: $PassCount"
  Write-Host "FAILED: $FailCount"
  exit 1
}
finally {
  if ($Created) {
    & docker compose -f $ComposeFile exec -T db psql -U migrator -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS `"$Database`";"
  }
}
