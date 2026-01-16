"""
Enhanced Backtesting Module
Provides performance attribution, strategy performance dashboard, and advanced backtesting metrics
"""
import logging
from typing import Dict, List, Optional, Any
from datetime import datetime
import warnings

import numpy as np

logger = logging.getLogger(__name__)
warnings.filterwarnings('ignore', category=RuntimeWarning)


class EnhancedBacktesting:
    """Enhanced backtesting with performance attribution"""
    
    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        
    def calculate_performance_attribution(self, trades: List[Dict], 
                                         signals: Dict[str, List[str]]) -> Dict[str, Any]:
        """
        Calculate performance attribution by signal type
        
        Args:
            trades: List of trade dictionaries with 'pnl', 'entry_date', 'exit_date', 'symbol'
            signals: Dictionary of {symbol: [list of signal types]}
            
        Returns:
            Dictionary with performance attribution
        """
        if not trades:
            return {}
        
        # Group trades by signal type
        signal_performance = {}
        
        for trade in trades:
            symbol = trade.get('symbol', '')
            pnl = trade.get('pnl', 0)
            pnl_pct = trade.get('pnl_pct', 0)
            
            # Get signals for this trade
            trade_signals = signals.get(symbol, [])
            
            if not trade_signals:
                trade_signals = ['unknown']
            
            # Attribute performance to each signal
            for signal_type in trade_signals:
                if signal_type not in signal_performance:
                    signal_performance[signal_type] = {
                        'trades': [],
                        'total_pnl': 0,
                        'total_pnl_pct': 0,
                        'winning_trades': 0,
                        'losing_trades': 0
                    }
                
                signal_performance[signal_type]['trades'].append(trade)
                signal_performance[signal_type]['total_pnl'] += pnl / len(trade_signals)  # Split attribution
                signal_performance[signal_type]['total_pnl_pct'] += pnl_pct / len(trade_signals)
                
                if pnl > 0:
                    signal_performance[signal_type]['winning_trades'] += 1 / len(trade_signals)
                else:
                    signal_performance[signal_type]['losing_trades'] += 1 / len(trade_signals)
        
        # Calculate metrics for each signal
        attribution = {}
        for signal_type, perf in signal_performance.items():
            total_trades = len(perf['trades'])
            win_rate = (perf['winning_trades'] / total_trades * 100) if total_trades > 0 else 0
            
            attribution[signal_type] = {
                'total_trades': total_trades,
                'total_pnl': round(perf['total_pnl'], 2),
                'avg_pnl_pct': round(perf['total_pnl_pct'] / total_trades, 2) if total_trades > 0 else 0,
                'win_rate': round(win_rate, 2),
                'winning_trades': round(perf['winning_trades'], 1),
                'losing_trades': round(perf['losing_trades'], 1)
            }
        
        return {
            'attribution_by_signal': attribution,
            'total_trades': len(trades),
            'best_signal': max(attribution.items(), key=lambda x: x[1].get('total_pnl', 0))[0] if attribution else None,
            'worst_signal': min(attribution.items(), key=lambda x: x[1].get('total_pnl', 0))[0] if attribution else None
        }
    
    def calculate_strategy_performance(self, trades: List[Dict]) -> Dict[str, Any]:
        """
        Calculate comprehensive strategy performance metrics
        
        Args:
            trades: List of trade dictionaries
            
        Returns:
            Dictionary with performance metrics
        """
        if not trades:
            return {}
        
        # Basic metrics
        total_trades = len(trades)
        winning_trades = [t for t in trades if t.get('pnl', 0) > 0]
        losing_trades = [t for t in trades if t.get('pnl', 0) <= 0]
        
        win_rate = len(winning_trades) / total_trades * 100 if total_trades > 0 else 0
        
        # P&L metrics
        total_pnl = sum(t.get('pnl', 0) for t in trades)
        avg_win = np.mean([t.get('pnl', 0) for t in winning_trades]) if winning_trades else 0
        avg_loss = np.mean([abs(t.get('pnl', 0)) for t in losing_trades]) if losing_trades else 0
        
        # P&L percentage
        total_pnl_pct = sum(t.get('pnl_pct', 0) for t in trades)
        avg_win_pct = np.mean([t.get('pnl_pct', 0) for t in winning_trades]) if winning_trades else 0
        avg_loss_pct = np.mean([abs(t.get('pnl_pct', 0)) for t in losing_trades]) if losing_trades else 0
        
        # Risk metrics
        pnl_values = [t.get('pnl_pct', 0) for t in trades]
        if pnl_values:
            sharpe_ratio = np.mean(pnl_values) / np.std(pnl_values) * np.sqrt(252) if np.std(pnl_values) > 0 else 0
        else:
            sharpe_ratio = 0
        
        # Profit factor
        gross_profit = sum(t.get('pnl', 0) for t in winning_trades) if winning_trades else 0
        gross_loss = abs(sum(t.get('pnl', 0) for t in losing_trades)) if losing_trades else 0
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else 0
        
        # Average holding period
        holding_periods = []
        for trade in trades:
            entry_date = trade.get('entry_date')
            exit_date = trade.get('exit_date')
            if entry_date and exit_date:
                if isinstance(entry_date, str):
                    entry_date = datetime.fromisoformat(entry_date.replace('Z', '+00:00'))
                if isinstance(exit_date, str):
                    exit_date = datetime.fromisoformat(exit_date.replace('Z', '+00:00'))
                holding_periods.append((exit_date - entry_date).days)
        
        avg_holding_period = np.mean(holding_periods) if holding_periods else 0
        
        return {
            'total_trades': total_trades,
            'winning_trades': len(winning_trades),
            'losing_trades': len(losing_trades),
            'win_rate': round(win_rate, 2),
            'total_pnl': round(total_pnl, 2),
            'total_pnl_pct': round(total_pnl_pct, 2),
            'avg_win': round(avg_win, 2),
            'avg_loss': round(avg_loss, 2),
            'avg_win_pct': round(avg_win_pct, 2),
            'avg_loss_pct': round(avg_loss_pct, 2),
            'sharpe_ratio': round(sharpe_ratio, 3),
            'profit_factor': round(profit_factor, 2),
            'avg_holding_period': round(avg_holding_period, 1),
            'best_trade': max(trades, key=lambda x: x.get('pnl', 0)) if trades else None,
            'worst_trade': min(trades, key=lambda x: x.get('pnl', 0)) if trades else None
        }
    
    def calculate_consistency_metrics(self, trades: List[Dict]) -> Dict[str, Any]:
        """
        Calculate strategy consistency metrics
        
        Returns:
            Dictionary with consistency metrics
        """
        if not trades or len(trades) < 10:
            return {}
        
        # Monthly returns
        monthly_returns = {}
        for trade in trades:
            exit_date = trade.get('exit_date')
            if not exit_date:
                continue
            
            if isinstance(exit_date, str):
                exit_date = datetime.fromisoformat(exit_date.replace('Z', '+00:00'))
            
            month_key = exit_date.strftime('%Y-%m')
            if month_key not in monthly_returns:
                monthly_returns[month_key] = 0
            
            monthly_returns[month_key] += trade.get('pnl_pct', 0)
        
        if not monthly_returns:
            return {}
        
        monthly_values = list(monthly_returns.values())
        
        # Consistency metrics
        positive_months = sum(1 for v in monthly_values if v > 0)
        negative_months = sum(1 for v in monthly_values if v < 0)
        consistency_ratio = positive_months / len(monthly_values) * 100 if monthly_values else 0
        
        # Coefficient of variation (lower = more consistent)
        if np.mean(monthly_values) != 0:
            cv = np.std(monthly_values) / abs(np.mean(monthly_values))
        else:
            cv = 0
        
        return {
            'total_months': len(monthly_returns),
            'positive_months': positive_months,
            'negative_months': negative_months,
            'consistency_ratio': round(consistency_ratio, 2),
            'coefficient_of_variation': round(cv, 3),
            'avg_monthly_return': round(np.mean(monthly_values), 2),
            'std_monthly_return': round(np.std(monthly_values), 2),
            'is_consistent': consistency_ratio > 60 and cv < 1.0
        }
    
    def generate_performance_report(self, trades: List[Dict], 
                                   signals: Optional[Dict[str, List[str]]] = None) -> Dict[str, Any]:
        """
        Generate comprehensive performance report
        
        Returns:
            Dictionary with complete performance report
        """
        performance = self.calculate_strategy_performance(trades)
        consistency = self.calculate_consistency_metrics(trades)
        
        attribution = {}
        if signals:
            attribution = self.calculate_performance_attribution(trades, signals)
        
        return {
            'performance': performance,
            'consistency': consistency,
            'attribution': attribution,
            'summary': self._generate_performance_summary(performance, consistency)
        }
    
    def _generate_performance_summary(self, performance: Dict, consistency: Dict) -> str:
        """Generate human-readable performance summary"""
        if not performance:
            return "No performance data available"
        
        win_rate = performance.get('win_rate', 0)
        total_pnl_pct = performance.get('total_pnl_pct', 0)
        sharpe = performance.get('sharpe_ratio', 0)
        
        summary = f"Strategy Performance: {total_pnl_pct:+.2f}% total return, "
        summary += f"{win_rate:.1f}% win rate, "
        summary += f"Sharpe Ratio: {sharpe:.2f}"
        
        if consistency.get('is_consistent', False):
            summary += ". Strategy shows consistent performance."
        else:
            summary += ". Strategy performance is inconsistent."
        
        return summary

