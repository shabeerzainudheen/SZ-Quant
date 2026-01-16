"""Show current download progress"""
import sqlite3
import json
from pathlib import Path
from quantdesk.data import Database

def show_progress():
    """Display current download progress"""
    db = Database()
    
    # Database stats
    conn = sqlite3.connect(db.db_path)
    cursor = conn.cursor()
    
    cursor.execute('SELECT COUNT(*) FROM stocks')
    total = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM stocks WHERE market_cap IS NOT NULL OR current_price IS NOT NULL')
    with_data = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM stocks WHERE exchange = "NSE"')
    nse_total = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM stocks WHERE exchange = "BSE"')
    bse_total = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM stocks WHERE exchange = "NSE" AND (market_cap IS NOT NULL OR current_price IS NOT NULL)')
    nse_with_data = cursor.fetchone()[0]
    
    cursor.execute('SELECT COUNT(*) FROM stocks WHERE exchange = "BSE" AND (market_cap IS NOT NULL OR current_price IS NOT NULL)')
    bse_with_data = cursor.fetchone()[0]
    
    cursor.execute('SELECT MAX(last_updated) FROM stocks WHERE market_cap IS NOT NULL')
    last_update = cursor.fetchone()[0]
    
    conn.close()
    
    # Progress file stats
    progress_file = Path('download_progress.json')
    if progress_file.exists():
        try:
            with open(progress_file, 'r') as f:
                progress = json.load(f)
                completed = len(progress.get('completed', []))
                failed = len(progress.get('failed', []))
        except:
            completed = 0
            failed = 0
    else:
        completed = 0
        failed = 0
    
    # Display
    print("="*70)
    print("DOWNLOAD PROGRESS")
    print("="*70)
    print(f"\nDatabase Status:")
    print(f"  Total stocks: {total:,}")
    print(f"  With financial data: {with_data:,} ({with_data*100//total if total > 0 else 0}%)")
    print(f"\nExchange Breakdown:")
    print(f"  NSE: {nse_with_data:,} / {nse_total:,} with financial data")
    print(f"  BSE: {bse_with_data:,} / {bse_total:,} with financial data")
    print(f"\nProgress File:")
    print(f"  Completed: {completed:,}")
    print(f"  Failed: {failed:,}")
    print(f"\nLast Update: {last_update or 'None'}")
    print(f"\nRemaining: {total - with_data:,} stocks still need financial data")
    print("="*70)

if __name__ == "__main__":
    show_progress()

