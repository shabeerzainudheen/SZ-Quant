"""
Intraday Trading Signal Generator
Generates pre-market trading signals using multiple data sources:
- Global market sentiment (SGX Nifty, Dow Futures, Asian indices)
- Pre-market data (FII/DII activity, OI buildup, volume)
- Technical indicators (RSI, MACD, support/resistance)
- News sentiment (corporate, sectoral, macro)
- Volatility (India VIX, IV skew)
- Market breadth (advancers/decliners)
"""
import logging
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Callable
from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as FutureTimeoutError
import threading

import numpy as np
import pandas as pd
import requests
import yfinance as yf

from quantdesk.data import DataLoader, IndexData, MultiSourceDataFetcher
from quantdesk.core import TechnicalSignals

logger = logging.getLogger(__name__)


class GlobalMarketData:
    """Fetch global market sentiment data"""
    
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
    
    def _fetch_yfinance_with_timeout(self, func, timeout=5, *args, **kwargs):
        """Execute yfinance function with timeout to prevent hanging"""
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
    
    def get_sgx_nifty(self) -> Optional[Dict]:
        """Get SGX Nifty futures data (pre-market indicator)"""
        # Try multiple symbols (NIFTY=F often fails, so try alternatives first)
        symbols = ["^NSEI", "NSEI.BO", "NIFTY=F"]
        
        for symbol in symbols:
            try:
                ticker = yf.Ticker(symbol)
                # Fetch with timeout to prevent hanging
                try:
                    data = self._fetch_yfinance_with_timeout(ticker.history, timeout=5, period="2d")
                except (TimeoutError, FutureTimeoutError):
                    logger.debug(f"Timeout fetching SGX Nifty with {symbol}")
                    continue
                
                if data.empty or len(data) < 1:
                    continue
                
                latest = data.iloc[-1]
                prev_close = data.iloc[-2]['Close'] if len(data) > 1 else latest['Close']
                
                change_pct = ((latest['Close'] - prev_close) / prev_close) * 100
                
                return {
                    'symbol': 'SGX Nifty',
                    'price': float(latest['Close']),
                    'change_pct': float(change_pct),
                    'volume': int(latest['Volume']) if 'Volume' in latest else 0,
                    'timestamp': latest.name.isoformat() if hasattr(latest.name, 'isoformat') else str(latest.name)
                }
            except Exception as e:
                logger.debug(f"Failed to fetch SGX Nifty with {symbol}: {e}")
                continue
        
        logger.warning("Failed to fetch SGX Nifty from all sources")
        return None
    
    def get_dow_futures(self) -> Optional[Dict]:
        """Get Dow Jones Futures data"""
        # Try multiple symbols
        symbols = ["YM=F", "^DJI", "DIA"]
        
        for symbol in symbols:
            try:
                ticker = yf.Ticker(symbol)
                # Fetch with timeout to prevent hanging
                try:
                    data = self._fetch_yfinance_with_timeout(ticker.history, timeout=5, period="2d")
                except (TimeoutError, FutureTimeoutError):
                    logger.debug(f"Timeout fetching Dow Futures with {symbol}")
                    continue
                
                if data.empty or len(data) < 1:
                    continue
                
                latest = data.iloc[-1]
                prev_close = data.iloc[-2]['Close'] if len(data) > 1 else latest['Close']
                change_pct = ((latest['Close'] - prev_close) / prev_close) * 100
                
                return {
                    'symbol': 'Dow Futures',
                    'price': float(latest['Close']),
                    'change_pct': float(change_pct),
                    'volume': int(latest['Volume']) if 'Volume' in latest else 0,
                    'timestamp': latest.name.isoformat() if hasattr(latest.name, 'isoformat') else str(latest.name)
                }
            except Exception as e:
                logger.debug(f"Failed to fetch Dow Futures with {symbol}: {e}")
                continue
        
        logger.warning("Failed to fetch Dow Futures from all sources")
        return None
    
    def get_asian_indices(self) -> Dict[str, Optional[Dict]]:
        """Get Asian market indices"""
        # Use alternative symbols that are more reliable
        indices = {
            '^N225': 'Nikkei 225',  # Try with ^ prefix
            '^HSI': 'Hang Seng',    # Try with ^ prefix
            '000001.SS': 'Shanghai Composite',
            '^KS11': 'KOSPI',       # Try with ^ prefix
        }
        
        # Fallback symbols
        fallback = {
            'Nikkei 225': ['^N225', 'N225'],
            'Hang Seng': ['^HSI', 'HSI'],
            'Shanghai Composite': ['000001.SS'],
            'KOSPI': ['^KS11', 'KS11']
        }
        
        results = {}
        for symbol, name in indices.items():
            symbols_to_try = [symbol] + fallback.get(name, [])
            fetched = False
            
            for sym in symbols_to_try:
                try:
                    ticker = yf.Ticker(sym)
                    # Fetch with timeout to prevent hanging
                    try:
                        data = self._fetch_yfinance_with_timeout(ticker.history, timeout=5, period="2d")
                    except (TimeoutError, FutureTimeoutError):
                        logger.debug(f"Timeout fetching Asian index {sym}")
                        continue
                    
                    if data.empty or len(data) < 2:
                        continue
                    
                    latest = data.iloc[-1]
                    prev_close = data.iloc[-2]['Close']
                    change_pct = ((latest['Close'] - prev_close) / prev_close) * 100
                    
                    results[name] = {
                        'symbol': name,
                        'price': float(latest['Close']),
                        'change_pct': float(change_pct),
                        'volume': int(latest['Volume']) if 'Volume' in latest else 0
                    }
                    fetched = True
                    break
                except Exception as e:
                    logger.debug(f"Failed to fetch {name} with {sym}: {e}")
                    continue
            
            if not fetched:
                logger.warning(f"Failed to fetch {name} from all sources")
                results[name] = None
        
        return results
    
    def get_global_sentiment_score(self) -> Tuple[float, Dict]:
        """Calculate overall global market sentiment score (-100 to +100)"""
        data = {}
        scores = []
        weights = []
        
        # SGX Nifty (most important for Indian markets)
        sgx = self.get_sgx_nifty()
        if sgx:
            data['sgx_nifty'] = sgx
            # SGX Nifty change weighted heavily (0-100 scale)
            score = min(100, max(-100, sgx['change_pct'] * 10))
            scores.append(score)
            weights.append(0.5)  # 50% weight
        
        # Dow Futures
        dow = self.get_dow_futures()
        if dow:
            data['dow_futures'] = dow
            score = min(100, max(-100, dow['change_pct'] * 10))
            scores.append(score)
            weights.append(0.2)  # 20% weight
        
        # Asian indices
        asian = self.get_asian_indices()
        data['asian_indices'] = asian
        asian_scores = []
        for name, idx_data in asian.items():
            if idx_data:
                score = min(100, max(-100, idx_data['change_pct'] * 10))
                asian_scores.append(score)
        
        if asian_scores:
            avg_asian = np.mean(asian_scores)
            scores.append(avg_asian)
            weights.append(0.3)  # 30% weight
        
        # Calculate weighted average
        if scores and weights:
            total_weight = sum(weights)
            if total_weight > 0:
                final_score = sum(s * w for s, w in zip(scores, weights)) / total_weight
            else:
                final_score = 0.0
        else:
            # If no data available, return neutral
            final_score = 0.0
            logger.warning("No global market data available, using neutral sentiment")
        
        return float(final_score), data


class PreMarketData:
    """Fetch pre-market and institutional data"""
    
    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        self.data_loader = DataLoader(config)
        self.multi_source = MultiSourceDataFetcher(config, data_loader=self.data_loader)
    
    def _fetch_yfinance_with_timeout(self, func, timeout=5, *args, **kwargs):
        """Wrapper for yfinance calls with timeout"""
        if self.data_loader and hasattr(self.data_loader, '_fetch_yfinance_with_timeout'):
            return self.data_loader._fetch_yfinance_with_timeout(func, timeout, *args, **kwargs)
        else:
            # Fallback implementation
            import threading
            
            result = [None]
            exception = [None]
            
            def target():
                try:
                    result[0] = func(*args, **kwargs)
                except Exception as e:
                    exception[0] = e
            
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            thread.join(timeout=timeout)
            
            if thread.is_alive():
                return None  # Timeout
            
            if exception[0]:
                raise exception[0]
            
            return result[0]
    
    def get_fii_dii_data(self) -> Optional[Dict]:
        """Get FII/DII activity data from multiple sources"""
        # Try multi-source fetcher first (includes MoneyControl and NSE)
        try:
            data = self.multi_source.get_fii_dii_data()
            if data:
                return data
        except Exception as e:
            logger.debug(f"Multi-source FII/DII failed: {e}")
        
        # Fallback to direct NSE API
        try:
            # NSE FII/DII data endpoint
            url = "https://www.nseindia.com/api/fiidiiTradeReact"
            session = requests.Session()
            session.headers.update({
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                'Accept': 'application/json'
            })
            
            # Visit main page first for cookies
            session.get('https://www.nseindia.com', timeout=5)
            time.sleep(0.5)
            
            response = session.get(url, timeout=8)
            if response.status_code == 200:
                data = response.json()
                
                # Extract latest data
                if 'data' in data and len(data['data']) > 0:
                    latest = data['data'][0]
                    
                    fii_net = float(latest.get('fii_net', 0))
                    dii_net = float(latest.get('dii_net', 0))
                    
                    return {
                        'fii_net': fii_net,
                        'dii_net': dii_net,
                        'date': latest.get('date', ''),
                        'fii_buy': float(latest.get('fii_buy', 0)),
                        'fii_sell': float(latest.get('fii_sell', 0)),
                        'dii_buy': float(latest.get('dii_buy', 0)),
                        'dii_sell': float(latest.get('dii_sell', 0)),
                        'source': 'nse'
                    }
        except Exception as e:
            logger.warning(f"Failed to fetch FII/DII data: {e}")
        
        return None
    
    def get_oi_buildup(self, symbol: str) -> Optional[Dict]:
        """Get Open Interest buildup for a symbol"""
        try:
            option_data = self.data_loader.get_option_chain(symbol)
            if not option_data:
                return None
            
            # Calculate total OI for calls and puts
            total_call_oi = 0
            total_put_oi = 0
            total_call_volume = 0
            total_put_volume = 0
            
            if 'call' in option_data:
                for strike_data in option_data['call'].values():
                    total_call_oi += strike_data.get('openInterest', 0)
                    total_call_volume += strike_data.get('volume', 0)
            
            if 'put' in option_data:
                for strike_data in option_data['put'].values():
                    total_put_oi += strike_data.get('openInterest', 0)
                    total_put_volume += strike_data.get('volume', 0)
            
            pcr = total_put_oi / total_call_oi if total_call_oi > 0 else 0
            
            return {
                'total_call_oi': total_call_oi,
                'total_put_oi': total_put_oi,
                'total_call_volume': total_call_volume,
                'total_put_volume': total_put_volume,
                'pcr': pcr,
                'oi_buildup_bullish': total_call_oi > total_put_oi * 1.2,
                'oi_buildup_bearish': total_put_oi > total_call_oi * 1.2
            }
        except Exception as e:
            logger.warning(f"Failed to get OI buildup for {symbol}: {e}")
            return None
    
    def get_premarket_volume(self, symbol: str) -> Optional[Dict]:
        """Get pre-market volume data from multiple sources"""
        # Try multi-source fetcher first
        try:
            price_data = self.multi_source.get_stock_price(symbol)
            if price_data and 'volume' in price_data:
                return {
                    'total_volume': price_data.get('volume', 0),
                    'premarket_volume': price_data.get('volume', 0),
                    'avg_volume': price_data.get('volume', 0),
                    'volume_surge': False,
                    'source': price_data.get('source', 'unknown')
                }
        except Exception as e:
            logger.debug(f"Multi-source volume failed for {symbol}: {e}")
        
        # Fallback to Yahoo Finance
        try:
            # Get today's data with 1-minute intervals
            ticker = yf.Ticker(symbol)
            # Fetch with timeout to prevent hanging
            try:
                data = self._fetch_yfinance_with_timeout(ticker.history, timeout=5, period="1d", interval="1m")
            except (TimeoutError, FutureTimeoutError):
                logger.debug(f"Timeout fetching pre-market volume for {symbol}")
                return None
            
            if data.empty:
                return None
            
            # Calculate pre-market volume (before 9:15 AM IST)
            # Note: yfinance data is in UTC, need to adjust for IST
            premarket_data = data[data.index.hour < 9] if len(data) > 0 else pd.DataFrame()
            
            total_volume = int(data['Volume'].sum())
            premarket_volume = int(premarket_data['Volume'].sum()) if not premarket_data.empty else 0
            
            avg_volume = total_volume / len(data) if len(data) > 0 else 0
            
            return {
                'total_volume': total_volume,
                'premarket_volume': premarket_volume,
                'avg_volume': avg_volume,
                'volume_surge': premarket_volume > avg_volume * 2,
                'source': 'yahoo'
            }
        except Exception as e:
            logger.warning(f"Failed to get pre-market volume for {symbol}: {e}")
            return None


class VolatilityData:
    """Fetch volatility indicators"""
    
    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        self.data_loader = DataLoader(config) if config else None
    
    def get_india_vix(self) -> Optional[Dict]:
        """Get India VIX data"""
        try:
            # India VIX symbol
            ticker = yf.Ticker("^INDIAVIX")
            data = ticker.history(period="5d")
            
            if data.empty:
                return None
            
            latest = data.iloc[-1]
            prev_close = data.iloc[-2]['Close'] if len(data) > 1 else latest['Close']
            
            change_pct = ((latest['Close'] - prev_close) / prev_close) * 100
            
            # VIX interpretation
            vix_level = latest['Close']
            if vix_level < 15:
                sentiment = 'low_volatility'
            elif vix_level < 25:
                sentiment = 'normal_volatility'
            else:
                sentiment = 'high_volatility'
            
            return {
                'vix': float(vix_level),
                'change_pct': float(change_pct),
                'sentiment': sentiment,
                'timestamp': latest.name.isoformat() if hasattr(latest.name, 'isoformat') else str(latest.name)
            }
        except Exception as e:
            logger.warning(f"Failed to fetch India VIX: {e}")
            return None
    
    def get_iv_skew(self, symbol: str) -> Optional[Dict]:
        """Calculate Implied Volatility skew and surface for a symbol"""
        try:
            option_data = self.data_loader.get_option_chain(symbol) if self.data_loader else None
            if not option_data:
                return None
            
            # Get current price
            current_price = self.data_loader.get_current_price(symbol) if self.data_loader else None
            if not current_price:
                return None
            
            # Build IV surface (strike vs IV for calls and puts)
            call_ivs = {}  # {strike: iv}
            put_ivs = {}   # {strike: iv}
            
            if 'call' in option_data and 'put' in option_data:
                # Collect IVs for all strikes
                strikes = sorted([float(s) for s in option_data['call'].keys()])
                
                for strike in strikes:
                    strike_str = str(strike)
                    if strike_str in option_data['call']:
                        call_iv = option_data['call'][strike_str].get('impliedVolatility', 0)
                        if call_iv and call_iv > 0:
                            call_ivs[strike] = call_iv
                    
                    if strike_str in option_data['put']:
                        put_iv = option_data['put'][strike_str].get('impliedVolatility', 0)
                        if put_iv and put_iv > 0:
                            put_ivs[strike] = put_iv
                
                # Find ATM strike
                atm_strike = min(strikes, key=lambda x: abs(x - current_price))
                atm_iv = call_ivs.get(atm_strike) or put_ivs.get(atm_strike)
                
                if not atm_iv:
                    return None
                
                # Calculate IV skew (smile/skew)
                # Get OTM strikes (5% OTM)
                otm_call_strikes = [s for s in strikes if s > current_price * 1.05]
                otm_put_strikes = [s for s in strikes if s < current_price * 0.95]
                
                otm_call_iv = None
                otm_put_iv = None
                
                if otm_call_strikes:
                    # Get closest OTM call
                    closest_otm_call = min(otm_call_strikes, key=lambda x: abs(x - current_price * 1.05))
                    otm_call_iv = call_ivs.get(closest_otm_call)
                
                if otm_put_strikes:
                    # Get closest OTM put
                    closest_otm_put = max(otm_put_strikes, key=lambda x: abs(x - current_price * 0.95))
                    otm_put_iv = put_ivs.get(closest_otm_put)
                
                # Calculate skew metrics
                call_skew = (otm_call_iv - atm_iv) / atm_iv if (atm_iv and otm_call_iv) else 0
                put_skew = (otm_put_iv - atm_iv) / atm_iv if (atm_iv and otm_put_iv) else 0
                skew_ratio = call_skew / put_skew if (put_skew != 0 and put_skew) else 0
                
                # Calculate IV term structure (if multiple expiries available)
                # For now, use single expiry, but structure allows expansion
                iv_surface = {
                    'calls': call_ivs,
                    'puts': put_ivs,
                    'atm_strike': atm_strike,
                    'atm_iv': atm_iv
                }
                
                # Interpolate IV for any strike (linear interpolation)
                def interpolate_iv(strike: float, option_type: str = 'call') -> float:
                    """Interpolate IV for a given strike"""
                    iv_dict = call_ivs if option_type == 'call' else put_ivs
                    if not iv_dict:
                        return atm_iv if atm_iv else 0.3
                    
                    strikes_sorted = sorted(iv_dict.keys())
                    if strike <= strikes_sorted[0]:
                        return iv_dict[strikes_sorted[0]]
                    if strike >= strikes_sorted[-1]:
                        return iv_dict[strikes_sorted[-1]]
                    
                    # Linear interpolation
                    for i in range(len(strikes_sorted) - 1):
                        if strikes_sorted[i] <= strike <= strikes_sorted[i + 1]:
                            s1, s2 = strikes_sorted[i], strikes_sorted[i + 1]
                            iv1, iv2 = iv_dict[s1], iv_dict[s2]
                            if s2 == s1:
                                return iv1
                            return iv1 + (iv2 - iv1) * (strike - s1) / (s2 - s1)
                    
                    return atm_iv if atm_iv else 0.3
                
                return {
                    'atm_iv': atm_iv,
                    'otm_call_iv': otm_call_iv,
                    'otm_put_iv': otm_put_iv,
                    'call_skew': call_skew,
                    'put_skew': put_skew,
                    'skew_ratio': skew_ratio,
                    'bearish_skew': put_skew > call_skew * 1.2 if (call_skew and put_skew) else False,
                    'bullish_skew': call_skew > put_skew * 1.2 if (call_skew and put_skew) else False,
                    'iv_surface': iv_surface,
                    'interpolate_iv': interpolate_iv  # Function to interpolate IV for any strike
                }
        except Exception as e:
            logger.warning(f"Failed to calculate IV skew for {symbol}: {e}")
            return None


class MarketBreadth:
    """Calculate market breadth indicators"""
    
    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        self.data_loader = DataLoader(config) if config else None
    
    def get_nifty_breadth(self) -> Optional[Dict]:
        """Get Nifty 50 market breadth (advancers/decliners)"""
        try:
            # Nifty 50 stocks
            nifty_stocks = [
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
            
            advancers = 0
            decliners = 0
            unchanged = 0
            
            for symbol in nifty_stocks[:20]:  # Sample first 20 for speed
                try:
                    ticker = yf.Ticker(symbol)
                    # Fetch with timeout to prevent hanging
                    try:
                        data = self._fetch_yfinance_with_timeout(ticker.history, timeout=3, period="2d")
                    except (TimeoutError, FutureTimeoutError):
                        logger.debug(f"Timeout fetching breadth data for {symbol}")
                        continue
                    
                    if len(data) >= 2:
                        prev_close = data.iloc[-2]['Close']
                        current_price = data.iloc[-1]['Close']
                        
                        change_pct = ((current_price - prev_close) / prev_close) * 100
                        
                        if change_pct > 0.1:
                            advancers += 1
                        elif change_pct < -0.1:
                            decliners += 1
                        else:
                            unchanged += 1
                except Exception:
                    continue
            
            total = advancers + decliners + unchanged
            if total == 0:
                return None
            
            advance_decline_ratio = advancers / decliners if decliners > 0 else advancers
            
            return {
                'advancers': advancers,
                'decliners': decliners,
                'unchanged': unchanged,
                'advance_decline_ratio': advance_decline_ratio,
                'breadth_bullish': advance_decline_ratio > 1.5,
                'breadth_bearish': advance_decline_ratio < 0.67
            }
        except Exception as e:
            logger.warning(f"Failed to calculate market breadth: {e}")
            return None


class IntradaySignalGenerator:
    """Main class for generating intraday trading signals"""
    
    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        self.global_markets = GlobalMarketData()
        self.pre_market = PreMarketData(config)
        self.volatility = VolatilityData(config)
        self.market_breadth = MarketBreadth(config)
        self.tech_signals = TechnicalSignals(config)
        self.data_loader = DataLoader(config)
        self.index_data = IndexData()
        self.multi_source = MultiSourceDataFetcher(config, data_loader=self.data_loader)
        self._market_data_cache = {}
        self._cache_lock = threading.Lock()
        self._cache_timestamp = None
        # Dynamic cache TTL: 1 minute during market hours, 5 minutes otherwise
        self._cache_ttl = 60  # Default 1 minute for intraday freshness
    
    def _get_cached_market_data(self) -> Dict:
        """Get market-wide data (cached for performance with dynamic TTL based on market hours)"""
        current_time = time.time()
        
        # Dynamic cache TTL based on market hours
        # Check if current time is during market hours (9:15 AM - 3:30 PM IST)
        from datetime import datetime
        import pytz
        try:
            ist = pytz.timezone('Asia/Kolkata')
            current_time_ist = datetime.now(ist)
            hour = current_time_ist.hour
            minute = current_time_ist.minute
            
            # Market hours: 9:15 AM - 3:30 PM IST
            is_market_hours = (hour == 9 and minute >= 15) or (9 < hour < 15) or (hour == 15 and minute <= 30)
            
            if is_market_hours:
                cache_ttl = 60  # 1 minute during market hours for freshness
            else:
                cache_ttl = 300  # 5 minutes outside market hours
        except Exception:
            # Fallback to default if timezone check fails
            cache_ttl = 60
        
        # Check if cache is valid
        with self._cache_lock:
            if (self._cache_timestamp and 
                (current_time - self._cache_timestamp) < cache_ttl and
                self._market_data_cache):
                return self._market_data_cache
        
        # Fetch market-wide data in parallel
        market_data = {}
        
        def fetch_global():
            try:
                return self.global_markets.get_global_sentiment_score()
            except Exception as e:
                logger.debug(f"Failed to fetch global markets: {e}")
                return (50, {})
        
        def fetch_fii_dii():
            try:
                return self.pre_market.get_fii_dii_data()
            except Exception as e:
                logger.debug(f"Failed to fetch FII/DII: {e}")
                return None
        
        def fetch_vix():
            try:
                return self.volatility.get_india_vix()
            except Exception as e:
                logger.debug(f"Failed to fetch VIX: {e}")
                return None
        
        def fetch_breadth():
            try:
                return self.market_breadth.get_nifty_breadth()
            except Exception as e:
                logger.debug(f"Failed to fetch market breadth: {e}")
                return None
        
        # Fetch in parallel
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {
                executor.submit(fetch_global): 'global',
                executor.submit(fetch_fii_dii): 'fii_dii',
                executor.submit(fetch_vix): 'vix',
                executor.submit(fetch_breadth): 'breadth'
            }
            
            for future in as_completed(futures):
                key = futures[future]
                try:
                    result = future.result(timeout=8)  # Reduced timeout
                    market_data[key] = result
                except Exception as e:
                    logger.debug(f"Error fetching {key}: {e}")
                    market_data[key] = None
        
        # Cache the results
        with self._cache_lock:
            self._market_data_cache = market_data
            self._cache_timestamp = current_time
        
        return market_data
    
    def generate_signal(self, symbol: str, cached_market_data: Optional[Dict] = None) -> Dict:
        """Generate comprehensive intraday signal for a symbol"""
        signal = {
            'symbol': symbol,
            'timestamp': datetime.now().isoformat(),
            'signal_type': 'INTRADAY',
            'data_sources': {},
            'scores': {},
            'final_signal': 'NEUTRAL',
            'confidence': 0.0,
            'reasoning': []
        }
        
        # Get cached market data if not provided
        if cached_market_data is None:
            cached_market_data = self._get_cached_market_data()
        
        # 1. Global Market Sentiment (from cache)
        if cached_market_data.get('global'):
            global_score, global_data = cached_market_data['global']
            signal['data_sources']['global_markets'] = global_data
            # Global score is -100 to +100, convert to 0-100 scale (centered at 50)
            # -100 -> 0, 0 -> 50, +100 -> 100
            normalized_global = 50 + (global_score / 2)  # Convert -100/+100 to 0-100
            normalized_global = max(0, min(100, normalized_global))  # Clamp to 0-100
            signal['scores']['global_sentiment'] = normalized_global
            signal['reasoning'].append(f"Global sentiment: {normalized_global:.1f}/100 (raw: {global_score:.1f})")
        else:
            signal['scores']['global_sentiment'] = 50  # Neutral fallback
            signal['reasoning'].append("Global sentiment: Data unavailable")
        
        # 2. Pre-market Data (with error handling)
        try:
            oi_data = self.pre_market.get_oi_buildup(symbol)
            if oi_data:
                signal['data_sources']['oi_buildup'] = oi_data
                oi_score = 50  # Neutral base
                if oi_data.get('oi_buildup_bullish'):
                    oi_score = 70
                elif oi_data.get('oi_buildup_bearish'):
                    oi_score = 30
                signal['scores']['oi_sentiment'] = oi_score
                signal['reasoning'].append(f"OI buildup: {'Bullish' if oi_score > 50 else 'Bearish' if oi_score < 50 else 'Neutral'}")
            else:
                signal['scores']['oi_sentiment'] = 50  # Neutral fallback
        except Exception as e:
            logger.debug(f"Failed to get OI buildup for {symbol}: {e}")
            signal['scores']['oi_sentiment'] = 50  # Neutral fallback
        
        try:
            volume_data = self.pre_market.get_premarket_volume(symbol)
            if volume_data:
                signal['data_sources']['premarket_volume'] = volume_data
                if volume_data.get('volume_surge'):
                    signal['reasoning'].append("Pre-market volume surge detected")
        except Exception as e:
            logger.debug(f"Failed to get pre-market volume for {symbol}: {e}")
        
        # 3. Volatility (from cache)
        vix_data = cached_market_data.get('vix')
        if vix_data:
            signal['data_sources']['vix'] = vix_data
            # High VIX can indicate fear (bearish) or opportunity (volatile moves)
            vix_score = 50
            if vix_data.get('vix', 0) > 25:
                vix_score = 40  # High volatility suggests caution
            elif vix_data.get('vix', 0) < 15:
                vix_score = 60  # Low volatility suggests stability
            signal['scores']['vix_sentiment'] = vix_score
            signal['reasoning'].append(f"VIX: {vix_data.get('vix', 0):.1f} ({vix_data.get('sentiment', 'Neutral')})")
        else:
            signal['scores']['vix_sentiment'] = 50  # Neutral fallback
        
        try:
            iv_skew_data = self.volatility.get_iv_skew(symbol)
            if iv_skew_data:
                signal['data_sources']['iv_skew'] = iv_skew_data
                skew_score = 50
                if iv_skew_data.get('bearish_skew'):
                    skew_score = 35
                elif iv_skew_data.get('bullish_skew'):
                    skew_score = 65
                signal['scores']['iv_skew_sentiment'] = skew_score
                signal['reasoning'].append(f"IV Skew: {'Bearish' if skew_score < 50 else 'Bullish' if skew_score > 50 else 'Neutral'}")
            else:
                signal['scores']['iv_skew_sentiment'] = 50  # Neutral fallback
        except Exception as e:
            logger.debug(f"Failed to get IV skew for {symbol}: {e}")
            signal['scores']['iv_skew_sentiment'] = 50  # Neutral fallback
        
        # 4. Technical Indicators (with error handling)
        try:
            # Use 3 months for faster data fetching (sufficient for intraday signals)
            df = self.data_loader.get_ohlcv(symbol, period="3mo")
            if not df.empty and len(df) > 50:
                tech_sigs = self.tech_signals.analyze(df)
                signal['data_sources']['technical'] = tech_sigs
                
                # Calculate technical score from actual signal tuples
                # TechnicalSignals.analyze() returns: {signal_name: (triggered: bool, strength: float, reason: str)}
                tech_score = 50  # Neutral base
                tech_reasons = []
                
                # Check RSI signal (more sensitive)
                rsi_sig = tech_sigs.get('rsi', (False, 0, ''))
                if isinstance(rsi_sig, tuple) and len(rsi_sig) >= 3:
                    rsi_triggered, rsi_strength, rsi_reason = rsi_sig
                    if rsi_triggered:
                        if 'oversold' in rsi_reason.lower():
                            tech_score = 50 + (rsi_strength * 35)  # 50-85 range (more aggressive)
                            tech_reasons.append("RSI Oversold")
                        elif 'overbought' in rsi_reason.lower():
                            tech_score = 50 - (rsi_strength * 35)  # 15-50 range (more aggressive)
                            tech_reasons.append("RSI Overbought")
                
                # Check Breakout signal (highest priority)
                breakout_sig = tech_sigs.get('breakout', (False, 0, ''))
                if isinstance(breakout_sig, tuple) and len(breakout_sig) >= 3:
                    breakout_triggered, breakout_strength, breakout_reason = breakout_sig
                    if breakout_triggered:
                        tech_score = 50 + (breakout_strength * 45)  # 50-95 range (more aggressive)
                        tech_reasons.append("Breakout detected")
                
                # Check MACD signal
                macd_sig = tech_sigs.get('macd', (False, 0, ''))
                if isinstance(macd_sig, tuple) and len(macd_sig) >= 3:
                    macd_triggered, macd_strength, macd_reason = macd_sig
                    if macd_triggered:
                        if 'bullish' in macd_reason.lower() or 'crossover' in macd_reason.lower():
                            # Only update if no stronger signal already set
                            if tech_score < 65:
                                tech_score = 50 + (macd_strength * 25)  # 50-75 range
                                tech_reasons.append("MACD Bullish")
                        elif 'bearish' in macd_reason.lower():
                            if tech_score > 35:
                                tech_score = 50 - (macd_strength * 25)  # 25-50 range
                                tech_reasons.append("MACD Bearish")
                
                # Check Bollinger Bands
                bb_sig = tech_sigs.get('bollinger', (False, 0, ''))
                if isinstance(bb_sig, tuple) and len(bb_sig) >= 3:
                    bb_triggered, bb_strength, bb_reason = bb_sig
                    if bb_triggered:
                        if 'upper' in bb_reason.lower() or 'breakout' in bb_reason.lower():
                            if tech_score < 70:
                                tech_score = 50 + (bb_strength * 20)  # 50-70 range
                                tech_reasons.append("BB Breakout")
                        elif 'lower' in bb_reason.lower() or 'oversold' in bb_reason.lower():
                            if tech_score > 30:
                                tech_score = 50 - (bb_strength * 20)  # 30-50 range
                                tech_reasons.append("BB Oversold")
                
                # Check Volume signal (confirmation)
                volume_sig = tech_sigs.get('volume', (False, 0, ''))
                if isinstance(volume_sig, tuple) and len(volume_sig) >= 3:
                    volume_triggered, volume_strength, volume_reason = volume_sig
                    if volume_triggered and 'surge' in volume_reason.lower():
                        # Boost score if volume confirms
                        if tech_score > 50:
                            tech_score = min(100, tech_score + (volume_strength * 5))
                        elif tech_score < 50:
                            tech_score = max(0, tech_score - (volume_strength * 5))
                        tech_reasons.append("Volume Surge")
                
                # Clamp score to 0-100 range
                tech_score = max(0, min(100, tech_score))
                
                signal['scores']['technical'] = tech_score
                if tech_reasons:
                    signal['reasoning'].append(f"Technical ({tech_score:.0f}/100): {', '.join(tech_reasons)}")
                else:
                    signal['reasoning'].append(f"Technical: {tech_score:.0f}/100 (No strong signals)")
            else:
                signal['scores']['technical'] = 50  # Neutral if no data
                logger.debug(f"Insufficient technical data for {symbol}: {len(df) if not df.empty else 0} rows")
        except (ValueError, KeyError, IndexError) as e:
            signal['scores']['technical'] = 50  # Neutral on data error
            logger.warning(f"Data error getting technical data for {symbol}: {e}")
        except Exception as e:
            signal['scores']['technical'] = 50  # Neutral on error
            logger.exception(f"Unexpected error getting technical data for {symbol}: {e}")
        
        # 5. Market Breadth (from cache)
        breadth_data = cached_market_data.get('breadth')
        if breadth_data:
            signal['data_sources']['market_breadth'] = breadth_data
            breadth_score = 50
            if breadth_data.get('breadth_bullish'):
                breadth_score = 65
            elif breadth_data.get('breadth_bearish'):
                breadth_score = 35
            signal['scores']['breadth'] = breadth_score
            signal['reasoning'].append(f"Market breadth: {breadth_data.get('advancers', 0)}↑ {breadth_data.get('decliners', 0)}↓")
        else:
            signal['scores']['breadth'] = 50  # Neutral fallback
        
        # Ensure all required scores are set (default to 50 if missing)
        required_scores = ['global_sentiment', 'technical', 'oi_sentiment', 'vix_sentiment', 'iv_skew_sentiment', 'breadth']
        for score_name in required_scores:
            if score_name not in signal['scores']:
                signal['scores'][score_name] = 50  # Neutral fallback
                logger.debug(f"Missing score {score_name} for {symbol}, using neutral fallback")
        
        # Calculate final composite score with proper normalization
        try:
            scores = signal['scores']
            # Get weights from config, with defaults
            intraday_config = self.config.get('intraday_signals', {})
            default_weights = {
                'global_sentiment': 0.25,
                'technical': 0.30,
                'oi_sentiment': 0.15,
                'vix_sentiment': 0.10,
                'iv_skew_sentiment': 0.10,
                'breadth': 0.10
            }
            weights = intraday_config.get('weights', default_weights)
            
            # Normalize scores to 0-100 range using percentile rank approach
            # For single signals, use expected ranges; for batch, use percentile rank
            normalized_scores = self._normalize_scores(scores)
            
            weighted_score = 50  # Neutral base
            total_weight = 0
            
            for score_name, weight in weights.items():
                if score_name in normalized_scores:
                    # Use normalized score (already 0-100, centered at 50)
                    score_value = normalized_scores[score_name]
                    weighted_score += (score_value - 50) * weight
                    total_weight += weight
            
            # Normalize if we have some scores
            if total_weight > 0:
                # Adjust for missing data - normalize by actual weight used
                weighted_score = 50 + ((weighted_score - 50) / total_weight) * sum(weights.values())
                # Clamp to 0-100 range
                weighted_score = max(0, min(100, weighted_score))
            else:
                # If no scores available, use neutral
                weighted_score = 50
                signal['reasoning'].append("Limited data available - using neutral signal")
            
            # Determine signal with more sensitive thresholds
            # LONG: score >= 51, SHORT: score <= 49 (more sensitive than before)
            # This makes signals more actionable while still filtering out weak signals
            if weighted_score >= 51:
                signal['final_signal'] = 'LONG'
                signal['confidence'] = min(100, (weighted_score - 50) * 2)
            elif weighted_score <= 49:
                signal['final_signal'] = 'SHORT'
                signal['confidence'] = min(100, (50 - weighted_score) * 2)
            else:
                signal['final_signal'] = 'NEUTRAL'
                signal['confidence'] = max(0, 100 - abs(weighted_score - 50) * 2)
            
            # Add detailed score breakdown to reasoning
            score_breakdown = ", ".join([f"{k}: {v:.1f}" for k, v in normalized_scores.items()])
            signal['reasoning'].append(f"Score breakdown: {score_breakdown}")
            signal['reasoning'].append(f"Final composite: {weighted_score:.1f}/100")
            
            signal['composite_score'] = weighted_score
            signal['scores'] = normalized_scores  # Store normalized scores
            
            # Add current price if available (try multiple sources)
            current_price = 0
            try:
                # Try multi-source first (includes MoneyControl)
                price_data = self.multi_source.get_stock_price(symbol)
                if price_data and price_data.get('price', 0) > 0:
                    current_price = price_data['price']
                    signal['current_price'] = current_price
                    signal['price_source'] = price_data.get('source', 'unknown')
                else:
                    # Fallback to data loader
                    current_price = self.data_loader.get_current_price(symbol)
                    if current_price and current_price > 0:
                        signal['current_price'] = current_price
                        signal['price_source'] = 'dataloader'
            except Exception as e:
                logger.debug(f"Failed to get current price for {symbol}: {e}")
            
            # Extract tech_score and options_score for GUI compatibility
            tech_score = normalized_scores.get('technical', 50)
            signal['tech_score'] = tech_score
            
            # Calculate options_score from OI and IV signals
            oi_score = normalized_scores.get('oi_sentiment', 50)
            iv_score = normalized_scores.get('iv_skew_sentiment', 50)
            vix_score = normalized_scores.get('vix_sentiment', 50)
            # Weighted average of options-related scores
            options_score = (oi_score * 0.5 + iv_score * 0.3 + vix_score * 0.2)
            # Convert to -100 to +100 range (centered at 0)
            signal['options_score'] = (options_score - 50) * 2
            
            # Calculate stop loss and target using ATR if we have price data
            if current_price > 0:
                try:
                    # Get OHLCV data for ATR calculation
                    df = self.data_loader.get_ohlcv(symbol, period="3mo")
                    if not df.empty and len(df) >= 14:
                        import pandas_ta as ta
                        atr_data = ta.atr(df['High'], df['Low'], df['Close'], length=14)
                        if not atr_data.empty and not pd.isna(atr_data.iloc[-1]):
                            atr = float(atr_data.iloc[-1])
                            
                            # Calculate stop loss and target based on signal direction
                            if signal['final_signal'] == 'LONG':
                                # Stop: 1.5x ATR below, Target: 2.5x ATR above
                                signal['stop_loss'] = max(0, current_price - (1.5 * atr))
                                signal['target'] = current_price + (2.5 * atr)
                            elif signal['final_signal'] == 'SHORT':
                                # Stop: 1.5x ATR above, Target: 2.5x ATR below
                                signal['stop_loss'] = current_price + (1.5 * atr)
                                signal['target'] = max(0, current_price - (2.5 * atr))
                            else:
                                # Neutral: use percentage-based
                                signal['stop_loss'] = current_price * 0.98
                                signal['target'] = current_price * 1.02
                        else:
                            # Fallback to percentage-based
                            if signal['final_signal'] == 'LONG':
                                signal['stop_loss'] = current_price * 0.98
                                signal['target'] = current_price * 1.03
                            elif signal['final_signal'] == 'SHORT':
                                signal['stop_loss'] = current_price * 1.02
                                signal['target'] = current_price * 0.97
                            else:
                                signal['stop_loss'] = current_price * 0.98
                                signal['target'] = current_price * 1.02
                    else:
                        # Fallback to percentage-based if insufficient data
                        if signal['final_signal'] == 'LONG':
                            signal['stop_loss'] = current_price * 0.98
                            signal['target'] = current_price * 1.03
                        elif signal['final_signal'] == 'SHORT':
                            signal['stop_loss'] = current_price * 1.02
                            signal['target'] = current_price * 0.97
                        else:
                            signal['stop_loss'] = current_price * 0.98
                            signal['target'] = current_price * 1.02
                except Exception as e:
                    logger.debug(f"Failed to calculate stop loss/target for {symbol}: {e}")
                    # Fallback to percentage-based
                    if signal['final_signal'] == 'LONG':
                        signal['stop_loss'] = current_price * 0.98
                        signal['target'] = current_price * 1.03
                    elif signal['final_signal'] == 'SHORT':
                        signal['stop_loss'] = current_price * 1.02
                        signal['target'] = current_price * 0.97
                    else:
                        signal['stop_loss'] = current_price * 0.98
                        signal['target'] = current_price * 1.02
            else:
                # No price data
                signal['stop_loss'] = 0
                signal['target'] = 0
            
            # Add data_date for GUI compatibility
            if 'timestamp' in signal:
                try:
                    dt = datetime.fromisoformat(signal['timestamp'].replace('Z', '+00:00'))
                    signal['data_date'] = dt.strftime('%Y-%m-%d')
                except:
                    signal['data_date'] = datetime.now().strftime('%Y-%m-%d')
            else:
                signal['data_date'] = datetime.now().strftime('%Y-%m-%d')
            
            # Add detailed explanation
            signal['detailed_explanation'] = self._generate_detailed_explanation(signal, normalized_scores)
            signal['short_explanation'] = self._generate_short_explanation(signal)
            
            return signal
            
        except Exception as e:
            logger.error(f"Error calculating composite score for {symbol}: {e}")
            signal['error'] = str(e)
            signal['final_signal'] = 'NEUTRAL'
            signal['confidence'] = 0.0
            signal['composite_score'] = 50
            return signal
    
    def _normalize_scores(self, scores: Dict[str, float], 
                         score_batch: Optional[List[Dict[str, float]]] = None) -> Dict[str, float]:
        """
        Normalize scores using z-score or percentile rank to ensure consistent scaling.
        
        Args:
            scores: Dictionary of score_name -> score_value (0-100 range expected)
            score_batch: Optional list of score dictionaries from batch processing for percentile rank
            
        Returns:
            Dictionary of normalized scores (0-100 range, centered at 50)
        """
        normalized = {}
        
        # If we have a batch, use percentile rank for better normalization
        if score_batch and len(score_batch) > 1:
            # Collect all scores for each type
            score_arrays = {}
            for score_dict in score_batch:
                for key, value in score_dict.items():
                    if key not in score_arrays:
                        score_arrays[key] = []
                    if isinstance(value, (int, float)) and not np.isnan(value):
                        score_arrays[key].append(value)
            
            # Normalize using percentile rank
            for key, value in scores.items():
                if key in score_arrays and len(score_arrays[key]) > 1:
                    # Calculate percentile rank (0-100)
                    arr = np.array(score_arrays[key])
                    percentile = (arr <= value).sum() / len(arr) * 100
                    # Convert percentile to 0-100 score centered at 50
                    # 0th percentile -> 0, 50th percentile -> 50, 100th percentile -> 100
                    normalized[key] = percentile
                else:
                    # Fallback to original value if insufficient data
                    normalized[key] = value if isinstance(value, (int, float)) and not np.isnan(value) else 50
        else:
            # For single signals, use expected ranges and min-max normalization
            # Expected ranges for each score type (based on typical distributions)
            # Note: We use wider ranges to preserve signal strength
            expected_ranges = {
                'global_sentiment': (0, 100),  # Already normalized
                'technical': (0, 100),  # Already normalized
                'oi_sentiment': (20, 80),  # Wider range: 20-80 (was 30-70)
                'vix_sentiment': (30, 70),  # Wider range: 30-70 (was 40-60)
                'iv_skew_sentiment': (25, 75),  # Wider range: 25-75 (was 35-65)
                'breadth': (25, 75),  # Wider range: 25-75 (was 35-65)
            }
            
            for key, value in scores.items():
                if not isinstance(value, (int, float)) or np.isnan(value):
                    normalized[key] = 50  # Neutral for invalid values
                    continue
                
                # For scores already in 0-100 range, use them directly
                if key in ['global_sentiment', 'technical']:
                    normalized[key] = max(0, min(100, value))
                elif key in expected_ranges:
                    min_val, max_val = expected_ranges[key]
                    # Normalize based on expected range, but allow extrapolation
                    # This preserves signal strength while normalizing to 0-100
                    if max_val > min_val:
                        # Map value to 0-100 range
                        # Values at min_val map to 0, at max_val map to 100
                        # Values outside range are extrapolated (but clamped to 0-100)
                        normalized[key] = ((value - min_val) / (max_val - min_val)) * 100
                        normalized[key] = max(0, min(100, normalized[key]))  # Clamp to 0-100
                    else:
                        normalized[key] = 50
                else:
                    # For unknown score types, assume already normalized (0-100)
                    normalized[key] = max(0, min(100, value))
        
            return normalized
    
    def _recalculate_composite_score(self, signal: Dict) -> None:
        """Recalculate composite score for a signal (used after batch normalization)"""
        try:
            scores = signal.get('scores', {})
            # Ensure scores is a dictionary, not None
            if scores is None or not isinstance(scores, dict):
                scores = {}
                signal['scores'] = scores
            
            intraday_config = self.config.get('intraday_signals', {})
            default_weights = {
                'global_sentiment': 0.25,
                'technical': 0.30,
                'oi_sentiment': 0.15,
                'vix_sentiment': 0.10,
                'iv_skew_sentiment': 0.10,
                'breadth': 0.10
            }
            weights = intraday_config.get('weights', default_weights)
            
            # Ensure weights is a dictionary
            if weights is None or not isinstance(weights, dict):
                weights = default_weights
            
            weighted_score = 50
            total_weight = 0
            
            for score_name, weight in weights.items():
                if score_name in scores:
                    score_value = scores[score_name]
                    # Ensure score_value is a number
                    if score_value is None or not isinstance(score_value, (int, float)):
                        continue
                    weighted_score += (score_value - 50) * weight
                    total_weight += weight
            
            if total_weight > 0:
                weights_sum = sum(weights.values()) if weights else 1.0
                weighted_score = 50 + ((weighted_score - 50) / total_weight) * weights_sum
                weighted_score = max(0, min(100, weighted_score))
            else:
                weighted_score = 50
            
            # Update signal (matching thresholds from generate_signal)
            if weighted_score >= 51:
                signal['final_signal'] = 'LONG'
                signal['action'] = 'LONG'  # GUI compatibility
                signal['confidence'] = min(100, (weighted_score - 50) * 2)
            elif weighted_score <= 49:
                signal['final_signal'] = 'SHORT'
                signal['action'] = 'SHORT'  # GUI compatibility
                signal['confidence'] = min(100, (50 - weighted_score) * 2)
            else:
                signal['final_signal'] = 'NEUTRAL'
                signal['action'] = 'NEUTRAL'  # GUI compatibility
                signal['confidence'] = max(0, 100 - abs(weighted_score - 50) * 2)
            
            signal['composite_score'] = weighted_score
        except Exception as e:
            logger.warning(f"Error recalculating composite score: {e}")
            signal['composite_score'] = 50
            signal['final_signal'] = 'NEUTRAL'
            signal['action'] = 'NEUTRAL'  # GUI compatibility
            signal['confidence'] = 0.0
    
    def generate_signals_batch(self, symbols: List[str],
                               progress_callback: Optional[Callable[[int, int, str], None]] = None,
                               max_workers: int = 3) -> List[Dict]:
        """Generate signals for multiple symbols in parallel with batch normalization"""
        if not symbols:
            return []
        
        # Fetch market-wide data once (cached)
        cached_market_data = self._get_cached_market_data()
        
        signals = []
        total = len(symbols)
        
        def generate_single(symbol: str) -> Dict:
            """Generate signal for a single symbol with timeout protection"""
            try:
                # Use cached market data to avoid repeated fetches
                signal = self.generate_signal(symbol, cached_market_data=cached_market_data)
                # Ensure all required fields are present
                if 'final_signal' not in signal:
                    signal['final_signal'] = 'NEUTRAL'
                # Add 'action' field for GUI compatibility (intraday signals use 'final_signal')
                signal['action'] = signal.get('final_signal', 'NEUTRAL')
                if 'confidence' not in signal:
                    signal['confidence'] = 0.0
                if 'composite_score' not in signal:
                    signal['composite_score'] = 50.0
                # Only fetch price if not already present (to avoid redundant calls)
                if 'current_price' not in signal or signal.get('current_price', 0) == 0:
                    try:
                        price = self.data_loader.get_current_price(symbol)
                        signal['current_price'] = price if price and price > 0 else 0
                    except Exception:
                        signal['current_price'] = 0
                return signal
            except Exception as e:
                logger.warning(f"Error generating signal for {symbol}: {e}")
                # Return neutral signal quickly on error to avoid blocking
                return {
                    'symbol': symbol,
                    'timestamp': datetime.now().isoformat(),
                    'signal_type': 'INTRADAY',
                    'final_signal': 'NEUTRAL',
                    'action': 'NEUTRAL',  # GUI compatibility
                    'confidence': 0.0,
                    'composite_score': 50.0,
                    'current_price': 0,
                    'error': str(e),
                    'reasoning': [f"Error: {str(e)}"]
                }
        
        # Generate signals in parallel
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            future_to_symbol = {executor.submit(generate_single, symbol): symbol 
                               for symbol in symbols}
            
            completed = 0
            raw_signals = []  # Store raw signals for batch normalization
            for future in as_completed(future_to_symbol):
                symbol = future_to_symbol[future]
                try:
                    signal = future.result(timeout=10)  # 10s timeout per stock (optimized for performance)
                    raw_signals.append(signal)
                    completed += 1
                    if progress_callback:
                        progress_callback(completed, total, symbol)
                except Exception as e:
                    logger.warning(f"Timeout or error processing {symbol}: {e}")
                    # Return neutral signal on timeout/error to avoid blocking
                    raw_signals.append({
                        'symbol': symbol,
                        'timestamp': datetime.now().isoformat(),
                        'signal_type': 'INTRADAY',
                        'final_signal': 'NEUTRAL',
                        'action': 'NEUTRAL',
                        'confidence': 0.0,
                        'composite_score': 50.0,
                        'current_price': 0,
                        'error': str(e),
                        'reasoning': [f"Timeout or error: {str(e)}"]
                    })
                    completed += 1
                    if progress_callback:
                        progress_callback(completed, total, symbol)
        
        # Skip batch normalization - signals are already correctly calculated
        # Individual signal scores are properly normalized in generate_signal()
        # Batch recalculation was causing performance issues and is not needed
        # since we disabled percentile rank normalization
        signals = raw_signals
        
        return signals
    
    def generate_signals_from_index(self, index_name: str,
                                    progress_callback: Optional[Callable[[int, int, str], None]] = None) -> List[Dict]:
        """Generate signals for all stocks in an index"""
        stocks = self.index_data.get_stocks_from_index(index_name)
        if not stocks:
            logger.warning(f"No stocks found for index: {index_name}")
            return []
        
        logger.info(f"Generating signals for {len(stocks)} stocks from {index_name}")
        return self.generate_signals_batch(stocks, progress_callback=progress_callback)
    
    def _generate_detailed_explanation(self, signal: Dict, scores: Dict) -> str:
        """Generate detailed explanation for the signal"""
        explanations = []
        
        action = signal.get('final_signal', 'NEUTRAL')
        composite_score = signal.get('composite_score', 50)
        confidence = signal.get('confidence', 0)
        
        explanations.append(f"Signal: {action} (Score: {composite_score:.1f}/100, Confidence: {confidence:.0f}%)")
        explanations.append("")
        
        # Global sentiment
        global_score = scores.get('global_sentiment', 50)
        if global_score > 55:
            explanations.append(f"✓ Global markets are bullish ({global_score:.1f}/100) - positive sentiment from SGX Nifty and global indices")
        elif global_score < 45:
            explanations.append(f"✗ Global markets are bearish ({global_score:.1f}/100) - negative sentiment from global markets")
        else:
            explanations.append(f"→ Global markets are neutral ({global_score:.1f}/100)")
        
        # Technical analysis
        tech_score = scores.get('technical', 50)
        if tech_score > 55:
            explanations.append(f"✓ Technical indicators are bullish ({tech_score:.1f}/100) - strong momentum and breakout signals")
        elif tech_score < 45:
            explanations.append(f"✗ Technical indicators are bearish ({tech_score:.1f}/100) - weak momentum and breakdown signals")
        else:
            explanations.append(f"→ Technical indicators are neutral ({tech_score:.1f}/100) - no strong patterns detected")
        
        # Options flow
        oi_score = scores.get('oi_sentiment', 50)
        if oi_score > 55:
            explanations.append(f"✓ Options flow is bullish ({oi_score:.1f}/100) - call buying and OI buildup in calls")
        elif oi_score < 45:
            explanations.append(f"✗ Options flow is bearish ({oi_score:.1f}/100) - put buying and OI buildup in puts")
        else:
            explanations.append(f"→ Options flow is neutral ({oi_score:.1f}/100)")
        
        # VIX
        vix_score = scores.get('vix_sentiment', 50)
        if vix_score > 60:
            explanations.append(f"→ Low volatility environment ({vix_score:.1f}/100) - stable market conditions")
        elif vix_score < 40:
            explanations.append(f"⚠ High volatility environment ({vix_score:.1f}/100) - increased market uncertainty")
        
        # Market breadth
        breadth_score = scores.get('breadth', 50)
        if breadth_score > 60:
            explanations.append(f"✓ Market breadth is positive ({breadth_score:.1f}/100) - more stocks advancing than declining")
        elif breadth_score < 40:
            explanations.append(f"✗ Market breadth is negative ({breadth_score:.1f}/100) - more stocks declining than advancing")
        
        # Risk management
        if signal.get('stop_loss', 0) > 0 and signal.get('target', 0) > 0:
            current_price = signal.get('current_price', 0)
            if current_price > 0:
                stop_pct = abs((signal['stop_loss'] - current_price) / current_price * 100)
                target_pct = abs((signal['target'] - current_price) / current_price * 100)
                risk_reward = target_pct / stop_pct if stop_pct > 0 else 0
                explanations.append("")
                explanations.append(f"Risk Management:")
                explanations.append(f"  Stop Loss: ₹{signal['stop_loss']:.2f} ({stop_pct:.2f}% away)")
                explanations.append(f"  Target: ₹{signal['target']:.2f} ({target_pct:.2f}% away)")
                explanations.append(f"  Risk:Reward Ratio: 1:{risk_reward:.2f}")
        
        return "\n".join(explanations)
    
    def _generate_short_explanation(self, signal: Dict) -> str:
        """Generate short explanation for the signal"""
        action = signal.get('final_signal', 'NEUTRAL')
        composite_score = signal.get('composite_score', 50)
        confidence = signal.get('confidence', 0)
        
        if action == 'LONG':
            return f"Bullish signal with {composite_score:.0f}/100 score ({confidence:.0f}% confidence). Multiple factors suggest upward momentum."
        elif action == 'SHORT':
            return f"Bearish signal with {composite_score:.0f}/100 score ({confidence:.0f}% confidence). Multiple factors suggest downward pressure."
        else:
            return f"Neutral signal with {composite_score:.0f}/100 score. Mixed signals, wait for clearer direction."
    
    def get_market_overview(self) -> Dict:
        """Get overall market overview before market open"""
        overview = {
            'timestamp': datetime.now().isoformat(),
            'global_markets': {},
            'volatility': {},
            'market_breadth': {},
            'fii_dii': {},
            'indices': {},
            'news': [],
            'overall_sentiment': 'NEUTRAL',
            'recommendation': 'Wait for confirmation',
            'data_sources': []
        }
        
        # Global markets
        try:
            global_score, global_data = self.global_markets.get_global_sentiment_score()
            overview['global_markets'] = global_data
            overview['global_sentiment_score'] = global_score
        except Exception as e:
            logger.warning(f"Failed to get global markets: {e}")
            overview['global_sentiment_score'] = 0.0
        
        # Market indices from multiple sources
        try:
            indices = self.multi_source.get_market_indices()
            overview['indices'] = indices
            if indices:
                overview['data_sources'].append('multi_source_indices')
        except Exception as e:
            logger.debug(f"Failed to get indices: {e}")
        
        # Volatility
        try:
            vix_data = self.volatility.get_india_vix()
            if vix_data:
                overview['volatility'] = vix_data
        except Exception as e:
            logger.debug(f"Failed to get VIX: {e}")
        
        # Market breadth
        try:
            breadth_data = self.market_breadth.get_nifty_breadth()
            if breadth_data:
                overview['market_breadth'] = breadth_data
        except Exception as e:
            logger.debug(f"Failed to get market breadth: {e}")
        
        # FII/DII (from NSE)
        try:
            fii_dii = self.pre_market.get_fii_dii_data()
            if fii_dii:
                overview['fii_dii'] = fii_dii
                if 'source' in fii_dii:
                    overview['data_sources'].append(f"fii_dii_{fii_dii['source']}")
        except Exception as e:
            logger.debug(f"Failed to get FII/DII: {e}")
        
        # Market news (disabled)
        try:
            news = self.multi_source.get_market_news(limit=5)
            if news:
                overview['news'] = news
                overview['data_sources'].append('news')
        except Exception as e:
            logger.debug(f"Failed to get news: {e}")
        
        # Overall sentiment
        global_score = overview.get('global_sentiment_score', 0)
        if global_score > 20:
            overview['overall_sentiment'] = 'BULLISH'
            overview['recommendation'] = 'Look for long opportunities'
        elif global_score < -20:
            overview['overall_sentiment'] = 'BEARISH'
            overview['recommendation'] = 'Be cautious, consider shorts'
        else:
            overview['overall_sentiment'] = 'NEUTRAL'
            overview['recommendation'] = 'Wait for market confirmation'
        
        return overview

