"""
Correlation & Diversification Analysis Module
Provides correlation matrix, diversification scoring, and portfolio heat maps
"""
import logging
from typing import Dict, List, Optional, Any
import warnings

import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)
warnings.filterwarnings('ignore', category=RuntimeWarning)


class DiversificationAnalysis:
    """Correlation and diversification analysis for portfolios"""
    
    def __init__(self, config: Optional[Dict] = None, data_loader=None):
        self.config = config or {}
        self.data_loader = data_loader
        
    def calculate_correlation_matrix(self, symbols: List[str], period: str = "1y") -> pd.DataFrame:
        """
        Calculate correlation matrix for a list of symbols
        
        Args:
            symbols: List of stock symbols
            period: Time period for correlation calculation
            
        Returns:
            DataFrame with correlation matrix
        """
        if not self.data_loader or not symbols:
            return pd.DataFrame()
        
        returns_dict = {}
        
        for symbol in symbols:
            try:
                df = self.data_loader.get_ohlcv(symbol, period=period)
                if df.empty or len(df) < 30:
                    continue
                
                price_col = 'Adj Close' if 'Adj Close' in df.columns else 'Close'
                returns = df[price_col].pct_change().dropna()
                returns_dict[symbol] = returns
            except Exception as e:
                logger.debug(f"Error getting returns for {symbol}: {e}")
                continue
        
        if not returns_dict:
            return pd.DataFrame()
        
        # Create DataFrame and align dates
        returns_df = pd.DataFrame(returns_dict)
        returns_df = returns_df.dropna()
        
        if returns_df.empty or len(returns_df) < 30:
            return pd.DataFrame()
        
        # Calculate correlation matrix
        correlation_matrix = returns_df.corr()
        
        return correlation_matrix
    
    def calculate_diversification_score(self, symbols: List[str], 
                                       sector_map: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """
        Calculate diversification score for a portfolio
        
        Args:
            symbols: List of stock symbols in portfolio
            sector_map: Optional mapping of symbol to sector
            
        Returns:
            Dictionary with diversification metrics
        """
        if not symbols:
            return {}
        
        # Sector diversification
        sectors = {}
        if sector_map:
            for symbol in symbols:
                sector = sector_map.get(symbol, 'Unknown')
                sectors[sector] = sectors.get(sector, 0) + 1
        else:
            # Try to infer sectors (simplified)
            sectors = {'Unknown': len(symbols)}
        
        sector_count = len(sectors)
        max_sector_weight = max(sectors.values()) / len(symbols) if symbols else 0
        
        # Correlation-based diversification
        correlation_matrix = self.calculate_correlation_matrix(symbols)
        avg_correlation = 0.0
        high_correlation_pairs = []
        
        if not correlation_matrix.empty:
            # Get upper triangle (avoid duplicates)
            mask = np.triu(np.ones_like(correlation_matrix, dtype=bool), k=1)
            correlations = correlation_matrix.where(mask).stack()
            avg_correlation = correlations.mean() if len(correlations) > 0 else 0.0
            
            # Find highly correlated pairs (>0.7)
            for i, sym1 in enumerate(correlation_matrix.index):
                for j, sym2 in enumerate(correlation_matrix.columns):
                    if i < j:  # Upper triangle
                        corr = correlation_matrix.loc[sym1, sym2]
                        if corr > 0.7:
                            high_correlation_pairs.append({
                                'symbol1': sym1,
                                'symbol2': sym2,
                                'correlation': round(corr, 3)
                            })
        
        # Calculate diversification score (0-100)
        # Higher score = better diversification
        score = 100.0
        
        # Penalize sector concentration
        if max_sector_weight > 0.4:  # More than 40% in one sector
            score -= (max_sector_weight - 0.4) * 100
        
        # Penalize high correlation
        if avg_correlation > 0.7:
            score -= (avg_correlation - 0.7) * 100
        
        # Reward sector diversity
        if sector_count > 1:
            score += min(20, sector_count * 5)
        
        score = max(0, min(100, score))
        
        # Assessment
        if score >= 80:
            assessment = 'Well Diversified'
        elif score >= 60:
            assessment = 'Moderately Diversified'
        elif score >= 40:
            assessment = 'Poorly Diversified'
        else:
            assessment = 'Highly Concentrated'
        
        return {
            'diversification_score': round(score, 2),
            'assessment': assessment,
            'sector_count': sector_count,
            'max_sector_weight': round(max_sector_weight * 100, 2),
            'avg_correlation': round(avg_correlation, 3),
            'high_correlation_pairs': high_correlation_pairs,
            'total_positions': len(symbols),
            'recommendations': self._generate_diversification_recommendations(
                score, max_sector_weight, avg_correlation, high_correlation_pairs
            )
        }
    
    def _generate_diversification_recommendations(self, score: float, max_sector_weight: float,
                                                  avg_correlation: float, 
                                                  high_correlation_pairs: List[Dict]) -> List[str]:
        """Generate diversification recommendations"""
        recommendations = []
        
        if max_sector_weight > 0.4:
            recommendations.append(f"Reduce sector concentration (max sector: {max_sector_weight*100:.1f}%)")
        
        if avg_correlation > 0.7:
            recommendations.append(f"High average correlation ({avg_correlation:.2f}) - consider adding uncorrelated assets")
        
        if high_correlation_pairs:
            recommendations.append(f"Found {len(high_correlation_pairs)} highly correlated pairs - consider reducing redundancy")
        
        if score < 60:
            recommendations.append("Consider adding positions from different sectors or asset classes")
        
        if not recommendations:
            recommendations.append("Portfolio is well diversified")
        
        return recommendations
    
    def get_portfolio_heatmap_data(self, symbols: List[str], 
                                   sector_map: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
        """
        Get data for portfolio heat map visualization
        
        Returns:
            Dictionary with heat map data
        """
        correlation_matrix = self.calculate_correlation_matrix(symbols)
        
        if correlation_matrix.empty:
            return {}
        
        # Convert to list format for visualization
        heatmap_data = []
        for i, sym1 in enumerate(correlation_matrix.index):
            for j, sym2 in enumerate(correlation_matrix.columns):
                heatmap_data.append({
                    'symbol1': sym1,
                    'symbol2': sym2,
                    'correlation': float(correlation_matrix.loc[sym1, sym2]),
                    'sector1': sector_map.get(sym1, 'Unknown') if sector_map else 'Unknown',
                    'sector2': sector_map.get(sym2, 'Unknown') if sector_map else 'Unknown'
                })
        
        return {
            'correlation_matrix': correlation_matrix.to_dict(),
            'heatmap_data': heatmap_data,
            'symbols': list(correlation_matrix.index),
            'min_correlation': float(correlation_matrix.min().min()),
            'max_correlation': float(correlation_matrix.max().max()),
            'avg_correlation': float(correlation_matrix.values[np.triu_indices_from(correlation_matrix.values, k=1)].mean())
        }
    
    def identify_redundant_positions(self, symbols: List[str], 
                                     threshold: float = 0.7) -> List[Dict[str, Any]]:
        """
        Identify redundant positions (highly correlated)
        
        Args:
            symbols: List of stock symbols
            threshold: Correlation threshold (default 0.7)
            
        Returns:
            List of redundant position pairs
        """
        correlation_matrix = self.calculate_correlation_matrix(symbols)
        
        if correlation_matrix.empty:
            return []
        
        redundant = []
        
        for i, sym1 in enumerate(correlation_matrix.index):
            for j, sym2 in enumerate(correlation_matrix.columns):
                if i < j:  # Upper triangle
                    corr = correlation_matrix.loc[sym1, sym2]
                    if corr > threshold:
                        redundant.append({
                            'symbol1': sym1,
                            'symbol2': sym2,
                            'correlation': round(corr, 3),
                            'recommendation': f"Consider reducing one of these positions (correlation: {corr:.2f})"
                        })
        
        return redundant

