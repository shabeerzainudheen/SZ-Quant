"""
Enhanced Options Flow Analysis Module
Detects unusual options activity, flow direction, and generates flow-based signals
"""
import logging
from typing import Dict, List, Optional, Any
import warnings

import numpy as np

logger = logging.getLogger(__name__)
warnings.filterwarnings('ignore', category=RuntimeWarning)


class OptionsFlowAnalysis:
    """Enhanced options flow analysis"""
    
    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        
    def detect_unusual_activity(self, option_data: Dict, current_price: float) -> List[Dict[str, Any]]:
        """
        Detect unusual options activity (UOA)
        
        Args:
            option_data: Option chain data
            current_price: Current stock price
            
        Returns:
            List of unusual activities detected
        """
        unusual_activities = []
        
        if not option_data or not option_data.get('records'):
            return unusual_activities
        
        try:
            records = option_data.get('records', {})
            data = records.get('data', [])
            
            if not data:
                return unusual_activities
            
            # Calculate average OI and volume for comparison
            all_call_oi = []
            all_put_oi = []
            all_call_volume = []
            all_put_volume = []
            
            for item in data:
                if isinstance(item, dict):
                    ce = item.get('CE', {})
                    pe = item.get('PE', {})
                    
                    if ce:
                        all_call_oi.append(ce.get('openInterest', 0))
                        all_call_volume.append(ce.get('totalTradedVolume', 0))
                    if pe:
                        all_put_oi.append(pe.get('openInterest', 0))
                        all_put_volume.append(pe.get('totalTradedVolume', 0))
            
            avg_call_oi = np.mean(all_call_oi) if all_call_oi else 0
            avg_put_oi = np.mean(all_put_oi) if all_put_oi else 0
            avg_call_volume = np.mean(all_call_volume) if all_call_volume else 0
            avg_put_volume = np.mean(all_put_volume) if all_put_volume else 0
            
            # Detect unusual activities
            for item in data:
                if not isinstance(item, dict):
                    continue
                
                strike = item.get('strikePrice', 0)
                ce = item.get('CE', {})
                pe = item.get('PE', {})
                
                # Check for unusual call buying
                if ce:
                    call_oi = ce.get('openInterest', 0)
                    call_volume = ce.get('totalTradedVolume', 0)
                    call_iv = ce.get('impliedVolatility', 0)
                    
                    # Large OI buildup
                    if call_oi > avg_call_oi * 2 and call_volume > avg_call_volume * 1.5:
                        unusual_activities.append({
                            'type': 'Unusual Call Buying',
                            'strike': strike,
                            'option_type': 'CE',
                            'oi': call_oi,
                            'volume': call_volume,
                            'iv': call_iv,
                            'distance_from_spot': abs(strike - current_price) / current_price * 100,
                            'signal': 'Bullish' if strike > current_price else 'Neutral',
                            'strength': min(100, (call_oi / avg_call_oi) * 50) if avg_call_oi > 0 else 0
                        })
                    
                    # High volume with low OI (day trading)
                    if call_volume > avg_call_volume * 3 and call_oi < avg_call_oi * 0.5:
                        unusual_activities.append({
                            'type': 'High Call Volume (Day Trading)',
                            'strike': strike,
                            'option_type': 'CE',
                            'oi': call_oi,
                            'volume': call_volume,
                            'signal': 'Neutral',
                            'strength': 30
                        })
                
                # Check for unusual put buying
                if pe:
                    put_oi = pe.get('openInterest', 0)
                    put_volume = pe.get('totalTradedVolume', 0)
                    put_iv = pe.get('impliedVolatility', 0)
                    
                    # Large OI buildup
                    if put_oi > avg_put_oi * 2 and put_volume > avg_put_volume * 1.5:
                        unusual_activities.append({
                            'type': 'Unusual Put Buying',
                            'strike': strike,
                            'option_type': 'PE',
                            'oi': put_oi,
                            'volume': put_volume,
                            'iv': put_iv,
                            'distance_from_spot': abs(strike - current_price) / current_price * 100,
                            'signal': 'Bearish' if strike < current_price else 'Hedging',
                            'strength': min(100, (put_oi / avg_put_oi) * 50) if avg_put_oi > 0 else 0
                        })
                    
                    # High volume with low OI
                    if put_volume > avg_put_volume * 3 and put_oi < avg_put_oi * 0.5:
                        unusual_activities.append({
                            'type': 'High Put Volume (Day Trading)',
                            'strike': strike,
                            'option_type': 'PE',
                            'oi': put_oi,
                            'volume': put_volume,
                            'signal': 'Neutral',
                            'strength': 30
                        })
            
            # Sort by strength
            unusual_activities.sort(key=lambda x: x.get('strength', 0), reverse=True)
            
        except Exception as e:
            logger.error(f"Error detecting unusual options activity: {e}", exc_info=True)
        
        return unusual_activities
    
    def analyze_flow_direction(self, option_data: Dict, current_price: float) -> Dict[str, Any]:
        """
        Analyze options flow direction
        
        Returns:
            Dictionary with flow analysis
        """
        if not option_data or not option_data.get('records'):
            return {}
        
        try:
            records = option_data.get('records', {})
            data = records.get('data', [])
            
            if not data:
                return {}
            
            # Analyze flow by strike
            call_flow = []
            put_flow = []
            
            for item in data:
                if not isinstance(item, dict):
                    continue
                
                strike = item.get('strikePrice', 0)
                ce = item.get('CE', {})
                pe = item.get('PE', {})
                
                if ce:
                    call_flow.append({
                        'strike': strike,
                        'oi': ce.get('openInterest', 0),
                        'volume': ce.get('totalTradedVolume', 0),
                        'iv': ce.get('impliedVolatility', 0)
                    })
                
                if pe:
                    put_flow.append({
                        'strike': strike,
                        'oi': pe.get('openInterest', 0),
                        'volume': pe.get('totalTradedVolume', 0),
                        'iv': pe.get('impliedVolatility', 0)
                    })
            
            # Calculate flow metrics
            total_call_oi = sum(f['oi'] for f in call_flow)
            total_put_oi = sum(f['oi'] for f in put_flow)
            total_call_volume = sum(f['volume'] for f in call_flow)
            total_put_volume = sum(f['volume'] for f in put_flow)
            
            # PCR
            pcr_oi = total_put_oi / total_call_oi if total_call_oi > 0 else 0
            pcr_volume = total_put_volume / total_call_volume if total_call_volume > 0 else 0
            
            # Flow direction
            # High call OI at higher strikes = bullish
            # High put OI at lower strikes = bearish
            call_oi_above_spot = sum(f['oi'] for f in call_flow if f['strike'] > current_price)
            put_oi_below_spot = sum(f['oi'] for f in put_flow if f['strike'] < current_price)
            
            flow_direction = 'Neutral'
            if call_oi_above_spot > put_oi_below_spot * 1.5:
                flow_direction = 'Bullish'
            elif put_oi_below_spot > call_oi_above_spot * 1.5:
                flow_direction = 'Bearish'
            
            return {
                'pcr_oi': round(pcr_oi, 3),
                'pcr_volume': round(pcr_volume, 3),
                'flow_direction': flow_direction,
                'call_oi_above_spot': call_oi_above_spot,
                'put_oi_below_spot': put_oi_below_spot,
                'total_call_oi': total_call_oi,
                'total_put_oi': total_put_oi,
                'total_call_volume': total_call_volume,
                'total_put_volume': total_put_volume,
                'signal': 'Buy' if flow_direction == 'Bullish' else 'Sell' if flow_direction == 'Bearish' else 'Neutral'
            }
            
        except Exception as e:
            logger.error(f"Error analyzing options flow: {e}", exc_info=True)
            return {}
    
    def detect_sweep_orders(self, option_data: Dict) -> List[Dict[str, Any]]:
        """
        Detect potential sweep orders (large orders executed across multiple strikes)
        
        Note: This is a simplified detection - actual sweep detection requires real-time data
        
        Returns:
            List of potential sweep orders
        """
        sweeps = []
        
        # TODO: Implement actual sweep order detection
        # This would require:
        # - Real-time options data
        # - Volume spike detection across multiple strikes
        # - Time-based analysis
        
        return sweeps
    
    def get_flow_signals(self, option_data: Dict, current_price: float) -> Dict[str, Any]:
        """
        Get comprehensive options flow signals
        
        Returns:
            Dictionary with all flow-based signals
        """
        unusual = self.detect_unusual_activity(option_data, current_price)
        flow = self.analyze_flow_direction(option_data, current_price)
        
        # Aggregate signals
        bullish_signals = sum(1 for u in unusual if u.get('signal') == 'Bullish')
        bearish_signals = sum(1 for u in unusual if u.get('signal') == 'Bearish')
        
        overall_signal = 'Neutral'
        if bullish_signals > bearish_signals * 1.5:
            overall_signal = 'Bullish'
        elif bearish_signals > bullish_signals * 1.5:
            overall_signal = 'Bearish'
        
        return {
            'overall_signal': overall_signal,
            'flow_direction': flow.get('flow_direction', 'Neutral'),
            'pcr_oi': flow.get('pcr_oi', 0),
            'pcr_volume': flow.get('pcr_volume', 0),
            'unusual_activities': unusual[:5],  # Top 5
            'bullish_signals': bullish_signals,
            'bearish_signals': bearish_signals,
            'confidence': min(100, (bullish_signals + bearish_signals) * 15)
        }

