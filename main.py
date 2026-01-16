"""Main orchestrator for QuantDesk - can be run as scheduled job"""
import logging
from concurrent.futures import ThreadPoolExecutor, as_completed

from quantdesk import (
    AlertManager,
    DataLoader,
    Database,
    ScoringEngine,
    PositionSizer,
    StockLookup,
    TechnicalSignals,
    OptionsSignals,
    SentimentSignals,
    get_market_status,
    load_config,
    setup_logging
)
from quantdesk.pipeline import run_pipeline_from_config

# Setup logging
setup_logging()
logger = logging.getLogger(__name__)


def run_scan(config_path: str = "config.json", use_pipeline: bool = True):
    """
    Run a full market scan.
    
    Args:
        config_path: Path to config file
        use_pipeline: If True, use config-driven pipeline (recommended). 
                     If False, use legacy scan method.
    """
    config = load_config(config_path)
    if not config:
        print(f"❌ Error: Could not load config file: {config_path}")
        return []
    
    # Use new config-driven pipeline (recommended)
    if use_pipeline:
        try:
            print("Running config-driven pipeline...")
            result = run_pipeline_from_config(
                config_path=config_path,
                create_snapshot=True,
                description="Market scan"
            )
            
            print(f"\n✓ Scan completed!")
            print(f"  Run ID: {result['run_id']}")
            print(f"  Snapshot ID: {result['snapshot_id']}")
            print(f"  Trade Ideas: {len(result.get('trade_ideas', []))}")
            
            return result.get('trade_ideas', [])
        except Exception as e:
            logger.error(f"Pipeline error: {e}", exc_info=True)
            print(f"⚠️  Pipeline failed, falling back to legacy scan: {e}")
            # Fall through to legacy method
    
    # Legacy scan method (for backward compatibility)
    # Check market hours if enabled
    if config.get('market', {}).get('check_market_hours', True):
        market_open, status_msg = get_market_status()
        print(f"Market Status: {status_msg}")
        if not market_open:
            if config.get('market', {}).get('warn_if_closed', True):
                print(f"⚠️  WARNING: Market is closed. Data may be stale.")
                response = input("Continue anyway? (y/n): ")
                if response.lower() != 'y':
                    print("Scan cancelled.")
                    return
            else:
                print(f"ℹ️  Market is closed. Proceeding with scan...")
    
    # Initialize components
    data_loader = DataLoader(config)
    db = Database()
    stock_lookup = StockLookup(config=config, db=db)
    
    # Ensure stock database is fresh before analysis
    stock_db_config = config.get('stock_database', {})
    max_age_minutes = stock_db_config.get('freshness_minutes_for_analysis', 5)
    include_bse = stock_db_config.get('include_bse_on_auto_update', False)
    
    if not stock_lookup.is_database_fresh(max_age_minutes):
        print(f"⚠️  Stock database is older than {max_age_minutes} minutes. Updating...")
        update_success = stock_lookup.ensure_database_fresh(
            max_age_minutes=max_age_minutes,
            include_bse=include_bse,
            wait_for_completion=True
        )
        if update_success:
            print("✓ Stock database updated successfully!")
        else:
            print("⚠️  Warning: Stock database update failed. Continuing with existing data...")
    
    scoring = ScoringEngine(config, data_loader)
    position_sizer = PositionSizer(config)
    tech_signals = TechnicalSignals(config)
    options_signals = OptionsSignals(config)
    sentiment_signals = SentimentSignals(config)
    alerts = AlertManager(config)
    
    watchlist = config['screener']['watchlist']
    logger.info(f"Scanning {len(watchlist)} symbols...")
    print(f"Scanning {len(watchlist)} symbols...")
    
    def process_symbol(symbol):
        """Process a single symbol - optimized for parallel execution"""
        try:
            # Parallel data fetching
            def fetch_ohlcv():
                return data_loader.get_ohlcv(symbol, period="1y")
            
            def fetch_price():
                return data_loader.get_current_price(symbol)
            
            def fetch_options():
                return data_loader.get_option_chain(symbol)
            
            with ThreadPoolExecutor(max_workers=3) as executor:
                future_ohlcv = executor.submit(fetch_ohlcv)
                future_price = executor.submit(fetch_price)
                future_options = executor.submit(fetch_options)
                
                df = future_ohlcv.result(timeout=15)
                current_price = future_price.result(timeout=10)
                option_data = future_options.result(timeout=10)
            
            if df.empty or len(df) < 50:
                print(f"  ⚠️  No data for {symbol} (got {len(df)} rows)")
                return None
            
            if current_price == 0:
                print(f"  ⚠️  Could not get price for {symbol}")
                return None
            
            # Generate signals
            try:
                tech_sigs = tech_signals.analyze(df)
                options_sigs = options_signals.analyze(option_data, current_price)
            except Exception as e:
                print(f"  ❌ Error generating signals for {symbol}: {e}")
                return None
            
            # Get sentiment analysis ONCE (was being called twice before)
            try:
                sentiment_result = sentiment_signals.analyze(symbol)
                sentiment_score = sentiment_result.get('sentiment_score', 50.0)
                # Convert 0-100 to -100 to +100 scale (50 = neutral)
                sentiment_score = (sentiment_score - 50) * 2
            except Exception as e:
                print(f"  ⚠️  Error in sentiment analysis for {symbol}: {e}")
                sentiment_score = 0.0
            
            # Compute scores
            tech_score, tech_reasons = scoring.compute_technical_score(tech_sigs)
            options_score, options_reasons = scoring.compute_options_score(options_sigs)
            
            # Get enhanced analysis (fundamental, sector, RS, regime, multi-timeframe)
            enhanced = scoring.get_enhanced_analysis(symbol)
            
            # Compute composite score with enhanced factors
            composite_score = scoring.compute_composite_score(
                tech_score, options_score, sentiment_score,
                fundamental_score=enhanced.get('fundamental_score'),
                sector_score=enhanced.get('sector_score'),
                rs_score=enhanced.get('rs_score')
            )
            
            # Generate trade idea with ATR-based stops
            idea = scoring.get_trade_idea(
                symbol, tech_score, options_score, composite_score,
                tech_reasons, options_reasons, current_price, df,
                fundamental_data=enhanced.get('fundamental_data'),
                sector_data=enhanced.get('sector_data'),
                rs_data=enhanced.get('rs_data'),
                option_data=option_data,
                regime_data=enhanced.get('regime_data'),
                multitimeframe_data=enhanced.get('multitimeframe_data')
            )
            
            # Position sizing with ATR support
            position_info = position_sizer.size_position(
                composite_score, 100000,
                df=df, entry_price=current_price, stop_loss=idea['stop_loss']
            )
            idea.update(position_info)
            
            print(f"  ✓ {symbol}: Score {composite_score:.0f}, Action: {idea['action']}")
            return idea
            
        except Exception as e:
            print(f"  ❌ Error processing {symbol}: {e}")
            return None
    
    # Process symbols in parallel
    trade_ideas = []
    # Allow configurable max workers (default 5, can be overridden in config)
    max_workers_config = config.get('screener', {}).get('max_parallel_workers', 5)
    max_workers = min(max_workers_config, len(watchlist))
    
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_to_symbol = {executor.submit(process_symbol, symbol): symbol for symbol in watchlist}
        
        ideas_to_save = []
        for future in as_completed(future_to_symbol):
            symbol = future_to_symbol[future]
            try:
                idea = future.result(timeout=60)
                if idea:
                    trade_ideas.append(idea)
                    ideas_to_save.append(idea)
            except Exception as e:
                logger.error(f"Error getting result for {symbol}: {e}")
        
        # Batch save to database (much more efficient)
        if ideas_to_save:
            try:
                if hasattr(db, 'save_signals_batch'):
                    db.save_signals_batch(ideas_to_save)
                else:
                    # Fallback to individual saves
                    for idea in ideas_to_save:
                        try:
                            db.save_signal(idea)
                        except Exception as e:
                            logger.warning(f"Failed to save signal for {idea.get('symbol', 'unknown')}: {e}")
            except Exception as e:
                logger.error(f"Error in batch database save: {e}")
        
        # Send alerts (sequential to avoid rate limits)
        for idea in ideas_to_save:
            try:
                if alerts.send_alert(idea):
                    print(f"  ✅ Alert sent for {idea.get('symbol', 'unknown')}")
            except Exception as e:
                logger.warning(f"Failed to send alert for {idea.get('symbol', 'unknown')}: {e}")
    
    # Sort and display top ideas (by absolute score to rank both LONG and SHORT)
    trade_ideas.sort(key=lambda x: abs(x.get('composite_score', 0)), reverse=True)
    
    print("\n" + "="*60)
    print("TOP TRADE IDEAS")
    print("="*60)
    
    for idea in trade_ideas[:10]:
        if idea['action'] != "NEUTRAL":
            emoji = "📈" if idea['action'] == "LONG" else "📉"
            print(f"\n{emoji} {idea['symbol']} — {idea['action']} @ ₹{idea['current_price']:.2f}")
            print(f"   Score: {idea['composite_score']:.1f} | Confidence: {idea['confidence']:.0f}%")
            print(f"   Stop: ₹{idea['stop_loss']:.2f} | Target: ₹{idea['target']:.2f}")
            
            # Human-friendly explanation
            if idea.get('simple_explanation'):
                print(f"\n   💡 Why {idea['action']}?")
                print(f"   {idea['simple_explanation']}")
            
            # Key signals with explanations
            if idea.get('tech_explanations'):
                print(f"\n   📊 What the charts say:")
                for explanation in idea['tech_explanations'][:2]:
                    if explanation:
                        print(f"   • {explanation}")
            
            if idea.get('options_explanations'):
                print(f"\n   📈 What options traders are doing:")
                for explanation in idea['options_explanations'][:2]:
                    if explanation:
                        print(f"   • {explanation}")
    
    # Clean up old cache files after analysis
    try:
        cleanup_stats = data_loader.cleanup_after_analysis(keep_recent_hours=24)
        if cleanup_stats.get('deleted', 0) > 0:
            print(f"\n🧹 Cleaned up {cleanup_stats['deleted']} old cache files ({cleanup_stats.get('total_size_mb', 0)} MB)")
    except Exception as e:
        logger.warning(f"Cache cleanup failed: {e}")
        print(f"⚠️  Cache cleanup failed: {e}")
    
    return trade_ideas


if __name__ == "__main__":
    run_scan()

