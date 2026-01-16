"""QuantDesk - Trading Analytics System for Indian Markets"""
__version__ = "1.0.0"

# Core modules
from quantdesk.core import (
    ScoringEngine,
    PositionSizer,
    SignalExplainer
)

# Data modules (includes Database and StockLookup)
from quantdesk.data import (
    DataLoader,
    SymbolValidator,
    SymbolManager,
    Database,
    StockLookup
)

# Signal modules (now in core.py)
from quantdesk.core import (
    TechnicalSignals,
    OptionsSignals,
    SentimentSignals
)

# Backtest modules (now in core.py)
from quantdesk.core import (
    Backtester,
    OptionStrategyGenerator
)

# Portfolio module
from quantdesk.portfolio import PortfolioManager

# Intraday signals module
from quantdesk.intraday_signals import (
    IntradaySignalGenerator,
    GlobalMarketData,
    PreMarketData,
    VolatilityData,
    MarketBreadth
)

# Index data module (now in data.py)
from quantdesk.data import IndexData

# Multi-source data module (now in data.py)
from quantdesk.data import MultiSourceDataFetcher

# Utilities (includes market hours)
from quantdesk.utils import (
    AlertManager,
    load_config,
    save_config,
    format_currency,
    format_percentage,
    setup_logging,
    NSEMarketHours,
    get_market_status,
    is_market_open
)

# Exceptions (now in utils.py)
from quantdesk.utils import (
    QuantDeskError,
    DataFetchError,
    ValidationError,
    DatabaseError,
    ConfigurationError,
    SymbolNotFoundError
)

# Validation (now in utils.py)
from quantdesk.utils import (
    validate_symbol,
    validate_quantity,
    validate_price,
    validate_strike_price,
    validate_date_string,
    validate_option_type,
    validate_portfolio_position,
    validate_options_position,
    validate_input
)

# Advanced Analytics (hedge fund-level)
from quantdesk.analytics import (
    RiskMetrics,
    OptionsGreeks,
    PerformanceMetrics,
    PortfolioOptimizer,
    StressTester,
    FactorAnalyzer,
    PerformanceAttribution
)

# Snapshot and Pipeline modules
from quantdesk.snapshots import SnapshotManager
from quantdesk.run_manifest import RunManifest
from quantdesk.pipeline import (
    ConfigDrivenPipeline,
    run_pipeline_from_config,
    reproduce_run_from_id
)

# Data Sanitizer module
from quantdesk.data_sanitizer import DataSanitizer, sanitize_ohlcv

# Fundamental Analysis module
from quantdesk.fundamental import FundamentalAnalysis

# Sector Analysis module
from quantdesk.sector_analysis import SectorAnalysis

# Relative Strength module
from quantdesk.relative_strength import RelativeStrength

# Institutional Activity module
from quantdesk.institutional import InstitutionalActivity

# Event-Driven Strategy module
from quantdesk.events import EventDrivenStrategy

# Multi-Timeframe Analysis module
from quantdesk.multitimeframe import MultiTimeframeAnalysis

# Options Flow Analysis module
from quantdesk.options_flow import OptionsFlowAnalysis

# Market Regime Detection module
from quantdesk.regime_detection import MarketRegimeDetection

# Diversification Analysis module
from quantdesk.diversification import DiversificationAnalysis

# Enhanced Sentiment Analysis module
from quantdesk.sentiment_enhanced import EnhancedSentimentAnalysis

# Indian Market Features module
from quantdesk.indian_market import IndianMarketFeatures

# Enhanced Position Sizing module
from quantdesk.position_sizing_enhanced import EnhancedPositionSizing

# Enhanced Backtesting module
from quantdesk.backtest_enhanced import EnhancedBacktesting

# Idea Report Generator module
from quantdesk.idea_reports import IdeaReportGenerator

__all__ = [
    # Core
    'ScoringEngine',
    'PositionSizer',
    'SignalExplainer',
    # Data
    'DataLoader',
    'Database',
    'StockLookup',
    'SymbolValidator',
    'SymbolManager',
    # Signals
    'TechnicalSignals',
    'OptionsSignals',
    'SentimentSignals',
    # Backtest
    'Backtester',
    'OptionStrategyGenerator',
    # Portfolio
    'PortfolioManager',
    # Intraday Signals
    'IntradaySignalGenerator',
    'GlobalMarketData',
    'PreMarketData',
    'VolatilityData',
    'MarketBreadth',
    # Index Data
    'IndexData',
    # Multi-Source Data
    'MultiSourceDataFetcher',
    # Market Hours
    'NSEMarketHours',
    'get_market_status',
    'is_market_open',
    # Utilities
    'AlertManager',
    'load_config',
    'save_config',
    'format_currency',
    'format_percentage',
    'setup_logging',
    # Exceptions
    'QuantDeskError',
    'DataFetchError',
    'ValidationError',
    'DatabaseError',
    'ConfigurationError',
    'SymbolNotFoundError',
    # Validation
    'validate_symbol',
    'validate_quantity',
    'validate_price',
    'validate_strike_price',
    'validate_date_string',
    'validate_option_type',
    'validate_portfolio_position',
    'validate_options_position',
    'validate_input',
    # Advanced Analytics
    'RiskMetrics',
    'OptionsGreeks',
    'PerformanceMetrics',
    'PortfolioOptimizer',
    'StressTester',
    'FactorAnalyzer',
    'PerformanceAttribution',
    # Snapshot and Pipeline
    'SnapshotManager',
    'RunManifest',
    'ConfigDrivenPipeline',
    'run_pipeline_from_config',
    'reproduce_run_from_id',
    # Data Sanitizer
    'DataSanitizer',
    'sanitize_ohlcv',
    # Fundamental Analysis
    'FundamentalAnalysis',
    # Sector Analysis
    'SectorAnalysis',
    # Relative Strength
    'RelativeStrength',
    # Institutional Activity
    'InstitutionalActivity',
    # Event-Driven Strategy
    'EventDrivenStrategy',
    # Multi-Timeframe Analysis
    'MultiTimeframeAnalysis',
    # Options Flow Analysis
    'OptionsFlowAnalysis',
    # Market Regime Detection
    'MarketRegimeDetection',
    # Diversification Analysis
    'DiversificationAnalysis',
    # Enhanced Sentiment Analysis
    'EnhancedSentimentAnalysis',
    # Indian Market Features
    'IndianMarketFeatures',
    # Enhanced Position Sizing
    'EnhancedPositionSizing',
    # Enhanced Backtesting
    'EnhancedBacktesting',
    # Idea Report Generator
    'IdeaReportGenerator',
]

