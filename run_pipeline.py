"""
Config-Driven Pipeline Runner CLI

Usage:
    python run_pipeline.py [--config CONFIG_FILE] [--snapshot-id SNAPSHOT_ID] [--reproduce RUN_ID]
    
Examples:
    # Run with new snapshot
    python run_pipeline.py --config config.json
    
    # Run with existing snapshot
    python run_pipeline.py --config config.json --snapshot-id 20241110_083000
    
    # Reproduce a previous run
    python run_pipeline.py --reproduce 20241110_083000
"""
import argparse
import json
import logging
import sys
from pathlib import Path

from quantdesk.pipeline import (
    run_pipeline_from_config,
    reproduce_run_from_id
)
from quantdesk.utils import setup_logging

setup_logging()
logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description='Run QuantDesk pipeline with config-driven execution and snapshot support'
    )
    parser.add_argument(
        '--config',
        type=str,
        default='config.json',
        help='Path to config JSON file (default: config.json)'
    )
    parser.add_argument(
        '--snapshot-id',
        type=str,
        default=None,
        help='Snapshot ID to use (creates new if not provided)'
    )
    parser.add_argument(
        '--no-snapshot',
        action='store_true',
        help='Run without creating snapshot'
    )
    parser.add_argument(
        '--reproduce',
        type=str,
        default=None,
        help='Reproduce a previous run by run ID'
    )
    parser.add_argument(
        '--run-id',
        type=str,
        default=None,
        help='Run ID (generated if not provided)'
    )
    parser.add_argument(
        '--description',
        type=str,
        default=None,
        help='Run description'
    )
    parser.add_argument(
        '--output',
        type=str,
        default=None,
        help='Output file path for results (JSON)'
    )
    
    args = parser.parse_args()
    
    # Reproduce mode
    if args.reproduce:
        try:
            print(f"Reproducing run: {args.reproduce}")
            result = reproduce_run_from_id(args.reproduce)
            
            print("\nRun reproduced successfully!")
            print(f"  New Run ID: {result['run_id']}")
            print(f"  Snapshot ID: {result['snapshot_id']}")
            print(f"  Trade Ideas: {len(result.get('trade_ideas', []))}")
            print(f"  Signals: {len(result.get('signals', []))}")
            
            if args.output:
                with open(args.output, 'w') as f:
                    json.dump(result, f, indent=2, default=str)
                print(f"\n  Results saved to: {args.output}")
            
            return 0
        except Exception as e:
            logger.error(f"Error reproducing run: {e}", exc_info=True)
            print(f"\nError: {e}")
            return 1
    
    # Normal run mode
    if not Path(args.config).exists():
        print(f"Error: Config file not found: {args.config}")
        return 1
    
    try:
        print(f"Running pipeline with config: {args.config}")
        if args.snapshot_id:
            print(f"  Using snapshot: {args.snapshot_id}")
        elif not args.no_snapshot:
            print(f"  Creating new snapshot...")
        
        result = run_pipeline_from_config(
            config_path=args.config,
            snapshot_id=args.snapshot_id,
            create_snapshot=not args.no_snapshot,
            run_id=args.run_id,
            description=args.description
        )
        
        print("\nPipeline completed successfully!")
        print(f"  Run ID: {result['run_id']}")
        print(f"  Snapshot ID: {result['snapshot_id']}")
        print(f"  Status: {result['status']}")
        print(f"  Trade Ideas: {len(result.get('trade_ideas', []))}")
        print(f"  Signals: {len(result.get('signals', []))}")
        
        if 'metrics' in result:
            metrics = result['metrics']
            print(f"\n  Metrics:")
            print(f"    Processed: {metrics.get('processed_symbols', 0)}/{metrics.get('total_symbols', 0)}")
            print(f"    LONG: {metrics.get('long_signals', 0)}")
            print(f"    SHORT: {metrics.get('short_signals', 0)}")
            print(f"    NEUTRAL: {metrics.get('neutral_signals', 0)}")
            print(f"    Avg Score: {metrics.get('avg_composite_score', 0):.1f}")
        
        if args.output:
            with open(args.output, 'w') as f:
                json.dump(result, f, indent=2, default=str)
            print(f"\n  Results saved to: {args.output}")
        
        print(f"\n  To reproduce this run:")
        print(f"    python run_pipeline.py --reproduce {result['run_id']}")
        
        return 0
        
    except Exception as e:
        logger.error(f"Error running pipeline: {e}", exc_info=True)
        print(f"\nError: {e}")
        return 1


if __name__ == '__main__':
    sys.exit(main())

