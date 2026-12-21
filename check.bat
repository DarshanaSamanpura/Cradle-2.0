@echo off
REM Windows cmd alternative to `make check`.
REM Run this from the repo root when you don't have Git Bash / make available.
REM
REM Every gate, fast to slow, stopping at the first that fails (mirrors the
REM Makefile `check` target): ruff, mypy, bandit, AGENT.md structure, decision
REM numbering, frontend types / lint / tests, backend tests, hardening audit.
REM Docker must be running for the backend tests (PostgreSQL via testcontainers).

setlocal
set ROOT=%~dp0
set PY=%ROOT%backend\.venv\Scripts\python.exe

if not exist "%PY%" (
    echo ERROR: backend\.venv not found -- run install.bat first.
    exit /b 1
)

pushd "%ROOT%backend"
echo [check] ruff
"%PY%" -m ruff check agent tests scripts || goto :fail
echo [check] mypy
"%PY%" -m mypy agent scripts || goto :fail
echo [check] bandit
"%PY%" -m bandit -q -c pyproject.toml -r agent || goto :fail
popd

echo [check] AGENT.md structure
"%PY%" "%ROOT%backend\scripts\audit_agent_md.py" || goto :fail_root
echo [check] decision numbering
"%PY%" "%ROOT%backend\scripts\audit_decisions.py" || goto :fail_root

pushd "%ROOT%frontend"
echo [check] frontend types
call npx tsc -b || goto :fail
echo [check] frontend lint
call npx eslint . || goto :fail
echo [check] frontend tests
call npx vitest run || goto :fail
popd

pushd "%ROOT%backend"
echo [check] backend tests
"%PY%" -m pytest || goto :fail
popd

echo [check] hardening audit
"%PY%" "%ROOT%backend\scripts\audit_hardening.py" || goto :fail_root

echo.
echo [check] every gate passed.
exit /b 0

:fail
popd
:fail_root
echo.
echo [check] FAILED -- see the output above.
exit /b 1
