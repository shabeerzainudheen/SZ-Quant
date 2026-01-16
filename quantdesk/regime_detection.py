"""
Enhanced Market Regime Detection Module
Classifies market regimes and provides regime-dependent strategy recommendations
"""
import logging
from typing import Dict, List, Optional, Any
import warnings

import numpy as np
import pandas_ta as ta

logger = logging.getLogger(__name__)
warnings.filterwarnings('ignore', category=RuntimeWarning)


class MarketRegimeDetection:
    """Enhanced market regime detection and regime-dependent strategies"""
    
    def __init__(self, config: Optional[Dict] = None, data_loader=None):
        self.config = config or {}
        self.data_loader = data_loader
        self.benchmark_symbol = '^NSEI'  # Nifty 50
        
    def detect_regime(self, symbol: Optional[str] = None, period: str = "6mo") -> Dict[str, Any]:
        """
        Detect current market regime
        
        Args:
            symbol: Stock symbol (if None, uses benchmark)
            period: Time period for analysis
            
        Returns:
            Dictionary with regime classification
        """
        if not symbol:
            symbol = self.benchmark_symbol
        
        if not self.data_loader:
            return {}
        
        try:
            df = self.data_loader.get_ohlcv(symbol, period=period)
            if df.empty or len(df) < 50:
                return {}
            
            price_col = 'Adj Close' if 'Adj Close' in df.columns else 'Close'
            returns = df[price_col].pct_change().dropna()
            
            # Calculate regime indicators
            # 1. Trend (uptrend/downtrend/sideways)
            sma_20 = ta.sma(df[price_col], length=20)
            sma_50 = ta.sma(df[price_col], length=50) if len(df) >= 50 else sma_20
            
            current_price = df.iloc[-1][price_col]
            sma_20_val = sma_20.iloc[-1] if not sma_20.empty else current_price
            sma_50_val = sma_50.iloc[-1] if not sma_50.empty else current_price
            
            # Trend classification
            if current_price > sma_20_val > sma_50_val:
                trend = 'Uptrend'
                trend_strength = 1.0
            elif current_price < sma_20_val < sma_50_val:
                trend = 'Downtrend'
                trend_strength = -1.0
            else:
                trend = 'Sideways'
                trend_strength = 0.0
            
            # 2. Volatility (high/low)
            volatility = returns.std() * np.sqrt(252) * 100  # Annualized %
            
            # Historical volatility for comparison
            if len(returns) >= 100:
                long_term_vol = returns.iloc[:-50].std() * np.sqrt(252) * 100
                vol_ratio = volatility / long_term_vol if long_term_vol > 0 else 1.0
            else:
                vol_ratio = 1.0
            
            if vol_ratio > 1.3:
                volatility_regime = 'High Volatility'
            elif vol_ratio < 0.7:
                volatility_regime = 'Low Volatility'
            else:
                volatility_regime = 'Normal Volatility'
            
            # 3. Momentum
            momentum_1m = returns.tail(20).sum() * 100 if len(returns) >= 20 else 0
            momentum_3m = returns.sum() * 100
            
            if momentum_1m > 5 and momentum_3m > 10:
                momentum = 'Strong Positive'
            elif momentum_1m < -5 and momentum_3m < -10:
                momentum = 'Strong Negative'
            elif momentum_1m > 0 and momentum_3m > 0:
                momentum = 'Positive'
            elif momentum_1m < 0 and momentum_3m < 0:
                momentum = 'Negative'
            else:
                momentum = 'Neutral'
            
            # 4. Drawdown analysis
            cumulative = (1 + returns).cumprod()
            running_max = cumulative.expanding().max()
            drawdown = (cumulative - running_max) / running_max
            current_dd = abs(drawdown.iloc[-1]) * 100
            
            if current_dd > 20:
                drawdown_regime = 'Deep Drawdown'
            elif current_dd > 10:
                drawdown_regime = 'Moderate Drawdown'
            else:
                drawdown_regime = 'No Significant Drawdown'
            
            # Combine to determine overall regime
            if trend == 'Uptrend' and volatility_regime == 'Low Volatility' and momentum == 'Strong Positive':
                regime = 'Strong Bull Market'
                regime_score = 0.9
            elif trend == 'Uptrend' and momentum == 'Positive':
                regime = 'Bull Market'
                regime_score = 0.7
            elif trend == 'Downtrend' and volatility_regime == 'High Volatility' and momentum == 'Strong Negative':
                regime = 'Bear Market (High Volatility)'
                regime_score = -0.9
            elif trend == 'Downtrend' and momentum == 'Negative':
                regime = 'Bear Market'
                regime_score = -0.7
            elif trend == 'Sideways' and volatility_regime == 'High Volatility':
                regime = 'Choppy/Volatile Market'
                regime_score = 0.0
            elif trend == 'Sideways':
                regime = 'Sideways/Range-Bound'
                regime_score = 0.0
            else:
                regime = 'Transitional'
                regime_score = 0.0
            
            return {
                'regime': regime,
                'regime_score': round(regime_score, 2),
                'trend': trend,
                'trend_strength': trend_strength,
                'volatility_regime': volatility_regime,
                'volatility': round(volatility, 2),
                'vol_ratio': round(vol_ratio, 2),
                'momentum': momentum,
                'momentum_1m': round(momentum_1m, 2),
                'momentum_3m': round(momentum_3m, 2),
                'drawdown_regime': drawdown_regime,
                'current_drawdown': round(current_dd, 2),
                'symbol': symbol
            }
            
        except Exception as e:
            logger.error(f"Error detecting market regime: {e}", exc_info=True)
            return {}
    
    def get_regime_strategies(self, regime_data: Dict) -> List[Dict[str, Any]]:
        """
        Get strategy recommendations based on market regime
        
        Args:
            regime_data: Output from detect_regime()
            
        Returns:
            List of recommended strategies
        """
        strategies = []
        regime = regime_data.get('regime', '')
        volatility = regime_data.get('volatility_regime', '')
        
        if 'Bull Market' in regime:
            strategies.extend([
                {
                    'strategy': 'Momentum Trading',
                    'description': 'Buy breakouts, ride trends, use trailing stops',
                    'risk': 'Medium',
                    'timeframe': 'Medium-term'
                },
                {
                    'strategy': 'Buy Dips',
                    'description': 'Buy on pullbacks to support levels',
                    'risk': 'Low',
                    'timeframe': 'Short-term'
                },
                {
                    'strategy': 'Growth Stocks',
                    'description': 'Focus on high-growth stocks with strong fundamentals',
                    'risk': 'Medium',
                    'timeframe': 'Long-term'
                }
            ])
        
        elif 'Bear Market' in regime:
            strategies.extend([
                {
                    'strategy': 'Defensive Stocks',
                    'description': 'Focus on defensive sectors (FMCG, Pharma, Utilities)',
                    'risk': 'Low',
                    'timeframe': 'Long-term'
                },
                {
                    'strategy': 'Short Rallies',
                    'description': 'Sell into rallies, use bear market rallies to exit',
                    'risk': 'High',
                    'timeframe': 'Short-term'
                },
                {
                    'strategy': 'Cash/Defensive',
                    'description': 'Reduce exposure, hold cash or defensive assets',
                    'risk': 'Low',
                    'timeframe': 'Medium-term'
                }
            ])
        
        elif 'Choppy' in regime or 'Sideways' in regime:
            strategies.extend([
                {
                    'strategy': 'Range Trading',
                    'description': 'Buy at support, sell at resistance',
                    'risk': 'Medium',
                    'timeframe': 'Short-term'
                },
                {
                    'strategy': 'Options Income',
                    'description': 'Sell covered calls or cash-secured puts for income',
                    'risk': 'Low',
                    'timeframe': 'Short-term'
                },
                {
                    'strategy': 'Mean Reversion',
                    'description': 'Trade mean reversion, avoid trend-following',
                    'risk': 'Medium',
                    'timeframe': 'Short-term'
                }
            ])
        
        if volatility == 'High Volatility':
            strategies.append({
                'strategy': 'Volatility Trading',
                'description': 'Trade volatility (straddles, strangles)',
                'risk': 'High',
                'timeframe': 'Short-term'
            })
        
        return strategies
    
    def detect_regime_transition(self, symbol: Optional[str] = None) -> Dict[str, Any]:
        """
        Detect if market is transitioning between regimes
        
        Returns:
            Dictionary with transition signals
        """
        if not symbol:
            symbol = self.benchmark_symbol
        
        # Get recent and longer-term regime
        recent_regime = self.detect_regime(symbol, period="1mo")
        longer_regime = self.detect_regime(symbol, period="6mo")
        
        if not recent_regime or not longer_regime:
            return {}
        
        recent_score = recent_regime.get('regime_score', 0)
        longer_score = longer_regime.get('regime_score', 0)
        
        # Detect transition
        transition = 'None'
        if abs(recent_score - longer_score) > 0.3:
            if recent_score > longer_score:
                transition = 'Transitioning to Bullish'
            else:
                transition = 'Transitioning to Bearish'
        
        return {
            'transition': transition,
            'recent_regime': recent_regime.get('regime', ''),
            'longer_regime': longer_regime.get('regime', ''),
            'recent_score': recent_score,
            'longer_score': longer_score,
            'transition_strength': abs(recent_score - longer_score)
        }

