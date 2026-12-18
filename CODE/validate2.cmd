@echo off
rem START AI
setlocal EnableExtensions
chcp 65001 >nul

rem ===================== SETTINGS =====================
rem Script directory
set "BASE_DIR=%~dp0"
rem Directory with CSV files (used when no file argument is passed)
set "CSV_DIR=%BASE_DIR%data2"
rem Rules file and rule name inside it
set "RULES_FILE=%BASE_DIR%config\rules2.json"
set "RULE_NAME=bank_transactions"
rem Output directory, report suffix and format: jsonl, json, csv or txt
set "OUT_DIR=%BASE_DIR%reports"
set "REPORT_SUFFIX=-report"
set "REPORT_FORMAT=txt"
rem 1 - include subdirectories of CSV_DIR, 0 - top level only
set "RECURSIVE=0"
rem Python 3.11+ command
set "PYTHON_CMD=python"
rem ====================================================

set "INPUT_FILE=%~1"
if not "%~2"=="" (
  echo [ERROR] Only one argument is allowed - a path to a file.
  exit /b 2
)

if defined INPUT_FILE (
  for %%I in ("%INPUT_FILE%") do set "INPUT_FILE=%%~fI"
)

if /i not "%REPORT_FORMAT%"=="jsonl" if /i not "%REPORT_FORMAT%"=="json" if /i not "%REPORT_FORMAT%"=="csv" if /i not "%REPORT_FORMAT%"=="txt" (
  echo [ERROR] REPORT_FORMAT must be jsonl, json, csv or txt: "%REPORT_FORMAT%"
  exit /b 2
)

if not exist "%RULES_FILE%" (
  echo [ERROR] Rules file not found: "%RULES_FILE%"
  exit /b 2
)

pushd "%BASE_DIR%" || (
  echo [ERROR] Cannot change directory to: "%BASE_DIR%"
  exit /b 2
)

if not exist "%OUT_DIR%" (
  mkdir "%OUT_DIR%"
  if errorlevel 1 (
    echo [ERROR] Cannot create output directory: "%OUT_DIR%"
    popd
    exit /b 2
  )
)

set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "PROCESSED=0"
set "WORST=0"

if defined INPUT_FILE goto :single_file

if not exist "%CSV_DIR%" (
  echo [ERROR] CSV directory not found: "%CSV_DIR%"
  popd
  exit /b 2
)

if "%RECURSIVE%"=="1" (
  for /r "%CSV_DIR%" %%F in (*.csv) do call :process_file "%%~fF"
) else (
  for %%F in ("%CSV_DIR%\*.csv") do call :process_file "%%~fF"
)

if "%PROCESSED%"=="0" (
  echo [ERROR] No CSV files found in: "%CSV_DIR%"
  popd
  exit /b 2
)

popd
exit /b %WORST%

:single_file
if not exist "%INPUT_FILE%" (
  echo [ERROR] Input file not found: "%INPUT_FILE%"
  popd
  exit /b 2
)
if exist "%INPUT_FILE%\" (
  echo [ERROR] Argument must be a file, not a directory: "%INPUT_FILE%"
  popd
  exit /b 2
)
call :process_file "%INPUT_FILE%"
popd
exit /b %WORST%

:process_file
set "FILE=%~1"
set "REPORT_NAME=%~n1%REPORT_SUFFIX%"
set "REPORT_FILE=%OUT_DIR%\%REPORT_NAME%.%REPORT_FORMAT%"
echo [INFO] Input: "%FILE%"
echo [INFO] Rule: %RULE_NAME% (%RULES_FILE%)
echo [INFO] Report: "%REPORT_FILE%" (%REPORT_FORMAT%)
"%PYTHON_CMD%" -m validator validate --config "%RULES_FILE%" --rule "%RULE_NAME%" --input "%FILE%" --report "%REPORT_FILE%" --report-format "%REPORT_FORMAT%"
set "RC=%ERRORLEVEL%"
if %RC% geq 2 set "WORST=2"
if %RC% equ 1 if not "%WORST%"=="2" set "WORST=1"
set /a PROCESSED+=1
exit /b 0
rem END AI
