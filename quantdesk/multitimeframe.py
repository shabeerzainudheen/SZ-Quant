"""
Multi-Timeframe Analysis Module
Provides analysis across daily, weekly, and monthly timeframes
"""
import logging
from typing import Dict, Optional, Any
import warnings

import pandas as pd
import pandas_ta as ta

logger = logging.getLogger(__name__)
warnings.filterwarnings('ignore', category=RuntimeWarning)


class MultiTimeframeAnalysis:
    """Multi-timeframe technical analysis"""
    
    def __init__(self, config: Optional[Dict] = None, data_loader=None):
        self.config = config or {}
        self.data_loader = data_loader
        
    def analyze_all_timeframes(self, symbol: str) -> Dict[str, Any]:
        """
        Analyze stock across multiple timeframes
        
        Args:
            symbol: Stock symbol
            
        Returns:
            Dictionary with analysis for each timeframe
        """
        if not self.data_loader:
            return {}
        
        try:
            # Get data for different timeframes
            # Daily: 3 months
            daily_df = self.data_loader.get_ohlcv(symbol, period="3mo", interval="1d")
            
            # Weekly: 1 year (to get enough weekly bars)
            weekly_df = self.data_loader.get_ohlcv(symbol, period="1y", interval="1wk")
            
            # Monthly: 2 years (to get enough monthly bars)
            monthly_df = self.data_loader.get_ohlcv(symbol, period="2y", interval="1mo")
            
            analysis = {
                'symbol': symbol,
                'daily': self._analyze_timeframe(daily_df, 'daily') if not daily_df.empty else {},
                'weekly': self._analyze_timeframe(weekly_df, 'weekly') if not weekly_df.empty else {},
                'monthly': self._analyze_timeframe(monthly_df, 'monthly') if not monthly_df.empty else {},
            }
            
            # Add timeframe alignment analysis
            analysis['alignment'] = self._analyze_timeframe_alignment(analysis)
            
            return analysis
            
        except Exception as e:
            logger.error(f"Error in multi-timeframe analysis for {symbol}: {e}", exc_info=True)
            return {}
    
    def _analyze_timeframe(self, df: pd.DataFrame, timeframe: str) -> Dict[str, Any]:
        """Analyze a single timeframe"""
        if df.empty or len(df) < 20:
            return {}
        
        try:
            price_col = 'Adj Close' if 'Adj Close' in df.columns else 'Close'
            if price_col not in df.columns:
                return {}
            
            # Calculate basic indicators
            df['SMA_20'] = ta.sma(df[price_col], length=min(20, len(df)//2))
            df['SMA_50'] = ta.sma(df[price_col], length=min(50, len(df)//2)) if len(df) >= 50 else None
            df['RSI'] = ta.rsi(df[price_col], length=14)
            
            latest = df.iloc[-1]
            
            # Trend analysis
            current_price = latest[price_col]
            sma_20 = latest.get('SMA_20', current_price)
            sma_50 = latest.get('SMA_50', current_price) if 'SMA_50' in df.columns else None
            
            # Determine trend
            if sma_50:
                if current_price > sma_20 > sma_50:
                    trend = 'Strong Uptrend'
                    trend_score = 1.0
                elif current_price > sma_20:
                    trend = 'Uptrend'
                    trend_score = 0.7
                elif current_price > sma_50:
                    trend = 'Weak Uptrend'
                    trend_score = 0.4
                elif current_price < sma_20 < sma_50:
                    trend = 'Strong Downtrend'
                    trend_score = -1.0
                elif current_price < sma_20:
                    trend = 'Downtrend'
                    trend_score = -0.7
                else:
                    trend = 'Weak Downtrend'
                    trend_score = -0.4
            else:
                if current_price > sma_20:
                    trend = 'Uptrend'
                    trend_score = 0.7
                else:
                    trend = 'Downtrend'
                    trend_score = -0.7
            
            # Momentum
            returns = df[price_col].pct_change().dropna()
            momentum_1m = returns.tail(min(20, len(returns))).sum() * 100 if len(returns) >= 5 else 0
            momentum_3m = returns.sum() * 100 if len(returns) > 0 else 0
            
            # Support/Resistance levels
            high_20 = df['High'].tail(20).max()
            low_20 = df['Low'].tail(20).min()
            
            return {
                'timeframe': timeframe,
                'current_price': float(current_price),
                'trend': trend,
                'trend_score': trend_score,
                'sma_20': float(sma_20) if pd.notna(sma_20) else None,
                'sma_50': float(sma_50) if sma_50 and pd.notna(sma_50) else None,
                'rsi': float(latest.get('RSI', 50)) if pd.notna(latest.get('RSI')) else 50,
                'momentum_1m': round(momentum_1m, 2),
                'momentum_3m': round(momentum_3m, 2),
                'resistance': float(high_20),
                'support': float(low_20),
                'is_bullish': trend_score > 0,
                'is_bearish': trend_score < 0,
                'bars_analyzed': len(df)
            }
            
        except Exception as e:
            logger.debug(f"Error analyzing {timeframe} timeframe: {e}")
            return {}
    
    def _analyze_timeframe_alignment(self, analysis: Dict) -> Dict[str, Any]:
        """Analyze alignment across timeframes"""
        daily = analysis.get('daily', {})
        weekly = analysis.get('weekly', {})
        monthly = analysis.get('monthly', {})
        
        if not daily or not weekly:
            return {}
        
        # Count bullish/bearish timeframes
        bullish_count = sum([
            daily.get('is_bullish', False),
            weekly.get('is_bullish', False),
            monthly.get('is_bullish', False) if monthly else False
        ])
        
        bearish_count = sum([
            daily.get('is_bearish', False),
            weekly.get('is_bearish', False),
            monthly.get('is_bearish', False) if monthly else False
        ])
        
        # Calculate alignment score
        total_timeframes = 2 + (1 if monthly else 0)
        alignment_score = (bullish_count - bearish_count) / total_timeframes if total_timeframes > 0 else 0
        
        # Determine alignment
        if bullish_count == total_timeframes:
            alignment = 'All Bullish'
            strength = 'Very Strong'
        elif bullish_count >= total_timeframes * 0.67:
            alignment = 'Mostly Bullish'
            strength = 'Strong'
        elif bearish_count == total_timeframes:
            alignment = 'All Bearish'
            strength = 'Very Strong'
        elif bearish_count >= total_timeframes * 0.67:
            alignment = 'Mostly Bearish'
            strength = 'Strong'
        else:
            alignment = 'Mixed'
            strength = 'Weak'
        
        # Generate signals
        signals = []
        if alignment == 'All Bullish':
            signals.append('Strong buy signal - all timeframes bullish')
        elif alignment == 'All Bearish':
            signals.append('Strong sell signal - all timeframes bearish')
        elif daily.get('is_bullish') and weekly.get('is_bearish'):
            signals.append('Caution - daily bullish but weekly bearish (potential reversal)')
        elif daily.get('is_bearish') and weekly.get('is_bullish'):
            signals.append('Caution - daily bearish but weekly bullish (potential bounce)')
        
        return {
            'alignment': alignment,
            'strength': strength,
            'alignment_score': round(alignment_score, 2),
            'bullish_timeframes': bullish_count,
            'bearish_timeframes': bearish_count,
            'total_timeframes': total_timeframes,
            'signals': signals,
            'recommendation': 'Buy' if alignment_score > 0.5 else 'Sell' if alignment_score < -0.5 else 'Neutral'
        }
    
    def get_timeframe_signals(self, symbol: str) -> Dict[str, Any]:
        """
        Get trading signals based on multi-timeframe analysis
        
        Returns:
            Dictionary with signals and recommendations
        """
        analysis = self.analyze_all_timeframes(symbol)
        if not analysis:
            return {}
        
        alignment = analysis.get('alignment', {})
        daily = analysis.get('daily', {})
        weekly = analysis.get('weekly', {})
        monthly = analysis.get('monthly', {})
        
        # Generate signals
        signals = []
        confidence = 50.0
        
        # Alignment-based signals
        alignment_score = alignment.get('alignment_score', 0)
        if alignment_score > 0.7:
            signals.append('Strong bullish alignment across all timeframes')
            confidence = 80.0
        elif alignment_score < -0.7:
            signals.append('Strong bearish alignment across all timeframes')
            confidence = 80.0
        
        # Trend confirmation
        if daily.get('is_bullish') and weekly.get('is_bullish'):
            signals.append('Uptrend confirmed on daily and weekly')
            confidence += 10
        elif daily.get('is_bearish') and weekly.get('is_bearish'):
            signals.append('Downtrend confirmed on daily and weekly')
            confidence -= 10
        
        # Divergence warnings
        if daily.get('is_bullish') and weekly.get('is_bearish'):
            signals.append('Warning: Daily bullish but weekly bearish - potential reversal')
            confidence -= 20
        elif daily.get('is_bearish') and weekly.get('is_bullish'):
            signals.append('Warning: Daily bearish but weekly bullish - potential bounce')
            confidence += 10
        
        confidence = max(0, min(100, confidence))
        
        return {
            'symbol': symbol,
            'signals': signals,
            'confidence': round(confidence, 2),
            'recommendation': alignment.get('recommendation', 'Neutral'),
            'alignment': alignment,
            'timeframe_analysis': {
                'daily': daily,
                'weekly': weekly,
                'monthly': monthly
            }
        }

