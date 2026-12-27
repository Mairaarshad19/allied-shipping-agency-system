param([Parameter(Mandatory=$true)][string]$Backup)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Compose = Join-Path $Root 'docker-compose.yml'
$File = (Resolve-Path -LiteralPath $Backup).Path
$Name = 'restore_check_' + [Guid]::NewGuid().ToString('N')
$Remote = "/tmp/$Name.dump"
$Created = $false
try {
  & docker compose -f $Compose exec -T db createdb -U migrator $Name
  if ($LASTEXITCODE -ne 0) { throw 'Could not create scratch database' }
  $Created = $true
  & docker compose -f $Compose cp $File "db:$Remote"
  if ($LASTEXITCODE -ne 0) { throw 'Could not copy backup' }
  & docker compose -f $Compose exec -T db pg_restore -U migrator -d $Name --exit-on-error $Remote
  if ($LASTEXITCODE -ne 0) { throw 'Restore failed' }
  & docker compose -f $Compose exec -T db psql -U migrator -d $Name -v ON_ERROR_STOP=1 -c "SELECT count(*) AS migration_count FROM schema_migrations; SELECT count(*) AS job_count FROM jobs;"
  if ($LASTEXITCODE -ne 0) { throw 'Restored database checks failed' }
  Write-Output 'Restore check passed in a temporary database.'
} finally {
  if ($Created) { & docker compose -f $Compose exec -T db dropdb -U migrator $Name }
}
