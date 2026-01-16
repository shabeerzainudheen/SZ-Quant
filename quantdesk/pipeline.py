"""
Config-Driven Pipeline Runner for Deterministic Execution

Provides reproducible pipeline execution with:
- Config-driven parameters
- Snapshot-based data provenance
- Run manifest tracking
- Deterministic outputs
"""
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

from quantdesk.data import DataLoader, Database, StockLookup, IndexData
from quantdesk.core import (
    ScoringEngine, PositionSizer, TechnicalSignals, 
    OptionsSignals, SentimentSignals
)
from quantdesk.snapshots import SnapshotManager
from quantdesk.run_manifest import RunManifest
from quantdesk.utils import load_config, get_market_status

logger = logging.getLogger(__name__)


class ConfigDrivenPipeline:
    """
    Config-driven pipeline for deterministic signal generation.
    
    Features:
    - All parameters from config file
    - Snapshot-based data provenance
    - Run manifest tracking
    - Reproducible outputs
    """
    
    def __init__(self, config: Dict[str, Any], snapshot_manager: Optional[SnapshotManager] = None, runs_dir: Optional[str] = None):
        self.config = config
        self.snapshot_manager = snapshot_manager or SnapshotManager()
        self.run_manifest = RunManifest(runs_dir=runs_dir) if runs_dir else RunManifest()
        
        # Initialize components with config
        self.data_loader = None  # Will be initialized with snapshot support
        self.scoring = ScoringEngine(config, self.data_loader)
        self.position_sizer = PositionSizer(config)
        self.tech_signals = TechnicalSignals(config)
        self.options_signals = OptionsSignals(config)
        self.sentiment_signals = None  # Will be initialized with data_loader later
    
    def run(
        self,
        snapshot_id: Optional[str] = None,
        create_snapshot: bool = True,
        run_id: Optional[str] = None,
        description: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Run the pipeline with config-driven execution.
        
        Args:
            snapshot_id: Snapshot ID to use (creates new if None and create_snapshot=True)
            create_snapshot: Whether to create a new snapshot
            run_id: Run ID (generated if None)
            description: Optional run description
        
        Returns:
            Dictionary with run_id, snapshot_id, and outputs
        """
        # Create or use snapshot
        if snapshot_id is None and create_snapshot:
            snapshot_id = self.snapshot_manager.create_snapshot()
            logger.info(f"Created new snapshot: {snapshot_id}")
        elif snapshot_id is None:
            snapshot_id = None  # No snapshot mode
        
        # Create run manifest
        run_id = self.run_manifest.create_run(
            config=self.config,
            snapshot_id=snapshot_id,
            run_id=run_id,
            description=description
        )
        
        logger.info(f"Starting run: {run_id} (snapshot: {snapshot_id})")
        self.run_manifest.update_status('running', run_id)
        
        # Initialize data loader with snapshot support
        self.data_loader = DataLoader(
            self.config,
            snapshot_manager=self.snapshot_manager if snapshot_id else None,
            snapshot_id=snapshot_id
        )

        # Initialize sentiment now that data_loader exists
        self.sentiment_signals = SentimentSignals(self.config, self.data_loader)
        
        # Ensure stock database is fresh before analysis (unless using snapshot)
        if snapshot_id is None:
            db = Database()
            stock_lookup = StockLookup(config=self.config, db=db)
            stock_db_config = self.config.get('stock_database', {})
            max_age_minutes = stock_db_config.get('freshness_minutes_for_analysis', 5)
            include_bse = stock_db_config.get('include_bse_on_auto_update', False)
            
            if not stock_lookup.is_database_fresh(max_age_minutes):
                logger.info(f"Stock database is older than {max_age_minutes} minutes. Updating...")
                update_success = stock_lookup.ensure_database_fresh(
                    max_age_minutes=max_age_minutes,
                    include_bse=include_bse,
                    wait_for_completion=True
                )
                if update_success:
                    logger.info("Stock database updated successfully!")
                else:
                    logger.warning("Stock database update failed. Continuing with existing data...")
        
        # Initialize scoring engine with data_loader (now that it's available)
        self.scoring = ScoringEngine(self.config, self.data_loader)
        
        # Get watchlist from config (supports group names like "NIFTY 50" and "India")
        watchlist = self.config.get('screener', {}).get('watchlist', [])
        if not watchlist:
            logger.warning("No watchlist in config")
            self.run_manifest.update_status('failed', run_id)
            return {
                'run_id': run_id,
                'snapshot_id': snapshot_id,
                'status': 'failed',
                'error': 'No watchlist in config'
            }

        # Expand group/watchlist aliases into concrete symbols
        expanded_watchlist: List[str] = []
        index_data = IndexData()
        for item in watchlist:
            if not isinstance(item, str):
                continue
            token = item.strip()
            if not token:
                continue

            # Common alias used in config.json: "India" => scan Nifty 50 constituents
            if token.lower() == 'india':
                token = 'NIFTY 50'

            # Only expand human-readable group names; keep real symbols like "RELIANCE.NS" or "^NSEI"
            if '.' not in token and not token.startswith('^'):
                try:
                    stocks = index_data.get_stocks_from_index(token)
                except Exception:
                    stocks = []
                if stocks:
                    expanded_watchlist.extend(stocks)
                    continue

            expanded_watchlist.append(token)

        # De-duplicate while preserving order
        seen = set()
        watchlist = []
        for sym in expanded_watchlist:
            if sym not in seen:
                seen.add(sym)
                watchlist.append(sym)
        
        # Check market hours if enabled
        if self.config.get('market', {}).get('check_market_hours', True):
            market_open, status_msg = get_market_status()
            if not market_open:
                if self.config.get('market', {}).get('warn_if_closed', True):
                    logger.warning(f"Market is closed: {status_msg}")
        
        # Process each symbol
        trade_ideas = []
        signals = []

        # Option-chain circuit breaker: NSE often returns empty/blocked responses.
        # If option chain fails repeatedly, disable options for the remainder of the run
        # to keep the pipeline responsive (technical-only still works).
        options_failures = 0
        options_circuit_open = False
        # Default to 1: if option chain fails once, stop trying for this run.
        options_failure_threshold = int(self.config.get('data', {}).get('options_failure_threshold', 1) or 0)
        
        for symbol in watchlist:
            try:
                self.run_manifest.add_input(symbol, run_id)
                
                # Load data (from snapshot or fetch)
                df = self.data_loader.get_ohlcv(
                    symbol, 
                    period=self.config.get('data', {}).get('ohlcv_period', '1y')
                )
                current_price = self.data_loader.get_current_price(symbol)
                option_data = None
                if not options_circuit_open:
                    option_data = self.data_loader.get_option_chain(symbol, max_retries=1)
                    if not option_data:
                        options_failures += 1
                        if options_failure_threshold and options_failures >= options_failure_threshold:
                            options_circuit_open = True
                            logger.warning(
                                "Option chain fetch failed repeatedly; disabling option-chain fetch for the remainder of this run."
                            )
                
                if df.empty or len(df) < 50:
                    logger.debug(f"Skipping {symbol}: insufficient data")
                    continue
                
                if current_price == 0:
                    logger.debug(f"Skipping {symbol}: invalid price")
                    continue
                
                # Generate signals
                tech_sigs = self.tech_signals.analyze(df)
                options_sigs = self.options_signals.analyze(option_data, current_price) if option_data else {}
                
                # Get sentiment analysis ONCE (was being called twice before)
                sentiment_result = self.sentiment_signals.analyze(symbol)
                sentiment_score = sentiment_result.get('sentiment_score', 50.0)
                # Convert 0-100 to -100 to +100 scale (50 = neutral)
                sentiment_score = (sentiment_score - 50) * 2
                
                # Compute scores
                tech_score, tech_reasons = self.scoring.compute_technical_score(tech_sigs)
                options_score, options_reasons = self.scoring.compute_options_score(options_sigs)
                
                # Get enhanced analysis (fundamental, sector, RS, regime, multi-timeframe)
                enhanced = self.scoring.get_enhanced_analysis(symbol)
                
                # Compute composite score with enhanced factors
                composite_score = self.scoring.compute_composite_score(
                    tech_score, options_score, sentiment_score,
                    fundamental_score=enhanced.get('fundamental_score'),
                    sector_score=enhanced.get('sector_score'),
                    rs_score=enhanced.get('rs_score'),
                    tech_score_for_gating=tech_score
                )
                
                # Generate trade idea
                idea = self.scoring.get_trade_idea(
                    symbol, tech_score, options_score, composite_score,
                    tech_reasons, options_reasons, current_price, df,
                    fundamental_data=enhanced.get('fundamental_data'),
                    sector_data=enhanced.get('sector_data'),
                    rs_data=enhanced.get('rs_data'),
                    option_data=option_data,
                    regime_data=enhanced.get('regime_data'),
                    multitimeframe_data=enhanced.get('multitimeframe_data')
                )
                
                # Position sizing
                position_info = self.position_sizer.size_position(
                    composite_score, 
                    self.config.get('backtest', {}).get('initial_capital', 100000),
                    df=df, 
                    entry_price=current_price, 
                    stop_loss=idea.get('stop_loss', current_price * 0.98)
                )
                idea.update(position_info)
                idea = self.scoring.apply_post_sizing_gates(idea)
                
                trade_ideas.append(idea)
                
                # Store signal
                signal = {
                    'symbol': symbol,
                    'timestamp': datetime.now().isoformat(),
                    'tech_score': tech_score,
                    'options_score': options_score,
                    'composite_score': composite_score,
                    'action': idea.get('action'),
                    'tech_reasons': tech_reasons,
                    'options_reasons': options_reasons
                }
                signals.append(signal)
                
            except Exception as e:
                logger.error(f"Error processing {symbol}: {e}", exc_info=True)
                continue
        
        # Save outputs
        self.run_manifest.save_output('trade_ideas', trade_ideas, run_id)
        self.run_manifest.save_output('signals', signals, run_id)
        
        # Add metrics
        metrics = {
            'total_symbols': len(watchlist),
            'processed_symbols': len(trade_ideas),
            'long_signals': sum(1 for idea in trade_ideas if idea.get('action') == 'LONG'),
            'short_signals': sum(1 for idea in trade_ideas if idea.get('action') == 'SHORT'),
            'neutral_signals': sum(1 for idea in trade_ideas if idea.get('action') == 'NEUTRAL'),
            'avg_composite_score': sum(idea.get('composite_score', 0) for idea in trade_ideas) / len(trade_ideas) if trade_ideas else 0
        }
        self.run_manifest.add_metrics(metrics, run_id)
        
        # Update status
        self.run_manifest.update_status('completed', run_id)
        
        logger.info(f"Completed run: {run_id} ({len(trade_ideas)} trade ideas)")
        
        return {
            'run_id': run_id,
            'snapshot_id': snapshot_id,
            'status': 'completed',
            'trade_ideas': trade_ideas,
            'signals': signals,
            'metrics': metrics
        }
    
    def reproduce_run(self, run_id: str) -> Dict[str, Any]:
        """
        Reproduce a previous run using its config and snapshot.
        
        Args:
            run_id: Run ID to reproduce
        
        Returns:
            Dictionary with new run_id, snapshot_id, and outputs
        """
        # Get original run manifest
        manifest = self.run_manifest.get_manifest(run_id)
        original_config = self.run_manifest.get_config(run_id)
        snapshot_id = manifest.get('snapshot_id')
        
        if not snapshot_id:
            raise ValueError(f"Run {run_id} has no snapshot_id - cannot reproduce")
        
        # Verify snapshot exists
        try:
            self.snapshot_manager.get_metadata(snapshot_id)
        except ValueError:
            raise ValueError(f"Snapshot {snapshot_id} not found - cannot reproduce")
        
        # Use original config
        self.config = original_config
        
        # Reinitialize components with original config
        self.scoring = ScoringEngine(original_config, self.data_loader)
        self.position_sizer = PositionSizer(original_config)
        self.tech_signals = TechnicalSignals(original_config)
        self.options_signals = OptionsSignals(original_config)
        self.sentiment_signals = SentimentSignals(original_config, self.data_loader)
        
        # Run with same snapshot
        logger.info(f"Reproducing run {run_id} with snapshot {snapshot_id}")
        return self.run(
            snapshot_id=snapshot_id,
            create_snapshot=False,
            description=f"Reproduction of run {run_id}"
        )


def run_pipeline_from_config(
    config_path: str,
    snapshot_id: Optional[str] = None,
    create_snapshot: bool = True,
    run_id: Optional[str] = None,
    description: Optional[str] = None
) -> Dict[str, Any]:
    """
    Run pipeline from config file.
    
    Args:
        config_path: Path to config JSON file
        snapshot_id: Snapshot ID to use (creates new if None and create_snapshot=True)
        create_snapshot: Whether to create a new snapshot
        run_id: Run ID (generated if None)
        description: Optional run description
    
    Returns:
        Dictionary with run_id, snapshot_id, and outputs
    """
    # Load config
    config = load_config(config_path)
    if not config:
        raise ValueError(f"Could not load config from {config_path}")
    
    # Create pipeline
    pipeline = ConfigDrivenPipeline(config)
    
    # Run pipeline
    return pipeline.run(
        snapshot_id=snapshot_id,
        create_snapshot=create_snapshot,
        run_id=run_id,
        description=description
    )


def reproduce_run_from_id(run_id: str, config_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Reproduce a run from its run ID.
    
    Args:
        run_id: Run ID to reproduce
        config_path: Optional config path (uses run's config if None)
    
    Returns:
        Dictionary with new run_id, snapshot_id, and outputs
    """
    run_manifest = RunManifest()
    
    if config_path:
        config = load_config(config_path)
    else:
        config = run_manifest.get_config(run_id)
    
    pipeline = ConfigDrivenPipeline(config)
    return pipeline.reproduce_run(run_id)

