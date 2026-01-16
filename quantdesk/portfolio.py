"""
Portfolio Management Module
Handles stock and options positions with detailed leg configuration
"""
import logging
import sqlite3
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from quantdesk.utils import (
    validate_portfolio_position,
    validate_options_position,
    ValidationError
)
from quantdesk.analytics import (
    RiskMetrics,
    PerformanceMetrics
)
from quantdesk.diversification import DiversificationAnalysis

logger = logging.getLogger(__name__)


class PortfolioManager:
    """Manage portfolio positions (stocks and options)"""
    
    def __init__(self, db_path: str = "quantdesk.db"):
        self.db_path = db_path
        self._init_db()
    
    def _init_db(self):
        """Initialize portfolio database tables with optimizations"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # Optimize SQLite settings for better performance
            cursor.execute('PRAGMA journal_mode=WAL')  # Write-Ahead Logging
            cursor.execute('PRAGMA synchronous=NORMAL')
            cursor.execute('PRAGMA cache_size=10000')  # 10MB cache
            cursor.execute('PRAGMA temp_store=MEMORY')
            cursor.execute('PRAGMA foreign_keys=ON')
            
            # Stock positions table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS portfolio_stocks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    entry_price REAL NOT NULL,
                    entry_date TEXT NOT NULL,
                    current_price REAL,
                    last_updated TEXT,
                    notes TEXT,
                    UNIQUE(symbol, entry_date)
                )
            ''')
            
            # Options positions table (with leg details)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS portfolio_options (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    strategy_name TEXT,
                    underlying_symbol TEXT NOT NULL,
                    leg_type TEXT NOT NULL,
                    option_type TEXT NOT NULL,
                    strike_price REAL NOT NULL,
                    expiry_date TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    entry_price REAL NOT NULL,
                    entry_date TEXT NOT NULL,
                    current_price REAL,
                    last_updated TEXT,
                    notes TEXT
                )
            ''')
            
            # Portfolio analytics cache
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS portfolio_analytics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    total_value REAL,
                    total_cost REAL,
                    total_pnl REAL,
                    pnl_percentage REAL,
                    stock_value REAL,
                    options_value REAL,
                    analytics_data TEXT,
                    UNIQUE(timestamp)
                )
            ''')
            
            # Create indexes for frequently queried columns
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_portfolio_stocks_symbol ON portfolio_stocks(symbol)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_portfolio_stocks_entry_date ON portfolio_stocks(entry_date)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_portfolio_options_underlying ON portfolio_options(underlying_symbol)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_portfolio_options_strategy ON portfolio_options(strategy_name)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_portfolio_options_expiry ON portfolio_options(expiry_date)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_portfolio_analytics_timestamp ON portfolio_analytics(timestamp)')
            
            conn.commit()
    
    # ========================================================================
    # STOCK POSITIONS
    # ========================================================================
    
    def add_stock_position(self, symbol: str, quantity: int, entry_price: float,
                          entry_date: Optional[str] = None, notes: str = "") -> bool:
        """
        Add a stock position to portfolio
        
        Args:
            symbol: Stock symbol (e.g., 'RELIANCE.NS')
            quantity: Number of shares
            entry_price: Entry price per share
            entry_date: Entry date in ISO format (optional, defaults to now)
            notes: Additional notes (optional)
            
        Returns:
            True if successful, False otherwise
            
        Raises:
            ValidationError: If input validation fails
        """
        try:
            # Validate inputs
            is_valid, error_msg, normalized = validate_portfolio_position(
                symbol, quantity, entry_price, entry_date
            )
            if not is_valid:
                raise ValidationError(f"Invalid portfolio position: {error_msg}")
            
            # Use normalized values
            symbol = normalized['symbol']
            quantity = normalized['quantity']
            entry_price = normalized['entry_price']
            entry_date = normalized.get('entry_date') or datetime.now().isoformat()
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT OR REPLACE INTO portfolio_stocks
                    (symbol, quantity, entry_price, entry_date, notes, last_updated)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', (symbol, quantity, entry_price, entry_date, notes, datetime.now().isoformat()))
                
                conn.commit()
            
            logger.info(f"Added stock position: {symbol} x{quantity} @ Rs{entry_price}")
            return True
        except Exception as e:
            logger.error(f"Error adding stock position: {e}")
            return False
    
    def update_stock_price(self, symbol: str, current_price: float) -> bool:
        """Update current price for stock positions"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    UPDATE portfolio_stocks
                    SET current_price = ?, last_updated = ?
                    WHERE symbol = ?
                ''', (current_price, datetime.now().isoformat(), symbol))
                
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error updating stock price: {e}")
            return False
    
    def get_stock_positions(self) -> List[Dict]:
        """Get all stock positions"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT * FROM portfolio_stocks
                    ORDER BY entry_date DESC
                ''')
                
                rows = cursor.fetchall()
                columns = [desc[0] for desc in cursor.description]
                
                positions = []
                for row in rows:
                    pos = dict(zip(columns, row))
                    # Calculate P&L
                    if pos['current_price']:
                        pos['current_value'] = pos['quantity'] * pos['current_price']
                        pos['cost_basis'] = pos['quantity'] * pos['entry_price']
                        pos['pnl'] = pos['current_value'] - pos['cost_basis']
                        pos['pnl_percentage'] = (pos['pnl'] / pos['cost_basis'] * 100) if pos['cost_basis'] > 0 else 0
                    else:
                        pos['current_value'] = None
                        pos['cost_basis'] = pos['quantity'] * pos['entry_price']
                        pos['pnl'] = None
                        pos['pnl_percentage'] = None
                    
                    positions.append(pos)
                
                return positions
        except Exception as e:
            logger.error(f"Error getting stock positions: {e}")
            return []
    
    def delete_stock_position(self, position_id: int) -> bool:
        """Delete a stock position"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('DELETE FROM portfolio_stocks WHERE id = ?', (position_id,))
                
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error deleting stock position: {e}")
            return False
    
    # ========================================================================
    # OPTIONS POSITIONS
    # ========================================================================
    
    def add_options_position(self, underlying_symbol: str, option_type: str,
                            strike_price: float, expiry_date: str, quantity: int,
                            entry_price: float, leg_type: str = "single",
                            strategy_name: str = "", entry_date: Optional[str] = None,
                            notes: str = "") -> bool:
        """
        Add an options position with leg details
        
        Args:
            underlying_symbol: Stock/index symbol (e.g., 'RELIANCE.NS', 'NIFTY')
            option_type: 'CE' (Call) or 'PE' (Put)
            strike_price: Strike price of the option
            expiry_date: Expiry date (YYYY-MM-DD format)
            quantity: Number of contracts (positive for long, negative for short)
            entry_price: Entry price per contract
            leg_type: 'single', 'long', 'short' (for multi-leg strategies)
            strategy_name: Name of strategy if part of multi-leg (e.g., 'Straddle', 'Strangle')
            entry_date: Entry date (defaults to now)
            notes: Additional notes
            
        Returns:
            True if successful, False otherwise
            
        Raises:
            ValidationError: If input validation fails
        """
        try:
            # Validate inputs
            is_valid, error_msg, normalized = validate_options_position(
                underlying_symbol, option_type, strike_price, expiry_date, quantity, entry_price
            )
            if not is_valid:
                raise ValidationError(f"Invalid options position: {error_msg}")
            
            # Use normalized values
            underlying_symbol = normalized['underlying_symbol']
            option_type = normalized['option_type']
            strike_price = normalized['strike_price']
            expiry_date = normalized['expiry_date']
            quantity = normalized['quantity']
            entry_price = normalized['entry_price']
            entry_date = entry_date or datetime.now().isoformat()
            
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO portfolio_options
                    (strategy_name, underlying_symbol, leg_type, option_type, strike_price,
                     expiry_date, quantity, entry_price, entry_date, notes, last_updated)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (strategy_name, underlying_symbol, leg_type, option_type, strike_price,
                      expiry_date, quantity, entry_price, entry_date, notes,
                      datetime.now().isoformat()))
                
                conn.commit()
            
            logger.info(f"Added options position: {underlying_symbol} {option_type} {strike_price} x{quantity} @ Rs{entry_price}")
            return True
        except Exception as e:
            logger.error(f"Error adding options position: {e}")
            return False
    
    def update_options_price(self, position_id: int, current_price: float) -> bool:
        """Update current price for an options position"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    UPDATE portfolio_options
                    SET current_price = ?, last_updated = ?
                    WHERE id = ?
                ''', (current_price, datetime.now().isoformat(), position_id))
                
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error updating options price: {e}")
            return False
    
    def get_options_positions(self) -> List[Dict]:
        """Get all options positions"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT * FROM portfolio_options
                    ORDER BY entry_date DESC, strategy_name, leg_type
                ''')
                
                rows = cursor.fetchall()
                columns = [desc[0] for desc in cursor.description]
                
                positions = []
                for row in rows:
                    pos = dict(zip(columns, row))
                    # Calculate P&L
                    if pos['current_price']:
                        # Options: quantity is in lots, each lot = 50 shares for stocks, varies for indices
                        lot_size = 50  # Default for stocks, can be customized
                        pos['current_value'] = pos['quantity'] * pos['current_price'] * lot_size
                        pos['cost_basis'] = pos['quantity'] * pos['entry_price'] * lot_size
                        pos['pnl'] = pos['current_value'] - pos['cost_basis']
                        pos['pnl_percentage'] = (pos['pnl'] / pos['cost_basis'] * 100) if pos['cost_basis'] > 0 else 0
                    else:
                        pos['current_value'] = None
                        pos['cost_basis'] = pos['quantity'] * pos['entry_price'] * 50  # Default lot size
                        pos['pnl'] = None
                        pos['pnl_percentage'] = None
                    
                    positions.append(pos)
                
                return positions
        except Exception as e:
            logger.error(f"Error getting options positions: {e}")
            return []
    
    def get_options_by_strategy(self) -> Dict[str, List[Dict]]:
        """Group options positions by strategy"""
        positions = self.get_options_positions()
        strategies = {}
        
        for pos in positions:
            strategy = pos['strategy_name'] or 'Single'
            if strategy not in strategies:
                strategies[strategy] = []
            strategies[strategy].append(pos)
        
        return strategies
    
    def delete_options_position(self, position_id: int) -> bool:
        """Delete an options position"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('DELETE FROM portfolio_options WHERE id = ?', (position_id,))
                
                conn.commit()
            return True
        except Exception as e:
            logger.error(f"Error deleting options position: {e}")
            return False
    
    def clear_all_positions(self) -> Dict[str, int]:
        """Clear all portfolio positions (stocks and options)"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Get counts before deletion
                cursor.execute('SELECT COUNT(*) FROM portfolio_stocks')
                stock_count = cursor.fetchone()[0]
                
                cursor.execute('SELECT COUNT(*) FROM portfolio_options')
                options_count = cursor.fetchone()[0]
                
                # Delete all positions
                cursor.execute('DELETE FROM portfolio_stocks')
                cursor.execute('DELETE FROM portfolio_options')
                
                # Also clear analytics cache
                cursor.execute('DELETE FROM portfolio_analytics')
                
                conn.commit()
                
                return {
                    'stocks_deleted': stock_count,
                    'options_deleted': options_count,
                    'total_deleted': stock_count + options_count
                }
        except Exception as e:
            logger.error(f"Error clearing all positions: {e}")
            return {'stocks_deleted': 0, 'options_deleted': 0, 'total_deleted': 0}
    
    # ========================================================================
    # PORTFOLIO ANALYTICS
    # ========================================================================
    
    def calculate_portfolio_value(self, data_loader=None) -> Dict:
        """Calculate total portfolio value and P&L"""
        stock_positions = self.get_stock_positions()
        options_positions = self.get_options_positions()
        
        # Update prices if data_loader is provided
        if data_loader:
            # Update stock prices
            for pos in stock_positions:
                try:
                    current_price = data_loader.get_current_price(pos['symbol'])
                    if current_price:
                        self.update_stock_price(pos['symbol'], current_price)
                except Exception:
                    # Ignore price update errors for individual positions
                    pass
            
            # Update options prices (would need option chain data)
            # This is complex and would require matching strike/expiry
        
        # Re-fetch with updated prices
        stock_positions = self.get_stock_positions()
        options_positions = self.get_options_positions()
        
        # Calculate totals
        total_stock_cost = sum(p['cost_basis'] for p in stock_positions)
        total_stock_value = sum(p['current_value'] or 0 for p in stock_positions if p['current_value'])
        total_stock_pnl = total_stock_value - total_stock_cost
        
        total_options_cost = sum(p['cost_basis'] for p in options_positions)
        total_options_value = sum(p['current_value'] or 0 for p in options_positions if p['current_value'])
        total_options_pnl = total_options_value - total_options_cost
        
        total_cost = total_stock_cost + total_options_cost
        total_value = total_stock_value + total_options_value
        total_pnl = total_stock_pnl + total_options_pnl
        total_pnl_pct = (total_pnl / total_cost * 100) if total_cost > 0 else 0
        
        return {
            'total_cost': total_cost,
            'total_value': total_value,
            'total_pnl': total_pnl,
            'total_pnl_percentage': total_pnl_pct,
            'stock_cost': total_stock_cost,
            'stock_value': total_stock_value,
            'stock_pnl': total_stock_pnl,
            'options_cost': total_options_cost,
            'options_value': total_options_value,
            'options_pnl': total_options_pnl,
            'stock_count': len(stock_positions),
            'options_count': len(options_positions),
            'timestamp': datetime.now().isoformat()
        }
    
    def get_portfolio_insights(self, data_loader, technical_signals, config=None) -> Dict:
        """Get portfolio insights with technical indicators and advanced analytics"""
        stock_positions = self.get_stock_positions()
        options_positions = self.get_options_positions()
        
        portfolio_summary = self.calculate_portfolio_value(data_loader)
        
        insights = {
            'portfolio_summary': portfolio_summary,
            'stock_analysis': [],
            'options_analysis': [],
            'risk_metrics': {},
            'advanced_risk_metrics': {},
            'performance_metrics': {},
            'recommendations': []
        }
        
        # Analyze each stock position
        for pos in stock_positions:
            try:
                symbol = pos['symbol']
                
                # Get technical data
                df = data_loader.get_ohlcv(symbol, period="6mo")
                if df.empty or len(df) < 20:
                    continue
                
                # Get technical signals
                tech_sigs = technical_signals.analyze(df)
                current_price = data_loader.get_current_price(symbol) or pos.get('current_price')
                
                if not current_price:
                    continue
                
                # Calculate position metrics
                entry_price = pos['entry_price']
                quantity = pos['quantity']
                cost_basis = entry_price * quantity
                current_value = current_price * quantity
                pnl = current_value - cost_basis
                pnl_pct = (pnl / cost_basis * 100) if cost_basis > 0 else 0
                
                # Extract key signals
                rsi_signal = tech_sigs.get('rsi', (False, 0, ''))
                macd_signal = tech_sigs.get('macd', (False, 0, ''))
                breakout_signal = tech_sigs.get('breakout', (False, 0, ''))
                
                stock_analysis = {
                    'symbol': symbol,
                    'quantity': quantity,
                    'entry_price': entry_price,
                    'current_price': current_price,
                    'cost_basis': cost_basis,
                    'current_value': current_value,
                    'pnl': pnl,
                    'pnl_percentage': pnl_pct,
                    'technical_signals': {
                        'rsi': {
                            'triggered': rsi_signal[0],
                            'strength': rsi_signal[1],
                            'reason': rsi_signal[2]
                        },
                        'macd': {
                            'triggered': macd_signal[0],
                            'strength': macd_signal[1],
                            'reason': macd_signal[2]
                        },
                        'breakout': {
                            'triggered': breakout_signal[0],
                            'strength': breakout_signal[1],
                            'reason': breakout_signal[2]
                        }
                    },
                    'recommendation': self._generate_stock_recommendation(
                        pnl_pct, rsi_signal, macd_signal, breakout_signal
                    )
                }
                
                insights['stock_analysis'].append(stock_analysis)
                
            except Exception as e:
                logger.error(f"Error analyzing stock {pos.get('symbol')}: {e}")
                continue
        
        # Analyze options positions
        for pos in options_positions:
            try:
                option_analysis = {
                    'id': pos['id'],
                    'underlying': pos['underlying_symbol'],
                    'option_type': pos['option_type'],
                    'strike': pos['strike_price'],
                    'expiry': pos['expiry_date'],
                    'quantity': pos['quantity'],
                    'entry_price': pos['entry_price'],
                    'current_price': pos.get('current_price'),
                    'strategy': pos['strategy_name'] or 'Single',
                    'days_to_expiry': self._days_to_expiry(pos['expiry_date']),
                    'recommendation': self._generate_options_recommendation(pos)
                }
                
                insights['options_analysis'].append(option_analysis)
                
            except Exception as e:
                logger.error(f"Error analyzing options position: {e}")
                continue
        
        # Calculate basic risk metrics
        insights['risk_metrics'] = self._calculate_risk_metrics(insights)
        
        # Calculate advanced risk metrics
        insights['advanced_risk_metrics'] = self._calculate_advanced_risk_metrics(
            insights, data_loader
        )
        
        # Calculate advanced performance metrics
        insights['performance_metrics'] = self._calculate_performance_metrics(
            insights, data_loader
        )
        
        # Generate overall recommendations
        insights['recommendations'] = self._generate_portfolio_recommendations(insights)
        
        # Diversification analysis
        diversification = {}
        try:
            if config and len(stock_positions) > 1:
                div_analyzer = DiversificationAnalysis(config, data_loader)
                symbols = [pos['symbol'] for pos in stock_positions]
                diversification = div_analyzer.analyze_portfolio(symbols)
        except Exception as e:
            logger.debug(f"Error calculating diversification: {e}")
        
        insights['diversification'] = diversification
        
        return insights
    
    def _generate_stock_recommendation(self, pnl_pct: float, rsi_sig: Tuple,
                                      macd_sig: Tuple, breakout_sig: Tuple) -> str:
        """Generate recommendation for stock position"""
        recommendations = []
        
        # P&L based
        if pnl_pct > 10:
            recommendations.append("Consider taking partial profits")
        elif pnl_pct < -10:
            recommendations.append("Review stop-loss, consider exit if trend reverses")
        
        # Technical signals
        if rsi_sig[0] and rsi_sig[1] > 0.7:
            if 'overbought' in rsi_sig[2].lower():
                recommendations.append("RSI overbought - consider profit booking")
            elif 'oversold' in rsi_sig[2].lower():
                recommendations.append("RSI oversold - potential bounce opportunity")
        
        if macd_sig[0] and macd_sig[1] < -0.5:
            recommendations.append("MACD bearish - monitor closely")
        elif macd_sig[0] and macd_sig[1] > 0.5:
            recommendations.append("MACD bullish - trend strengthening")
        
        if breakout_sig[0] and breakout_sig[1] > 0.7:
            recommendations.append("Breakout confirmed - trend continuation likely")
        
        return "; ".join(recommendations) if recommendations else "Hold - monitor technical levels"
    
    def _generate_options_recommendation(self, position: Dict) -> str:
        """Generate recommendation for options position"""
        days_to_expiry = self._days_to_expiry(position['expiry_date'])
        current_price = position.get('current_price')
        entry_price = position['entry_price']
        
        recommendations = []
        
        if days_to_expiry < 7:
            recommendations.append("⚠️ Expiring soon - consider exit or rollover")
        
        if current_price:
            pnl_pct = ((current_price - entry_price) / entry_price * 100) if entry_price > 0 else 0
            if pnl_pct > 50:
                recommendations.append("Strong profit - consider booking")
            elif pnl_pct < -50:
                recommendations.append("Deep loss - consider exit to limit further loss")
        
        if position['option_type'] == 'CE' and days_to_expiry < 14:
            recommendations.append("Call option - monitor underlying price movement")
        elif position['option_type'] == 'PE' and days_to_expiry < 14:
            recommendations.append("Put option - monitor underlying price movement")
        
        return "; ".join(recommendations) if recommendations else "Hold - monitor expiry and underlying"
    
    def _days_to_expiry(self, expiry_date: str) -> int:
        """Calculate days to expiry"""
        if not expiry_date:
            return 0
        
        try:
            # Try different date formats (including NSE format: 25-Nov-2025)
            expiry = None
            date_formats = [
                '%Y-%m-%d',           # 2025-11-25
                '%Y-%m-%dT%H:%M:%S',  # 2025-11-25T10:30:00
                '%d-%m-%Y',           # 25-11-2025
                '%d-%b-%Y',           # 25-Nov-2025 (NSE format)
                '%d-%B-%Y',           # 25-November-2025
                '%m/%d/%Y',           # 11/25/2025
                '%d/%m/%Y',           # 25/11/2025
            ]
            
            # Clean the date string (remove time if present)
            date_str = expiry_date.split('T')[0].strip()
            
            for fmt in date_formats:
                try:
                    expiry = datetime.strptime(date_str, fmt).date()
                    break
                except ValueError:
                    continue
            
            if expiry is None:
                logger.warning(f"Could not parse expiry date: {expiry_date}")
                return 0
            
            today = date.today()
            days = (expiry - today).days
            
            # Return 0 if expired (negative days)
            return max(0, days)
        except Exception as e:
            logger.error(f"Error calculating days to expiry for {expiry_date}: {e}")
            return 0
    
    def _calculate_risk_metrics(self, insights: Dict) -> Dict:
        """Calculate portfolio risk metrics"""
        portfolio_summary = insights['portfolio_summary']
        stock_analysis = insights['stock_analysis']
        
        # Concentration risk (top 3 positions)
        if stock_analysis:
            sorted_stocks = sorted(stock_analysis, key=lambda x: x.get('current_value', 0), reverse=True)
            top3_value = sum(s['current_value'] for s in sorted_stocks[:3])
            concentration = (top3_value / portfolio_summary['total_value'] * 100) if portfolio_summary['total_value'] > 0 else 0
        else:
            concentration = 0
        
        # Win rate
        winning_positions = sum(1 for s in stock_analysis if s.get('pnl', 0) > 0)
        total_positions = len(stock_analysis)
        win_rate = (winning_positions / total_positions * 100) if total_positions > 0 else 0
        
        # Average P&L
        avg_pnl = sum(s.get('pnl', 0) for s in stock_analysis) / total_positions if total_positions > 0 else 0
        
        return {
            'concentration_risk': round(concentration, 2),
            'win_rate': round(win_rate, 2),
            'average_pnl': round(avg_pnl, 2),
            'total_positions': total_positions,
            'winning_positions': winning_positions
        }
    
    def rebalance_portfolio(self, target_weights: Dict[str, float], 
                           current_portfolio_value: float,
                           data_loader = None,
                           rebalance_threshold: float = 0.05) -> Dict:
        """
        Rebalance portfolio to target weights
        
        Args:
            target_weights: Dictionary of {symbol: target_weight} (weights should sum to 1.0)
            current_portfolio_value: Current total portfolio value
            data_loader: DataLoader instance for getting current prices
            rebalance_threshold: Minimum deviation from target to trigger rebalance (default 5%)
        
        Returns:
            Dictionary with rebalancing recommendations
        """
        stock_positions = self.get_stock_positions()
        
        if not stock_positions or not data_loader:
            return {'error': 'No positions or data loader provided'}
        
        recommendations = []
        total_value = current_portfolio_value
        
        for pos in stock_positions:
            symbol = pos['symbol']
            current_value = pos.get('current_value', 0) or (pos.get('entry_price', 0) * pos.get('quantity', 0))
            current_weight = current_value / total_value if total_value > 0 else 0
            target_weight = target_weights.get(symbol, 0)
            
            deviation = abs(current_weight - target_weight)
            
            if deviation > rebalance_threshold:
                target_value = total_value * target_weight
                adjustment_value = target_value - current_value
                
                # Get current price
                current_price = data_loader.get_current_price(symbol) or pos.get('current_price', 0)
                if current_price > 0:
                    adjustment_shares = int(adjustment_value / current_price)
                    
                    recommendations.append({
                        'symbol': symbol,
                        'action': 'BUY' if adjustment_shares > 0 else 'SELL',
                        'shares': abs(adjustment_shares),
                        'current_weight': round(current_weight * 100, 2),
                        'target_weight': round(target_weight * 100, 2),
                        'deviation': round(deviation * 100, 2),
                        'adjustment_value': round(abs(adjustment_value), 2),
                        'current_price': round(current_price, 2)
                    })
        
        return {
            'recommendations': recommendations,
            'total_rebalance_value': sum(abs(r['adjustment_value']) for r in recommendations),
            'num_positions_to_rebalance': len(recommendations)
        }
    
    def _generate_portfolio_recommendations(self, insights: Dict) -> List[str]:
        """Generate overall portfolio recommendations"""
        recommendations = []
        portfolio_summary = insights['portfolio_summary']
        risk_metrics = insights['risk_metrics']
        
        # Overall P&L
        if portfolio_summary['total_pnl_percentage'] > 15:
            recommendations.append("✅ Portfolio performing well - consider rebalancing")
        elif portfolio_summary['total_pnl_percentage'] < -10:
            recommendations.append("⚠️ Portfolio underperforming - review positions and risk management")
        
        # Concentration risk
        if risk_metrics['concentration_risk'] > 60:
            recommendations.append("⚠️ High concentration risk - consider diversification")
        
        # Win rate
        if risk_metrics['win_rate'] < 40:
            recommendations.append("⚠️ Low win rate - review entry/exit strategy")
        
        # Options expiry
        options_analysis = insights['options_analysis']
        expiring_soon = [o for o in options_analysis if o['days_to_expiry'] < 7]
        if expiring_soon:
            recommendations.append(f"⚠️ {len(expiring_soon)} options positions expiring within 7 days - review")
        
        return recommendations
    
    def _calculate_advanced_risk_metrics(self, insights: Dict, data_loader) -> Dict:
        """Calculate advanced risk metrics (VaR, CVaR, Beta, Alpha, Correlation)"""
        try:
            stock_positions = insights.get('stock_analysis', [])
            if not stock_positions:
                return {}
            
            # Get returns for all positions
            returns_dict = {}
            weights = {}
            portfolio_value = insights['portfolio_summary']['total_value']
            
            for stock in stock_positions:
                symbol = stock['symbol']
                current_value = stock.get('current_value', 0)
                
                if current_value <= 0 or portfolio_value <= 0:
                    continue
                
                # Get historical returns
                try:
                    df = data_loader.get_ohlcv(symbol, period="1y")
                    if df.empty or len(df) < 30:
                        continue
                    
                    returns = df['Close'].pct_change().dropna()
                    returns_dict[symbol] = returns
                    weights[symbol] = current_value / portfolio_value
                except Exception as e:
                    logger.debug(f"Could not get returns for {symbol}: {e}")
                    continue
            
            if not returns_dict:
                return {}
            
            # Create returns DataFrame
            returns_df = pd.DataFrame(returns_dict)
            returns_df = returns_df.dropna()
            
            if returns_df.empty or len(returns_df) < 30:
                return {}
            
            # Calculate portfolio returns
            portfolio_returns = pd.Series(0.0, index=returns_df.index)
            for symbol, weight in weights.items():
                if symbol in returns_df.columns:
                    portfolio_returns += weight * returns_df[symbol]
            
            # Calculate advanced metrics
            var_95 = RiskMetrics.calculate_var(portfolio_returns, 0.95, 'historical')
            var_99 = RiskMetrics.calculate_var(portfolio_returns, 0.99, 'historical')
            cvar_95 = RiskMetrics.calculate_cvar(portfolio_returns, 0.95)
            cvar_99 = RiskMetrics.calculate_cvar(portfolio_returns, 0.99)
            
            # Beta and Alpha (vs Nifty 50)
            try:
                nifty_df = data_loader.get_ohlcv("^NSEI", period="1y")
                if not nifty_df.empty and len(nifty_df) >= 30:
                    nifty_returns = nifty_df['Close'].pct_change().dropna()
                    # Align indices
                    aligned = pd.DataFrame({
                        'portfolio': portfolio_returns,
                        'nifty': nifty_returns
                    }).dropna()
                    
                    if len(aligned) >= 30:
                        beta = RiskMetrics.calculate_beta(
                            aligned['portfolio'], aligned['nifty']
                        )
                        alpha = RiskMetrics.calculate_alpha(
                            aligned['portfolio'], aligned['nifty']
                        )
                    else:
                        beta = 1.0
                        alpha = 0.0
                else:
                    beta = 1.0
                    alpha = 0.0
            except Exception:
                beta = 1.0
                alpha = 0.0
            
            # Correlation matrix
            correlation_matrix = RiskMetrics.calculate_correlation_matrix(returns_df)
            
            # Risk decomposition
            risk_decomp = RiskMetrics.calculate_portfolio_risk_decomposition(
                weights, returns_df, portfolio_value
            )
            
            return {
                'var_95': round(var_95, 2),
                'var_99': round(var_99, 2),
                'cvar_95': round(cvar_95, 2),
                'cvar_99': round(cvar_99, 2),
                'beta': beta,
                'alpha': alpha,
                'correlation_matrix': correlation_matrix.to_dict() if not correlation_matrix.empty else {},
                'risk_decomposition': risk_decomp,
                'portfolio_volatility': round(portfolio_returns.std() * np.sqrt(252) * 100, 2)
            }
        except Exception as e:
            logger.error(f"Error calculating advanced risk metrics: {e}")
            return {}
    
    def _calculate_performance_metrics(self, insights: Dict, data_loader) -> Dict:
        """Calculate advanced performance metrics"""
        try:
            stock_positions = insights.get('stock_analysis', [])
            if not stock_positions:
                return {}
            
            # Get portfolio returns
            returns_dict = {}
            portfolio_value = insights['portfolio_summary']['total_value']
            weights = {}
            
            for stock in stock_positions:
                symbol = stock['symbol']
                current_value = stock.get('current_value', 0)
                
                if current_value <= 0 or portfolio_value <= 0:
                    continue
                
                try:
                    df = data_loader.get_ohlcv(symbol, period="1y")
                    if df.empty or len(df) < 30:
                        continue
                    
                    returns = df['Close'].pct_change().dropna()
                    returns_dict[symbol] = returns
                    weights[symbol] = current_value / portfolio_value
                except Exception:
                    continue
            
            if not returns_dict:
                return {}
            
            returns_df = pd.DataFrame(returns_dict)
            returns_df = returns_df.dropna()
            
            if returns_df.empty or len(returns_df) < 30:
                return {}
            
            # Calculate portfolio returns
            portfolio_returns = pd.Series(0.0, index=returns_df.index)
            for symbol, weight in weights.items():
                if symbol in returns_df.columns:
                    portfolio_returns += weight * returns_df[symbol]
            
            # Calculate metrics
            sortino = PerformanceMetrics.calculate_sortino_ratio(portfolio_returns)
            calmar = PerformanceMetrics.calculate_calmar_ratio(portfolio_returns)
            
            # Information ratio (vs Nifty)
            try:
                nifty_df = data_loader.get_ohlcv("^NSEI", period="1y")
                if not nifty_df.empty and len(nifty_df) >= 30:
                    nifty_returns = nifty_df['Close'].pct_change().dropna()
                    aligned = pd.DataFrame({
                        'portfolio': portfolio_returns,
                        'nifty': nifty_returns
                    }).dropna()
                    
                    if len(aligned) >= 30:
                        info_ratio = PerformanceMetrics.calculate_information_ratio(
                            aligned['portfolio'], aligned['nifty']
                        )
                    else:
                        info_ratio = 0.0
                else:
                    info_ratio = 0.0
            except Exception:
                info_ratio = 0.0
            
            return {
                'sortino_ratio': sortino,
                'calmar_ratio': calmar,
                'information_ratio': info_ratio
            }
        except Exception as e:
            logger.error(f"Error calculating performance metrics: {e}")
            return {}

