#Requires -Version 7.0
#Requires -PSEdition Core

[CmdletBinding()]
param(
    [guid]$Id,
    [string]$Since = '1h',
    [switch]$Follow,
    [ValidateSet('DEBUG', 'INFO', 'WARNING', 'ERROR')][string]$MinLevel = 'DEBUG',
    [ValidateSet('api', 'worker', 'material-worker', 'relay')]
    [string[]]$Service = @('api', 'worker', 'material-worker', 'relay')
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$options = @('--env-file', (Join-Path $root '.env'), '-f', (Join-Path $PSScriptRoot 'compose.yaml'),
    'logs', '--no-color', '--no-log-prefix', '--since', $Since)
if ($Follow) { $options += '--follow' }
$levels = @{DEBUG = 10; INFO = 20; WARNING = 30; ERROR = 40; CRITICAL = 50}
$ids = @('request_id', 'task_id', 'run_id', 'call_id', 'operation_id', 'turn_id', 'delivery_id')
$filterId = $PSBoundParameters.ContainsKey('Id')

& docker compose @options @Service | ForEach-Object {
    $line = $_
    if ($line.StartsWith('{')) {
        $entry = ConvertFrom-Json -AsHashtable -InputObject $line
        if ($entry.event -and $levels[$entry.level] -ge $levels[$MinLevel] -and
            (-not $filterId -or $Id.ToString() -in $entry[$ids])) {
            $line
        }
    }
}
exit $LASTEXITCODE
