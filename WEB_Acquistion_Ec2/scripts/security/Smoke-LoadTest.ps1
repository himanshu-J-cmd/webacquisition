param(
    [string]$BaseUrl = "http://localhost:8000",
    [string]$Username = "operator",
    [string]$Password = "password",
    [int]$Requests = 20,
    [int]$Concurrency = 5,
    [string]$TargetUrl = "https://example.com"
)

$ErrorActionPreference = "Stop"

$tokenResponse = Invoke-RestMethod `
    -Method Post `
    -Uri "$BaseUrl/auth/token" `
    -ContentType "application/json" `
    -Body (@{ username = $Username; password = $Password } | ConvertTo-Json)

$headers = @{ Authorization = "Bearer $($tokenResponse.access_token)" }
$jobs = New-Object System.Collections.ArrayList
$results = [System.Collections.Concurrent.ConcurrentBag[object]]::new()

1..$Requests | ForEach-Object {
    while (($jobs | Where-Object { $_.State -eq "Running" }).Count -ge $Concurrency) {
        Start-Sleep -Milliseconds 100
    }

    $job = Start-Job -ScriptBlock {
        param($BaseUrl, $Headers, $TargetUrl)
        $started = Get-Date
        try {
            $body = @{ seed_url = $TargetUrl; max_pages = 1 } | ConvertTo-Json
            $response = Invoke-RestMethod -Method Post -Uri "$BaseUrl/crawl" -Headers $Headers -ContentType "application/json" -Body $body
            [pscustomobject]@{
                ok = $true
                status = "accepted"
                job_id = $response.job_id
                elapsed_ms = [int]((Get-Date) - $started).TotalMilliseconds
            }
        }
        catch {
            [pscustomobject]@{
                ok = $false
                status = $_.Exception.Message
                job_id = $null
                elapsed_ms = [int]((Get-Date) - $started).TotalMilliseconds
            }
        }
    } -ArgumentList $BaseUrl, $headers, $TargetUrl

    [void]$jobs.Add($job)
}

$jobs | Wait-Job | ForEach-Object {
    Receive-Job $_ | ForEach-Object { $results.Add($_) }
    Remove-Job $_
}

$summary = [pscustomobject]@{
    base_url = $BaseUrl
    target_url = $TargetUrl
    requests = $Requests
    concurrency = $Concurrency
    succeeded = ($results | Where-Object { $_.ok }).Count
    failed = ($results | Where-Object { -not $_.ok }).Count
    max_elapsed_ms = ($results | Measure-Object elapsed_ms -Maximum).Maximum
    avg_elapsed_ms = [int](($results | Measure-Object elapsed_ms -Average).Average)
}

$summary | ConvertTo-Json -Depth 4
