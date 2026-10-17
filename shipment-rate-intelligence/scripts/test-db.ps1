$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$ComposeFile = Join-Path $ProjectRoot 'docker-compose.yml'
$MigrationDir = Join-Path $ProjectRoot 'db/migrations'
$TestDir = Join-Path $ProjectRoot 'db/tests'
$Stamp = Get-Date -Format 'yyyyMMddHHmmss'
$Database = "shipment_test_$Stamp"
$LegacyDatabase = "${Database}_legacy"
$CreatedDatabases = @()
$PassCount = 0
$FailCount = 0

function Add-TestCounts([string]$Text) {
  $script:PassCount += ([regex]::Matches($Text, 'NOTICE:\s+ok')).Count
  $script:FailCount += ([regex]::Matches($Text, 'FAILED|ERROR')).Count
}

function Invoke-PsqlText([string]$DatabaseName, [string]$Sql, [string]$Label) {
  Write-Host "`n--- $Label ---"
  $PreviousErrorActionPreference = $ErrorActionPreference
  $ErrorActionPreference = 'Continue'
  try {
    $Output = @($Sql | & docker compose -f $ComposeFile exec -T db psql -U migrator -d $DatabaseName -v ON_ERROR_STOP=1 2>&1)
  }
  finally {
    $ErrorActionPreference = $PreviousErrorActionPreference
  }
  $ExitCode = $LASTEXITCODE
  $Text = $Output -join "`n"
  Write-Output $Text
  Add-TestCounts $Text
  if ($ExitCode -ne 0) { throw "$Label failed with exit code $ExitCode" }
}

function Invoke-PsqlFile([string]$DatabaseName, [string]$Path) {
  Invoke-PsqlText $DatabaseName (Get-Content -Raw -LiteralPath $Path) (Split-Path -Leaf $Path)
}

function New-ScratchDatabase([string]$DatabaseName) {
  & docker compose -f $ComposeFile exec -T db psql -U migrator -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $DatabaseName;"
  if ($LASTEXITCODE -ne 0) { throw "Could not create $DatabaseName" }
  $script:CreatedDatabases += $DatabaseName
}

function Drop-ScratchDatabase([string]$DatabaseName) {
  if ($script:CreatedDatabases -contains $DatabaseName) {
    & docker compose -f $ComposeFile exec -T db psql -U migrator -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS $DatabaseName;"
  }
}

try {
  Write-Host "Project: $ProjectRoot"
  Write-Host "Main scratch database: $Database"
  Write-Host "Legacy scratch database: $LegacyDatabase"

  New-ScratchDatabase $Database
  New-ScratchDatabase $LegacyDatabase

  $Migrations = Get-ChildItem -LiteralPath $MigrationDir -Filter '*.sql' | Sort-Object Name
  foreach ($Migration in $Migrations) {
    Invoke-PsqlFile $Database $Migration.FullName
  }

  $InitialMigration = $Migrations | Where-Object Name -eq '0001_init.sql'
  $LaterMigrations = $Migrations | Where-Object Name -ne '0001_init.sql'
  Invoke-PsqlFile $LegacyDatabase $InitialMigration.FullName
  Invoke-PsqlFile $LegacyDatabase (Join-Path $TestDir '0002_legacy_00_fixture.sql')
  foreach ($Migration in $LaterMigrations) {
    Invoke-PsqlFile $LegacyDatabase $Migration.FullName
  }

  $MainTests = Get-ChildItem -LiteralPath $TestDir -Filter '*.sql' |
    Where-Object { $_.Name -notlike '0002_legacy_*' } |
    Sort-Object Name
  foreach ($Test in $MainTests) {
    Invoke-PsqlFile $Database $Test.FullName
  }
  Invoke-PsqlFile $LegacyDatabase (Join-Path $TestDir '0002_legacy_99_check.sql')

  Write-Host "`n--- concurrency: 30 parallel job inserts ---"
  $ParallelJobs = foreach ($Number in 1..30) {
    Start-Job -ScriptBlock {
      param($ComposePath, $DatabaseName)
      $Sql = "INSERT INTO jobs (org_id, client_id, mode, origin, destination) VALUES ('cccccccc-0000-0000-0000-000000000003', 'cccccccc-2222-0000-0000-000000000003', 'sea', 'Karachi', 'Jebel Ali');"
      & docker compose -f $ComposePath exec -T db psql -U migrator -d $DatabaseName -v ON_ERROR_STOP=1 -c $Sql 2>&1 | Out-Null
      if ($LASTEXITCODE -ne 0) { exit 1 }
    } -ArgumentList $ComposeFile, $Database
  }
  $ParallelResults = $ParallelJobs | Receive-Job -Wait -AutoRemoveJob
  if ($ParallelJobs | Where-Object State -eq 'Failed') { throw 'Parallel job insert failed' }
  Invoke-PsqlText $Database @'
DO $$
BEGIN
  IF (SELECT count(*) FROM jobs WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND origin = 'Karachi') < 30 THEN
    RAISE EXCEPTION 'FAILED: fewer than 30 parallel jobs were inserted';
  END IF;
  IF (SELECT count(DISTINCT job_number) FROM jobs WHERE org_id = 'cccccccc-0000-0000-0000-000000000003' AND origin = 'Karachi') < 30 THEN
    RAISE EXCEPTION 'FAILED: duplicate job number created by parallel inserts';
  END IF;
  RAISE NOTICE 'ok: 30 parallel inserts produced unique job numbers';
END $$;
'@ 'concurrency check'

  Write-Host "`nPASS notices: $PassCount"
  Write-Host "FAILED notices/errors: $FailCount"
  if ($FailCount -ne 0) { exit 1 }
}
finally {
  Drop-ScratchDatabase $LegacyDatabase
  Drop-ScratchDatabase $Database
}
