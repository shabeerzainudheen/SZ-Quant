"""
Relative Strength Analysis Module
Provides RS Rating, momentum ranking, and relative performance analysis
"""
import logging
from typing import Dict, List, Optional, Any
import warnings

import numpy as np

logger = logging.getLogger(__name__)
warnings.filterwarnings('ignore', category=RuntimeWarning)


class RelativeStrength:
    """Relative Strength analysis for stocks"""
    
    def __init__(self, config: Optional[Dict] = None, data_loader=None):
        self.config = config or {}
        self.data_loader = data_loader
        self.benchmark_symbol = '^NSEI'  # Nifty 50 as default benchmark
        
    def calculate_rs_rating(self, symbol: str, benchmark: Optional[str] = None, 
                           periods: List[int] = [6, 12]) -> Dict[str, Any]:
        """
        Calculate Relative Strength (RS) Rating (0-100 scale, similar to IBD)
        
        Args:
            symbol: Stock symbol
            benchmark: Benchmark symbol (default: Nifty 50)
            periods: List of periods in months for RS calculation
            
        Returns:
            Dictionary with RS ratings and metrics
        """
        if not benchmark:
            benchmark = self.benchmark_symbol
        
        try:
            # Get stock data
            if self.data_loader:
                stock_df = self.data_loader.get_ohlcv(symbol, period="1y")
                bench_df = self.data_loader.get_ohlcv(benchmark, period="1y")
            else:
                import yfinance as yf
                ticker = yf.Ticker(symbol)
                stock_df = ticker.history(period="1y")
                bench_ticker = yf.Ticker(benchmark)
                bench_df = bench_ticker.history(period="1y")
            
            if stock_df.empty or bench_df.empty:
                return {}
            
            # Calculate returns for different periods
            rs_ratings = {}
            rs_scores = []
            
            for period_months in periods:
                # Convert months to trading days (approx 21 days per month)
                period_days = period_months * 21
                
                if len(stock_df) < period_days or len(bench_df) < period_days:
                    continue
                
                # Get prices
                stock_start = stock_df.iloc[-period_days]['Close']
                stock_end = stock_df.iloc[-1]['Close']
                bench_start = bench_df.iloc[-period_days]['Close']
                bench_end = bench_df.iloc[-1]['Close']
                
                if stock_start > 0 and bench_start > 0:
                    stock_return = ((stock_end - stock_start) / stock_start) * 100
                    bench_return = ((bench_end - bench_start) / bench_start) * 100
                    
                    # RS = Stock return / Benchmark return
                    if bench_return != 0:
                        rs = stock_return / bench_return
                    else:
                        rs = 1.0 if stock_return > 0 else 0.0
                    
                    rs_ratings[f'rs_{period_months}m'] = rs
                    rs_scores.append(rs)
            
            if not rs_scores:
                return {}
            
            # Calculate composite RS Rating (0-100 scale)
            # Average RS across periods, then normalize
            avg_rs = np.mean(rs_scores)
            
            # Convert to 0-100 scale
            # RS > 1.2 = excellent (90-100)
            # RS 1.0-1.2 = good (70-90)
            # RS 0.8-1.0 = average (50-70)
            # RS < 0.8 = poor (0-50)
            if avg_rs >= 1.2:
                rs_rating = 90 + min(10, (avg_rs - 1.2) * 50)
            elif avg_rs >= 1.0:
                rs_rating = 70 + (avg_rs - 1.0) * 100
            elif avg_rs >= 0.8:
                rs_rating = 50 + (avg_rs - 0.8) * 100
            else:
                rs_rating = max(0, 50 + (avg_rs - 0.8) * 250)
            
            rs_rating = max(0, min(100, rs_rating))
            
            return {
                'symbol': symbol,
                'benchmark': benchmark,
                'rs_rating': round(rs_rating, 2),
                'avg_rs': round(avg_rs, 3),
                'rs_breakdown': rs_ratings,
                'assessment': self._assess_rs_rating(rs_rating)
            }
            
        except Exception as e:
            logger.error(f"Error calculating RS rating for {symbol}: {e}", exc_info=True)
            return {}
    
    def _assess_rs_rating(self, rating: float) -> str:
        """Assess RS rating"""
        if rating >= 90:
            return "Excellent - Top 10%"
        elif rating >= 70:
            return "Good - Top 30%"
        elif rating >= 50:
            return "Average"
        else:
            return "Poor - Bottom 50%"
    
    def calculate_momentum_rank(self, symbols: List[str], period: str = "6mo") -> List[Dict[str, Any]]:
        """
        Rank stocks by momentum
        
        Args:
            symbols: List of stock symbols
            period: Time period for momentum calculation
            
        Returns:
            List of stocks ranked by momentum
        """
        rankings = []
        
        for symbol in symbols:
            try:
                if self.data_loader:
                    df = self.data_loader.get_ohlcv(symbol, period=period)
                else:
                    import yfinance as yf
                    ticker = yf.Ticker(symbol)
                    df = ticker.history(period=period)
                
                if df.empty or len(df) < 20:
                    continue
                
                # Calculate returns
                returns = df['Close'].pct_change().dropna()
                
                # Multiple momentum metrics
                momentum_1m = returns.tail(20).sum() * 100 if len(returns) >= 20 else 0
                momentum_3m = returns.sum() * 100
                momentum_6m = ((df.iloc[-1]['Close'] - df.iloc[0]['Close']) / df.iloc[0]['Close']) * 100 if len(df) > 0 else 0
                
                # Acceleration (rate of change of momentum)
                if len(returns) >= 40:
                    momentum_old = returns.iloc[-40:-20].sum() * 100
                    momentum_new = returns.tail(20).sum() * 100
                    acceleration = momentum_new - momentum_old
                else:
                    acceleration = 0
                
                # Composite momentum score
                momentum_score = (momentum_1m * 0.4 + momentum_3m * 0.4 + momentum_6m * 0.2)
                
                rankings.append({
                    'symbol': symbol,
                    'momentum_1m': round(momentum_1m, 2),
                    'momentum_3m': round(momentum_3m, 2),
                    'momentum_6m': round(momentum_6m, 2),
                    'acceleration': round(acceleration, 2),
                    'momentum_score': round(momentum_score, 2),
                    'is_accelerating': acceleration > 0
                })
            except Exception as e:
                logger.debug(f"Error calculating momentum for {symbol}: {e}")
                continue
        
        # Sort by momentum score
        rankings.sort(key=lambda x: x.get('momentum_score', 0), reverse=True)
        
        # Add rank
        for i, rank in enumerate(rankings):
            rank['rank'] = i + 1
            rank['percentile'] = ((len(rankings) - i) / len(rankings)) * 100 if len(rankings) > 0 else 0
        
        return rankings
    
    def compare_with_benchmark(self, symbol: str, benchmark: Optional[str] = None) -> Dict[str, Any]:
        """
        Compare stock performance with benchmark
        
        Returns:
            Comparison metrics
        """
        if not benchmark:
            benchmark = self.benchmark_symbol
        
        try:
            if self.data_loader:
                stock_df = self.data_loader.get_ohlcv(symbol, period="1y")
                bench_df = self.data_loader.get_ohlcv(benchmark, period="1y")
            else:
                import yfinance as yf
                ticker = yf.Ticker(symbol)
                stock_df = ticker.history(period="1y")
                bench_ticker = yf.Ticker(benchmark)
                bench_df = bench_ticker.history(period="1y")
            
            if stock_df.empty or bench_df.empty:
                return {}
            
            # Align dates
            common_dates = stock_df.index.intersection(bench_df.index)
            if len(common_dates) < 20:
                return {}
            
            stock_aligned = stock_df.loc[common_dates]
            bench_aligned = bench_df.loc[common_dates]
            
            # Calculate returns
            stock_returns = stock_aligned['Close'].pct_change().dropna()
            bench_returns = bench_aligned['Close'].pct_change().dropna()
            
            # Align returns
            common_returns = stock_returns.index.intersection(bench_returns.index)
            stock_returns = stock_returns.loc[common_returns]
            bench_returns = bench_returns.loc[common_returns]
            
            if len(stock_returns) < 20:
                return {}
            
            # Calculate metrics
            stock_total_return = ((stock_aligned.iloc[-1]['Close'] - stock_aligned.iloc[0]['Close']) / 
                                 stock_aligned.iloc[0]['Close']) * 100
            bench_total_return = ((bench_aligned.iloc[-1]['Close'] - bench_aligned.iloc[0]['Close']) / 
                                 bench_aligned.iloc[0]['Close']) * 100
            
            # Beta calculation
            if len(stock_returns) > 30 and bench_returns.std() > 0:
                covariance = np.cov(stock_returns, bench_returns)[0][1]
                bench_variance = bench_returns.var()
                beta = covariance / bench_variance if bench_variance > 0 else 1.0
            else:
                beta = 1.0
            
            # Alpha (excess return adjusted for beta)
            risk_free_rate = 0.06  # 6% annual risk-free rate
            annual_risk_free = risk_free_rate / 252  # Daily
            excess_bench_return = bench_total_return - (annual_risk_free * len(stock_returns))
            alpha = stock_total_return - (beta * excess_bench_return) - (annual_risk_free * len(stock_returns))
            
            # Correlation
            correlation = stock_returns.corr(bench_returns) if len(stock_returns) > 1 else 0
            
            return {
                'symbol': symbol,
                'benchmark': benchmark,
                'stock_return_1y': round(stock_total_return, 2),
                'benchmark_return_1y': round(bench_total_return, 2),
                'outperformance': round(stock_total_return - bench_total_return, 2),
                'beta': round(beta, 3),
                'alpha': round(alpha, 2),
                'correlation': round(correlation, 3),
                'is_outperforming': stock_total_return > bench_total_return,
                'volatility_ratio': round(stock_returns.std() / bench_returns.std(), 3) if bench_returns.std() > 0 else 1.0
            }
            
        except Exception as e:
            logger.error(f"Error comparing {symbol} with benchmark: {e}", exc_info=True)
            return {}

