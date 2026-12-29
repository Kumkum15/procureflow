# Measures the supplier list with the cache off and on: same machine, data and load.
# Runs off, on, off, on, so that a slow moment on the computer cannot favour one side.
# Usage, from the project folder, with "docker compose up -d" already done:
#   powershell -ExecutionPolicy Bypass -File k6\benchmark.ps1

param([int]$Vus = 20, [string]$Duration = '15s', [int]$Suppliers = 500)

$url = 'http://localhost:8002'
$password = ((Get-Content .env | Where-Object { $_ -like 'SEED_DEMO_PASSWORD=*' }) -split '=', 2)[1]

function Invoke-Checked([scriptblock]$Command) {
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "Failed: $Command" }
}

function Wait-ForApp {
    foreach ($attempt in 1..60) {
        try { Invoke-RestMethod "$url/api/v1/health" | Out-Null; return } catch { Start-Sleep -Milliseconds 500 }
    }
    throw 'The benchmark app did not start.'
}

function Invoke-Sql([string]$Database, [string]$Sql) {
    Invoke-Checked { $Sql | docker compose exec -T db sh -c "psql -q -v ON_ERROR_STOP=1 -U `$POSTGRES_USER -d $Database" }
}

Invoke-Checked { docker compose build --quiet bench }
Invoke-Sql 'postgres' 'DROP DATABASE IF EXISTS procureflow_bench WITH (FORCE);'
Invoke-Sql 'postgres' 'CREATE DATABASE procureflow_bench;'
Invoke-Checked { docker compose run --rm --no-deps -T bench sh -c 'alembic upgrade head && python -m app.seed' }
Invoke-Sql 'procureflow_bench' "INSERT INTO suppliers (name, rating) SELECT 'Test supplier ' || n, 4.0 FROM generate_series(7, $Suppliers) n; ANALYZE suppliers;"

foreach ($run in 1, 2) {
    foreach ($cache in 'off', 'on') {
        $env:BENCH_CACHE = if ($cache -eq 'on') { 'true' } else { 'false' }
        Invoke-Checked { docker compose up -d --no-deps --force-recreate bench }
        Wait-ForApp
        $common = 'run', '--quiet', '--no-color', '-e', "BASE_URL=$url", '-e', "PASSWORD=$password", '-e', "VUS=$Vus"
        k6 @common -e DURATION=3s k6/suppliers.js | Out-Null  # warm-up, not recorded
        $output = k6 @common -e "DURATION=$Duration" k6/suppliers.js
        if ($LASTEXITCODE -ne 0) { throw "k6 failed with the cache $cache" }
        $title = "Supplier list, cache $cache, run $run. $Vus virtual users for $Duration, $Suppliers suppliers, 100 per page."
        @($title) + $output | Out-File "docs/k6-cache-$cache-run$run.txt" -Encoding utf8
        Write-Output "cache $cache, run $run"
        $output | Select-String 'http_req_duration|http_reqs|checks_succeeded'
    }
}

Remove-Item Env:BENCH_CACHE
docker compose rm -sf bench
Invoke-Sql 'postgres' 'DROP DATABASE procureflow_bench WITH (FORCE);'
