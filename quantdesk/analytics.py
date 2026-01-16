"""
Advanced Hedge Fund-Level Analytics Module
Includes: Risk Metrics, Options Greeks, Performance Metrics, Portfolio Optimization,
Stress Testing, Factor Analysis, and Performance Attribution
"""
import logging
from typing import Dict, List, Optional, Tuple, Any
import warnings

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import norm

logger = logging.getLogger(__name__)

# Suppress warnings for cleaner output
warnings.filterwarnings('ignore', category=RuntimeWarning)


# ============================================================================
# ADVANCED RISK METRICS
# ============================================================================

class RiskMetrics:
    """Calculate advanced risk metrics for portfolios and individual positions"""
    
    @staticmethod
    def calculate_var(returns: pd.Series, confidence_level: float = 0.95, 
                     method: str = 'historical') -> float:
        """
        Calculate Value at Risk (VaR)
        
        Args:
            returns: Series of returns
            confidence_level: Confidence level (0.95 = 95% VaR)
            method: 'historical', 'parametric', or 'monte_carlo'
        
        Returns:
            VaR as a percentage
        """
        if returns.empty or len(returns) < 30:
            return 0.0
        
        returns_clean = returns.dropna()
        
        if method == 'historical':
            # Historical simulation method
            var = np.percentile(returns_clean, (1 - confidence_level) * 100)
            return abs(var) * 100
        
        elif method == 'parametric':
            # Parametric method (assumes normal distribution)
            mean = returns_clean.mean()
            std = returns_clean.std()
            z_score = norm.ppf(1 - confidence_level)
            var = abs(mean + z_score * std)
            return var * 100
        
        elif method == 'monte_carlo':
            # Monte Carlo simulation
            mean = returns_clean.mean()
            std = returns_clean.std()
            simulations = 10000
            simulated_returns = np.random.normal(mean, std, simulations)
            var = np.percentile(simulated_returns, (1 - confidence_level) * 100)
            return abs(var) * 100
        
        return 0.0
    
    @staticmethod
    def calculate_cvar(returns: pd.Series, confidence_level: float = 0.95) -> float:
        """
        Calculate Conditional Value at Risk (CVaR) / Expected Shortfall
        
        Args:
            returns: Series of returns
            confidence_level: Confidence level (0.95 = 95% CVaR)
        
        Returns:
            CVaR as a percentage
        """
        if returns.empty or len(returns) < 30:
            return 0.0
        
        returns_clean = returns.dropna()
        
        # CVaR is the mean of returns below VaR threshold
        threshold = np.percentile(returns_clean, (1 - confidence_level) * 100)
        tail_returns = returns_clean[returns_clean <= threshold]
        
        if len(tail_returns) > 0:
            cvar = tail_returns.mean()
            return abs(cvar) * 100
        
        return 0.0
    
    @staticmethod
    def calculate_beta(asset_returns: pd.Series, market_returns: pd.Series) -> float:
        """
        Calculate Beta (market exposure)
        
        Args:
            asset_returns: Returns of the asset
            market_returns: Returns of the market (benchmark)
        
        Returns:
            Beta coefficient
        """
        if asset_returns.empty or market_returns.empty:
            return 1.0
        
        # Align indices
        aligned = pd.DataFrame({
            'asset': asset_returns,
            'market': market_returns
        }).dropna()
        
        if len(aligned) < 30:
            return 1.0
        
        # Calculate covariance and variance
        covariance = aligned['asset'].cov(aligned['market'])
        market_variance = aligned['market'].var()
        
        if market_variance == 0:
            return 1.0
        
        beta = covariance / market_variance
        return round(beta, 4)
    
    @staticmethod
    def calculate_alpha(asset_returns: pd.Series, market_returns: pd.Series, 
                       risk_free_rate: float = 0.06) -> float:
        """
        Calculate Alpha (risk-adjusted excess returns)
        
        Args:
            asset_returns: Returns of the asset
            market_returns: Returns of the market (benchmark)
            risk_free_rate: Annual risk-free rate (default 6% for India)
        
        Returns:
            Annualized Alpha as percentage
        """
        if asset_returns.empty or market_returns.empty:
            return 0.0
        
        # Align indices
        aligned = pd.DataFrame({
            'asset': asset_returns,
            'market': market_returns
        }).dropna()
        
        if len(aligned) < 30:
            return 0.0
        
        beta = RiskMetrics.calculate_beta(aligned['asset'], aligned['market'])
        
        # Daily risk-free rate
        daily_rf = risk_free_rate / 252
        
        # Calculate excess returns
        asset_excess = aligned['asset'] - daily_rf
        market_excess = aligned['market'] - daily_rf
        
        # Alpha = mean(excess_asset) - beta * mean(excess_market)
        alpha_daily = asset_excess.mean() - beta * market_excess.mean()
        
        # Annualize
        alpha_annual = alpha_daily * 252 * 100
        return round(alpha_annual, 4)
    
    @staticmethod
    def calculate_correlation_matrix(returns_df: pd.DataFrame) -> pd.DataFrame:
        """
        Calculate correlation matrix for multiple assets
        
        Args:
            returns_df: DataFrame with returns (columns = assets, index = dates)
        
        Returns:
            Correlation matrix
        """
        if returns_df.empty:
            return pd.DataFrame()
        
        return returns_df.corr()
    
    @staticmethod
    def calculate_portfolio_risk_decomposition(weights: Dict[str, float],
                                              returns_df: pd.DataFrame,
                                              portfolio_value: float) -> Dict[str, Dict]:
        """
        Calculate risk contribution of each position to portfolio risk
        
        Args:
            weights: Dictionary of {symbol: weight} (weights should sum to 1.0)
            returns_df: DataFrame with returns (columns = symbols, index = dates)
            portfolio_value: Total portfolio value
        
        Returns:
            Dictionary with risk metrics per position
        """
        if returns_df.empty or not weights:
            return {}
        
        # Calculate portfolio returns
        portfolio_returns = pd.Series(0.0, index=returns_df.index)
        for symbol, weight in weights.items():
            if symbol in returns_df.columns:
                portfolio_returns += weight * returns_df[symbol]
        
        portfolio_std = portfolio_returns.std()
        portfolio_var = portfolio_returns.var()
        
        risk_decomp = {}
        
        for symbol, weight in weights.items():
            if symbol not in returns_df.columns:
                continue
            
            asset_returns = returns_df[symbol]
            
            # Marginal contribution to risk (MCR)
            covariance = asset_returns.cov(portfolio_returns)
            mcr = weight * covariance / portfolio_std if portfolio_std > 0 else 0
            
            # Risk contribution (RC)
            rc = mcr * weight
            
            # Percentage contribution
            rc_pct = (rc / portfolio_var * 100) if portfolio_var > 0 else 0
            
            # Value at risk contribution
            var_contribution = abs(rc_pct * portfolio_value / 100)
            
            risk_decomp[symbol] = {
                'weight': round(weight * 100, 2),
                'marginal_risk_contribution': round(mcr, 6),
                'risk_contribution': round(rc, 6),
                'risk_contribution_pct': round(rc_pct, 2),
                'var_contribution': round(var_contribution, 2)
            }
        
        return risk_decomp


# ============================================================================
# OPTIONS GREEKS
# ============================================================================

class OptionsGreeks:
    """Calculate options Greeks (Delta, Gamma, Theta, Vega) using Black-Scholes"""
    
    @staticmethod
    def black_scholes_price(S: float, K: float, T: float, r: float, 
                           sigma: float, option_type: str = 'call') -> float:
        """
        Calculate Black-Scholes option price
        
        Args:
            S: Current stock price
            K: Strike price
            T: Time to expiration (in years)
            r: Risk-free rate (annual)
            sigma: Volatility (annual)
            option_type: 'call' or 'put'
        
        Returns:
            Option price
        """
        if T <= 0:
            # Option expired
            if option_type == 'call':
                return max(S - K, 0)
            else:
                return max(K - S, 0)
        
        if sigma <= 0:
            return 0.0
        
        d1 = (np.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * np.sqrt(T))
        d2 = d1 - sigma * np.sqrt(T)
        
        if option_type == 'call':
            price = S * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2)
        else:  # put
            price = K * np.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)
        
        return max(price, 0)
    
    @staticmethod
    def calculate_delta(S: float, K: float, T: float, r: float, 
                       sigma: float, option_type: str = 'call') -> float:
        """
        Calculate Delta (price sensitivity)
        
        Returns:
            Delta value (0 to 1 for calls, -1 to 0 for puts)
        """
        if T <= 0 or sigma <= 0:
            return 1.0 if option_type == 'call' else -1.0
        
        d1 = (np.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * np.sqrt(T))
        
        if option_type == 'call':
            return norm.cdf(d1)
        else:  # put
            return norm.cdf(d1) - 1
    
    @staticmethod
    def calculate_gamma(S: float, K: float, T: float, r: float, 
                       sigma: float) -> float:
        """
        Calculate Gamma (delta sensitivity)
        
        Returns:
            Gamma value
        """
        if T <= 0 or sigma <= 0:
            return 0.0
        
        d1 = (np.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * np.sqrt(T))
        gamma = norm.pdf(d1) / (S * sigma * np.sqrt(T))
        return gamma
    
    @staticmethod
    def calculate_theta(S: float, K: float, T: float, r: float, 
                       sigma: float, option_type: str = 'call') -> float:
        """
        Calculate Theta (time decay) per day
        
        Returns:
            Theta (negative value, loss per day)
        """
        if T <= 0 or sigma <= 0:
            return 0.0
        
        d1 = (np.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * np.sqrt(T))
        d2 = d1 - sigma * np.sqrt(T)
        
        term1 = -S * norm.pdf(d1) * sigma / (2 * np.sqrt(T))
        
        if option_type == 'call':
            term2 = -r * K * np.exp(-r * T) * norm.cdf(d2)
        else:  # put
            term2 = r * K * np.exp(-r * T) * norm.cdf(-d2)
        
        theta = (term1 + term2) / 365  # Convert to daily
        return theta
    
    @staticmethod
    def calculate_vega(S: float, K: float, T: float, r: float, 
                      sigma: float) -> float:
        """
        Calculate Vega (volatility sensitivity) per 1% change in IV
        
        Returns:
            Vega (positive value, gain per 1% IV increase)
        """
        if T <= 0 or sigma <= 0:
            return 0.0
        
        d1 = (np.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * np.sqrt(T))
        vega = S * norm.pdf(d1) * np.sqrt(T) / 100  # Per 1% change
        return vega
    
    @staticmethod
    def calculate_all_greeks(S: float, K: float, T: float, r: float, 
                            sigma: float, option_type: str = 'call') -> Dict:
        """
        Calculate all Greeks at once
        
        Returns:
            Dictionary with all Greeks and option price
        """
        price = OptionsGreeks.black_scholes_price(S, K, T, r, sigma, option_type)
        delta = OptionsGreeks.calculate_delta(S, K, T, r, sigma, option_type)
        gamma = OptionsGreeks.calculate_gamma(S, K, T, r, sigma)
        theta = OptionsGreeks.calculate_theta(S, K, T, r, sigma, option_type)
        vega = OptionsGreeks.calculate_vega(S, K, T, r, sigma)
        
        return {
            'price': round(price, 2),
            'delta': round(delta, 4),
            'gamma': round(gamma, 6),
            'theta': round(theta, 2),
            'vega': round(vega, 2),
            'option_type': option_type,
            'spot_price': S,
            'strike': K,
            'time_to_expiry': round(T * 365, 1),  # Days
            'iv': round(sigma * 100, 2)  # As percentage
        }


# ============================================================================
# ENHANCED PERFORMANCE METRICS
# ============================================================================

class PerformanceMetrics:
    """Calculate advanced performance metrics"""
    
    @staticmethod
    def calculate_sharpe_ratio(returns: pd.Series, risk_free_rate: float = 0.06) -> float:
        """
        Calculate Sharpe Ratio (risk-adjusted returns)
        
        Args:
            returns: Series of returns
            risk_free_rate: Annual risk-free rate (default 6% for India)
        
        Returns:
            Sharpe ratio
        """
        if returns.empty or len(returns) < 30:
            return 0.0
        
        returns_clean = returns.dropna()
        
        # Annualized excess return
        excess_return = (returns_clean.mean() - risk_free_rate / 252) * 252
        
        # Annualized volatility
        volatility = returns_clean.std() * np.sqrt(252)
        
        if volatility == 0:
            return 0.0
        
        sharpe = excess_return / volatility
        return round(sharpe, 4)
    
    @staticmethod
    def calculate_max_drawdown(returns: pd.Series) -> Dict[str, float]:
        """
        Calculate Maximum Drawdown
        
        Args:
            returns: Series of returns
        
        Returns:
            Dictionary with max drawdown percentage and duration
        """
        if returns.empty or len(returns) < 10:
            return {'max_drawdown': 0.0, 'max_drawdown_duration': 0}
        
        returns_clean = returns.dropna()
        
        # Calculate cumulative returns
        cumulative = (1 + returns_clean).cumprod()
        
        # Calculate running maximum
        running_max = cumulative.expanding().max()
        
        # Calculate drawdown
        drawdown = (cumulative - running_max) / running_max
        
        # Maximum drawdown
        max_dd = abs(drawdown.min())
        
        # Drawdown duration (days in max drawdown)
        max_dd_idx = drawdown.idxmin()
        max_dd_start = running_max.loc[:max_dd_idx].idxmax()
        max_dd_duration = (max_dd_idx - max_dd_start).days if hasattr(max_dd_idx - max_dd_start, 'days') else 0
        
        return {
            'max_drawdown': round(max_dd * 100, 2),  # As percentage
            'max_drawdown_duration': max_dd_duration
        }
    
    @staticmethod
    def calculate_all_risk_metrics(returns: pd.Series, benchmark_returns: Optional[pd.Series] = None,
                                   risk_free_rate: float = 0.06) -> Dict[str, Any]:
        """
        Calculate all risk-adjusted metrics at once
        
        Args:
            returns: Series of returns
            benchmark_returns: Optional benchmark returns for comparison
            risk_free_rate: Annual risk-free rate
        
        Returns:
            Dictionary with all risk metrics
        """
        metrics = {}
        
        if returns.empty or len(returns) < 30:
            return metrics
        
        # Basic metrics
        metrics['sharpe_ratio'] = PerformanceMetrics.calculate_sharpe_ratio(returns, risk_free_rate)
        metrics['sortino_ratio'] = PerformanceMetrics.calculate_sortino_ratio(returns, risk_free_rate)
        metrics['calmar_ratio'] = PerformanceMetrics.calculate_calmar_ratio(returns)
        
        # Max drawdown
        dd_metrics = PerformanceMetrics.calculate_max_drawdown(returns)
        metrics.update(dd_metrics)
        
        # Beta and Alpha if benchmark provided
        if benchmark_returns is not None and not benchmark_returns.empty:
            # Align returns
            aligned = pd.DataFrame({
                'asset': returns,
                'benchmark': benchmark_returns
            }).dropna()
            
            if len(aligned) >= 30:
                metrics['beta'] = RiskMetrics.calculate_beta(
                    aligned['asset'], aligned['benchmark']
                )
                metrics['alpha'] = RiskMetrics.calculate_alpha(
                    aligned['asset'], aligned['benchmark'], risk_free_rate
                )
                metrics['information_ratio'] = PerformanceMetrics.calculate_information_ratio(
                    aligned['asset'], aligned['benchmark']
                )
                metrics['correlation'] = aligned['asset'].corr(aligned['benchmark'])
        
        # Volatility (annualized)
        returns_clean = returns.dropna()
        metrics['volatility'] = round(returns_clean.std() * np.sqrt(252) * 100, 2)
        
        # Total return
        total_return = (1 + returns_clean).prod() - 1
        metrics['total_return'] = round(total_return * 100, 2)
        
        return metrics
    
    @staticmethod
    def calculate_sortino_ratio(returns: pd.Series, risk_free_rate: float = 0.06,
                               target_return: float = 0.0) -> float:
        """
        Calculate Sortino Ratio (downside risk-adjusted returns)
        
        Args:
            returns: Series of returns
            risk_free_rate: Annual risk-free rate
            target_return: Target return (default 0)
        
        Returns:
            Sortino ratio
        """
        if returns.empty or len(returns) < 30:
            return 0.0
        
        returns_clean = returns.dropna()
        
        # Annualized excess return
        excess_return = (returns_clean.mean() - risk_free_rate / 252) * 252
        
        # Downside deviation (only negative deviations from target)
        downside_returns = returns_clean[returns_clean < target_return]
        if len(downside_returns) == 0:
            return 0.0
        
        downside_std = downside_returns.std() * np.sqrt(252)
        
        if downside_std == 0:
            return 0.0
        
        sortino = excess_return / downside_std
        return round(sortino, 4)
    
    @staticmethod
    def calculate_calmar_ratio(returns: pd.Series) -> float:
        """
        Calculate Calmar Ratio (CAGR / Max Drawdown)
        
        Args:
            returns: Series of returns
        
        Returns:
            Calmar ratio
        """
        if returns.empty or len(returns) < 30:
            return 0.0
        
        returns_clean = returns.dropna()
        
        # Calculate CAGR
        total_return = (1 + returns_clean).prod() - 1
        years = len(returns_clean) / 252
        cagr = ((1 + total_return) ** (1 / years) - 1) if years > 0 else 0
        
        # Calculate max drawdown
        cumulative = (1 + returns_clean).cumprod()
        running_max = cumulative.expanding().max()
        drawdown = (cumulative - running_max) / running_max
        max_dd = abs(drawdown.min())
        
        if max_dd == 0:
            return 0.0
        
        calmar = cagr / max_dd
        return round(calmar, 4)
    
    @staticmethod
    def calculate_information_ratio(portfolio_returns: pd.Series, 
                                   benchmark_returns: pd.Series) -> float:
        """
        Calculate Information Ratio (active return / tracking error)
        
        Args:
            portfolio_returns: Portfolio returns
            benchmark_returns: Benchmark returns
        
        Returns:
            Information ratio
        """
        if portfolio_returns.empty or benchmark_returns.empty:
            return 0.0
        
        # Align indices
        aligned = pd.DataFrame({
            'portfolio': portfolio_returns,
            'benchmark': benchmark_returns
        }).dropna()
        
        if len(aligned) < 30:
            return 0.0
        
        # Active returns
        active_returns = aligned['portfolio'] - aligned['benchmark']
        
        # Annualized active return
        active_return_annual = active_returns.mean() * 252
        
        # Tracking error (annualized)
        tracking_error = active_returns.std() * np.sqrt(252)
        
        if tracking_error == 0:
            return 0.0
        
        ir = active_return_annual / tracking_error
        return round(ir, 4)
    
    @staticmethod
    def calculate_mae_mfe(trades: List[Dict]) -> Dict:
        """
        Calculate Maximum Adverse Excursion (MAE) and Maximum Favorable Excursion (MFE)
        
        Args:
            trades: List of trade dictionaries with 'entry_price', 'exit_price', 
                   'high_price', 'low_price', 'pnl'
        
        Returns:
            Dictionary with MAE and MFE statistics
        """
        if not trades:
            return {}
        
        mae_values = []
        mfe_values = []
        
        for trade in trades:
            entry = trade.get('entry_price', 0)
            high = trade.get('high_price', entry)
            low = trade.get('low_price', entry)
            pnl = trade.get('pnl', 0)
            
            if entry <= 0:
                continue
            
            # MAE: Worst intra-trade drawdown (as percentage)
            if pnl >= 0:  # Winning trade
                mae = (low - entry) / entry * 100
            else:  # Losing trade
                mae = (low - entry) / entry * 100
            
            # MFE: Best intra-trade profit (as percentage)
            if pnl >= 0:  # Winning trade
                mfe = (high - entry) / entry * 100
            else:  # Losing trade
                mfe = (high - entry) / entry * 100
            
            mae_values.append(abs(mae))
            mfe_values.append(mfe)
        
        if not mae_values:
            return {}
        
        return {
            'avg_mae': round(np.mean(mae_values), 2),
            'max_mae': round(np.max(mae_values), 2),
            'avg_mfe': round(np.mean(mfe_values), 2),
            'max_mfe': round(np.max(mfe_values), 2),
            'mae_mfe_ratio': round(np.mean(mae_values) / np.mean(mfe_values), 2) if np.mean(mfe_values) > 0 else 0
        }


# ============================================================================
# PORTFOLIO OPTIMIZATION
# ============================================================================

class PortfolioOptimizer:
    """Portfolio optimization using various methods"""
    
    @staticmethod
    def mean_variance_optimization(returns_df: pd.DataFrame, 
                                  risk_free_rate: float = 0.06,
                                  target_return: Optional[float] = None) -> Dict:
        """
        Mean-Variance Optimization (Markowitz)
        
        Args:
            returns_df: DataFrame with returns (columns = assets, index = dates)
            risk_free_rate: Annual risk-free rate
            target_return: Target portfolio return (if None, maximizes Sharpe ratio)
        
        Returns:
            Dictionary with optimal weights and metrics
        """
        if returns_df.empty:
            return {}
        
        returns_clean = returns_df.dropna()
        n_assets = len(returns_clean.columns)
        
        if n_assets == 0:
            return {}
        
        # Expected returns (annualized)
        mean_returns = returns_clean.mean() * 252
        
        # Covariance matrix (annualized)
        cov_matrix = returns_clean.cov() * 252
        
        # Objective function: minimize negative Sharpe ratio
        def negative_sharpe(weights):
            portfolio_return = np.dot(weights, mean_returns)
            portfolio_std = np.sqrt(np.dot(weights, np.dot(cov_matrix, weights)))
            sharpe = (portfolio_return - risk_free_rate) / portfolio_std if portfolio_std > 0 else 0
            return -sharpe
        
        # Constraints: weights sum to 1
        constraints = {'type': 'eq', 'fun': lambda w: np.sum(w) - 1}
        
        # Bounds: weights between 0 and 1 (long-only)
        bounds = tuple((0, 1) for _ in range(n_assets))
        
        # Initial guess: equal weights
        initial_weights = np.array([1.0 / n_assets] * n_assets)
        
        try:
            result = minimize(negative_sharpe, initial_weights, method='SLSQP',
                            bounds=bounds, constraints=constraints)
            
            if result.success:
                optimal_weights = result.x
                
                # Calculate portfolio metrics
                portfolio_return = np.dot(optimal_weights, mean_returns)
                portfolio_std = np.sqrt(np.dot(optimal_weights, np.dot(cov_matrix, optimal_weights)))
                sharpe = (portfolio_return - risk_free_rate) / portfolio_std if portfolio_std > 0 else 0
                
                # Create weights dictionary
                weights_dict = {
                    asset: round(weight * 100, 2)
                    for asset, weight in zip(returns_clean.columns, optimal_weights)
                    if weight > 0.001  # Only include significant weights
                }
                
                return {
                    'weights': weights_dict,
                    'expected_return': round(portfolio_return * 100, 2),
                    'expected_volatility': round(portfolio_std * 100, 2),
                    'sharpe_ratio': round(sharpe, 4),
                    'method': 'mean_variance'
                }
        except Exception as e:
            logger.error(f"Mean-variance optimization failed: {e}")
        
        return {}
    
    @staticmethod
    def risk_parity_optimization(returns_df: pd.DataFrame) -> Dict:
        """
        Risk Parity Optimization (equal risk contribution)
        
        Args:
            returns_df: DataFrame with returns (columns = assets, index = dates)
        
        Returns:
            Dictionary with optimal weights and metrics
        """
        if returns_df.empty:
            return {}
        
        returns_clean = returns_df.dropna()
        n_assets = len(returns_clean.columns)
        
        if n_assets == 0:
            return {}
        
        # Covariance matrix (annualized)
        cov_matrix = returns_clean.cov() * 252
        
        # Objective: minimize sum of squared differences in risk contributions
        def risk_parity_objective(weights):
            portfolio_std = np.sqrt(np.dot(weights, np.dot(cov_matrix, weights)))
            if portfolio_std == 0:
                return 1e10
            
            # Risk contribution of each asset
            marginal_contrib = np.dot(cov_matrix, weights) / portfolio_std
            risk_contrib = weights * marginal_contrib
            
            # Target: equal risk contribution
            target_contrib = portfolio_std / n_assets
            
            # Sum of squared differences
            return np.sum((risk_contrib - target_contrib) ** 2)
        
        # Constraints: weights sum to 1
        constraints = {'type': 'eq', 'fun': lambda w: np.sum(w) - 1}
        
        # Bounds: weights between 0 and 1
        bounds = tuple((0, 1) for _ in range(n_assets))
        
        # Initial guess: equal weights
        initial_weights = np.array([1.0 / n_assets] * n_assets)
        
        try:
            result = minimize(risk_parity_objective, initial_weights, method='SLSQP',
                            bounds=bounds, constraints=constraints)
            
            if result.success:
                optimal_weights = result.x
                
                # Calculate portfolio metrics
                mean_returns = returns_clean.mean() * 252
                portfolio_return = np.dot(optimal_weights, mean_returns)
                portfolio_std = np.sqrt(np.dot(optimal_weights, np.dot(cov_matrix, optimal_weights)))
                
                # Create weights dictionary
                weights_dict = {
                    asset: round(weight * 100, 2)
                    for asset, weight in zip(returns_clean.columns, optimal_weights)
                    if weight > 0.001
                }
                
                return {
                    'weights': weights_dict,
                    'expected_return': round(portfolio_return * 100, 2),
                    'expected_volatility': round(portfolio_std * 100, 2),
                    'method': 'risk_parity'
                }
        except Exception as e:
            logger.error(f"Risk parity optimization failed: {e}")
        
        return {}
    
    @staticmethod
    def efficient_frontier(returns_df: pd.DataFrame, num_portfolios: int = 50,
                          risk_free_rate: float = 0.06) -> List[Dict]:
        """
        Generate efficient frontier
        
        Args:
            returns_df: DataFrame with returns
            num_portfolios: Number of portfolios to generate
            risk_free_rate: Annual risk-free rate
        
        Returns:
            List of portfolios on efficient frontier
        """
        if returns_df.empty:
            return []
        
        returns_clean = returns_df.dropna()
        n_assets = len(returns_clean.columns)
        
        if n_assets == 0:
            return []
        
        mean_returns = returns_clean.mean() * 252
        cov_matrix = returns_clean.cov() * 252
        
        # Get min and max returns
        min_return = mean_returns.min()
        max_return = mean_returns.max()
        
        target_returns = np.linspace(min_return, max_return, num_portfolios)
        
        efficient_portfolios = []
        
        for target_ret in target_returns:
            # Minimize volatility for given return
            def portfolio_volatility(weights):
                return np.sqrt(np.dot(weights, np.dot(cov_matrix, weights)))
            
            constraints = [
                {'type': 'eq', 'fun': lambda w: np.sum(w) - 1},
                {'type': 'eq', 'fun': lambda w: np.dot(w, mean_returns) - target_ret}
            ]
            
            bounds = tuple((0, 1) for _ in range(n_assets))
            initial_weights = np.array([1.0 / n_assets] * n_assets)
            
            try:
                result = minimize(portfolio_volatility, initial_weights, method='SLSQP',
                                bounds=bounds, constraints=constraints)
                
                if result.success:
                    weights = result.x
                    vol = result.fun
                    ret = np.dot(weights, mean_returns)
                    sharpe = (ret - risk_free_rate) / vol if vol > 0 else 0
                    
                    efficient_portfolios.append({
                        'return': round(ret * 100, 2),
                        'volatility': round(vol * 100, 2),
                        'sharpe_ratio': round(sharpe, 4),
                        'weights': {
                            asset: round(weight * 100, 2)
                            for asset, weight in zip(returns_clean.columns, weights)
                            if weight > 0.001
                        }
                    })
            except Exception:
                continue
        
        return efficient_portfolios


# ============================================================================
# STRESS TESTING
# ============================================================================

class StressTester:
    """Stress testing and scenario analysis"""
    
    @staticmethod
    def monte_carlo_simulation(returns: pd.Series, num_simulations: int = 10000,
                              time_horizon: int = 252, initial_value: float = 100000) -> Dict:
        """
        Monte Carlo simulation for portfolio value
        
        Args:
            returns: Historical returns
            num_simulations: Number of simulations
            time_horizon: Time horizon in days
            initial_value: Initial portfolio value
        
        Returns:
            Dictionary with simulation results
        """
        if returns.empty or len(returns) < 30:
            return {}
        
        returns_clean = returns.dropna()
        mean_return = returns_clean.mean()
        std_return = returns_clean.std()
        
        # Simulate future returns
        simulated_values = []
        
        for _ in range(num_simulations):
            # Generate random returns
            random_returns = np.random.normal(mean_return, std_return, time_horizon)
            # Calculate final value
            final_value = initial_value * (1 + random_returns).prod()
            simulated_values.append(final_value)
        
        simulated_values = np.array(simulated_values)
        
        return {
            'mean_value': round(np.mean(simulated_values), 2),
            'median_value': round(np.median(simulated_values), 2),
            'std_value': round(np.std(simulated_values), 2),
            'min_value': round(np.min(simulated_values), 2),
            'max_value': round(np.max(simulated_values), 2),
            'var_95': round(np.percentile(simulated_values, 5), 2),
            'var_99': round(np.percentile(simulated_values, 1), 2),
            'cvar_95': round(np.mean(simulated_values[simulated_values <= np.percentile(simulated_values, 5)]), 2),
            'cvar_99': round(np.mean(simulated_values[simulated_values <= np.percentile(simulated_values, 1)]), 2)
        }
    
    @staticmethod
    def scenario_analysis(portfolio_weights: Dict[str, float],
                         returns_df: pd.DataFrame,
                         scenarios: Dict[str, Dict[str, float]],
                         portfolio_value: float) -> Dict[str, Dict]:
        """
        Scenario analysis: "What-if" analysis
        
        Args:
            portfolio_weights: Current portfolio weights
            returns_df: Historical returns
            scenarios: Dictionary of scenarios with asset returns
                       e.g., {'crash': {'RELIANCE.NS': -0.20, 'TCS.NS': -0.15}}
            portfolio_value: Current portfolio value
        
        Returns:
            Dictionary with scenario results
        """
        if returns_df.empty or not portfolio_weights:
            return {}
        
        scenario_results = {}
        
        for scenario_name, asset_returns in scenarios.items():
            scenario_pnl = 0
            scenario_value = portfolio_value
            
            for asset, weight in portfolio_weights.items():
                if asset in asset_returns:
                    # Apply scenario return
                    asset_return = asset_returns[asset]
                    asset_value = portfolio_value * (weight / 100)
                    asset_pnl = asset_value * asset_return
                    scenario_pnl += asset_pnl
                    scenario_value += asset_pnl
            
            scenario_results[scenario_name] = {
                'portfolio_value': round(scenario_value, 2),
                'pnl': round(scenario_pnl, 2),
                'pnl_pct': round((scenario_pnl / portfolio_value) * 100, 2)
            }
        
        return scenario_results
    
    @staticmethod
    def historical_stress_test(returns: pd.Series, stress_periods: List[Tuple[str, str]],
                              initial_value: float = 100000) -> Dict[str, Dict]:
        """
        Historical stress test using past crisis periods
        
        Args:
            returns: Historical returns with datetime index
            stress_periods: List of (start_date, end_date) tuples
            initial_value: Initial portfolio value
        
        Returns:
            Dictionary with stress test results
        """
        if returns.empty:
            return {}
        
        stress_results = {}
        
        for period_name, (start_date, end_date) in stress_periods:
            try:
                period_returns = returns.loc[start_date:end_date]
                if period_returns.empty:
                    continue
                
                # Calculate cumulative return
                cumulative_return = (1 + period_returns).prod() - 1
                final_value = initial_value * (1 + cumulative_return)
                pnl = final_value - initial_value
                
                # Calculate max drawdown during period
                cumulative = (1 + period_returns).cumprod()
                running_max = cumulative.expanding().max()
                drawdown = (cumulative - running_max) / running_max
                max_dd = abs(drawdown.min())
                
                stress_results[period_name] = {
                    'start_date': start_date,
                    'end_date': end_date,
                    'final_value': round(final_value, 2),
                    'pnl': round(pnl, 2),
                    'return_pct': round(cumulative_return * 100, 2),
                    'max_drawdown': round(max_dd * 100, 2),
                    'days': len(period_returns)
                }
            except Exception as e:
                logger.error(f"Error in historical stress test for {period_name}: {e}")
                continue
        
        return stress_results


# ============================================================================
# FACTOR ANALYSIS
# ============================================================================

class FactorAnalyzer:
    """Factor analysis and attribution"""
    
    @staticmethod
    def calculate_factor_exposure(asset_returns: pd.Series,
                                 factor_returns: pd.DataFrame) -> Dict:
        """
        Calculate factor exposure using regression
        
        Args:
            asset_returns: Asset returns
            factor_returns: DataFrame with factor returns (columns = factors)
        
        Returns:
            Dictionary with factor exposures (betas) and R-squared
        """
        if asset_returns.empty or factor_returns.empty:
            return {}
        
        # Align indices
        aligned = pd.DataFrame({'asset': asset_returns})
        for factor in factor_returns.columns:
            aligned[factor] = factor_returns[factor]
        
        aligned = aligned.dropna()
        
        if len(aligned) < 30:
            return {}
        
        # Multiple regression
        X = aligned[factor_returns.columns].values
        y = aligned['asset'].values
        
        try:
            # Add intercept
            X_with_intercept = np.column_stack([np.ones(len(X)), X])
            
            # OLS regression
            beta = np.linalg.lstsq(X_with_intercept, y, rcond=None)[0]
            
            # Calculate R-squared
            y_pred = X_with_intercept @ beta
            ss_res = np.sum((y - y_pred) ** 2)
            ss_tot = np.sum((y - np.mean(y)) ** 2)
            r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0
            
            # Create results dictionary
            results = {
                'alpha': round(beta[0] * 252 * 100, 4),  # Annualized
                'r_squared': round(r_squared, 4)
            }
            
            # Factor exposures
            for i, factor in enumerate(factor_returns.columns):
                results[factor] = round(beta[i + 1], 4)
            
            return results
        except Exception as e:
            logger.error(f"Factor analysis failed: {e}")
            return {}
    
    @staticmethod
    def style_analysis(asset_returns: pd.Series,
                      style_benchmarks: pd.DataFrame) -> Dict:
        """
        Style analysis (returns-based style analysis)
        
        Args:
            asset_returns: Asset returns
            style_benchmarks: DataFrame with style benchmark returns
                            (e.g., growth, value, momentum, size)
        
        Returns:
            Dictionary with style weights (must sum to 1.0)
        """
        if asset_returns.empty or style_benchmarks.empty:
            return {}
        
        # Align indices
        aligned = pd.DataFrame({'asset': asset_returns})
        for style in style_benchmarks.columns:
            aligned[style] = style_benchmarks[style]
        
        aligned = aligned.dropna()
        
        if len(aligned) < 30:
            return {}
        
        # Constrained regression: minimize tracking error, weights sum to 1
        def tracking_error(weights):
            portfolio_returns = np.dot(aligned[style_benchmarks.columns].values, weights)
            error = aligned['asset'].values - portfolio_returns
            return np.sum(error ** 2)
        
        constraints = {'type': 'eq', 'fun': lambda w: np.sum(w) - 1}
        bounds = tuple((0, 1) for _ in range(len(style_benchmarks.columns)))
        initial_weights = np.array([1.0 / len(style_benchmarks.columns)] * len(style_benchmarks.columns))
        
        try:
            result = minimize(tracking_error, initial_weights, method='SLSQP',
                            bounds=bounds, constraints=constraints)
            
            if result.success:
                style_weights = {
                    style: round(weight * 100, 2)
                    for style, weight in zip(style_benchmarks.columns, result.x)
                    if weight > 0.001
                }
                
                # Calculate R-squared
                portfolio_returns = np.dot(aligned[style_benchmarks.columns].values, result.x)
                ss_res = np.sum((aligned['asset'].values - portfolio_returns) ** 2)
                ss_tot = np.sum((aligned['asset'].values - np.mean(aligned['asset'].values)) ** 2)
                r_squared = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0
                
                return {
                    'style_weights': style_weights,
                    'r_squared': round(r_squared, 4)
                }
        except Exception as e:
            logger.error(f"Style analysis failed: {e}")
        
        return {}


# ============================================================================
# PERFORMANCE ATTRIBUTION
# ============================================================================

class PerformanceAttribution:
    """Performance attribution analysis"""
    
    @staticmethod
    def brinson_attribution(portfolio_returns: pd.Series,
                           benchmark_returns: pd.Series,
                           portfolio_weights: Dict[str, float],
                           benchmark_weights: Dict[str, float],
                           asset_returns: pd.DataFrame) -> Dict:
        """
        Brinson attribution model
        
        Args:
            portfolio_returns: Portfolio returns
            benchmark_returns: Benchmark returns
            portfolio_weights: Portfolio weights {asset: weight_pct}
            benchmark_weights: Benchmark weights {asset: weight_pct}
            asset_returns: DataFrame with asset returns
        
        Returns:
            Dictionary with attribution breakdown
        """
        if portfolio_returns.empty or benchmark_returns.empty:
            return {}
        
        # Align returns
        aligned = pd.DataFrame({
            'portfolio': portfolio_returns,
            'benchmark': benchmark_returns
        }).dropna()
        
        if len(aligned) < 30:
            return {}
        
        # Convert weights to decimals
        port_weights = {k: v / 100 for k, v in portfolio_weights.items()}
        bench_weights = {k: v / 100 for k, v in benchmark_weights.items()}
        
        # Get common assets
        common_assets = set(port_weights.keys()) & set(bench_weights.keys()) & set(asset_returns.columns)
        
        if not common_assets:
            return {}
        
        # Calculate attribution components
        allocation_effect = 0
        selection_effect = 0
        interaction_effect = 0
        
        for asset in common_assets:
            if asset not in asset_returns.columns:
                continue
            
            asset_ret = asset_returns[asset].mean() * 252  # Annualized
            bench_ret = benchmark_returns.mean() * 252
            
            port_w = port_weights.get(asset, 0)
            bench_w = bench_weights.get(asset, 0)
            
            # Allocation effect: (w_p - w_b) * (R_b - R_benchmark)
            allocation_effect += (port_w - bench_w) * (bench_ret - benchmark_returns.mean() * 252)
            
            # Selection effect: w_b * (R_p - R_b)
            selection_effect += bench_w * (asset_ret - bench_ret)
            
            # Interaction effect: (w_p - w_b) * (R_p - R_b)
            interaction_effect += (port_w - bench_w) * (asset_ret - bench_ret)
        
        total_active_return = (portfolio_returns.mean() - benchmark_returns.mean()) * 252
        
        return {
            'total_active_return': round(total_active_return * 100, 2),
            'allocation_effect': round(allocation_effect * 100, 2),
            'selection_effect': round(selection_effect * 100, 2),
            'interaction_effect': round(interaction_effect * 100, 2),
            'total_attribution': round((allocation_effect + selection_effect + interaction_effect) * 100, 2)
        }
    
    @staticmethod
    def sector_attribution(portfolio_weights: Dict[str, float],
                          sector_mapping: Dict[str, str],
                          asset_returns: pd.DataFrame) -> Dict[str, Dict]:
        """
        Sector attribution analysis
        
        Args:
            portfolio_weights: Portfolio weights {asset: weight_pct}
            sector_mapping: Asset to sector mapping {asset: sector}
            asset_returns: DataFrame with asset returns
        
        Returns:
            Dictionary with sector-level attribution
        """
        if not portfolio_weights or not sector_mapping:
            return {}
        
        # Group by sector
        sector_weights = {}
        sector_returns = {}
        
        for asset, weight in portfolio_weights.items():
            if asset not in sector_mapping:
                continue
            
            sector = sector_mapping[asset]
            
            if sector not in sector_weights:
                sector_weights[sector] = 0
                sector_returns[sector] = []
            
            sector_weights[sector] += weight / 100
            
            if asset in asset_returns.columns:
                asset_ret = asset_returns[asset].mean() * 252
                sector_returns[sector].append(asset_ret)
        
        # Calculate sector-level metrics
        sector_attribution = {}
        
        for sector, weight in sector_weights.items():
            if sector in sector_returns and sector_returns[sector]:
                avg_return = np.mean(sector_returns[sector])
                contribution = weight * avg_return
                
                sector_attribution[sector] = {
                    'weight': round(weight * 100, 2),
                    'return': round(avg_return * 100, 2),
                    'contribution': round(contribution * 100, 2)
                }
        
        return sector_attribution

