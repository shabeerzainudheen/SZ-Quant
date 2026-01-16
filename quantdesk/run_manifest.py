"""
Run Manifest System for Deterministic Pipeline Execution

Tracks:
- Run ID
- Configuration used
- Snapshot ID
- Inputs/Outputs
- Timestamps
- Reproducibility metadata
"""
import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
import hashlib

logger = logging.getLogger(__name__)


class RunManifest:
    """
    Manages run manifests for deterministic pipeline execution.
    
    Manifest structure:
    runs/
    ├── {run_id}/
    │   ├── manifest.json        # Run manifest
    │   ├── config.json          # Configuration used
    │   ├── outputs/             # Run outputs
    │   │   ├── trade_ideas.json
    │   │   ├── signals.json
    │   │   └── ...
    │   └── logs/                # Run logs
    """
    
    def __init__(self, runs_dir: str = "runs"):
        self.runs_dir = Path(runs_dir)
        self.runs_dir.mkdir(exist_ok=True)
        self.current_run_id: Optional[str] = None
        self.current_run_dir: Optional[Path] = None
    
    def create_run(
        self,
        config: Dict[str, Any],
        snapshot_id: Optional[str] = None,
        run_id: Optional[str] = None,
        description: Optional[str] = None
    ) -> str:
        """
        Create a new run manifest.
        
        Args:
            config: Configuration dictionary
            snapshot_id: Snapshot ID to use (optional)
            run_id: Run ID (generated if None)
            description: Optional run description
        
        Returns:
            Run ID
        """
        if run_id is None:
            now = datetime.now()
            run_id = now.strftime("%Y%m%d_%H%M%S")
        
        run_dir = self.runs_dir / run_id
        run_dir.mkdir(exist_ok=True)
        (run_dir / "outputs").mkdir(exist_ok=True)
        (run_dir / "logs").mkdir(exist_ok=True)
        
        # Calculate config hash for reproducibility
        config_str = json.dumps(config, sort_keys=True)
        config_hash = hashlib.sha256(config_str.encode()).hexdigest()[:16]
        
        # Create manifest
        manifest = {
            'run_id': run_id,
            'created_at': datetime.now().isoformat(),
            'description': description,
            'snapshot_id': snapshot_id,
            'config_hash': config_hash,
            'config': config,
            'status': 'created',
            'inputs': {
                'watchlist': config.get('screener', {}).get('watchlist', []),
                'symbols': []
            },
            'outputs': {},
            'metrics': {},
            'reproducibility': {
                'config_file': None,
                'snapshot_id': snapshot_id,
                'deterministic': True
            }
        }
        
        # Save manifest
        manifest_file = run_dir / "manifest.json"
        with open(manifest_file, 'w') as f:
            json.dump(manifest, f, indent=2)
        
        # Save config
        config_file = run_dir / "config.json"
        with open(config_file, 'w') as f:
            json.dump(config, f, indent=2)
        
        self.current_run_id = run_id
        self.current_run_dir = run_dir
        
        logger.info(f"Created run: {run_id} (snapshot: {snapshot_id})")
        return run_id
    
    def update_status(self, status: str, run_id: Optional[str] = None):
        """
        Update run status.
        
        Args:
            status: Status (created, running, completed, failed)
            run_id: Run ID (uses current if None)
        """
        if run_id is None:
            run_id = self.current_run_id
            run_dir = self.current_run_dir
        else:
            run_dir = self.runs_dir / run_id
        
        if run_dir is None or not run_dir.exists():
            raise ValueError(f"Run {run_id} does not exist")
        
        manifest_file = run_dir / "manifest.json"
        with open(manifest_file, 'r') as f:
            manifest = json.load(f)
        
        manifest['status'] = status
        manifest['updated_at'] = datetime.now().isoformat()
        
        with open(manifest_file, 'w') as f:
            json.dump(manifest, f, indent=2)
    
    def add_input(self, symbol: str, run_id: Optional[str] = None):
        """
        Add input symbol to run.
        
        Args:
            symbol: Stock symbol
            run_id: Run ID (uses current if None)
        """
        if run_id is None:
            run_id = self.current_run_id
            run_dir = self.current_run_dir
        else:
            run_dir = self.runs_dir / run_id
        
        if run_dir is None or not run_dir.exists():
            raise ValueError(f"Run {run_id} does not exist")
        
        manifest_file = run_dir / "manifest.json"
        with open(manifest_file, 'r') as f:
            manifest = json.load(f)
        
        if symbol not in manifest['inputs']['symbols']:
            manifest['inputs']['symbols'].append(symbol)
        
        with open(manifest_file, 'w') as f:
            json.dump(manifest, f, indent=2)
    
    def save_output(
        self,
        output_name: str,
        data: Any,
        run_id: Optional[str] = None
    ) -> str:
        """
        Save run output.
        
        Args:
            output_name: Output name (e.g., 'trade_ideas', 'signals')
            data: Output data (dict, list, etc.)
            run_id: Run ID (uses current if None)
        
        Returns:
            Path to saved file
        """
        if run_id is None:
            run_id = self.current_run_id
            run_dir = self.current_run_dir
        else:
            run_dir = self.runs_dir / run_id
        
        if run_dir is None or not run_dir.exists():
            raise ValueError(f"Run {run_id} does not exist")
        
        outputs_dir = run_dir / "outputs"
        output_file = outputs_dir / f"{output_name}.json"
        
        # Save output
        with open(output_file, 'w') as f:
            json.dump(data, f, indent=2, default=str)
        
        # Update manifest
        manifest_file = run_dir / "manifest.json"
        with open(manifest_file, 'r') as f:
            manifest = json.load(f)
        
        manifest['outputs'][output_name] = {
            'file': str(output_file.relative_to(run_dir)),
            'timestamp': datetime.now().isoformat(),
            'size': output_file.stat().st_size
        }
        
        with open(manifest_file, 'w') as f:
            json.dump(manifest, f, indent=2)
        
        logger.debug(f"Saved output: {output_name} -> {output_file}")
        return str(output_file)
    
    def add_metrics(self, metrics: Dict[str, Any], run_id: Optional[str] = None):
        """
        Add metrics to run.
        
        Args:
            metrics: Metrics dictionary
            run_id: Run ID (uses current if None)
        """
        if run_id is None:
            run_id = self.current_run_id
            run_dir = self.current_run_dir
        else:
            run_dir = self.runs_dir / run_id
        
        if run_dir is None or not run_dir.exists():
            raise ValueError(f"Run {run_id} does not exist")
        
        manifest_file = run_dir / "manifest.json"
        with open(manifest_file, 'r') as f:
            manifest = json.load(f)
        
        manifest['metrics'].update(metrics)
        manifest['metrics']['updated_at'] = datetime.now().isoformat()
        
        with open(manifest_file, 'w') as f:
            json.dump(manifest, f, indent=2)
    
    def get_manifest(self, run_id: str) -> Dict[str, Any]:
        """
        Get run manifest.
        
        Args:
            run_id: Run ID
        
        Returns:
            Manifest dictionary
        """
        run_dir = self.runs_dir / run_id
        if not run_dir.exists():
            raise ValueError(f"Run {run_id} does not exist")
        
        manifest_file = run_dir / "manifest.json"
        with open(manifest_file, 'r') as f:
            return json.load(f)
    
    def get_config(self, run_id: str) -> Dict[str, Any]:
        """
        Get configuration used for run.
        
        Args:
            run_id: Run ID
        
        Returns:
            Configuration dictionary
        """
        run_dir = self.runs_dir / run_id
        if not run_dir.exists():
            raise ValueError(f"Run {run_id} does not exist")
        
        config_file = run_dir / "config.json"
        with open(config_file, 'r') as f:
            return json.load(f)
    
    def load_output(self, output_name: str, run_id: str) -> Any:
        """
        Load run output.
        
        Args:
            output_name: Output name
            run_id: Run ID
        
        Returns:
            Output data
        """
        run_dir = self.runs_dir / run_id
        if not run_dir.exists():
            raise ValueError(f"Run {run_id} does not exist")
        
        output_file = run_dir / "outputs" / f"{output_name}.json"
        if not output_file.exists():
            raise FileNotFoundError(f"Output {output_name} not found for run {run_id}")
        
        with open(output_file, 'r') as f:
            return json.load(f)
    
    def list_runs(self) -> List[str]:
        """
        List all runs.
        
        Returns:
            List of run IDs
        """
        runs = []
        for item in self.runs_dir.iterdir():
            if item.is_dir() and (item / "manifest.json").exists():
                runs.append(item.name)
        
        return sorted(runs, reverse=True)  # Most recent first
    
    def verify_reproducibility(self, run_id: str) -> Dict[str, Any]:
        """
        Verify that a run can be reproduced.
        
        Args:
            run_id: Run ID
        
        Returns:
            Verification results
        """
        manifest = self.get_manifest(run_id)
        config = self.get_config(run_id)
        
        # Verify config hash
        config_str = json.dumps(config, sort_keys=True)
        config_hash = hashlib.sha256(config_str.encode()).hexdigest()[:16]
        
        result = {
            'run_id': run_id,
            'has_snapshot': manifest.get('snapshot_id') is not None,
            'snapshot_id': manifest.get('snapshot_id'),
            'config_hash_match': config_hash == manifest.get('config_hash'),
            'config_hash': config_hash,
            'reproducible': (
                manifest.get('snapshot_id') is not None and
                config_hash == manifest.get('config_hash')
            ),
            'missing_requirements': []
        }
        
        if not result['has_snapshot']:
            result['missing_requirements'].append('snapshot_id')
        if not result['config_hash_match']:
            result['missing_requirements'].append('config_integrity')
        
        return result

