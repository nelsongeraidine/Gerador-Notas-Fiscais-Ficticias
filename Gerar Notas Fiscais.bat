@echo off
chcp 65001 >nul
setlocal
title Gerar Notas Fiscais Ficticias
cd /d "%~dp0"

echo ============================================================
echo   Gerar Notas Fiscais Ficticias
echo ============================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERRO] Python nao foi encontrado no PATH desta maquina.
    echo Instale o Python em https://python.org/downloads e marque
    echo a opcao "Add python.exe to PATH" durante a instalacao.
    echo.
    pause
    exit /b 1
)

python -c "import reportlab, pypdfium2" >nul 2>nul
if errorlevel 1 (
    echo Instalando dependencias ^(so na primeira vez^)...
    python -m pip install --quiet reportlab pypdfium2
    if errorlevel 1 (
        echo [ERRO] Nao foi possivel instalar as dependencias. Verifique sua conexao.
        pause
        exit /b 1
    )
    echo Concluido.
    echo.
)

python "%~dp0gerar_notas_fiscais.py" --gabarito
if errorlevel 1 (
    echo.
    echo [ERRO] O script terminou com um erro. Veja a mensagem acima.
    pause
    exit /b 1
)

echo.
echo Abrindo o dashboard e a pasta com as notas fiscais...
start "" "%~dp0dashboard.html"
start "" explorer "%~dp0notas-fiscais"

echo.
pause
