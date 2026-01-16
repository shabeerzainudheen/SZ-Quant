"""
Scheduler for pre-market intraday signal generation
Runs every morning before market opens to generate trading signals
"""
import logging
import json
from datetime import datetime
from pathlib import Path

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from quantdesk import (
    IntradaySignalGenerator,
    load_config,
    setup_logging,
    Database,
    AlertManager
)

# Setup logging
setup_logging()
logger = logging.getLogger(__name__)


def generate_intraday_signals(config_path: str = "config.json"):
    """Generate intraday signals for watchlist"""
    config = load_config(config_path)
    if not config:
        logger.error(f"Could not load config file: {config_path}")
        return
    
    # Initialize components
    signal_generator = IntradaySignalGenerator(config)
    db = Database()
    alerts = AlertManager(config)
    
    # Get watchlist
    watchlist = config.get('screener', {}).get('watchlist', [])
    if not watchlist:
        logger.warning("No watchlist found in config")
        return
    
    logger.info(f"Generating intraday signals for {len(watchlist)} symbols...")
    
    # Get market overview
    try:
        overview = signal_generator.get_market_overview()
        logger.info(f"Market Overview: {overview['overall_sentiment']} - {overview['recommendation']}")
        logger.info(f"Global Sentiment Score: {overview.get('global_sentiment_score', 0):.1f}/100")
        
        # Save overview
        overview_file = Path("data") / "intraday_overview.json"
        overview_file.parent.mkdir(exist_ok=True)
        with open(overview_file, 'w') as f:
            json.dump(overview, f, indent=2, default=str)
    except Exception as e:
        logger.error(f"Error generating market overview: {e}")
    
    # Generate signals for each symbol
    signals = []
    for symbol in watchlist:
        try:
            logger.info(f"Processing {symbol}...")
            signal = signal_generator.generate_signal(symbol)
            signals.append(signal)
            
            # Save to database
            try:
                db.save_signal({
                    'symbol': signal['symbol'],
                    'action': signal['final_signal'],
                    'composite_score': signal.get('composite_score', 0),
                    'confidence': signal.get('confidence', 0),
                    'current_price': 0,  # Will be updated during market hours
                    'stop_loss': 0,
                    'target': 0,
                    'timestamp': signal.get('timestamp', datetime.now().isoformat()),
                    'signal_type': 'INTRADAY',
                    'metadata': json.dumps(signal.get('data_sources', {}))
                })
            except Exception as e:
                logger.warning(f"Failed to save signal to database: {e}")
            
            # Send alert if enabled
            if signal['final_signal'] != 'NEUTRAL' and signal.get('confidence', 0) >= 60:
                try:
                    alert_sent = alerts.send_alert({
                        'symbol': signal['symbol'],
                        'action': signal['final_signal'],
                        'composite_score': signal.get('composite_score', 0),
                        'confidence': signal.get('confidence', 0),
                        'current_price': 0
                    })
                    if alert_sent:
                        logger.info(f"Alert sent for {symbol}")
                except Exception as e:
                    logger.warning(f"Failed to send alert: {e}")
            
            logger.info(f"  {symbol}: {signal['final_signal']} (Confidence: {signal.get('confidence', 0):.0f}%)")
            
        except Exception as e:
            logger.error(f"Error processing {symbol}: {e}")
    
    # Save signals to file
    signals_file = Path("data") / f"intraday_signals_{datetime.now().strftime('%Y%m%d')}.json"
    signals_file.parent.mkdir(exist_ok=True)
    with open(signals_file, 'w') as f:
        json.dump(signals, f, indent=2, default=str)
    
    logger.info(f"Generated {len(signals)} signals. Saved to {signals_file}")
    
    # Print summary
    long_signals = [s for s in signals if s['final_signal'] == 'LONG']
    short_signals = [s for s in signals if s['final_signal'] == 'SHORT']
    neutral_signals = [s for s in signals if s['final_signal'] == 'NEUTRAL']
    
    print("\n" + "="*60)
    print("INTRADAY SIGNAL SUMMARY")
    print("="*60)
    print(f"Total Signals: {len(signals)}")
    print(f"LONG: {len(long_signals)}")
    print(f"SHORT: {len(short_signals)}")
    print(f"NEUTRAL: {len(neutral_signals)}")
    print("\nTop LONG Signals:")
    for signal in sorted(long_signals, key=lambda x: x.get('confidence', 0), reverse=True)[:5]:
        print(f"  {signal['symbol']}: Confidence {signal.get('confidence', 0):.0f}%")
    print("\nTop SHORT Signals:")
    for signal in sorted(short_signals, key=lambda x: x.get('confidence', 0), reverse=True)[:5]:
        print(f"  {signal['symbol']}: Confidence {signal.get('confidence', 0):.0f}%")


def setup_intraday_scheduler():
    """Setup scheduler for pre-market signal generation"""
    config = load_config('config.json')
    if not config:
        logger.error("Could not load config file: config.json")
        return
    
    scheduler = BlockingScheduler()
    
    # Schedule pre-market signal generation
    # Run at 8:30 AM IST (before market opens at 9:15 AM)
    intraday_config = config.get('intraday_signals', {})
    hour = intraday_config.get('schedule_hour', 8)
    minute = intraday_config.get('schedule_minute', 30)
    
    scheduler.add_job(
        generate_intraday_signals,
        trigger=CronTrigger(hour=hour, minute=minute, day_of_week='mon-fri'),
        id='intraday_signals',
        name='Pre-Market Intraday Signals',
        replace_existing=True
    )
    
    logger.info(f"Scheduler started. Intraday signals will run at {hour:02d}:{minute:02d} IST on weekdays.")
    logger.info("Press Ctrl+C to exit.")
    
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scheduler stopped.")


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1 and sys.argv[1] == '--now':
        # Run immediately for testing
        generate_intraday_signals()
    else:
        # Run scheduler
        setup_intraday_scheduler()

