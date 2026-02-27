param(
  [string]$Url = "https://example.com",
  [string]$ApiBase = "http://localhost:8000/api/v1",
  [int]$MaxAttempts = 750,
  [int]$PollSeconds = 2
)

$articleEndpoint = "$ApiBase/articles"
$body = @{ url = $Url } | ConvertTo-Json
$articleId = $null

try {
  $article = Invoke-RestMethod -Method Post -Uri $articleEndpoint -ContentType "application/json" -Body $body
  $articleId = $article.id
  Write-Host "Created article:" $articleId
}
catch {
  $statusCode = $_.Exception.Response.StatusCode.value__
  if ($statusCode -eq 409) {
    $articlesResponse = Invoke-RestMethod -Method Get -Uri $articleEndpoint
    if ($articlesResponse -is [System.Array]) {
      $articles = $articlesResponse
    }
    elseif ($articlesResponse.PSObject.Properties.Name -contains "value") {
      $articles = $articlesResponse.value
    }
    else {
      $articles = @($articlesResponse)
    }

    $existing = $articles | Where-Object { $_.url -eq $Url } | Select-Object -First 1
    if (-not $existing) {
      Write-Error "Article already exists but could not find it in listing for URL $Url"
      exit 1
    }
    $articleId = $existing.id
    Write-Host "Using existing article:" $articleId
  }
  else {
    Write-Error "Failed to create article: $($_.Exception.Message)"
    exit 1
  }
}

for ($attempt = 1; $attempt -le $MaxAttempts; $attempt++) {
  try {
    $current = Invoke-RestMethod -Method Get -Uri "$articleEndpoint/$articleId"
  }
  catch {
    Write-Error "Failed polling article ${articleId}: $($_.Exception.Message)"
    exit 1
  }

  $status = $current.status
  Write-Host "Attempt $attempt status=$status"

  if ($status -in @("embedded", "failed")) {
    $tldr = $null
    if ($current.summary_json -and $current.summary_json.tldr) {
      $tldr = $current.summary_json.tldr
    }
    Write-Host "Final status:" $status
    if ($tldr) {
      Write-Host "TLDR:" $tldr
    }
    exit 0
  }

  Start-Sleep -Seconds $PollSeconds
}

Write-Error "Timed out waiting for embedded/failed status for article $articleId"
exit 1
