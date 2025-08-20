

# --- CONFIGURE SECRETS ---
$env:AIRTABLE_TOKEN   = "patkLYYtWs0tnDiJD.c27b957b003f43358876fedcbf7314af1e56f7ea30b72484da541401cbdc5335"
$env:AIRTABLE_BASE_ID = "appB2dQJzszEpUNZ1"

# Option A: list tables (comma-separated, exact names from Airtable)
# $env:AIRTABLE_TABLES = "Products, Suppliers, Orders"

# Option B: auto-discover all tables (requires schema.bases:read)
$env:AIRTABLE_TABLES = "*"

# Protect the public API with a temporary key (rotate often)
$env:SEARCH_API_KEY = "teal-kiwi-97"

# --- LAUNCH SERVER ---
Set-Location "C:\airtable-search"

if (-not (Test-Path ".\.venv")) {
    py -m venv .venv
}

.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt

# Start uvicorn in a background PowerShell window
Start-Process powershell -ArgumentList " -NoExit -Command `"Set-Location 'C:\airtable-search'; .\.venv\Scripts\Activate.ps1; py -m uvicorn app:app --reload`""

Start-Sleep -Seconds 3

# --- START NGROK ---
# Ensure ngrok is installed
$ngrokCmd = (Get-Command ngrok -ErrorAction SilentlyContinue)
if (-not $ngrokCmd) {
  Write-Host "❌ ngrok not found. Install from https://ngrok.com/download"
  exit 1
}

# Start ngrok in background
Start-Process ngrok -ArgumentList "http 8000" -WindowStyle Hidden

# Give ngrok a moment to spin up
Start-Sleep -Seconds 3

# Query ngrok’s local API for the public URL
try {
    $resp = Invoke-RestMethod http://127.0.0.1:4040/api/tunnels
    $publicUrl = $resp.tunnels[0].public_url
    Write-Host "✅ Server is live at: $publicUrl"
    Write-Host "   Example health check: $publicUrl/health?key=$env:SEARCH_API_KEY"
} catch {
    Write-Host "⚠️ Could not fetch ngrok URL. Is ngrok running?"
}