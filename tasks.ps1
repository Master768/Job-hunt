param(
    [Parameter(Position = 0)]
    [ValidateSet("lint", "test", "eval", "demo", "api", "ui", "mcp", "all")]
    [string]$Task = "all"
)

$Python = ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    $Python = "python"
}

switch ($Task) {
    "lint" {
        & $Python -m ruff check src tests eval_harness scripts
    }
    "test" {
        & $Python -m pytest -v
    }
    "eval" {
        & $Python eval_harness\run_eval.py --resume master_resume.yaml --offline
    }
    "demo" {
        & $Python scripts\demo.py
    }
    "api" {
        .venv\Scripts\uvicorn.exe jobpilot.api:app --reload --port 8000
    }
    "ui" {
        .venv\Scripts\streamlit.exe run src\jobpilot\ui.py
    }
    "mcp" {
        & $Python -m jobpilot.mcp_server
    }
    "all" {
        & $Python -m ruff check src tests eval_harness scripts
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & $Python -m pytest -q
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        & $Python eval_harness\run_eval.py --resume master_resume.yaml --offline
    }
}
