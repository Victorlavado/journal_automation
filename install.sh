#!/bin/bash

echo "=================================================="
echo "📦 Instalación de dependencias"
echo "=================================================="

echo ""
echo "Instalando pandas, openpyxl y requests..."
pip install pandas openpyxl requests --break-system-packages

echo ""
echo "Intentando instalar yfinance (opcional)..."
pip install yfinance --break-system-packages

echo ""
echo "=================================================="
echo "✅ Instalación completada"
echo "=================================================="
echo ""
echo "Dependencias instaladas:"
echo "  ✓ pandas - procesamiento de datos"
echo "  ✓ openpyxl - lectura/escritura de Excel"
echo "  ✓ requests - obtención de tipos de cambio"
echo "  ✓ yfinance - precios históricos (opcional)"
echo ""
echo "Ahora puedes ejecutar el script con:"
echo "  python3 trading_journal_automation.py"
echo ""
