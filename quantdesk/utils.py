"""
QuantDesk Utilities, Constants, Exceptions, and Validation
Consolidated module for utilities, constants, exceptions, and input validation
"""
import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, Optional, Tuple

logger = logging.getLogger(__name__)

# Try to load dotenv for environment variables
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# ============================================================================
# CONSTANTS
# ============================================================================

# Database timeouts (in seconds)
DB_TIMEOUT = 5.0
DB_CONNECTION_TIMEOUT = 8.0

# Network timeouts (in seconds)
NSE_COOKIE_TIMEOUT = 5.0
NSE_API_TIMEOUT = 8.0
YAHOO_FINANCE_TIMEOUT = 10.0
MONEYCONTROL_TIMEOUT = 10.0

# Rate limiting delays (in seconds)
NSE_COOKIE_DELAY = 0.5
RATE_LIMIT_DELAY = 0.3
BATCH_PROCESSING_DELAY = 0.5

# Cache settings
CACHE_TTL_SECONDS = 300  # 5 minutes
STOCK_LIST_CACHE_TTL = 3600  # 1 hour

# Thread pool settings
MAX_WORKERS_DEFAULT = 5
MAX_WORKERS_DATA_FETCH = 4

# Stock lot sizes
DEFAULT_OPTIONS_LOT_SIZE = 50  # Default lot size for stock options

# Database PRAGMA settings
SQLITE_CACHE_SIZE = 10000  # 10MB cache (10000 pages × 1KB)

# Retry settings
MAX_RETRIES = 3
RETRY_BACKOFF_FACTOR = 2

# Data validation
MIN_SYMBOL_LENGTH = 1
MAX_SYMBOL_LENGTH = 30
MIN_QUANTITY = 1
MAX_QUANTITY = 1000000
MIN_PRICE = 0.01
MAX_PRICE = 1000000.0

# Timeout constants for signal generation
SIGNAL_GENERATION_TIMEOUT = 20  # seconds per stock
MARKET_DATA_FETCH_TIMEOUT = 8  # seconds

# Progress update thresholds
PROGRESS_UPDATE_INTERVAL = 1  # Update progress every N items


# ============================================================================
# EXCEPTIONS
# ============================================================================

class QuantDeskError(Exception):
    """Base exception for all QuantDesk errors"""
    pass


class DataFetchError(QuantDeskError):
    """Raised when data fetching fails"""
    def __init__(self, message: str, source: Optional[str] = None):
        super().__init__(message)
        self.source = source


class ValidationError(QuantDeskError):
    """Raised when input validation fails"""
    def __init__(self, message: str, field: Optional[str] = None):
        super().__init__(message)
        self.field = field


class DatabaseError(QuantDeskError):
    """Raised when database operations fail"""
    pass


class ConfigurationError(QuantDeskError):
    """Raised when configuration is invalid"""
    pass


class SymbolNotFoundError(QuantDeskError):
    """Raised when a stock symbol is not found"""
    def __init__(self, symbol: str):
        super().__init__(f"Symbol not found: {symbol}")
        self.symbol = symbol


# ============================================================================
# VALIDATION FUNCTIONS
# ============================================================================

def validate_symbol(symbol: str) -> Tuple[bool, Optional[str], str]:
    """
    Validate stock symbol
    
    Args:
        symbol: Symbol to validate
        
    Returns:
        Tuple of (is_valid, normalized_symbol, error_message)
    """
    if not symbol or not isinstance(symbol, str):
        return False, None, "Symbol must be a non-empty string"
    
    symbol = symbol.strip()
    
    if len(symbol) < MIN_SYMBOL_LENGTH:
        return False, None, f"Symbol too short (minimum {MIN_SYMBOL_LENGTH} character)"
    
    if len(symbol) > MAX_SYMBOL_LENGTH:
        return False, None, f"Symbol too long (maximum {MAX_SYMBOL_LENGTH} characters)"
    
    from quantdesk.data import SymbolValidator
    validator = SymbolValidator()
    is_valid, normalized, error = validator.validate_symbol(symbol)
    
    return is_valid, normalized, error


def validate_quantity(quantity: int) -> Tuple[bool, Optional[str]]:
    """
    Validate quantity
    
    Args:
        quantity: Quantity to validate
        
    Returns:
        Tuple of (is_valid, error_message)
    """
    if not isinstance(quantity, (int, float)):
        return False, "Quantity must be a number"
    
    quantity = int(quantity)
    
    if quantity < MIN_QUANTITY:
        return False, f"Quantity must be at least {MIN_QUANTITY}"
    
    if quantity > MAX_QUANTITY:
        return False, f"Quantity exceeds maximum of {MAX_QUANTITY}"
    
    return True, None


def validate_price(price: float) -> Tuple[bool, Optional[str]]:
    """
    Validate price
    
    Args:
        price: Price to validate
        
    Returns:
        Tuple of (is_valid, error_message)
    """
    if not isinstance(price, (int, float)):
        return False, "Price must be a number"
    
    price = float(price)
    
    if price < MIN_PRICE:
        return False, f"Price must be at least {MIN_PRICE}"
    
    if price > MAX_PRICE:
        return False, f"Price exceeds maximum of {MAX_PRICE}"
    
    return True, None


def validate_strike_price(strike: float) -> Tuple[bool, Optional[str]]:
    """Validate options strike price"""
    return validate_price(strike)


def validate_date_string(date_str: str) -> Tuple[bool, Optional[str]]:
    """
    Validate date string (YYYY-MM-DD format)
    
    Args:
        date_str: Date string to validate
        
    Returns:
        Tuple of (is_valid, error_message)
    """
    if not date_str or not isinstance(date_str, str):
        return False, "Date must be a non-empty string"
    
    # Check format YYYY-MM-DD
    pattern = r'^\d{4}-\d{2}-\d{2}$'
    if not re.match(pattern, date_str):
        return False, "Date must be in YYYY-MM-DD format"
    
    # Try to parse the date
    try:
        datetime.strptime(date_str, '%Y-%m-%d')
    except ValueError:
        return False, "Invalid date"
    
    return True, None


def validate_option_type(option_type: str) -> Tuple[bool, Optional[str]]:
    """
    Validate option type (CE or PE)
    
    Args:
        option_type: Option type to validate
        
    Returns:
        Tuple of (is_valid, error_message)
    """
    if not option_type or not isinstance(option_type, str):
        return False, "Option type must be a non-empty string"
    
    option_type = option_type.upper().strip()
    
    if option_type not in ['CE', 'PE', 'CALL', 'PUT']:
        return False, "Option type must be 'CE' (Call) or 'PE' (Put)"
    
    # Normalize to CE/PE
    if option_type == 'CALL':
        option_type = 'CE'
    elif option_type == 'PUT':
        option_type = 'PE'
    
    return True, option_type


def validate_portfolio_position(symbol: str, quantity: int, entry_price: float,
                                entry_date: Optional[str] = None) -> Tuple[bool, Optional[str], dict]:
    """
    Validate all fields for a portfolio position
    
    Args:
        symbol: Stock symbol
        quantity: Quantity
        entry_price: Entry price
        entry_date: Entry date (optional)
        
    Returns:
        Tuple of (is_valid, error_message, normalized_data)
    """
    errors = []
    normalized = {}
    
    # Validate symbol
    is_valid, normalized_symbol, error = validate_symbol(symbol)
    if not is_valid:
        errors.append(f"Symbol: {error}")
    else:
        normalized['symbol'] = normalized_symbol
    
    # Validate quantity
    is_valid, error = validate_quantity(quantity)
    if not is_valid:
        errors.append(f"Quantity: {error}")
    else:
        normalized['quantity'] = int(quantity)
    
    # Validate price
    is_valid, error = validate_price(entry_price)
    if not is_valid:
        errors.append(f"Entry price: {error}")
    else:
        normalized['entry_price'] = float(entry_price)
    
    # Validate date if provided
    if entry_date:
        is_valid, error = validate_date_string(entry_date)
        if not is_valid:
            errors.append(f"Entry date: {error}")
        else:
            normalized['entry_date'] = entry_date
    
    if errors:
        return False, "; ".join(errors), {}
    
    return True, None, normalized


def validate_options_position(underlying_symbol: str, option_type: str, strike_price: float,
                              expiry_date: str, quantity: int, entry_price: float) -> Tuple[bool, Optional[str], dict]:
    """
    Validate all fields for an options position
    
    Args:
        underlying_symbol: Underlying stock symbol
        option_type: Option type (CE/PE)
        strike_price: Strike price
        expiry_date: Expiry date
        quantity: Quantity
        entry_price: Entry price
        
    Returns:
        Tuple of (is_valid, error_message, normalized_data)
    """
    errors = []
    normalized = {}
    
    # Validate underlying symbol
    is_valid, normalized_symbol, error = validate_symbol(underlying_symbol)
    if not is_valid:
        errors.append(f"Underlying symbol: {error}")
    else:
        normalized['underlying_symbol'] = normalized_symbol
    
    # Validate option type
    is_valid, normalized_option_type = validate_option_type(option_type)
    if not is_valid:
        errors.append(f"Option type: {normalized_option_type}")
    else:
        normalized['option_type'] = normalized_option_type
    
    # Validate strike price
    is_valid, error = validate_strike_price(strike_price)
    if not is_valid:
        errors.append(f"Strike price: {error}")
    else:
        normalized['strike_price'] = float(strike_price)
    
    # Validate expiry date
    is_valid, error = validate_date_string(expiry_date)
    if not is_valid:
        errors.append(f"Expiry date: {error}")
    else:
        normalized['expiry_date'] = expiry_date
    
    # Validate quantity
    is_valid, error = validate_quantity(quantity)
    if not is_valid:
        errors.append(f"Quantity: {error}")
    else:
        normalized['quantity'] = int(quantity)
    
    # Validate entry price
    is_valid, error = validate_price(entry_price)
    if not is_valid:
        errors.append(f"Entry price: {error}")
    else:
        normalized['entry_price'] = float(entry_price)
    
    if errors:
        return False, "; ".join(errors), {}
    
    return True, None, normalized


# Decorator for automatic validation
def validate_input(**validators):
    """
    Decorator to validate function inputs
    
    Usage:
        @validate_input(symbol=validate_symbol, quantity=validate_quantity)
        def my_function(symbol, quantity):
            ...
    """
    def decorator(func):
        def wrapper(*args, **kwargs):
            # Get function signature
            import inspect
            sig = inspect.signature(func)
            bound_args = sig.bind(*args, **kwargs)
            bound_args.apply_defaults()
            
            # Validate each parameter
            for param_name, validator_func in validators.items():
                if param_name in bound_args.arguments:
                    value = bound_args.arguments[param_name]
                    if validator_func == validate_symbol:
                        is_valid, normalized, error = validator_func(value)
                        if not is_valid:
                            raise ValidationError(f"Invalid {param_name}: {error}", field=param_name)
                        bound_args.arguments[param_name] = normalized
                    elif validator_func in [validate_quantity, validate_price, validate_strike_price]:
                        is_valid, error = validator_func(value)
                        if not is_valid:
                            raise ValidationError(f"Invalid {param_name}: {error}", field=param_name)
                    elif validator_func == validate_option_type:
                        is_valid, normalized = validator_func(value)
                        if not is_valid:
                            raise ValidationError(f"Invalid {param_name}: {normalized}", field=param_name)
                        bound_args.arguments[param_name] = normalized
                    elif validator_func == validate_date_string:
                        is_valid, error = validator_func(value)
                        if not is_valid:
                            raise ValidationError(f"Invalid {param_name}: {error}", field=param_name)
            
            return func(*bound_args.args, **bound_args.kwargs)
        return wrapper
    return decorator


# ============================================================================
# UTILITIES
# ============================================================================


class AlertManager:
    """Manage Telegram alerts - consolidated from main.py and gui_new.py"""
    
    def __init__(self, config: Dict):
        self.enabled = config['alerts']['telegram']['enabled']
        self.bot_token = os.getenv('TELEGRAM_BOT_TOKEN') or config['alerts']['telegram'].get('bot_token', '')
        self.chat_id = os.getenv('TELEGRAM_CHAT_ID') or config['alerts']['telegram'].get('chat_id', '')
        self.threshold = config['alerts']['score_threshold']
        self.bot = None
        if self.enabled and not self.bot_token:
            self.enabled = False
    
    def send_alert(self, signal: Dict) -> bool:
        """Send Telegram alert for a signal"""
        if not self.enabled or abs(signal.get('composite_score', 0)) < self.threshold:
            return False
        try:
            if not self.bot:
                from telegram import Bot
                self.bot = Bot(token=self.bot_token)
            emoji = "🔔" if signal['action'] == "LONG" else "⚠️"
            message = f"{emoji} {signal['symbol']} - {signal['action']} @ ₹{signal['current_price']:.2f}"
            self.bot.send_message(chat_id=self.chat_id, text=message)
            return True
        except Exception as e:
            logger.warning(f"Failed to send Telegram alert: {e}")
            return False


def load_config(config_path: str = "config.json") -> Optional[Dict]:
    """
    Load configuration from JSON file with error handling.
    Also loads environment variables for sensitive data (API keys).
    
    Args:
        config_path: Path to config file
        
    Returns:
        Config dictionary or None if error
    """
    try:
        # Load environment variables from .env file if it exists
        try:
            from dotenv import load_dotenv
            import os
            load_dotenv()  # Load .env file
            
            # Override config with environment variables if they exist
            telegram_bot_token = os.getenv('TELEGRAM_BOT_TOKEN')
            telegram_chat_id = os.getenv('TELEGRAM_CHAT_ID')
        except ImportError:
            # python-dotenv not installed, skip .env loading
            telegram_bot_token = None
            telegram_chat_id = None
        except Exception as e:
            logger.debug(f"Could not load .env file: {e}")
            telegram_bot_token = None
            telegram_chat_id = None
        
        # Load config file
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
        
        # Override sensitive values with environment variables if available
        if telegram_bot_token:
            if 'alerts' not in config:
                config['alerts'] = {}
            if 'telegram' not in config['alerts']:
                config['alerts']['telegram'] = {}
            config['alerts']['telegram']['bot_token'] = telegram_bot_token
        
        if telegram_chat_id:
            if 'alerts' not in config:
                config['alerts'] = {}
            if 'telegram' not in config['alerts']:
                config['alerts']['telegram'] = {}
            config['alerts']['telegram']['chat_id'] = telegram_chat_id
        
        return config
    except FileNotFoundError:
        logger.error(f"Config file not found: {config_path}")
        return None
    except json.JSONDecodeError as e:
        logger.error(f"Invalid JSON in config file: {e}")
        return None
    except Exception as e:
        logger.error(f"Error loading config file: {e}")
        return None


def save_config(config: Dict, config_path: str = "config.json") -> bool:
    """
    Save configuration to JSON file with error handling
    
    Args:
        config: Config dictionary to save
        config_path: Path to config file
        
    Returns:
        True if successful, False otherwise
    """
    try:
        with open(config_path, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        return True
    except Exception as e:
        logger.error(f"Error saving config file: {e}")
        return False


def format_currency(amount: float, currency: str = "₹") -> str:
    """
    Format currency amount with proper formatting
    
    Args:
        amount: Amount to format
        currency: Currency symbol (default: ₹)
        
    Returns:
        Formatted currency string
    """
    if amount is None:
        return f"{currency}0.00"
    try:
        return f"{currency}{amount:,.2f}"
    except (ValueError, TypeError):
        return f"{currency}0.00"


def format_percentage(value: float, decimals: int = 2) -> str:
    """
    Format percentage value
    
    Args:
        value: Percentage value (e.g., 5.5 for 5.5%)
        decimals: Number of decimal places
        
    Returns:
        Formatted percentage string
    """
    if value is None:
        return "0.00%"
    try:
        return f"{value:.{decimals}f}%"
    except (ValueError, TypeError):
        return "0.00%"


def setup_logging(log_level=logging.INFO, log_file='quantdesk.log'):
    """
    Setup centralized logging configuration
    Moved from core.py for better organization
    """
    import sys
    log_dir = Path('logs')
    log_dir.mkdir(exist_ok=True)
    
    log_file_path = log_dir / log_file
    
    # Create formatter
    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # File handler (UTF-8 encoding for file)
    file_handler = logging.FileHandler(log_file_path, encoding='utf-8')
    file_handler.setLevel(log_level)
    file_handler.setFormatter(formatter)
    
    # Console handler with encoding error handling for Windows
    class SafeConsoleHandler(logging.StreamHandler):
        """Console handler that safely handles Unicode encoding errors"""
        def emit(self, record):
            try:
                super().emit(record)
            except UnicodeEncodeError:
                # Replace problematic Unicode characters
                try:
                    msg = self.format(record)
                    msg = msg.replace('₹', 'Rs').replace('✓', '[OK]').replace('✗', '[FAIL]')
                    stream = self.stream
                    stream.write(msg + self.terminator)
                    self.flush()
                except Exception:
                    pass  # Skip if still can't encode
    
    console_handler = SafeConsoleHandler(sys.stdout)
    console_handler.setLevel(log_level)
    console_handler.setFormatter(formatter)
    
    # Root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)
    
    return root_logger


"""NSE Market Hours and Trading Calendar"""
from datetime import datetime, time, date
from typing import Tuple, Optional
import pytz

# NSE timezone (IST - Indian Standard Time)
NSE_TZ = pytz.timezone('Asia/Kolkata')


class NSEMarketHours:
    """NSE Market Hours and Trading Calendar"""
    
    # Trading session timings (IST)
    PRE_OPEN_START = time(9, 0)      # 9:00 AM
    PRE_OPEN_END = time(9, 15)       # 9:15 AM
    NORMAL_START = time(9, 15)       # 9:15 AM
    NORMAL_END = time(15, 30)        # 3:30 PM
    CLOSING_START = time(15, 30)     # 3:30 PM
    CLOSING_END = time(16, 0)        # 4:00 PM
    
    # NSE Trading Holidays 2024
    HOLIDAYS_2024 = [
        date(2024, 1, 26),   # Republic Day
        date(2024, 3, 8),    # Holi
        date(2024, 3, 29),   # Good Friday
        date(2024, 4, 11),   # Eid-Ul-Fitr (Ramadan Eid)
        date(2024, 4, 14),   # Dr. Baba Saheb Ambedkar Jayanti
        date(2024, 4, 17),   # Shri Ram Navami
        date(2024, 4, 21),   # Shri Mahavir Jayanti
        date(2024, 5, 1),    # Maharashtra Day
        date(2024, 6, 17),   # Bakri Eid / Eid-ul-Adha
        date(2024, 8, 15),   # Independence Day
        date(2024, 8, 26),   # Janmashtami
        date(2024, 10, 2),   # Mahatma Gandhi Jayanti
        date(2024, 10, 31),  # Diwali Laxmi Pujan (Muhurat Trading - special hours)
        date(2024, 11, 1),   # Diwali-Balipratipada
        date(2024, 11, 15),  # Guru Nanak Jayanti
        date(2024, 12, 25),  # Christmas
    ]
    
    # NSE Trading Holidays 2025
    HOLIDAYS_2025 = [
        date(2025, 2, 26),   # Mahashivratri
        date(2025, 3, 14),   # Holi
        date(2025, 3, 31),   # Eid-Ul-Fitr (Ramadan Eid)
        date(2025, 4, 10),   # Shri Mahavir Jayanti
        date(2025, 4, 14),   # Dr. Baba Saheb Ambedkar Jayanti
        date(2025, 4, 18),   # Good Friday
        date(2025, 5, 1),    # Maharashtra Day
        date(2025, 8, 15),   # Independence Day
        date(2025, 8, 27),   # Ganesh Chaturthi
        date(2025, 10, 2),   # Mahatma Gandhi Jayanti / Dussehra
        date(2025, 10, 21),  # Diwali Laxmi Pujan (Muhurat Trading - special hours)
        date(2025, 10, 22),  # Diwali-Balipratipada
        date(2025, 11, 5),   # Guru Nanak Jayanti
        date(2025, 12, 25),  # Christmas
    ]
    
    # Special trading days (Muhurat Trading - Diwali)
    MUHURAT_TRADING_2024 = date(2024, 10, 31)
    MUHURAT_TRADING_2025 = date(2025, 10, 21)
    
    @classmethod
    def get_current_ist_time(cls) -> datetime:
        """Get current time in IST timezone"""
        return datetime.now(NSE_TZ)
    
    @classmethod
    def is_weekend(cls, check_date: Optional[date] = None) -> bool:
        """Check if date is a weekend (Saturday or Sunday)"""
        if check_date is None:
            check_date = cls.get_current_ist_time().date()
        return check_date.weekday() >= 5  # 5=Saturday, 6=Sunday
    
    @classmethod
    def is_holiday(cls, check_date: Optional[date] = None) -> bool:
        """Check if date is a trading holiday"""
        if check_date is None:
            check_date = cls.get_current_ist_time().date()
        
        year = check_date.year
        holidays = []
        
        if year == 2024:
            holidays = cls.HOLIDAYS_2024
        elif year == 2025:
            holidays = cls.HOLIDAYS_2025
        elif year > 2025:
            # For future years, use 2025 holidays as base
            # In production, this should be updated annually
            holidays = cls.HOLIDAYS_2025
        
        return check_date in holidays
    
    @classmethod
    def is_muhurat_trading(cls, check_date: Optional[date] = None) -> bool:
        """Check if date is Muhurat Trading (Diwali special session)"""
        if check_date is None:
            check_date = cls.get_current_ist_time().date()
        return check_date in [cls.MUHURAT_TRADING_2024, cls.MUHURAT_TRADING_2025]
    
    @classmethod
    def is_trading_day(cls, check_date: Optional[date] = None) -> bool:
        """Check if date is a trading day (not weekend and not holiday)"""
        if check_date is None:
            check_date = cls.get_current_ist_time().date()
        
        # Weekend check
        if cls.is_weekend(check_date):
            return False
        
        # Holiday check
        if cls.is_holiday(check_date):
            return False
        
        return True
    
    @classmethod
    def get_trading_session(cls, check_time: Optional[datetime] = None) -> Optional[str]:
        """Get current trading session name
        
        Returns:
            'pre_open', 'normal', 'closing', or None if market is closed
        """
        if check_time is None:
            check_time = cls.get_current_ist_time()
        
        # Check if it's a trading day
        if not cls.is_trading_day(check_time.date()):
            return None
        
        current_time = check_time.time()
        
        # Pre-open session
        if cls.PRE_OPEN_START <= current_time < cls.PRE_OPEN_END:
            return 'pre_open'
        
        # Normal trading session
        if cls.NORMAL_START <= current_time < cls.NORMAL_END:
            return 'normal'
        
        # Closing session
        if cls.CLOSING_START <= current_time < cls.CLOSING_END:
            return 'closing'
        
        # Market is closed
        return None
    
    @classmethod
    def is_market_open(cls, check_time: Optional[datetime] = None) -> bool:
        """Check if market is currently open"""
        session = cls.get_trading_session(check_time)
        return session is not None
    
    @classmethod
    def get_market_status(cls, check_time: Optional[datetime] = None) -> Tuple[bool, str]:
        """Get market status and message
        
        Returns:
            Tuple of (is_open: bool, status_message: str)
        """
        if check_time is None:
            check_time = cls.get_current_ist_time()
        
        check_date = check_time.date()
        
        # Check weekend
        if cls.is_weekend(check_date):
            weekday = check_date.strftime('%A')
            return False, f"Market closed - {weekday}"
        
        # Check holiday
        if cls.is_holiday(check_date):
            # Try to get holiday name (simplified)
            if check_date in [cls.MUHURAT_TRADING_2024, cls.MUHURAT_TRADING_2025]:
                return False, "Market closed - Diwali (Muhurat Trading - special hours)"
            return False, "Market closed - Trading Holiday"
        
        # Check trading session
        session = cls.get_trading_session(check_time)
        if session:
            session_names = {
                'pre_open': 'Pre-Open Session (9:00 AM - 9:15 AM)',
                'normal': 'Normal Trading Session (9:15 AM - 3:30 PM)',
                'closing': 'Closing Session (3:30 PM - 4:00 PM)'
            }
            return True, f"Market open - {session_names[session]}"
        
        # Market is closed (outside trading hours)
        current_time = check_time.time()
        if current_time < cls.PRE_OPEN_START:
            # Create naive datetime for next open
            next_open = check_time.replace(hour=9, minute=0, second=0, microsecond=0)
            # Remove timezone if present to make it naive
            if next_open.tzinfo is not None:
                next_open = next_open.replace(tzinfo=None)
            
            if not cls.is_trading_day(check_date):
                # Find next trading day
                next_date = check_date
                for _ in range(7):  # Check up to 7 days ahead
                    next_date = date(next_date.year, next_date.month, next_date.day + 1) if next_date.day < 28 else date(next_date.year, next_date.month + 1, 1)
                    if cls.is_trading_day(next_date):
                        next_open = datetime.combine(next_date, cls.PRE_OPEN_START)
                        # Only localize if naive
                        if next_open.tzinfo is None:
                            next_open = NSE_TZ.localize(next_open)
                        break
            else:
                # Only localize if naive
                if next_open.tzinfo is None:
                    next_open = NSE_TZ.localize(next_open)
            
            return False, f"Market closed - Opens at 9:00 AM IST"
        else:
            # After market hours
            next_date = check_date
            for i in range(1, 7):  # Check next 7 days
                next_date = date(check_date.year, check_date.month, check_date.day + i)
                if next_date.month != check_date.month:
                    next_date = date(check_date.year, check_date.month + 1, 1)
                if cls.is_trading_day(next_date):
                    next_open = datetime.combine(next_date, cls.PRE_OPEN_START)
                    # Only localize if naive
                    if next_open.tzinfo is None:
                        next_open = NSE_TZ.localize(next_open)
                    return False, f"Market closed - Opens next trading day at 9:00 AM IST"
        
        return False, "Market closed"
    
    @classmethod
    def get_next_trading_day(cls, from_date: Optional[date] = None) -> date:
        """Get the next trading day from given date"""
        if from_date is None:
            from_date = cls.get_current_ist_time().date()
        
        next_date = from_date
        for _ in range(30):  # Check up to 30 days ahead
            next_date = date(next_date.year, next_date.month, next_date.day + 1)
            if next_date.month != from_date.month and next_date.day == 1:
                # Handle month/year rollover
                if next_date.month == 1:
                    next_date = date(next_date.year + 1, 1, 1)
                else:
                    next_date = date(next_date.year, next_date.month, 1)
            
            if cls.is_trading_day(next_date):
                return next_date
        
        return from_date  # Fallback
    
    @classmethod
    def get_trading_hours_info(cls) -> str:
        """Get formatted trading hours information"""
        return """NSE Trading Hours (IST):
• Pre-Open Session: 9:00 AM - 9:15 AM
• Normal Trading: 9:15 AM - 3:30 PM
• Closing Session: 3:30 PM - 4:00 PM
• Trading Days: Monday - Friday (excluding holidays)"""


# Convenience functions
def is_market_open() -> bool:
    """Check if NSE market is currently open"""
    return NSEMarketHours.is_market_open()


def get_market_status() -> Tuple[bool, str]:
    """Get current market status"""
    return NSEMarketHours.get_market_status()


def is_trading_day(check_date: Optional[date] = None) -> bool:
    """Check if date is a trading day"""
    return NSEMarketHours.is_trading_day(check_date)

