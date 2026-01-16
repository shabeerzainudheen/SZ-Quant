"""
Enhanced Position Sizing Module
Provides risk parity, factor-based sizing, and advanced portfolio optimization
"""
import logging
from typing import Dict, List, Optional, Any
import warnings

import numpy as np

logger = logging.getLogger(__name__)
warnings.filterwarnings('ignore', category=RuntimeWarning)


class EnhancedPositionSizing:
    """Enhanced position sizing with risk parity and factor-based approaches"""
    
    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        self.max_position_size = self.config.get('risk', {}).get('max_position_size', 0.02)
        self.max_kelly_fraction = self.config.get('risk', {}).get('max_kelly_fraction', 0.25)
        
    def risk_parity_sizing(self, symbols: List[str], portfolio_value: float,
                          data_loader, target_risk: float = 0.01) -> Dict[str, float]:
        """
        Calculate position sizes using risk parity (equal risk contribution)
        
        Args:
            symbols: List of stock symbols
            portfolio_value: Total portfolio value
            data_loader: DataLoader instance
            target_risk: Target risk per position (default 1%)
            
        Returns:
            Dictionary of {symbol: position_size}
        """
        if not symbols or not data_loader:
            return {}
        
        position_sizes = {}
        volatilities = {}
        
        # Calculate volatility for each symbol
        for symbol in symbols:
            try:
                df = data_loader.get_ohlcv(symbol, period="1y")
                if df.empty or len(df) < 30:
                    continue
                
                price_col = 'Adj Close' if 'Adj Close' in df.columns else 'Close'
                returns = df[price_col].pct_change().dropna()
                
                if len(returns) < 30:
                    continue
                
                # Annualized volatility
                volatility = returns.std() * np.sqrt(252)
                volatilities[symbol] = volatility
            except Exception as e:
                logger.debug(f"Error calculating volatility for {symbol}: {e}")
                continue
        
        if not volatilities:
            return {}
        
        # Calculate position sizes to equalize risk
        # Risk = Position Size * Volatility
        # For equal risk: Position Size = Target Risk / Volatility
        
        for symbol, volatility in volatilities.items():
            if volatility > 0:
                # Position size as fraction of portfolio
                position_size = target_risk / volatility
                
                # Cap at max position size
                position_size = min(position_size, self.max_position_size)
                
                # Convert to dollar amount
                dollar_size = position_size * portfolio_value
                
                position_sizes[symbol] = {
                    'position_size_pct': position_size * 100,
                    'dollar_size': dollar_size,
                    'volatility': volatility * 100,
                    'target_risk': target_risk * 100
                }
        
        return position_sizes
    
    def factor_based_sizing(self, ideas: List[Dict], portfolio_value: float,
                           factors: Optional[Dict[str, float]] = None) -> Dict[str, float]:
        """
        Calculate position sizes based on multiple factors
        
        Args:
            ideas: List of trade ideas with scores and metrics
            portfolio_value: Total portfolio value
            factors: Optional factor weights {'conviction': 0.4, 'liquidity': 0.3, 'volatility': 0.3}
            
        Returns:
            Dictionary of {symbol: position_size_info}
        """
        if not ideas:
            return {}
        
        # Default factor weights
        if not factors:
            factors = {
                'conviction': 0.4,  # Based on composite score
                'liquidity': 0.3,   # Based on market cap/volume
                'volatility': 0.3   # Inverse volatility (lower vol = larger size)
            }
        
        # Calculate factor scores for each idea
        factor_scores = []
        
        for idea in ideas:
            symbol = idea.get('symbol', '')
            if not symbol:
                continue
            
            # Conviction score (from composite score)
            composite_score = idea.get('composite_score', 50)
            conviction_score = (composite_score - 50) / 50  # Normalize to -1 to 1
            
            # Liquidity score (simplified - would need market cap/volume data)
            market_cap = idea.get('market_cap', 0)
            if market_cap > 50000:  # > ₹50k Cr
                liquidity_score = 1.0
            elif market_cap > 10000:  # > ₹10k Cr
                liquidity_score = 0.7
            elif market_cap > 5000:  # > ₹5k Cr
                liquidity_score = 0.5
            else:
                liquidity_score = 0.3
            
            # Volatility score (inverse - lower vol = higher score)
            volatility = idea.get('volatility', 30)  # Annualized %
            if volatility < 20:
                vol_score = 1.0
            elif volatility < 30:
                vol_score = 0.7
            elif volatility < 40:
                vol_score = 0.5
            else:
                vol_score = 0.3
            
            # Combined factor score
            factor_score = (
                conviction_score * factors['conviction'] +
                liquidity_score * factors['liquidity'] +
                vol_score * factors['volatility']
            )
            
            factor_scores.append({
                'symbol': symbol,
                'factor_score': factor_score,
                'conviction_score': conviction_score,
                'liquidity_score': liquidity_score,
                'volatility_score': vol_score,
                'idea': idea
            })
        
        if not factor_scores:
            return {}
        
        # Normalize factor scores to sum to 1
        total_score = sum(abs(fs['factor_score']) for fs in factor_scores)
        if total_score == 0:
            return {}
        
        position_sizes = {}
        
        for fs in factor_scores:
            symbol = fs['symbol']
            normalized_score = abs(fs['factor_score']) / total_score
            
            # Base position size
            base_size = normalized_score
            
            # Apply max position size constraint
            position_size = min(base_size, self.max_position_size)
            
            # Convert to dollar amount
            dollar_size = position_size * portfolio_value
            
            position_sizes[symbol] = {
                'position_size_pct': position_size * 100,
                'dollar_size': dollar_size,
                'factor_score': fs['factor_score'],
                'conviction_score': fs['conviction_score'],
                'liquidity_score': fs['liquidity_score'],
                'volatility_score': fs['volatility_score']
            }
        
        return position_sizes
    
    def kelly_criterion_sizing(self, win_rate: float, avg_win: float, 
                              avg_loss: float, portfolio_value: float) -> Dict[str, float]:
        """
        Calculate position size using Kelly Criterion
        
        Args:
            win_rate: Win rate (0 to 1)
            avg_win: Average win percentage
            avg_loss: Average loss percentage (positive number)
            portfolio_value: Total portfolio value
            
        Returns:
            Dictionary with Kelly-based position size
        """
        if win_rate <= 0 or win_rate >= 1:
            return {}
        
        if avg_loss <= 0:
            return {}
        
        # Kelly fraction: f = (p * b - q) / b
        # where p = win rate, q = 1 - p, b = avg_win / avg_loss
        p = win_rate
        q = 1 - p
        b = avg_win / avg_loss if avg_loss > 0 else 0
        
        if b <= 0:
            return {}
        
        kelly_fraction = (p * b - q) / b
        
        # Apply max Kelly constraint
        kelly_fraction = min(kelly_fraction, self.max_kelly_fraction)
        kelly_fraction = max(0, kelly_fraction)  # No negative Kelly
        
        dollar_size = kelly_fraction * portfolio_value
        
        return {
            'kelly_fraction': round(kelly_fraction, 4),
            'position_size_pct': round(kelly_fraction * 100, 2),
            'dollar_size': round(dollar_size, 2),
            'win_rate': win_rate,
            'avg_win': avg_win,
            'avg_loss': avg_loss,
            'kelly_ratio': round(b, 2)
        }
    
    def volatility_based_sizing(self, symbol: str, target_volatility: float,
                               portfolio_value: float, data_loader) -> Dict[str, float]:
        """
        Calculate position size to target a specific portfolio volatility
        
        Args:
            symbol: Stock symbol
            target_volatility: Target portfolio volatility (annualized %)
            portfolio_value: Total portfolio value
            data_loader: DataLoader instance
            
        Returns:
            Dictionary with position size
        """
        try:
            df = data_loader.get_ohlcv(symbol, period="1y")
            if df.empty or len(df) < 30:
                return {}
            
            price_col = 'Adj Close' if 'Adj Close' in df.columns else 'Close'
            returns = df[price_col].pct_change().dropna()
            
            if len(returns) < 30:
                return {}
            
            # Stock volatility (annualized)
            stock_volatility = returns.std() * np.sqrt(252)
            
            if stock_volatility <= 0:
                return {}
            
            # Position size to achieve target volatility
            # Portfolio Vol = Position Size * Stock Vol
            # Position Size = Target Vol / Stock Vol
            
            position_size = target_volatility / stock_volatility
            
            # Cap at max position size
            position_size = min(position_size, self.max_position_size)
            position_size = max(0, position_size)
            
            dollar_size = position_size * portfolio_value
            
            return {
                'position_size_pct': round(position_size * 100, 2),
                'dollar_size': round(dollar_size, 2),
                'stock_volatility': round(stock_volatility * 100, 2),
                'target_volatility': round(target_volatility * 100, 2)
            }
            
        except Exception as e:
            logger.debug(f"Error in volatility-based sizing for {symbol}: {e}")
            return {}
    
    def get_optimal_sizing(self, idea: Dict, portfolio_value: float,
                          current_portfolio: Optional[List[Dict]] = None,
                          data_loader=None, method: str = 'kelly') -> Dict[str, Any]:
        """
        Get optimal position size using multiple methods
        
        Args:
            idea: Trade idea dictionary
            portfolio_value: Total portfolio value
            current_portfolio: Current portfolio positions
            data_loader: DataLoader instance
            method: 'kelly', 'risk_parity', 'volatility', or 'factor'
            
        Returns:
            Dictionary with optimal position size and rationale
        """
        symbol = idea.get('symbol', '')
        if not symbol:
            return {}
        
        sizing_result = {}
        
        if method == 'kelly':
            win_rate = idea.get('estimated_win_rate', 0.5) / 100 if idea.get('estimated_win_rate', 0) > 1 else idea.get('estimated_win_rate', 0.5)
            avg_win = idea.get('avg_win_pct', 5) / 100
            avg_loss = abs(idea.get('avg_loss_pct', 3)) / 100
            
            kelly_result = self.kelly_criterion_sizing(win_rate, avg_win, avg_loss, portfolio_value)
            if kelly_result:
                sizing_result = kelly_result
                sizing_result['method'] = 'Kelly Criterion'
                sizing_result['rationale'] = f"Based on win rate {win_rate*100:.1f}%, avg win {avg_win*100:.1f}%, avg loss {avg_loss*100:.1f}%"
        
        elif method == 'risk_parity':
            if data_loader:
                risk_parity_result = self.risk_parity_sizing([symbol], portfolio_value, data_loader)
                if symbol in risk_parity_result:
                    sizing_result = risk_parity_result[symbol]
                    sizing_result['method'] = 'Risk Parity'
                    sizing_result['rationale'] = "Equal risk contribution approach"
        
        elif method == 'volatility':
            target_vol = self.config.get('risk', {}).get('target_portfolio_volatility', 0.15)
            if data_loader:
                vol_result = self.volatility_based_sizing(symbol, target_vol, portfolio_value, data_loader)
                if vol_result:
                    sizing_result = vol_result
                    sizing_result['method'] = 'Volatility-Based'
                    sizing_result['rationale'] = f"Target portfolio volatility: {target_vol*100:.1f}%"
        
        elif method == 'factor':
            factor_result = self.factor_based_sizing([idea], portfolio_value)
            if symbol in factor_result:
                sizing_result = factor_result[symbol]
                sizing_result['method'] = 'Factor-Based'
                sizing_result['rationale'] = "Based on conviction, liquidity, and volatility factors"
        
        # Add shares calculation if price available
        current_price = idea.get('current_price', 0)
        if current_price > 0 and sizing_result.get('dollar_size'):
            shares = sizing_result['dollar_size'] / current_price
            sizing_result['shares'] = int(shares)
        
        return sizing_result

