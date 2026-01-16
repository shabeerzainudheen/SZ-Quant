"""
Data Loading, Database, Stock Lookup, Index Data, and Multi-Source Data Fetching
Consolidated module for all data-related operations
"""
import json
import logging
import sqlite3
import time
import re
import zipfile
from io import BytesIO
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from email.utils import parsedate_to_datetime
from urllib.parse import quote
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError, as_completed
import threading

import pandas as pd
import requests
import yfinance as yf

_PLAYWRIGHT_AVAILABLE = False

# Import exceptions from utils (circular import handled)
try:
    from quantdesk.utils import DatabaseError, DataFetchError
except ImportError:
    # Fallback if utils not available
    class DatabaseError(Exception):
        pass
    class DataFetchError(Exception):
        pass

logger = logging.getLogger(__name__)



# ============================================================================
# SYMBOL VALIDATION & MANAGEMENT
# ============================================================================

class SymbolManager:
    """
    Centralized symbol management singleton for consistent symbol handling across all modules.
    Provides a single point of access for symbol validation, normalization, and conversion.
    """
    _instance = None
    _lock = threading.Lock()
    
    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super(SymbolManager, cls).__new__(cls)
                    cls._instance._initialized = False
        return cls._instance
    
    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._cache = {}  # Cache for normalized symbols
    
    def normalize(self, symbol: str) -> Optional[str]:
        """Normalize symbol to standard format (cached)"""
        if not symbol:
            return None
        if symbol in self._cache:
            return self._cache[symbol]
        normalized = SymbolValidator.normalize_symbol(symbol)
        if normalized:
            self._cache[symbol] = normalized
        return normalized
    
    def validate(self, symbol: str) -> Tuple[bool, Optional[str], str]:
        """Validate symbol and return (is_valid, normalized_symbol, error_message)"""
        return SymbolValidator.validate_symbol(symbol)
    
    def is_index(self, symbol: str) -> bool:
        """Check if symbol is an index"""
        return SymbolValidator.is_index_symbol(symbol)
    
    def get_nse_api_format(self, symbol: str) -> Optional[str]:
        """Get NSE API format symbol"""
        return SymbolValidator.get_nse_api_symbol(symbol)
    
    def get_yfinance_format(self, symbol: str) -> Optional[str]:
        """Get yfinance format symbol"""
        return SymbolValidator.get_yfinance_symbol(symbol)
    
    def get_display_name(self, symbol: str) -> str:
        """Get display-friendly name for symbol"""
        return SymbolValidator.get_display_name(symbol)
    
    def sanitize_filename(self, symbol: str) -> str:
        """Sanitize symbol for use in filenames"""
        return SymbolValidator.sanitize_for_filename(symbol)
    
    def clear_cache(self):
        """Clear the symbol cache"""
        self._cache.clear()


class SymbolValidator:
    """Validate and normalize stock/index symbols"""
    
    # Known index symbols and their mappings
    INDEX_SYMBOLS = {
        # Bank Nifty variations
        'BANKNIFTY': '^NSEBANK',
        'BANK NIFTY': '^NSEBANK',
        'BANK-NIFTY': '^NSEBANK',
        'BANKNIFTY.NS': '^NSEBANK',
        '^NSEBANK': '^NSEBANK',
        'NSEBANK': '^NSEBANK',
        
        # Nifty 50 variations
        'NIFTY': '^NSEI',
        'NIFTY50': '^NSEI',
        'NIFTY 50': '^NSEI',
        'NIFTY-50': '^NSEI',
        'NIFTY.NS': '^NSEI',
        '^NSEI': '^NSEI',
        'NSEI': '^NSEI',

        # User-friendly alias (avoid invalid INDIA.NS lookups)
        'INDIA': '^NSEI',
        'INDIA.NS': '^NSEI',
        
        # Other indices
        '^NSE500': '^NSE500',
        '^CNXIT': '^CNXIT',
        '^CNXPHARMA': '^CNXPHARMA',
        '^CNXFMCG': '^CNXFMCG',
        '^CNXAUTO': '^CNXAUTO',
        '^CNXMETAL': '^CNXMETAL',
        '^CNXENERGY': '^CNXENERGY',
        '^CNXREALTY': '^CNXREALTY',
        '^CNXPSUBANK': '^CNXPSUBANK',
        '^CNXPVTBNK': '^CNXPVTBNK',
        '^NSE100': '^NSE100',
        '^BSESN': '^BSESN',
    }
    
    # NSE API format for indices (for option chain)
    INDEX_NSE_API_MAP = {
        '^NSEBANK': 'BANKNIFTY',
        '^NSEI': 'NIFTY',
        'BANKNIFTY': 'BANKNIFTY',
        'NIFTY': 'NIFTY',
    }
    
    @staticmethod
    def normalize_symbol(symbol: str) -> Optional[str]:
        """
        Normalize symbol to standard format
        Returns: Normalized symbol or None if invalid
        """
        if not symbol or not isinstance(symbol, str):
            return None
        
        # Strip whitespace
        symbol = symbol.strip()
        
        if not symbol:
            return None
        
        # Convert to uppercase
        symbol = symbol.upper()
        
        # Remove extra spaces
        symbol = re.sub(r'\s+', ' ', symbol)

        # Reject numeric-only tokens (often BSE scrip codes; not valid Yahoo tickers)
        if re.fullmatch(r'\d+', symbol):
            return None
        
        # Check if it's an index symbol
        if symbol in SymbolValidator.INDEX_SYMBOLS:
            return SymbolValidator.INDEX_SYMBOLS[symbol]
        
        # Check if it starts with ^ (index)
        if symbol.startswith('^'):
            return symbol
        
        # Handle .NS and .BO suffixes
        if symbol.endswith('.NS'):
            return symbol
        elif symbol.endswith('.BO'):
            return symbol
        
        # Check for invalid characters (for stock symbols)
        # Allow: letters, numbers, hyphen, ampersand, dot
        if not re.match(r'^[A-Z0-9\-&.]+$', symbol):
            return None
        
        # If it looks like a valid symbol (alphanumeric with some special chars)
        # Add .NS suffix if not present
        if len(symbol) <= 30 and re.match(r'^[A-Z0-9\-&]+$', symbol):
            return symbol + '.NS'
        
        return None
    
    @staticmethod
    def validate_symbol(symbol: str) -> Tuple[bool, Optional[str], str]:
        """
        Validate symbol and return (is_valid, normalized_symbol, error_message)
        """
        if not symbol:
            return False, None, "Symbol cannot be empty"
        
        normalized = SymbolValidator.normalize_symbol(symbol)
        
        if normalized is None:
            return False, None, f"Invalid symbol format: {symbol}"
        
        return True, normalized, ""
    
    @staticmethod
    def is_index_symbol(symbol: str) -> bool:
        """Check if symbol is an index"""
        normalized = SymbolValidator.normalize_symbol(symbol)
        if normalized:
            return normalized.startswith('^')
        return False
    
    @staticmethod
    def get_nse_api_symbol(symbol: str) -> Optional[str]:
        """
        Get NSE API format symbol (for option chain)
        For indices: returns BANKNIFTY, NIFTY, etc.
        For stocks: returns symbol without .NS
        """
        normalized = SymbolValidator.normalize_symbol(symbol)
        if not normalized:
            return None
        
        # Handle indices
        if normalized in SymbolValidator.INDEX_NSE_API_MAP:
            return SymbolValidator.INDEX_NSE_API_MAP[normalized]
        
        # Remove ^ prefix for indices not in map
        if normalized.startswith('^'):
            return normalized.replace('^', '')
        
        # For stocks, remove .NS or .BO
        return normalized.replace('.NS', '').replace('.BO', '')
    
    @staticmethod
    def get_yfinance_symbol(symbol: str) -> Optional[str]:
        """
        Get yfinance format symbol
        For indices: returns ^NSEBANK, ^NSEI, etc.
        For stocks: returns SYMBOL.NS
        """
        normalized = SymbolValidator.normalize_symbol(symbol)
        return normalized
    
    @staticmethod
    def sanitize_for_filename(symbol: str) -> str:
        """Sanitize symbol for use in filenames"""
        normalized = SymbolValidator.normalize_symbol(symbol)
        if not normalized:
            return "INVALID"
        
        # Replace invalid filename characters
        sanitized = normalized.replace('^', 'INDEX_')
        sanitized = sanitized.replace('.NS', '_NS')
        sanitized = sanitized.replace('.BO', '_BO')
        sanitized = re.sub(r'[<>:"/\\|?*]', '_', sanitized)
        
        return sanitized
    
    @staticmethod
    def get_display_name(symbol: str) -> str:
        """Get display-friendly name for symbol"""
        normalized = SymbolValidator.normalize_symbol(symbol)
        if not normalized:
            return symbol
        
        # Map common indices to friendly names
        display_map = {
            '^NSEBANK': 'Bank Nifty',
            '^NSEI': 'Nifty 50',
            '^NSE500': 'Nifty 500',
            '^BSESN': 'Sensex',
        }
        
        if normalized in display_map:
            return display_map[normalized]
        
        # For stocks, remove .NS
        return normalized.replace('.NS', '').replace('.BO', '').replace('^', '')



"""Data ingestion module for NSE/BSE market data"""
# Note: logging and logger are already imported/defined at the top of this file
# All classes in this file share the same logger instance


class DataLoader:
    """Handles data fetching from yfinance and NSE API with snapshot support"""
    
    def __init__(
        self,
        config: Dict[str, Any],
        snapshot_manager=None,
        snapshot_id: Optional[str] = None,
        sanitize_data: bool = True,
        warmup_nse_on_init: Optional[bool] = None,
        cleanup_on_init: Optional[bool] = None,
    ):
        self.config = config
        self.cache_dir = Path(config['data']['cache_dir'])
        self.cache_dir.mkdir(exist_ok=True)
        self.session = requests.Session()
        # Configure connection pooling for better performance
        # Increase pool size and block when full to avoid connection churn.
        pool_maxsize = int(config.get('data', {}).get('http_pool_maxsize', 50))
        adapter = requests.adapters.HTTPAdapter(
            pool_connections=10,  # Number of connection pools to cache
            pool_maxsize=pool_maxsize,  # Maximum number of connections to save in the pool
            max_retries=2,        # Retry failed requests
            pool_block=True       # Block if pool is full (prevents discard warnings)
        )
        self.session.mount('http://', adapter)
        self.session.mount('https://', adapter)
        self.session.headers.update({
            'User-Agent': config['data']['user_agent'],
            'Accept': 'application/json',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',  # Enable keep-alive for connection reuse
            'Cache-Control': 'no-cache',
            'Pragma': 'no-cache',
            'Referer': config['data']['nse_base_url'],
        })
        # NSE warmup can add significant startup latency on some networks.
        # Defer by default; we warm up lazily on the first NSE request.
        self._nse_ready = False
        self._nse_ready_lock = threading.Lock()
        if warmup_nse_on_init is None:
            warmup_nse_on_init = bool(config.get('data', {}).get('warmup_nse_on_startup', False))
        if warmup_nse_on_init:
            self._ensure_nse_session()
        
        # Snapshot support
        self.snapshot_manager = snapshot_manager
        self.snapshot_id = snapshot_id
        self.snapshot_mode = snapshot_id is not None and snapshot_manager is not None
        
        # Data sanitization
        self.sanitize_data = sanitize_data
        if self.sanitize_data:
            from quantdesk.data_sanitizer import DataSanitizer
            timezone = config.get('market', {}).get('timezone', 'Asia/Kolkata')
            self.sanitizer = DataSanitizer(timezone=timezone)
        else:
            self.sanitizer = None
        
        # Price cache for thread-safe caching
        self._price_cache = {}
        self._price_cache_lock = threading.Lock()
        self._last_price_source = {}
        self._yf_timeouts = 0
        self._yf_errors = 0
        # Short-lived fail cache to avoid hammering yfinance on bad symbols
        self._yf_fail_cache: Dict[str, float] = {}
        self._yf_fail_cache_lock = threading.Lock()
        # Bhavcopy storage
        self.bhavcopy_equities_dir = self.cache_dir / "bhavcopy" / "equities"
        self.bhavcopy_fno_dir = self.cache_dir / "bhavcopy" / "fno"
        self.bhavcopy_equities_dir.mkdir(parents=True, exist_ok=True)
        self.bhavcopy_fno_dir.mkdir(parents=True, exist_ok=True)

        # NSE option-chain can be blocked and return "{}" with HTTP 200.
        # Track a cooldown window to avoid hammering NSE and slowing the app.
        self._option_chain_blocked_until = 0.0
        self._option_chain_block_lock = threading.Lock()
        # Limit concurrent NSE requests to reduce pool exhaustion
        max_nse_concurrency = int(config.get('data', {}).get('nse_max_concurrent_requests', 6))
        self._nse_request_semaphore = threading.BoundedSemaphore(value=max(1, max_nse_concurrency))

        # Optional: stronger NSE fetch using browser impersonation (TLS fingerprint)
        self._curl_requests = None
        self._curl_cookies: Dict[str, str] = {}
        try:
            from curl_cffi import requests as curl_requests  # type: ignore
            self._curl_requests = curl_requests
        except Exception:
            self._curl_requests = None
        
        # Track option-chain warmup to avoid redundant requests
        self._option_chain_warmed = False
        self._option_chain_warm_lock = threading.Lock()
        
        # Clean old cache files on initialization (optional; disable for faster startup)
        auto_cleanup = config['data'].get('auto_cleanup_cache', True)
        if cleanup_on_init is None:
            cleanup_on_init = bool(config.get('data', {}).get('cleanup_on_startup', False))
        if cleanup_on_init and auto_cleanup and not self.snapshot_mode:
            try:
                self.cleanup_old_cache()
            except Exception:
                pass
            try:
                self._prune_bhavcopy()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Bhavcopy helpers (equities + F&O)
    # ------------------------------------------------------------------
    def _bhavcopy_date_str(self, date: Optional[datetime] = None) -> str:
        d = date or self._get_nse_server_datetime() or datetime.now()
        return d.strftime("%d%m%Y")

    def _get_nse_server_datetime(self) -> Optional[datetime]:
        """Get NSE server time (avoids wrong local system clock)."""
        try:
            self._ensure_nse_session()
            r = self.session.get(self.config.get('data', {}).get('nse_base_url', 'https://www.nseindia.com'), timeout=5)
            date_hdr = r.headers.get('Date') or r.headers.get('date')
            if not date_hdr:
                return None
            dt = parsedate_to_datetime(date_hdr)
            # normalize to naive local date for our day-based downloads
            return dt.replace(tzinfo=None)
        except Exception:
            return None

    def _prune_bhavcopy(self):
        retention_days = int(self.config.get('data', {}).get('bhavcopy_retention_days', 30))
        cutoff = time.time() - retention_days * 86400
        for folder in [self.bhavcopy_equities_dir, self.bhavcopy_fno_dir]:
            for f in folder.glob("*.csv"):
                try:
                    if f.stat().st_mtime < cutoff:
                        f.unlink()
                except Exception:
                    continue
            for f in folder.glob("*.zip"):
                try:
                    if f.stat().st_mtime < cutoff:
                        f.unlink()
                except Exception:
                    continue

    def _download_equity_bhavcopy(self, date: Optional[datetime] = None) -> Optional[Path]:
        """Download NSE equity bhavcopy (EOD) if not present."""
        if not self.config.get('data', {}).get('bhavcopy_enabled', True):
            return None
        dstr = self._bhavcopy_date_str(date)
        dest = self.bhavcopy_equities_dir / f"eq_{dstr}.csv"
        if dest.exists():
            return dest
        url = f"https://archives.nseindia.com/products/content/sec_bhavdata_full_{dstr}.csv"
        try:
            content = self._nse_get_bytes(url, referer=self.config['data']['nse_base_url'], timeout=20)
            if not content:
                return None
            dest.write_bytes(content)
            return dest
        except Exception as e:
            logger.debug(f"Equity bhavcopy download failed for {dstr}: {e}")
            return None

    def _download_fno_bhavcopy(self, date: Optional[datetime] = None) -> Optional[Path]:
        """Download NSE derivatives (F&O) bhavcopy if not present (zip)."""
        if not self.config.get('data', {}).get('bhavcopy_enabled', True):
            return None
        # If date isn't provided, try recent days until archive is available (handles weekends/holidays)
        if date is None:
            lookback = int(self.config.get('data', {}).get('bhavcopy_fno_lookback_days', 10))
            base_dt = self._get_nse_server_datetime() or datetime.now()
            for i in range(0, max(1, lookback)):
                p = self._download_fno_bhavcopy(base_dt - timedelta(days=i))
                if p is not None:
                    return p
            return None

        d = date
        dstr = d.strftime("%d%b%Y").upper()  # e.g., 13JAN2026
        month = d.strftime("%b").upper()
        year = d.strftime("%Y")
        dest = self.bhavcopy_fno_dir / f"fno_{d.strftime('%d%m%Y')}.csv"
        if dest.exists():
            return dest
        # NSE has changed bhavcopy URL patterns over time; try multiple known patterns.
        ddmmyy = d.strftime("%d%m%y")
        legacy_url = f"https://archives.nseindia.com/content/historical/DERIVATIVES/{year}/{month}/fo{dstr}bhav.csv.zip"
        newer_url = f"https://nsearchives.nseindia.com/content/fo/Bhavcopy_FO_{ddmmyy}.csv.zip"
        url_candidates = [newer_url, legacy_url]
        try:
            for url in url_candidates:
                content = self._nse_get_bytes(url, referer=self.config['data']['nse_base_url'], timeout=25)
                if not content:
                    continue
                with zipfile.ZipFile(BytesIO(content)) as zf:
                    names = zf.namelist()
                    if not names:
                        continue
                    with zf.open(names[0]) as f:
                        dest.write_bytes(f.read())
                return dest
            return None
        except Exception as e:
            logger.debug(f"F&O bhavcopy download failed for {dstr}: {e}")
            return None

    def _get_bhavcopy_ohlcv(self, symbol: str, period_days: int) -> pd.DataFrame:
        """Build OHLCV from local equity bhavcopies (EOD)."""
        files = sorted(self.bhavcopy_equities_dir.glob("eq_*.csv"), reverse=True)
        rows = []
        base_symbol = symbol.replace('.NS', '').replace('.BO', '').upper()
        cutoff = datetime.now() - timedelta(days=period_days)
        for fp in files:
            try:
                date_part = fp.stem.split("_")[-1]
                dt = datetime.strptime(date_part, "%d%m%Y")
                if dt < cutoff:
                    continue
                df = pd.read_csv(fp)
                df = df[df['SYMBOL'].str.upper() == base_symbol]
                df = df[df['SERIES'].str.upper() == 'EQ']
                if df.empty:
                    continue
                row = df.iloc[0]
                rows.append({
                    'Date': dt,
                    'Open': row['OPEN'],
                    'High': row['HIGH'],
                    'Low': row['LOW'],
                    'Close': row['CLOSE'],
                    'Volume': row.get('TOTTRDQTY', 0)
                })
            except Exception:
                continue
        if not rows:
            return pd.DataFrame()
        out = pd.DataFrame(rows).sort_values('Date').set_index('Date')
        return out

    def _get_bhavcopy_pcr(self, symbol: str) -> Optional[float]:
        """Compute basic PCR from latest F&O bhavcopy (fallback when option chain blocked)."""
        files = sorted(self.bhavcopy_fno_dir.glob("fno_*.csv"), reverse=True)
        if not files:
            return None
        base_symbol = symbol.replace('.NS', '').replace('.BO', '').upper()
        try:
            df = pd.read_csv(files[0])
            df = df[(df['SYMBOL'].str.upper() == base_symbol) & (df['INSTRUMENT'].str.upper() == 'OPTSTK')]
            if df.empty:
                return None
            calls_oi = df[df['OPTION_TYP'] == 'CE']['OPEN_INT'].sum()
            puts_oi = df[df['OPTION_TYP'] == 'PE']['OPEN_INT'].sum()
            if calls_oi == 0:
                return None
            return puts_oi / calls_oi if calls_oi else None
        except Exception as e:
            logger.debug(f"Error computing PCR from F&O bhavcopy for {symbol}: {e}")
            return None

    def _get_bhavcopy_option_chain(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Build an option-chain-like structure from latest F&O bhavcopy (delayed/EOD).
        
        This is a robust free fallback when live NSE option chain is blocked.
        Returns a dict compatible with our normalizer ('call'/'put' maps + 'records').
        """
        files = sorted(self.bhavcopy_fno_dir.glob("fno_*.csv"), reverse=True)
        if not files:
            return None

        # Determine underlying and instrument type
        normalized = symbol.replace('.NS', '').replace('.BO', '')
        nse_sym = SymbolValidator.get_nse_api_symbol(symbol) or normalized
        is_index = SymbolValidator.is_index_symbol(symbol)
        instrument = 'OPTIDX' if is_index else 'OPTSTK'

        fp = files[0]
        try:
            df = pd.read_csv(fp)
        except Exception as e:
            logger.debug(f"Failed to read F&O bhavcopy {fp.name}: {e}")
            return None

        # Basic filters
        for col in ['INSTRUMENT', 'SYMBOL', 'EXPIRY_DT', 'STRIKE_PR', 'OPTION_TYP']:
            if col not in df.columns:
                return None

        dff = df[
            (df['INSTRUMENT'].astype(str).str.upper() == instrument) &
            (df['SYMBOL'].astype(str).str.upper() == str(nse_sym).upper())
        ].copy()
        if dff.empty:
            return None

        # Parse expiry and pick nearest (>= today) else latest available
        try:
            dff['EXPIRY_DT'] = pd.to_datetime(dff['EXPIRY_DT'], errors='coerce', dayfirst=True)
        except Exception:
            dff['EXPIRY_DT'] = pd.to_datetime(dff['EXPIRY_DT'], errors='coerce')
        dff = dff.dropna(subset=['EXPIRY_DT'])
        if dff.empty:
            return None

        today = pd.Timestamp(datetime.now().date())
        future_exp = dff[dff['EXPIRY_DT'] >= today]
        expiry_dt = future_exp['EXPIRY_DT'].min() if not future_exp.empty else dff['EXPIRY_DT'].max()
        dff = dff[dff['EXPIRY_DT'] == expiry_dt]
        if dff.empty:
            return None

        # Build strike rows
        def _num(x, default=0.0):
            try:
                if pd.isna(x):
                    return default
                return float(x)
            except Exception:
                return default

        call_map: Dict[str, Any] = {}
        put_map: Dict[str, Any] = {}
        records_data: List[Dict[str, Any]] = []

        # Parse file date from filename: fno_DDMMYYYY.csv
        ts = ""
        try:
            date_part = fp.stem.split("_")[-1]
            ts = datetime.strptime(date_part, "%d%m%Y").strftime("%Y-%m-%d")
        except Exception:
            ts = ""

        grouped = dff.groupby('STRIKE_PR')
        for strike, sdf in grouped:
            try:
                strike_val = _num(strike, default=None)
            except Exception:
                strike_val = None
            if strike_val is None:
                continue

            row_out: Dict[str, Any] = {'strikePrice': strike_val}

            # CE
            ce = sdf[sdf['OPTION_TYP'].astype(str).str.upper() == 'CE']
            if not ce.empty:
                r = ce.iloc[0]
                ce_dict = {
                    'strikePrice': strike_val,
                    'openInterest': int(_num(r.get('OPEN_INT'), 0.0)),
                    'changeinOpenInterest': int(_num(r.get('CHG_IN_OI'), 0.0)),
                    'lastPrice': _num(r.get('CLOSE'), _num(r.get('SETTLE_PR'), 0.0)),
                    'totalTradedVolume': int(_num(r.get('CONTRACTS'), 0.0)),
                    'impliedVolatility': _num(r.get('IV'), 0.0) if 'IV' in sdf.columns else 0.0,
                }
                call_map[str(strike_val)] = ce_dict
                row_out['CE'] = ce_dict

            # PE
            pe = sdf[sdf['OPTION_TYP'].astype(str).str.upper() == 'PE']
            if not pe.empty:
                r = pe.iloc[0]
                pe_dict = {
                    'strikePrice': strike_val,
                    'openInterest': int(_num(r.get('OPEN_INT'), 0.0)),
                    'changeinOpenInterest': int(_num(r.get('CHG_IN_OI'), 0.0)),
                    'lastPrice': _num(r.get('CLOSE'), _num(r.get('SETTLE_PR'), 0.0)),
                    'totalTradedVolume': int(_num(r.get('CONTRACTS'), 0.0)),
                    'impliedVolatility': _num(r.get('IV'), 0.0) if 'IV' in sdf.columns else 0.0,
                }
                put_map[str(strike_val)] = pe_dict
                row_out['PE'] = pe_dict

            if 'CE' in row_out or 'PE' in row_out:
                records_data.append(row_out)

        if not records_data:
            return None

        out = {
            'source': 'bhavcopy_eod',
            'expiry': expiry_dt.strftime("%Y-%m-%d"),
            'call': call_map,
            'put': put_map,
            'records': {
                'timestamp': ts,
                'underlying': str(nse_sym).upper(),
                'data': records_data,
            }
        }
        return out
    
    def _init_nse_session(self):
        """Initialize NSE session with cookies"""
        try:
            # Visit main page to get cookies (reduced timeout to prevent hangs)
            self.session.get(self.config['data']['nse_base_url'], timeout=5)
            time.sleep(0.5)  # Reduced sleep time
        except Exception as e:
            logger.warning(f"Could not initialize NSE session: {e}")

    def _ensure_nse_session(self):
        """Warm NSE cookies once (lazy, thread-safe)."""
        if getattr(self, "_nse_ready", False):
            return
        with self._nse_ready_lock:
            if getattr(self, "_nse_ready", False):
                return
            self._init_nse_session()
            self._nse_ready = True

    def _is_symbol_in_fail_cache(self, symbol: str) -> bool:
        """Check if symbol recently failed yfinance fetches."""
        ttl = int(self.config.get('data', {}).get('symbol_fail_ttl_seconds', 300))
        with self._yf_fail_cache_lock:
            ts = self._yf_fail_cache.get(symbol)
        if not ts:
            return False
        if time.time() - ts > ttl:
            with self._yf_fail_cache_lock:
                self._yf_fail_cache.pop(symbol, None)
            return False
        return True

    def _mark_symbol_failed(self, symbol: str) -> None:
        """Mark symbol as failed for a short cooldown period."""
        with self._yf_fail_cache_lock:
            self._yf_fail_cache[symbol] = time.time()


    def _nse_get_json(self, url: str, referer: str, timeout: int = 10, skip_warmup: bool = False) -> Optional[Dict[str, Any]]:
        """Fetch NSE JSON using best available method.
        
        Prefers curl_cffi (browser impersonation) when installed; falls back to requests.Session.
        
        Args:
            url: URL to fetch
            referer: Referer header value
            timeout: Request timeout in seconds
            skip_warmup: If True, skip the option-chain warmup request (use when already warmed)
        """
        headers = {
            'User-Agent': self.config.get('data', {}).get('user_agent', 'Mozilla/5.0'),
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Cache-Control': 'no-cache',
            'Pragma': 'no-cache',
            'Referer': referer,
            'Origin': 'https://www.nseindia.com',
        }

        # Ensure we have cookies (lazy warmup)
        try:
            self._ensure_nse_session()
        except Exception:
            pass

        if self._curl_requests is not None:
            try:
                with self._nse_request_semaphore:
                    # Warmup option-chain page only once per session (reduces redundant requests)
                    if not skip_warmup and referer == "https://www.nseindia.com/option-chain":
                        with self._option_chain_warm_lock:
                            if not self._option_chain_warmed:
                                try:
                                    self._curl_requests.get(
                                        "https://www.nseindia.com/option-chain",
                                        headers=headers,
                                        cookies=self._curl_cookies,
                                        timeout=min(timeout, 5),  # Shorter timeout for warmup
                                        impersonate="chrome",
                                    )
                                    self._option_chain_warmed = True
                                except Exception:
                                    pass  # Warmup failure is non-fatal

                    resp = self._curl_requests.get(
                        url,
                        headers=headers,
                        cookies=self._curl_cookies,
                        timeout=timeout,
                        impersonate="chrome",
                    )
                # Update cookie jar
                try:
                    for k, v in resp.cookies.items():
                        self._curl_cookies[k] = v
                except Exception:
                    pass
                if resp.status_code != 200:
                    return None
                return resp.json()
            except Exception as e:
                logger.debug(f"curl_cffi NSE fetch failed: {e}")

        # Fallback: requests.Session
        try:
            with self._nse_request_semaphore:
                r = self.session.get(url, headers=headers, timeout=timeout)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            logger.debug(f"requests NSE fetch failed: {e}")
            return None

    def _nse_get_json_via_browser(self, url: str, timeout_ms: int = 15000) -> Optional[Dict[str, Any]]:
        """Deprecated: Playwright fetch disabled (kept for backward compatibility)."""
        return None

    def _nse_get_bytes(self, url: str, referer: str, timeout: int = 20) -> Optional[bytes]:
        """Fetch bytes from NSE/archives using best available method (curl_cffi preferred)."""
        headers = {
            'User-Agent': self.config.get('data', {}).get('user_agent', 'Mozilla/5.0'),
            'Accept': '*/*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
            'Cache-Control': 'no-cache',
            'Pragma': 'no-cache',
            'Referer': referer,
            'Origin': 'https://www.nseindia.com',
        }

        # Ensure we have cookies (lazy warmup)
        try:
            self._ensure_nse_session()
        except Exception:
            pass

        if self._curl_requests is not None:
            try:
                with self._nse_request_semaphore:
                    resp = self._curl_requests.get(
                        url,
                        headers=headers,
                        cookies=self._curl_cookies,
                        timeout=timeout,
                        impersonate="chrome",
                    )
                try:
                    for k, v in resp.cookies.items():
                        self._curl_cookies[k] = v
                except Exception:
                    pass
                if resp.status_code != 200:
                    logger.debug(f"archives fetch failed: HTTP {resp.status_code} for {url}")
                    try:
                        txt = resp.text
                        logger.debug(f"archives body preview: {txt[:300]}")
                    except Exception:
                        pass
                    return None
                return resp.content
            except Exception as e:
                logger.debug(f"curl_cffi bytes fetch failed for {url}: {e}")

        try:
            with self._nse_request_semaphore:
                r = self.session.get(url, headers=headers, timeout=timeout)
            if r.status_code != 200:
                logger.debug(f"archives fetch failed: HTTP {r.status_code} for {url}")
                try:
                    logger.debug(f"archives body preview: {r.text[:300]}")
                except Exception:
                    pass
                return None
            return r.content
        except Exception as e:
            logger.warning(f"archives fetch exception for {url}: {e}")
            return None
    
    def _get_ohlcv_cache_ttl(self) -> int:
        """Get cache TTL for OHLCV data based on market hours"""
        try:
            from quantdesk.utils import is_market_open
            if is_market_open():
                # During market hours: shorter TTL for intraday freshness
                return self.config.get('data', {}).get('ohlcv_cache_ttl_market_hours', 300)  # 5 minutes default
            else:
                # After market close: longer TTL acceptable for historical data
                return self.config.get('data', {}).get('ohlcv_cache_ttl_after_hours', 86400)  # 24 hours default
        except Exception:
            # Fallback to default if market hours check fails
            return self.config.get('data', {}).get('ohlcv_cache_ttl_after_hours', 86400)
    
    def _get_option_chain_cache_ttl(self) -> int:
        """Get cache TTL for option chain based on market hours"""
        try:
            from quantdesk.utils import is_market_open
            if is_market_open():
                # During market hours: very short TTL for rapid option changes
                return self.config.get('data', {}).get('option_cache_ttl_market_hours', 120)  # 2 minutes default
            else:
                # After market close: longer TTL acceptable
                return self.config.get('data', {}).get('option_cache_ttl_after_hours', 3600)  # 1 hour default
        except Exception:
            # Fallback to default if market hours check fails
            return self.config.get('data', {}).get('option_cache_ttl_after_hours', 3600)
    
    def _is_ohlcv_data_fresh(self, df: pd.DataFrame, max_age_seconds: int) -> bool:
        """Check if OHLCV data is actually fresh (validates actual data timestamp, not just file modification time)"""
        if df.empty:
            return False
        
        try:
            # Get last data point timestamp
            last_date = df.index[-1]
            if isinstance(last_date, pd.Timestamp):
                last_date = last_date.to_pydatetime()
            elif isinstance(last_date, str):
                from datetime import datetime
                last_date = datetime.fromisoformat(last_date)
            
            # Calculate age of last data point
            from datetime import datetime, timezone
            now = datetime.now(timezone.utc)
            if last_date.tzinfo is None:
                # Assume IST if no timezone
                import pytz
                ist = pytz.timezone('Asia/Kolkata')
                last_date = ist.localize(last_date)
            
            age_seconds = (now - last_date).total_seconds()
            
            # For intraday data, check if it's from today
            # For historical data, check if it's within max_age
            # If data is from today or very recent, it's fresh
            if age_seconds < max_age_seconds:
                return True
            
            # If data is older than max_age, it's stale
            return False
        except Exception as e:
            logger.debug(f"Error validating OHLCV data freshness: {e}")
            # If validation fails, assume data is fresh (fallback to file-based check)
            return True
    
    def _is_option_chain_fresh(self, option_data: Dict, max_age_seconds: int) -> bool:
        """Check if option chain data is actually fresh"""
        if not option_data:
            return False
        
        try:
            # Check if option chain has timestamp in records
            records = option_data.get('records', {})
            timestamp_str = records.get('timestamp') or records.get('lastUpdateTime')
            
            if timestamp_str:
                # Parse timestamp and check age
                from datetime import datetime
                try:
                    # Try ISO format first
                    data_time = datetime.fromisoformat(timestamp_str.replace('Z', '+00:00'))
                    age_seconds = (datetime.now(datetime.now().astimezone().tzinfo) - data_time).total_seconds()
                    return age_seconds <= max_age_seconds
                except:
                    # Try other formats
                    try:
                        data_time = datetime.strptime(timestamp_str, '%Y-%m-%d %H:%M:%S')
                        age_seconds = (datetime.now() - data_time).total_seconds()
                        return age_seconds <= max_age_seconds
                    except:
                        pass
        except Exception as e:
            logger.debug(f"Error validating option chain freshness: {e}")
        
        # If no timestamp in data or validation fails, assume fresh (fallback to file-based check)
        return True
    
    def _fetch_yfinance_with_timeout(self, func, timeout=8, *args, **kwargs):
        """Execute yfinance function with timeout to prevent hanging"""
        def target():
            try:
                return func(*args, **kwargs)
            except Exception as e:
                return e  # Return exception to be checked
        
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(target)
            try:
                result = future.result(timeout=timeout)
                if isinstance(result, Exception):
                    self._yf_errors += 1
                    raise result
                return result
            except FutureTimeoutError:
                logger.warning(f"yfinance operation timed out after {timeout}s")
                future.cancel()
                self._yf_timeouts += 1
                raise TimeoutError(f"Data fetch timed out after {timeout} seconds")
            except Exception:
                self._yf_errors += 1
                raise
    
    def get_ohlcv(self, symbol: str, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
        """Fetch OHLCV data using yfinance with multiple fallback methods and snapshot support
        
        NSE is PRIMARY exchange. BSE is used only as fallback if stock not listed on NSE.
        - If symbol ends with .BO, tries BSE only (explicit BSE request)
        - If symbol ends with .NS, tries NSE first, then BSE as fallback if NSE fails
        - If no suffix, tries NSE first, then BSE only if NSE fails
        
        Args:
            symbol: Stock symbol (e.g., 'RELIANCE.BO' for BSE, 'RELIANCE.NS' for NSE)
            period: Data period (1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, 10y, ytd, max)
            interval: Data interval (1m, 2m, 5m, 15m, 30m, 60m, 90m, 1h, 1d, 5d, 1wk, 1mo, 3mo)
            
        Returns:
            DataFrame with OHLCV data, or empty DataFrame if fetch fails
        """
        # Validate and normalize symbol
        is_valid, normalized_symbol, error_msg = SymbolValidator.validate_symbol(symbol)
        if not is_valid:
            logger.warning(f"Invalid symbol: {symbol} - {error_msg}")
            return pd.DataFrame()
        
        symbol = normalized_symbol
        original_symbol = symbol
        
        # SNAPSHOT MODE: Load from snapshot if available
        if self.snapshot_mode and self.snapshot_id:
            try:
                df = self.snapshot_manager.load_ohlcv(symbol, self.snapshot_id)
                logger.debug(f"Loaded OHLCV from snapshot {self.snapshot_id}: {symbol}")
                # Sanitize snapshot data if enabled (snapshot data should already be clean, but verify)
                if self.sanitize_data and self.sanitizer:
                    try:
                        df, report = self.sanitizer.sanitize(df, symbol=symbol, resample_business_days=False, fill_gaps=False)
                        if report['status'] == 'FAIL' and report.get('errors'):
                            logger.warning(f"Snapshot data validation issues for {symbol}: {report['errors']}")
                    except Exception as e:
                        logger.warning(f"Snapshot data sanitization failed for {symbol}: {e}")
                return df
            except (FileNotFoundError, ValueError) as e:
                logger.debug(f"OHLCV not in snapshot {self.snapshot_id}: {e}")
                # Continue to fetch if not in snapshot

        # Try bhavcopy EOD first (daily interval only)
        if interval == "1d" and self.config.get('data', {}).get('bhavcopy_enabled', True):
            try:
                self._download_equity_bhavcopy()
            except Exception:
                pass
            period_map = {
                '1d': 2, '5d': 7, '1mo': 35, '3mo': 100, '6mo': 200,
                '1y': 380, '2y': 760, '5y': 2000, '10y': 4000, 'ytd': 400
            }
            period_days = period_map.get(period, 120)
            period_days = min(period_days, int(self.config.get('data', {}).get('bhavcopy_retention_days', 30)))
            df_bhav = self._get_bhavcopy_ohlcv(symbol, period_days)
            if not df_bhav.empty and len(df_bhav) >= 5:
                return df_bhav
        
        # Corporate-actions adjustment (recommended for portfolio/scanner correctness)
        # Uses yfinance auto_adjust (adjusts OHLCV for splits/dividends where Yahoo provides it).
        auto_adjust = bool(self.config.get('data', {}).get('ohlcv_auto_adjust', True))

        # Sanitize for filename
        safe_symbol = SymbolValidator.sanitize_for_filename(symbol)
        adj_tag = "adj" if auto_adjust else "raw"
        cache_file = self.cache_dir / f"{safe_symbol}_{period}_{interval}_{adj_tag}.csv"
        
        # Get market-hours aware cache TTL
        cache_ttl = self._get_ohlcv_cache_ttl()
        
        # Check cache with market-hours aware TTL - skip in snapshot mode
        if not self.snapshot_mode and cache_file.exists():
            cache_age = time.time() - cache_file.stat().st_mtime
            if cache_age < cache_ttl:
                try:
                    df = pd.read_csv(cache_file, index_col=0, parse_dates=True)
                    # Accept cached data if it has at least 5 rows (less strict for cache)
                    if not df.empty and len(df) >= 5:
                        # Validate actual data freshness (not just file modification time)
                        if self._is_ohlcv_data_fresh(df, cache_ttl):
                            # Sanitize cached data if enabled
                            if self.sanitize_data and self.sanitizer:
                                try:
                                    df, report = self.sanitizer.sanitize(df, symbol=symbol, resample_business_days=False, fill_gaps=False)
                                    if report['status'] == 'FAIL' and report.get('errors'):
                                        logger.debug(f"Cached data validation issues for {symbol}: {report['errors']}")
                                except Exception as e:
                                    logger.debug(f"Cached data sanitization failed for {symbol}: {e}")
                            return df
                        else:
                            logger.debug(f"Cached OHLCV data for {symbol} is stale (file age: {cache_age:.0f}s, but data is old)")
                except (pd.errors.EmptyDataError, pd.errors.ParserError, FileNotFoundError, PermissionError) as e:
                    logger.debug(f"Error reading cache file {cache_file}: {e}")
                    # Continue to fetch fresh data
                except Exception as e:
                    logger.warning(f"Unexpected error reading cache: {e}")
                    # Continue to fetch fresh data
        
        # Try multiple methods - prioritize requested exchange suffix.
        symbols_to_try = [symbol]
        
        # Handle explicit BSE (.BO) symbols - try .BO only (user explicitly requested BSE)
        if symbol.endswith('.BO') and not symbol.startswith('^'):
            # User explicitly requested BSE, so try .BO only
            # No fallback to NSE for explicit .BO requests
            pass
        # Handle NSE (.NS) symbols - try .NS only (explicit NSE request)
        elif symbol.endswith('.NS') and not symbol.startswith('^'):
            # If user requested .NS explicitly, do NOT silently fall back to .BO
            # (it can return the wrong instrument / inconsistent pricing and causes confusing results).
            pass
        # If no suffix, NSE is primary - try .NS first, then .BO only if NSE fails
        elif not symbol.startswith('^') and '.' not in symbol:
            # NSE is primary - try .NS first
            symbols_to_try = [symbol + '.NS']
            # BSE only as fallback if NSE fails
            symbols_to_try.append(symbol + '.BO')
        
        ohlcv_timeout = int(self.config.get('data', {}).get('ohlcv_timeout_seconds', 8))
        ohlcv_retries = int(self.config.get('data', {}).get('ohlcv_retries', 1))

        for try_symbol in symbols_to_try:
            if self._is_symbol_in_fail_cache(try_symbol):
                continue
            try:
                ticker = yf.Ticker(try_symbol)
                df = None

                # Fetch historical data with timeout to prevent hanging (configurable retries/timeout)
                for attempt in range(max(1, ohlcv_retries)):
                    try:
                        df = self._fetch_yfinance_with_timeout(
                            ticker.history,
                            timeout=ohlcv_timeout,
                            period=period,
                            interval=interval,
                            auto_adjust=auto_adjust
                        )
                        break
                    except (TimeoutError, FutureTimeoutError) as e:
                        logger.warning(f"Timeout fetching OHLCV for {try_symbol} (attempt {attempt+1}): {e}")
                        continue
                    except Exception as e:
                        msg = str(e).lower()
                        if "delisted" in msg or "no data found" in msg or "quote not found" in msg:
                            logger.warning(f"yfinance reports {try_symbol} missing/delisted: {e}")
                            self._mark_symbol_failed(try_symbol)
                            break  # stop retrying this symbol; try next symbol if available
                        logger.debug(f"Error fetching OHLCV for {try_symbol} (attempt {attempt+1}): {e}")
                        continue
                
                if df is None:
                    continue
                
                # Adjust minimum rows based on period and interval
                # For shorter periods or intraday intervals, require fewer rows
                # BSE stocks may have fewer trading days, so be more lenient
                is_bse = try_symbol.endswith('.BO')
                min_rows = 3 if is_bse else 5  # Lower threshold for BSE stocks
                if period in ['1y', '2y', '5y', '10y', 'max'] and interval in ['1d', '1wk', '1mo']:
                    min_rows = 15 if is_bse else 20  # Lower threshold for BSE stocks
                elif period in ['1mo', '3mo', '6mo'] and interval == '1d':
                    min_rows = 5 if is_bse else 10  # Lower threshold for BSE stocks
                elif period in ['5d', '1d'] and interval == '1d':
                    min_rows = 1 if is_bse else 3  # Very lenient for short periods on BSE
                
                if not df.empty and len(df) >= min_rows:
                    # Validate data quality - check for valid Close prices
                    valid_closes = df['Close'].notna().sum() if 'Close' in df.columns else 0
                    # For BSE, accept if we have at least 1 valid close (very lenient)
                    required_valid = max(1, min_rows - 2) if is_bse else min_rows
                    if valid_closes >= required_valid:
                        # Cache the successful result (if not in snapshot mode)
                        if not self.snapshot_mode:
                            df.to_csv(cache_file)
                        
                        # Save to snapshot if snapshot manager is available
                        if self.snapshot_manager and self.snapshot_id:
                            try:
                                query_params = {'period': period, 'interval': interval, 'symbol': try_symbol}
                                self.snapshot_manager.save_ohlcv(
                                    symbol, df, source='yfinance', 
                                    query_params=query_params, 
                                    snapshot_id=self.snapshot_id
                                )
                            except Exception as e:
                                logger.warning(f"Failed to save OHLCV to snapshot: {e}")
                        
                        if try_symbol != symbol:
                            logger.info(f"Fetched data for {try_symbol} (requested: {symbol})")
                        return df
                    else:
                        logger.debug(f"Fetched {len(df)} rows for {try_symbol} but only {valid_closes} valid Close prices (need {required_valid})")
                elif not df.empty and len(df) > 0:
                    # For BSE stocks, even if we don't meet min_rows, accept if we have at least 1 row
                    if is_bse and len(df) >= 1:
                        valid_closes = df['Close'].notna().sum() if 'Close' in df.columns else 0
                        if valid_closes >= 1:
                            logger.debug(f"Accepting {len(df)} rows for BSE stock {try_symbol} (below normal threshold)")
                        df.to_csv(cache_file)
                        return df
            except (yf.exceptions.YFinanceException, requests.exceptions.RequestException, 
                    requests.exceptions.Timeout, requests.exceptions.ConnectionError) as e:
                logger.debug(f"Failed to fetch {try_symbol}: {e}")
                continue
            except Exception as e:
                logger.warning(f"Unexpected error fetching {try_symbol}: {e}")
                continue

        # Fallback: if live fetch failed, try ANY locally cached OHLCV file for this symbol
        # (useful when yfinance is blocked/slow but you already have downloaded CSVs like *_3mo_1d.csv)
        try:
            if not self.snapshot_mode:
                candidates = []
                # Prefer the requested interval, any period
                candidates.extend(sorted(self.cache_dir.glob(f"{safe_symbol}_*_{interval}.csv"), key=lambda p: p.stat().st_mtime, reverse=True))
                # Also allow common daily cache even if interval differs
                if interval != "1d":
                    candidates.extend(sorted(self.cache_dir.glob(f"{safe_symbol}_*_1d.csv"), key=lambda p: p.stat().st_mtime, reverse=True))

                for path in candidates:
                    try:
                        df = pd.read_csv(path, index_col=0, parse_dates=True)
                        if not df.empty and len(df) >= 5:
                            logger.info(f"Using cached OHLCV fallback for {symbol}: {path.name}")
                            return df
                    except Exception:
                        continue
        except Exception:
            pass
        
        # Log failure if no data was found
        logger.warning(f"Failed to fetch OHLCV data for {original_symbol} after trying {len(symbols_to_try)} symbol variations: {symbols_to_try}")
        return pd.DataFrame()
    
    def get_option_chain(self, symbol: str, max_retries: int = 3, backoff_factor: float = 2.0, overall_timeout: Optional[int] = None) -> Optional[Dict[str, Any]]:
        """Fetch option chain data using yfinance; fallback to cache or bhavcopy PCR.
        
        Direct NSE calls are avoided to reduce blocking. BSE symbols are skipped.
        
        Args:
            symbol: Stock symbol
            max_retries: Maximum retries for NSE API calls
            backoff_factor: Backoff multiplier for retries
            overall_timeout: Overall timeout in seconds for the entire operation (default: 30s)
        """
        # Wrap the entire operation with an overall timeout to prevent indefinite hangs
        if overall_timeout is None:
            overall_timeout = int(self.config.get('data', {}).get('option_chain_overall_timeout_seconds', 30))
        
        def _fetch_with_timeout():
            try:
                return self._get_option_chain_internal(symbol, max_retries, backoff_factor)
            except Exception as e:
                logger.error(f"Error in option chain fetch for {symbol}: {e}", exc_info=True)
                return None
        
        try:
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(_fetch_with_timeout)
                try:
                    result = future.result(timeout=overall_timeout)
                    return result
                except (FutureTimeoutError, TimeoutError):
                    logger.warning(f"Option chain fetch for {symbol} timed out after {overall_timeout}s - cancelling")
                    try:
                        future.cancel()
                    except Exception:
                        pass
                    return None
                except Exception as e:
                    logger.error(f"Unexpected error in option chain timeout wrapper for {symbol}: {e}", exc_info=True)
                    return None
        except Exception as e:
            logger.error(f"Error in option chain fetch wrapper for {symbol}: {e}", exc_info=True)
            return None
    
    def _get_option_chain_internal(self, symbol: str, max_retries: int = 3, backoff_factor: float = 2.0) -> Optional[Dict[str, Any]]:
        """Internal method to fetch option chain data (called with timeout wrapper)."""
        # Validate and normalize symbol
        is_valid, normalized_symbol, error_msg = SymbolValidator.validate_symbol(symbol)
        if not is_valid:
            logger.warning(f"Invalid symbol for option chain: {symbol} - {error_msg}")
            return None
        
        symbol = normalized_symbol

        # Allow disabling option-chain entirely (useful when NSE blocks frequently)
        if not self.config.get('data', {}).get('enable_option_chain', True):
            return None
        
        # Check if this is a BSE symbol - BSE doesn't have options
        if symbol.endswith('.BO'):
            logger.info(f"Option chain not available for BSE stocks: {symbol}. Options are only available on NSE.")
            return None
        
        # Check if this is an index symbol - indices don't work well with yfinance
        is_index = SymbolValidator.is_index_symbol(symbol)
        
        # Build list of symbols to try with yfinance (avoid silent .BO fallback for explicit .NS)
        # Skip yfinance for indices - go directly to NSE API
        symbols_to_try = []
        if not is_index:
            symbols_to_try = [symbol]
            if '.' not in symbol:
                symbols_to_try = [symbol + '.NS']
        
        # SNAPSHOT MODE: Load from snapshot if available
        if self.snapshot_mode and self.snapshot_id:
            try:
                data = self.snapshot_manager.load_options(symbol, self.snapshot_id)
                logger.debug(f"Loaded options from snapshot {self.snapshot_id}: {symbol}")
                return data
            except (FileNotFoundError, ValueError) as e:
                logger.debug(f"Options not in snapshot {self.snapshot_id}: {e}")
                # Continue to fetch if not in snapshot
        
        # Sanitize for filename
        safe_symbol = SymbolValidator.sanitize_for_filename(symbol)
        cache_file = self.cache_dir / f"option_chain_{safe_symbol}.json"
        
        # Get market-hours aware cache TTL
        cache_ttl = self._get_option_chain_cache_ttl()

        # Try to load from cache first with market-hours aware TTL - skip in snapshot mode
        if not self.snapshot_mode and cache_file.exists():
            cache_age = time.time() - cache_file.stat().st_mtime
            if cache_age < cache_ttl:
                try:
                    with open(cache_file, 'r') as f:
                        cached_data = json.load(f)
                        if cached_data and isinstance(cached_data, dict) and (cached_data.get('records') or ('call' in cached_data and 'put' in cached_data)):
                            # Validate actual data freshness if possible
                            if self._is_option_chain_fresh(cached_data, cache_ttl):
                                logger.debug(f"Using fresh cached option chain for {symbol}")
                                return self._normalize_option_chain_structure(cached_data)
                            else:
                                logger.debug(f"Cached option chain for {symbol} is stale (file age: {cache_age:.0f}s, but data is old)")
                except Exception:
                    pass
            else:
                # Allow stale cache if user accepts delayed data
                try:
                    with open(cache_file, 'r') as f:
                        cached_data = json.load(f)
                        if cached_data and isinstance(cached_data, dict):
                            logger.info(f"Using stale cached option chain for {symbol} (age: {cache_age:.0f}s)")
                            return self._normalize_option_chain_structure(cached_data)
                except Exception:
                    pass
        
        # (Removed) Bhavcopy-derived option chain was an earlier experiment; NSE v3 works reliably now.
        
        # Try yfinance first (only for non-index symbols)
        opt_timeout = int(self.config.get('data', {}).get('option_chain_timeout_seconds', 8))
        opt_retries = int(self.config.get('data', {}).get('option_chain_retries', 1))

        for try_symbol in symbols_to_try:
            try:
                ticker = yf.Ticker(try_symbol)
                expirations = None
                for attempt in range(max(1, opt_retries)):
                    try:
                        expirations = self._fetch_yfinance_with_timeout(lambda: ticker.options, timeout=opt_timeout)
                        break
                    except Exception as e:
                        logger.debug(f"yfinance options expirations failed for {try_symbol} (attempt {attempt+1}): {e}")
                        continue
                if not expirations:
                    continue

                expiry = expirations[0]
                chain = None
                for attempt in range(max(1, opt_retries)):
                    try:
                        chain = self._fetch_yfinance_with_timeout(lambda: ticker.option_chain(expiry), timeout=opt_timeout)
                        break
                    except Exception as e:
                        logger.debug(f"yfinance option_chain failed for {try_symbol} (attempt {attempt+1}): {e}")
                        continue
                if chain is None:
                    continue

                calls = getattr(chain, 'calls', None)
                puts = getattr(chain, 'puts', None)
                if calls is None or puts is None:
                    continue

                call_map: Dict[str, Any] = {}
                put_map: Dict[str, Any] = {}
                try:
                    for row in calls.to_dict('records'):
                        strike_key = str(row.get('strike'))
                        call_map[strike_key] = row
                    for row in puts.to_dict('records'):
                        strike_key = str(row.get('strike'))
                        put_map[strike_key] = row
                except Exception:
                    pass

                result = {
                    'call': call_map,
                    'put': put_map,
                    'expiry': expiry,
                    'source': 'yfinance'
                }

                # Cache the data (if not in snapshot mode)
                if not self.snapshot_mode:
                    try:
                        with open(cache_file, 'w') as f:
                            json.dump(result, f)
                    except Exception:
                        pass

                # Save to snapshot if snapshot manager is available
                if self.snapshot_manager and self.snapshot_id:
                    try:
                        query_params = {'symbol': try_symbol, 'expiry': expiry}
                        self.snapshot_manager.save_options(
                            symbol, result, source='yfinance',
                            query_params=query_params,
                            snapshot_id=self.snapshot_id
                        )
                    except Exception as e:
                        logger.warning(f"Failed to save options to snapshot: {e}")

                return result
            except Exception as e:
                logger.debug(f"Error fetching option chain via yfinance for {try_symbol}: {e}")
                continue

        # For indices or if yfinance failed: Use NSE live API (use option-chain-v3 like the website uses)
        nse_symbol = SymbolValidator.get_nse_api_symbol(symbol)
        if nse_symbol:
            logger.info(f"Fetching option chain from NSE API for {symbol} (NSE symbol: {nse_symbol}, is_index: {is_index})")
            oc_type = 'Indices' if is_index else 'Equity'
            # v3 endpoint observed in browser:
            # - contract info: /api/option-chain-contract-info?symbol=BHARTIARTL
            # - v3: /api/option-chain-v3?type=Equity&symbol=BHARTIARTL&expiry=27-Jan-2026
            contract_info_url = f"https://www.nseindia.com/api/option-chain-contract-info?symbol={nse_symbol}"
            v3_base_url = f"https://www.nseindia.com/api/option-chain-v3?type={oc_type}&symbol={nse_symbol}"

            now = time.time()
            with self._option_chain_block_lock:
                blocked_until = self._option_chain_blocked_until
            if blocked_until and now < blocked_until:
                if cache_file.exists():
                    try:
                        with open(cache_file, 'r', encoding='utf-8') as f:
                            cached_data = json.load(f)
                        if cached_data and isinstance(cached_data, dict):
                            return self._normalize_option_chain_structure(cached_data)
                    except Exception:
                        pass
                try:
                    self._download_fno_bhavcopy()
                    pcr_val = self._get_bhavcopy_pcr(symbol)
                    if pcr_val is not None:
                        return {'fallback_pcr': pcr_val, 'source': 'bhavcopy', 'note': 'live NSE option-chain blocked'}
                except Exception:
                    pass
                return None

            max_retries = min(max_retries, 2)
            # Reduce timeout for faster failure and less blocking
            nse_timeout = 8  # Reduced from 12 to prevent long hangs
            
            for attempt in range(max_retries):
                try:
                    if attempt > 0:
                        sleep_time = min(backoff_factor ** attempt, 2)  # Reduced max sleep
                        time.sleep(sleep_time)
                        self._init_nse_session()

                    # Step 1: contract-info to get expiry (mirrors what browser does)
                    # First call will warm up option-chain page automatically
                    ci = self._nse_get_json(contract_info_url, referer="https://www.nseindia.com/option-chain", timeout=nse_timeout, skip_warmup=False)
                    expiry = None
                    if isinstance(ci, dict):
                        # common shapes: {"expiryDates":[...]} or nested
                        if isinstance(ci.get('expiryDates'), list) and ci.get('expiryDates'):
                            expiry = str(ci['expiryDates'][0])
                        elif isinstance(ci.get('records', {}).get('expiryDates'), list) and ci['records']['expiryDates']:
                            expiry = str(ci['records']['expiryDates'][0])

                    # Step 2: fetch v3 chain (if expiry known, include it)
                    # Skip warmup on subsequent calls since we already warmed up
                    url = v3_base_url + (("&expiry=" + quote(expiry)) if expiry else "")
                    data = self._nse_get_json(url, referer="https://www.nseindia.com/option-chain", timeout=nse_timeout, skip_warmup=True)
                    if data is None:
                        raise requests.exceptions.RequestException("NSE fetch failed")

                    # If v3 returned only expiryDates but not records/data, pick the first expiry and refetch
                    if isinstance(data, dict) and not data.get('records') and isinstance(data.get('expiryDates'), list) and data.get('expiryDates'):
                        expiry2 = str(data['expiryDates'][0])
                        url2 = v3_base_url + "&expiry=" + quote(expiry2)
                        data2 = self._nse_get_json(url2, referer="https://www.nseindia.com/option-chain", timeout=nse_timeout, skip_warmup=True)
                        if isinstance(data2, dict) and data2:
                            data = data2

                    if not data or (isinstance(data, dict) and not data.get('records')):
                        if attempt < max_retries - 1:
                            logger.debug(f"Empty option chain data for {symbol}, retrying...")
                            continue
                        logger.warning(f"Empty or invalid option chain data for {symbol} after {max_retries} attempts")
                        if isinstance(data, dict) and len(data) == 0:
                            cooldown = int(self.config.get('data', {}).get('option_chain_block_ttl_seconds', 1800))
                            with self._option_chain_block_lock:
                                self._option_chain_blocked_until = time.time() + max(60, cooldown)
                            logger.warning("NSE option-chain appears blocked (HTTP 200 but empty). Cooling down.")
                        if cache_file.exists():
                            try:
                                with open(cache_file, 'r', encoding='utf-8') as f:
                                    cached = json.load(f)
                                    logger.info(f"Using cached option chain for {symbol} as fallback")
                                    return self._normalize_option_chain_structure(cached)
                            except (json.JSONDecodeError, IOError):
                                pass
                        try:
                            self._download_fno_bhavcopy()
                            pcr_val = self._get_bhavcopy_pcr(symbol)
                            if pcr_val is not None:
                                logger.info(f"Using bhavcopy PCR as fallback for {symbol}: {pcr_val}")
                                return {'fallback_pcr': pcr_val, 'source': 'bhavcopy', 'note': 'live NSE option-chain empty/blocked'}
                        except Exception:
                            pass
                        return None
                    
                    # Successfully fetched data
                    logger.info(f"Successfully fetched option chain from NSE API for {symbol}: {len(data.get('records', {}).get('data', []))} strikes")

                    if not self.snapshot_mode:
                        try:
                            with open(cache_file, 'w') as f:
                                json.dump(data, f)
                        except Exception:
                            pass

                    if self.snapshot_manager and self.snapshot_id:
                        try:
                            query_params = {'symbol': nse_symbol, 'is_index': is_index}
                            self.snapshot_manager.save_options(
                                symbol, data, source='NSE API',
                                query_params=query_params,
                                snapshot_id=self.snapshot_id
                            )
                        except Exception as e:
                            logger.warning(f"Failed to save options to snapshot: {e}")

                    return self._normalize_option_chain_structure(data)

                except requests.exceptions.RequestException as e:
                    if attempt < max_retries - 1:
                        logger.info(f"Retry {attempt + 1}/{max_retries} for {symbol}: {e}")
                        continue
                    else:
                        logger.error(f"Error fetching option chain for {symbol} after {max_retries} attempts: {e}")
                except Exception as e:
                    logger.warning(f"Unexpected error fetching option chain for {symbol}: {e}")
                    break

        # Try loading from cache if yfinance failed
        if cache_file.exists():
            try:
                with open(cache_file, 'r', encoding='utf-8') as f:
                    cached_data = json.load(f)
                if cached_data and isinstance(cached_data, dict):
                    return self._normalize_option_chain_structure(cached_data)
            except Exception:
                pass

        # Fallback to PCR from bhavcopy if available
        try:
            self._download_fno_bhavcopy()
            pcr_val = self._get_bhavcopy_pcr(symbol)
            if pcr_val is not None:
                return {'fallback_pcr': pcr_val, 'source': 'bhavcopy', 'note': 'yfinance option-chain unavailable'}
        except Exception:
            pass

        return None

    def _normalize_option_chain_structure(self, option_data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Normalize NSE option-chain JSON into a structure usable by both:
        - OptionsSignals (expects 'records'/'filtered')
        - intraday_signals helpers (often expect 'call'/'put' by strike)
        - UI display (expects 'records.data' list)
        """
        if not option_data or not isinstance(option_data, dict):
            return option_data
        
        # Make a copy to avoid mutating the original
        option_data = dict(option_data)
        
        # Handle newer NSE "v3" style where chain might be under top-level "data"
        if 'records' not in option_data and isinstance(option_data.get('data'), list):
            option_data['records'] = {
                'data': option_data.get('data', []),
                'timestamp': option_data.get('timestamp') or option_data.get('lastUpdateTime') or option_data.get('lastUpdated') or option_data.get('updateTime')
            }
        
        # If we have call/put dictionaries but no records.data, create records.data from them
        if 'call' in option_data and 'put' in option_data and isinstance(option_data.get('call'), dict) and isinstance(option_data.get('put'), dict):
            call_map = option_data['call']
            put_map = option_data['put']
            
            # Get all unique strikes from both call and put
            all_strikes = set()
            for strike_key in call_map.keys():
                try:
                    all_strikes.add(float(strike_key))
                except (ValueError, TypeError):
                    pass
            for strike_key in put_map.keys():
                try:
                    all_strikes.add(float(strike_key))
                except (ValueError, TypeError):
                    pass
            
            # Create records.data list from call/put maps
            records_data = []
            for strike in sorted(all_strikes):
                strike_key = str(float(strike)).rstrip('0').rstrip('.')
                row = {'strikePrice': strike}
                if strike_key in call_map:
                    row['CE'] = call_map[strike_key]
                else:
                    row['CE'] = {}
                if strike_key in put_map:
                    row['PE'] = put_map[strike_key]
                else:
                    row['PE'] = {}
                records_data.append(row)
            
            # Ensure records structure exists
            if 'records' not in option_data:
                option_data['records'] = {}
            option_data['records']['data'] = records_data
            return option_data

        # If we have records.data but no call/put maps, create call/put maps from records.data
        records = option_data.get('records') or {}
        data = records.get('data') if isinstance(records, dict) else None
        if isinstance(data, list) and len(data) > 0:
            call: Dict[str, Any] = {}
            put: Dict[str, Any] = {}
            for row in data:
                if not isinstance(row, dict):
                    continue
                strike = row.get('strikePrice')
                if strike is None:
                    continue
                strike_key = str(float(strike)).rstrip('0').rstrip('.') if isinstance(strike, (int, float)) else str(strike)
                ce = row.get('CE')
                pe = row.get('PE')
                if isinstance(ce, dict):
                    call[strike_key] = ce
                if isinstance(pe, dict):
                    put[strike_key] = pe

            option_data['call'] = call
            option_data['put'] = put
            return option_data

        return option_data
    
    def get_current_price(self, symbol: str, force_refresh: bool = False) -> float:
        """Get current/last traded price with intelligent caching and multiple fallbacks
        
        Args:
            symbol: Stock symbol
            force_refresh: If True, bypass cache and fetch fresh price
        
        Returns:
            Current price or 0.0 if fetch fails
        """
        # Validate and normalize symbol
        is_valid, normalized_symbol, error_msg = SymbolValidator.validate_symbol(symbol)
        if not is_valid:
            logger.warning(f"Invalid symbol for price: {symbol} - {error_msg}")
            return 0.0
        
        symbol = normalized_symbol
        
        # SNAPSHOT MODE: Load from snapshot if available
        if self.snapshot_mode and self.snapshot_id:
            try:
                price = self.snapshot_manager.load_price(symbol, self.snapshot_id)
                logger.debug(f"Loaded price from snapshot {self.snapshot_id}: {symbol} = {price}")
                return price
            except (FileNotFoundError, ValueError) as e:
                logger.debug(f"Price not in snapshot {self.snapshot_id}: {e}")
                # Continue to fetch if not in snapshot
        
        # Check price cache first (unless force refresh)
        if not force_refresh:
            with self._price_cache_lock:
                if symbol in self._price_cache:
                    cached_price, cache_time = self._price_cache[symbol]
                    cache_age = time.time() - cache_time
                    
                    # Market-hours aware TTL
                    try:
                        from quantdesk.utils import is_market_open
                        if is_market_open():
                            max_age = self.config.get('data', {}).get('price_cache_ttl_market_hours', 60)  # 1 minute
                        else:
                            max_age = self.config.get('data', {}).get('price_cache_ttl_after_hours', 300)  # 5 minutes
                    except Exception:
                        max_age = 60  # Default 1 minute
                    
                    if cache_age < max_age:
                        logger.debug(f"Using cached price for {symbol}: ₹{cached_price:.2f} (age: {cache_age:.0f}s)")
                        return cached_price

        # Skip yfinance if this symbol recently failed
        if not force_refresh and self._is_symbol_in_fail_cache(symbol):
            logger.debug(f"Skipping yfinance price fetch for {symbol} (recent failure)")
            return 0.0
        
        # Try to get from info first - prioritize explicit exchange; avoid silent .BO fallback for .NS
        symbols_to_try = [symbol]
        if symbol.endswith('.BO') and not symbol.startswith('^'):
            pass  # explicit BSE
        elif symbol.endswith('.NS') and not symbol.startswith('^'):
            pass  # explicit NSE
        elif not symbol.startswith('^') and '.' not in symbol:
            symbols_to_try = [symbol + '.NS', symbol + '.BO']  # unknown suffix, try both
        
        price_timeout = int(self.config.get('data', {}).get('price_timeout_seconds', 5))
        price_retries = int(self.config.get('data', {}).get('price_retries', 1))
        
        for try_symbol in symbols_to_try:
            if not force_refresh and self._is_symbol_in_fail_cache(try_symbol):
                continue
            try:
                ticker = yf.Ticker(try_symbol)
                # Fetch info with timeout to prevent hanging
                info = None
                for attempt in range(max(1, price_retries)):
                    try:
                        info = self._fetch_yfinance_with_timeout(lambda: ticker.info, timeout=price_timeout)
                        break
                    except (TimeoutError, FutureTimeoutError):
                        logger.warning(f"Timeout fetching price info for {try_symbol} (attempt {attempt+1})")
                        continue
                if not info:
                    self._mark_symbol_failed(try_symbol)
                    continue
                price = info.get('regularMarketPrice') or info.get('currentPrice') or info.get('previousClose')
                if price and price > 0:
                    price_float = float(price)
                    # Cache the price
                    with self._price_cache_lock:
                        ts = time.time()
                        self._price_cache[symbol] = (price_float, ts)
                        self._last_price_source[symbol] = 'yfinance_info'
                    
                    # Save to snapshot if snapshot manager is available
                    if self.snapshot_manager and self.snapshot_id:
                        try:
                            query_params = {'symbol': try_symbol, 'source': 'yfinance_info'}
                            self.snapshot_manager.save_price(
                                symbol, price_float, source='yfinance',
                                query_params=query_params,
                                snapshot_id=self.snapshot_id
                            )
                        except Exception as e:
                            logger.warning(f"Failed to save price to snapshot: {e}")
                    return price_float
            except (AttributeError, KeyError, ValueError, TypeError):
                self._mark_symbol_failed(try_symbol)
                continue
        
            # For BSE stocks, info might not have price, try historical data directly
            # This is especially important for BSE stocks where info API often fails
            try:
                # Fetch history with timeout
                hist = None
                for attempt in range(max(1, price_retries)):
                    try:
                        hist = self._fetch_yfinance_with_timeout(
                            ticker.history, timeout=price_timeout, period="5d", interval="1d"
                        )
                        break
                    except (TimeoutError, FutureTimeoutError):
                        logger.warning(f"Timeout fetching price history for {try_symbol} (attempt {attempt+1})")
                        continue
                if not hist.empty and len(hist) > 0:
                    last_price = float(hist['Close'].iloc[-1])
                    if last_price > 0:
                        logger.debug(f"Got price for {try_symbol} from history: {last_price}")
                        # Cache the price
                        with self._price_cache_lock:
                            ts = time.time()
                            self._price_cache[symbol] = (last_price, ts)
                            self._last_price_source[symbol] = 'yfinance_history'
                        
                        # Save to snapshot if snapshot manager is available
                        if self.snapshot_manager and self.snapshot_id:
                            try:
                                query_params = {'symbol': try_symbol, 'source': 'yfinance_history'}
                                self.snapshot_manager.save_price(
                                    symbol, last_price, source='yfinance',
                                    query_params=query_params,
                                    snapshot_id=self.snapshot_id
                                )
                            except Exception as e:
                                logger.warning(f"Failed to save price to snapshot: {e}")
                        return last_price
            except Exception as e:
                logger.debug(f"Failed to get price from history for {try_symbol}: {e}")
                continue
        
        # Fallback to last close from historical data using get_ohlcv
        # This is a second fallback in case direct history call above failed
        try:
            df = self.get_ohlcv(symbol, period="5d")
            if not df.empty and len(df) > 0:
                last_price = float(df['Close'].iloc[-1])
                if last_price > 0:
                    # Cache the price
                    with self._price_cache_lock:
                        ts = time.time()
                        self._price_cache[symbol] = (last_price, ts)
                        self._last_price_source[symbol] = 'ohlcv_fallback'
                    
                    # Save to snapshot if snapshot manager is available
                    if self.snapshot_manager and self.snapshot_id:
                        try:
                            query_params = {'symbol': symbol, 'source': 'get_ohlcv_fallback'}
                            self.snapshot_manager.save_price(
                                symbol, last_price, source='yfinance',
                                query_params=query_params,
                                snapshot_id=self.snapshot_id
                            )
                        except Exception as e:
                            logger.warning(f"Failed to save price to snapshot: {e}")
                    return last_price
        except Exception as e:
            logger.debug(f"Failed to get price from get_ohlcv for {symbol}: {e}")
        
        return 0.0

    def get_last_price_source(self, symbol: str) -> str:
        """Best-effort: where the last price came from (yfinance/moneycontrol/etc.)."""
        try:
            is_valid, normalized_symbol, _ = SymbolValidator.validate_symbol(symbol)
            key = normalized_symbol if is_valid and normalized_symbol else symbol
        except Exception:
            key = symbol
        with self._price_cache_lock:
            return self._last_price_source.get(key, 'unknown')

    def get_fundamentals(self, symbol: str) -> Optional[Dict[str, Any]]:
        """Best-effort fundamentals fetch (supplementary).
        
        Uses the existing FundamentalAnalysis pipeline:
        - Moneycontrol (if enabled)
        - yfinance fallback
        - Screener.in fallback
        
        Returns None if nothing useful could be fetched.
        """
        if symbol.startswith('^'):
            return None
        try:
            from quantdesk.fundamental import FundamentalAnalysis
            fa = FundamentalAnalysis(config=self.config)
            data = fa.analyze(symbol, data_loader=self) or {}
            # Drop empty shells
            if isinstance(data, dict) and len(data) > 0:
                # Remove giant nested fields if any (keep it lightweight)
                return data
            return None
        except Exception as e:
            logger.debug(f"Fundamentals fetch failed for {symbol}: {e}")
            return None

    def get_price_age_seconds(self, symbol: str) -> Optional[float]:
        """Return age of cached price in seconds, or None if not cached."""
        try:
            is_valid, normalized_symbol, _ = SymbolValidator.validate_symbol(symbol)
            key = normalized_symbol if is_valid and normalized_symbol else symbol
        except Exception:
            key = symbol
        with self._price_cache_lock:
            entry = self._price_cache.get(key)
        if not entry:
            return None
        _, ts = entry
        return max(0.0, time.time() - ts)

    def get_health_snapshot(self) -> Dict[str, Any]:
        """Return lightweight health metadata for UI/system status."""
        now = time.time()
        with self._price_cache_lock:
            price_entries = len(self._price_cache)
            ages = [now - ts for _, ts in self._price_cache.values()]
        option_block_remaining = 0
        with self._option_chain_block_lock:
            if self._option_chain_blocked_until:
                option_block_remaining = max(0.0, self._option_chain_blocked_until - now)
        return {
            "price_cache_entries": price_entries,
            "price_age_max_seconds": max(ages) if ages else None,
            "price_age_min_seconds": min(ages) if ages else None,
            "option_chain_block_remaining_sec": option_block_remaining,
            "yf_timeouts": self._yf_timeouts,
            "yf_errors": self._yf_errors,
        }

    # ------------------------------------------------------------------
    # Bhavcopy helpers (existing)
    # ------------------------------------------------------------------
    
    def cleanup_old_cache(self, max_age_hours: int = None, dry_run: bool = False) -> Dict[str, int]:
        """
        Clean up old cache files that are older than specified age.
        
        Args:
            max_age_hours: Maximum age in hours before file is considered old. 
                          If None, uses config value (default: 48 hours)
            dry_run: If True, only report what would be deleted without actually deleting
            
        Returns:
            Dictionary with cleanup statistics: {'deleted': count, 'total_size_mb': size}
        """
        if not self.cache_dir.exists():
            return {'deleted': 0, 'total_size_mb': 0.0}
        
        if max_age_hours is None:
            max_age_hours = self.config['data'].get('cache_max_age_hours', 48)
        
        max_age_seconds = max_age_hours * 3600
        current_time = time.time()
        deleted_count = 0
        total_size = 0
        
        # Clean CSV files (OHLCV data)
        for csv_file in self.cache_dir.glob("*.csv"):
            try:
                file_age = current_time - csv_file.stat().st_mtime
                if file_age > max_age_seconds:
                    file_size = csv_file.stat().st_size
                    if not dry_run:
                        csv_file.unlink()
                        logger.info(f"Deleted old cache file: {csv_file.name} (age: {file_age/3600:.1f} hours)")
                    deleted_count += 1
                    total_size += file_size
            except Exception as e:
                logger.warning(f"Error processing cache file {csv_file}: {e}")
        
        # Clean JSON files (option chain data)
        for json_file in self.cache_dir.glob("option_chain_*.json"):
            try:
                file_age = current_time - json_file.stat().st_mtime
                if file_age > max_age_seconds:
                    file_size = json_file.stat().st_size
                    if not dry_run:
                        json_file.unlink()
                        logger.info(f"Deleted old cache file: {json_file.name} (age: {file_age/3600:.1f} hours)")
                    deleted_count += 1
                    total_size += file_size
            except Exception as e:
                logger.warning(f"Error processing cache file {json_file}: {e}")
        
        total_size_mb = total_size / (1024 * 1024)
        
        if deleted_count > 0:
            action = "Would delete" if dry_run else "Deleted"
            logger.info(f"{action} {deleted_count} old cache files ({total_size_mb:.2f} MB)")
        
        return {
            'deleted': deleted_count,
            'total_size_mb': round(total_size_mb, 2)
        }
    
    def cleanup_after_analysis(self, keep_recent_hours: int = 24):
        """
        Clean up cache files after analysis, keeping only recent ones.
        This can be called after a scan/analysis session to free up space.
        
        Args:
            keep_recent_hours: Keep files newer than this many hours (default: 24)
        """
        return self.cleanup_old_cache(max_age_hours=keep_recent_hours, dry_run=False)


"""Database and Stock Lookup Module"""
# Note: All imports (json, logging, sqlite3, threading, time, datetime, Path, typing, requests)
# are already imported at the top of this file. All classes share the same logger instance.

# Base database with common stocks and indices
BASE_STOCK_DATABASE = {
    "HDFC Bank": {"symbol": "HDFCBANK.NS", "exchange": "NSE"},
    "HDFC Bank Limited": {"symbol": "HDFCBANK.NS", "exchange": "NSE"},
    "Reliance": {"symbol": "RELIANCE.NS", "exchange": "NSE"},
    "Reliance Industries": {"symbol": "RELIANCE.NS", "exchange": "NSE"},
    "Reliance Industries Limited": {"symbol": "RELIANCE.NS", "exchange": "NSE"},
    "TCS": {"symbol": "TCS.NS", "exchange": "NSE"},
    "Tata Consultancy Services": {"symbol": "TCS.NS", "exchange": "NSE"},
    "Infosys": {"symbol": "INFY.NS", "exchange": "NSE"},
    "Infosys Limited": {"symbol": "INFY.NS", "exchange": "NSE"},
    "ICICI Bank": {"symbol": "ICICIBANK.NS", "exchange": "NSE"},
    "ICICI Bank Limited": {"symbol": "ICICIBANK.NS", "exchange": "NSE"},
    "Hindustan Unilever": {"symbol": "HINDUNILVR.NS", "exchange": "NSE"},
    "HUL": {"symbol": "HINDUNILVR.NS", "exchange": "NSE"},
    "State Bank of India": {"symbol": "SBIN.NS", "exchange": "NSE"},
    "SBI": {"symbol": "SBIN.NS", "exchange": "NSE"},
    "Bharti Airtel": {"symbol": "BHARTIARTL.NS", "exchange": "NSE"},
    "Airtel": {"symbol": "BHARTIARTL.NS", "exchange": "NSE"},
    "Kotak Mahindra Bank": {"symbol": "KOTAKBANK.NS", "exchange": "NSE"},
    "Kotak Bank": {"symbol": "KOTAKBANK.NS", "exchange": "NSE"},
    "ITC": {"symbol": "ITC.NS", "exchange": "NSE"},
    "ITC Limited": {"symbol": "ITC.NS", "exchange": "NSE"},
    "Axis Bank": {"symbol": "AXISBANK.NS", "exchange": "NSE"},
    "Bajaj Finance": {"symbol": "BAJFINANCE.NS", "exchange": "NSE"},
    "Larsen & Toubro": {"symbol": "LT.NS", "exchange": "NSE"},
    "L&T": {"symbol": "LT.NS", "exchange": "NSE"},
    "Asian Paints": {"symbol": "ASIANPAINT.NS", "exchange": "NSE"},
    "Maruti Suzuki": {"symbol": "MARUTI.NS", "exchange": "NSE"},
    "Titan": {"symbol": "TITAN.NS", "exchange": "NSE"},
    "Nestle": {"symbol": "NESTLEIND.NS", "exchange": "NSE"},
    "Nestle India": {"symbol": "NESTLEIND.NS", "exchange": "NSE"},
    "UltraTech Cement": {"symbol": "ULTRACEMCO.NS", "exchange": "NSE"},
    "Wipro": {"symbol": "WIPRO.NS", "exchange": "NSE"},
    "Sun Pharma": {"symbol": "SUNPHARMA.NS", "exchange": "NSE"},
    "Sun Pharmaceutical": {"symbol": "SUNPHARMA.NS", "exchange": "NSE"},
    "HCL Technologies": {"symbol": "HCLTECH.NS", "exchange": "NSE"},
    "HCL Tech": {"symbol": "HCLTECH.NS", "exchange": "NSE"},
    "Tech Mahindra": {"symbol": "TECHM.NS", "exchange": "NSE"},
    "NTPC": {"symbol": "NTPC.NS", "exchange": "NSE"},
    "Power Grid": {"symbol": "POWERGRID.NS", "exchange": "NSE"},
    "Coal India": {"symbol": "COALINDIA.NS", "exchange": "NSE"},
    "ONGC": {"symbol": "ONGC.NS", "exchange": "NSE"},
    "Tata Steel": {"symbol": "TATASTEEL.NS", "exchange": "NSE"},
    "JSW Steel": {"symbol": "JSWSTEEL.NS", "exchange": "NSE"},
    "Adani Ports": {"symbol": "ADANIPORTS.NS", "exchange": "NSE"},
    "Adani Enterprises": {"symbol": "ADANIENT.NS", "exchange": "NSE"},
    "Grasim": {"symbol": "GRASIM.NS", "exchange": "NSE"},
    "Mahindra & Mahindra": {"symbol": "M&M.NS", "exchange": "NSE"},
    "M&M": {"symbol": "M&M.NS", "exchange": "NSE"},
    "Tata Motors": {"symbol": "TATAMOTORS.NS", "exchange": "NSE"},
    "Hero Motocorp": {"symbol": "HEROMOTOCO.NS", "exchange": "NSE"},
    "Eicher Motors": {"symbol": "EICHERMOT.NS", "exchange": "NSE"},
    "Bajaj Auto": {"symbol": "BAJAJ-AUTO.NS", "exchange": "NSE"},
    "Britannia": {"symbol": "BRITANNIA.NS", "exchange": "NSE"},
    "Dabur": {"symbol": "DABUR.NS", "exchange": "NSE"},
    "Godrej Consumer": {"symbol": "GODREJCP.NS", "exchange": "NSE"},
    "Cipla": {"symbol": "CIPLA.NS", "exchange": "NSE"},
    "Dr Reddy's": {"symbol": "DRREDDY.NS", "exchange": "NSE"},
    "Dr Reddys": {"symbol": "DRREDDY.NS", "exchange": "NSE"},
    "Lupin": {"symbol": "LUPIN.NS", "exchange": "NSE"},
    "Divis Labs": {"symbol": "DIVISLAB.NS", "exchange": "NSE"},
    "Zomato": {"symbol": "ZOMATO.NS", "exchange": "NSE"},
    "Paytm": {"symbol": "PAYTM.NS", "exchange": "NSE"},
    "Nykaa": {"symbol": "FSN-E.NS", "exchange": "NSE"},
    "Policybazaar": {"symbol": "PB Fintech.NS", "exchange": "NSE"},
    "Nifty 50": {"symbol": "^NSEI", "exchange": "NSE"},
    "Nifty Bank": {"symbol": "^NSEBANK", "exchange": "NSE"},
    "Bank Nifty": {"symbol": "^NSEBANK", "exchange": "NSE"},
    "Nifty 500": {"symbol": "^NSE500", "exchange": "NSE"},
    "Nifty IT": {"symbol": "^CNXIT", "exchange": "NSE"},
    "Nifty Pharma": {"symbol": "^CNXPHARMA", "exchange": "NSE"},
    "Nifty FMCG": {"symbol": "^CNXFMCG", "exchange": "NSE"},
    "Nifty Auto": {"symbol": "^CNXAUTO", "exchange": "NSE"},
    "Nifty Metal": {"symbol": "^CNXMETAL", "exchange": "NSE"},
    "Nifty Energy": {"symbol": "^CNXENERGY", "exchange": "NSE"},
    "Nifty Realty": {"symbol": "^CNXREALTY", "exchange": "NSE"},
    "Nifty PSU Bank": {"symbol": "^CNXPSUBANK", "exchange": "NSE"},
    "Nifty Private Bank": {"symbol": "^CNXPVTBNK", "exchange": "NSE"},
    "Nifty Midcap 50": {"symbol": "^NSE100", "exchange": "NSE"},
    "Nifty Next 50": {"symbol": "^NSE100", "exchange": "NSE"},
    "Sensex": {"symbol": "^BSESN", "exchange": "BSE"},
    "BSE Sensex": {"symbol": "^BSESN", "exchange": "BSE"},
}


class Database:
    """SQLite database manager for storing signals and data"""
    
    def __init__(self, db_path: str = "quantdesk.db"):
        self.db_path = db_path
        self._init_db()
    
    def _init_db(self):
        """Initialize database tables with optimizations"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            
            # Optimize SQLite settings for better performance
            cursor.execute('PRAGMA journal_mode=WAL')  # Write-Ahead Logging for better concurrency
            cursor.execute('PRAGMA synchronous=NORMAL')  # Faster than FULL, still safe
            cursor.execute('PRAGMA cache_size=10000')  # 10MB cache (10000 pages × 1KB)
            cursor.execute('PRAGMA temp_store=MEMORY')  # Use memory for temp tables
            cursor.execute('PRAGMA foreign_keys=ON')  # Enable foreign key constraints
            
            # Signals table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS signals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    tech_score REAL,
                    options_score REAL,
                    composite_score REAL,
                    action TEXT,
                    current_price REAL,
                    stop_loss REAL,
                    target REAL,
                    reasons TEXT,
                    UNIQUE(timestamp, symbol)
                )
            ''')
            
            # Option chain snapshots
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS option_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    data TEXT,
                    UNIQUE(timestamp, symbol)
                )
            ''')
            
            # Backtest results
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS backtests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    strategy_name TEXT,
                    total_return REAL,
                    cagr REAL,
                    sharpe_ratio REAL,
                    max_drawdown REAL,
                    win_rate REAL,
                    results TEXT
                )
            ''')
            
            # Stocks table for fast search (NSE and BSE) - Comprehensive data storage
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS stocks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    exchange TEXT NOT NULL,
                    isin TEXT,
                    sector TEXT,
                    industry TEXT,
                    -- Market Data
                    market_cap REAL,
                    current_price REAL,
                    day_high REAL,
                    day_low REAL,
                    open_price REAL,
                    previous_close REAL,
                    volume BIGINT,
                    avg_volume BIGINT,
                    -- 52 Week Data
                    week_52_high REAL,
                    week_52_low REAL,
                    -- Valuation Ratios
                    pe_ratio REAL,
                    forward_pe REAL,
                    peg_ratio REAL,
                    price_to_book REAL,
                    price_to_sales REAL,
                    ev_to_ebitda REAL,
                    ev_to_revenue REAL,
                    -- Profitability
                    roe REAL,
                    roa REAL,
                    profit_margin REAL,
                    operating_margin REAL,
                    gross_margin REAL,
                    ebitda_margin REAL,
                    -- Growth
                    revenue_growth REAL,
                    earnings_growth REAL,
                    earnings_quarterly_growth REAL,
                    -- Financial Health
                    debt_to_equity REAL,
                    current_ratio REAL,
                    quick_ratio REAL,
                    cash_per_share REAL,
                    book_value REAL,
                    -- Dividends
                    dividend_yield REAL,
                    payout_ratio REAL,
                    -- Market Info
                    enterprise_value REAL,
                    shares_outstanding BIGINT,
                    float_shares BIGINT,
                    -- Company Info
                    country TEXT,
                    currency TEXT,
                    website TEXT,
                    -- Metadata
                    last_updated TEXT NOT NULL,
                    data_source TEXT,
                    -- Symbol lifecycle
                    is_active INTEGER DEFAULT 1,
                    last_seen TEXT,
                    UNIQUE(symbol, exchange)
                )
            ''')

            # Symbol rename / alias mapping (old symbol -> new symbol)
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS stock_symbol_aliases (
                    old_symbol TEXT PRIMARY KEY,
                    new_symbol TEXT NOT NULL,
                    isin TEXT,
                    reason TEXT,
                    updated_at TEXT NOT NULL
                )
            ''')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_symbol_aliases_new_symbol ON stock_symbol_aliases(new_symbol)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_symbol_aliases_isin ON stock_symbol_aliases(isin)')
            
            # Migrate existing table to add new columns if they don't exist
            self._migrate_stocks_table(cursor)
            
            # Create indexes for frequently queried columns
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_signals_symbol ON signals(symbol)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_signals_timestamp ON signals(timestamp)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_signals_composite_score ON signals(composite_score)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_option_snapshots_symbol ON option_snapshots(symbol)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_option_snapshots_timestamp ON option_snapshots(timestamp)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_backtests_symbol ON backtests(symbol)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_backtests_timestamp ON backtests(timestamp)')
            
            # Indexes for stocks table (critical for fast search)
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_stocks_name ON stocks(name)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_stocks_symbol ON stocks(symbol)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_stocks_exchange ON stocks(exchange)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_stocks_name_lower ON stocks(LOWER(name))')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_stocks_name_search ON stocks(name COLLATE NOCASE)')
            
            conn.commit()
    
    def _migrate_stocks_table(self, cursor):
        """Add new columns to existing stocks table if they don't exist"""
        new_columns = [
            ('market_cap', 'REAL'),
            ('current_price', 'REAL'),
            ('day_high', 'REAL'),
            ('day_low', 'REAL'),
            ('open_price', 'REAL'),
            ('previous_close', 'REAL'),
            ('volume', 'BIGINT'),
            ('avg_volume', 'BIGINT'),
            ('week_52_high', 'REAL'),
            ('week_52_low', 'REAL'),
            ('pe_ratio', 'REAL'),
            ('forward_pe', 'REAL'),
            ('peg_ratio', 'REAL'),
            ('price_to_book', 'REAL'),
            ('price_to_sales', 'REAL'),
            ('ev_to_ebitda', 'REAL'),
            ('ev_to_revenue', 'REAL'),
            ('roe', 'REAL'),
            ('roa', 'REAL'),
            ('profit_margin', 'REAL'),
            ('operating_margin', 'REAL'),
            ('gross_margin', 'REAL'),
            ('ebitda_margin', 'REAL'),
            ('revenue_growth', 'REAL'),
            ('earnings_growth', 'REAL'),
            ('earnings_quarterly_growth', 'REAL'),
            ('debt_to_equity', 'REAL'),
            ('current_ratio', 'REAL'),
            ('quick_ratio', 'REAL'),
            ('cash_per_share', 'REAL'),
            ('book_value', 'REAL'),
            ('dividend_yield', 'REAL'),
            ('payout_ratio', 'REAL'),
            ('enterprise_value', 'REAL'),
            ('shares_outstanding', 'BIGINT'),
            ('float_shares', 'BIGINT'),
            ('country', 'TEXT'),
            ('currency', 'TEXT'),
            ('website', 'TEXT'),
            ('data_source', 'TEXT'),
            ('is_active', 'INTEGER DEFAULT 1'),
            ('last_seen', 'TEXT'),
        ]
        
        for column_name, column_type in new_columns:
            try:
                cursor.execute(f'ALTER TABLE stocks ADD COLUMN {column_name} {column_type}')
                logger.debug(f"Added column {column_name} to stocks table")
            except sqlite3.OperationalError:
                # Column already exists, skip
                pass

    # ------------------------------------------------------------------
    # Symbol lifecycle + alias mapping helpers
    # ------------------------------------------------------------------
    def upsert_symbol_aliases(self, aliases: List[Dict[str, Any]]) -> int:
        """Insert/update alias mappings. Returns number of aliases written."""
        if not aliases:
            return 0
        now = datetime.now().isoformat()
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                rows = []
                for a in aliases:
                    old_symbol = a.get('old_symbol')
                    new_symbol = a.get('new_symbol')
                    if not old_symbol or not new_symbol or old_symbol == new_symbol:
                        continue
                    rows.append(
                        (
                            str(old_symbol),
                            str(new_symbol),
                            a.get('isin'),
                            a.get('reason'),
                            now,
                        )
                    )
                if not rows:
                    return 0
                cursor.executemany(
                    '''
                    INSERT OR REPLACE INTO stock_symbol_aliases
                    (old_symbol, new_symbol, isin, reason, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ''',
                    rows,
                )
                conn.commit()
                return len(rows)
        except Exception as e:
            logger.warning(f"Error upserting symbol aliases: {e}")
            return 0

    def get_symbol_alias_map(self) -> Dict[str, str]:
        """Return alias mapping old_symbol -> new_symbol."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT old_symbol, new_symbol FROM stock_symbol_aliases")
                return {r[0]: r[1] for r in cursor.fetchall() if r and r[0] and r[1]}
        except Exception:
            return {}

    def resolve_symbol(self, symbol: str, max_hops: int = 5) -> str:
        """Resolve symbol through alias table (handles chains)."""
        if not symbol:
            return symbol
        current = symbol
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                for _ in range(max_hops):
                    cursor.execute(
                        "SELECT new_symbol FROM stock_symbol_aliases WHERE old_symbol = ?",
                        (current,),
                    )
                    row = cursor.fetchone()
                    if not row or not row[0] or row[0] == current:
                        break
                    current = row[0]
        except Exception:
            return symbol
        return current

    def apply_aliases_to_portfolio(self, alias_map: Dict[str, str]) -> Dict[str, int]:
        """Update portfolio tables to use new symbols. Returns counts."""
        out = {"portfolio_stocks_updated": 0, "portfolio_options_updated": 0}
        if not alias_map:
            return out
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                for old, new in alias_map.items():
                    if not old or not new or old == new:
                        continue
                    try:
                        cursor.execute(
                            "UPDATE portfolio_stocks SET symbol = ? WHERE symbol = ?",
                            (new, old),
                        )
                        out["portfolio_stocks_updated"] += cursor.rowcount or 0
                    except sqlite3.OperationalError:
                        pass
                    try:
                        cursor.execute(
                            "UPDATE portfolio_options SET underlying_symbol = ? WHERE underlying_symbol = ?",
                            (new, old),
                        )
                        out["portfolio_options_updated"] += cursor.rowcount or 0
                    except sqlite3.OperationalError:
                        pass
                conn.commit()
        except Exception as e:
            logger.debug(f"Error applying aliases to portfolio: {e}")
        return out

    def sync_stock_lifecycle_and_aliases(self, stocks_list: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Mark delisted/inactive entries and detect symbol renames (via ISIN) after a stock master refresh.
        Returns summary stats.
        """
        now = datetime.now().isoformat()
        summary: Dict[str, Any] = {
            "seen": 0,
            "made_inactive": 0,
            "aliases_added": 0,
            "portfolio_stocks_updated": 0,
            "portfolio_options_updated": 0,
        }
        if not stocks_list:
            return summary

        # Build normalized rows for temp table
        rows = []
        for s in stocks_list:
            sym = s.get("symbol")
            exch = s.get("exchange")
            if not sym or not exch:
                continue
            isin = s.get("isin")
            name = s.get("name")
            rows.append((str(sym), str(exch), str(isin) if isin else None, str(name) if name else None))

        if not rows:
            return summary

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("DROP TABLE IF EXISTS tmp_new_stocks")
                cursor.execute(
                    "CREATE TEMP TABLE tmp_new_stocks (symbol TEXT, exchange TEXT, isin TEXT, name TEXT)"
                )
                cursor.executemany(
                    "INSERT INTO tmp_new_stocks(symbol, exchange, isin, name) VALUES (?, ?, ?, ?)",
                    rows,
                )
                summary["seen"] = len(rows)

                # Capture current actives for delta
                try:
                    cursor.execute("SELECT COUNT(*) FROM stocks WHERE is_active = 1")
                    active_before = int(cursor.fetchone()[0] or 0)
                except Exception:
                    active_before = 0

                # Mark seen as active + update last_seen
                cursor.execute(
                    """
                    UPDATE stocks
                    SET is_active = 1,
                        last_seen = ?
                    WHERE EXISTS (
                        SELECT 1 FROM tmp_new_stocks t
                        WHERE t.symbol = stocks.symbol AND t.exchange = stocks.exchange
                    )
                    """,
                    (now,),
                )

                # Mark not-seen as inactive
                cursor.execute(
                    """
                    UPDATE stocks
                    SET is_active = 0
                    WHERE NOT EXISTS (
                        SELECT 1 FROM tmp_new_stocks t
                        WHERE t.symbol = stocks.symbol AND t.exchange = stocks.exchange
                    )
                    """,
                )

                # Count inactive delta
                try:
                    cursor.execute("SELECT COUNT(*) FROM stocks WHERE is_active = 1")
                    active_after = int(cursor.fetchone()[0] or 0)
                    summary["made_inactive"] = max(0, active_before - active_after)
                except Exception:
                    pass

                # Detect renames by ISIN (same exchange)
                cursor.execute(
                    """
                    SELECT s.symbol AS old_symbol, t.symbol AS new_symbol, t.isin AS isin, s.exchange AS exchange
                    FROM stocks s
                    JOIN tmp_new_stocks t
                      ON s.isin = t.isin
                     AND s.isin IS NOT NULL
                     AND s.isin != ''
                     AND s.exchange = t.exchange
                    WHERE s.symbol != t.symbol
                    """,
                )
                rename_rows = cursor.fetchall() or []
                aliases: List[Dict[str, Any]] = []
                for old_symbol, new_symbol, isin, exchange in rename_rows:
                    aliases.append(
                        {
                            "old_symbol": old_symbol,
                            "new_symbol": new_symbol,
                            "isin": isin,
                            "reason": f"Detected rename via ISIN on {exchange}",
                        }
                    )
                aliases_added = 0
                if aliases:
                    aliases_added = self.upsert_symbol_aliases(aliases)
                summary["aliases_added"] = aliases_added

                # Apply to portfolio immediately
                alias_map = self.get_symbol_alias_map()
                port_counts = self.apply_aliases_to_portfolio(alias_map)
                summary.update(port_counts)

                conn.commit()
        except Exception as e:
            logger.warning(f"Error syncing stock lifecycle/aliases: {e}")

        return summary
    
    def save_signal(self, signal: Dict) -> None:
        """
        Save a signal to database
        
        Args:
            signal: Signal dictionary with keys: symbol, tech_score, options_score, etc.
            
        Raises:
            DatabaseError: If database operation fails
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                # Optimize connection settings
                conn.execute('PRAGMA synchronous=NORMAL')
                conn.execute('PRAGMA journal_mode=WAL')
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT OR REPLACE INTO signals 
                    (timestamp, symbol, tech_score, options_score, composite_score, 
                     action, current_price, stop_loss, target, reasons)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    datetime.now().isoformat(),
                    signal.get('symbol', ''),
                    signal.get('tech_score', 0),
                    signal.get('options_score', 0),
                    signal.get('composite_score', signal.get('composite_score_abs', 0)),
                    signal.get('action', 'NEUTRAL'),
                    signal.get('current_price', 0),
                    signal.get('stop_loss', 0),
                    signal.get('target', 0),
                    json.dumps({
                        'tech_reasons': signal.get('tech_reasons', []),
                        'options_reasons': signal.get('options_reasons', [])
                    })
                ))
                
                conn.commit()
        except (sqlite3.Error, sqlite3.OperationalError, sqlite3.DatabaseError) as e:
            logger.exception(f"Database error saving signal: {e}")
            raise DatabaseError(f"Failed to save signal to database: {e}") from e
        except Exception as e:
            logger.exception(f"Unexpected error saving signal: {e}")
            raise DatabaseError(f"Unexpected error saving signal: {e}") from e
    
    def save_signals_batch(self, signals: List[Dict]) -> None:
        """
        Save multiple signals to database in a single transaction (much faster)
        
        Args:
            signals: List of signal dictionaries
            
        Raises:
            DatabaseError: If database operation fails
        """
        if not signals:
            return
        
        try:
            with sqlite3.connect(self.db_path) as conn:
                # Optimize connection settings
                conn.execute('PRAGMA synchronous=NORMAL')
                conn.execute('PRAGMA journal_mode=WAL')
                cursor = conn.cursor()
                
                # Prepare data for batch insert
                now = datetime.now().isoformat()
                data = []
                for signal in signals:
                    data.append((
                        now,
                        signal.get('symbol', ''),
                        signal.get('tech_score', 0),
                        signal.get('options_score', 0),
                        signal.get('composite_score', signal.get('composite_score_abs', 0)),
                        signal.get('action', 'NEUTRAL'),
                        signal.get('current_price', 0),
                        signal.get('stop_loss', 0),
                        signal.get('target', 0),
                        json.dumps({
                            'tech_reasons': signal.get('tech_reasons', []),
                            'options_reasons': signal.get('options_reasons', []),
                            'simple_explanation': signal.get('simple_explanation', ''),
                            'detailed_explanation': signal.get('detailed_explanation', '')
                        })
                    ))
                
                # Batch insert using executemany (much faster)
                cursor.executemany('''
                    INSERT OR REPLACE INTO signals 
                    (timestamp, symbol, tech_score, options_score, composite_score, 
                     action, current_price, stop_loss, target, reasons)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', data)
                
                conn.commit()
        except (sqlite3.Error, sqlite3.OperationalError, sqlite3.DatabaseError) as e:
            logger.exception(f"Database error saving signals batch: {e}")
            raise DatabaseError(f"Failed to save signals batch: {e}") from e
        except Exception as e:
            logger.exception(f"Unexpected error saving signals batch: {e}")
            raise DatabaseError(f"Unexpected error saving signals batch: {e}") from e
    
    def get_recent_signals(self, limit: int = 100) -> List[Dict]:
        """
        Get recent signals from database
        
        Args:
            limit: Maximum number of signals to return (default: 100)
            
        Returns:
            List of signal dictionaries, ordered by timestamp (newest first)
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    SELECT * FROM signals 
                    ORDER BY timestamp DESC 
                    LIMIT ?
                ''', (limit,))
                
                rows = cursor.fetchall()
                columns = [desc[0] for desc in cursor.description]
                
                signals = []
                for row in rows:
                    signal = dict(zip(columns, row))
                    try:
                        signal['reasons'] = json.loads(signal.get('reasons', '{}'))
                    except (json.JSONDecodeError, TypeError):
                        signal['reasons'] = {}
                    signals.append(signal)
                
                return signals
        except (sqlite3.Error, sqlite3.OperationalError, sqlite3.DatabaseError) as e:
            logger.exception(f"Database error getting recent signals: {e}")
            return []
        except (json.JSONDecodeError, TypeError) as e:
            logger.warning(f"Error parsing signal reasons JSON: {e}")
            return signals  # Return what we have so far
        except Exception as e:
            logger.exception(f"Unexpected error getting recent signals: {e}")
            return []
    
    def save_backtest(self, symbol: str, strategy_name: str, results: Dict) -> None:
        """
        Save backtest results to database
        
        Args:
            symbol: Stock symbol
            strategy_name: Name of the strategy
            results: Dictionary containing backtest results
            
        Raises:
            DatabaseError: If database operation fails
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                cursor.execute('''
                    INSERT INTO backtests 
                    (timestamp, symbol, strategy_name, total_return, cagr, 
                     sharpe_ratio, max_drawdown, win_rate, results)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    datetime.now().isoformat(),
                    symbol,
                    strategy_name,
                    results.get('total_return'),
                    results.get('cagr'),
                    results.get('sharpe_ratio') or results.get('sharpe'),
                    results.get('max_drawdown'),
                    results.get('win_rate'),
                    json.dumps(results)
                ))
                
                conn.commit()
        except (sqlite3.Error, sqlite3.OperationalError, sqlite3.DatabaseError) as e:
            logger.exception(f"Database error saving backtest: {e}")
            raise DatabaseError(f"Failed to save backtest results: {e}") from e
        except (json.JSONEncodeError, TypeError) as e:
            logger.exception(f"Error serializing backtest results: {e}")
            raise DatabaseError(f"Failed to serialize backtest results: {e}") from e
        except Exception as e:
            logger.exception(f"Unexpected error saving backtest: {e}")
            raise DatabaseError(f"Unexpected error saving backtest: {e}") from e
    
    def get_backtest_results(self, limit: int = 100, symbol: Optional[str] = None) -> List[Dict]:
        """
        Get recent backtest results from database
        
        Args:
            limit: Maximum number of results to return (default: 100)
            symbol: Optional symbol to filter by
            
        Returns:
            List of backtest result dictionaries, ordered by timestamp (newest first)
        """
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                if symbol:
                    cursor.execute('''
                        SELECT * FROM backtests 
                        WHERE symbol = ?
                        ORDER BY timestamp DESC 
                        LIMIT ?
                    ''', (symbol, limit))
                else:
                    cursor.execute('''
                        SELECT * FROM backtests 
                        ORDER BY timestamp DESC 
                        LIMIT ?
                    ''', (limit,))
                
                rows = cursor.fetchall()
                columns = [desc[0] for desc in cursor.description]
                
                results = []
                for row in rows:
                    result = dict(zip(columns, row))
                    # Parse JSON results if present
                    if result.get('results'):
                        try:
                            result['results'] = json.loads(result['results'])
                        except (json.JSONDecodeError, TypeError):
                            pass
                    results.append(result)
                
                return results
        except Exception as e:
            logger.error(f"Error getting backtest results: {e}")
            return []
    
    def save_backtest_result(self, result: Dict):
        """Save backtest result (alias for save_backtest for compatibility)"""
        symbol = result.get('symbol', '')
        strategy_name = result.get('strategy', result.get('strategy_name', 'Unknown'))
        results = result.copy()
        # Remove non-result fields
        results.pop('symbol', None)
        results.pop('strategy', None)
        results.pop('strategy_name', None)
        
        self.save_backtest(symbol, strategy_name, results)
    
    def clear_all_signals(self) -> int:
        """Clear all signals from database"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Get count before deletion
                cursor.execute('SELECT COUNT(*) FROM signals')
                count = cursor.fetchone()[0]
                
                # Delete all signals
                cursor.execute('DELETE FROM signals')
                
                conn.commit()
                return count
        except Exception as e:
            logger.error(f"Error clearing all signals: {e}")
            return 0
    
    def clear_old_signals(self, days: int = 30) -> int:
        """Clear signals older than specified days"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                
                # Calculate cutoff date
                cutoff_date = (datetime.now() - timedelta(days=days)).isoformat()
                
                # Get count before deletion
                cursor.execute('SELECT COUNT(*) FROM signals WHERE timestamp < ?', (cutoff_date,))
                count = cursor.fetchone()[0]
                
                # Delete old signals
                cursor.execute('DELETE FROM signals WHERE timestamp < ?', (cutoff_date,))
                
                conn.commit()
                return count
        except Exception as e:
            logger.error(f"Error clearing old signals: {e}")
            return 0
    
    def save_stocks_batch(self, stocks: List[Dict]) -> None:
        """
        Save multiple stocks to database in batch (much faster)
        
        Args:
            stocks: List of stock dictionaries with all available fields
        """
        if not stocks:
            return
        
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute('PRAGMA synchronous=NORMAL')
                conn.execute('PRAGMA journal_mode=WAL')
                cursor = conn.cursor()
                
                now = datetime.now().isoformat()
                data = []
                for stock in stocks:
                    data.append((
                        stock.get('name', ''),
                        stock.get('symbol', ''),
                        stock.get('exchange', ''),
                        stock.get('isin'),
                        stock.get('sector'),
                        stock.get('industry'),
                        stock.get('market_cap'),
                        stock.get('current_price'),
                        stock.get('day_high'),
                        stock.get('day_low'),
                        stock.get('open_price'),
                        stock.get('previous_close'),
                        stock.get('volume'),
                        stock.get('avg_volume'),
                        stock.get('week_52_high'),
                        stock.get('week_52_low'),
                        stock.get('pe_ratio'),
                        stock.get('forward_pe'),
                        stock.get('peg_ratio'),
                        stock.get('price_to_book'),
                        stock.get('price_to_sales'),
                        stock.get('ev_to_ebitda'),
                        stock.get('ev_to_revenue'),
                        stock.get('roe'),
                        stock.get('roa'),
                        stock.get('profit_margin'),
                        stock.get('operating_margin'),
                        stock.get('gross_margin'),
                        stock.get('ebitda_margin'),
                        stock.get('revenue_growth'),
                        stock.get('earnings_growth'),
                        stock.get('earnings_quarterly_growth'),
                        stock.get('debt_to_equity'),
                        stock.get('current_ratio'),
                        stock.get('quick_ratio'),
                        stock.get('cash_per_share'),
                        stock.get('book_value'),
                        stock.get('dividend_yield'),
                        stock.get('payout_ratio'),
                        stock.get('enterprise_value'),
                        stock.get('shares_outstanding'),
                        stock.get('float_shares'),
                        stock.get('country'),
                        stock.get('currency'),
                        stock.get('website'),
                        now,
                        stock.get('data_source', 'nse_api')
                    ))
                
                cursor.executemany('''
                    INSERT OR REPLACE INTO stocks 
                    (name, symbol, exchange, isin, sector, industry,
                     market_cap, current_price, day_high, day_low, open_price, previous_close,
                     volume, avg_volume, week_52_high, week_52_low,
                     pe_ratio, forward_pe, peg_ratio, price_to_book, price_to_sales,
                     ev_to_ebitda, ev_to_revenue,
                     roe, roa, profit_margin, operating_margin, gross_margin, ebitda_margin,
                     revenue_growth, earnings_growth, earnings_quarterly_growth,
                     debt_to_equity, current_ratio, quick_ratio, cash_per_share, book_value,
                     dividend_yield, payout_ratio,
                     enterprise_value, shares_outstanding, float_shares,
                     country, currency, website,
                     last_updated, data_source)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 
                            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 
                            ?, ?, ?, ?, ?)
                ''', data)
                
                conn.commit()
        except Exception as e:
            logger.error(f"Error saving stocks batch: {e}")
            raise DatabaseError(f"Failed to save stocks batch: {e}") from e
    
    def get_stocks_count(self) -> int:
        """Get total number of stocks in database"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT COUNT(*) FROM stocks')
                return cursor.fetchone()[0]
        except Exception:
            return 0
    
    def get_stocks_last_updated(self) -> Optional[str]:
        """Get last update timestamp for stocks"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT MAX(last_updated) FROM stocks')
                result = cursor.fetchone()[0]
                return result
        except Exception:
            return None
    
    def clear_all_stocks(self) -> int:
        """Clear all stocks from database"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute('SELECT COUNT(*) FROM stocks')
                count = cursor.fetchone()[0]
                cursor.execute('DELETE FROM stocks')
                conn.commit()
                return count
        except Exception as e:
            logger.error(f"Error clearing stocks: {e}")
            return 0


class StockLookup:
    """Lookup stock symbols by company name with dynamic NSE/BSE stock fetching using SQLite"""
    
    def __init__(
        self,
        data_dir: Optional[str] = None,
        config: Optional[Dict] = None,
        db: Optional[Database] = None,
        migrate_on_init: bool = True,
        auto_update_on_init: bool = True,
    ):
        # Use config or environment variable for data directory
        if data_dir is None:
            if config and 'data' in config and 'cache_dir' in config['data']:
                data_dir = config['data']['cache_dir']
            else:
                import os
                data_dir = os.getenv('QUANTDESK_DATA_DIR', 'data')
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(exist_ok=True)
        self.db_file = self.data_dir / "nse_stocks.json"  # Keep for backup/migration
        
        # Use provided database or create new one
        if db is None:
            # Use same database file as main Database class
            db_path = config.get('database_path', 'quantdesk.db') if config else 'quantdesk.db'
            self.db = Database(db_path)
        else:
            self.db = db
        
        # Load exchange preference from config
        self.config = config or {}
        exchange_pref = self.config.get('exchange_preference', {})
        self.primary_exchange = exchange_pref.get('primary', 'NSE').upper()  # NSE or BSE
        self.show_both = exchange_pref.get('show_both_when_available', False)
        
        # Migrate from JSON to SQLite if needed (can be deferred for faster GUI startup)
        if migrate_on_init:
            self._migrate_from_json()
        
        # Auto-update if enabled and database is older than configured days (can be deferred for faster GUI startup)
        if auto_update_on_init:
            stock_db_config = self.config.get('stock_database', {})
            auto_update_enabled = stock_db_config.get('auto_update_on_startup', True)
            auto_update_days = stock_db_config.get('auto_update_days', 7)
            
            if auto_update_enabled and self._should_update(days=auto_update_days):
                try:
                    include_bse = stock_db_config.get('include_bse_on_auto_update', False)
                    self.update_database(background=True, include_bse=include_bse)
                except Exception:
                    pass  # Fail silently, use existing database
    
    def _migrate_from_json(self):
        """Migrate stock data from JSON to SQLite if JSON exists and SQLite is empty"""
        try:
            # Check if SQLite has stocks
            stock_count = self.db.get_stocks_count()
            if stock_count > 0:
                logger.debug(f"SQLite already has {stock_count} stocks, skipping migration")
                return
            
            # Check if JSON file exists
            if not self.db_file.exists():
                logger.debug("No JSON file found, skipping migration")
                return
            
            logger.info("Migrating stock data from JSON to SQLite...")
            
            # Load from JSON
            with open(self.db_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                stocks_dict = {}
                if 'stocks' in data:
                    stocks_dict = data['stocks']
                elif isinstance(data, dict):
                    stocks_dict = data
                
                # Merge with base database
                stocks_dict.update(BASE_STOCK_DATABASE)
            
            # Convert to list format for batch insert
            stocks_list = []
            for name, info in stocks_dict.items():
                if isinstance(info, dict):
                    stocks_list.append({
                        'name': name,
                        'symbol': info.get('symbol', ''),
                        'exchange': info.get('exchange', 'NSE'),
                        'isin': info.get('isin'),
                        'sector': info.get('sector'),
                        'industry': info.get('industry')
                    })
            
            # Save to SQLite
            if stocks_list:
                self.db.save_stocks_batch(stocks_list)
                logger.info(f"Migrated {len(stocks_list)} stocks from JSON to SQLite")
        except Exception as e:
            logger.warning(f"Error migrating from JSON: {e}")
    
    def _should_update(self, days: int = 7) -> bool:
        """Check if database should be updated (older than specified days)"""
        last_updated = self.db.get_stocks_last_updated()
        if not last_updated:
            return True
        
        try:
            update_time = datetime.fromisoformat(last_updated)
            return datetime.now() - update_time > timedelta(days=days)
        except Exception:
            return True
    
    def is_database_fresh(self, max_age_minutes: int = 5) -> bool:
        """Check if database was updated within the last N minutes"""
        last_updated = self.db.get_stocks_last_updated()
        if not last_updated:
            return False
        
        try:
            update_time = datetime.fromisoformat(last_updated)
            age_minutes = (datetime.now() - update_time).total_seconds() / 60
            return age_minutes <= max_age_minutes
        except Exception:
            return False
    
    def ensure_database_fresh(self, max_age_minutes: int = 5, include_bse: bool = False, 
                              wait_for_completion: bool = False) -> bool:
        """Ensure database is updated within last N minutes, update if needed
        
        Args:
            max_age_minutes: Maximum age in minutes before update is needed
            include_bse: Whether to include BSE stocks in update
            wait_for_completion: If True, wait for update to complete. If False, update in background.
        
        Returns:
            True if database is fresh or update started successfully
        """
        if self.is_database_fresh(max_age_minutes):
            logger.debug(f"Stock database is fresh (updated within last {max_age_minutes} minutes)")
            return True
        
        logger.info(f"Stock database is older than {max_age_minutes} minutes. Updating...")
        
        if wait_for_completion:
            # Update synchronously
            return self.update_database(background=False, include_bse=include_bse)
        else:
            # Update in background
            self.update_database(background=True, include_bse=include_bse)
            return True
    
    def _save_database_json(self, stocks_dict: Optional[Dict] = None):
        """Save stock database to JSON file as backup"""
        try:
            if stocks_dict is None:
                # Load from SQLite to save as JSON backup
                stocks_list = self.get_all_stocks()
                stocks_dict = {}
                for stock in stocks_list:
                    stocks_dict[stock['name']] = {
                        'symbol': stock['symbol'],
                        'exchange': stock['exchange'],
                        'isin': stock.get('isin'),
                        'sector': stock.get('sector'),
                        'industry': stock.get('industry')
                    }
            
            data = {
                'last_updated': datetime.now().isoformat(),
                'stocks': stocks_dict
            }
            with open(self.db_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.warning(f"Could not save stock database to JSON: {e}")
    
    def _extract_stock_data_from_nse_item(self, item: Dict) -> Dict:
        """Extract all available data from NSE API response item"""
        symbol = item.get('symbol', '') or item.get('SYMBOL', '')
        if not symbol:
            return {}
        
        meta = item.get('meta', {})
        company_name = (meta.get('companyName', '') or 
                       item.get('companyName', '') or 
                       item.get('identifier', '') or
                       item.get('name', ''))
        
        stock_data = {
            'symbol': f"{symbol}.NS",
            'exchange': 'NSE',
            'name': company_name.strip() if company_name else symbol,
            'isin': meta.get('isin') or item.get('isin'),
            'sector': meta.get('industry') or item.get('sector') or item.get('industry'),
            'industry': meta.get('industry') or item.get('industry'),
            # Market data from NSE API
            'current_price': self._safe_float(item.get('lastPrice') or item.get('last_price') or item.get('ltp')),
            'open_price': self._safe_float(item.get('open') or item.get('openPrice')),
            'day_high': self._safe_float(item.get('high') or item.get('intraDayHighLow', {}).get('max')),
            'day_low': self._safe_float(item.get('low') or item.get('intraDayHighLow', {}).get('min')),
            'previous_close': self._safe_float(item.get('previousClose') or item.get('prevClose')),
            'volume': self._safe_int(item.get('totalTradedVolume') or item.get('volume')),
            'avg_volume': self._safe_int(item.get('averagePrice') or item.get('avgVolume')),
            'week_52_high': self._safe_float(item.get('yearHigh') or item.get('52WeekHigh')),
            'week_52_low': self._safe_float(item.get('yearLow') or item.get('52WeekLow')),
            'data_source': 'nse_api'
        }
        
        return stock_data
    
    def _safe_float(self, value) -> Optional[float]:
        """Safely convert value to float"""
        if value is None:
            return None
        try:
            if isinstance(value, str):
                value = value.replace(',', '').strip()
            return float(value)
        except (ValueError, TypeError):
            return None
    
    def _safe_int(self, value) -> Optional[int]:
        """Safely convert value to int"""
        if value is None:
            return None
        try:
            if isinstance(value, str):
                value = value.replace(',', '').strip()
            return int(float(value))
        except (ValueError, TypeError):
            return None
    
    def _fetch_financial_data_from_yfinance(self, symbol: str) -> Dict:
        """Fetch comprehensive financial data from yfinance for a stock"""
        try:
            ticker = yf.Ticker(symbol)
            info = ticker.info
            
            if not info or 'symbol' not in info:
                return {}
            
            return {
                'market_cap': info.get('marketCap'),
                'pe_ratio': info.get('trailingPE'),
                'forward_pe': info.get('forwardPE'),
                'peg_ratio': info.get('pegRatio'),
                'price_to_book': info.get('priceToBook'),
                'price_to_sales': info.get('priceToSalesTrailing12Months'),
                'ev_to_ebitda': info.get('enterpriseToEbitda'),
                'ev_to_revenue': info.get('enterpriseToRevenue'),
                'roe': info.get('returnOnEquity'),
                'roa': info.get('returnOnAssets'),
                'profit_margin': info.get('profitMargins'),
                'operating_margin': info.get('operatingMargins'),
                'gross_margin': info.get('grossMargins'),
                'ebitda_margin': info.get('ebitdaMargins'),
                'revenue_growth': info.get('revenueGrowth'),
                'earnings_growth': info.get('earningsGrowth'),
                'earnings_quarterly_growth': info.get('earningsQuarterlyGrowth'),
                'debt_to_equity': info.get('debtToEquity'),
                'current_ratio': info.get('currentRatio'),
                'quick_ratio': info.get('quickRatio'),
                'cash_per_share': info.get('totalCashPerShare'),
                'book_value': info.get('bookValue'),
                'dividend_yield': info.get('dividendYield'),
                'payout_ratio': info.get('payoutRatio'),
                'enterprise_value': info.get('enterpriseValue'),
                'shares_outstanding': info.get('sharesOutstanding'),
                'float_shares': info.get('floatShares'),
                'sector': info.get('sector') or info.get('sectorDisp'),
                'industry': info.get('industry') or info.get('industryDisp'),
                'country': info.get('country'),
                'currency': info.get('currency'),
                'website': info.get('website'),
            }
        except Exception as e:
            logger.debug(f"Error fetching yfinance data for {symbol}: {e}")
            return {}
    
    def fetch_nse_stocks(self) -> Dict[str, Dict[str, str]]:
        """Fetch all NSE stocks from NSE website - tries multiple methods with comprehensive data"""
        stocks = {}
        unique_symbols_data = {}  # Store one entry per symbol with all data
        
        try:
            # Method 1: Try NSE API endpoints for different indices
            session = requests.Session()
            session.headers.update({
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'Accept': 'application/json',
                'Accept-Language': 'en-US,en;q=0.9',
                'Accept-Encoding': 'gzip, deflate, br',
                'Connection': 'keep-alive',
            })
            
            # Visit main page first to get cookies
            try:
                session.get('https://www.nseindia.com', timeout=10)
                time.sleep(1)
            except Exception:
                pass
            
            # Method 1a: Try to get ALL stocks from NSE API (comprehensive list)
            # Try multiple comprehensive endpoints to get all stocks
            comprehensive_endpoints = [
                ('SECURITIES IN F&O', 'https://www.nseindia.com/api/equity-stockIndices?index=SECURITIES%20IN%20F%26O'),
                ('NIFTY 500', 'https://www.nseindia.com/api/equity-stockIndices?index=NIFTY%20500'),
                ('NIFTY TOTAL MARKET', 'https://www.nseindia.com/api/equity-stockIndices?index=NIFTY%20TOTAL%20MARKET'),
            ]
            
            for endpoint_name, url in comprehensive_endpoints:
                try:
                    response = session.get(url, timeout=15)
                    
                    if response.status_code == 200:
                        data = response.json()
                        if 'data' in data and isinstance(data['data'], list):
                            logger.info(f"Fetching stocks from {endpoint_name} ({len(data['data'])} stocks)...")
                            for item in data['data']:
                                # Extract all available data from NSE API
                                stock_data = self._extract_stock_data_from_nse_item(item)
                                if not stock_data or not stock_data.get('symbol'):
                                    continue
                                
                                symbol = stock_data['symbol']
                                base_symbol = symbol.replace('.NS', '')
                                company_name = stock_data.get('name', '')
                                
                                if base_symbol in ['', 'NIFTY', 'BANKNIFTY', 'NIFTY 50', 'NIFTY BANK']:
                                    continue
                                
                                # Store comprehensive data for unique symbol (keep best data)
                                if base_symbol not in unique_symbols_data:
                                    unique_symbols_data[base_symbol] = stock_data
                                else:
                                    # Merge data, keeping non-None values
                                    existing = unique_symbols_data[base_symbol]
                                    for key, value in stock_data.items():
                                        if value is not None and (existing.get(key) is None or key == 'name'):
                                            existing[key] = value
                                
                                # Add lookup entries for name variations
                                if company_name and company_name.strip():
                                    company_name = company_name.strip()
                                    if company_name not in stocks:
                                        stocks[company_name] = {"symbol": symbol, "exchange": "NSE"}
                                    
                                    # Add short name (first word) if different
                                    first_word = company_name.split()[0] if company_name.split() else company_name
                                    if first_word and first_word != company_name and first_word not in stocks:
                                        stocks[first_word] = {"symbol": symbol, "exchange": "NSE"}
                                    
                                    # Add name without "Limited" suffix
                                    if company_name.endswith(' Limited'):
                                        short_name = company_name[:-9].strip()
                                        if short_name and short_name not in stocks:
                                            stocks[short_name] = {"symbol": symbol, "exchange": "NSE"}
                                
                                # Always add symbol as key (if not exists)
                                if base_symbol not in stocks:
                                    stocks[base_symbol] = {"symbol": symbol, "exchange": "NSE"}
                            
                            # Log progress
                            logger.info(f"After {endpoint_name}: {len(unique_symbols_data)} unique NSE symbols with data collected")
                    time.sleep(0.3)
                except Exception as e:
                    logger.debug(f"Error fetching from {endpoint_name}: {e}")
                    continue
            
            # Method 1b: Try multiple NSE indices to get comprehensive stock list
            # This adds more stocks beyond F&O list
            indices = [
                'NIFTY 50', 'NIFTY NEXT 50', 'NIFTY 100', 'NIFTY 200', 'NIFTY 500',
                'NIFTY MIDCAP 50', 'NIFTY MIDCAP 100', 'NIFTY MIDCAP 150',
                'NIFTY SMALLCAP 50', 'NIFTY SMALLCAP 100', 'NIFTY SMALLCAP 250',
                'NIFTY IT', 'NIFTY BANK', 'NIFTY PHARMA',
                'NIFTY FMCG', 'NIFTY AUTO', 'NIFTY METAL', 'NIFTY ENERGY',
                'NIFTY REALTY', 'NIFTY PSU BANK', 'NIFTY PRIVATE BANK',
            ]
            
            logger.info(f"Fetching additional stocks from {len(indices)} indices...")
            for index_name in indices:
                try:
                    encoded_index = requests.utils.quote(index_name)
                    url = f'https://www.nseindia.com/api/equity-stockIndices?index={encoded_index}'
                    response = session.get(url, timeout=15)
                    
                    if response.status_code == 200:
                        data = response.json()
                        if 'data' in data and isinstance(data['data'], list):
                            for item in data['data']:
                                # Extract all available data from NSE API
                                stock_data = self._extract_stock_data_from_nse_item(item)
                                if not stock_data or not stock_data.get('symbol'):
                                    continue
                                
                                symbol = stock_data['symbol']
                                base_symbol = symbol.replace('.NS', '')
                                company_name = stock_data.get('name', '')
                                
                                if base_symbol in ['', 'NIFTY', 'BANKNIFTY', 'NIFTY 50', 'NIFTY BANK']:
                                    continue
                                
                                # Store comprehensive data for unique symbol (keep best data)
                                if base_symbol not in unique_symbols_data:
                                    unique_symbols_data[base_symbol] = stock_data
                                else:
                                    # Merge data, keeping non-None values
                                    existing = unique_symbols_data[base_symbol]
                                    for key, value in stock_data.items():
                                        if value is not None and (existing.get(key) is None or key == 'name'):
                                            existing[key] = value
                                
                                # Add lookup entries for name variations
                                if company_name and company_name.strip():
                                    company_name = company_name.strip()
                                    if company_name not in stocks:
                                        stocks[company_name] = {"symbol": symbol, "exchange": "NSE"}
                                    
                                    # Add short name (first word) if different
                                    first_word = company_name.split()[0] if company_name.split() else company_name
                                    if first_word and first_word != company_name and first_word not in stocks:
                                        stocks[first_word] = {"symbol": symbol, "exchange": "NSE"}
                                    
                                    # Add name without "Limited" suffix
                                    if company_name.endswith(' Limited'):
                                        short_name = company_name[:-9].strip()
                                        if short_name and short_name not in stocks:
                                            stocks[short_name] = {"symbol": symbol, "exchange": "NSE"}
                                
                                # Always add symbol as key (if not exists)
                                if base_symbol not in stocks:
                                    stocks[base_symbol] = {"symbol": symbol, "exchange": "NSE"}
                    
                    time.sleep(0.3)  # Rate limiting
                except Exception:
                    continue
            
        except Exception as e:
            logger.warning(f"Error fetching NSE stocks: {e}")

        # Fallback: load previously cached NSE stock list if live fetch is blocked/empty
        if not stocks:
            try:
                cache_dir = Path(self.config.get('data', {}).get('cache_dir', 'data'))
                cache_file = cache_dir / "nse_stocks.json"
                if cache_file.exists():
                    with open(cache_file, 'r', encoding='utf-8') as f:
                        payload = json.load(f)
                    cached = payload.get('stocks') if isinstance(payload, dict) else None
                    if isinstance(cached, dict) and cached:
                        logger.info(f"Using cached NSE stock list from {cache_file} ({len(cached)} entries)")
                        return cached
            except Exception as e:
                logger.debug(f"Failed to load cached NSE stock list: {e}")
        
        # Now fetch financial data from yfinance for unique symbols (in batches to avoid rate limiting)
        if unique_symbols_data:
            logger.info(f"Fetching financial data from yfinance for {len(unique_symbols_data)} stocks...")
            # Fetch financial data in parallel batches
            with ThreadPoolExecutor(max_workers=5) as executor:
                futures = {}
                for base_symbol, stock_data in list(unique_symbols_data.items())[:500]:  # Limit to 500 to avoid timeout
                    symbol = stock_data['symbol']
                    future = executor.submit(self._fetch_financial_data_from_yfinance, symbol)
                    futures[future] = (base_symbol, stock_data)
                
                completed = 0
                for future in as_completed(futures, timeout=120):
                    base_symbol, stock_data = futures[future]
                    try:
                        financial_data = future.result(timeout=5)
                        if financial_data:
                            # Merge financial data into stock data
                            stock_data.update(financial_data)
                            # Update data source
                            if financial_data:
                                stock_data['data_source'] = 'nse_api+yfinance'
                        completed += 1
                        if completed % 50 == 0:
                            logger.info(f"Fetched financial data for {completed}/{len(futures)} stocks...")
                    except Exception as e:
                        logger.debug(f"Error fetching financial data for {base_symbol}: {e}")
            
            logger.info(f"Completed fetching financial data for {len(unique_symbols_data)} stocks")
        
        # If we got stocks, log the count
        if stocks:
            unique_symbols = len(unique_symbols_data) if unique_symbols_data else len(set(info['symbol'] for info in stocks.values()))
            logger.info(f"Fetched {len(stocks)} stock lookup entries ({unique_symbols} unique symbols with comprehensive data)")
        
        # Return both lookup dict and comprehensive data
        # Store comprehensive data in stocks dict with symbol as key for easy access
        for base_symbol, stock_data in unique_symbols_data.items():
            if base_symbol not in stocks:
                stocks[base_symbol] = stock_data
        
        return stocks
    
    def fetch_bse_stocks(self, timeout: int = 60, max_stocks: int = None) -> Dict[str, Dict[str, str]]:
        """Fetch BSE stocks - tries multiple methods with timeout
        
        Args:
            timeout: Maximum time in seconds to spend fetching (default: 60)
            max_stocks: Maximum number of stocks to process (default: None = no limit)
        """
        stocks = {}
        start_time = time.time()
        
        try:
            # Method 1: Try bsedata library if available
            try:
                from bsedata.bse import BSE
                
                logger.info("Fetching BSE stocks using bsedata library...")
                bse = BSE()
                
                # Update scrip codes first (downloads latest list)
                try:
                    logger.info("Updating BSE scrip codes (this may take a moment)...")
                    bse.updateScripCodes()
                except Exception as e:
                    logger.warning(f"Error updating BSE scrip codes: {e}")
                    # Continue anyway, might have cached codes
                
                # Fetch scrip codes dictionary
                try:
                    scrip_codes = bse.getScripCodes()
                except Exception as e:
                    logger.warning(f"Error calling bsedata.getScripCodes(): {e}")
                    scrip_codes = None
                
                if scrip_codes and isinstance(scrip_codes, dict):
                    logger.info(f"Processing {len(scrip_codes)} BSE stocks (max {max_stocks})...")
                    processed = 0
                    
                    for security_id, security_name in scrip_codes.items():
                        # Check timeout
                        if time.time() - start_time > timeout:
                            logger.warning(f"BSE fetching timeout after {timeout}s. Processed {processed} stocks.")
                            break
                        
                        # Limit processing to prevent lag (if max_stocks is set)
                        if max_stocks is not None and processed >= max_stocks:
                            logger.info(f"Reached max_stocks limit ({max_stocks}). Stopping BSE processing.")
                            break
                        
                        if security_id and security_name:
                            security_id = str(security_id).strip()
                            security_name = str(security_name).strip()
                            
                            if not security_id or not security_name:
                                continue
                            
                            # BSE symbols in yfinance format: use security ID (scrip code) with .BO suffix
                            # Example: RELIANCE BSE security ID 500325 -> '500325.BO' in yfinance
                            yfinance_symbol = f"{security_id}.BO"
                            
                            # Add company name as key with BSE symbol (only if not already exists)
                            if security_name not in stocks:
                                stocks[security_name] = {"symbol": yfinance_symbol, "exchange": "BSE"}
                            
                            # Add security ID as key (for direct lookup)
                            if security_id not in stocks:
                                stocks[security_id] = {"symbol": yfinance_symbol, "exchange": "BSE"}
                            
                            # Add variations for all stocks (removed limit for better searchability)
                            # Can be optimized later if performance becomes an issue
                            # Add variations of company name
                            first_word = security_name.split()[0] if security_name.split() else security_name
                            if first_word and first_word != security_name and first_word not in stocks:
                                stocks[first_word] = {"symbol": yfinance_symbol, "exchange": "BSE"}
                            
                            # Add name without "Limited" suffix
                            if security_name.endswith(' Limited'):
                                short_name = security_name[:-9].strip()
                                if short_name and short_name not in stocks:
                                    stocks[short_name] = {"symbol": yfinance_symbol, "exchange": "BSE"}
                            
                            processed += 1
                            
                            # Log progress every 500 stocks
                            if processed % 500 == 0:
                                logger.debug(f"Processed {processed} BSE stocks...")
                    
                    logger.info(f"Processed {processed} BSE stocks in {time.time() - start_time:.1f}s")
                                
            except ImportError:
                logger.warning("bsedata library not installed. Install it with: pip install bsedata")
                logger.info("Trying alternative methods...")
            except Exception as e:
                logger.warning(f"Error using bsedata: {e}")
                logger.info("Trying alternative methods...")
                import traceback
                logger.debug(traceback.format_exc())
            
            # Method 2: Try BSE API endpoints (if bsedata fails)
            if not stocks:
                try:
                    session = requests.Session()
                    session.headers.update({
                        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                        'Accept': 'application/json',
                    })
                    
                    # BSE API endpoint for equity list (may vary)
                    # Try common BSE endpoints
                    bse_urls = [
                        'https://api.bseindia.com/BseIndiaAPI/api/ListofScripData/w',
                        'https://www.bseindia.com/corporates/List_Scrips.aspx',
                    ]
                    
                    for url in bse_urls:
                        try:
                            response = session.get(url, timeout=15)
                            if response.status_code == 200:
                                # Parse response (format may vary)
                                # This is a placeholder - actual parsing depends on BSE API response format
                                pass
                        except Exception:
                            continue
                            
                except Exception as e:
                    logger.debug(f"Error fetching from BSE API: {e}")
            
            # Method 3: Use yfinance to verify BSE symbols (fallback)
            # This is less efficient but can work if other methods fail
            # We'll skip this for now as it requires testing each symbol
            
        except Exception as e:
            logger.warning(f"Error fetching BSE stocks: {e}")
        
        # Now fetch financial data from yfinance for unique BSE symbols (in batches)
        unique_bse_symbols = {}  # symbol -> stock_data
        for name, info in stocks.items():
            symbol = info.get('symbol', '')
            if symbol and symbol.endswith('.BO'):
                base_symbol = symbol.replace('.BO', '')
                if base_symbol not in unique_bse_symbols:
                    unique_bse_symbols[base_symbol] = info.copy()
                    unique_bse_symbols[base_symbol]['name'] = name
        
        if unique_bse_symbols:
            logger.info(f"Fetching financial data from yfinance for {len(unique_bse_symbols)} BSE stocks...")
            # Fetch financial data in parallel batches (limit to avoid timeout)
            with ThreadPoolExecutor(max_workers=5) as executor:
                futures = {}
                for base_symbol, stock_data in list(unique_bse_symbols.items())[:500]:  # Limit to 500
                    symbol = stock_data['symbol']
                    future = executor.submit(self._fetch_financial_data_from_yfinance, symbol)
                    futures[future] = (base_symbol, stock_data)
                
                completed = 0
                for future in as_completed(futures, timeout=120):
                    base_symbol, stock_data = futures[future]
                    try:
                        financial_data = future.result(timeout=5)
                        if financial_data:
                            # Merge financial data into stock data
                            stock_data.update(financial_data)
                            # Update data source
                            stock_data['data_source'] = 'bse_api+yfinance'
                        completed += 1
                        if completed % 50 == 0:
                            logger.info(f"Fetched financial data for {completed}/{len(futures)} BSE stocks...")
                    except Exception as e:
                        logger.debug(f"Error fetching financial data for BSE {base_symbol}: {e}")
            
            logger.info(f"Completed fetching financial data for {len(unique_bse_symbols)} BSE stocks")
            
            # Update stocks dict with comprehensive data
            for base_symbol, stock_data in unique_bse_symbols.items():
                symbol = stock_data['symbol']
                name = stock_data.get('name', base_symbol)
                # Update all entries that point to this symbol
                for key, value in stocks.items():
                    if value.get('symbol') == symbol:
                        stocks[key] = stock_data.copy()
                        stocks[key]['name'] = key  # Preserve lookup key as name
        
        # If we got stocks, log the count
        if stocks:
            unique_symbols = len(unique_bse_symbols) if unique_bse_symbols else len(set(info['symbol'] for info in stocks.values()))
            logger.info(f"Fetched {len(stocks)} BSE stock lookup entries ({unique_symbols} unique symbols with comprehensive data)")
        
        return stocks
    
    def update_database(self, background: bool = False, include_bse: bool = True) -> bool:
        """Update stock database from NSE and optionally BSE
        
        Args:
            background: Run update in background thread
            include_bse: Also fetch BSE stocks (default: True)
        """
        try:
            if background:
                # Run in background thread
                thread = threading.Thread(target=self._update_worker, args=(include_bse,), daemon=True)
                thread.start()
                return True
            
            return self._update_worker(include_bse)
        except Exception as e:
            logger.error(f"Error updating database: {e}")
            return False
    
    def _update_worker(self, include_bse: bool = True) -> bool:
        """Worker function to update database"""
        try:
            logger.info("Fetching NSE stocks... This may take 30-60 seconds.")
            new_stocks = self.fetch_nse_stocks()
            
            # Fetch BSE stocks if requested (with timeout to prevent lag)
            if include_bse:
                try:
                    logger.info("Fetching BSE stocks... This may take up to 60 seconds.")
                    # Use timeout to prevent app from hanging, no limit on max_stocks to get all BSE stocks
                    bse_stocks = self.fetch_bse_stocks(timeout=60, max_stocks=None)
                    
                    if bse_stocks:
                        logger.info(f"Merging {len(bse_stocks)} BSE stocks into database...")
                        # Merge BSE stocks, but prioritize NSE for duplicate names
                        # Only add BSE stocks if not already in NSE database
                        merged_count = 0
                        for name, info in bse_stocks.items():
                            # Skip if NSE version already exists
                            if name in new_stocks:
                                existing_symbol = new_stocks[name].get('symbol', '')
                                if existing_symbol and existing_symbol.endswith('.NS'):
                                    continue  # NSE version exists, skip BSE
                            
                            # Add BSE version if not present
                            if name not in new_stocks:
                                new_stocks[name] = info
                                merged_count += 1
                        
                        logger.info(f"Added {merged_count} BSE stocks to database (skipped duplicates)")
                    else:
                        logger.warning("No BSE stocks fetched. This is normal if bsedata library is not available or timed out.")
                except Exception as e:
                    logger.warning(f"Error fetching BSE stocks: {e}")
                    import traceback
                    logger.debug(traceback.format_exc())
            
            if new_stocks:
                # Merge with base database (base takes precedence for common names)
                merged = BASE_STOCK_DATABASE.copy()
                merged.update(new_stocks)
                
                # Convert to list format for batch insert
                # Extract unique symbols with comprehensive data
                unique_stocks = {}  # symbol -> stock_data
                stocks_list = []
                
                for name, info in merged.items():
                    if isinstance(info, dict):
                        symbol = info.get('symbol', '')
                        if not symbol:
                            continue
                        
                        # If this is comprehensive data (has more than just symbol/exchange), use it
                        if len(info) > 2:  # More than just symbol and exchange
                            if symbol not in unique_stocks:
                                unique_stocks[symbol] = info.copy()
                                unique_stocks[symbol]['name'] = name  # Preserve lookup name
                            else:
                                # Merge data, keeping non-None values
                                existing = unique_stocks[symbol]
                                for key, value in info.items():
                                    if value is not None and (existing.get(key) is None or key in ['name']):
                                        existing[key] = value
                        else:
                            # Basic entry, add if symbol not seen
                            if symbol not in unique_stocks:
                                unique_stocks[symbol] = {
                                    'name': name,
                                    'symbol': symbol,
                                    'exchange': info.get('exchange', 'NSE'),
                                    'isin': info.get('isin'),
                                    'sector': info.get('sector'),
                                    'industry': info.get('industry')
                                }
                
                # Convert to list for batch insert
                for symbol, stock_data in unique_stocks.items():
                    stocks_list.append(stock_data)
                
                # Save to SQLite (much faster)
                if stocks_list:
                    self.db.save_stocks_batch(stocks_list)
                    logger.info(f"Database updated successfully! Total entries: {len(stocks_list)} (with comprehensive data)")

                    # Mark delisted/inactive + detect renames (ISIN) and update portfolio symbols
                    try:
                        sync_summary = self.db.sync_stock_lifecycle_and_aliases(stocks_list)
                        logger.info(f"Stock master sync: {sync_summary}")
                    except Exception:
                        pass
                    
                    # Also save to JSON as backup
                    self._save_database_json(merged)
                    
                    return True
            else:
                logger.warning("No stocks fetched. Using existing database.")
                # Still return True if we have existing database
                stock_count = self.db.get_stocks_count()
                return stock_count > 0
        except Exception as e:
            logger.error(f"Error in update worker: {e}")
            import traceback
            traceback.print_exc()
        
        return False
    
    def search(self, query: str, limit: int = 20) -> List[Dict[str, str]]:
        """Search for stocks by company name with fuzzy matching using SQLite (much faster)
        
        Prioritizes NSE stocks over BSE stocks when both exist for the same company.
        """
        if not query:
            return []
        
        query_lower = query.lower().strip()
        query_pattern = f"%{query_lower}%"
        
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                conn.execute('PRAGMA case_sensitive_like=OFF')  # Case-insensitive LIKE
                cursor = conn.cursor()
                
                # Build query with priority ordering:
                # 1. Exact match (highest priority)
                # 2. Starts with
                # 3. Contains
                # 4. Word boundary match
                # Within each, prioritize primary exchange
                
                query_words = query_lower.split()
                
                # Build word conditions for multi-word search
                if query_words:
                    word_conditions = " AND ".join(["LOWER(name) LIKE ?" for _ in query_words])
                    word_params = [f"%{word}%" for word in query_words]
                    word_where = f"({word_conditions})"
                else:
                    word_where = "1=0"  # No word match if no words
                    word_params = []
                
                sql = '''
                    SELECT name, symbol, exchange, isin, sector, industry
                    FROM stocks
                    WHERE (
                        LOWER(name) = ? OR
                        LOWER(name) LIKE ? OR
                        LOWER(name) LIKE ? OR
                        ''' + word_where + '''
                    )
                    AND (is_active IS NULL OR is_active = 1)
                    ORDER BY
                        CASE 
                            WHEN LOWER(name) = ? THEN 1
                            WHEN LOWER(name) LIKE ? THEN 2
                            WHEN LOWER(name) LIKE ? THEN 3
                            ELSE 4
                        END,
                        CASE 
                            WHEN UPPER(exchange) = ? THEN 1
                            ELSE 2
                        END,
                        name
                    LIMIT ?
                '''
                
                params = [
                    query_lower,  # Exact match
                    f"{query_lower}%",  # Starts with
                    query_pattern,  # Contains
                    *word_params,  # Word boundary
                    query_lower,  # Order by exact
                    f"{query_lower}%",  # Order by starts with
                    query_pattern,  # Order by contains
                    self.primary_exchange,  # Primary exchange first
                    limit * 3  # Get more results to filter duplicates
                ]
                
                cursor.execute(sql, params)
                rows = cursor.fetchall()
                
                # Process results and handle exchange preference
                results = []
                seen_symbols = set()
                seen_companies = {}  # Track by base name
                
                def get_base_name(name: str) -> str:
                    return name.split()[0] if name.split() else name
                
                for row in rows:
                    name, symbol, exchange, isin, sector, industry = row
                    exchange_upper = exchange.upper() if exchange else 'NSE'
                    base_name = get_base_name(name)
                    
                    # Skip if symbol already seen
                    if symbol in seen_symbols:
                        continue
                    
                    # Handle exchange preference
                    if not self.show_both and base_name in seen_companies:
                        existing_exchange = seen_companies[base_name].get('exchange', '').upper()
                        if existing_exchange == self.primary_exchange and exchange_upper != self.primary_exchange:
                            continue  # Skip non-primary if primary exists
                        elif existing_exchange != self.primary_exchange and exchange_upper == self.primary_exchange:
                            # Replace non-primary with primary
                            symbol_to_remove = seen_companies[base_name].get('symbol')
                            results = [r for r in results if r.get('symbol') != symbol_to_remove]
                            seen_symbols.discard(symbol_to_remove)
                    
                    results.append({
                        "name": name,
                        "symbol": symbol,
                        "exchange": exchange_upper,
                        "isin": isin,
                        "sector": sector,
                        "industry": industry
                    })
                    seen_symbols.add(symbol)
                    seen_companies[base_name] = {"name": name, "symbol": symbol, "exchange": exchange_upper}
                    
                    if len(results) >= limit:
                        break
                
                return results
                
        except Exception as e:
            logger.error(f"Error searching stocks: {e}")
            return []
    
    def get_symbol(self, company_name: str, preferred_exchange: Optional[str] = None) -> Optional[str]:
        """Get symbol for a company name or symbol using SQLite
        
        Args:
            company_name: Company name or symbol to lookup
            preferred_exchange: Optional exchange preference ('NSE' or 'BSE'). 
                              If None, uses config preference.
        """
        if not company_name:
            return None
        
        company_name = company_name.strip()
        if not company_name:
            return None

        # Special-case: users often type "India" intending NIFTY, not a stock called INDIA
        if company_name.strip().lower() == "india":
            return '^NSEI'

        # Reject numeric-only tokens (BSE scrip codes are not Yahoo symbols)
        if company_name.isdigit():
            return None
        
        # Determine which exchange to prefer
        exchange_pref = (preferred_exchange or self.primary_exchange).upper()
        
        # First, try to validate as a symbol directly
        is_valid, normalized_symbol, _ = SymbolValidator.validate_symbol(company_name)
        if is_valid:
            return normalized_symbol
        
        # If validation failed but it looks like it might be a symbol, try normalization
        normalized = SymbolValidator.normalize_symbol(company_name)
        if normalized:
            return normalized
        
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                
                # Try exact match first (case-insensitive)
                cursor.execute('''
                    SELECT symbol, exchange FROM stocks
                    WHERE LOWER(name) = LOWER(?)
                    ORDER BY CASE WHEN UPPER(exchange) = ? THEN 1 ELSE 2 END
                    LIMIT 1
                ''', (company_name, exchange_pref))
                row = cursor.fetchone()
                if row:
                    return row[0]
                
                # Try symbol match
                cursor.execute('''
                    SELECT symbol FROM stocks
                    WHERE symbol = ? OR symbol LIKE ? OR symbol LIKE ?
                    LIMIT 1
                ''', (company_name, f"{company_name}.NS", f"{company_name}.BO"))
                row = cursor.fetchone()
                if row:
                    return row[0]
                
                # Try partial match
                cursor.execute('''
                    SELECT symbol, exchange FROM stocks
                    WHERE LOWER(name) LIKE LOWER(?)
                    ORDER BY CASE WHEN UPPER(exchange) = ? THEN 1 ELSE 2 END,
                             CASE WHEN LOWER(name) = LOWER(?) THEN 1 ELSE 2 END
                    LIMIT 1
                ''', (f"%{company_name}%", exchange_pref, company_name))
                row = cursor.fetchone()
                if row:
                    return row[0]
                
        except Exception as e:
            logger.debug(f"Error getting symbol: {e}")
        
        # Last resort: if it looks like a valid symbol format, try to normalize
        if len(company_name) <= 30:
            normalized = SymbolValidator.normalize_symbol(company_name)
            if normalized:
                return normalized
        
        return None
    
    def get_company_name(self, symbol: str) -> Optional[str]:
        """Get company name from symbol (reverse lookup) using SQLite
        
        Args:
            symbol: Stock symbol (e.g., 'RELIANCE.NS', '500002.BO')
            
        Returns:
            Company name if found, None otherwise
        """
        if not symbol:
            return None
        
        # Normalize symbol for comparison
        normalized_symbol = symbol.upper().strip()
        symbol_without_suffix = normalized_symbol.replace('.NS', '').replace('.BO', '')
        
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                
                # Try exact symbol match first
                cursor.execute('''
                    SELECT name FROM stocks
                    WHERE UPPER(symbol) = ? OR 
                          UPPER(REPLACE(REPLACE(symbol, '.NS', ''), '.BO', '')) = ?
                    ORDER BY 
                        CASE WHEN name NOT GLOB '[0-9]*' THEN 1 ELSE 2 END,
                        LENGTH(name) DESC
                    LIMIT 1
                ''', (normalized_symbol, symbol_without_suffix))
                row = cursor.fetchone()
                if row:
                    name = row[0]
                    # Skip if name is just numeric or same as symbol
                    if (not name.strip().isdigit() and
                        name.upper() != normalized_symbol and
                        name.upper() != symbol_without_suffix):
                        return name
                
        except Exception as e:
            logger.debug(f"Error getting company name: {e}")
        
        return None
    
    def get_all_stocks(self, max_items: Optional[int] = None) -> List[Dict[str, str]]:
        """Get all available stocks, respecting exchange preference using SQLite"""
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                
                # Build query with exchange preference
                if self.show_both:
                    sql = '''
                        SELECT DISTINCT name, symbol, exchange, isin, sector, industry
                        FROM stocks
                        WHERE (is_active IS NULL OR is_active = 1)
                        ORDER BY 
                            CASE WHEN UPPER(exchange) = ? THEN 1 ELSE 2 END,
                            name
                    '''
                    params = [self.primary_exchange]
                else:
                    # For each company, prefer primary exchange
                    sql = '''
                        SELECT s1.name, s1.symbol, s1.exchange, s1.isin, s1.sector, s1.industry
                        FROM stocks s1
                        LEFT JOIN stocks s2 ON 
                            SUBSTR(s1.name, 1, INSTR(s1.name || ' ', ' ') - 1) = 
                            SUBSTR(s2.name, 1, INSTR(s2.name || ' ', ' ') - 1)
                            AND UPPER(s2.exchange) = ?
                            AND s1.symbol != s2.symbol
                        WHERE (s1.is_active IS NULL OR s1.is_active = 1)
                          AND (s2.id IS NULL OR UPPER(s1.exchange) = ?)
                        GROUP BY s1.symbol
                        ORDER BY 
                            CASE WHEN UPPER(s1.exchange) = ? THEN 1 ELSE 2 END,
                            s1.name
                    '''
                    params = [self.primary_exchange, self.primary_exchange, self.primary_exchange]
                
                if max_items:
                    sql += f" LIMIT {max_items}"
                
                cursor.execute(sql, params)
                rows = cursor.fetchall()
                
                results = []
                seen_symbols = set()
                
                for row in rows:
                    name, symbol, exchange, isin, sector, industry = row
                    if symbol not in seen_symbols:
                        results.append({
                            "name": name,
                            "symbol": symbol,
                            "exchange": exchange.upper() if exchange else 'NSE',
                            "isin": isin,
                            "sector": sector,
                            "industry": industry
                        })
                        seen_symbols.add(symbol)
                
                return results
                
        except Exception as e:
            logger.error(f"Error getting all stocks: {e}")
            return []
    
    def _get_last_updated(self) -> Optional[str]:
        """Get last update timestamp from SQLite"""
        return self.db.get_stocks_last_updated()
    
    def get_database_info(self) -> Dict[str, Any]:
        """Get database information including total stocks, unique symbols, and last updated time"""
        try:
            with sqlite3.connect(self.db.db_path) as conn:
                cursor = conn.cursor()
                
                # Get total stocks
                cursor.execute('SELECT COUNT(*) FROM stocks')
                total_stocks = cursor.fetchone()[0]
                
                # Count unique symbols
                cursor.execute('SELECT COUNT(DISTINCT symbol) FROM stocks')
                unique_symbols = cursor.fetchone()[0]
                
                # Get last updated timestamp
                last_updated = self._get_last_updated()
                
                return {
                    'total_stocks': total_stocks,
                    'unique_symbols': unique_symbols,
                    'last_updated': last_updated
                }
        except Exception as e:
            logger.error(f"Error getting database info: {e}")
            return {
                'total_stocks': 0,
                'unique_symbols': 0,
                'last_updated': None
            }

    def resolve_symbol(self, symbol: str) -> str:
        """Resolve old symbols to new ones using alias table."""
        try:
            normalized = SymbolValidator.normalize_symbol(symbol) or symbol
            return self.db.resolve_symbol(normalized)
        except Exception:
            return symbol

    def apply_symbol_fixes(self, config_path: str = "config.json") -> Dict[str, Any]:
        """
        Apply known symbol renames to config watchlist + portfolio tables.
        Returns summary counts.
        """
        alias_map = self.db.get_symbol_alias_map()
        out: Dict[str, Any] = {
            "aliases": len(alias_map),
            "watchlist_updated": 0,
            "portfolio_stocks_updated": 0,
            "portfolio_options_updated": 0,
        }
        if not alias_map:
            return out

        # Update portfolio tables
        out.update(self.db.apply_aliases_to_portfolio(alias_map))

        # Update config watchlist (only explicit symbols, not group aliases like "India")
        try:
            cfg = load_config(config_path)
            if cfg and isinstance(cfg, dict):
                wl = cfg.get("screener", {}).get("watchlist", [])
                if isinstance(wl, list):
                    changed = 0
                    new_wl = []
                    for item in wl:
                        if not isinstance(item, str):
                            new_wl.append(item)
                            continue
                        token = item.strip()
                        # Keep non-symbol group aliases as-is
                        if not token or ('.' not in token and not token.startswith('^')):
                            new_wl.append(item)
                            continue
                        resolved = alias_map.get(token, token)
                        if resolved != token:
                            changed += 1
                        new_wl.append(resolved)
                    cfg.setdefault("screener", {})["watchlist"] = new_wl
                    if changed:
                        save_config(cfg, config_path)
                    out["watchlist_updated"] = changed
        except Exception:
            pass

        return out


# ============================================================================
# INDEX DATA MODULE
# ============================================================================

class IndexData:
    """Fetch stocks from various indices"""
    
    # Nifty 50 stocks (hardcoded for reliability)
    NIFTY_50_STOCKS = [
        'RELIANCE.NS', 'TCS.NS', 'HDFCBANK.NS', 'INFY.NS', 'HINDUNILVR.NS',
        'ICICIBANK.NS', 'BHARTIARTL.NS', 'SBIN.NS', 'BAJFINANCE.NS', 'LICI.NS',
        'ITC.NS', 'LT.NS', 'HCLTECH.NS', 'AXISBANK.NS', 'MARUTI.NS',
        'SUNPHARMA.NS', 'ONGC.NS', 'TITAN.NS', 'NTPC.NS', 'ULTRACEMCO.NS',
        'WIPRO.NS', 'NESTLEIND.NS', 'POWERGRID.NS', 'ADANIENT.NS', 'JSWSTEEL.NS',
        'TATAMOTORS.NS', 'ADANIPORTS.NS', 'COALINDIA.NS', 'TATASTEEL.NS', 'HDFCLIFE.NS',
        'M&M.NS', 'DIVISLAB.NS', 'BAJAJFINSV.NS', 'GRASIM.NS', 'TECHM.NS',
        'CIPLA.NS', 'ASIANPAINT.NS', 'SBILIFE.NS', 'APOLLOHOSP.NS', 'BRITANNIA.NS',
        'INDUSINDBK.NS', 'EICHERMOT.NS', 'HEROMOTOCO.NS', 'DRREDDY.NS', 'BPCL.NS',
        'KOTAKBANK.NS', 'MARICO.NS', 'HDFCAMC.NS', 'PIDILITIND.NS', 'DABUR.NS'
    ]
    
    # Bank Nifty stocks
    BANK_NIFTY_STOCKS = [
        'HDFCBANK.NS', 'ICICIBANK.NS', 'SBIN.NS', 'KOTAKBANK.NS', 'AXISBANK.NS',
        'INDUSINDBK.NS', 'PNB.NS', 'BANKBARODA.NS', 'FEDERALBNK.NS', 'IDFCFIRSTB.NS',
        'AUBANK.NS', 'BANDHANBNK.NS', 'RBLBANK.NS'
    ]
    
    # Nifty IT stocks
    NIFTY_IT_STOCKS = [
        'TCS.NS', 'INFY.NS', 'HCLTECH.NS', 'WIPRO.NS', 'TECHM.NS',
        'LTIM.NS', 'LTTS.NS', 'MPHASIS.NS', 'COFORGE.NS', 'PERSISTENT.NS',
        'MINDTREE.NS', 'ZENSAR.NS', 'CYIENT.NS', 'HEXAWARE.NS', 'NIITTECH.NS'
    ]
    
    # Nifty Pharma stocks
    NIFTY_PHARMA_STOCKS = [
        'SUNPHARMA.NS', 'DRREDDY.NS', 'CIPLA.NS', 'LUPIN.NS', 'AUROPHARMA.NS',
        'TORNTPHARM.NS', 'GLENMARK.NS', 'CADILAHC.NS', 'DIVISLAB.NS', 'BIOCON.NS'
    ]
    
    # Nifty FMCG stocks
    NIFTY_FMCG_STOCKS = [
        'HINDUNILVR.NS', 'ITC.NS', 'NESTLEIND.NS', 'BRITANNIA.NS', 'DABUR.NS',
        'MARICO.NS', 'GODREJCP.NS', 'TATACONSUM.NS', 'COLPAL.NS', 'EMAMILTD.NS'
    ]
    
    # Nifty Auto stocks
    NIFTY_AUTO_STOCKS = [
        'MARUTI.NS', 'TATAMOTORS.NS', 'M&M.NS', 'BAJAJ-AUTO.NS', 'EICHERMOT.NS',
        'HEROMOTOCO.NS', 'ASHOKLEY.NS', 'TVSMOTOR.NS', 'FORCEMOT.NS', 'BALKRISIND.NS'
    ]
    
    # Nifty Metal stocks
    NIFTY_METAL_STOCKS = [
        'TATASTEEL.NS', 'JSWSTEEL.NS', 'SAIL.NS', 'HINDALCO.NS', 'VEDL.NS',
        'JINDALSTEL.NS', 'NATIONALUM.NS', 'HINDZINC.NS', 'MOIL.NS', 'RATNAMANI.NS'
    ]
    
    # Nifty Energy stocks
    NIFTY_ENERGY_STOCKS = [
        'RELIANCE.NS', 'ONGC.NS', 'NTPC.NS', 'POWERGRID.NS', 'IOC.NS',
        'BPCL.NS', 'HPCL.NS', 'GAIL.NS', 'ADANIGREEN.NS', 'TATAPOWER.NS'
    ]
    
    # Nifty Realty stocks
    NIFTY_REALTY_STOCKS = [
        'DLF.NS', 'GODREJPROP.NS', 'OBEROIRLTY.NS', 'PRESTIGE.NS', 'SOBHA.NS',
        'BRIGADE.NS', 'MAHLIFE.NS', 'PHOENIXLTD.NS', 'SUNTECK.NS', 'INDIASTRL.NS'
    ]
    
    # Nifty PSU Bank stocks
    NIFTY_PSU_BANK_STOCKS = [
        'SBIN.NS', 'PNB.NS', 'BANKBARODA.NS', 'CANBK.NS', 'UNIONBANK.NS',
        'IOB.NS', 'CENTRALBK.NS', 'INDIANB.NS', 'UCOBANK.NS', 'MAHABANK.NS'
    ]
    
    # Nifty Private Bank stocks
    NIFTY_PVT_BANK_STOCKS = [
        'HDFCBANK.NS', 'ICICIBANK.NS', 'KOTAKBANK.NS', 'AXISBANK.NS', 'INDUSINDBK.NS',
        'FEDERALBNK.NS', 'IDFCFIRSTB.NS', 'AUBANK.NS', 'RBLBANK.NS', 'YESBANK.NS'
    ]
    
    # BSE Sensex stocks
    SENSEX_STOCKS = [
        'RELIANCE.NS', 'TCS.NS', 'HDFCBANK.NS', 'INFY.NS', 'HINDUNILVR.NS',
        'ICICIBANK.NS', 'BHARTIARTL.NS', 'SBIN.NS', 'BAJFINANCE.NS', 'ITC.NS',
        'LT.NS', 'HCLTECH.NS', 'AXISBANK.NS', 'MARUTI.NS', 'SUNPHARMA.NS',
        'ONGC.NS', 'TITAN.NS', 'NTPC.NS', 'ULTRACEMCO.NS', 'WIPRO.NS',
        'NESTLEIND.NS', 'POWERGRID.NS', 'ADANIENT.NS', 'JSWSTEEL.NS', 'TATAMOTORS.NS',
        'ADANIPORTS.NS', 'COALINDIA.NS', 'TATASTEEL.NS', 'HDFCLIFE.NS', 'M&M.NS'
    ]
    
    INDEX_MAP = {
        'NIFTY 50': NIFTY_50_STOCKS,
        'NIFTY': NIFTY_50_STOCKS,
        '^NSEI': NIFTY_50_STOCKS,
        'BANK NIFTY': BANK_NIFTY_STOCKS,
        'BANKNIFTY': BANK_NIFTY_STOCKS,
        '^NSEBANK': BANK_NIFTY_STOCKS,
        'NIFTY IT': NIFTY_IT_STOCKS,
        '^CNXIT': NIFTY_IT_STOCKS,
        'NIFTY PHARMA': NIFTY_PHARMA_STOCKS,
        '^CNXPHARMA': NIFTY_PHARMA_STOCKS,
        'NIFTY FMCG': NIFTY_FMCG_STOCKS,
        '^CNXFMCG': NIFTY_FMCG_STOCKS,
        'NIFTY AUTO': NIFTY_AUTO_STOCKS,
        '^CNXAUTO': NIFTY_AUTO_STOCKS,
        'NIFTY METAL': NIFTY_METAL_STOCKS,
        '^CNXMETAL': NIFTY_METAL_STOCKS,
        'NIFTY ENERGY': NIFTY_ENERGY_STOCKS,
        '^CNXENERGY': NIFTY_ENERGY_STOCKS,
        'NIFTY REALTY': NIFTY_REALTY_STOCKS,
        '^CNXREALTY': NIFTY_REALTY_STOCKS,
        'NIFTY PSU BANK': NIFTY_PSU_BANK_STOCKS,
        '^CNXPSUBANK': NIFTY_PSU_BANK_STOCKS,
        'NIFTY PRIVATE BANK': NIFTY_PVT_BANK_STOCKS,
        '^CNXPVTBNK': NIFTY_PVT_BANK_STOCKS,
        'SENSEX': SENSEX_STOCKS,
        '^BSESN': SENSEX_STOCKS,
        # These will be fetched from NSE API dynamically
        'NIFTY NEXT 50': None,
        'NIFTY NEXT50': None,
        '^NSEI50': None,
        'NIFTY MIDCAP': None,
        'NIFTY MIDCAP 150': None,
        'NIFTY MID CAP': None,
        'NIFTY MID CAP 150': None,
        '^NIFTYMIDCAP150': None,
        'NIFTY SMALLCAP': None,
        'NIFTY SMALLCAP 250': None,
        'NIFTY SMALL CAP': None,
        'NIFTY SMALL CAP 250': None,
        '^NIFTYSMLCAP250': None,
    }
    
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
    
    def get_stocks_from_index(self, index_name: str) -> List[str]:
        """Get list of stock symbols from an index"""
        index_name = index_name.upper().strip()
        
        if index_name in self.INDEX_MAP:
            stocks = self.INDEX_MAP[index_name]
            if stocks is None:
                try:
                    fetched_stocks = self._fetch_from_nse(index_name)
                    if fetched_stocks:
                        return fetched_stocks
                except Exception as e:
                    logger.warning(f"Failed to fetch {index_name} from NSE: {e}")
            else:
                return stocks.copy()
        
        try:
            stocks = self._fetch_from_nse(index_name)
            if stocks:
                return stocks
        except Exception as e:
            logger.warning(f"Failed to fetch {index_name} from NSE: {e}")
        
        return []
    
    def _fetch_from_nse(self, index_name: str) -> Optional[List[str]]:
        """Fetch stocks from NSE API"""
        try:
            self.session.get('https://www.nseindia.com', timeout=5)
            time.sleep(0.5)
            
            index_mapping = {
                'NIFTY NEXT 50': 'NIFTY NEXT 50',
                'NIFTY NEXT50': 'NIFTY NEXT 50',
                '^NSEI50': 'NIFTY NEXT 50',
                'NIFTY MIDCAP': 'NIFTY MIDCAP 150',
                'NIFTY MIDCAP 150': 'NIFTY MIDCAP 150',
                'NIFTY MID CAP': 'NIFTY MIDCAP 150',
                'NIFTY MID CAP 150': 'NIFTY MIDCAP 150',
                '^NIFTYMIDCAP150': 'NIFTY MIDCAP 150',
                'NIFTY SMALLCAP': 'NIFTY SMALLCAP 250',
                'NIFTY SMALLCAP 250': 'NIFTY SMALLCAP 250',
                'NIFTY SMALL CAP': 'NIFTY SMALLCAP 250',
                'NIFTY SMALL CAP 250': 'NIFTY SMALLCAP 250',
                '^NIFTYSMLCAP250': 'NIFTY SMALLCAP 250',
            }
            
            api_index_name = index_mapping.get(index_name, index_name)
            url = f"https://www.nseindia.com/api/equity-stockIndices?index={api_index_name.replace(' ', '%20')}"
            response = self.session.get(url, timeout=8)
            
            if response.status_code == 200:
                data = response.json()
                stocks = []
                
                if 'data' in data:
                    for item in data['data']:
                        symbol = item.get('symbol', '')
                        if symbol:
                            stocks.append(f"{symbol}.NS")
                
                if stocks:
                    logger.info(f"Fetched {len(stocks)} stocks from NSE for {index_name}")
                    return stocks
        except Exception as e:
            logger.warning(f"Error fetching {index_name} from NSE: {e}")
        
        return None
    
    def get_available_indices(self) -> List[Dict[str, str]]:
        """Get list of available indices"""
        indices = [
            {'name': 'Nifty 50', 'symbol': '^NSEI', 'exchange': 'NSE'},
            {'name': 'Nifty Next 50', 'symbol': '^NSEI50', 'exchange': 'NSE'},
            {'name': 'Nifty Mid Cap 150', 'symbol': '^NIFTYMIDCAP150', 'exchange': 'NSE'},
            {'name': 'Nifty Small Cap 250', 'symbol': '^NIFTYSMLCAP250', 'exchange': 'NSE'},
            {'name': 'Bank Nifty', 'symbol': '^NSEBANK', 'exchange': 'NSE'},
            {'name': 'Nifty IT', 'symbol': '^CNXIT', 'exchange': 'NSE'},
            {'name': 'Nifty Pharma', 'symbol': '^CNXPHARMA', 'exchange': 'NSE'},
            {'name': 'Nifty FMCG', 'symbol': '^CNXFMCG', 'exchange': 'NSE'},
            {'name': 'Nifty Auto', 'symbol': '^CNXAUTO', 'exchange': 'NSE'},
            {'name': 'Nifty Metal', 'symbol': '^CNXMETAL', 'exchange': 'NSE'},
            {'name': 'Nifty Energy', 'symbol': '^CNXENERGY', 'exchange': 'NSE'},
            {'name': 'Nifty Realty', 'symbol': '^CNXREALTY', 'exchange': 'NSE'},
            {'name': 'Nifty PSU Bank', 'symbol': '^CNXPSUBANK', 'exchange': 'NSE'},
            {'name': 'Nifty Private Bank', 'symbol': '^CNXPVTBNK', 'exchange': 'NSE'},
            {'name': 'Sensex', 'symbol': '^BSESN', 'exchange': 'BSE'},
        ]
        return indices
    
    def get_stock_exchange(self, symbol: str) -> str:
        """Determine exchange from symbol"""
        if symbol.endswith('.NS'):
            return 'NSE'
        elif symbol.endswith('.BO'):
            return 'BSE'
        elif symbol.startswith('^'):
            if symbol.startswith('^BSE'):
                return 'BSE'
            else:
                return 'NSE'
        else:
            return 'NSE'


# ============================================================================
# MULTI-SOURCE DATA FETCHER
# ============================================================================

class MultiSourceDataFetcher:
    """Fetch data from multiple sources with fallback"""
    
    def __init__(self, config: Optional[Dict] = None, data_loader: Optional['DataLoader'] = None):
        self.config = config or {}
        self.data_loader = data_loader  # Reference to DataLoader for timeout wrapper
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
    
    def _fetch_yfinance_with_timeout(self, func, timeout=5, *args, **kwargs):
        """Execute yfinance function with timeout to prevent hanging"""
        if self.data_loader:
            return self.data_loader._fetch_yfinance_with_timeout(func, timeout, *args, **kwargs)
        else:
            # Fallback if no data_loader reference
            def target():
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    return e
            
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(target)
                try:
                    result = future.result(timeout=timeout)
                    if isinstance(result, Exception):
                        raise result
                    return result
                except FutureTimeoutError:
                    logger.warning(f"yfinance operation timed out after {timeout}s")
                    future.cancel()
                    raise TimeoutError(f"Data fetch timed out after {timeout} seconds")
                except Exception:
                    raise
    
    def get_stock_price(self, symbol: str) -> Optional[Dict]:
        """Get stock price from multiple sources with fallback"""
        try:
            ticker = yf.Ticker(symbol)
            # Fetch info with timeout to prevent hanging
            try:
                info = self._fetch_yfinance_with_timeout(lambda: ticker.info, timeout=5)
            except (TimeoutError, FutureTimeoutError):
                logger.debug(f"Timeout fetching price info for {symbol}")
                info = None
            
            if not info:
                raise ValueError("No info available")
            
            price = info.get('regularMarketPrice') or info.get('currentPrice') or info.get('previousClose')
            if price and price > 0:
                return {
                    'price': float(price),
                    'change': info.get('regularMarketChange', 0) or 0,
                    'change_pct': info.get('regularMarketChangePercent', 0) or 0,
                    'source': 'yahoo'
                }
        except Exception as e:
            logger.debug(f"Yahoo Finance info failed for {symbol}: {e}")
        
        try:
            ticker = yf.Ticker(symbol)
            # Fetch history with timeout to prevent hanging
            try:
                hist = self._fetch_yfinance_with_timeout(ticker.history, timeout=5, period="2d")
            except (TimeoutError, FutureTimeoutError):
                logger.debug(f"Timeout fetching price history for {symbol}")
                hist = pd.DataFrame()
            
            if not hist.empty and len(hist) > 0:
                latest = hist.iloc[-1]
                prev = hist.iloc[-2] if len(hist) > 1 else latest
                change_pct = ((latest['Close'] - prev['Close']) / prev['Close']) * 100 if prev['Close'] > 0 else 0
                return {
                    'price': float(latest['Close']),
                    'change': float(latest['Close'] - prev['Close']),
                    'change_pct': float(change_pct),
                    'source': 'yahoo_historical'
                }
        except Exception as e:
            logger.debug(f"Yahoo historical failed for {symbol}: {e}")
        
        return None
    
    def get_market_indices(self) -> Dict[str, Optional[Dict]]:
        """Get market indices from multiple sources"""
        indices = {}
        
        yahoo_symbols = {
            'Nifty 50': '^NSEI',
            'Bank Nifty': '^NSEBANK',
            'Sensex': '^BSESN',
            'Nifty IT': '^CNXIT',
            'Nifty Pharma': '^CNXPHARMA'
        }
        
        for name, symbol in yahoo_symbols.items():
            if name not in indices:
                try:
                    ticker = yf.Ticker(symbol)
                    # Fetch with timeout to prevent hanging
                    try:
                        hist = self._fetch_yfinance_with_timeout(ticker.history, timeout=5, period="2d")
                    except (TimeoutError, FutureTimeoutError):
                        logger.debug(f"Timeout fetching index data for {symbol}")
                        continue
                    
                    if not hist.empty and len(hist) >= 2:
                        latest = hist.iloc[-1]
                        prev = hist.iloc[-2]
                        change_pct = ((latest['Close'] - prev['Close']) / prev['Close']) * 100 if prev['Close'] > 0 else 0
                        indices[name] = {
                            'price': float(latest['Close']),
                            'change_pct': float(change_pct),
                            'source': 'yahoo'
                        }
                except Exception as e:
                    logger.debug(f"Yahoo Finance failed for {name}: {e}")
        
        return indices
    
    def get_fii_dii_data(self) -> Optional[Dict]:
        """Get FII/DII data from multiple sources"""
        try:
            session = requests.Session()
            session.headers.update({
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                'Accept': 'application/json'
            })
            session.get('https://www.nseindia.com', timeout=5)
            time.sleep(0.5)
            
            url = "https://www.nseindia.com/api/fiidiiTradeReact"
            response = session.get(url, timeout=8)
            
            if response.status_code == 200:
                data = response.json()
                if isinstance(data, list) and len(data) > 0:
                    fii_net = 0.0
                    dii_net = 0.0
                    date = ''
                    
                    for item in data:
                        category = item.get('category', '').upper()
                        if 'FII' in category or 'FPI' in category:
                            fii_net = float(item.get('netValue', 0))
                            date = item.get('date', '')
                        elif 'DII' in category:
                            dii_net = float(item.get('netValue', 0))
                            if not date:
                                date = item.get('date', '')
                    
                    return {
                        'fii_net': fii_net,
                        'dii_net': dii_net,
                        'date': date,
                        'source': 'nse'
                    }
        except Exception as e:
            logger.warning(f"NSE FII/DII failed: {e}")
        
        return None
    
    def get_market_news(self, limit: int = 5) -> List[Dict]:
        """Get market news (currently disabled; return empty list)."""
        return []
    
    def get_ohlcv_data(self, symbol: str, period: str = "3mo") -> Optional:
        """Get OHLCV data - primarily from Yahoo Finance"""
        try:
            ticker = yf.Ticker(symbol)
            data = ticker.history(period=period)
            if not data.empty:
                return data
        except Exception as e:
            logger.debug(f"Failed to get OHLCV for {symbol}: {e}")
        
        return None
        
        try:
            with open(self.db_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data.get('last_updated')
        except Exception:
            return None
