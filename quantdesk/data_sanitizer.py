"""
Data Validation and Sanitization Module

Provides:
- Schema validation and enforcement
- Column normalization
- Timezone/timestamp synchronization
- NA handling
- Business day resampling
- Gap detection and filling
- Validation reports
"""
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd
import pytz

logger = logging.getLogger(__name__)

# Standard timezone for Indian markets
IST = pytz.timezone('Asia/Kolkata')


class DataSanitizer:
    """
    Data sanitizer for OHLCV data validation and normalization.
    
    Features:
    - Schema validation and enforcement
    - Column name normalization
    - Timezone synchronization
    - NA value handling
    - Business day resampling
    - Gap detection and filling
    - Validation reporting
    """
    
    # Standard OHLCV schema
    REQUIRED_COLUMNS = ['Open', 'High', 'Low', 'Close', 'Volume']
    OPTIONAL_COLUMNS = ['Dividends', 'Stock Splits', 'Adj Close']
    
    # Column name mappings (normalize various formats)
    COLUMN_MAPPINGS = {
        'open': 'Open',
        'OPEN': 'Open',
        'o': 'Open',
        'high': 'High',
        'HIGH': 'High',
        'h': 'High',
        'low': 'Low',
        'LOW': 'Low',
        'l': 'Low',
        'close': 'Close',
        'CLOSE': 'Close',
        'c': 'Close',
        'adj close': 'Adj Close',
        'adj_close': 'Adj Close',
        'adjusted close': 'Adj Close',
        'volume': 'Volume',
        'VOLUME': 'Volume',
        'v': 'Volume',
        'vol': 'Volume',
        'dividends': 'Dividends',
        'stock splits': 'Stock Splits',
        'stock_splits': 'Stock Splits',
    }
    
    def __init__(self, timezone: str = 'Asia/Kolkata', market: str = 'NSE'):
        """
        Initialize data sanitizer.
        
        Args:
            timezone: Timezone for timestamps (default: Asia/Kolkata for Indian markets)
            market: Market identifier (NSE, BSE, etc.) for business day calendar
        """
        self.timezone = pytz.timezone(timezone)
        self.market = market
        self.fixes_applied = []
        self.validation_errors = []
        self.validation_warnings = []
    
    def sanitize(
        self,
        df: pd.DataFrame,
        symbol: Optional[str] = None,
        validate_schema: bool = True,
        normalize_columns: bool = True,
        sync_timezone: bool = True,
        handle_na: bool = True,
        resample_business_days: bool = True,
        fill_gaps: bool = True,
        min_rows: int = 1
    ) -> Tuple[pd.DataFrame, Dict[str, Any]]:
        """
        Sanitize OHLCV DataFrame.
        
        Args:
            df: Input DataFrame
            symbol: Optional symbol for reporting
            validate_schema: Validate against required schema
            normalize_columns: Normalize column names
            sync_timezone: Synchronize timestamps to timezone
            handle_na: Handle missing values
            resample_business_days: Resample to business days only
            fill_gaps: Fill missing trading days
            min_rows: Minimum number of rows required
        
        Returns:
            Tuple of (sanitized DataFrame, validation report)
        """
        # Reset state
        self.fixes_applied = []
        self.validation_errors = []
        self.validation_warnings = []
        
        original_shape = df.shape if not df.empty else (0, 0)
        
        # Early return for empty DataFrame
        if df.empty:
            report = self._generate_report(
                symbol, original_shape, (0, 0), 'FAIL',
                error="Empty DataFrame provided"
            )
            return pd.DataFrame(), report
        
        # Step 1: Normalize column names
        if normalize_columns:
            df = self._normalize_columns(df)
        
        # Step 2: Validate schema
        if validate_schema:
            schema_valid, schema_errors = self._validate_schema(df)
            if not schema_valid:
                self.validation_errors.extend(schema_errors)
                # Try to fix missing columns
                df = self._fix_missing_columns(df)
        
        # Step 3: Normalize index (ensure DatetimeIndex)
        df = self._normalize_index(df)
        
        # Step 4: Sync timezone
        if sync_timezone:
            df = self._sync_timezone(df)
        
        # Step 5: Sort by date
        df = df.sort_index()
        
        # Step 6: Handle NA values
        if handle_na:
            df = self._handle_na_values(df)
        
        # Step 7: Validate and fix data quality
        df, quality_valid, quality_errors = self._validate_data_quality(df)
        if not quality_valid:
            self.validation_errors.extend(quality_errors)
        
        # Step 8: Resample to business days
        if resample_business_days:
            df = self._resample_business_days(df)
        
        # Step 9: Fill gaps
        if fill_gaps:
            df, gaps_filled = self._fill_gaps(df)
            if gaps_filled > 0:
                self.fixes_applied.append(f"Filled {gaps_filled} missing trading days")
        
        # Step 10: Final validation
        final_shape = df.shape
        final_rows = len(df)
        
        # Check minimum rows
        if final_rows < min_rows:
            self.validation_errors.append(
                f"Insufficient rows: {final_rows} < {min_rows} required"
            )
        
        # Generate report
        status = 'PASS' if not self.validation_errors else 'FAIL'
        report = self._generate_report(
            symbol, original_shape, final_shape, status
        )
        
        return df, report
    
    def _normalize_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Normalize column names to standard format"""
        df = df.copy()
        column_mapping = {}
        
        for col in df.columns:
            col_lower = str(col).strip().lower()
            if col_lower in self.COLUMN_MAPPINGS:
                new_name = self.COLUMN_MAPPINGS[col_lower]
                if col != new_name:
                    column_mapping[col] = new_name
                    self.fixes_applied.append(f"Renamed column '{col}' -> '{new_name}'")
        
        if column_mapping:
            df = df.rename(columns=column_mapping)
        
        return df
    
    def _validate_schema(self, df: pd.DataFrame) -> Tuple[bool, List[str]]:
        """Validate DataFrame schema against required columns"""
        errors = []
        missing_required = []
        
        for col in self.REQUIRED_COLUMNS:
            if col not in df.columns:
                missing_required.append(col)
                errors.append(f"Missing required column: {col}")
        
        if missing_required:
            return False, errors
        
        return True, []
    
    def _fix_missing_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """Attempt to fix missing required columns"""
        df = df.copy()
        
        for col in self.REQUIRED_COLUMNS:
            if col not in df.columns:
                # Try to infer from available data
                if col == 'Volume' and len(df) > 0:
                    # Set volume to 0 if missing
                    df[col] = 0
                    self.fixes_applied.append(f"Added missing column '{col}' with default value 0")
                elif col in ['Open', 'High', 'Low', 'Close']:
                    # Try to use Close as fallback
                    if 'Close' in df.columns:
                        df[col] = df['Close']
                        self.fixes_applied.append(f"Added missing column '{col}' using Close price")
                    else:
                        # Last resort: use first available price column
                        price_cols = [c for c in df.columns if c in ['Open', 'High', 'Low', 'Close', 'Adj Close']]
                        if price_cols:
                            df[col] = df[price_cols[0]]
                            self.fixes_applied.append(f"Added missing column '{col}' using {price_cols[0]}")
        
        return df
    
    def _normalize_index(self, df: pd.DataFrame) -> pd.DataFrame:
        """Normalize index to DatetimeIndex"""
        df = df.copy()
        
        if not isinstance(df.index, pd.DatetimeIndex):
            try:
                df.index = pd.to_datetime(df.index)
                self.fixes_applied.append("Converted index to DatetimeIndex")
            except Exception as e:
                self.validation_errors.append(f"Could not convert index to datetime: {e}")
                return df
        
        return df
    
    def _sync_timezone(self, df: pd.DataFrame) -> pd.DataFrame:
        """Synchronize timestamps to target timezone"""
        df = df.copy()
        
        if not isinstance(df.index, pd.DatetimeIndex):
            return df
        
        # Check if index is timezone-aware
        if df.index.tz is None:
            # Assume UTC if not specified
            df.index = df.index.tz_localize('UTC')
            self.fixes_applied.append("Localized timezone-naive index to UTC")
        
        # Convert to target timezone
        if df.index.tz != self.timezone:
            df.index = df.index.tz_convert(self.timezone)
            self.fixes_applied.append(f"Converted timezone to {self.timezone}")
        
        # Normalize to date (remove time component for daily data)
        if df.index.freq is None or 'D' in str(df.index.freq):
            df.index = df.index.normalize()
        
        return df
    
    def _handle_na_values(self, df: pd.DataFrame) -> pd.DataFrame:
        """Handle missing values in OHLCV data"""
        df = df.copy()
        na_counts = {}
        
        for col in df.columns:
            if col in self.REQUIRED_COLUMNS:
                na_count = df[col].isna().sum()
                if na_count > 0:
                    na_counts[col] = na_count
                    
                    if col == 'Volume':
                        # Fill volume NA with 0
                        df[col] = df[col].fillna(0)
                        self.fixes_applied.append(f"Filled {na_count} NA values in '{col}' with 0")
                    else:
                        # Forward fill, then backward fill for price columns
                        df[col] = df[col].ffill().bfill()
                        self.fixes_applied.append(f"Filled {na_count} NA values in '{col}' using forward/backward fill")
        
        # Drop rows where all required columns are NA
        required_na = df[self.REQUIRED_COLUMNS].isna().all(axis=1)
        if required_na.any():
            rows_dropped = required_na.sum()
            df = df[~required_na]
            self.fixes_applied.append(f"Dropped {rows_dropped} rows with all required columns NA")
        
        return df
    
    def _validate_data_quality(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, bool, List[str]]:
        """Validate and fix data quality (price relationships, etc.)"""
        df = df.copy()
        errors = []
        warnings = []
        
        if df.empty:
            return df, False, ["Empty DataFrame after sanitization"]
        
        # Check price relationships: High >= Low, High >= Open, High >= Close, Low <= Open, Low <= Close
        if all(col in df.columns for col in ['High', 'Low', 'Open', 'Close']):
            invalid_high_low = (df['High'] < df['Low']).sum()
            invalid_high_open = (df['High'] < df['Open']).sum()
            invalid_high_close = (df['High'] < df['Close']).sum()
            invalid_low_open = (df['Low'] > df['Open']).sum()
            invalid_low_close = (df['Low'] > df['Close']).sum()
            
            if invalid_high_low > 0:
                errors.append(f"{invalid_high_low} rows with High < Low")
            if invalid_high_open > 0:
                errors.append(f"{invalid_high_open} rows with High < Open")
            if invalid_high_close > 0:
                errors.append(f"{invalid_high_close} rows with High < Close")
            if invalid_low_open > 0:
                errors.append(f"{invalid_low_open} rows with Low > Open")
            if invalid_low_close > 0:
                errors.append(f"{invalid_low_close} rows with Low > Close")
            
            # Fix invalid relationships
            if invalid_high_low > 0 or invalid_high_open > 0 or invalid_high_close > 0:
                df['High'] = df[['High', 'Open', 'Close']].max(axis=1)
                self.fixes_applied.append("Fixed High price to be >= Open, Close")
            
            if invalid_low_open > 0 or invalid_low_close > 0:
                df['Low'] = df[['Low', 'Open', 'Close']].min(axis=1)
                self.fixes_applied.append("Fixed Low price to be <= Open, Close")
        
        # Check for negative prices
        price_cols = [col for col in ['Open', 'High', 'Low', 'Close'] if col in df.columns]
        if price_cols:
            negative_prices = (df[price_cols] < 0).any(axis=1).sum()
            if negative_prices > 0:
                errors.append(f"{negative_prices} rows with negative prices")
        
        # Check for zero volume (warning, not error)
        if 'Volume' in df.columns:
            zero_volume = (df['Volume'] == 0).sum()
            if zero_volume > 0:
                warnings.append(f"{zero_volume} rows with zero volume")
        
        self.validation_warnings.extend(warnings)
        
        return df, len(errors) == 0, errors
    
    def _resample_business_days(self, df: pd.DataFrame) -> pd.DataFrame:
        """Resample to business days only (exclude weekends and holidays)"""
        if df.empty or not isinstance(df.index, pd.DatetimeIndex):
            return df
        
        # Create business day range
        start_date = df.index.min()
        end_date = df.index.max()
        business_days = pd.bdate_range(start=start_date, end=end_date, freq='B')
        
        # Reindex to business days only
        df_resampled = df.reindex(business_days)
        
        # Count removed rows
        removed = len(df) - len(df_resampled.dropna(how='all'))
        if removed > 0:
            self.fixes_applied.append(f"Resampled to business days: removed {removed} non-business days")
        
        return df_resampled
    
    def _fill_gaps(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, int]:
        """Fill missing trading days with forward-filled data"""
        if df.empty or not isinstance(df.index, pd.DatetimeIndex):
            return df, 0
        
        # Create business day range
        start_date = df.index.min()
        end_date = df.index.max()
        business_days = pd.bdate_range(start=start_date, end=end_date, freq='B')
        
        # Find gaps
        existing_dates = set(df.index.normalize())
        expected_dates = set(business_days.normalize())
        gaps = expected_dates - existing_dates
        
        if not gaps:
            return df, 0
        
        # Reindex to fill gaps
        df_filled = df.reindex(business_days)
        
        # Forward fill price columns
        price_cols = [col for col in ['Open', 'High', 'Low', 'Close', 'Adj Close'] if col in df_filled.columns]
        if price_cols:
            df_filled[price_cols] = df_filled[price_cols].ffill()
        
        # Set volume to 0 for filled gaps
        if 'Volume' in df_filled.columns:
            df_filled.loc[df_filled.index.isin(gaps), 'Volume'] = 0
        
        return df_filled, len(gaps)
    
    def _generate_report(
        self,
        symbol: Optional[str],
        original_shape: Tuple[int, int],
        final_shape: Tuple[int, int],
        status: str,
        error: Optional[str] = None
    ) -> Dict[str, Any]:
        """Generate validation report"""
        report = {
            'symbol': symbol,
            'status': status,
            'original_shape': original_shape,
            'final_shape': final_shape,
            'rows_removed': original_shape[0] - final_shape[0],
            'rows_added': final_shape[0] - original_shape[0],
            'fixes_applied': self.fixes_applied.copy(),
            'errors': self.validation_errors.copy(),
            'warnings': self.validation_warnings.copy(),
            'timestamp': datetime.now(self.timezone).isoformat()
        }
        
        if error:
            report['error'] = error
        
        return report
    
    def validate_dataset(
        self,
        df: pd.DataFrame,
        symbol: Optional[str] = None,
        **kwargs
    ) -> Dict[str, Any]:
        """
        Validate dataset and return report without modifying data.
        
        Args:
            df: DataFrame to validate
            symbol: Optional symbol for reporting
            **kwargs: Additional validation options
        
        Returns:
            Validation report dictionary
        """
        # Create a copy for validation
        sanitized_df, report = self.sanitize(
            df.copy(),
            symbol=symbol,
            **kwargs
        )
        
        return report


def sanitize_ohlcv(
    df: pd.DataFrame,
    symbol: Optional[str] = None,
    timezone: str = 'Asia/Kolkata',
    **kwargs
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Convenience function to sanitize OHLCV data.
    
    Args:
        df: Input DataFrame
        symbol: Optional symbol for reporting
        timezone: Timezone for timestamps
        **kwargs: Additional sanitization options
    
    Returns:
        Tuple of (sanitized DataFrame, validation report)
    """
    sanitizer = DataSanitizer(timezone=timezone)
    return sanitizer.sanitize(df, symbol=symbol, **kwargs)

