"""
Fundamental Analysis Module
Provides financial ratios, valuation metrics, and fundamental data for Indian stocks
"""
import json
import logging
from typing import Dict, Optional, Tuple, Any
from datetime import datetime
import warnings
import re

import yfinance as yf
import requests
try:
    from bs4 import BeautifulSoup
    BS4_AVAILABLE = True
except ImportError:
    BS4_AVAILABLE = False

logger = logging.getLogger(__name__)
warnings.filterwarnings('ignore', category=RuntimeWarning)


class FundamentalAnalysis:
    """Fundamental analysis for Indian stocks"""
    
    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        self.cache = {}
        self.cache_ttl = 3600  # 1 hour cache
        
    def analyze(self, symbol: str, data_loader=None) -> Dict[str, Any]:
        """
        Perform comprehensive fundamental analysis
        
        Args:
            symbol: Stock symbol (e.g., 'RELIANCE.NS')
            data_loader: Optional DataLoader instance for price data
            
        Returns:
            Dictionary with fundamental metrics and analysis
        """
        try:
            fundamental_data: Dict[str, Any] = {}

            # Get basic info from yfinance (still useful as fallback)
            yf_data = self._get_yfinance_fundamentals(symbol)
            # Only fill missing keys so Moneycontrol (if present) stays primary
            for k, v in yf_data.items():
                if k not in fundamental_data or fundamental_data.get(k) is None:
                    fundamental_data[k] = v
            
            # Get additional ratios from Screener.in (if available)
            screener_data = self._get_screener_data(symbol)
            if screener_data:
                # Fill missing keys; don't overwrite if we already have value
                for k, v in screener_data.items():
                    if k not in fundamental_data or fundamental_data.get(k) is None:
                        fundamental_data[k] = v
            
            # Calculate derived metrics
            if data_loader:
                price_data = self._get_price_data(symbol, data_loader)
                if price_data:
                    fundamental_data.update(price_data)
                    fundamental_data.update(self._calculate_valuation_metrics(fundamental_data))
            
            # Generate fundamental score and signals
            fundamental_data['fundamental_score'] = self._calculate_fundamental_score(fundamental_data)
            fundamental_data['signals'] = self._generate_fundamental_signals(fundamental_data)
            
            return fundamental_data
            
        except Exception as e:
            logger.error(f"Error in fundamental analysis for {symbol}: {e}", exc_info=True)
            return {}
    
    def _get_yfinance_fundamentals(self, symbol: str) -> Dict[str, Any]:
        """Get fundamental data from yfinance"""
        try:
            ticker = yf.Ticker(symbol)
            info = ticker.info
            
            if not info or 'symbol' not in info:
                return {}
            
            fundamentals = {
                # Valuation Ratios
                'pe_ratio': info.get('trailingPE'),
                'forward_pe': info.get('forwardPE'),
                'peg_ratio': info.get('pegRatio'),
                'price_to_book': info.get('priceToBook'),
                'price_to_sales': info.get('priceToSalesTrailing12Months'),
                'ev_to_ebitda': info.get('enterpriseToEbitda'),
                'ev_to_revenue': info.get('enterpriseToRevenue'),
                
                # Profitability
                'roe': info.get('returnOnEquity'),  # Return on Equity
                'roa': info.get('returnOnAssets'),  # Return on Assets
                'profit_margin': info.get('profitMargins'),
                'operating_margin': info.get('operatingMargins'),
                'gross_margin': info.get('grossMargins'),
                'ebitda_margin': info.get('ebitdaMargins'),
                
                # Growth
                'revenue_growth': info.get('revenueGrowth'),
                'earnings_growth': info.get('earningsGrowth'),
                'earnings_quarterly_growth': info.get('earningsQuarterlyGrowth'),
                
                # Financial Health
                'debt_to_equity': info.get('debtToEquity'),
                'current_ratio': info.get('currentRatio'),
                'quick_ratio': info.get('quickRatio'),
                'cash_per_share': info.get('totalCashPerShare'),
                'book_value': info.get('bookValue'),
                
                # Dividends
                'dividend_yield': info.get('dividendYield'),
                'payout_ratio': info.get('payoutRatio'),
                
                # Market Data
                'market_cap': info.get('marketCap'),
                'enterprise_value': info.get('enterpriseValue'),
                'shares_outstanding': info.get('sharesOutstanding'),
                'float_shares': info.get('floatShares'),
                
                # Company Info
                'sector': info.get('sector'),
                'industry': info.get('industry'),
                'country': info.get('country'),
                'currency': info.get('currency'),
                
                # Data Quality
                'data_source': 'yfinance',
                'last_updated': datetime.now().isoformat()
            }
            
            # Clean up None values and convert to appropriate types
            fundamentals = {k: v for k, v in fundamentals.items() if v is not None}
            
            return fundamentals
            
        except Exception as e:
            logger.debug(f"Error fetching yfinance fundamentals for {symbol}: {e}")
            return {}
    
    def _get_screener_data(self, symbol: str) -> Dict[str, Any]:
        """
        Get additional fundamental data from Screener.in via web scraping
        
        Args:
            symbol: Stock symbol (e.g., 'RELIANCE.NS')
            
        Returns:
            Dictionary with fundamental data from Screener.in
        """
        if not BS4_AVAILABLE:
            return {}
        
        try:
            
            # Clean symbol for Screener.in (remove .NS/.BO suffix)
            clean_symbol = symbol.replace('.NS', '').replace('.BO', '').upper()
            
            # Screener.in URL format: https://www.screener.in/company/RELIANCE/
            screener_url = f"https://www.screener.in/company/{clean_symbol}/"
            
            session = requests.Session()
            session.headers.update({
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.9',
                'Referer': 'https://www.screener.in/'
            })
            
            response = session.get(screener_url, timeout=10)
            if response.status_code != 200:
                logger.debug(f"Screener.in returned {response.status_code} for {symbol}")
                return {}
            
            soup = BeautifulSoup(response.text, 'html.parser')
            data = {}
            
            # Extract key ratios from the ratios section
            # Screener.in has a "Ratios" section with key metrics
            
            # Try to find the main ratios table
            ratios_table = soup.find('table', id='ratios') or soup.find('div', id='ratios')
            if not ratios_table:
                # Look for ratio cards or sections
                ratio_cards = soup.find_all('div', class_=re.compile(r'card|box', re.I))
                for card in ratio_cards:
                    text = card.get_text()
                    # Look for common ratio patterns
                    if 'ROE' in text or 'ROCE' in text or 'Debt' in text:
                        ratios_table = card
                        break
            
            if ratios_table:
                # Extract text and parse ratios
                text = ratios_table.get_text()
                
                # Parse ROE
                roe_match = re.search(r'ROE[:\s]+([\d.]+)%?', text, re.I)
                if roe_match:
                    roe_val = float(roe_match.group(1))
                    data['roe'] = roe_val / 100 if roe_val > 1 else roe_val
                
                # Parse ROCE
                roce_match = re.search(r'ROCE[:\s]+([\d.]+)%?', text, re.I)
                if roce_match:
                    roce_val = float(roce_match.group(1))
                    data['roce'] = roce_val / 100 if roce_val > 1 else roce_val
                
                # Parse Debt-to-Equity
                de_match = re.search(r'Debt[-\s]to[-\s]Equity[:\s]+([\d.]+)', text, re.I)
                if de_match:
                    data['debt_to_equity'] = float(de_match.group(1))
                
                # Parse Current Ratio
                cr_match = re.search(r'Current[-\s]Ratio[:\s]+([\d.]+)', text, re.I)
                if cr_match:
                    data['current_ratio'] = float(cr_match.group(1))
            
            # Extract from key metrics section (usually at top of page)
            metrics = soup.find_all('li', class_=re.compile(r'flex', re.I))
            for metric in metrics:
                text = metric.get_text()
                # Look for specific metrics
                if 'Market Cap' in text:
                    cap_match = re.search(r'([\d,]+)\s*(Cr|Lakh|Thousand)', text, re.I)
                    if cap_match:
                        value = float(cap_match.group(1).replace(',', ''))
                        unit = cap_match.group(2).lower()
                        if 'cr' in unit:
                            data['market_cap_cr'] = value
                        elif 'lakh' in unit:
                            data['market_cap_cr'] = value / 100
            
            # Try to extract from script tags (Screener.in often uses JSON-LD or inline scripts)
            scripts = soup.find_all('script', type='application/ld+json')
            for script in scripts:
                try:
                    json_data = json.loads(script.string)
                    # Extract relevant data if available
                    if isinstance(json_data, dict):
                        # Look for financial data
                        pass
                except:
                    continue
            
            # Extract from data attributes or hidden inputs
            hidden_inputs = soup.find_all('input', type='hidden')
            for inp in hidden_inputs:
                name = inp.get('name', '').lower()
                value = inp.get('value', '')
                if 'roe' in name and value:
                    try:
                        data['roe'] = float(value) / 100 if float(value) > 1 else float(value)
                    except:
                        pass
                elif 'roce' in name and value:
                    try:
                        data['roce'] = float(value) / 100 if float(value) > 1 else float(value)
                    except:
                        pass
            
            if data:
                logger.debug(f"Successfully scraped {len(data)} metrics from Screener.in for {symbol}")
            
            return data
            
        except ImportError:
            logger.warning("BeautifulSoup4 not available. Screener.in scraping disabled.")
            return {}
        except Exception as e:
            logger.debug(f"Error scraping Screener.in for {symbol}: {e}")
            return {}
    
    def _get_price_data(self, symbol: str, data_loader) -> Dict[str, Any]:
        """Get current price and calculate price-based metrics"""
        try:
            current_price = data_loader.get_current_price(symbol)
            if current_price and current_price > 0:
                return {
                    'current_price': current_price,
                    'price_available': True
                }
        except Exception as e:
            logger.debug(f"Error getting price data for {symbol}: {e}")
        
        return {}
    
    def _calculate_valuation_metrics(self, data: Dict) -> Dict[str, Any]:
        """Calculate additional valuation metrics"""
        metrics = {}
        
        try:
            current_price = data.get('current_price')
            book_value = data.get('book_value')
            earnings_per_share = data.get('trailingEps') or data.get('forwardEps')
            
            # Graham Number (sqrt of 22.5 * EPS * BVPS)
            if earnings_per_share and book_value and earnings_per_share > 0 and book_value > 0:
                graham_number = (22.5 * earnings_per_share * book_value) ** 0.5
                metrics['graham_number'] = graham_number
                if current_price:
                    metrics['price_to_graham'] = current_price / graham_number if graham_number > 0 else None
            
            # Price to Earnings Growth (PEG) - already in yfinance but calculate if missing
            if not data.get('peg_ratio') and data.get('pe_ratio') and data.get('earnings_growth'):
                if data['earnings_growth'] and data['earnings_growth'] > 0:
                    metrics['peg_ratio_calculated'] = data['pe_ratio'] / (data['earnings_growth'] * 100)
            
        except Exception as e:
            logger.debug(f"Error calculating valuation metrics: {e}")
        
        return metrics
    
    def _calculate_fundamental_score(self, data: Dict) -> float:
        """
        Calculate overall fundamental score (0-100)
        Higher score = better fundamentals
        """
        if not data:
            return 50.0  # Neutral
        
        score = 50.0  # Start at neutral
        factors = []
        
        try:
            # Valuation (30% weight) - Lower P/E, P/B is better (up to a point)
            pe = data.get('pe_ratio')
            pb = data.get('price_to_book')
            
            if pe and 0 < pe < 50:  # Reasonable P/E range
                if pe < 15:
                    score += 10
                    factors.append('Low P/E')
                elif pe < 25:
                    score += 5
                elif pe > 40:
                    score -= 10
                    factors.append('High P/E')
            
            if pb and 0 < pb < 10:  # Reasonable P/B range
                if pb < 2:
                    score += 5
                    factors.append('Low P/B')
                elif pb > 5:
                    score -= 5
                    factors.append('High P/B')
            
            # Profitability (25% weight) - Higher is better
            roe = data.get('roe')
            if roe:
                roe_pct = roe * 100 if roe < 1 else roe
                if roe_pct > 20:
                    score += 10
                    factors.append('High ROE')
                elif roe_pct > 15:
                    score += 5
                elif roe_pct < 10:
                    score -= 5
                    factors.append('Low ROE')
            
            profit_margin = data.get('profit_margin')
            if profit_margin:
                margin_pct = profit_margin * 100 if profit_margin < 1 else profit_margin
                if margin_pct > 20:
                    score += 5
                    factors.append('High Profit Margin')
                elif margin_pct < 5:
                    score -= 5
                    factors.append('Low Profit Margin')
            
            # Growth (20% weight) - Positive growth is good
            revenue_growth = data.get('revenue_growth')
            if revenue_growth:
                growth_pct = revenue_growth * 100 if revenue_growth < 1 else revenue_growth
                if growth_pct > 20:
                    score += 8
                    factors.append('High Revenue Growth')
                elif growth_pct > 10:
                    score += 4
                elif growth_pct < 0:
                    score -= 5
                    factors.append('Negative Revenue Growth')
            
            earnings_growth = data.get('earnings_growth')
            if earnings_growth:
                growth_pct = earnings_growth * 100 if earnings_growth < 1 else earnings_growth
                if growth_pct > 25:
                    score += 7
                    factors.append('High Earnings Growth')
                elif growth_pct > 10:
                    score += 3
                elif growth_pct < 0:
                    score -= 5
                    factors.append('Negative Earnings Growth')
            
            # Financial Health (15% weight) - Lower debt, higher liquidity is better
            debt_to_equity = data.get('debt_to_equity')
            if debt_to_equity is not None:
                if debt_to_equity < 0.5:
                    score += 5
                    factors.append('Low Debt')
                elif debt_to_equity > 1.5:
                    score -= 5
                    factors.append('High Debt')
            
            current_ratio = data.get('current_ratio')
            if current_ratio:
                if current_ratio > 2:
                    score += 3
                    factors.append('Strong Liquidity')
                elif current_ratio < 1:
                    score -= 5
                    factors.append('Weak Liquidity')
            
            # Dividend (10% weight) - Dividends are good for income
            dividend_yield = data.get('dividend_yield')
            if dividend_yield:
                yield_pct = dividend_yield * 100 if dividend_yield < 1 else dividend_yield
                if yield_pct > 3:
                    score += 3
                    factors.append('Good Dividend Yield')
            
        except Exception as e:
            logger.debug(f"Error calculating fundamental score: {e}")
        
        # Clamp score between 0 and 100
        score = max(0, min(100, score))
        
        return round(score, 2)
    
    def _generate_fundamental_signals(self, data: Dict) -> Dict[str, Tuple[bool, float, str]]:
        """
        Generate fundamental analysis signals
        
        Returns:
            Dictionary of signals: {signal_name: (triggered: bool, strength: float, reason: str)}
        """
        signals = {}
        
        try:
            # Undervalued signal
            pe = data.get('pe_ratio')
            pb = data.get('price_to_book')
            if pe and pb and pe < 15 and pb < 2:
                signals['undervalued'] = (True, 0.7, f"Low valuation: P/E {pe:.1f}, P/B {pb:.2f}")
            
            # High ROE signal
            roe = data.get('roe')
            if roe:
                roe_pct = roe * 100 if roe < 1 else roe
                if roe_pct > 20:
                    signals['high_roe'] = (True, 0.8, f"High ROE: {roe_pct:.1f}%")
            
            # Growth stock signal
            revenue_growth = data.get('revenue_growth')
            earnings_growth = data.get('earnings_growth')
            if revenue_growth and earnings_growth:
                rev_growth_pct = revenue_growth * 100 if revenue_growth < 1 else revenue_growth
                earn_growth_pct = earnings_growth * 100 if earnings_growth < 1 else earnings_growth
                if rev_growth_pct > 15 and earn_growth_pct > 20:
                    signals['growth_stock'] = (True, 0.75, f"Strong growth: Revenue {rev_growth_pct:.1f}%, Earnings {earn_growth_pct:.1f}%")
            
            # Value trap warning
            if pe and pe < 10 and data.get('earnings_growth'):
                earn_growth = data.get('earnings_growth')
                earn_growth_pct = earn_growth * 100 if earn_growth < 1 else earn_growth
                if earn_growth_pct < -10:
                    signals['value_trap'] = (True, 0.6, f"Low P/E but negative earnings growth: {earn_growth_pct:.1f}%")
            
            # High debt warning
            debt_to_equity = data.get('debt_to_equity')
            if debt_to_equity and debt_to_equity > 2:
                signals['high_debt'] = (True, 0.7, f"High debt-to-equity: {debt_to_equity:.2f}")
            
            # Dividend yield signal
            dividend_yield = data.get('dividend_yield')
            if dividend_yield:
                yield_pct = dividend_yield * 100 if dividend_yield < 1 else dividend_yield
                if yield_pct > 4:
                    signals['dividend_stock'] = (True, 0.65, f"High dividend yield: {yield_pct:.2f}%")
            
        except Exception as e:
            logger.debug(f"Error generating fundamental signals: {e}")
        
        return signals
    
    def compare_with_sector(self, symbol: str, sector: Optional[str] = None) -> Dict[str, Any]:
        """
        Compare stock fundamentals with sector averages
        Note: This is a placeholder - would need sector data source
        """
        # TODO: Implement sector comparison
        return {}
    
    def get_financial_summary(self, symbol: str) -> Dict[str, Any]:
        """Get a human-readable financial summary"""
        data = self.analyze(symbol)
        if not data:
            return {}
        
        summary = {
            'valuation': {
                'pe_ratio': data.get('pe_ratio'),
                'pb_ratio': data.get('price_to_book'),
                'peg_ratio': data.get('peg_ratio'),
                'assessment': self._assess_valuation(data)
            },
            'profitability': {
                'roe': data.get('roe'),
                'profit_margin': data.get('profit_margin'),
                'assessment': self._assess_profitability(data)
            },
            'growth': {
                'revenue_growth': data.get('revenue_growth'),
                'earnings_growth': data.get('earnings_growth'),
                'assessment': self._assess_growth(data)
            },
            'financial_health': {
                'debt_to_equity': data.get('debt_to_equity'),
                'current_ratio': data.get('current_ratio'),
                'assessment': self._assess_financial_health(data)
            },
            'overall_score': data.get('fundamental_score', 50)
        }
        
        return summary
    
    def _assess_valuation(self, data: Dict) -> str:
        """Assess if stock is undervalued, fairly valued, or overvalued"""
        pe = data.get('pe_ratio')
        pb = data.get('price_to_book')
        
        if not pe and not pb:
            return "Insufficient data"
        
        if pe and pe < 15 and pb and pb < 2:
            return "Undervalued"
        elif pe and pe > 30 or (pb and pb > 5):
            return "Overvalued"
        else:
            return "Fairly valued"
    
    def _assess_profitability(self, data: Dict) -> str:
        """Assess profitability"""
        roe = data.get('roe')
        
        if roe:
            roe_pct = roe * 100 if roe < 1 else roe
            if roe_pct > 20:
                return "Excellent"
            elif roe_pct > 15:
                return "Good"
            elif roe_pct < 10:
                return "Poor"
        
        return "Moderate"
    
    def _assess_growth(self, data: Dict) -> str:
        """Assess growth prospects"""
        rev_growth = data.get('revenue_growth')
        earn_growth = data.get('earnings_growth')
        
        if rev_growth and earn_growth:
            rev_pct = rev_growth * 100 if rev_growth < 1 else rev_growth
            earn_pct = earn_growth * 100 if earn_growth < 1 else earn_growth
            
            if rev_pct > 20 and earn_pct > 25:
                return "Strong growth"
            elif rev_pct > 10 and earn_pct > 15:
                return "Moderate growth"
            elif rev_pct < 0 or earn_pct < 0:
                return "Declining"
        
        return "Stable"
    
    def _assess_financial_health(self, data: Dict) -> str:
        """Assess financial health"""
        debt_equity = data.get('debt_to_equity')
        current_ratio = data.get('current_ratio')
        
        if debt_equity and debt_equity > 2:
            return "High debt risk"
        elif current_ratio and current_ratio < 1:
            return "Liquidity concerns"
        elif debt_equity and debt_equity < 0.5 and current_ratio and current_ratio > 2:
            return "Strong balance sheet"
        else:
            return "Moderate"

