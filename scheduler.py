"""Scheduler for automated scans"""
import logging

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from main import run_scan
from quantdesk import load_config

logger = logging.getLogger(__name__)


def setup_scheduler():
    """Setup scheduled scans"""
    config = load_config('config.json')
    if not config:
        print("❌ Error: Could not load config file: config.json")
        return
    
    scheduler = BlockingScheduler()
    
    # Schedule scans (example: every hour during market hours)
    # Adjust cron expression as needed
    scheduler.add_job(
        run_scan,
        trigger=CronTrigger(hour='9-15', minute='0'),  # 9 AM to 3 PM every hour
        id='market_scan',
        name='Market Scan',
        replace_existing=True
    )
    
    print("Scheduler started. Scans will run every hour during market hours.")
    print("Press Ctrl+C to exit.")
    
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        print("\nScheduler stopped.")


if __name__ == "__main__":
    setup_scheduler()

