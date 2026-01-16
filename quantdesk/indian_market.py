"""
Indian Market-Specific Features Module
F&O identification, circuit filters, delivery analysis, settlement awareness
"""
import logging
from typing import Dict, List, Optional, Any
from datetime import datetime, timedelta
import warnings

import requests

logger = logging.getLogger(__name__)
warnings.filterwarnings('ignore', category=RuntimeWarning)


class IndianMarketFeatures:
    """Indian market-specific features and analysis"""
    
    # F&O stocks list (major ones - full list would be from NSE)
    FNO_STOCKS = [
        'RELIANCE.NS', 'TCS.NS', 'HDFCBANK.NS', 'INFY.NS', 'HINDUNILVR.NS',
        'ICICIBANK.NS', 'BHARTIARTL.NS', 'SBIN.NS', 'BAJFINANCE.NS', 'ITC.NS',
        'LT.NS', 'HCLTECH.NS', 'AXISBANK.NS', 'MARUTI.NS', 'SUNPHARMA.NS',
        'ONGC.NS', 'TITAN.NS', 'NTPC.NS', 'ULTRACEMCO.NS', 'WIPRO.NS',
        # Add more as needed
    ]
    
    def __init__(self, config: Optional[Dict] = None, data_loader=None):
        self.config = config or {}
        self.data_loader = data_loader
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        
    def is_fno_stock(self, symbol: str) -> bool:
        """Check if stock is in F&O"""
        return symbol in self.FNO_STOCKS
    
    def get_fno_liquidity(self, symbol: str) -> Dict[str, Any]:
        """
        Get F&O liquidity metrics
        
        Note: Placeholder - requires NSE F&O data
        
        Returns:
            Dictionary with F&O liquidity data
        """
        if not self.is_fno_stock(symbol):
            return {
                'symbol': symbol,
                'is_fno': False,
                'liquidity': 'N/A'
            }
        
        # TODO: Implement actual F&O liquidity fetching
        # This would require NSE F&O API or web scraping
        
        return {
            'symbol': symbol,
            'is_fno': True,
            'avg_oi': 0,
            'avg_volume': 0,
            'liquidity': 'Unknown'
        }
    
    def check_circuit_status(self, symbol: str, data_loader=None) -> Dict[str, Any]:
        """
        Check if stock is in upper/lower circuit
        
        Note: Placeholder - requires real-time price data
        
        Returns:
            Dictionary with circuit status
        """
        if not data_loader:
            return {}
        
        try:
            # Get current and previous day data
            df = data_loader.get_ohlcv(symbol, period="5d")
            if df.empty or len(df) < 2:
                return {}
            
            latest = df.iloc[-1]
            prev = df.iloc[-2]
            
            current_price = latest['Close']
            prev_close = prev['Close']
            high = latest['High']
            low = latest['Low']
            
            # Calculate price change
            change_pct = ((current_price - prev_close) / prev_close) * 100 if prev_close > 0 else 0
            
            # Circuit detection (simplified - actual detection needs real-time data)
            # Upper circuit: price hits high and stays there, +20% or +10% or +5%
            # Lower circuit: price hits low and stays there, -20% or -10% or -5%
            
            circuit_type = None
            if abs(change_pct) >= 19.5:  # Near 20% circuit
                circuit_type = 'Upper Circuit' if change_pct > 0 else 'Lower Circuit'
            elif abs(change_pct) >= 9.5:  # Near 10% circuit
                circuit_type = 'Upper Circuit' if change_pct > 0 else 'Lower Circuit'
            elif abs(change_pct) >= 4.5:  # Near 5% circuit
                circuit_type = 'Upper Circuit' if change_pct > 0 else 'Lower Circuit'
            
            return {
                'symbol': symbol,
                'current_price': float(current_price),
                'prev_close': float(prev_close),
                'change_pct': round(change_pct, 2),
                'circuit_type': circuit_type,
                'is_in_circuit': circuit_type is not None,
                'high': float(high),
                'low': float(low)
            }
            
        except Exception as e:
            logger.debug(f"Error checking circuit status for {symbol}: {e}")
            return {}
    
    def get_delivery_analysis(self, symbol: str) -> Dict[str, Any]:
        """
        Get delivery vs intraday analysis
        
        Note: Placeholder - requires NSE/BSE delivery data
        
        Returns:
            Dictionary with delivery analysis
        """
        # TODO: Implement delivery analysis
        # This would require NSE/BSE delivery data API or web scraping
        # Delivery % = (Delivery quantity / Total traded quantity) * 100
        
        return {
            'symbol': symbol,
            'delivery_pct': None,
            'delivery_quantity': None,
            'total_quantity': None,
            'assessment': 'Unknown',
            'data_available': False
        }
    
    def get_settlement_info(self) -> Dict[str, Any]:
        """
        Get settlement cycle information
        
        Returns:
            Dictionary with settlement information
        """
        # Indian market uses T+1 settlement (since 2023)
        today = datetime.now()
        
        # Check if today is a trading day (simplified)
        # Actual implementation would check NSE/BSE holiday calendar
        
        return {
            'settlement_cycle': 'T+1',
            'current_date': today.strftime('%Y-%m-%d'),
            'settlement_date': (today + timedelta(days=1)).strftime('%Y-%m-%d'),
            'description': 'Indian market uses T+1 settlement (trade date + 1 business day)'
        }
    
    def get_tax_optimization_ideas(self, symbol: str, entry_date: datetime, 
                                   current_price: float, entry_price: float) -> List[Dict[str, Any]]:
        """
        Get tax optimization ideas
        
        Args:
            symbol: Stock symbol
            entry_date: Entry date
            current_price: Current price
            entry_price: Entry price
            
        Returns:
            List of tax optimization ideas
        """
        ideas = []
        
        # Calculate holding period
        holding_days = (datetime.now() - entry_date).days
        holding_years = holding_days / 365.0
        
        # Calculate P&L
        pnl = current_price - entry_price
        
        # LTCG vs STCG
        if holding_years >= 1:
            # Long-term capital gains (LTCG)
            if pnl > 0:
                # LTCG tax: 10% on gains > ₹1 lakh (for equity)
                ideas.append({
                    'type': 'LTCG Tax Benefit',
                    'description': f'Holding period: {holding_days} days (Long-term). LTCG tax applies (10% on gains > ₹1L)',
                    'tax_rate': '10%',
                    'holding_period': f'{holding_days} days'
                })
        else:
            # Short-term capital gains (STCG)
            if pnl > 0:
                # STCG tax: 15% flat
                ideas.append({
                    'type': 'STCG Tax',
                    'description': f'Holding period: {holding_days} days (Short-term). STCG tax applies (15%)',
                    'tax_rate': '15%',
                    'holding_period': f'{holding_days} days',
                    'suggestion': f'Consider holding for {365 - holding_days} more days to qualify for LTCG'
                })
        
        # Tax-loss harvesting
        if pnl < 0 and holding_days < 365:
            ideas.append({
                'type': 'Tax-Loss Harvesting',
                'description': f'Current loss: ₹{abs(pnl):.2f}. Consider booking loss to offset gains',
                'benefit': 'Can offset capital gains from other positions'
            })
        
        return ideas
    
    def get_market_specific_analysis(self, symbol: str, data_loader=None) -> Dict[str, Any]:
        """
        Get comprehensive Indian market-specific analysis
        
        Returns:
            Dictionary with all market-specific features
        """
        fno_info = self.get_fno_liquidity(symbol)
        circuit_info = self.check_circuit_status(symbol, data_loader)
        delivery_info = self.get_delivery_analysis(symbol)
        settlement_info = self.get_settlement_info()
        
        return {
            'symbol': symbol,
            'is_fno_stock': self.is_fno_stock(symbol),
            'fno_liquidity': fno_info,
            'circuit_status': circuit_info,
            'delivery_analysis': delivery_info,
            'settlement_info': settlement_info,
            'recommendations': self._generate_market_recommendations(
                fno_info, circuit_info, delivery_info
            )
        }
    
    def _generate_market_recommendations(self, fno_info: Dict, circuit_info: Dict, 
                                        delivery_info: Dict) -> List[str]:
        """Generate market-specific recommendations"""
        recommendations = []
        
        if fno_info.get('is_fno'):
            recommendations.append("Stock is in F&O - good liquidity for options trading")
        
        if circuit_info.get('is_in_circuit'):
            circuit_type = circuit_info.get('circuit_type', '')
            recommendations.append(f"Stock is in {circuit_type} - wait for circuit to break before trading")
        
        if delivery_info.get('delivery_pct'):
            delivery_pct = delivery_info.get('delivery_pct')
            if delivery_pct > 50:
                recommendations.append(f"High delivery ({delivery_pct:.1f}%) - strong institutional interest")
            elif delivery_pct < 30:
                recommendations.append(f"Low delivery ({delivery_pct:.1f}%) - mostly intraday trading")
        
        return recommendations

