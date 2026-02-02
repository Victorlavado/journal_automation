# 📊 Automatización del Diario de Trading

Este script automatiza el proceso de actualización de tu diario de trading a partir de las transacciones exportadas de Degiro.

## 🚀 Características

- ✅ Procesa automáticamente las transacciones del CSV de Degiro
- ✅ Agrupa compras y ventas en posiciones completas o parciales
- ✅ **Ignora ventas de posiciones antiguas** (vendidas fuera del periodo del CSV)
- ✅ Consolida múltiples transacciones del mismo activo en una sola fila
- ✅ Soporta posiciones LONG (todas las posiciones se consideran Long)
- ✅ Convierte automáticamente EUR a USD usando el tipo de cambio del broker
- ✅ Calcula todas las métricas necesarias (Entry, Exit, PnL, R, Risk, etc.)
- ✅ Obtiene precios mínimos y máximos para calcular MAE y MFE
- ✅ Identifica posiciones abiertas y cerradas
- ✅ Genera un CSV limpio para copiar al diario sin romper formatos

## 📋 Requisitos

```bash
pip install pandas openpyxl requests --break-system-packages
```

Opcional (para obtener precios automáticamente de Yahoo Finance):
```bash
pip install yfinance --break-system-packages
```

Si `yfinance` no está disponible, el script te pedirá los precios mínimos y máximos manualmente.

**Nota sobre tipos de cambio**: El script obtiene automáticamente tipos de cambio históricos EUR/USD de fuentes externas (exchangerate-api.com y Banco Central Europeo) cuando no están disponibles en el CSV de Degiro.

## 🎯 Uso

### 1. Preparar los archivos

- **CSV de Degiro**: Exporta tus transacciones desde Degiro
- **Excel del Diario**: Tu archivo `Trading_Journal_JeffAligned.xlsx`

### 2. Ejecutar el script

```bash
python3 trading_journal_automation.py
```

El script te pedirá:
- Ruta del CSV de Degiro (puedes presionar Enter para usar la ruta predeterminada)
- Ruta del Excel del diario (puedes presionar Enter para usar la ruta predeterminada)

### 3. Responder las preguntas

Para cada nueva posición detectada, el script te preguntará:

1. **¿Quieres añadir esta fila?** (y/n)
2. **Stop Loss** (en la moneda del activo, se convertirá a USD automáticamente)
3. **AssetClass**: Stock (1), ETF (2) o Crypto (3)
4. **Setup**: Breakout (1), News Catalyst (2) o Trend Continuation (3)
5. **Session**: Open (1), Midday (2) o Close (3)
6. **MarketRegime**: Bull (1) o Bear (2)
7. **Precios mínimos y máximos** (si yfinance no está disponible o falla)

### 4. Resultado

El script genera un archivo CSV con nombre:
```
Nuevas_Filas_Para_Copiar_YYYYMMDD_HHMMSS.csv
```

### 5. Copiar al diario

1. Abre el CSV generado
2. Copia las filas
3. Pega en tu diario de trading (hoja `Trades_Daily`)
4. Verifica que las fórmulas se actualicen correctamente

## 📊 Lógica de agrupación de posiciones

El script agrupa las transacciones en posiciones siguiendo estas reglas:

1. **Una posición se completa cuando el balance llega a 0**
   - Compras → ventas hasta balance = 0
   - Todas las transacciones se consolidan en UNA sola fila

2. **Múltiples compras/ventas se agrupan en una misma fila**
   - Si hay varias compras antes de la primera venta, se promedian en la misma entrada
   - Si hay varias ventas antes de cerrar completamente, se promedian en la misma salida
   - Independientemente del patrón (compra-venta-compra-venta), todo se consolida en una fila

3. **Ventas de posiciones antiguas se IGNORAN**
   - Si detecta una venta SIN compra previa en el CSV, la ignora
   - Esto ocurre cuando vendes acciones que compraste antes del periodo del CSV
   - Estas ventas ya deberían estar registradas en tu diario
   - El script te informará de qué ventas ha ignorado

4. **Posiciones abiertas**
   - Si hay compras sin ventas suficientes, la posición queda abierta
   - Los campos Exit date, Exit, PnL, R quedan vacíos hasta que se cierre

5. **Mismo ticker, múltiples posiciones**
   - Si compras y vendes completamente un ticker, luego lo vuelves a comprar, se crean filas separadas

**⚠️ IMPORTANTE:** Si el CSV no contiene todas las transacciones históricas, asegúrate de exportar un periodo más amplio desde Degiro que incluya TODAS las compras originales de las posiciones que aún tienes abiertas o que cerraste recientemente.

## 🔄 Conversión de divisas

- La moneda local es EUR
- El tipo de cambio del CSV indica cuántos USD obtienes por 1 EUR
- Ejemplo: Tipo de cambio = 1.20 significa 1 EUR = 1.20 USD
- Todos los valores en el diario se expresan en USD

### Obtención automática de tipos de cambio

Cuando el CSV no incluye el tipo de cambio (común en activos europeos como ETFs cotizados en EUR), el script obtiene automáticamente el tipo de cambio histórico real usando:

1. **exchangerate-api.com** - API gratuita de tipos de cambio
2. **frankfurter.app** - Datos del Banco Central Europeo (BCE)
3. **Transacciones cercanas** - Busca FX en otras transacciones ±7 días
4. **Aproximación** - Como último recurso usa 1.15 EUR/USD

El script te informará qué método utilizó para cada conversión.

## 📈 Cálculo de métricas

### Entry y Exit
- Precio ponderado de todas las transacciones de entrada/salida
- Convertido a USD usando el tipo de cambio correspondiente

### Risk Per Unit
- Distancia entre Entry y Stop: `|Entry - Stop|`

### Risk Amount
- Riesgo total: `Risk Per Unit × Size`

### PnL
- `(Exit - Entry) × Size - Fees`
- Siempre calculado como posición Long

### R
- Ganancia/Pérdida normalizada: `PnL / Risk Amount`

### MAE (Maximum Adverse Excursion)
- `(Entry - Precio Mínimo) / Risk Per Unit`
- Mide cuánto "sufrió" la posición antes de cerrarse

### MFE (Maximum Favorable Excursion)
- `(Precio Máximo - Entry) / Risk Per Unit`
- Mide el mejor momento que tuvo la posición

### Time In Trade
- Días entre Entry y Exit: `Exit date - Date`

## ⚠️ Consideraciones importantes

1. **Protección del formato Excel**
   - El script NO modifica directamente el Excel para no romper formatos y fórmulas
   - Siempre genera un CSV que tú copias manualmente

2. **Verificación manual**
   - Revisa siempre los cálculos antes de pegar en tu diario
   - Verifica que las fechas y precios sean correctos

3. **Posiciones parciales**
   - Si aún no has cerrado una posición, aparecerá en el CSV pero con campos vacíos
   - Cuando la cierres y vuelvas a ejecutar el script, se completará

4. **Datos de Yahoo Finance**
   - Los precios mínimos y máximos se obtienen de Yahoo Finance
   - Si falla o no está disponible, se te pedirán manualmente
   - Verifica que el ticker en Degiro coincida con Yahoo Finance

## 🐛 Resolución de problemas

### "No se encontraron datos de precio para X"
- El ticker puede no existir en Yahoo Finance
- Introduce los precios manualmente cuando se solicite

### "Error al convertir tipo de cambio"
- Verifica que el CSV tenga el formato correcto
- La columna "Tipo de cambio" debe tener números con coma decimal

### Las fees no coinciden
- Verifica que el CSV incluya las columnas:
  - `Costes de transacción y/o externos EUR`
  - `Comisión AutoFX`

## 📞 Soporte

Si encuentras algún error o tienes dudas:
1. Verifica que el CSV de Degiro tenga el formato esperado
2. Revisa que el Excel del diario tenga la hoja `Trades_Daily`
3. Comprueba que las fechas estén en formato dd/mm/yyyy

## 🎉 ¡Listo!

Tu automatización del diario de trading está lista. Ahora solo tienes que:
1. Exportar transacciones de Degiro
2. Ejecutar el script
3. Responder las preguntas
4. Copiar y pegar en tu diario

¡Feliz trading! 📈
