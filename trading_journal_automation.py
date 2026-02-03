#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Script de Automatización del Diario de Trading
Procesa transacciones de Degiro y actualiza el diario de trading
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import sys
from pathlib import Path
import warnings
warnings.filterwarnings('ignore')

# Intentar importar yfinance, pero continuar si no está disponible
try:
    import yfinance as yf
    YFINANCE_AVAILABLE = True
except ImportError:
    YFINANCE_AVAILABLE = False
    print("⚠️  yfinance no está disponible. Los precios mínimos y máximos se pedirán manualmente.")


class TradingJournalAutomation:
    def __init__(self, csv_path, excel_path):
        """Inicializa el automatizador con las rutas de los archivos"""
        self.csv_path = csv_path
        self.excel_path = excel_path
        self.transactions = None
        self.journal = None
        self.new_rows = []
        self.ticker_cache = {}  # Caché en memoria: ISIN -> Ticker (solo para esta ejecución)
    
    
    def get_ticker_for_isin(self, isin, degiro_name):
        """
        Obtiene el ticker correcto para Yahoo Finance dado un ISIN.
        
        Estrategia:
        1. Si ya existe en el caché (de esta ejecución), usarlo
        2. Buscar en el diario existente por ISIN
        3. Preguntar al usuario
        """
        # Si ya lo tenemos en el caché de esta ejecución, usarlo
        if isin in self.ticker_cache:
            return self.ticker_cache[isin]
        
        # Buscar en el diario por ISIN
        if self.journal is not None and len(self.journal) > 0:
            # Verificar si hay columna ISIN en el diario
            if 'ISIN' in self.journal.columns:
                matches = self.journal[self.journal['ISIN'] == isin]['Ticker'].dropna().unique()
                
                if len(matches) == 1:
                    # Único ticker para este ISIN
                    ticker = matches[0]
                    print(f"   ℹ️  ISIN {isin} encontrado en diario -> {ticker}")
                    self.ticker_cache[isin] = ticker
                    return ticker
                elif len(matches) > 1:
                    # Múltiples tickers para el mismo ISIN - preguntar cuál usar
                    print(f"\n{'='*60}")
                    print(f"⚠️  ISIN {isin} tiene múltiples tickers en el diario:")
                    for i, t in enumerate(matches, 1):
                        print(f"   {i}. {t}")
                    print(f"{'='*60}")
                    
                    while True:
                        choice = input(f"¿Cuál ticker quieres usar para {degiro_name}? (1-{len(matches)}): ").strip()
                        try:
                            idx = int(choice) - 1
                            if 0 <= idx < len(matches):
                                ticker = matches[idx]
                                self.ticker_cache[isin] = ticker
                                print(f"✅ Usando: {ticker}")
                                return ticker
                        except ValueError:
                            pass
                        print("❌ Opción inválida")
        
        # Si no se encontró en el diario, preguntar al usuario
        print(f"\n{'='*60}")
        print(f"🔍 Nuevo activo detectado:")
        print(f"   Nombre Degiro: {degiro_name}")
        print(f"   ISIN: {isin}")
        print(f"{'='*60}")
        print("\nPor favor, introduce el ticker para Yahoo Finance")
        print("(Ejemplos: AMD, ASML, DKNG, SEA, TSLA, etc.)")
        
        while True:
            ticker = input("Ticker: ").strip().upper()
            if ticker:
                # Confirmar
                confirm = input(f"¿Confirmas '{ticker}' para {degiro_name}? (y/n): ").strip().lower()
                if confirm == 'y':
                    self.ticker_cache[isin] = ticker
                    print(f"✅ Usando: {ticker}")
                    return ticker
            else:
                print("❌ El ticker no puede estar vacío")
        
    def load_data(self):
        """Carga los datos del CSV de Degiro y el diario actual"""
        print("📂 Cargando datos...")
        
        # Cargar CSV de Degiro
        self.transactions = pd.read_csv(
            self.csv_path,
            parse_dates=['Fecha'],
            dayfirst=True
        )
        
        # Limpiar nombres de columnas
        self.transactions.columns = self.transactions.columns.str.strip()
        
        # Renombrar columnas sin nombre para facilitar el acceso
        # La columna 8 (Unnamed: 8) es la moneda del precio
        # La columna 10 (Unnamed: 10) es la moneda del valor local
        column_mapping = {
            'Unnamed: 8': 'Moneda_Precio',
            'Unnamed: 10': 'Moneda_Valor'
        }
        self.transactions.rename(columns=column_mapping, inplace=True)
        
        # Convertir 'Número' a numérico (negativo = venta, positivo = compra)
        self.transactions['Número'] = pd.to_numeric(
            self.transactions['Número'].astype(str).str.replace(',', '.'),
            errors='coerce'
        )
        
        # Convertir precio y tipo de cambio a numérico
        self.transactions['Precio'] = pd.to_numeric(
            self.transactions['Precio'].astype(str).str.replace(',', '.'),
            errors='coerce'
        )
        
        self.transactions['Tipo de cambio'] = pd.to_numeric(
            self.transactions['Tipo de cambio'].astype(str).str.replace(',', '.'),
            errors='coerce'
        )
        
        # Cargar diario de trading
        self.journal = pd.read_excel(
            self.excel_path,
            sheet_name='Trades_Daily'
        )
        
        print(f"✅ CSV cargado: {len(self.transactions)} transacciones")
        print(f"✅ Diario cargado: {len(self.journal)} filas")
        
    def group_transactions_by_position(self):
        """
        Agrupa las transacciones por posiciones completas o parciales.
        Una posición se completa cuando el balance llega a 0.
        
        IMPORTANTE: Ignora ventas sin compra previa (son de posiciones antiguas
        que ya están registradas en el diario).
        """
        print("\n🔍 Agrupando transacciones por posiciones...")
        
        positions = []
        ignored_sales = []
        
        # Ordenar por fecha y hora
        df = self.transactions.sort_values(['Fecha', 'Hora']).copy()
        
        # Agrupar por ticker (Producto)
        for ticker, group in df.groupby('Producto'):
            group = group.reset_index(drop=True)
            
            current_position = {
                'ticker': ticker,
                'transactions': [],
                'isin': group.iloc[0]['ISIN'],
                'direction': 'Long'  # Siempre Long según tus especificaciones
            }
            
            balance = 0  # Acciones netas
            
            for idx, row in group.iterrows():
                qty = row['Número']
                
                # Si es una venta Y no tenemos balance positivo, es una venta de posición antigua
                # La ignoramos porque ya debe estar registrada en el diario
                if qty < 0 and balance <= 0:
                    ignored_sales.append({
                        'ticker': ticker,
                        'date': row['Fecha'],
                        'qty': abs(qty)
                    })
                    balance += qty  # Actualizamos el balance pero no la guardamos
                    continue
                
                # Agregar transacción a la posición actual
                current_position['transactions'].append(row)
                balance += qty
                
                # Si el balance llega a 0, la posición está cerrada
                if balance == 0 and len(current_position['transactions']) > 0:
                    positions.append(current_position.copy())
                    current_position = {
                        'ticker': ticker,
                        'transactions': [],
                        'isin': group.iloc[0]['ISIN'],
                        'direction': 'Long'
                    }
            
            # Si quedó una posición abierta (balance > 0), agregarla también
            # Si balance < 0, significa que hay más ventas que compras = posición antigua
            if balance > 0 and len(current_position['transactions']) > 0:
                positions.append(current_position)
            elif balance < 0:
                print(f"⚠️  {ticker}: Balance negativo ({balance:.0f}). Ventas de posición antigua ignoradas.")
        
        print(f"✅ Encontradas {len(positions)} posiciones nuevas")
        
        if len(ignored_sales) > 0:
            print(f"\n📝 Ventas de posiciones antiguas ignoradas (ya deberían estar en tu diario):")
            for sale in ignored_sales:
                print(f"   - {sale['ticker']}: {sale['qty']:.0f} acciones el {sale['date'].strftime('%d/%m/%Y')}")
        
        return positions
    
    def calculate_position_data(self, position):
        """Calcula todos los datos necesarios para una posición LONG"""
        transactions = position['transactions']
        ticker = position['ticker']
        
        # Separar compras y ventas
        buys = [t for t in transactions if t['Número'] > 0]
        sells = [t for t in transactions if t['Número'] < 0]
        
        # Fecha de entrada (primera transacción, que siempre será compra)
        entry_date = transactions[0]['Fecha']
        
        # Calcular precio de entrada ponderado en USD
        total_cost_usd = 0
        total_qty = 0
        
        for buy in buys:
            qty = buy['Número']
            price = buy['Precio']
            price_currency = buy.get('Moneda_Precio', 'USD')
            fx = buy['Tipo de cambio'] if pd.notna(buy['Tipo de cambio']) else None
            
            # Convertir según la moneda del precio
            if price_currency == 'EUR':
                # El precio está en EUR, necesitamos convertir a USD
                if fx is None or pd.isna(fx):
                    # Obtener tipo de cambio histórico de fuentes externas
                    buy_date = buy['Fecha']
                    fx = self.get_historical_fx_rate(buy_date, 'EUR', 'USD')
                
                price_usd = price * fx
            else:
                # El precio ya está en USD
                price_usd = price
            
            total_cost_usd += price_usd * qty
            total_qty += qty
        
        entry_price_usd = total_cost_usd / total_qty if total_qty > 0 else 0
        
        # Size: cantidad total comprada
        size = total_qty
        
        # Verificar si la posición está cerrada (balance = 0)
        total_balance = sum(t['Número'] for t in transactions)
        is_closed = (total_balance == 0)
        
        # Calcular precio de salida ponderado en USD (SOLO si la posición está cerrada)
        exit_price_usd = None
        exit_date = None
        
        if is_closed and len(sells) > 0:
            exit_date = sells[-1]['Fecha']  # Última venta
            
            total_revenue_usd = 0
            total_sold = 0
            
            for sell in sells:
                qty = abs(sell['Número'])
                price = sell['Precio']
                price_currency = sell.get('Moneda_Precio', 'USD')
                fx = sell['Tipo de cambio'] if pd.notna(sell['Tipo de cambio']) else None
                
                # Convertir según la moneda del precio
                if price_currency == 'EUR':
                    # El precio está en EUR, necesitamos convertir a USD
                    if fx is None or pd.isna(fx):
                        # Obtener tipo de cambio histórico de fuentes externas
                        sell_date = sell['Fecha']
                        fx = self.get_historical_fx_rate(sell_date, 'EUR', 'USD')
                    
                    price_usd = price * fx
                else:
                    # El precio ya está en USD
                    price_usd = price
                
                total_revenue_usd += price_usd * qty
                total_sold += qty
            
            exit_price_usd = total_revenue_usd / total_sold if total_sold > 0 else 0
        
        # Calcular fees totales en USD
        total_fees_usd = 0
        
        for transaction in transactions:
            fee_eur = transaction.get('Costes de transacción y/o externos EUR', 0)
            autofx = transaction.get('Comisión AutoFX', 0)
            
            if pd.isna(fee_eur):
                fee_eur = 0
            if pd.isna(autofx):
                autofx = 0
            
            # Las fees siempre están en EUR
            fx = transaction['Tipo de cambio']
            
            # Si no hay FX, obtenerlo de fuentes externas
            if pd.isna(fx):
                trans_date = transaction['Fecha']
                fx = self.get_historical_fx_rate(trans_date, 'EUR', 'USD')
            
            fee_usd = abs(float(str(fee_eur).replace(',', '.'))) * fx
            autofx_usd = abs(float(str(autofx).replace(',', '.'))) * fx
            
            total_fees_usd += fee_usd + autofx_usd
        
        return {
            'Date': entry_date,
            'Ticker': ticker,
            'Direction': 'Long',
            'Entry': entry_price_usd,
            'Exit date': exit_date,
            'Exit': exit_price_usd,
            'Size': size,
            'Fees': total_fees_usd,
            'ISIN': position['isin'],
            'is_closed': is_closed
        }
    
    def get_historical_fx_rate(self, date, from_currency='EUR', to_currency='USD'):
        """
        Obtiene el tipo de cambio histórico para una fecha específica.
        Usa múltiples fuentes en orden de prioridad.
        """
        # Formatear fecha
        date_str = date.strftime('%Y-%m-%d')
        
        # Método 1: exchangerate-api.com (gratis, sin API key necesaria)
        try:
            url = f"https://api.exchangerate-api.com/v4/history/{from_currency}/{date_str}"
            import requests
            response = requests.get(url, timeout=5)
            if response.status_code == 200:
                data = response.json()
                if to_currency in data.get('rates', {}):
                    fx_rate = data['rates'][to_currency]
                    print(f"   ℹ️  Tipo de cambio {from_currency}/{to_currency} el {date.strftime('%d/%m/%Y')}: {fx_rate:.4f} (fuente: exchangerate-api.com)")
                    return fx_rate
        except Exception as e:
            print(f"   ⚠️  No se pudo obtener FX de exchangerate-api.com: {e}")
        
        # Método 2: frankfurter.app (Banco Central Europeo, gratis)
        try:
            url = f"https://api.frankfurter.app/{date_str}?from={from_currency}&to={to_currency}"
            import requests
            response = requests.get(url, timeout=5)
            if response.status_code == 200:
                data = response.json()
                if 'rates' in data and to_currency in data['rates']:
                    fx_rate = data['rates'][to_currency]
                    print(f"   ℹ️  Tipo de cambio {from_currency}/{to_currency} el {date.strftime('%d/%m/%Y')}: {fx_rate:.4f} (fuente: ECB)")
                    return fx_rate
        except Exception as e:
            print(f"   ⚠️  No se pudo obtener FX del BCE: {e}")
        
        # Método 3: Buscar en transacciones cercanas (fallback)
        try:
            nearby_fx = self.transactions[
                (self.transactions['Fecha'] >= date - timedelta(days=7)) &
                (self.transactions['Fecha'] <= date + timedelta(days=7)) &
                (self.transactions['Tipo de cambio'].notna())
            ]['Tipo de cambio']
            
            if len(nearby_fx) > 0:
                fx_rate = nearby_fx.iloc[0]
                print(f"   ℹ️  Usando tipo de cambio de transacción cercana: {fx_rate:.4f}")
                return fx_rate
        except Exception as e:
            print(f"   ⚠️  Error buscando FX en transacciones: {e}")
        
        # Último recurso: aproximación fija
        print(f"   ⚠️  No se pudo obtener tipo de cambio real. Usando aproximación: 1.15")
        return 1.15
    
    def check_position_in_journal(self, position_data):
        """Verifica si una posición ya está en el diario usando el ticker correcto"""
        if len(self.journal) == 0:
            return False
        
        # El ticker ya está corregido en position_data
        ticker = position_data['Ticker']
        date = position_data['Date']
        
        # Convertir fecha a datetime si es necesario
        if isinstance(date, str):
            date = pd.to_datetime(date)
        
        matches = self.journal[
            (self.journal['Ticker'] == ticker) &
            (pd.to_datetime(self.journal['Date']) == date)
        ]
        
        return len(matches) > 0
    
    def get_price_extremes(self, ticker, start_date, end_date):
        """Obtiene el precio mínimo y máximo de Yahoo Finance o manualmente"""
        if not YFINANCE_AVAILABLE:
            # Entrada manual
            print(f"\n📊 Introduce los precios extremos para {ticker}")
            print(f"   Periodo: {start_date.strftime('%d/%m/%Y')} - {end_date.strftime('%d/%m/%Y')}")
            
            try:
                min_price = float(input("   Precio MÍNIMO alcanzado: ").replace(',', '.'))
                max_price = float(input("   Precio MÁXIMO alcanzado: ").replace(',', '.'))
                return min_price, max_price
            except ValueError:
                print("   ⚠️  Valores inválidos, usando None")
                return None, None
        
        try:
            # Descargar datos históricos
            stock = yf.Ticker(ticker)
            
            # Asegurar que las fechas son datetime
            if isinstance(start_date, str):
                start_date = pd.to_datetime(start_date)
            if isinstance(end_date, str):
                end_date = pd.to_datetime(end_date)
            
            # Añadir un día extra a end_data porque es exclusive para asegurar que incluye el rango completo
            hist = stock.history(
                start=start_date,
                end=end_date + timedelta(days=1)
            )
            
            if len(hist) > 0:
                min_price = hist['Low'].min()
                max_price = hist['High'].max()
                return min_price, max_price
            else:
                print(f"⚠️  No se encontraron datos de precio para {ticker}, pidiendo entrada manual")
                min_price = float(input("   Precio MÍNIMO alcanzado: ").replace(',', '.'))
                max_price = float(input("   Precio MÁXIMO alcanzado: ").replace(',', '.'))
                return min_price, max_price
        except Exception as e:
            print(f"❌ Error obteniendo precios para {ticker}: {e}")
            print("   Pidiendo entrada manual...")
            try:
                min_price = float(input("   Precio MÍNIMO alcanzado: ").replace(',', '.'))
                max_price = float(input("   Precio MÁXIMO alcanzado: ").replace(',', '.'))
                return min_price, max_price
            except ValueError:
                return None, None
    
    def ask_user_input(self, position_data):
        """Pregunta al usuario los datos que no están en el CSV"""
        ticker = position_data['Ticker']
        date = position_data['Date'].strftime('%d/%m/%Y')
        direction = position_data['Direction']
        
        print(f"\n{'='*60}")
        print(f"📊 Nueva posición detectada:")
        print(f"   Ticker: {ticker}")
        print(f"   Fecha entrada: {date}")
        print(f"   Dirección: {direction}")
        print(f"   Precio entrada: ${position_data['Entry']:.2f}")
        print(f"   Tamaño: {position_data['Size']:.0f}")
        if position_data['Exit'] is not None:
            print(f"   Fecha salida: {position_data['Exit date'].strftime('%d/%m/%Y')}")
            print(f"   Precio salida: ${position_data['Exit']:.2f}")
            print(f"   Estado: CERRADA ✓")
        else:
            print(f"   Estado: ABIERTA ⚠️")
        print(f"{'='*60}")
        
        # Preguntar si quiere añadir esta fila
        while True:
            response = input("\n¿Quieres añadir esta fila al diario? (y/n): ").strip().lower()
            if response == 'n':
                print("⏭️  Fila omitida")
                return None
            elif response == 'y':
                break
            else:
                print("⏭️  No entiendo esa respuesta, por favor intentalo de nuevo")
        
        # Preguntar Stop Loss en la moneda original
        while True:
            try:
                stop_input = input(f"💰 Stop Loss (en la moneda del activo): ")
                stop = float(stop_input.replace(',', '.'))
                
                # Convertir a USD si es necesario (usando el tipo de cambio de la primera transacción)
                positions = self.group_transactions_by_position()
                first_trans = None
                for pos in positions:
                    if pos['ticker'] == ticker and len(pos['transactions']) > 0:
                        first_trans = pos['transactions'][0]
                        break
                
                if first_trans is not None:
                    fx = first_trans['Tipo de cambio'] if pd.notna(first_trans['Tipo de cambio']) else 1.0
                    if fx != 1.0:
                        stop_usd = stop * fx
                        print(f"   → Stop en USD: ${stop_usd:.2f}")
                    else:
                        stop_usd = stop
                else:
                    stop_usd = stop
                
                break
            except ValueError:
                print("❌ Por favor introduce un número válido")
        
        # Preguntar AssetClass
        print("\n📋 AssetClass:")
        print("   1. Stock")
        print("   2. ETF")
        print("   3. Crypto")
        asset_class = input("Selecciona (1/2/3): ").strip()
        asset_class_map = {'1': 'STOCK', '2': 'ETF', '3': 'CRYPTO'}
        asset_class = asset_class_map.get(asset_class, 'STOCK')
        
        # Preguntar Setup
        print("\n🎯 Setup:")
        print("   1. Breakout")
        print("   2. News Catalyst")
        print("   3. Trend Continuation")
        setup = input("Selecciona (1/2/3): ").strip()
        setup_map = {'1': 'Breakout', '2': 'News Catalyst', '3': 'Trend Continuation'}
        setup = setup_map.get(setup, 'Breakout')
        
        # Preguntar Session
        print("\n🕐 Session:")
        print("   1. Open")
        print("   2. Midday")
        print("   3. Close")
        session = input("Selecciona (1/2/3): ").strip()
        session_map = {'1': 'Open', '2': 'Midday', '3': 'Close'}
        session = session_map.get(session, 'Open')
        
        # Preguntar MarketRegime
        print("\n📈 MarketRegime:")
        print("   1. Bull")
        print("   2. Bear")
        market_regime = input("Selecciona (1/2): ").strip()
        market_regime_map = {'1': 'Bull', '2': 'Bear'}
        market_regime = market_regime_map.get(market_regime, 'Bull')
        
        return {
            'Stop': stop_usd,
            'AssetClass': asset_class,
            'Setup': setup,
            'Session': session,
            'MarketRegime': market_regime,
            'Direction': direction
        }
    
    def calculate_metrics(self, position_data, user_input, min_price, max_price):
        """Calcula todas las métricas del trade (siempre LONG)"""
        entry = position_data['Entry']
        exit_price = position_data['Exit']
        stop = user_input['Stop']
        size = position_data['Size']
        fees = position_data['Fees']
        
        # RiskPerUnit
        risk_per_unit = abs(entry - stop)
        
        # RiskAmount
        risk_amount = risk_per_unit * size
        
        # PnL (solo si la posición está cerrada)
        pnl = None
        if exit_price is not None:
            pnl = (exit_price - entry) * size - fees
        
        # R
        r = pnl / risk_amount if pnl is not None and risk_amount > 0 else None
        
        # MAE (Maximum Adverse Excursion) - Para LONG: cuando el precio baja
        mae = None
        if min_price is not None and risk_per_unit > 0:
            mae = (entry - min_price) / risk_per_unit
        
        # MFE (Maximum Favorable Excursion) - Para LONG: cuando el precio sube
        mfe = None
        if max_price is not None and risk_per_unit > 0:
            mfe = (max_price - entry) / risk_per_unit
        
        # TimeInTrade (solo si la posición está cerrada)
        time_in_trade = None
        if position_data['Exit date'] is not None:
            time_in_trade = (position_data['Exit date'] - position_data['Date']).days
        
        # Slippage (siempre 0 por simplicidad)
        slippage = 0
        
        return {
            'RiskPerUnit': risk_per_unit,
            'RiskAmount': risk_amount,
            'PnL': pnl,
            'R': r,
            'MAE': mae,
            'MFE': mfe,
            'TimeInTradeMin': time_in_trade,
            'Slippage': slippage
        }
    
    def create_journal_row(self, position_data, user_input, metrics):
        """Crea una fila completa para el diario"""
        row = {
            'Date': position_data['Date'].strftime('%d/%m/%Y'),
            'ISIN': position_data['ISIN'],
            'Ticker': position_data['Ticker'],
            'AssetClass': user_input['AssetClass'],
            'Direction': user_input['Direction'],
            'Setup': user_input['Setup'],
            'Session': user_input['Session'],
            'MarketRegime': user_input['MarketRegime'],
            'Entry': round(position_data['Entry'], 2),
            'Stop': round(user_input['Stop'], 2),
            'Exit date': position_data['Exit date'].strftime('%d/%m/%Y') if position_data['Exit date'] is not None else '',
            'Exit': round(position_data['Exit'], 2) if position_data['Exit'] is not None else '',
            'Size': int(position_data['Size']),
            'Fees': round(position_data['Fees'], 2),
            'Slippage': metrics['Slippage'],
            'RiskPerUnit': round(metrics['RiskPerUnit'], 2),
            'RiskAmount': round(metrics['RiskAmount'], 2),
            'PnL': round(metrics['PnL'], 2) if metrics['PnL'] is not None else '',
            'R': round(metrics['R'], 4) if metrics['R'] is not None else '',
            'MAE': round(metrics['MAE'], 4) if metrics['MAE'] is not None else '',
            'MFE': round(metrics['MFE'], 4) if metrics['MFE'] is not None else '',
            'TimeInTradeMin': metrics['TimeInTradeMin'] if metrics['TimeInTradeMin'] is not None else '',
            'ErrorTag': '',
            'Notes': '',
            'ScreenshotURL': ''
        }
        
        return row
    
    def process_positions(self):
        """Procesa todas las posiciones y genera las nuevas filas"""
        positions = self.group_transactions_by_position()
        
        print(f"\n🔄 Procesando {len(positions)} posiciones...")
        
        for position in positions:
            # Calcular datos básicos de la posición
            position_data = self.calculate_position_data(position)
            
            # Obtener el ticker correcto para Yahoo Finance
            isin = position_data['ISIN']
            degiro_name = position_data['Ticker']
            correct_ticker = self.get_ticker_for_isin(isin, degiro_name)
            
            # Actualizar position_data con el ticker correcto
            position_data['Ticker'] = correct_ticker
            position_data['Ticker_Degiro'] = degiro_name  # Guardar el original por si acaso
            
            # Verificar si ya está en el diario
            if self.check_position_in_journal(position_data):
                print(f"✓ {position_data['Ticker']} ({position_data['Date'].strftime('%d/%m/%Y')}) ya está en el diario")
                continue
            
            # Preguntar datos al usuario
            user_input = self.ask_user_input(position_data)
            if user_input is None:
                continue
            
            # Obtener precios extremos (solo si la posición está cerrada)
            min_price = None
            max_price = None
            
            if position_data['Exit date'] is not None:
                if YFINANCE_AVAILABLE:
                    print(f"\n🌐 Obteniendo datos de precios de Yahoo Finance para {position_data['Ticker']}...")
                
                min_price, max_price = self.get_price_extremes(
                    position_data['Ticker'],  # Ahora usa el ticker correcto
                    position_data['Date'],
                    position_data['Exit date']
                )
                
                if min_price is not None:
                    print(f"   ✓ Precio mínimo: ${min_price:.2f}")
                    print(f"   ✓ Precio máximo: ${max_price:.2f}")
            
            # Calcular métricas
            metrics = self.calculate_metrics(position_data, user_input, min_price, max_price)
            
            # Crear fila del diario
            row = self.create_journal_row(position_data, user_input, metrics)
            
            self.new_rows.append(row)
            print(f"\n✅ Fila añadida para {position_data['Ticker']}")
    
    def save_output(self):
        """Guarda las nuevas filas en un CSV"""
        if len(self.new_rows) == 0:
            print("\n📝 No hay nuevas filas para añadir")
            return
        
        # Crear DataFrame con las nuevas filas
        df_new = pd.DataFrame(self.new_rows)
        
        # Ordenar por fecha
        df_new['Date_dt'] = pd.to_datetime(df_new['Date'], format='%d/%m/%Y')
        df_new = df_new.sort_values('Date_dt')
        df_new = df_new.drop('Date_dt', axis=1)

        # Asegurar que las columnas numÃ©ricas se exporten con separador decimal coma
        numeric_columns = [
            'Entry',
            'Stop',
            'Exit',
            'Fees',
            'RiskPerUnit',
            'RiskAmount',
            'PnL',
            'R',
            'MAE',
            'MFE',
        ]
        int_columns = [
            'Size',
            'Slippage',
            'TimeInTradeMin'
        ]
        for col in numeric_columns:
            if col in df_new.columns:
                df_new[col] = pd.to_numeric(df_new[col], errors='coerce')
        for col in int_columns:
            if col in df_new.columns:
                df_new[col] = pd.to_numeric(df_new[col], errors='coerce').astype('Int64')
        
        # Generar nombre de archivo con timestamp
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        output_file = f'Nuevas_Filas_Para_Copiar_{timestamp}.csv'
        
        # Guardar CSV
        df_new.to_csv(output_file, index=False, encoding='utf-8-sig', decimal=',', na_rep='')
        
        print(f"\n{'='*60}")
        print(f"✅ Archivo generado: {output_file}")
        print(f"📋 {len(self.new_rows)} nueva(s) fila(s) lista(s) para copiar")
        print(f"{'='*60}")
        print("\n📌 Instrucciones:")
        print("   1. Abre el archivo CSV generado")
        print("   2. Copia las filas")
        print("   3. Pega en tu diario de trading (hoja Trades_Daily)")
        print("   4. Verifica que las fórmulas se actualicen correctamente")
        
        return output_file
    
    def run(self):
        """Ejecuta el proceso completo"""
        try:
            self.load_data()
            self.process_positions()
            output_file = self.save_output()
            return output_file
        except Exception as e:
            print(f"\n❌ Error: {e}")
            import traceback
            traceback.print_exc()
            return None


def main():
    """Función principal"""
    print("=" * 60)
    print("🚀 AUTOMATIZACIÓN DEL DIARIO DE TRADING")
    print("=" * 60)
    
    # Rutas de archivos
    csv_path = input("\n📁 Ruta del archivo CSV de Degiro (o Enter para usar el predeterminado): ").strip()
    if not csv_path:
        csv_path = "/mnt/user-data/uploads/Transactions__2_.csv"
    
    excel_path = input("📁 Ruta del archivo Excel del diario (o Enter para usar el predeterminado): ").strip()
    if not excel_path:
        excel_path = "/mnt/user-data/uploads/Trading_Journal_JeffAligned.xlsx"
    
    # Crear automatizador
    automation = TradingJournalAutomation(csv_path, excel_path)
    
    # Ejecutar
    output_file = automation.run()
    
    if output_file:
        print("\n✨ Proceso completado exitosamente")
    else:
        print("\n⚠️  El proceso finalizó con errores")


if __name__ == "__main__":
    main()
