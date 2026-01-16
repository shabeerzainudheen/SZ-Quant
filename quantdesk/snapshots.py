"""
Data Snapshot Manager for Provenance and Reproducibility

Provides immutable data snapshots with metadata tracking:
- Source (yfinance, NSE API, MoneyControl)
- Timestamp
- Query parameters
- Snapshot ID for reproducibility
"""
import json
import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
import hashlib

import pandas as pd

logger = logging.getLogger(__name__)


class SnapshotManager:
    """
    Manages immutable data snapshots for reproducibility.
    
    Snapshot structure:
    snapshots/
    ├── YYYYMMDD_HHMM/          # Snapshot ID
    │   ├── metadata.json        # Snapshot metadata
    │   ├── ohlcv/               # OHLCV data
    │   │   └── {symbol}.parquet
    │   ├── options/             # Options data
    │   │   └── {symbol}.parquet
    │   └── prices/              # Current prices
    │       └── {symbol}.json
    """
    
    def __init__(self, snapshots_dir: str = "snapshots"):
        self.snapshots_dir = Path(snapshots_dir)
        self.snapshots_dir.mkdir(exist_ok=True)
        self.current_snapshot_id: Optional[str] = None
        self.current_snapshot_dir: Optional[Path] = None
    
    def create_snapshot(self, snapshot_id: Optional[str] = None) -> str:
        """
        Create a new snapshot directory.
        
        Args:
            snapshot_id: Optional snapshot ID (format: YYYYMMDD_HHMM).
                        If None, generates from current timestamp.
        
        Returns:
            Snapshot ID
        """
        if snapshot_id is None:
            now = datetime.now()
            snapshot_id = now.strftime("%Y%m%d_%H%M%S")
        
        snapshot_dir = self.snapshots_dir / snapshot_id
        snapshot_dir.mkdir(exist_ok=True)
        
        # Create subdirectories
        (snapshot_dir / "ohlcv").mkdir(exist_ok=True)
        (snapshot_dir / "options").mkdir(exist_ok=True)
        (snapshot_dir / "prices").mkdir(exist_ok=True)
        
        # Initialize metadata
        metadata = {
            'snapshot_id': snapshot_id,
            'created_at': datetime.now().isoformat(),
            'data_sources': {},
            'ohlcv_snapshots': {},
            'options_snapshots': {},
            'price_snapshots': {}
        }
        
        metadata_file = snapshot_dir / "metadata.json"
        with open(metadata_file, 'w') as f:
            json.dump(metadata, f, indent=2)
        
        self.current_snapshot_id = snapshot_id
        self.current_snapshot_dir = snapshot_dir
        
        logger.info(f"Created snapshot: {snapshot_id}")
        return snapshot_id
    
    def save_ohlcv(
        self, 
        symbol: str, 
        df: pd.DataFrame, 
        source: str,
        query_params: Dict[str, Any],
        snapshot_id: Optional[str] = None
    ) -> str:
        """
        Save OHLCV data to snapshot.
        
        Args:
            symbol: Stock symbol
            df: OHLCV DataFrame
            source: Data source (e.g., 'yfinance', 'NSE')
            query_params: Query parameters (period, interval, etc.)
            snapshot_id: Snapshot ID (uses current if None)
        
        Returns:
            Path to saved file
        """
        if snapshot_id is None:
            snapshot_id = self.current_snapshot_id
            snapshot_dir = self.current_snapshot_dir
        else:
            snapshot_dir = self.snapshots_dir / snapshot_id
        
        if snapshot_dir is None or not snapshot_dir.exists():
            raise ValueError(f"Snapshot {snapshot_id} does not exist. Create it first.")
        
        # Sanitize symbol for filename
        safe_symbol = symbol.replace('.', '_').replace('^', 'INDEX_')
        file_path = snapshot_dir / "ohlcv" / f"{safe_symbol}.parquet"
        
        # Save as parquet (handle mixed types by converting to string where needed)
        # Some columns like 'Dividends' may have mixed types (string/int)
        df_clean = df.copy()
        for col in df_clean.columns:
            if df_clean[col].dtype == 'object':
                # Try to convert to numeric, if fails keep as string
                try:
                    df_clean[col] = pd.to_numeric(df_clean[col], errors='coerce')
                except Exception:
                    # Keep as string if conversion fails
                    df_clean[col] = df_clean[col].astype(str)
        
        df_clean.to_parquet(file_path, engine='pyarrow', compression='snappy')
        
        # Update metadata
        metadata_file = snapshot_dir / "metadata.json"
        with open(metadata_file, 'r') as f:
            metadata = json.load(f)
        
        metadata['ohlcv_snapshots'][symbol] = {
            'file': str(file_path.relative_to(snapshot_dir)),
            'source': source,
            'query_params': query_params,
            'timestamp': datetime.now().isoformat(),
            'rows': len(df),
            'columns': list(df.columns),
            'date_range': {
                'start': str(df.index[0]) if not df.empty else None,
                'end': str(df.index[-1]) if not df.empty else None
            }
        }
        
        if source not in metadata['data_sources']:
            metadata['data_sources'][source] = []
        metadata['data_sources'][source].append(symbol)
        
        with open(metadata_file, 'w') as f:
            json.dump(metadata, f, indent=2)
        
        logger.debug(f"Saved OHLCV snapshot: {symbol} -> {file_path}")
        return str(file_path)
    
    def save_options(
        self,
        symbol: str,
        data: Dict[str, Any],
        source: str,
        query_params: Dict[str, Any],
        snapshot_id: Optional[str] = None
    ) -> str:
        """
        Save options chain data to snapshot.
        
        Args:
            symbol: Stock symbol
            data: Options chain data (dict)
            source: Data source (e.g., 'NSE API')
            query_params: Query parameters
            snapshot_id: Snapshot ID (uses current if None)
        
        Returns:
            Path to saved file
        """
        if snapshot_id is None:
            snapshot_id = self.current_snapshot_id
            snapshot_dir = self.current_snapshot_dir
        else:
            snapshot_dir = self.snapshots_dir / snapshot_id
        
        if snapshot_dir is None or not snapshot_dir.exists():
            raise ValueError(f"Snapshot {snapshot_id} does not exist. Create it first.")
        
        # Convert dict to DataFrame for parquet storage
        # Store as JSON for now (options data is nested)
        safe_symbol = symbol.replace('.', '_').replace('^', 'INDEX_')
        file_path = snapshot_dir / "options" / f"{safe_symbol}.json"
        
        with open(file_path, 'w') as f:
            json.dump(data, f, indent=2)
        
        # Update metadata
        metadata_file = snapshot_dir / "metadata.json"
        with open(metadata_file, 'r') as f:
            metadata = json.load(f)
        
        metadata['options_snapshots'][symbol] = {
            'file': str(file_path.relative_to(snapshot_dir)),
            'source': source,
            'query_params': query_params,
            'timestamp': datetime.now().isoformat(),
            'has_data': bool(data)
        }
        
        if source not in metadata['data_sources']:
            metadata['data_sources'][source] = []
        if symbol not in metadata['data_sources'][source]:
            metadata['data_sources'][source].append(symbol)
        
        with open(metadata_file, 'w') as f:
            json.dump(metadata, f, indent=2)
        
        logger.debug(f"Saved options snapshot: {symbol} -> {file_path}")
        return str(file_path)
    
    def save_price(
        self,
        symbol: str,
        price: float,
        source: str,
        query_params: Dict[str, Any],
        snapshot_id: Optional[str] = None
    ) -> str:
        """
        Save current price to snapshot.
        
        Args:
            symbol: Stock symbol
            price: Current price
            source: Data source
            query_params: Query parameters
            snapshot_id: Snapshot ID (uses current if None)
        
        Returns:
            Path to saved file
        """
        if snapshot_id is None:
            snapshot_id = self.current_snapshot_id
            snapshot_dir = self.current_snapshot_dir
        else:
            snapshot_dir = self.snapshots_dir / snapshot_id
        
        if snapshot_dir is None or not snapshot_dir.exists():
            raise ValueError(f"Snapshot {snapshot_id} does not exist. Create it first.")
        
        safe_symbol = symbol.replace('.', '_').replace('^', 'INDEX_')
        file_path = snapshot_dir / "prices" / f"{safe_symbol}.json"
        
        price_data = {
            'symbol': symbol,
            'price': price,
            'source': source,
            'query_params': query_params,
            'timestamp': datetime.now().isoformat()
        }
        
        with open(file_path, 'w') as f:
            json.dump(price_data, f, indent=2)
        
        # Update metadata
        metadata_file = snapshot_dir / "metadata.json"
        with open(metadata_file, 'r') as f:
            metadata = json.load(f)
        
        metadata['price_snapshots'][symbol] = {
            'file': str(file_path.relative_to(snapshot_dir)),
            'source': source,
            'query_params': query_params,
            'timestamp': datetime.now().isoformat(),
            'price': price
        }
        
        if source not in metadata['data_sources']:
            metadata['data_sources'][source] = []
        if symbol not in metadata['data_sources'][source]:
            metadata['data_sources'][source].append(symbol)
        
        with open(metadata_file, 'w') as f:
            json.dump(metadata, f, indent=2)
        
        logger.debug(f"Saved price snapshot: {symbol} -> {file_path}")
        return str(file_path)
    
    def load_ohlcv(self, symbol: str, snapshot_id: str) -> pd.DataFrame:
        """
        Load OHLCV data from snapshot.
        
        Args:
            symbol: Stock symbol
            snapshot_id: Snapshot ID
        
        Returns:
            OHLCV DataFrame
        """
        snapshot_dir = self.snapshots_dir / snapshot_id
        if not snapshot_dir.exists():
            raise ValueError(f"Snapshot {snapshot_id} does not exist")
        
        safe_symbol = symbol.replace('.', '_').replace('^', 'INDEX_')
        file_path = snapshot_dir / "ohlcv" / f"{safe_symbol}.parquet"
        
        if not file_path.exists():
            raise FileNotFoundError(f"OHLCV data for {symbol} not found in snapshot {snapshot_id}")
        
        df = pd.read_parquet(file_path, engine='pyarrow')
        return df
    
    def load_options(self, symbol: str, snapshot_id: str) -> Dict[str, Any]:
        """
        Load options chain data from snapshot.
        
        Args:
            symbol: Stock symbol
            snapshot_id: Snapshot ID
        
        Returns:
            Options chain data dict
        """
        snapshot_dir = self.snapshots_dir / snapshot_id
        if not snapshot_dir.exists():
            raise ValueError(f"Snapshot {snapshot_id} does not exist")
        
        safe_symbol = symbol.replace('.', '_').replace('^', 'INDEX_')
        file_path = snapshot_dir / "options" / f"{safe_symbol}.json"
        
        if not file_path.exists():
            raise FileNotFoundError(f"Options data for {symbol} not found in snapshot {snapshot_id}")
        
        with open(file_path, 'r') as f:
            data = json.load(f)
        
        return data
    
    def load_price(self, symbol: str, snapshot_id: str) -> float:
        """
        Load current price from snapshot.
        
        Args:
            symbol: Stock symbol
            snapshot_id: Snapshot ID
        
        Returns:
            Current price
        """
        snapshot_dir = self.snapshots_dir / snapshot_id
        if not snapshot_dir.exists():
            raise ValueError(f"Snapshot {snapshot_id} does not exist")
        
        safe_symbol = symbol.replace('.', '_').replace('^', 'INDEX_')
        file_path = snapshot_dir / "prices" / f"{safe_symbol}.json"
        
        if not file_path.exists():
            raise FileNotFoundError(f"Price data for {symbol} not found in snapshot {snapshot_id}")
        
        with open(file_path, 'r') as f:
            price_data = json.load(f)
        
        return price_data['price']
    
    def get_metadata(self, snapshot_id: str) -> Dict[str, Any]:
        """
        Get snapshot metadata.
        
        Args:
            snapshot_id: Snapshot ID
        
        Returns:
            Metadata dictionary
        """
        snapshot_dir = self.snapshots_dir / snapshot_id
        if not snapshot_dir.exists():
            raise ValueError(f"Snapshot {snapshot_id} does not exist")
        
        metadata_file = snapshot_dir / "metadata.json"
        with open(metadata_file, 'r') as f:
            return json.load(f)
    
    def list_snapshots(self) -> List[str]:
        """
        List all available snapshots.
        
        Returns:
            List of snapshot IDs
        """
        snapshots = []
        for item in self.snapshots_dir.iterdir():
            if item.is_dir() and (item / "metadata.json").exists():
                snapshots.append(item.name)
        
        return sorted(snapshots, reverse=True)  # Most recent first
    
    def delete_snapshot(self, snapshot_id: str) -> bool:
        """
        Delete a snapshot (use with caution - snapshots are meant to be immutable).
        
        Args:
            snapshot_id: Snapshot ID
        
        Returns:
            True if deleted, False otherwise
        """
        snapshot_dir = self.snapshots_dir / snapshot_id
        if not snapshot_dir.exists():
            return False
        
        try:
            shutil.rmtree(snapshot_dir)
            logger.warning(f"Deleted snapshot: {snapshot_id}")
            return True
        except Exception as e:
            logger.error(f"Error deleting snapshot {snapshot_id}: {e}")
            return False
    
    def get_snapshot_hash(self, snapshot_id: str) -> str:
        """
        Calculate hash of snapshot for integrity verification.
        
        Args:
            snapshot_id: Snapshot ID
        
        Returns:
            SHA256 hash of snapshot
        """
        snapshot_dir = self.snapshots_dir / snapshot_id
        if not snapshot_dir.exists():
            raise ValueError(f"Snapshot {snapshot_id} does not exist")
        
        hasher = hashlib.sha256()
        
        # Hash metadata file
        metadata_file = snapshot_dir / "metadata.json"
        if metadata_file.exists():
            with open(metadata_file, 'rb') as f:
                hasher.update(f.read())
        
        # Hash all data files
        for subdir in ['ohlcv', 'options', 'prices']:
            subdir_path = snapshot_dir / subdir
            if subdir_path.exists():
                for file_path in sorted(subdir_path.iterdir()):
                    if file_path.is_file():
                        with open(file_path, 'rb') as f:
                            hasher.update(f.read())
        
        return hasher.hexdigest()

