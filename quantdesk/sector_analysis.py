"""
Sector Analysis Module
Provides sector rotation analysis, peer comparison, and theme-based idea generation
"""
import logging
from typing import Dict, List, Optional, Any
import warnings

import pandas as pd
import numpy as np
import yfinance as yf

logger = logging.getLogger(__name__)
warnings.filterwarnings('ignore', category=RuntimeWarning)


class SectorAnalysis:
    """Sector and theme analysis for Indian markets"""
    
    # Indian market sector mapping
    SECTOR_MAP = {
        'Banking': ['HDFCBANK.NS', 'ICICIBANK.NS', 'SBIN.NS', 'KOTAKBANK.NS', 'AXISBANK.NS'],
        'IT': ['TCS.NS', 'INFY.NS', 'HCLTECH.NS', 'WIPRO.NS', 'TECHM.NS'],
        'Pharma': ['SUNPHARMA.NS', 'DRREDDY.NS', 'CIPLA.NS', 'LUPIN.NS', 'AUROPHARMA.NS'],
        'FMCG': ['HINDUNILVR.NS', 'ITC.NS', 'NESTLEIND.NS', 'BRITANNIA.NS', 'DABUR.NS'],
        'Auto': ['MARUTI.NS', 'TATAMOTORS.NS', 'M&M.NS', 'BAJAJ-AUTO.NS', 'EICHERMOT.NS'],
        'Metal': ['TATASTEEL.NS', 'JSWSTEEL.NS', 'SAIL.NS', 'HINDALCO.NS', 'VEDL.NS'],
        'Energy': ['RELIANCE.NS', 'ONGC.NS', 'IOC.NS', 'BPCL.NS', 'GAIL.NS'],
        'Realty': ['DLF.NS', 'GODREJPROP.NS', 'OBEROIRLTY.NS', 'PRESTIGE.NS', 'SOBHA.NS'],
        'Telecom': ['BHARTIARTL.NS', 'RCOM.NS'],
        'Cement': ['ULTRACEMCO.NS', 'SHREECEM.NS', 'ACC.NS', 'AMBUJACEM.NS', 'DALMIABHA.NS'],
    }
    
    # Theme-based stock lists
    THEMES = {
        'Green Energy': ['ADANIGREEN.NS', 'TATAPOWER.NS', 'RELIANCE.NS', 'NTPC.NS'],
        'Digital India': ['TCS.NS', 'INFY.NS', 'HCLTECH.NS', 'WIPRO.NS', 'TECHM.NS'],
        'Manufacturing PLI': ['TATAMOTORS.NS', 'MARUTI.NS', 'RELIANCE.NS', 'TATASTEEL.NS'],
        'Banking Recovery': ['SBIN.NS', 'PNB.NS', 'BANKBARODA.NS', 'CANBK.NS', 'UNIONBANK.NS'],
        'Rural Consumption': ['M&M.NS', 'ESCORTS.NS', 'RALLIS.NS', 'DABUR.NS', 'MARICO.NS'],
        'Healthcare': ['APOLLOHOSP.NS', 'FORTIS.NS', 'MAXHEALTH.NS', 'NARAYANA.NS'],
        'Infrastructure': ['LT.NS', 'ADANIPORTS.NS', 'IRCTC.NS', 'CONCOR.NS'],
    }
    
    def __init__(self, config: Optional[Dict] = None, data_loader=None):
        self.config = config or {}
        self.data_loader = data_loader
        self.cache = {}
        self.cache_ttl = 3600  # 1 hour
        
    def get_sector_performance(self, sector: str, period: str = "6mo") -> Dict[str, Any]:
        """
        Get sector performance metrics
        
        Args:
            sector: Sector name (e.g., 'Banking', 'IT')
            period: Time period for analysis
            
        Returns:
            Dictionary with sector performance metrics
        """
        if sector not in self.SECTOR_MAP:
            return {}
        
        stocks = self.SECTOR_MAP[sector]
        returns = []
        
        for symbol in stocks:
            try:
                if self.data_loader:
                    df = self.data_loader.get_ohlcv(symbol, period=period)
                else:
                    ticker = yf.Ticker(symbol)
                    df = ticker.history(period=period)
                
                if df.empty or len(df) < 10:
                    continue
                
                # Calculate returns
                start_price = df.iloc[0]['Close']
                end_price = df.iloc[-1]['Close']
                if start_price > 0:
                    stock_return = ((end_price - start_price) / start_price) * 100
                    returns.append({
                        'symbol': symbol,
                        'return': stock_return
                    })
            except Exception as e:
                logger.debug(f"Error calculating return for {symbol}: {e}")
                continue
        
        if not returns:
            return {}
        
        returns_df = pd.DataFrame(returns)
        
        return {
            'sector': sector,
            'avg_return': returns_df['return'].mean(),
            'median_return': returns_df['return'].median(),
            'best_performer': returns_df.loc[returns_df['return'].idxmax()].to_dict(),
            'worst_performer': returns_df.loc[returns_df['return'].idxmin()].to_dict(),
            'stocks_analyzed': len(returns),
            'period': period
        }
    
    def get_sector_rotation(self, period: str = "3mo") -> List[Dict[str, Any]]:
        """
        Analyze sector rotation - which sectors are outperforming/underperforming
        
        Returns:
            List of sectors sorted by performance
        """
        sector_performances = []
        
        for sector in self.SECTOR_MAP.keys():
            perf = self.get_sector_performance(sector, period=period)
            if perf:
                sector_performances.append(perf)
        
        # Sort by average return
        sector_performances.sort(key=lambda x: x.get('avg_return', 0), reverse=True)
        
        return sector_performances
    
    def compare_with_peers(self, symbol: str, sector: Optional[str] = None) -> Dict[str, Any]:
        """
        Compare a stock with its sector peers
        
        Args:
            symbol: Stock symbol
            sector: Sector name (auto-detected if not provided)
            
        Returns:
            Comparison data
        """
        # Auto-detect sector if not provided
        if not sector:
            sector = self._detect_sector(symbol)
        
        if not sector or sector not in self.SECTOR_MAP:
            return {}
        
        peers = self.SECTOR_MAP[sector]
        if symbol not in peers:
            peers.append(symbol)  # Include the stock itself
        
        # Get performance for all peers
        peer_data = []
        for peer_symbol in peers:
            try:
                if self.data_loader:
                    df = self.data_loader.get_ohlcv(peer_symbol, period="6mo")
                else:
                    ticker = yf.Ticker(peer_symbol)
                    df = ticker.history(period="6mo")
                
                if df.empty or len(df) < 10:
                    continue
                
                start_price = df.iloc[0]['Close']
                end_price = df.iloc[-1]['Close']
                returns = df['Close'].pct_change().dropna()
                
                if start_price > 0:
                    total_return = ((end_price - start_price) / start_price) * 100
                    volatility = returns.std() * np.sqrt(252) * 100  # Annualized
                    
                    peer_data.append({
                        'symbol': peer_symbol,
                        'return_6m': total_return,
                        'volatility': volatility,
                        'is_target': peer_symbol == symbol
                    })
            except Exception as e:
                logger.debug(f"Error analyzing peer {peer_symbol}: {e}")
                continue
        
        if not peer_data:
            return {}
        
        peer_df = pd.DataFrame(peer_data)
        target_data = peer_df[peer_df['is_target']].iloc[0] if len(peer_df[peer_df['is_target']]) > 0 else None
        
        if target_data is None:
            return {}
        
        # Calculate rankings
        return_rank = (peer_df['return_6m'] > target_data['return_6m']).sum() + 1
        total_peers = len(peer_df)
        
        return {
            'symbol': symbol,
            'sector': sector,
            'return_6m': target_data['return_6m'],
            'return_rank': return_rank,
            'total_peers': total_peers,
            'percentile': ((total_peers - return_rank) / total_peers) * 100,
            'sector_avg_return': peer_df['return_6m'].mean(),
            'sector_median_return': peer_df['return_6m'].median(),
            'is_outperformer': target_data['return_6m'] > peer_df['return_6m'].median(),
            'peers': peer_df.to_dict('records')
        }
    
    def _detect_sector(self, symbol: str) -> Optional[str]:
        """Detect sector for a given symbol"""
        for sector, stocks in self.SECTOR_MAP.items():
            if symbol in stocks:
                return sector
        return None
    
    def get_theme_ideas(self, theme: str) -> List[Dict[str, Any]]:
        """
        Get trading ideas based on a theme
        
        Args:
            theme: Theme name (e.g., 'Green Energy', 'Digital India')
            
        Returns:
            List of theme-based ideas
        """
        if theme not in self.THEMES:
            return []
        
        theme_stocks = self.THEMES[theme]
        ideas = []
        
        for symbol in theme_stocks:
            try:
                # Get recent performance
                if self.data_loader:
                    df = self.data_loader.get_ohlcv(symbol, period="3mo")
                else:
                    ticker = yf.Ticker(symbol)
                    df = ticker.history(period="3mo")
                
                if df.empty or len(df) < 20:
                    continue
                
                # Calculate momentum
                returns = df['Close'].pct_change().dropna()
                momentum_1m = returns.tail(20).sum() * 100
                momentum_3m = returns.sum() * 100
                
                current_price = df.iloc[-1]['Close']
                
                ideas.append({
                    'symbol': symbol,
                    'theme': theme,
                    'momentum_1m': momentum_1m,
                    'momentum_3m': momentum_3m,
                    'current_price': current_price,
                    'score': (momentum_1m * 0.6 + momentum_3m * 0.4)  # Weighted momentum score
                })
            except Exception as e:
                logger.debug(f"Error analyzing theme stock {symbol}: {e}")
                continue
        
        # Sort by score
        ideas.sort(key=lambda x: x.get('score', 0), reverse=True)
        
        return ideas
    
    def get_sector_momentum_score(self, sector: str) -> float:
        """
        Calculate sector momentum score (0-100)
        Higher score = stronger momentum
        """
        perf = self.get_sector_performance(sector, period="3mo")
        if not perf:
            return 50.0
        
        avg_return = perf.get('avg_return', 0)
        
        # Normalize to 0-100 scale
        # +20% return = 100, 0% = 50, -20% = 0
        score = 50 + (avg_return * 2.5)  # 20% return = +50 points
        score = max(0, min(100, score))
        
        return round(score, 2)
    
    def get_all_sector_scores(self) -> Dict[str, float]:
        """Get momentum scores for all sectors"""
        scores = {}
        for sector in self.SECTOR_MAP.keys():
            scores[sector] = self.get_sector_momentum_score(sector)
        return scores

