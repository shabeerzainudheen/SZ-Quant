"""Convert technical signals into human-friendly explanations"""
import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import pandas_ta as ta

logger = logging.getLogger(__name__)


class SignalExplainer:
    """
    Centralized explanation generation with templating, short/long modes, and confidence metadata.
    
    Features:
    - Parameterized templates (extract values from signal reasons)
    - Short and long explanation modes
    - Confidence scoring for each explanation
    - Deduplication to remove redundant explanations
    """
    
    def __init__(self):
        # Signal templates with short/long versions and parameter extraction
        self.signal_templates = {
            # Technical signals
            'breakout': {
                'pattern': r'breakout above\s+(\d+(?:\.\d+)?)',
                'short': 'Price broke above {price} with strong volume.',
                'long': 'Price broke above {price} with strong buying volume. This suggests momentum is building and the asset may continue rising.',
                'confidence_base': 0.75,
                'param_extractors': {
                    'price': lambda m: m.group(1) if m else None
                }
            },
            'rsi_oversold': {
                'pattern': r'RSI oversold\s*\(RSI:\s*(\d+(?:\.\d+)?)\)',
                'short': 'RSI at {rsi} indicates oversold condition.',
                'long': 'RSI at {rsi} indicates the asset is oversold (below 30), meaning it has fallen too much too fast. This often leads to a bounce back up as buyers step in.',
                'confidence_base': 0.70,
                'param_extractors': {
                    'rsi': lambda m: m.group(1) if m else 'low'
                }
            },
            'rsi_overbought': {
                'pattern': r'RSI overbought\s*\(RSI:\s*(\d+(?:\.\d+)?)\)',
                'short': 'RSI at {rsi} indicates overbought condition.',
                'long': 'RSI at {rsi} indicates the asset is overbought (above 70), meaning it has risen too much too fast. This often leads to a pullback as sellers take profits.',
                'confidence_base': 0.70,
                'param_extractors': {
                    'rsi': lambda m: m.group(1) if m else 'high'
                }
            },
            'macd_bullish': {
                'pattern': r'MACD bullish\s*(?:crossover)?',
                'short': 'MACD bullish crossover detected.',
                'long': 'The momentum indicators show a bullish crossover, suggesting the uptrend is strengthening.',
                'confidence_base': 0.65,
                'param_extractors': {}
            },
            'macd_bearish': {
                'pattern': r'MACD bearish\s*(?:crossover)?',
                'short': 'MACD bearish crossover detected.',
                'long': 'The momentum indicators show a bearish crossover, suggesting the downtrend is strengthening.',
                'confidence_base': 0.65,
                'param_extractors': {}
            },
            'bollinger_breakout': {
                'pattern': r'Breakout above upper Bollinger\s*(?:Band)?',
                'short': 'Price broke above upper Bollinger Band.',
                'long': 'Price broke above the upper Bollinger Band, indicating strong momentum. However, this can also mean the asset is overextended.',
                'confidence_base': 0.60,
                'param_extractors': {}
            },
            'bollinger_oversold': {
                'pattern': r'Oversold at lower Bollinger\s*(?:Band)?',
                'short': 'Price touched lower Bollinger Band (oversold).',
                'long': 'Price touched the lower Bollinger Band, suggesting the asset is oversold and may bounce back.',
                'confidence_base': 0.60,
                'param_extractors': {}
            },
            'volume_surge': {
                'pattern': r'Volume surge\s*(?:\((\d+(?:\.\d+)?)x\))?',
                'short': 'Volume surge detected.',
                'long': 'Trading volume spiked significantly ({multiplier}x average), indicating strong interest. High volume confirms the price movement is meaningful.',
                'confidence_base': 0.70,
                'param_extractors': {
                    'multiplier': lambda m: m.group(1) if m and m.group(1) else 'high'
                }
            },
            'adx_trend': {
                'pattern': r'Strong (uptrend|downtrend)\s*\(ADX:\s*(\d+(?:\.\d+)?)\)',
                'short': 'Strong {direction} detected (ADX: {adx}).',
                'long': 'ADX at {adx} indicates a strong {direction}. This suggests the trend is likely to continue.',
                'confidence_base': 0.75,
                'param_extractors': {
                    'direction': lambda m: m.group(1) if m else 'trend',
                    'adx': lambda m: m.group(2) if m else 'high'
                }
            },
            'atr_filter': {
                'pattern': r'High volatility\s*\(ATR:\s*(\d+(?:\.\d+)?)%\)',
                'short': 'High volatility detected (ATR: {atr}%).',
                'long': 'High volatility (ATR: {atr}%) suggests increased risk. Consider reducing position size.',
                'confidence_base': 0.50,
                'param_extractors': {
                    'atr': lambda m: m.group(1) if m else 'high'
                }
            },
            
            # Options signals
            'pcr_bullish': {
                'pattern': r'PCR bullish\s*\((\d+(?:\.\d+)?)\)',
                'short': 'PCR at {pcr} indicates bullish sentiment.',
                'long': 'Put-Call Ratio at {pcr} is low, meaning more call options (bets on price going up) than puts. Traders are bullish.',
                'confidence_base': 0.70,
                'param_extractors': {
                    'pcr': lambda m: m.group(1) if m else 'low'
                }
            },
            'pcr_bearish': {
                'pattern': r'PCR bearish\s*\((\d+(?:\.\d+)?)\)',
                'short': 'PCR at {pcr} indicates bearish sentiment.',
                'long': 'Put-Call Ratio at {pcr} is high, meaning more put options (bets on price going down) than calls. Traders are bearish.',
                'confidence_base': 0.70,
                'param_extractors': {
                    'pcr': lambda m: m.group(1) if m else 'high'
                }
            },
            'call_oi_buildup': {
                'pattern': r'Call OI buildup\s*(?:at\s+(\d+(?:\.\d+)?))?',
                'short': 'Call OI buildup at {strike} indicates bullish positioning.',
                'long': 'Large buildup of call options at {strike} suggests smart money is betting the asset will rise.',
                'confidence_base': 0.75,
                'param_extractors': {
                    'strike': lambda m: m.group(1) if m and m.group(1) else 'key levels'
                }
            },
            'put_oi_buildup': {
                'pattern': r'Put OI buildup\s*(?:at\s+(\d+(?:\.\d+)?))?',
                'short': 'Put OI buildup at {strike} indicates bearish positioning.',
                'long': 'Large buildup of put options at {strike} suggests smart money is betting the asset will fall.',
                'confidence_base': 0.75,
                'param_extractors': {
                    'strike': lambda m: m.group(1) if m and m.group(1) else 'key levels'
                }
            },
            'max_pain_above': {
                'pattern': r'Price above Max Pain\s*\((\d+(?:\.\d+)?)\)',
                'short': 'Price above Max Pain ({max_pain}) - bearish pressure expected.',
                'long': 'Current price is above Max Pain level ({max_pain}). Option writers may push price down to minimize their losses.',
                'confidence_base': 0.60,
                'param_extractors': {
                    'max_pain': lambda m: m.group(1) if m else 'level'
                }
            },
            'max_pain_below': {
                'pattern': r'Price below Max Pain\s*\((\d+(?:\.\d+)?)\)',
                'short': 'Price below Max Pain ({max_pain}) - bullish pressure expected.',
                'long': 'Current price is below Max Pain level ({max_pain}). Option writers may push price up to minimize their losses.',
                'confidence_base': 0.60,
                'param_extractors': {
                    'max_pain': lambda m: m.group(1) if m else 'level'
                }
            }
        }
    
    def explain_signal(self, reason: str, mode: str = 'long', strength: float = 1.0) -> Dict[str, Any]:
        """
        Convert a signal reason into human-friendly explanation with metadata.
        
        Args:
            reason: Signal reason string (e.g., "RSI oversold (RSI: 28.5)")
            mode: 'short' or 'long' explanation mode
            strength: Signal strength (0.0 to 1.0) to adjust confidence
        
        Returns:
            Dictionary with:
            - 'text': Explanation text
            - 'confidence': Confidence score (0.0 to 1.0)
            - 'mode': Explanation mode used
            - 'parameters': Extracted parameters
        """
        if not reason:
            return {
                'text': '',
                'confidence': 0.0,
                'mode': mode,
                'parameters': {}
            }
        
        reason_lower = reason.lower()
        
        # Try to match against templates
        for key, template in self.signal_templates.items():
            match = re.search(template['pattern'], reason_lower, re.IGNORECASE)
            if match:
                # Extract parameters
                params = {}
                for param_name, extractor in template['param_extractors'].items():
                    try:
                        params[param_name] = extractor(match)
                    except Exception:
                        params[param_name] = None
                
                # Get template text based on mode
                template_text = template.get(mode, template.get('long', ''))
                
                # Fill template with parameters
                try:
                    explanation_text = template_text.format(**params)
                except KeyError:
                    # Fallback if parameter missing
                    explanation_text = template_text
                
                # Calculate confidence (base * strength)
                confidence = min(1.0, template['confidence_base'] * strength)
                
                return {
                    'text': explanation_text,
                    'confidence': confidence,
                    'mode': mode,
                    'parameters': params,
                    'signal_type': key
                }
        
        # Fallback: use simplified reason
        simplified = self._simplify_reason(reason)
        return {
            'text': simplified,
            'confidence': 0.50 * strength,  # Lower confidence for fallback
            'mode': mode,
            'parameters': {},
            'signal_type': 'generic'
        }
    
    def _simplify_reason(self, reason: str) -> str:
        """Simplify a reason if no pattern matches"""
        reason_lower = reason.lower()
        
        # Extract numeric values if present
        numbers = re.findall(r'\d+(?:\.\d+)?', reason)
        
        if 'breakout' in reason_lower:
            price = numbers[0] if numbers else 'resistance'
            return f'Price broke above {price}, suggesting upward momentum.'
        elif 'oversold' in reason_lower:
            rsi = numbers[0] if numbers else 'low'
            return f'RSI at {rsi} indicates oversold condition.'
        elif 'overbought' in reason_lower:
            rsi = numbers[0] if numbers else 'high'
            return f'RSI at {rsi} indicates overbought condition.'
        elif 'bullish' in reason_lower:
            return 'Technical indicators suggest the asset may move higher.'
        elif 'bearish' in reason_lower:
            return 'Technical indicators suggest the asset may move lower.'
        elif 'volume' in reason_lower:
            return 'Unusually high trading volume confirms the price movement.'
        elif 'pcr' in reason_lower:
            pcr = numbers[0] if numbers else 'extreme'
            return f'Put-Call Ratio at {pcr} shows clear market sentiment.'
        elif 'oi' in reason_lower:
            return 'Options traders are building positions, indicating strong conviction.'
        
        return reason  # Return as-is if can't simplify
    
    def _deduplicate_explanations(self, explanations: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Remove redundant explanations based on signal type and similarity.
        
        Args:
            explanations: List of explanation dictionaries
        
        Returns:
            Deduplicated list of explanations
        """
        if not explanations:
            return []
        
        seen_types = set()
        deduplicated = []
        
        for exp in explanations:
            signal_type = exp.get('signal_type', 'generic')
            
            # Skip if we've seen this signal type (keep first occurrence)
            if signal_type != 'generic' and signal_type in seen_types:
                continue
            
            # Check for similar text (simple similarity check)
            text = exp.get('text', '').lower()
            is_duplicate = False
            for existing in deduplicated:
                existing_text = existing.get('text', '').lower()
                # If texts are very similar (80% overlap), skip
                if self._text_similarity(text, existing_text) > 0.8:
                    is_duplicate = True
                    break
            
            if not is_duplicate:
                seen_types.add(signal_type)
                deduplicated.append(exp)
        
        return deduplicated
    
    def _text_similarity(self, text1: str, text2: str) -> float:
        """Calculate simple text similarity (word overlap)"""
        words1 = set(text1.split())
        words2 = set(text2.split())
        
        if not words1 or not words2:
            return 0.0
        
        intersection = words1.intersection(words2)
        union = words1.union(words2)
        
        return len(intersection) / len(union) if union else 0.0
    
    def generate_trade_explanation(self, idea: Dict, mode: str = 'long') -> Dict[str, Any]:
        """
        Generate a complete human-friendly explanation for a trade idea.
        
        Args:
            idea: Trade idea dictionary with scores, reasons, etc.
            mode: 'short' or 'long' explanation mode
        
        Returns:
            Dictionary with:
            - 'text': Full explanation text
            - 'short_text': Short version
            - 'confidence': Overall confidence score
            - 'signal_explanations': List of individual signal explanations
            - 'mode': Explanation mode used
        """
        action = idea.get('action', 'NEUTRAL')
        symbol = idea.get('symbol', '')
        composite_score = idea.get('composite_score', 0)
        tech_reasons = idea.get('tech_reasons', [])
        options_reasons = idea.get('options_reasons', [])
        
        # Get signal strengths if available
        tech_signals = idea.get('data_sources', {}).get('technical', {})
        options_signals = idea.get('data_sources', {}).get('options', {})
        
        explanation_parts = []
        signal_explanations = []
        total_confidence = 0.0
        confidence_count = 0
        
        # Main explanation header - handle indices properly
        symbol_display = symbol.split('.')[0] if '.' in symbol else symbol
        if symbol_display.startswith('^'):
            # Map index symbols to display names
            index_map = {
                '^NSEBANK': 'BANKNIFTY',
                '^NSEI': 'NIFTY',
                '^NSE500': 'NIFTY 500',
                '^CNXIT': 'NIFTY IT',
                '^CNXPHARMA': 'NIFTY PHARMA',
                '^CNXFMCG': 'NIFTY FMCG',
                '^CNXAUTO': 'NIFTY AUTO',
                '^CNXMETAL': 'NIFTY METAL',
                '^CNXENERGY': 'NIFTY ENERGY',
                '^CNXREALTY': 'NIFTY REALTY',
                '^BSESN': 'SENSEX'
            }
            symbol_display = index_map.get(symbol_display, symbol_display.replace('^', ''))
        
        if action == "LONG":
            header = f"💡 Why BUY {symbol_display}?"
        elif action == "SHORT":
            header = f"💡 Why SELL {symbol_display}?"
        else:
            header = f"💡 Analysis for {symbol_display}:"
        
        explanation_parts.append(header)
        explanation_parts.append("")
        
        # Technical reasons
        if tech_reasons:
            explanation_parts.append("📊 Technical Analysis:")
            tech_exps = []
            for i, reason in enumerate(tech_reasons[:5]):  # Top 5 reasons
                # Get signal strength if available
                strength = 1.0
                if isinstance(tech_signals, dict):
                    # Try to find matching signal
                    for sig_name, sig_data in tech_signals.items():
                        if isinstance(sig_data, tuple) and len(sig_data) >= 2:
                            if sig_name.lower() in reason.lower():
                                strength = sig_data[1]  # Use signal strength
                                break
                
                exp_short = self.explain_signal(reason, mode='short', strength=strength)
                exp_long = self.explain_signal(reason, mode='long', strength=strength)
                
                tech_exps.append({
                    'short': exp_short,
                    'long': exp_long
                })
                
                # Use appropriate mode
                exp = exp_long if mode == 'long' else exp_short
                explanation_parts.append(f"  • {exp['text']}")
                
                total_confidence += exp['confidence']
                confidence_count += 1
            
            signal_explanations.extend(tech_exps)
            explanation_parts.append("")
        
        # Options reasons
        if options_reasons:
            explanation_parts.append("📈 Options Market Sentiment:")
            opt_exps = []
            for i, reason in enumerate(options_reasons[:5]):  # Top 5 reasons
                # Get signal strength if available
                strength = 1.0
                if isinstance(options_signals, dict):
                    for sig_name, sig_data in options_signals.items():
                        if isinstance(sig_data, tuple) and len(sig_data) >= 2:
                            if sig_name.lower() in reason.lower():
                                strength = sig_data[1]
                                break
                
                exp_short = self.explain_signal(reason, mode='short', strength=strength)
                exp_long = self.explain_signal(reason, mode='long', strength=strength)
                
                opt_exps.append({
                    'short': exp_short,
                    'long': exp_long
                })
                
                exp = exp_long if mode == 'long' else exp_short
                explanation_parts.append(f"  • {exp['text']}")
                
                total_confidence += exp['confidence']
                confidence_count += 1
            
            signal_explanations.extend(opt_exps)
            explanation_parts.append("")
        
        # Overall assessment with confidence
        score_abs = abs(composite_score)
        avg_confidence = total_confidence / confidence_count if confidence_count > 0 else 0.5
        
        # Combine score-based and signal-based confidence
        score_confidence = min(1.0, score_abs / 100.0)
        overall_confidence = (avg_confidence * 0.6 + score_confidence * 0.4)
        
        if score_abs >= 70:
            strength = "Very Strong"
            confidence_text = "High confidence - multiple strong signals align"
        elif score_abs >= 50:
            strength = "Strong"
            confidence_text = "Good confidence - several signals support this trade"
        elif score_abs >= 30:
            strength = "Moderate"
            confidence_text = "Moderate confidence - some signals support this trade"
        else:
            strength = "Weak"
            confidence_text = "Low confidence - signals are mixed"
        
        explanation_parts.append(f"🎯 Overall Assessment:")
        explanation_parts.append(f"  Signal Strength: {strength} (Score: {composite_score:.1f})")
        explanation_parts.append(f"  Confidence: {overall_confidence:.0%} - {confidence_text}")
        
        # Generate short version
        short_parts = [header]
        if tech_reasons:
            short_parts.append("Technical: " + ", ".join([
                self.explain_signal(r, mode='short')['text'] 
                for r in tech_reasons[:2]
            ]))
        if options_reasons:
            short_parts.append("Options: " + ", ".join([
                self.explain_signal(r, mode='short')['text'] 
                for r in options_reasons[:2]
            ]))
        short_parts.append(f"Confidence: {overall_confidence:.0%}")
        
        return {
            'text': "\n".join(explanation_parts),
            'short_text': " | ".join(short_parts),
            'confidence': overall_confidence,
            'signal_explanations': signal_explanations,
            'mode': mode,
            'strength': strength,
            'score': composite_score
        }
    
    def explain_action(self, action: str, composite_score: float, mode: str = 'long') -> Dict[str, Any]:
        """
        Explain why this action was recommended.
        
        Args:
            action: 'LONG', 'SHORT', or 'NEUTRAL'
            composite_score: Composite score (-100 to +100)
            mode: 'short' or 'long' explanation mode
        
        Returns:
            Dictionary with 'text', 'confidence', and 'mode'
        """
        score_abs = abs(composite_score)
        confidence = min(1.0, score_abs / 100.0)
        
        if action == "LONG":
            if score_abs >= 70:
                text_short = "Strong bullish signals - BUY"
                text_long = "Strong bullish signals suggest buying. Multiple indicators point to upward price movement."
            elif score_abs >= 50:
                text_short = "Bullish signals - BUY"
                text_long = "Bullish signals suggest buying. Technical and options data indicate potential upside."
            else:
                text_short = "Mild bullish - cautious BUY"
                text_long = "Mild bullish signals suggest a potential buy, but be cautious as signals are moderate."
        
        elif action == "SHORT":
            if score_abs >= 70:
                text_short = "Strong bearish signals - SELL"
                text_long = "Strong bearish signals suggest selling. Multiple indicators point to downward price movement."
            elif score_abs >= 50:
                text_short = "Bearish signals - SELL"
                text_long = "Bearish signals suggest selling. Technical and options data indicate potential downside."
            else:
                text_short = "Mild bearish - cautious SELL"
                text_long = "Mild bearish signals suggest a potential short, but be cautious as signals are moderate."
        
        else:
            text_short = "Mixed signals - WAIT"
            text_long = "Mixed signals - no clear direction. Wait for stronger signals before taking action."
            confidence = 0.3
        
        return {
            'text': text_long if mode == 'long' else text_short,
            'confidence': confidence,
            'mode': mode
        }



"""Composite scoring engine"""
# SignalExplainer defined above


class ScoringEngine:
    """Compute composite scores from signals"""
    
    def __init__(self, config: Dict, data_loader=None):
        self.config = config
        self.tech_weights = config['signals']['technical_weights']
        self.options_weights = config['signals']['options_weights']
        
        # Get composite weights - check if they already include enhanced factors
        composite_weights = config['signals'].get('composite_weights', {
            'technical': 0.5,
            'options': 0.4,
            'sentiment': 0.1
        })
        
        # Check if enhanced factors are already in composite_weights
        has_fundamental_in_composite = 'fundamental' in composite_weights
        has_sector_in_composite = 'sector' in composite_weights
        has_rs_in_composite = 'rs' in composite_weights
        
        # If enhanced factors are in composite_weights, use those weights
        # Otherwise, use separate weights and adjust base weights
        if has_fundamental_in_composite or has_sector_in_composite or has_rs_in_composite:
            # Enhanced factors already included in composite_weights
            self.composite_weights = composite_weights
            self.fundamental_weight = composite_weights.get('fundamental', 0.0)
            self.sector_weight = composite_weights.get('sector', 0.0)
            self.rs_weight = composite_weights.get('rs', 0.0)
            self._use_separate_weights = False
        else:
            # Enhanced factors are separate - need to adjust base weights
            self.fundamental_weight = config['signals'].get('fundamental_weight', 0.15)
            self.sector_weight = config['signals'].get('sector_weight', 0.10)
            self.rs_weight = config['signals'].get('rs_weight', 0.10)
            self._use_separate_weights = True
            
            # Normalize base composite weights to account for additional factors
            total_additional = self.fundamental_weight + self.sector_weight + self.rs_weight
            if total_additional > 0:
                # Scale down base weights proportionally
                scale_factor = 1.0 - total_additional
                self.composite_weights = {
                    'technical': composite_weights.get('technical', 0.5) * scale_factor,
                    'options': composite_weights.get('options', 0.4) * scale_factor,
                    'sentiment': composite_weights.get('sentiment', 0.1) * scale_factor
                }
            else:
                self.composite_weights = composite_weights
        self.data_loader = data_loader
        self.explainer = SignalExplainer()
        
        # Initialize new analysis modules (lazy loading)
        self._fundamental_analyzer = None
        self._sector_analyzer = None
        self._rs_analyzer = None
        self._regime_detector = None
        self._multitimeframe = None
        self._options_flow = None
        
        # Cache for enhanced analysis (TTL: 5 minutes)
        self._enhanced_analysis_cache = {}
        self._enhanced_analysis_cache_ttl = 300  # 5 minutes
        import threading
        self._cache_lock = threading.Lock()
    
    def _get_fundamental_analyzer(self):
        """Lazy load fundamental analyzer"""
        if self._fundamental_analyzer is None:
            from quantdesk.fundamental import FundamentalAnalysis
            self._fundamental_analyzer = FundamentalAnalysis(self.config)
        return self._fundamental_analyzer
    
    def _get_sector_analyzer(self):
        """Lazy load sector analyzer"""
        if self._sector_analyzer is None:
            from quantdesk.sector_analysis import SectorAnalysis
            self._sector_analyzer = SectorAnalysis(self.config, self.data_loader)
        return self._sector_analyzer
    
    def _get_rs_analyzer(self):
        """Lazy load relative strength analyzer"""
        if self._rs_analyzer is None:
            from quantdesk.relative_strength import RelativeStrength
            self._rs_analyzer = RelativeStrength(self.config, self.data_loader)
        return self._rs_analyzer
    
    def _get_regime_detector(self):
        """Lazy load market regime detector"""
        if self._regime_detector is None:
            from quantdesk.regime_detection import MarketRegimeDetection
            self._regime_detector = MarketRegimeDetection(self.config, self.data_loader)
        return self._regime_detector
    
    def _get_multitimeframe(self):
        """Lazy load multi-timeframe analyzer"""
        if self._multitimeframe is None:
            from quantdesk.multitimeframe import MultiTimeframeAnalysis
            self._multitimeframe = MultiTimeframeAnalysis(self.config, self.data_loader)
        return self._multitimeframe
    
    def _get_options_flow(self):
        """Lazy load options flow analyzer"""
        if self._options_flow is None:
            from quantdesk.options_flow import OptionsFlowAnalysis
            self._options_flow = OptionsFlowAnalysis(self.config)
        return self._options_flow
    
    def get_enhanced_analysis(self, symbol: str) -> Dict[str, Any]:
        """
        Get enhanced analysis data (fundamental, sector, RS) for a symbol
        Results are cached for 5 minutes to improve performance.
        
        Returns:
            Dictionary with fundamental_data, sector_data, rs_data, and scores
        """
        import time
        
        # Check cache first
        with self._cache_lock:
            if symbol in self._enhanced_analysis_cache:
                cached_data, cache_time = self._enhanced_analysis_cache[symbol]
                if time.time() - cache_time < self._enhanced_analysis_cache_ttl:
                    return cached_data.copy()  # Return copy to prevent mutation
        
        result = {
            'fundamental_data': None,
            'sector_data': None,
            'rs_data': None,
            'fundamental_score': None,
            'sector_score': None,
            'rs_score': None
        }
        
        if not self.data_loader:
            return result
        
        try:
            # Fundamental analysis
            try:
                fundamental = self._get_fundamental_analyzer()
                fund_analysis = fundamental.analyze(symbol, self.data_loader)
                if fund_analysis:
                    result['fundamental_data'] = fund_analysis
                    result['fundamental_score'] = fund_analysis.get('fundamental_score', 50)
            except Exception as e:
                logger.debug(f"Error in fundamental analysis for {symbol}: {e}")
            
            # Sector analysis
            try:
                sector = self._get_sector_analyzer()
                sector_analysis = sector.analyze(symbol)
                if sector_analysis:
                    result['sector_data'] = sector_analysis
                    result['sector_score'] = sector_analysis.get('sector_momentum_score', 50)
            except Exception as e:
                logger.debug(f"Error in sector analysis for {symbol}: {e}")
            
            # Relative strength
            try:
                rs = self._get_rs_analyzer()
                rs_analysis = rs.analyze(symbol)
                if rs_analysis:
                    result['rs_data'] = rs_analysis
                    result['rs_score'] = rs_analysis.get('rs_rating', 50)
            except Exception as e:
                logger.debug(f"Error in RS analysis for {symbol}: {e}")
            
            # Market regime (for context, not scoring)
            try:
                regime = self._get_regime_detector()
                regime_data = regime.detect_regime(symbol)
                if regime_data:
                    result['regime_data'] = regime_data
            except Exception as e:
                logger.debug(f"Error in regime detection for {symbol}: {e}")
            
            # Multi-timeframe analysis (for context, not scoring)
            try:
                mtf = self._get_multitimeframe()
                mtf_analysis = mtf.analyze_all_timeframes(symbol)
                if mtf_analysis:
                    result['multitimeframe_data'] = mtf_analysis
                    mtf_signals = mtf.get_timeframe_signals(symbol)
                    if mtf_signals:
                        result['multitimeframe_signals'] = mtf_signals
            except Exception as e:
                logger.debug(f"Error in multi-timeframe analysis for {symbol}: {e}")
        
        except Exception as e:
            logger.warning(f"Error getting enhanced analysis for {symbol}: {e}")
        
        # Cache the result
        with self._cache_lock:
            self._enhanced_analysis_cache[symbol] = (result.copy(), time.time())
            # Clean old cache entries (keep last 100 symbols)
            if len(self._enhanced_analysis_cache) > 100:
                # Remove oldest entries
                sorted_cache = sorted(self._enhanced_analysis_cache.items(), 
                                    key=lambda x: x[1][1])
                for key, _ in sorted_cache[:-100]:
                    del self._enhanced_analysis_cache[key]
        
        return result
    
    def compute_technical_score(self, tech_signals: Dict) -> Tuple[float, List[str]]:
        """Compute weighted technical score (can be positive or negative) with signal consistency validation"""
        if not tech_signals:
            logger.warning("No technical signals provided for score computation")
            return 0.0, []
        
        score = 0.0
        reasons = []
        volatility_multiplier = 1.0  # ATR filter multiplier
        
        # SIGNAL CONSISTENCY VALIDATION
        consistency_issues = self._validate_signal_consistency(tech_signals)
        consistency_multiplier = 1.0
        if consistency_issues:
            # Reduce score if signals are conflicting
            consistency_multiplier = 0.7  # Reduce by 30% if conflicts detected
            reasons.append(f"Signal conflicts detected: {', '.join(consistency_issues)}")
        
        # First pass: Get ATR filter multiplier (affects all signals)
        atr_filter_sig = tech_signals.get('atr_filter', (False, 0, ''))
        if isinstance(atr_filter_sig, tuple) and len(atr_filter_sig) >= 3:
            atr_triggered, atr_strength, atr_reason = atr_filter_sig
            if atr_triggered:
                # High volatility reduces signal strength, low volatility slightly reduces
                if 'high volatility' in atr_reason.lower():
                    volatility_multiplier = 0.7  # Reduce by 30%
                elif 'low volatility' in atr_reason.lower():
                    volatility_multiplier = 0.9  # Reduce by 10%
                # Normal volatility keeps multiplier at 1.0
        
        # Second pass: Calculate weighted score with volatility filter
        for signal_name, (triggered, strength, reason) in tech_signals.items():
            if triggered and signal_name in self.tech_weights:
                # Skip ATR filter in score calculation (already applied as multiplier)
                if signal_name == 'atr_filter':
                    continue
                
                weight = self.tech_weights[signal_name]
                
                # Determine if signal is bullish or bearish
                is_bullish = self._is_bullish_signal(signal_name, reason)
                direction = 1.0 if is_bullish else -1.0
                
                # Apply volatility filter and consistency multiplier to signal strength
                adjusted_strength = strength * volatility_multiplier * consistency_multiplier
                
                contribution = weight * adjusted_strength * 100 * direction
                score += contribution
                if reason:
                    reasons.append(reason)
        
        # Apply regime-based adjustment
        regime_sig = tech_signals.get('regime', (False, 0, ''))
        if isinstance(regime_sig, tuple) and len(regime_sig) >= 3:
            regime_triggered, regime_strength, regime_reason = regime_sig
            if regime_triggered:
                # Trending regimes boost signals, ranging regimes reduce them
                if 'trending' in regime_reason.lower() and 'uptrend' in regime_reason.lower():
                    score *= 1.2  # Boost bullish signals in uptrend
                elif 'trending' in regime_reason.lower() and 'downtrend' in regime_reason.lower():
                    score *= 1.2  # Boost bearish signals in downtrend (negative score)
                elif 'ranging' in regime_reason.lower():
                    score *= 0.7  # Reduce signals in ranging market
        
        # Normalize to -100 to +100 range
        return max(-100.0, min(100.0, score)), reasons
    
    def _validate_signal_consistency(self, tech_signals: Dict) -> List[str]:
        """Validate signal consistency and return list of conflicts"""
        conflicts = []
        
        # Extract signal directions
        bullish_signals = []
        bearish_signals = []
        
        for signal_name, (triggered, strength, reason) in tech_signals.items():
            if not triggered or signal_name == 'atr_filter' or signal_name == 'regime':
                continue
            
            is_bullish = self._is_bullish_signal(signal_name, reason)
            if is_bullish:
                bullish_signals.append(signal_name)
            else:
                bearish_signals.append(signal_name)
        
        # Check for conflicts
        if len(bullish_signals) > 0 and len(bearish_signals) > 0:
            # Check specific conflicting pairs
            if 'rsi' in bullish_signals and 'rsi' in bearish_signals:
                conflicts.append("RSI signals conflict")
            
            # RSI oversold (bullish) vs MACD bearish
            if any('oversold' in str(tech_signals.get(s, ('', 0, ''))[2]).lower() for s in bullish_signals):
                if any('bearish' in str(tech_signals.get(s, ('', 0, ''))[2]).lower() for s in bearish_signals):
                    conflicts.append("Oversold vs bearish momentum")
            
            # RSI overbought (bearish) vs MACD bullish
            if any('overbought' in str(tech_signals.get(s, ('', 0, ''))[2]).lower() for s in bearish_signals):
                if any('bullish' in str(tech_signals.get(s, ('', 0, ''))[2]).lower() for s in bullish_signals):
                    conflicts.append("Overbought vs bullish momentum")
        
        return conflicts
    
    def _is_bullish_signal(self, signal_name: str, reason: str) -> bool:
        """Determine if a signal is bullish or bearish"""
        reason_lower = reason.lower() if reason else ""
        
        # Bullish keywords
        bullish_keywords = ['bullish', 'oversold', 'breakout above', 'above', 'rising', 
                           'bounce', 'crossover', 'surge', 'positive']
        
        # Bearish keywords
        bearish_keywords = ['bearish', 'overbought', 'breakdown', 'below', 'falling',
                           'squeeze', 'negative']
        
        # Check reason first
        if any(keyword in reason_lower for keyword in bullish_keywords):
            return True
        if any(keyword in reason_lower for keyword in bearish_keywords):
            return False
        
        # Default based on signal type
        bullish_signals = ['breakout', 'volume', 'momentum']
        bearish_signals = []
        
        # ADX trend strength
        if signal_name == 'adx_trend':
            if 'uptrend' in reason_lower or '+di' in reason_lower:
                return True
            elif 'downtrend' in reason_lower or '-di' in reason_lower:
                return False
        
        # ATR filter (neutral - affects signal strength, not direction)
        if signal_name == 'atr_filter':
            return True  # Neutral - used as multiplier
        
        # Relative momentum
        if signal_name == 'momentum':
            if 'positive' in reason_lower:
                return True
            elif 'negative' in reason_lower:
                return False
        
        # Regime detection
        if signal_name == 'regime':
            if 'uptrend' in reason_lower:
                return True
            elif 'downtrend' in reason_lower:
                return False
            # Ranging/transition regimes are neutral
        
        if signal_name in bullish_signals:
            return True
        elif signal_name in bearish_signals:
            return False
        
        # Default: neutral/positive
        return True
    
    def compute_options_score(self, options_signals: Dict) -> Tuple[float, List[str]]:
        """Compute weighted options score (can be positive or negative)
        
        Args:
            options_signals: Dictionary of signals in format:
                {signal_name: (triggered: bool, strength: float, reason: str)}
                OR {signal_name: bool} for simple boolean signals
        
        Returns:
            Tuple of (score: float, reasons: List[str])
        """
        if not options_signals:
            logger.debug("No options signals provided for score computation")
            return 0.0, []
        
        score = 0.0
        reasons = []
        
        for signal_name, signal_value in options_signals.items():
            # Handle both tuple format and simple boolean format
            if isinstance(signal_value, tuple) and len(signal_value) >= 3:
                triggered, strength, reason = signal_value[0], signal_value[1], signal_value[2]
            elif isinstance(signal_value, bool):
                # Simple boolean signal - default strength and reason
                triggered = signal_value
                strength = 1.0
                reason = f"{signal_name} signal {'triggered' if triggered else 'not triggered'}"
            elif isinstance(signal_value, dict):
                # Dictionary format
                triggered = signal_value.get('triggered', signal_value.get('signal', False))
                strength = signal_value.get('strength', 1.0)
                reason = signal_value.get('reason', f"{signal_name} signal")
            else:
                # Skip invalid formats
                continue
            
            if triggered and signal_name in self.options_weights:
                weight = self.options_weights[signal_name]
                
                # Determine if signal is bullish or bearish
                is_bullish = self._is_bullish_options_signal(signal_name, reason)
                direction = 1.0 if is_bullish else -1.0
                
                contribution = weight * strength * 100 * direction
                score += contribution
                if reason:
                    reasons.append(reason)
        
        # Normalize to -100 to +100 range
        return max(-100.0, min(100.0, score)), reasons
    
    def _is_bullish_options_signal(self, signal_name: str, reason: str) -> bool:
        """Determine if an options signal is bullish or bearish"""
        reason_lower = reason.lower() if reason else ""
        
        # PCR: < 0.8 is bullish, > 1.2 is bearish
        if signal_name == 'pcr':
            if 'bearish' in reason_lower or '> 1.2' in reason_lower:
                return False
            elif 'bullish' in reason_lower or '< 0.8' in reason_lower:
                return True
        
        # OI buildup: Call OI = bullish, Put OI = bearish
        if signal_name == 'oi_buildup':
            if 'call' in reason_lower:
                return True
            elif 'put' in reason_lower:
                return False
        
        # Max Pain: Price above = bearish pressure, below = bullish
        if signal_name == 'max_pain':
            if 'above' in reason_lower:
                return False
            elif 'below' in reason_lower:
                return True
        
        return True  # Default neutral/positive
    
    def compute_composite_score(
        self,
        tech_score: float,
        options_score: float,
        sentiment_score: float = 0.0,
        fundamental_score: Optional[float] = None,
        sector_score: Optional[float] = None,
        rs_score: Optional[float] = None,
        tech_score_for_gating: Optional[float] = None,
    ) -> float:
        """
        Compute final composite score (can be -100 to +100)
        
        Args:
            tech_score: Technical analysis score (-100 to +100)
            options_score: Options analysis score (-100 to +100)
            sentiment_score: Sentiment score (-100 to +100)
            fundamental_score: Optional fundamental analysis score (0-100)
            sector_score: Optional sector analysis score (0-100)
            rs_score: Optional relative strength score (0-100)
        """
        composite = 0.0
        
        # Base composite from original weights
        composite += self.composite_weights.get('technical', 0.0) * tech_score

        # Pro-trader guard: if technical edge is weak, damp options impact so options
        # cannot dominate direction on their own.
        effective_options_weight = self.composite_weights.get('options', 0.0)
        try:
            gates = self.config.get('signals', {}).get('trade_gates', {}) or {}
            weak_thr = float(gates.get('tech_weak_threshold', 0) or 0)
            opt_mult = float(gates.get('options_weight_multiplier_when_tech_weak', 1.0) or 1.0)
            tech_ref = tech_score_for_gating if tech_score_for_gating is not None else tech_score
            if weak_thr > 0 and abs(float(tech_ref)) < weak_thr:
                effective_options_weight *= max(0.0, min(1.0, opt_mult))
        except Exception:
            pass

        composite += effective_options_weight * options_score
        composite += self.composite_weights.get('sentiment', 0.0) * sentiment_score
        
        # Add enhanced factors if available
        if self._use_separate_weights:
            # Enhanced factors are separate from composite_weights
            if fundamental_score is not None:
                # Convert 0-100 to -100 to +100 scale (50 = neutral)
                fundamental_normalized = (fundamental_score - 50) * 2
                composite += self.fundamental_weight * fundamental_normalized
            
            if sector_score is not None:
                sector_normalized = (sector_score - 50) * 2
                composite += self.sector_weight * sector_normalized
            
            if rs_score is not None:
                rs_normalized = (rs_score - 50) * 2
                composite += self.rs_weight * rs_normalized
        else:
            # Enhanced factors are already in composite_weights
            if fundamental_score is not None:
                fundamental_normalized = (fundamental_score - 50) * 2
                composite += self.composite_weights.get('fundamental', 0.0) * fundamental_normalized
            
            if sector_score is not None:
                sector_normalized = (sector_score - 50) * 2
                composite += self.composite_weights.get('sector', 0.0) * sector_normalized
            
            if rs_score is not None:
                rs_normalized = (rs_score - 50) * 2
                composite += self.composite_weights.get('rs', 0.0) * rs_normalized
        
        # Normalize to -100 to +100 range
        return max(-100.0, min(100.0, composite))
    
    def get_trade_idea(self, symbol: str, tech_score: float, options_score: float,
                      composite_score: float, tech_reasons: List[str], 
                      options_reasons: List[str], current_price: float,
                      df: Optional[pd.DataFrame] = None,
                      fundamental_data: Optional[Dict] = None,
                      sector_data: Optional[Dict] = None,
                      rs_data: Optional[Dict] = None,
                      option_data: Optional[Dict] = None,
                      regime_data: Optional[Dict] = None,
                      multitimeframe_data: Optional[Dict] = None) -> Dict:
        """Generate trade idea dictionary"""
        # Determine action based on directional score (then apply pro-trader gates)
        action_threshold = float(self.config.get('signals', {}).get('action_threshold', 20) or 0)
        gates = (self.config.get('signals', {}).get('trade_gates', {}) or {})
        min_abs_comp = float(gates.get('min_abs_composite_for_action', action_threshold) or 0)
        min_abs_tech = float(gates.get('min_abs_tech_score_for_action', 0) or 0)
        allow_equity_short = bool(gates.get('allow_equity_short', False))
        gate_notes: List[str] = []
        
        if pd.isna(composite_score) or not isinstance(composite_score, (int, float)):
            logger.warning(f"Invalid composite_score for {symbol}: {composite_score}, defaulting to NEUTRAL")
            composite_score = 0.0
        
        if composite_score >= action_threshold:
            action = "LONG"
        elif composite_score <= -action_threshold:
            action = "SHORT"
        else:
            action = "NEUTRAL"

        # Gate 1: require meaningful edge (composite magnitude)
        if action in ("LONG", "SHORT") and abs(float(composite_score)) < min_abs_comp:
            gate_notes.append(f"Action gated: |composite| < {min_abs_comp:.1f}")
            action = "NEUTRAL"

        # Gate 2: require technical confirmation in the same direction
        if action == "LONG" and min_abs_tech > 0 and float(tech_score) < min_abs_tech:
            gate_notes.append(f"Action gated: technical confirmation weak (< {min_abs_tech:.1f})")
            action = "NEUTRAL"
        if action == "SHORT" and min_abs_tech > 0 and float(tech_score) > -min_abs_tech:
            gate_notes.append(f"Action gated: technical confirmation weak (> -{min_abs_tech:.1f})")
            action = "NEUTRAL"

        # Gate 3: cash-equity shorting constraint (India practical default)
        if action == "SHORT" and (symbol.endswith(".NS") or symbol.endswith(".BO")) and not symbol.startswith("^"):
            if not allow_equity_short:
                gate_notes.append("Action gated: equity SHORT disabled (use bearish options / hedge instead)")
                action = "NEUTRAL"
        
        # Calculate stop and target using ATR if available, else use percentage-based
        atr_value = None
        atr_pct = None
        if df is not None and not df.empty and len(df) >= 14:
            try:
                import pandas_ta as ta
                # Calculate ATR (14-period)
                atr_data = ta.atr(df['High'], df['Low'], df['Close'], length=14)
                if not atr_data.empty and not pd.isna(atr_data.iloc[-1]):
                    atr = float(atr_data.iloc[-1])
                    atr_value = atr
                    atr_pct = (atr / current_price * 100.0) if current_price else None
                    
                    # Use 1.5-2x ATR for stops, 2-3x ATR for targets
                    if action == "LONG":
                        stop = current_price - (1.5 * atr)
                        target = current_price + (2.5 * atr)
                    elif action == "SHORT":
                        stop = current_price + (1.5 * atr)
                        target = current_price - (2.5 * atr)
                    else:
                        stop = target = current_price
                else:
                    # Fallback to percentage-based
                    if action == "LONG":
                        stop = current_price * 0.98
                        target = current_price * 1.03
                    elif action == "SHORT":
                        stop = current_price * 1.02
                        target = current_price * 0.97
                    else:
                        stop = target = current_price
            except Exception:
                # Fallback to percentage-based on any error
                if action == "LONG":
                    stop = current_price * 0.98
                    target = current_price * 1.03
                elif action == "SHORT":
                    stop = current_price * 1.02
                    target = current_price * 0.97
                else:
                    stop = target = current_price
        else:
            # Fallback to percentage-based if no DataFrame
            if action == "LONG":
                stop = current_price * 0.98
                target = current_price * 1.03
            elif action == "SHORT":
                stop = current_price * 1.02
                target = current_price * 0.97
            else:
                stop = target = current_price
        
        # Get data date (last trading day) from DataFrame if available
        data_date = None
        if df is not None and not df.empty:
            try:
                # Get the last date from the DataFrame index
                last_date = df.index[-1]
                if hasattr(last_date, 'strftime'):
                    data_date = last_date.strftime('%Y-%m-%d')
                else:
                    data_date = str(last_date)
            except Exception:
                pass
        
        # Generate human-friendly explanation
        from datetime import datetime
        trade_idea_dict = {
            'symbol': symbol,
            'action': action,
            'raw_action': "LONG" if composite_score >= action_threshold else "SHORT" if composite_score <= -action_threshold else "NEUTRAL",
            'current_price': current_price,
            'tech_score': round(tech_score, 1),
            'options_score': round(options_score, 1),
            'composite_score': round(composite_score, 1),
            'composite_score_abs': round(abs(composite_score), 1),  # Absolute for display
            'stop_loss': round(stop, 2),
            'target': round(target, 2),
            'tech_reasons': tech_reasons,
            'options_reasons': options_reasons,
            'confidence': min(abs(composite_score), 100),  # Use absolute value for confidence
            'timestamp': datetime.now().isoformat(),  # When analysis was performed
            'data_date': data_date  # Last trading day data used
        }
        if gate_notes:
            trade_idea_dict['gate_notes'] = gate_notes

        # Strategy bible insights (actionable, high-signal summary)
        has_ohlcv = bool(df is not None and not df.empty and len(df) >= 50)
        has_options = bool(option_data and isinstance(option_data, dict) and option_data.get('records'))
        price_ok = bool(current_price and current_price > 0)
        data_quality = {
            'has_ohlcv': has_ohlcv,
            'has_options': has_options,
            'price_ok': price_ok,
            'data_date': data_date
        }
        insights: List[str] = []
        risk_flags: List[str] = []

        if action == "NEUTRAL":
            insights.append("No actionable edge: wait for stronger alignment or catalyst.")
        if gate_notes:
            insights.extend([f"Gate: {n}" for n in gate_notes])
        if not has_ohlcv:
            risk_flags.append("Limited price history; technical signals may be weak.")
        if not has_options:
            risk_flags.append("Options chain missing; options signals unreliable.")
        if not price_ok:
            risk_flags.append("Current price unavailable; sizing/levels may be unreliable.")

        if regime_data:
            regime = regime_data.get('regime', 'Unknown')
            trend = regime_data.get('trend', '')
            vol = regime_data.get('volatility_regime', '')
            reg_line = f"Regime: {regime}"
            if trend:
                reg_line += f" | Trend: {trend}"
            if vol:
                reg_line += f" | Volatility: {vol}"
            insights.append(reg_line)

        if multitimeframe_data and isinstance(multitimeframe_data, dict):
            alignment = multitimeframe_data.get('alignment', {})
            if alignment:
                align_text = alignment.get('alignment', 'Mixed')
                strength = alignment.get('strength', 'Weak')
                insights.append(f"Timeframe alignment: {align_text} ({strength})")

        # Strategy bias guidance
        if action == "LONG":
            if options_score > 10:
                insights.append("Bullish with options confirmation: consider bull call spread or call debit.")
            else:
                insights.append("Bullish bias: consider cash equity or covered call.")
        elif action == "SHORT":
            if not allow_equity_short and (symbol.endswith(".NS") or symbol.endswith(".BO")) and not symbol.startswith("^"):
                insights.append("Bearish bias: equity short disabled; prefer puts or bear spreads.")
            else:
                insights.append("Bearish bias: consider short or put spread based on liquidity.")

        trade_idea_dict['data_quality'] = data_quality
        if insights:
            trade_idea_dict['insight_summary'] = insights
        if risk_flags:
            trade_idea_dict['risk_flags'] = risk_flags

        # Probability of success & expected value (heuristic)
        risk = abs(current_price - stop) if current_price and stop is not None else 0.0
        reward = abs(target - current_price) if current_price and target is not None else 0.0
        base_prob = 0.5 + (float(composite_score) / 200.0)
        # Adjustments for confirmation
        if abs(float(tech_score)) >= min_abs_tech and min_abs_tech > 0:
            base_prob += 0.05
        if abs(float(options_score)) >= 10:
            base_prob += 0.05
        if atr_pct is not None:
            if atr_pct >= 6:
                base_prob -= 0.08
            elif atr_pct >= 4:
                base_prob -= 0.05
            elif atr_pct <= 2:
                base_prob += 0.03
        if multitimeframe_data and isinstance(multitimeframe_data, dict):
            alignment = multitimeframe_data.get('alignment', {})
            strength = str(alignment.get('strength', '')).lower()
            if "strong" in strength:
                base_prob += 0.05
        if risk_flags:
            base_prob -= 0.05
        prob = max(0.2, min(0.85, base_prob))
        rr = (reward / risk) if risk > 0 else None
        expected_value = (prob * reward - (1.0 - prob) * risk) if risk > 0 else None
        expected_value_rr = (rr * prob - (1.0 - prob)) if rr is not None else None
        trade_idea_dict['success_probability'] = round(prob, 3)
        trade_idea_dict['expected_value'] = round(expected_value, 3) if expected_value is not None else None
        trade_idea_dict['expected_value_rr'] = round(expected_value_rr, 3) if expected_value_rr is not None else None
        trade_idea_dict['risk_reward'] = round(rr, 2) if rr is not None else None
        trade_idea_dict['atr_value'] = round(atr_value, 3) if atr_value is not None else None
        trade_idea_dict['atr_pct'] = round(atr_pct, 2) if atr_pct is not None else None

        # Entry checklist (actionable gating)
        entry_checklist: List[Dict[str, Any]] = []
        entry_checklist.append({
            'item': 'Price available',
            'ok': price_ok,
            'note': 'Current price needed for levels and sizing.'
        })
        entry_checklist.append({
            'item': 'Technical confirmation',
            'ok': abs(float(tech_score)) >= min_abs_tech if min_abs_tech > 0 else True,
            'note': f"Requires |tech score| ≥ {min_abs_tech:.1f}." if min_abs_tech > 0 else "No minimum configured."
        })
        entry_checklist.append({
            'item': 'Options confirmation',
            'ok': has_options and abs(float(options_score)) >= 10,
            'note': "Options score should be meaningful (≥ 10) when available."
        })
        entry_checklist.append({
            'item': 'Timeframe alignment',
            'ok': True,
            'note': "Prefer Strong alignment when available."
        })
        if multitimeframe_data and isinstance(multitimeframe_data, dict):
            alignment = multitimeframe_data.get('alignment', {})
            strength = str(alignment.get('strength', 'Weak'))
            entry_checklist[-1]['ok'] = "strong" in strength.lower()
            entry_checklist[-1]['note'] = f"Alignment strength: {strength}."
        trade_idea_dict['entry_checklist'] = entry_checklist

        # Strategy recommendations (actionable playbook)
        strategies: List[Dict[str, str]] = []
        if action == "LONG":
            if has_options:
                strategies.append({'name': 'Bull Call Spread', 'why': 'Defined risk with upside and options confirmation.'})
                strategies.append({'name': 'Cash-Secured Put', 'why': 'Bullish with income; reduces entry cost.'})
            strategies.append({'name': 'Equity + Covered Call', 'why': 'Directional with premium capture.'})
        elif action == "SHORT":
            strategies.append({'name': 'Bear Put Spread', 'why': 'Defined risk bearish exposure.'})
            strategies.append({'name': 'Put Buy', 'why': 'Directional bearish with convexity.'})
            strategies.append({'name': 'Call Credit Spread', 'why': 'Bearish/neutral income trade.'})
        else:
            strategies.append({'name': 'Iron Condor', 'why': 'Neutral, range‑bound expectation.'})
            strategies.append({'name': 'Calendar Spread', 'why': 'Neutral with volatility decay edge.'})
        trade_idea_dict['strategy_recommendations'] = strategies
        
        # Add human-friendly explanations (backward compatible - extract text from dict)
        action_exp = self.explainer.explain_action(action, composite_score, mode='long')
        trade_idea_dict['simple_explanation'] = action_exp['text']
        trade_idea_dict['simple_explanation_confidence'] = action_exp['confidence']
        
        detailed_exp = self.explainer.generate_trade_explanation(trade_idea_dict, mode='long')
        trade_idea_dict['detailed_explanation'] = detailed_exp['text']
        trade_idea_dict['short_explanation'] = detailed_exp['short_text']
        trade_idea_dict['explanation_confidence'] = detailed_exp['confidence']
        
        # Add simplified signal explanations (backward compatible)
        trade_idea_dict['tech_explanations'] = [
            self.explainer.explain_signal(reason, mode='long')['text'] for reason in tech_reasons[:3]
        ]
        trade_idea_dict['options_explanations'] = [
            self.explainer.explain_signal(reason, mode='long')['text'] for reason in options_reasons[:3]
        ]
        
        # Add enhanced analysis data
        if fundamental_data:
            trade_idea_dict['fundamental_score'] = fundamental_data.get('fundamental_score', 50)
            trade_idea_dict['fundamental_data'] = fundamental_data
        
        if sector_data:
            trade_idea_dict['sector_score'] = sector_data.get('sector_momentum_score', 50)
            trade_idea_dict['sector_data'] = sector_data
        
        if rs_data:
            trade_idea_dict['rs_rating'] = rs_data.get('rs_rating', 50)
            trade_idea_dict['rs_data'] = rs_data
        
        # Add options flow analysis
        if option_data:
            try:
                options_flow = self._get_options_flow()
                flow_signals = options_flow.get_flow_signals(option_data, current_price)
                if flow_signals:
                    trade_idea_dict['options_flow'] = flow_signals
                    # Add flow direction to options reasons if significant
                    if flow_signals.get('overall_signal') != 'Neutral':
                        options_reasons.append(f"Options flow: {flow_signals.get('overall_signal', 'Neutral')} (PCR: {flow_signals.get('pcr_oi', 0):.2f})")
            except Exception as e:
                logger.debug(f"Error in options flow analysis: {e}")
        
        # Add regime data
        if regime_data:
            trade_idea_dict['regime_data'] = regime_data
            # Add regime context to explanation
            regime = regime_data.get('regime', '')
            if regime:
                trade_idea_dict['market_regime'] = regime
        
        # Add multi-timeframe data
        if multitimeframe_data:
            trade_idea_dict['multitimeframe_data'] = multitimeframe_data
            alignment = multitimeframe_data.get('alignment', {})
            if alignment:
                trade_idea_dict['timeframe_alignment'] = alignment.get('alignment', 'Mixed')
                trade_idea_dict['timeframe_strength'] = alignment.get('strength', 'Weak')
        
        # Add full explanation metadata
        trade_idea_dict['explanation_metadata'] = {
            'confidence': detailed_exp['confidence'],
            'strength': detailed_exp['strength'],
            'signal_explanations': detailed_exp['signal_explanations']
        }
        
        return trade_idea_dict

    def apply_post_sizing_gates(self, idea: Dict[str, Any]) -> Dict[str, Any]:
        """
        Final pro-trader gate applied AFTER position sizing:
        if the model won't allocate capital, don't present as actionable LONG/SHORT.
        """
        try:
            gates = (self.config.get('signals', {}).get('trade_gates', {}) or {})
            force_neutral = bool(gates.get('force_neutral_when_no_position', True))
            min_pos_pct = float(gates.get('min_position_size_pct_for_action', 0.0) or 0.0)
            pos_pct = float(idea.get('position_size_pct') or 0.0)
            if force_neutral and idea.get('action') in ("LONG", "SHORT"):
                if pos_pct < min_pos_pct:
                    notes = list(idea.get('gate_notes') or [])
                    notes.append(f"Action gated: position_size_pct {pos_pct:.2f} < {min_pos_pct:.2f}")
                    idea['gate_notes'] = notes
                    idea['action'] = 'NEUTRAL'
        except Exception:
            return idea
        return idea



"""Position sizing using Kelly Criterion"""


class PositionSizer:
    """Calculate position sizes using Kelly Criterion with portfolio-level risk management"""
    
    def __init__(self, config: Dict):
        self.config = config
        self.max_position = config['risk']['max_position_size']
        self.max_kelly = config['risk']['max_kelly_fraction']
        self.max_portfolio_var = config['risk'].get('max_portfolio_var', 0.05)  # 5% max portfolio VaR
        self.var_confidence = config['risk'].get('max_portfolio_var_confidence', 0.95)
        self.correlation_threshold = config['risk'].get('correlation_threshold', 0.7)
    
    def calculate_kelly(self, win_rate: float, avg_win: float, avg_loss: float, 
                       kelly_shrink: float = 0.5) -> float:
        """Calculate Kelly fraction with shrink factor for safety"""
        if avg_loss == 0:
            return 0.0
        
        win_loss_ratio = avg_win / abs(avg_loss)
        kelly = (win_rate * win_loss_ratio - (1 - win_rate)) / win_loss_ratio
        
        # Apply Kelly shrink (fractional Kelly) for risk reduction
        # Default 0.5 = half-Kelly (common practice)
        kelly = kelly * kelly_shrink
        
        # Cap at max_kelly
        return max(0, min(kelly, self.max_kelly))
    
    def size_position(self, composite_score: float, equity: float, 
                     volatility: float = 0.02, df: Optional[pd.DataFrame] = None,
                     entry_price: float = 0, stop_loss: float = 0,
                     current_portfolio: Optional[Dict] = None,
                     data_loader = None) -> Dict:
        """Calculate position size based on score and risk with ATR support"""
        # Estimate win rate from score (simple mapping)
        # Score 70+ = 60% win rate, Score 50 = 50% win rate, etc.
        # Use absolute value since score can be negative (for SHORT signals)
        score_abs = abs(composite_score)
        estimated_win_rate = 0.5 + (score_abs - 50) / 200
        estimated_win_rate = max(0.3, min(0.7, estimated_win_rate))  # Clamp between 30-70%
        
        # Calculate actual volatility from ATR if DataFrame provided
        if df is not None and not df.empty and len(df) >= 14 and entry_price > 0:
            try:
                import pandas_ta as ta
                atr_data = ta.atr(df['High'], df['Low'], df['Close'], length=14)
                if not atr_data.empty and not pd.isna(atr_data.iloc[-1]):
                    atr = float(atr_data.iloc[-1])
                    # ATR as percentage of price
                    volatility = (atr / entry_price) if entry_price > 0 else 0.02
            except Exception:
                pass  # Use default volatility
        
        # Estimate win/loss ratio
        if entry_price > 0 and stop_loss > 0:
            # Use actual stop loss distance
            risk_per_share = abs(entry_price - stop_loss) / entry_price
            avg_loss = risk_per_share
            avg_win = risk_per_share * 1.5  # Assume 1.5:1 risk/reward
        else:
            # Fallback estimates
            avg_win = 0.03  # 3% average win
            avg_loss = 0.02  # 2% average loss
        
        # Use fractional Kelly (0.5 = half-Kelly) for safety
        kelly_fraction = self.calculate_kelly(estimated_win_rate, avg_win, avg_loss, kelly_shrink=0.5)
        
        # Volatility scaling (reduce position size for high volatility)
        vol_scale = min(0.02 / volatility, 1.0) if volatility > 0 else 1.0
        
        # Final position size - ensure max single position cap
        position_size = min(
            kelly_fraction * vol_scale,
            self.max_position  # Already capped at max_position_size from config (default 2%)
        )
        
        # Additional safety: ensure position size never exceeds max_position
        position_size = min(position_size, self.max_position)
        
        # PORTFOLIO-LEVEL RISK CHECKS
        correlation_warning = None
        portfolio_var_warning = None
        
        if current_portfolio and data_loader and entry_price > 0:
            try:
                # Get current portfolio positions
                portfolio_positions = current_portfolio.get('positions', [])
                if portfolio_positions:
                    # Calculate correlation adjustment
                    correlation_adjustment = self._calculate_correlation_adjustment(
                        portfolio_positions, df, data_loader, entry_price
                    )
                    if correlation_adjustment < 1.0:
                        position_size *= correlation_adjustment
                        correlation_warning = f"Reduced by {((1-correlation_adjustment)*100):.1f}% due to high correlation"
                    
                    # Calculate portfolio VaR with new position
                    portfolio_var_check = self._check_portfolio_var(
                        portfolio_positions, position_size, equity, volatility, 
                        df, entry_price, data_loader
                    )
                    if portfolio_var_check['exceeds_limit']:
                        # Reduce position size to stay within VaR limit
                        var_adjustment = portfolio_var_check['max_allowed_size'] / position_size
                        position_size *= var_adjustment
                        portfolio_var_warning = f"Reduced to {position_size*100:.2f}% to stay within portfolio VaR limit"
            except Exception as e:
                logger.warning(f"Error in portfolio risk checks: {e}")
        
        position_value = equity * position_size
        
        # Calculate shares if we have entry price
        shares = int(position_value / entry_price) if entry_price > 0 else 0
        risk_amount = shares * abs(entry_price - stop_loss) if entry_price > 0 and stop_loss > 0 else 0
        
        result = {
            'kelly_fraction': round(kelly_fraction, 4),
            'position_size_pct': round(position_size * 100, 2),
            'position_value': round(position_value, 2),
            'estimated_win_rate': round(estimated_win_rate * 100, 1),
            'volatility': round(volatility * 100, 2),
            'shares': shares,
            'risk_amount': round(risk_amount, 2) if risk_amount > 0 else None
        }
        
        if correlation_warning:
            result['correlation_warning'] = correlation_warning
        if portfolio_var_warning:
            result['portfolio_var_warning'] = portfolio_var_warning
        
        return result
    
    def _calculate_correlation_adjustment(self, portfolio_positions: List[Dict], 
                                         new_position_df: Optional[pd.DataFrame],
                                         data_loader, entry_price: float) -> float:
        """Calculate position size adjustment based on correlation with existing positions"""
        if not new_position_df or new_position_df.empty or len(portfolio_positions) == 0:
            return 1.0
        
        try:
            
            # Get returns for new position
            if 'Close' not in new_position_df.columns:
                return 1.0
            
            new_returns = new_position_df['Close'].pct_change().dropna()
            if len(new_returns) < 30:
                return 1.0
            
            max_correlation = 0.0
            
            # Check correlation with each existing position
            for pos in portfolio_positions[:10]:  # Limit to top 10 for performance
                symbol = pos.get('symbol')
                if not symbol:
                    continue
                
                try:
                    pos_df = data_loader.get_ohlcv(symbol, period="6mo")
                    if pos_df.empty or 'Close' not in pos_df.columns:
                        continue
                    
                    pos_returns = pos_df['Close'].pct_change().dropna()
                    if len(pos_returns) < 30:
                        continue
                    
                    # Align returns
                    aligned = pd.DataFrame({
                        'new': new_returns,
                        'existing': pos_returns
                    }).dropna()
                    
                    if len(aligned) < 30:
                        continue
                    
                    correlation = aligned['new'].corr(aligned['existing'])
                    if not pd.isna(correlation):
                        max_correlation = max(max_correlation, abs(correlation))
                except Exception:
                    continue
            
            # Adjust position size if high correlation
            if max_correlation > self.correlation_threshold:
                # Reduce position size proportionally to correlation
                adjustment = 1.0 - ((max_correlation - self.correlation_threshold) / (1.0 - self.correlation_threshold)) * 0.5
                return max(0.5, adjustment)  # Don't reduce by more than 50%
            
            return 1.0
        except Exception as e:
            logger.debug(f"Error calculating correlation adjustment: {e}")
            return 1.0
    
    def _check_portfolio_var(self, portfolio_positions: List[Dict], 
                            new_position_size: float, equity: float,
                            new_volatility: float, new_position_df: Optional[pd.DataFrame],
                            entry_price: float, data_loader) -> Dict:
        """Check if adding new position would exceed portfolio VaR limit"""
        try:
            from quantdesk.analytics import RiskMetrics
            
            # Get portfolio returns
            portfolio_returns_list = []
            portfolio_weights = {}
            
            # Add existing positions
            for pos in portfolio_positions:
                symbol = pos.get('symbol')
                if not symbol:
                    continue
                
                try:
                    pos_df = data_loader.get_ohlcv(symbol, period="6mo")
                    if pos_df.empty or 'Close' not in pos_df.columns:
                        continue
                    
                    pos_returns = pos_df['Close'].pct_change().dropna()
                    if len(pos_returns) < 30:
                        continue
                    
                    # Calculate position weight
                    pos_value = pos.get('current_value', 0) or (pos.get('entry_price', 0) * pos.get('quantity', 0))
                    pos_weight = pos_value / equity if equity > 0 else 0
                    
                    if pos_weight > 0:
                        portfolio_returns_list.append((symbol, pos_returns, pos_weight))
                        portfolio_weights[symbol] = pos_weight
                except Exception:
                    continue
            
            # Add new position
            if new_position_df is not None and not new_position_df.empty and 'Close' in new_position_df.columns:
                new_returns = new_position_df['Close'].pct_change().dropna()
                if len(new_returns) >= 30:
                    portfolio_returns_list.append(('NEW', new_returns, new_position_size))
                    portfolio_weights['NEW'] = new_position_size
            
            if len(portfolio_returns_list) < 2:
                return {'exceeds_limit': False, 'max_allowed_size': new_position_size}
            
            # Align all returns
            returns_dict = {symbol: returns for symbol, returns, _ in portfolio_returns_list}
            returns_df = pd.DataFrame(returns_dict).dropna()
            
            if len(returns_df) < 30:
                return {'exceeds_limit': False, 'max_allowed_size': new_position_size}
            
            # Calculate portfolio returns
            portfolio_returns = pd.Series(0.0, index=returns_df.index)
            for symbol in returns_df.columns:
                weight = portfolio_weights.get(symbol, 0)
                portfolio_returns += weight * returns_df[symbol]
            
            # Calculate portfolio VaR
            portfolio_var = RiskMetrics.calculate_var(
                portfolio_returns, 
                confidence_level=self.var_confidence,
                method='historical'
            ) / 100  # Convert to decimal
            
            # Check if exceeds limit
            if portfolio_var > self.max_portfolio_var:
                # Calculate max allowed size
                # Simple linear reduction (could be improved with optimization)
                reduction_factor = self.max_portfolio_var / portfolio_var
                max_allowed_size = new_position_size * reduction_factor * 0.9  # 10% safety margin
                return {
                    'exceeds_limit': True,
                    'current_var': portfolio_var,
                    'max_allowed_size': max_allowed_size
                }
            
            return {
                'exceeds_limit': False,
                'current_var': portfolio_var,
                'max_allowed_size': new_position_size
            }
        except Exception as e:
            logger.debug(f"Error checking portfolio VaR: {e}")
            return {'exceeds_limit': False, 'max_allowed_size': new_position_size}


"""Technical indicator signals"""


class TechnicalSignals:
    """Generate technical analysis signals"""
    
    def __init__(self, config: Dict):
        self.weights = config['signals']['technical_weights']
    
    def analyze(self, df: pd.DataFrame) -> Dict[str, Tuple[bool, float, str]]:
        """Analyze dataframe and return signals
        
        Args:
            df: DataFrame with OHLCV data. Should prefer 'Adj Close' if available.
            
        Returns:
            Dictionary of signal tuples: {signal_name: (triggered: bool, strength: float, reason: str)}
        """
        # Minimum history requirement: need at least max(50, window*2) rows
        # This ensures we have enough data for all indicators (RSI14, SMA50, etc.)
        # Reduced from 100 to 50 to allow 3-month data (63 trading days) to work
        min_history = 50  # Minimum for SMA_50 and other indicators
        if df.empty or len(df) < min_history:
            logger.warning(f"Insufficient data for technical analysis: {len(df)} rows (need {min_history})")
            return {}
        
        # Prefer Adjusted Close if available (handles splits/dividends)
        price_col = 'Adj Close' if 'Adj Close' in df.columns and df['Adj Close'].notna().sum() > 0 else 'Close'
        if price_col not in df.columns or df[price_col].isna().all():
            logger.warning(f"No valid price column found (tried 'Adj Close' and 'Close')")
            return {}
        
        # Check for sufficient valid data
        valid_prices = df[price_col].notna().sum()
        if valid_prices < min_history:
            logger.warning(f"Insufficient valid prices: {valid_prices} (need {min_history})")
            return {}
        
        signals = {}
        
        # Calculate indicators with min_periods to handle NaN properly
        df['SMA_20'] = ta.sma(df[price_col], length=20)
        df['SMA_50'] = ta.sma(df[price_col], length=50)
        df['RSI'] = ta.rsi(df[price_col], length=14)
        
        # MACD
        macd_data = ta.macd(df[price_col])
        if isinstance(macd_data, pd.DataFrame):
            df['MACD'] = macd_data.get('MACD_12_26_9', pd.Series(index=df.index))
            df['MACD_signal'] = macd_data.get('MACDs_12_26_9', pd.Series(index=df.index))
        else:
            df['MACD'] = pd.Series(index=df.index)
            df['MACD_signal'] = pd.Series(index=df.index)
        
        # Bollinger Bands
        bb_data = ta.bbands(df[price_col], length=20)
        if isinstance(bb_data, pd.DataFrame):
            df['BB_upper'] = bb_data.get('BBU_20_2.0', bb_data.iloc[:, 0] if len(bb_data.columns) > 0 else pd.Series(index=df.index))
            df['BB_middle'] = bb_data.get('BBM_20_2.0', bb_data.iloc[:, 1] if len(bb_data.columns) > 1 else pd.Series(index=df.index))
            df['BB_lower'] = bb_data.get('BBL_20_2.0', bb_data.iloc[:, 2] if len(bb_data.columns) > 2 else pd.Series(index=df.index))
        else:
            df['BB_upper'] = pd.Series(index=df.index)
            df['BB_middle'] = pd.Series(index=df.index)
            df['BB_lower'] = pd.Series(index=df.index)
        
        # ADX (Average Directional Index) - Trend Strength
        adx_data = ta.adx(df['High'], df['Low'], df[price_col], length=14)
        if isinstance(adx_data, pd.DataFrame):
            df['ADX'] = adx_data.get('ADX_14', adx_data.iloc[:, 0] if len(adx_data.columns) > 0 else pd.Series(index=df.index))
            df['DI_plus'] = adx_data.get('DMP_14', adx_data.iloc[:, 1] if len(adx_data.columns) > 1 else pd.Series(index=df.index))
            df['DI_minus'] = adx_data.get('DMN_14', adx_data.iloc[:, 2] if len(adx_data.columns) > 2 else pd.Series(index=df.index))
        else:
            df['ADX'] = pd.Series(index=df.index)
            df['DI_plus'] = pd.Series(index=df.index)
            df['DI_minus'] = pd.Series(index=df.index)
        
        # ATR (Average True Range) - Volatility Filter
        atr_data = ta.atr(df['High'], df['Low'], df[price_col], length=14)
        if not atr_data.empty:
            df['ATR'] = atr_data
            df['ATR_pct'] = (df['ATR'] / df[price_col]) * 100  # ATR as percentage of price
        else:
            df['ATR'] = pd.Series(index=df.index)
            df['ATR_pct'] = pd.Series(index=df.index)
        
        # Relative Momentum (Price vs SMA momentum)
        df['Momentum_20'] = ((df[price_col] - df[price_col].shift(20)) / df[price_col].shift(20)) * 100
        df['Momentum_50'] = ((df[price_col] - df[price_col].shift(50)) / df[price_col].shift(50)) * 100
        
        # CRITICAL: Shift rolling calculations to avoid lookahead bias
        # Use min_periods to ensure we have enough data before computing
        df['Volume_MA'] = df['Volume'].rolling(20, min_periods=10).mean().shift(1)
        df['SMA_20_prev'] = df['SMA_20'].shift(1)
        df['SMA_50_prev'] = df['SMA_50'].shift(1)
        df['RSI_prev'] = df['RSI'].shift(1)
        df['MACD_prev'] = df['MACD'].shift(1)
        df['MACD_signal_prev'] = df['MACD_signal'].shift(1)
        df['BB_upper_prev'] = df['BB_upper'].shift(1)
        df['BB_lower_prev'] = df['BB_lower'].shift(1)
        df['BB_middle_prev'] = df['BB_middle'].shift(1)
        df['ADX_prev'] = df['ADX'].shift(1)
        df['DI_plus_prev'] = df['DI_plus'].shift(1)
        df['DI_minus_prev'] = df['DI_minus'].shift(1)
        df['ATR_prev'] = df['ATR'].shift(1)
        df['ATR_pct_prev'] = df['ATR_pct'].shift(1)
        df['Momentum_20_prev'] = df['Momentum_20'].shift(1)
        df['Momentum_50_prev'] = df['Momentum_50'].shift(1)
        
        # Check that we have valid data for latest and previous rows
        if len(df) < 2:
            return {}
        
        latest = df.iloc[-1]
        prev = df.iloc[-2]
        
        # Validate that critical indicators are not NaN before proceeding
        required_cols = [price_col, 'RSI', 'SMA_20', 'SMA_50']
        for col in required_cols:
            if col in latest.index and pd.isna(latest[col]):
                logger.warning(f"Critical indicator {col} is NaN for latest row")
                return {}
        
        # Breakout signal
        breakout = self._check_breakout(df, latest, price_col)
        signals['breakout'] = breakout
        
        # RSI signal
        rsi_signal = self._check_rsi(latest, prev)
        signals['rsi'] = rsi_signal
        
        # MACD signal
        macd_signal = self._check_macd(latest, prev, price_col)
        signals['macd'] = macd_signal
        
        # Bollinger signal
        bb_signal = self._check_bollinger(df, latest, price_col)
        signals['bollinger'] = bb_signal
        
        # Volume signal
        volume_signal = self._check_volume(latest, prev)
        signals['volume'] = volume_signal
        
        # ADX Trend Strength signal
        adx_signal = self._check_adx_trend_strength(df, latest, prev)
        signals['adx_trend'] = adx_signal
        
        # ATR Volatility Filter
        atr_filter = self._check_atr_volatility_filter(df, latest, price_col)
        signals['atr_filter'] = atr_filter
        
        # Relative Momentum signal
        momentum_signal = self._check_relative_momentum(df, latest, prev)
        signals['momentum'] = momentum_signal
        
        # Regime Detection
        regime_signal = self._detect_regime(df, latest, price_col)
        signals['regime'] = regime_signal
        
        return signals
    
    def _check_breakout(self, df: pd.DataFrame, latest: pd.Series, price_col: str = 'Close') -> Tuple[bool, float, str]:
        """Check for breakout above 20-day high - NO LOOKAHEAD BIAS"""
        # Use min_periods to handle insufficient history
        high_20_prev = df['High'].rolling(20, min_periods=10).max().shift(1).iloc[-1]
        volume_ma_prev = df['Volume_MA'].iloc[-1]
        
        if pd.isna(high_20_prev) or pd.isna(volume_ma_prev) or volume_ma_prev == 0:
            return False, 0.0, ""
        
        # Check that price column exists and is not NaN
        if price_col not in latest.index or pd.isna(latest[price_col]):
            return False, 0.0, ""
        
        volume_ratio = latest['Volume'] / volume_ma_prev if volume_ma_prev > 0 else 0
        
        if latest[price_col] > high_20_prev and volume_ratio > 1.5:
            strength = min(0.5 + (volume_ratio - 1.5) * 0.2, 1.0)
            return True, strength, f"Breakout above ₹{high_20_prev:.2f} (Volume {volume_ratio:.1f}×)"
        return False, 0.0, ""
    
    def _check_rsi(self, latest: pd.Series, prev: pd.Series) -> Tuple[bool, float, str]:
        """Check RSI for overbought/oversold - NO LOOKAHEAD BIAS"""
        rsi_prev = latest.get('RSI_prev', latest.get('RSI', None))
        
        # Explicitly check for NaN - return neutral if RSI is not available
        if rsi_prev is None or pd.isna(rsi_prev):
            return False, 0.0, ""
        
        if rsi_prev < 30:
            strength = min((30 - rsi_prev) / 30, 1.0)
            return True, strength, f"RSI oversold ({rsi_prev:.1f}) - BULLISH"
        elif rsi_prev > 70:
            strength = min((rsi_prev - 70) / 30, 1.0)
            return True, strength, f"RSI overbought ({rsi_prev:.1f}) - BEARISH"
        elif 40 < rsi_prev < 60:
            # Check price movement - use Close or Adj Close if available
            price_col = 'Adj Close' if 'Adj Close' in latest.index else 'Close'
            if price_col in latest.index and price_col in prev.index:
                if not pd.isna(latest[price_col]) and not pd.isna(prev[price_col]):
                    if latest[price_col] > prev[price_col]:
                        return True, 0.3, f"RSI bullish ({rsi_prev:.1f})"
        return False, 0.0, ""
    
    def _check_macd(self, latest: pd.Series, prev: pd.Series, price_col: str = 'Close') -> Tuple[bool, float, str]:
        """Check MACD crossover - NO LOOKAHEAD BIAS"""
        macd_prev = latest.get('MACD_prev', latest.get('MACD', None))
        macd_signal_prev = latest.get('MACD_signal_prev', latest.get('MACD_signal', None))
        macd_prev_prev = prev.get('MACD_prev', prev.get('MACD', None))
        macd_signal_prev_prev = prev.get('MACD_signal_prev', prev.get('MACD_signal', None))
        
        # Explicitly check for NaN - return neutral if MACD is not available
        if (macd_prev is None or pd.isna(macd_prev) or 
            macd_signal_prev is None or pd.isna(macd_signal_prev) or
            macd_prev_prev is None or pd.isna(macd_prev_prev) or
            macd_signal_prev_prev is None or pd.isna(macd_signal_prev_prev)):
            return False, 0.0, ""
        
        # Check that price column exists and is not NaN for strength calculation
        if price_col not in latest.index or pd.isna(latest[price_col]) or latest[price_col] == 0:
            return False, 0.0, ""
        
        if macd_prev > macd_signal_prev and macd_prev_prev <= macd_signal_prev_prev:
            strength = abs(macd_prev - macd_signal_prev) / abs(latest[price_col]) * 100
            strength = min(strength * 10, 1.0)
            return True, strength, "MACD bullish crossover"
        elif macd_prev < macd_signal_prev and macd_prev_prev >= macd_signal_prev_prev:
            strength = abs(macd_prev - macd_signal_prev) / abs(latest[price_col]) * 100
            strength = min(strength * 10, 1.0)
            return True, strength, "MACD bearish crossover (SHORT signal)"
        return False, 0.0, ""
    
    def _check_bollinger(self, df: pd.DataFrame, latest: pd.Series, price_col: str = 'Close') -> Tuple[bool, float, str]:
        """Check Bollinger Band squeeze and breakouts - NO LOOKAHEAD BIAS"""
        bb_upper_prev = latest.get('BB_upper_prev', latest.get('BB_upper', None))
        bb_lower_prev = latest.get('BB_lower_prev', latest.get('BB_lower', None))
        bb_middle_prev = latest.get('BB_middle_prev', latest.get('BB_middle', None))
        
        # Explicitly check for NaN
        if (bb_upper_prev is None or pd.isna(bb_upper_prev) or
            bb_lower_prev is None or pd.isna(bb_lower_prev) or
            bb_middle_prev is None or pd.isna(bb_middle_prev) or bb_middle_prev == 0):
            return False, 0.0, ""
        
        # Check that price column exists and is not NaN
        if price_col not in latest.index or pd.isna(latest[price_col]):
            return False, 0.0, ""
        
        try:
            bb_width_prev = (bb_upper_prev - bb_lower_prev) / bb_middle_prev if bb_middle_prev > 0 else 0
            # Use min_periods to handle insufficient history
            avg_width = ((df['BB_upper_prev'] - df['BB_lower_prev']) / df['BB_middle_prev']).rolling(20, min_periods=10).mean().shift(1).iloc[-1]
            if pd.isna(avg_width) or avg_width == 0:
                avg_width = bb_width_prev
        except (ZeroDivisionError, KeyError, TypeError, IndexError):
            return False, 0.0, ""
        
        if bb_width_prev < avg_width * 0.8:
            return True, 0.4, "Bollinger squeeze (volatility contraction)"
        
        if latest[price_col] > bb_upper_prev:
            return True, 0.6, "Breakout above upper Bollinger"
        
        if latest[price_col] < bb_lower_prev:
            return True, 0.5, "Oversold at lower Bollinger"
        
        return False, 0.0, ""
    
    def _check_volume(self, latest: pd.Series, prev: pd.Series) -> Tuple[bool, float, str]:
        """Check for volume surge - NO LOOKAHEAD BIAS"""
        volume_ma_prev = latest.get('Volume_MA', None)
        
        # Explicitly check for NaN
        if volume_ma_prev is None or pd.isna(volume_ma_prev) or volume_ma_prev == 0:
            return False, 0.0, ""
        
        # Check that Volume exists and is not NaN
        if 'Volume' not in latest.index or pd.isna(latest['Volume']) or latest['Volume'] == 0:
            return False, 0.0, ""
        
        volume_ratio = latest['Volume'] / volume_ma_prev
        
        if volume_ratio > 2.0:
            strength = min((volume_ratio - 2.0) / 3.0, 1.0)
            return True, strength, f"Volume surge ({volume_ratio:.1f}× average)"
        elif volume_ratio > 1.5:
            return True, 0.3, f"Above average volume ({volume_ratio:.1f}×)"
        
        return False, 0.0, ""
    
    def _check_adx_trend_strength(self, df: pd.DataFrame, latest: pd.Series, prev: pd.Series) -> Tuple[bool, float, str]:
        """Check ADX for trend strength - NO LOOKAHEAD BIAS"""
        adx_prev = latest.get('ADX_prev', latest.get('ADX', None))
        di_plus_prev = latest.get('DI_plus_prev', latest.get('DI_plus', None))
        di_minus_prev = latest.get('DI_minus_prev', latest.get('DI_minus', None))
        
        # Check for NaN
        if (adx_prev is None or pd.isna(adx_prev) or
            di_plus_prev is None or pd.isna(di_plus_prev) or
            di_minus_prev is None or pd.isna(di_minus_prev)):
            return False, 0.0, ""
        
        # ADX > 25 indicates strong trend
        if adx_prev > 25:
            # Determine trend direction
            if di_plus_prev > di_minus_prev:
                # Strong uptrend
                strength = min((adx_prev - 25) / 50, 1.0)  # Normalize: 25-75 range
                return True, strength, f"Strong uptrend (ADX: {adx_prev:.1f}, +DI > -DI)"
            else:
                # Strong downtrend
                strength = min((adx_prev - 25) / 50, 1.0)
                return True, strength, f"Strong downtrend (ADX: {adx_prev:.1f}, -DI > +DI)"
        elif adx_prev < 20:
            # Weak trend / ranging market
            return True, 0.2, f"Weak trend/ranging (ADX: {adx_prev:.1f})"
        
        return False, 0.0, ""
    
    def _check_atr_volatility_filter(self, df: pd.DataFrame, latest: pd.Series, price_col: str = 'Close') -> Tuple[bool, float, str]:
        """Check ATR for volatility filter - filters signals in high/low volatility - NO LOOKAHEAD BIAS"""
        atr_pct_prev = latest.get('ATR_pct_prev', latest.get('ATR_pct', None))
        
        if atr_pct_prev is None or pd.isna(atr_pct_prev):
            return False, 0.0, ""
        
        # Calculate ATR percentile (relative to recent history)
        if len(df) >= 20:
            atr_pct_series = df['ATR_pct_prev'].dropna()
            if len(atr_pct_series) >= 10:
                atr_percentile = (atr_pct_series < atr_pct_prev).sum() / len(atr_pct_series) * 100
                
                # High volatility (top 20%) - reduce signal strength
                if atr_percentile > 80:
                    return True, 0.3, f"High volatility filter (ATR: {atr_pct_prev:.2f}%, {atr_percentile:.0f}th percentile)"
                # Low volatility (bottom 20%) - may indicate consolidation
                elif atr_percentile < 20:
                    return True, 0.4, f"Low volatility filter (ATR: {atr_pct_prev:.2f}%, {atr_percentile:.0f}th percentile)"
                # Normal volatility - no filter
                else:
                    return True, 0.8, f"Normal volatility (ATR: {atr_pct_prev:.2f}%)"
        
        return False, 0.0, ""
    
    def _check_relative_momentum(self, df: pd.DataFrame, latest: pd.Series, prev: pd.Series) -> Tuple[bool, float, str]:
        """Check relative momentum (price vs historical momentum) - NO LOOKAHEAD BIAS"""
        momentum_20_prev = latest.get('Momentum_20_prev', latest.get('Momentum_20', None))
        momentum_50_prev = latest.get('Momentum_50_prev', latest.get('Momentum_50', None))
        
        if (momentum_20_prev is None or pd.isna(momentum_20_prev) or
            momentum_50_prev is None or pd.isna(momentum_50_prev)):
            return False, 0.0, ""
        
        # Strong positive momentum (both timeframes)
        if momentum_20_prev > 5 and momentum_50_prev > 5:
            strength = min((momentum_20_prev + momentum_50_prev) / 20, 1.0)
            return True, strength, f"Strong positive momentum (20d: {momentum_20_prev:.1f}%, 50d: {momentum_50_prev:.1f}%)"
        # Strong negative momentum
        elif momentum_20_prev < -5 and momentum_50_prev < -5:
            strength = min(abs(momentum_20_prev + momentum_50_prev) / 20, 1.0)
            return True, strength, f"Strong negative momentum (20d: {momentum_20_prev:.1f}%, 50d: {momentum_50_prev:.1f}%)"
        # Divergence (short-term vs long-term)
        elif (momentum_20_prev > 3 and momentum_50_prev < -2) or (momentum_20_prev < -3 and momentum_50_prev > 2):
            return True, 0.5, f"Momentum divergence (20d: {momentum_20_prev:.1f}%, 50d: {momentum_50_prev:.1f}%)"
        
        return False, 0.0, ""
    
    def _detect_regime(self, df: pd.DataFrame, latest: pd.Series, price_col: str = 'Close') -> Tuple[bool, float, str]:
        """Detect market regime (trending vs ranging) - NO LOOKAHEAD BIAS"""
        adx_prev = latest.get('ADX_prev', latest.get('ADX', None))
        bb_upper_prev = latest.get('BB_upper_prev', latest.get('BB_upper', None))
        bb_lower_prev = latest.get('BB_lower_prev', latest.get('BB_lower', None))
        bb_middle_prev = latest.get('BB_middle_prev', latest.get('BB_middle', None))
        
        if (adx_prev is None or pd.isna(adx_prev) or
            bb_upper_prev is None or pd.isna(bb_upper_prev) or
            bb_lower_prev is None or pd.isna(bb_lower_prev) or
            bb_middle_prev is None or pd.isna(bb_middle_prev) or
            price_col not in latest.index or pd.isna(latest[price_col])):
            return False, 0.0, ""
        
        # Calculate BB width as percentage
        bb_width_pct = ((bb_upper_prev - bb_lower_prev) / bb_middle_prev * 100) if bb_middle_prev > 0 else 0
        
        # Trending regime: ADX > 25 and price outside BB bands
        if adx_prev > 25:
            if latest[price_col] > bb_upper_prev:
                return True, 0.8, f"Trending regime - Uptrend (ADX: {adx_prev:.1f}, Price above BB upper)"
            elif latest[price_col] < bb_lower_prev:
                return True, 0.8, f"Trending regime - Downtrend (ADX: {adx_prev:.1f}, Price below BB lower)"
            else:
                return True, 0.6, f"Trending regime - Pullback (ADX: {adx_prev:.1f})"
        
        # Ranging regime: ADX < 20 and narrow BB width
        elif adx_prev < 20 and bb_width_pct < 4:
            return True, 0.3, f"Ranging regime (ADX: {adx_prev:.1f}, BB width: {bb_width_pct:.2f}%)"
        
        # Transition regime
        else:
            return True, 0.5, f"Transition regime (ADX: {adx_prev:.1f})"


"""Options analytics signals"""


class OptionsSignals:
    """Generate options-based signals"""
    
    def __init__(self, config: Dict):
        self.weights = config['signals']['options_weights']
    
    def analyze(self, option_data: Optional[Dict[str, Any]], current_price: float) -> Dict[str, Tuple[bool, float, str]]:
        """Analyze option chain data"""
        if not option_data:
            return {}
        
        signals = {}

        # Fallback PCR from bhavcopy (when live option chain is blocked)
        if option_data.get('fallback_pcr') is not None:
            pcr_value = option_data['fallback_pcr']
            if pcr_value > 1.2:
                strength = min((pcr_value - 1.2) / 0.8, 1.0)
                signals['pcr'] = (True, strength, f"PCR bearish (fallback) ({pcr_value:.2f})")
            elif pcr_value < 0.8:
                strength = min((0.8 - pcr_value) / 0.8, 1.0)
                signals['pcr'] = (True, strength, f"PCR bullish (fallback) ({pcr_value:.2f})")
            else:
                signals['pcr'] = (True, 0.3, f"PCR neutral (fallback) ({pcr_value:.2f})")
            # No further options signals available in fallback mode
            return signals
        
        records = option_data.get('records', {}) if isinstance(option_data, dict) else {}
        filtered_data = option_data.get('filtered', {}) if isinstance(option_data, dict) else {}
        
        # PCR (Put-Call Ratio)
        pcr_signal = self._check_pcr(records)
        signals['pcr'] = pcr_signal
        
        # OI Buildup
        oi_signal = self._check_oi_buildup(records, current_price)
        signals['oi_buildup'] = oi_signal
        
        # Max Pain
        max_pain_signal = self._check_max_pain(filtered_data, current_price)
        signals['max_pain'] = max_pain_signal
        
        return signals
    
    def _check_pcr(self, records: Dict) -> Tuple[bool, float, str]:
        """Check Put-Call Ratio from NSE option chain data"""
        try:
            data = records.get('data', [])
            if not data:
                return False, 0.0, ""
            
            total_put_oi = 0
            total_call_oi = 0
            
            for item in data:
                pe_data = item.get('PE', {})
                ce_data = item.get('CE', {})
                
                if pe_data:
                    total_put_oi += pe_data.get('openInterest', 0)
                if ce_data:
                    total_call_oi += ce_data.get('openInterest', 0)
            
            if total_call_oi == 0:
                return False, 0.0, ""
            
            pcr_value = total_put_oi / total_call_oi if total_call_oi > 0 else 0
            
            if pcr_value > 1.2:
                strength = min((pcr_value - 1.2) / 0.8, 1.0)
                return True, strength, f"PCR bearish ({pcr_value:.2f})"
            elif pcr_value < 0.8:
                strength = min((0.8 - pcr_value) / 0.8, 1.0)
                return True, strength, f"PCR bullish ({pcr_value:.2f})"
            elif 0.9 < pcr_value < 1.1:
                return True, 0.3, f"PCR neutral ({pcr_value:.2f})"
        except Exception:
            pass
        
        return False, 0.0, ""
    
    def _check_oi_buildup(self, records: Dict, current_price: float) -> Tuple[bool, float, str]:
        """Check OI buildup at key strikes"""
        try:
            data = records.get('data', [])
            if not data:
                return False, 0.0, ""
            if not current_price or current_price <= 0:
                return False, 0.0, ""
            
            relevant_strikes = []
            for item in data:
                strike = item.get('strikePrice', 0)
                if abs(strike - current_price) / current_price < 0.05:
                    ce_oi = item.get('CE', {}).get('openInterest', 0)
                    pe_oi = item.get('PE', {}).get('openInterest', 0)
                    relevant_strikes.append((strike, ce_oi, pe_oi))
            
            if relevant_strikes:
                max_ce_oi = max(s[1] for s in relevant_strikes)
                max_pe_oi = max(s[2] for s in relevant_strikes)
                
                if max_ce_oi > max_pe_oi * 1.5:
                    strength = min((max_ce_oi / max_pe_oi - 1.5) / 1.0, 1.0)
                    return True, strength, f"Call OI buildup at ₹{current_price:.0f}"
                elif max_pe_oi > max_ce_oi * 1.5:
                    strength = min((max_pe_oi / max_ce_oi - 1.5) / 1.0, 1.0)
                    return True, strength, f"Put OI buildup at ₹{current_price:.0f}"
        except Exception:
            pass
        
        return False, 0.0, ""
    
    def _check_max_pain(self, filtered_data: Dict, current_price: float) -> Tuple[bool, float, str]:
        """Check Max Pain level"""
        try:
            max_pain = None
            
            if filtered_data:
                max_pain = filtered_data.get('maxPain') or filtered_data.get('data', {}).get('maxPain')
            
            if not max_pain or max_pain == 0:
                return False, 0.0, ""
            if not current_price or current_price <= 0:
                return False, 0.0, ""
            
            diff_pct = abs(current_price - max_pain) / current_price if current_price > 0 else 0
            
            if diff_pct > 0.02:
                strength = min(diff_pct * 10, 1.0)
                direction = "above" if current_price > max_pain else "below"
                return True, strength, f"Price {direction} Max Pain (₹{max_pain:.0f})"
        except Exception:
            pass
        
        return False, 0.0, ""


"""Sentiment analysis signals (placeholder for news/RSS)"""


class SentimentSignals:
    """Generate sentiment-based signals"""
    
    def __init__(self, config: Dict, data_loader=None):
        self.config = config
        self.data_loader = data_loader
        self._enhanced_sentiment = None
    
    def _get_enhanced_sentiment(self):
        """Lazy load enhanced sentiment analyzer"""
        if self._enhanced_sentiment is None:
            try:
                from quantdesk.sentiment_enhanced import EnhancedSentimentAnalysis
                self._enhanced_sentiment = EnhancedSentimentAnalysis(self.config)
            except ImportError:
                logger.warning("EnhancedSentimentAnalysis not available")
                return None
        return self._enhanced_sentiment
    
    def analyze(self, symbol: str) -> Dict[str, Tuple[bool, float, str]]:
        """
        Analyze sentiment using EnhancedSentimentAnalysis (Reddit, news, etc.)
        
        Returns:
            Dictionary with sentiment signals
        """
        enhanced = self._get_enhanced_sentiment()
        if not enhanced:
            return {
                'sentiment': (False, 0.0, "Sentiment analysis not available")
            }
        
        try:
            # No external news source (Moneycontrol removed)
            news_items = []
            
            # Get comprehensive sentiment (includes Reddit)
            sentiment_data = enhanced.get_comprehensive_sentiment(symbol, news_items)
            
            sentiment_score = sentiment_data.get('comprehensive_sentiment_score', 50.0)
            sentiment = sentiment_data.get('sentiment', 'Neutral')
            
            # Convert to signal format
            # Score > 60 = bullish, < 40 = bearish
            is_bullish = sentiment_score > 60
            is_bearish = sentiment_score < 40
            strength = abs(sentiment_score - 50) / 50.0  # 0 to 1
            
            if is_bullish:
                reason = f"Positive sentiment ({sentiment_score:.1f}/100) - {sentiment}"
            elif is_bearish:
                reason = f"Negative sentiment ({sentiment_score:.1f}/100) - {sentiment}"
            else:
                reason = f"Neutral sentiment ({sentiment_score:.1f}/100)"
            
            # Add Reddit info if available
            social = sentiment_data.get('social_sentiment', {})
            if social.get('data_available') and social.get('reddit_posts_analyzed', 0) > 0:
                reddit_sentiment = social.get('reddit_sentiment', 50)
                posts_count = social.get('reddit_posts_analyzed', 0)
                reason += f" | Reddit: {reddit_sentiment:.1f}/100 ({posts_count} posts)"
            
            return {
                'sentiment': (is_bullish or is_bearish, strength, reason),
                'sentiment_score': sentiment_score,
                'sentiment_data': sentiment_data  # Store full data for later use
            }
            
        except Exception as e:
            logger.debug(f"Error in sentiment analysis for {symbol}: {e}")
            return {
                'sentiment': (False, 0.0, f"Sentiment analysis error: {str(e)}")
            }


# ============================================================================
# BACKTESTING MODULE
# ============================================================================

import vectorbt as vbt


class Backtester:
    """Wrapper for vectorbt backtesting with walk-forward and out-of-sample testing"""
    
    def __init__(self, config: Dict):
        self.config = config
        self.initial_capital = config['backtest']['initial_capital']
        self.commission = config['backtest']['commission']
    
    def run_backtest(self, df: pd.DataFrame, entry_rule: Callable, 
                    exit_rule: Optional[Callable] = None,
                    use_walk_forward: bool = False,
                    train_period: int = 252,
                    test_period: int = 63,
                    out_of_sample_pct: float = 0.2) -> Dict:
        """Run backtest with custom entry/exit rules, walk-forward, and out-of-sample testing"""
        if df.empty or len(df) < 50:
            return {'error': 'Insufficient data'}
        
        # Out-of-sample split
        if out_of_sample_pct > 0:
            split_idx = int(len(df) * (1 - out_of_sample_pct))
            train_df = df.iloc[:split_idx]
            oos_df = df.iloc[split_idx:]
        else:
            train_df = df
            oos_df = pd.DataFrame()
        
        try:
            if use_walk_forward and len(train_df) > train_period + test_period:
                # Walk-forward analysis
                return self._walk_forward_backtest(
                    train_df, entry_rule, exit_rule, train_period, test_period
                )
            else:
                # Standard backtest on training data
                result = self._run_single_backtest(train_df, entry_rule, exit_rule)
                
                # Add out-of-sample results if available
                if not oos_df.empty:
                    oos_result = self._run_single_backtest(oos_df, entry_rule, exit_rule)
                    result['out_of_sample'] = oos_result
                    result['train_oos_consistency'] = self._check_train_oos_consistency(result, oos_result)
                
                return result
        except Exception as e:
            logger.exception(f"Error in backtest: {e}")
            return {'error': str(e)}
    
    def _run_single_backtest(self, df: pd.DataFrame, entry_rule: Callable, 
                            exit_rule: Optional[Callable]) -> Dict:
        """Run a single backtest on given data"""
        # Generate signals
        entries = entry_rule(df)
        exits = exit_rule(df) if exit_rule else pd.Series(False, index=df.index)
        
        # Run backtest with realistic Indian market costs
        pf = vbt.Portfolio.from_signals(
            df['Close'],
            entries=entries,
            exits=exits,
            init_cash=self.initial_capital,
            fees=self.commission,
            freq='D',
        )
        
        # Calculate metrics
        total_return = pf.total_return()
        sharpe = pf.sharpe_ratio()
        max_dd = pf.max_drawdown()
        win_rate = pf.trades.win_rate()
        profit_factor = pf.trades.profit_factor()
        
        # CAGR
        years = len(df) / 252
        cagr = ((1 + total_return) ** (1 / years) - 1) if years > 0 else 0
        
        return {
            'total_return': round(total_return * 100, 2),
            'cagr': round(cagr * 100, 2),
            'sharpe_ratio': round(sharpe, 2),
            'max_drawdown': round(max_dd * 100, 2),
            'win_rate': round(win_rate * 100, 2),
            'profit_factor': round(profit_factor, 2),
            'total_trades': len(pf.trades.records),
            'final_value': round(pf.value().iloc[-1], 2)
        }
    
    def _walk_forward_backtest(self, df: pd.DataFrame, entry_rule: Callable,
                              exit_rule: Optional[Callable],
                              train_period: int, test_period: int) -> Dict:
        """Run walk-forward backtest (train on period, test on next period, roll forward)"""
        results = []
        start_idx = 0
        
        while start_idx + train_period + test_period <= len(df):
            # Split into train and test
            test_df = df.iloc[start_idx + train_period:start_idx + train_period + test_period]
            
            # Run backtest on test period (using rules trained on train period)
            test_result = self._run_single_backtest(test_df, entry_rule, exit_rule)
            test_result['period_start'] = test_df.index[0]
            test_result['period_end'] = test_df.index[-1]
            results.append(test_result)
            
            # Roll forward by test_period
            start_idx += test_period
        
        if not results:
            return {'error': 'Insufficient data for walk-forward analysis'}
        
        # Aggregate results
        avg_return = np.mean([r['total_return'] for r in results])
        avg_sharpe = np.mean([r['sharpe_ratio'] for r in results if not pd.isna(r['sharpe_ratio'])])
        avg_win_rate = np.mean([r['win_rate'] for r in results])
        max_dd = max([r['max_drawdown'] for r in results])
        total_trades = sum([r['total_trades'] for r in results])
        
        return {
            'method': 'walk_forward',
            'num_periods': len(results),
            'avg_total_return': round(avg_return, 2),
            'avg_sharpe_ratio': round(avg_sharpe, 2),
            'avg_win_rate': round(avg_win_rate, 2),
            'max_drawdown': round(max_dd, 2),
            'total_trades': total_trades,
            'period_results': results
        }
    
    def _check_train_oos_consistency(self, train_result: Dict, oos_result: Dict) -> Dict:
        """Check consistency between training and out-of-sample results"""
        train_sharpe = train_result.get('sharpe_ratio', 0)
        oos_sharpe = oos_result.get('sharpe_ratio', 0)
        
        train_win_rate = train_result.get('win_rate', 0)
        oos_win_rate = oos_result.get('win_rate', 0)
        
        # Check if OOS performance degraded significantly
        sharpe_degradation = (train_sharpe - oos_sharpe) / abs(train_sharpe) if train_sharpe != 0 else 0
        win_rate_degradation = (train_win_rate - oos_win_rate) / train_win_rate if train_win_rate > 0 else 0
        
        is_consistent = sharpe_degradation < 0.5 and win_rate_degradation < 0.3
        
        return {
            'is_consistent': is_consistent,
            'sharpe_degradation_pct': round(sharpe_degradation * 100, 2),
            'win_rate_degradation_pct': round(win_rate_degradation * 100, 2),
            'warning': 'Significant degradation in OOS performance - possible overfitting' if not is_consistent else None
        }
    
    def create_simple_rule(self, indicator: str, condition: str, value: float):
        """Create a simple rule function - NO LOOKAHEAD BIAS"""
        def rule(df: pd.DataFrame) -> pd.Series:
            if indicator == 'RSI':
                rsi = ta.rsi(df['Close'], length=14).shift(1)
                if condition == '>':
                    return rsi > value
                elif condition == '<':
                    return rsi < value
            elif indicator == 'SMA':
                sma = df['Close'].rolling(20).mean().shift(1)
                if condition == '>':
                    return df['Close'] > sma
                elif condition == '<':
                    return df['Close'] < sma
            return pd.Series(False, index=df.index)
        return rule


class OptionStrategyGenerator:
    """Generate option trading strategies from option chain data + technical analysis"""
    
    def __init__(self):
        self.strategies = []
    
    def _get_asset_term(self, symbol: str) -> str:
        """Get appropriate term for asset (stock/index/asset) based on symbol"""
        if symbol.startswith('^'):
            return 'index'
        return 'stock'
    
    def analyze_and_generate(self, option_data: Dict, current_price: float, 
                            symbol: str, df: Optional[pd.DataFrame] = None,
                            tech_signals: Optional[Dict] = None) -> List[Dict]:
        """Analyze option chain + technical indicators and generate trading strategies"""
        if not option_data:
            return []
        
        strategies = []
        records = option_data.get('records', {})
        data = records.get('data', [])
        
        if not data:
            return []
        
        # Extract key metrics from options
        options_metrics = self._extract_options_metrics(data, current_price)
        
        # Extract technical indicators if available
        tech_metrics = {}
        if df is not None and not df.empty:
            tech_metrics = self._extract_technical_metrics(df, current_price)
        
        # Combine metrics
        all_metrics = {**options_metrics, **tech_metrics}
        all_metrics['tech_signals'] = tech_signals or {}
        
        # Generate strategies based on combined analysis
        # Always try to generate at least some strategies
        
        bullish_signals = self._count_bullish_signals(all_metrics)
        bearish_signals = self._count_bearish_signals(all_metrics)
        
        # Volatility strategies (less strict condition)
        if all_metrics.get('iv_rank', 0) > 0.6 or all_metrics.get('bb_squeeze', False):
            try:
                strategies.extend(self._generate_volatility_strategies(
                    data, current_price, symbol, all_metrics
                ))
            except Exception as e:
                logger.warning(f"Error generating volatility strategies: {e}")
        
        # Bullish strategies (less strict - require only 1 signal)
        if bullish_signals >= 1:
            try:
                strategies.extend(self._generate_bullish_strategies(
                    data, current_price, symbol, all_metrics
                ))
            except Exception as e:
                logger.warning(f"Error generating bullish strategies: {e}")
        
        # Bearish strategies (less strict - require only 1 signal)
        if bearish_signals >= 1:
            try:
                strategies.extend(self._generate_bearish_strategies(
                    data, current_price, symbol, all_metrics
                ))
            except Exception as e:
                logger.warning(f"Error generating bearish strategies: {e}")
        
        # Neutral strategies (always try)
        try:
            neutral_strats = self._generate_neutral_strategies(
                data, current_price, symbol, all_metrics
            )
            if neutral_strats:
                strategies.extend(neutral_strats)
        except Exception as e:
            logger.warning(f"Error generating neutral strategies: {e}")
        
        # Income strategies (always try)
        try:
            income_strats = self._generate_income_strategies(
            data, current_price, symbol, all_metrics
            )
            if income_strats:
                strategies.extend(income_strats)
        except Exception as e:
            logger.warning(f"Error generating income strategies: {e}")
        
        # Protective strategies (always try if bullish)
        if bullish_signals >= 0:  # Always try protective strategies
            try:
                protective_strats = self._generate_protective_strategies(
                    data, current_price, symbol, all_metrics
                )
                if protective_strats:
                    strategies.extend(protective_strats)
            except Exception as e:
                logger.warning(f"Error generating protective strategies: {e}")
        
        # FALLBACK: If no strategies generated, create at least one basic strategy
        if not strategies:
            logger.warning(f"No strategies generated for {symbol}, creating fallback strategy")
            strategies.extend(self._generate_fallback_strategies(
                data, current_price, symbol, all_metrics
            ))
        
        # Calculate recommendation score (combination of confidence, risk/reward, and expected return)
        for strategy in strategies:
            # Safely get and convert values
            confidence = strategy.get('confidence_score', 0) or 0
            risk_reward = strategy.get('risk_reward', 0) or 0
            expected_return = strategy.get('expected_return', 0) or 0
            
            # Ensure values are numeric
            try:
                confidence = float(confidence) if confidence else 0.0
                risk_reward = float(risk_reward) if risk_reward else 0.0
                expected_return = float(expected_return) if expected_return else 0.0
            except (ValueError, TypeError):
                confidence = 0.0
                risk_reward = 0.0
                expected_return = 0.0
            
            # Recommendation score: weighted combination
            # Higher confidence + better risk/reward + positive expected return = better recommendation
            rr_component = min(risk_reward / 3.0, 1.0) if risk_reward > 0 else 0.0
            er_component = max(min(expected_return, 1.0), -1.0) if expected_return else 0.0
            
            recommendation_score = (
                confidence * 0.4 +  # 40% weight on confidence
                rr_component * 0.3 +  # 30% weight on risk/reward (cap at 3:1)
                er_component * 0.3  # 30% weight on expected return
            )
            strategy['recommendation_score'] = max(0.0, min(1.0, recommendation_score))  # Clamp to 0-1
            
            # Add recommendation level
            if recommendation_score >= 0.7:
                strategy['recommendation'] = 'STRONG BUY'
                strategy['recommendation_color'] = 'success'
            elif recommendation_score >= 0.5:
                strategy['recommendation'] = 'BUY'
                strategy['recommendation_color'] = 'success'
            elif recommendation_score >= 0.3:
                strategy['recommendation'] = 'MODERATE'
                strategy['recommendation_color'] = 'warning'
            else:
                strategy['recommendation'] = 'WEAK'
                strategy['recommendation_color'] = 'error'
        
        # Sort by recommendation score (best first)
        strategies.sort(key=lambda x: x.get('recommendation_score', 0), reverse=True)
        
        # Mark the best strategy
        if strategies:
            strategies[0]['is_best'] = True
        
        return strategies[:10]  # Return top 10 strategies
    
    def _extract_options_metrics(self, data: List[Dict], current_price: float) -> Dict:
        """Extract key metrics from option chain"""
        total_call_oi = 0
        total_put_oi = 0
        total_call_volume = 0
        total_put_volume = 0
        ivs = []
        strikes = []
        
        for item in data:
            strike = item.get('strikePrice', 0)
            strikes.append(strike)
            
            ce = item.get('CE', {})
            pe = item.get('PE', {})
            
            if ce:
                total_call_oi += ce.get('openInterest', 0)
                total_call_volume += ce.get('totalTradedVolume', 0)
                iv = ce.get('impliedVolatility', 0)
                if iv and iv > 0:
                    ivs.append(iv)
            
            if pe:
                total_put_oi += pe.get('openInterest', 0)
                total_put_volume += pe.get('totalTradedVolume', 0)
                iv = pe.get('impliedVolatility', 0)
                if iv and iv > 0:
                    ivs.append(iv)
        
        # Calculate metrics
        pcr = total_put_oi / total_call_oi if total_call_oi > 0 else 1.0
        avg_iv = sum(ivs) / len(ivs) if ivs else 0.3
        iv_rank = min(avg_iv / 0.5, 1.0) if avg_iv > 0 else 0.5
        
        # Find ATM strike
        atm_strike = min(strikes, key=lambda x: abs(x - current_price)) if strikes else current_price
        
        # Find max OI strikes
        max_oi_strikes = self._find_max_oi_strikes(data)
        
        return {
            'pcr': pcr,
            'avg_iv': avg_iv,
            'iv_rank': iv_rank,
            'atm_strike': atm_strike,
            'max_oi_strikes': max_oi_strikes,
            'total_call_oi': total_call_oi,
            'total_put_oi': total_put_oi,
            'current_price': current_price
        }
    
    def _extract_technical_metrics(self, df: pd.DataFrame, current_price: float) -> Dict:
        """Extract technical indicator metrics"""
        metrics = {}
        
        if df.empty or len(df) < 50:
            return metrics
        
        latest = df.iloc[-1]
        prev = df.iloc[-2] if len(df) > 1 else latest
        
        # Calculate indicators
        df['SMA_20'] = ta.sma(df['Close'], length=20)
        df['SMA_50'] = ta.sma(df['Close'], length=50)
        df['RSI'] = ta.rsi(df['Close'], length=14)
        
        # MACD
        macd_data = ta.macd(df['Close'])
        if isinstance(macd_data, pd.DataFrame):
            df['MACD'] = macd_data.get('MACD_12_26_9', pd.Series(index=df.index))
            df['MACD_signal'] = macd_data.get('MACDs_12_26_9', pd.Series(index=df.index))
        
        # Bollinger Bands
        bb_data = ta.bbands(df['Close'], length=20)
        if isinstance(bb_data, pd.DataFrame):
            df['BB_upper'] = bb_data.get('BBU_20_2.0', pd.Series(index=df.index))
            df['BB_middle'] = bb_data.get('BBM_20_2.0', pd.Series(index=df.index))
            df['BB_lower'] = bb_data.get('BBL_20_2.0', pd.Series(index=df.index))
        
        df['Volume_MA'] = df['Volume'].rolling(20).mean().shift(1)
        
        metrics['sma_20'] = latest.get('SMA_20', current_price) if not pd.isna(latest.get('SMA_20', pd.NA)) else current_price
        metrics['sma_50'] = latest.get('SMA_50', current_price) if not pd.isna(latest.get('SMA_50', pd.NA)) else current_price
        metrics['rsi'] = latest.get('RSI', 50) if not pd.isna(latest.get('RSI', pd.NA)) else 50
        metrics['macd'] = latest.get('MACD', 0) if not pd.isna(latest.get('MACD', pd.NA)) else 0
        metrics['macd_signal'] = latest.get('MACD_signal', 0) if not pd.isna(latest.get('MACD_signal', pd.NA)) else 0
        metrics['bb_upper'] = latest.get('BB_upper', current_price) if not pd.isna(latest.get('BB_upper', pd.NA)) else current_price
        metrics['bb_lower'] = latest.get('BB_lower', current_price) if not pd.isna(latest.get('BB_lower', pd.NA)) else current_price
        metrics['bb_middle'] = latest.get('BB_middle', current_price) if not pd.isna(latest.get('BB_middle', pd.NA)) else current_price
        metrics['volume_ma'] = latest.get('Volume_MA', 0) if not pd.isna(latest.get('Volume_MA', pd.NA)) else 0
        metrics['volume'] = latest.get('Volume', 0)
        
        metrics['price_vs_sma20'] = (current_price - metrics['sma_20']) / metrics['sma_20'] if metrics['sma_20'] > 0 else 0
        metrics['price_vs_sma50'] = (current_price - metrics['sma_50']) / metrics['sma_50'] if metrics['sma_50'] > 0 else 0
        metrics['sma_trend'] = 'bullish' if metrics['sma_20'] > metrics['sma_50'] else 'bearish'
        metrics['macd_bullish'] = metrics['macd'] > metrics['macd_signal']
        metrics['macd_crossover'] = (metrics['macd'] > metrics['macd_signal'] and 
                                     prev.get('MACD', 0) <= prev.get('MACD_signal', 0)) if len(df) > 1 else False
        metrics['rsi_oversold'] = metrics['rsi'] < 30
        metrics['rsi_overbought'] = metrics['rsi'] > 70
        metrics['bb_squeeze'] = False
        metrics['breakout'] = False
        metrics['volume_surge'] = False
        
        if metrics['bb_upper'] > metrics['bb_lower']:
            bb_width = (metrics['bb_upper'] - metrics['bb_lower']) / metrics['bb_middle']
            avg_width = ((df['BB_upper'] - df['BB_lower']) / df['BB_middle']).rolling(20).mean().shift(1).iloc[-1] if len(df) >= 20 else bb_width
            metrics['bb_squeeze'] = bb_width < avg_width * 0.8 if not pd.isna(avg_width) else False
            
            if current_price > metrics['bb_upper']:
                metrics['breakout'] = True
                metrics['breakout_direction'] = 'up'
            elif current_price < metrics['bb_lower']:
                metrics['breakout'] = True
                metrics['breakout_direction'] = 'down'
        
        if metrics['volume_ma'] > 0:
            volume_ratio = metrics['volume'] / metrics['volume_ma']
            metrics['volume_ratio'] = volume_ratio
            metrics['volume_surge'] = volume_ratio > 2.0
        
        if len(df) >= 20:
            high_20 = df['High'].rolling(20).max().shift(1).iloc[-1]
            if current_price > high_20 and metrics.get('volume_surge', False):
                metrics['breakout'] = True
                metrics['breakout_direction'] = 'up'
                metrics['breakout_level'] = high_20
        
        return metrics
    
    def _count_bullish_signals(self, metrics: Dict) -> int:
        """Count bullish confirmation signals"""
        count = 0
        if metrics.get('pcr', 1.0) < 0.8:
            count += 1
        if metrics.get('rsi_oversold', False) or (40 < metrics.get('rsi', 50) < 60):
            count += 1
        if metrics.get('macd_bullish', False) or metrics.get('macd_crossover', False):
            count += 1
        if metrics.get('sma_trend') == 'bullish':
            count += 1
        if metrics.get('breakout_direction') == 'up':
            count += 1
        if metrics.get('price_vs_sma20', 0) > 0:
            count += 1
        return count
    
    def _count_bearish_signals(self, metrics: Dict) -> int:
        """Count bearish confirmation signals"""
        count = 0
        if metrics.get('pcr', 1.0) > 1.2:
            count += 1
        if metrics.get('rsi_overbought', False):
            count += 1
        if not metrics.get('macd_bullish', True):
            count += 1
        if metrics.get('sma_trend') == 'bearish':
            count += 1
        if metrics.get('breakout_direction') == 'down':
            count += 1
        if metrics.get('price_vs_sma20', 0) < 0:
            count += 1
        return count
    
    def _find_max_oi_strikes(self, data: List[Dict]) -> Dict:
        """Find strikes with maximum OI"""
        max_call_oi = 0
        max_put_oi = 0
        max_call_strike = None
        max_put_strike = None
        
        for item in data:
            strike = item.get('strikePrice', 0)
            ce = item.get('CE', {})
            pe = item.get('PE', {})
            
            if ce:
                ce_oi = ce.get('openInterest', 0)
                if ce_oi > max_call_oi:
                    max_call_oi = ce_oi
                    max_call_strike = strike
            
            if pe:
                pe_oi = pe.get('openInterest', 0)
                if pe_oi > max_put_oi:
                    max_put_oi = pe_oi
                    max_put_strike = strike
        
        return {
            'call': max_call_strike,
            'put': max_put_strike,
            'call_oi': max_call_oi,
            'put_oi': max_put_oi
        }
    
    def _get_option_price(self, data: List[Dict], strike: float, option_type: str) -> Optional[float]:
        """Get option price for a given strike"""
        for item in data:
            item_strike = item.get('strikePrice')
            # Handle float comparison with tolerance
            if item_strike is not None and abs(float(item_strike) - float(strike)) < 0.01:
                option = item.get('CE' if option_type == 'CALL' else 'PE', {})
                if not option:
                    continue
                # Try multiple price fields in order of preference
                ltp = (option.get('lastPrice') or 
                      option.get('bidprice') or 
                      option.get('bidPrice') or
                      option.get('askPrice') or
                      option.get('askprice') or
                      0)
                try:
                    price = float(ltp) if ltp else 0.0
                    if price > 0:
                        return price
                except (ValueError, TypeError):
                    continue
        return None
    
    def _generate_explanation(self, strategy_name: str, metrics: Dict, 
                             entry_details: str, symbol: str = '') -> str:
        """Generate detailed explanation of why this strategy was recommended"""
        # Get appropriate asset term
        asset_term = self._get_asset_term(symbol)
        asset_capitalized = asset_term.capitalize()
        
        explanation_parts = []
        explanation_parts.append(f"🔍 WHY THIS STRATEGY WAS RECOMMENDED:\n")
        explanation_parts.append("=" * 70 + "\n\n")
        explanation_parts.append("📊 TECHNICAL INDICATORS ANALYSIS:\n")
        
        rsi = metrics.get('rsi', 50)
        explanation_parts.append(f"   • RSI (Relative Strength Index): {rsi:.1f}")
        if rsi < 30:
            explanation_parts.append(f"     → OVERSOLD (Below 30) - {asset_capitalized} has fallen too much, potential bounce")
        elif rsi > 70:
            explanation_parts.append(f"     → OVERBOUGHT (Above 70) - {asset_capitalized} has risen too much, potential pullback")
        explanation_parts.append("")
        
        macd = metrics.get('macd', 0)
        macd_signal = metrics.get('macd_signal', 0)
        macd_bullish = metrics.get('macd_bullish', False)
        explanation_parts.append(f"   • MACD: {macd:.2f} | Signal Line: {macd_signal:.2f}")
        if macd_bullish:
            explanation_parts.append(f"     → BULLISH - MACD above signal line indicates upward momentum")
        else:
            explanation_parts.append(f"     → BEARISH - MACD below signal line indicates downward momentum")
        explanation_parts.append("")
        
        explanation_parts.append("📈 OPTIONS MARKET ANALYSIS:\n")
        pcr = metrics.get('pcr', 1.0)
        explanation_parts.append(f"   • Put-Call Ratio (PCR): {pcr:.2f}")
        if pcr < 0.8:
            explanation_parts.append(f"     → BULLISH - More call options than puts")
        elif pcr > 1.2:
            explanation_parts.append(f"     → BEARISH - More put options than calls")
        explanation_parts.append("")
        
        explanation_parts.append("💡 STRATEGY RATIONALE:\n")
        explanation_parts.append(f"   Based on the analysis above, this strategy was selected.\n")
        explanation_parts.append("📋 ENTRY DETAILS:\n")
        explanation_parts.append(f"   {entry_details}\n\n")
        
        # Add when to use this strategy
        explanation_parts.append("⏰ WHEN TO USE THIS STRATEGY:\n")
        if "Straddle" in strategy_name:
            explanation_parts.append("   • Use when expecting a BIG move but unsure of direction")
            explanation_parts.append("   • Best when IV is high (above 70th percentile)")
            explanation_parts.append("   • Ideal before earnings, major news, or events")
            explanation_parts.append("   • Exit: Close when you've captured 50% of max profit OR if IV drops significantly\n")
        elif "Spread" in strategy_name:
            if "Bull" in strategy_name:
                explanation_parts.append("   • Use when you're BULLISH but want LIMITED RISK")
                explanation_parts.append(f"   • Best when {asset_term} is near support or showing bullish momentum")
                explanation_parts.append("   • Ideal when you expect moderate upward movement")
                explanation_parts.append(f"   • Exit: Close when {asset_term} reaches upper strike OR at 50% profit\n")
            elif "Bear" in strategy_name:
                explanation_parts.append("   • Use when you're BEARISH but want LIMITED RISK")
                explanation_parts.append(f"   • Best when {asset_term} is near resistance or showing bearish momentum")
                explanation_parts.append("   • Ideal when you expect moderate downward movement")
                explanation_parts.append(f"   • Exit: Close when {asset_term} reaches lower strike OR at 50% profit\n")
        elif "Protective" in strategy_name or "Put" in strategy_name:
            explanation_parts.append("   • Use to PROTECT existing long positions")
            explanation_parts.append("   • Best as insurance against unexpected downturns")
            explanation_parts.append("   • Ideal when you want to limit downside while keeping upside")
            explanation_parts.append(f"   • Exit: Hold until expiration or close if {asset_term} moves significantly up\n")
        
        # Add risk management tips
        explanation_parts.append("⚠️ RISK MANAGEMENT TIPS:\n")
        explanation_parts.append("   • Never risk more than 2-5% of your portfolio on a single trade")
        explanation_parts.append("   • Set stop-loss at 50% of max loss to protect capital")
        explanation_parts.append("   • Take profits at 50-70% of max profit (don't be greedy)")
        explanation_parts.append("   • Monitor position daily and adjust if market conditions change")
        explanation_parts.append("   • Close position if it moves against you by more than 30%\n")
        
        return "\n".join(explanation_parts)
    
    def _generate_volatility_strategies(self, data: List[Dict], current_price: float,
                                       symbol: str, metrics: Dict) -> List[Dict]:
        """Generate volatility strategies (Straddle, Strangle)"""
        strategies = []
        atm = metrics.get('atm_strike', current_price)
        strikes = [item.get('strikePrice') for item in data if item.get('strikePrice')]
        
        if not strikes:
            return strategies
        
        # Find closest strike to ATM
        if atm not in strikes:
            atm = min(strikes, key=lambda x: abs(x - atm))
        
        call_price = self._get_option_price(data, atm, 'CALL')
        put_price = self._get_option_price(data, atm, 'PUT')
        
        if call_price and put_price and call_price > 0 and put_price > 0:
            total_cost = call_price + put_price
            max_loss = total_cost
            max_profit = current_price * 0.2 - total_cost
            breakeven_up = atm + total_cost
            breakeven_down = atm - total_cost
            
            entry_details = f"Buy {atm:.0f} Call @ ₹{call_price:.2f} AND Buy {atm:.0f} Put @ ₹{put_price:.2f} (Total Cost: ₹{total_cost:.2f})"
            explanation = self._generate_explanation("Long Straddle", metrics, entry_details, symbol)
            
            confidence = 0.5
            if metrics.get('iv_rank', 0) > 0.7:
                confidence += 0.2
            if metrics.get('bb_squeeze', False):
                confidence += 0.2
            
            strategies.append({
                'strategy': 'Long Straddle',
                'type': 'Volatility',
                'direction': 'Neutral',
                'description': f'Buy {atm:.0f} Call + Put. Profit if asset moves significantly in either direction.',
                'entry': entry_details,
                'total_cost': total_cost,
                'max_loss': max_loss,
                'max_profit': max_profit,
                'breakeven_up': breakeven_up,
                'breakeven_down': breakeven_down,
                'risk_reward': max_profit / max_loss if max_loss > 0 else 0,
                'expected_return': (max_profit * 0.3 - max_loss * 0.7) / max_loss if max_loss > 0 else 0,
                'suitability': 'High IV, expecting big move',
                'time_decay': 'High (Theta negative)',
                'iv_impact': 'Positive (Vega positive)',
                'explanation': explanation,
                'confidence_score': confidence
            })
        
        return strategies
    
    def _generate_bullish_strategies(self, data: List[Dict], current_price: float,
                                    symbol: str, metrics: Dict) -> List[Dict]:
        """Generate bullish strategies"""
        strategies = []
        atm = metrics.get('atm_strike', current_price)
        strikes = [item.get('strikePrice') for item in data if item.get('strikePrice')]
        
        if not strikes or len(strikes) < 2:
            return strategies
        
        lower_strike = atm
        upper_strike = min([s for s in strikes if s > atm and s <= atm * 1.1], default=None)
        
        if not upper_strike:
            # Fallback: use next available strike
            upper_strike = min([s for s in strikes if s > atm], default=None)
        
        if not upper_strike:
            return strategies
        
        lower_call = self._get_option_price(data, lower_strike, 'CALL')
        upper_call = self._get_option_price(data, upper_strike, 'CALL')
        
        if lower_call and upper_call and lower_call > 0 and upper_call > 0:
            # Validate: Lower strike call should cost more than upper strike call
            if lower_call <= upper_call:
                # Invalid spread - skip this strategy
                return strategies
            
            net_debit = lower_call - upper_call
            max_profit = (upper_strike - lower_strike) - net_debit
            max_loss = net_debit
            
            # Ensure max_profit is positive (valid spread)
            if max_profit <= 0 or net_debit <= 0:
                return strategies
            
            entry_details = f"Buy {lower_strike:.0f} Call @ ₹{lower_call:.2f} AND Sell {upper_strike:.0f} Call @ ₹{upper_call:.2f} (Net Debit: ₹{net_debit:.2f})"
            explanation = self._generate_explanation("Bull Call Spread", metrics, entry_details, symbol)
            
            bullish_count = self._count_bullish_signals(metrics)
            confidence = 0.3 + (bullish_count * 0.1)
            
            strategies.append({
                'strategy': 'Bull Call Spread',
                'type': 'Spread',
                'direction': 'Bullish',
                'description': f'Buy {lower_strike} Call, Sell {upper_strike} Call. Limited risk, limited reward.',
                'entry': entry_details,
                'total_cost': net_debit,
                'max_loss': max_loss,
                'max_profit': max_profit,
                'breakeven': lower_strike + net_debit,
                'risk_reward': max_profit / max_loss if max_loss > 0 else 0,
                'expected_return': (max_profit * 0.6 - max_loss * 0.4) / max_loss if max_loss > 0 else 0,
                'suitability': 'Bullish outlook, limited capital',
                'time_decay': 'Mixed (depends on strikes)',
                'iv_impact': 'Negative (Vega negative)',
                'explanation': explanation,
                'confidence_score': confidence
            })
        
        return strategies
    
    def _generate_bearish_strategies(self, data: List[Dict], current_price: float,
                                    symbol: str, metrics: Dict) -> List[Dict]:
        """Generate bearish strategies"""
        strategies = []
        atm = metrics.get('atm_strike', current_price)
        strikes = [item.get('strikePrice') for item in data if item.get('strikePrice')]
        
        if not strikes or len(strikes) < 2:
            return strategies
        
        upper_strike = atm
        lower_strike = max([s for s in strikes if s < atm and s >= atm * 0.9], default=None)
        
        if not lower_strike:
            # Fallback: use previous available strike
            lower_strike = max([s for s in strikes if s < atm], default=None)
        
        if not lower_strike:
            return strategies
        
        upper_put = self._get_option_price(data, upper_strike, 'PUT')
        lower_put = self._get_option_price(data, lower_strike, 'PUT')
        
        if upper_put and lower_put and upper_put > 0 and lower_put > 0:
            # Validate: Upper strike put should cost more than lower strike put
            if upper_put <= lower_put:
                # Invalid spread - skip this strategy
                return strategies
            
            net_debit = upper_put - lower_put
            max_profit = (upper_strike - lower_strike) - net_debit
            max_loss = net_debit
            
            # Ensure max_profit is positive (valid spread)
            if max_profit <= 0 or net_debit <= 0:
                return strategies
            
            entry_details = f"Buy {upper_strike:.0f} Put @ ₹{upper_put:.2f} AND Sell {lower_strike:.0f} Put @ ₹{lower_put:.2f} (Net Debit: ₹{net_debit:.2f})"
            explanation = self._generate_explanation("Bear Put Spread", metrics, entry_details, symbol)
            
            bearish_count = self._count_bearish_signals(metrics)
            confidence = 0.3 + (bearish_count * 0.1)
            
            strategies.append({
                'strategy': 'Bear Put Spread',
                'type': 'Spread',
                'direction': 'Bearish',
                'description': f'Buy {upper_strike} Put, Sell {lower_strike} Put. Limited risk, limited reward.',
                'entry': entry_details,
                'total_cost': net_debit,
                'max_loss': max_loss,
                'max_profit': max_profit,
                'breakeven': upper_strike - net_debit,
                'risk_reward': max_profit / max_loss if max_loss > 0 else 0,
                'expected_return': (max_profit * 0.6 - max_loss * 0.4) / max_loss if max_loss > 0 else 0,
                'suitability': 'Bearish outlook, limited capital',
                'time_decay': 'Mixed (depends on strikes)',
                'iv_impact': 'Negative (Vega negative)',
                'explanation': explanation,
                'confidence_score': confidence
            })
        
        return strategies
    
    def _generate_neutral_strategies(self, data: List[Dict], current_price: float,
                                    symbol: str, metrics: Dict) -> List[Dict]:
        """Generate neutral strategies (Iron Condor, Butterfly)"""
        return []
    
    def _generate_income_strategies(self, data: List[Dict], current_price: float,
                                   symbol: str, metrics: Dict) -> List[Dict]:
        """Generate income strategies"""
        return []
    
    def _generate_protective_strategies(self, data: List[Dict], current_price: float,
                                       symbol: str, metrics: Dict) -> List[Dict]:
        """Generate protective strategies"""
        strategies = []
        atm = metrics.get('atm_strike', current_price)
        strikes = [item.get('strikePrice') for item in data if item.get('strikePrice')]
        
        if not strikes:
            return strategies
        
        put_strike = atm * 0.95
        nearest_put = max([s for s in strikes if s <= put_strike], default=None)
        
        if nearest_put:
            put_price = self._get_option_price(data, nearest_put, 'PUT')
            
            if put_price and put_price > 0:
                # Check if symbol is an index
                is_index = symbol.startswith('^')
                
                # Get index name for display
                if is_index:
                    index_name_map = {
                        '^NSEBANK': 'BANKNIFTY',
                        '^NSEI': 'NIFTY',
                        '^NSE500': 'NIFTY 500',
                        '^CNXIT': 'NIFTY IT',
                        '^CNXPHARMA': 'NIFTY PHARMA',
                        '^CNXFMCG': 'NIFTY FMCG',
                        '^CNXAUTO': 'NIFTY AUTO',
                        '^CNXMETAL': 'NIFTY METAL',
                        '^CNXENERGY': 'NIFTY ENERGY',
                        '^CNXREALTY': 'NIFTY REALTY',
                        '^BSESN': 'SENSEX'
                    }
                    index_display = index_name_map.get(symbol, symbol.replace('^', ''))
                    entry_details = f"Own {index_display} Futures/ETF @ ₹{current_price:.2f} AND Buy {nearest_put:.0f} Put @ ₹{put_price:.2f} (Put Cost: ₹{put_price:.2f})"
                    description = f'Own {index_display} Futures/ETF, Buy {nearest_put:.0f} Put. Protect downside, keep upside.'
                else:
                    entry_details = f"Own {symbol} @ ₹{current_price:.2f} AND Buy {nearest_put:.0f} Put @ ₹{put_price:.2f} (Put Cost: ₹{put_price:.2f})"
                    description = f'Own {symbol}, Buy {nearest_put:.0f} Put. Protect downside, keep upside.'
                
                explanation = self._generate_explanation("Protective Put", metrics, entry_details, symbol)
                
                max_loss_val = (current_price - nearest_put) + put_price
                strategies.append({
                    'strategy': 'Protective Put',
                    'type': 'Protection',
                    'direction': 'Bullish with Protection',
                    'description': description,
                    'entry': entry_details,
                    'total_cost': current_price + put_price,
                    'max_loss': max_loss_val,
                    'max_profit': current_price * 0.2,  # Estimate for display
                    'breakeven': current_price + put_price,
                    'risk_reward': 2.0,  # Estimate
                    'expected_return': 0.1,
                    'suitability': 'Bullish but want downside protection',
                    'time_decay': 'Negative (Theta negative on put)',
                    'iv_impact': 'Positive (Vega positive on put)',
                    'explanation': explanation,
                    'confidence_score': 0.5
                })
        
        return strategies
    
    def _generate_fallback_strategies(self, data: List[Dict], current_price: float,
                                     symbol: str, metrics: Dict) -> List[Dict]:
        """Generate fallback strategies when no other strategies are available"""
        strategies = []
        atm = metrics.get('atm_strike', current_price)
        strikes = [item.get('strikePrice') for item in data if item.get('strikePrice')]
        
        if not strikes:
            return strategies
        
        # Try to generate a simple Long Call strategy
        call_strike = min([s for s in strikes if s >= atm], default=atm)
        call_price = self._get_option_price(data, call_strike, 'CALL')
        
        if call_price and call_price > 0:
            entry_details = f"Buy {call_strike:.0f} Call @ ₹{call_price:.2f} (Premium: ₹{call_price:.2f})"
            explanation = self._generate_explanation("Long Call", metrics, entry_details, symbol)
            
            max_loss = call_price
            max_profit = (current_price * 0.15) - call_price  # Estimate 15% move
            risk_reward = max_profit / max_loss if max_loss > 0 else 0
            
            strategies.append({
                'strategy': 'Long Call',
                'type': 'Directional',
                'direction': 'Bullish',
                'description': f'Buy {call_strike} Call. Simple bullish strategy with limited risk.',
                'entry': entry_details,
                'total_cost': call_price,
                'max_loss': max_loss,
                'max_profit': max_profit,
                'breakeven': call_strike + call_price,
                'risk_reward': risk_reward,
                'expected_return': (max_profit * 0.5 - max_loss * 0.5) / max_loss if max_loss > 0 else 0,
                'suitability': 'Bullish outlook, limited capital',
                'time_decay': 'Negative (Theta negative)',
                'iv_impact': 'Positive (Vega positive)',
                'explanation': explanation,
                'confidence_score': 0.4  # Lower confidence for fallback
            })
        
        # Try to generate a simple Long Put strategy
        put_strike = max([s for s in strikes if s <= atm], default=atm * 0.95)
        put_price = self._get_option_price(data, put_strike, 'PUT')
        
        if put_price and put_price > 0:
            entry_details = f"Buy {put_strike:.0f} Put @ ₹{put_price:.2f} (Premium: ₹{put_price:.2f})"
            explanation = self._generate_explanation("Long Put", metrics, entry_details, symbol)
            
            max_loss = put_price
            max_profit = (current_price * 0.15) - put_price  # Estimate 15% move
            risk_reward = max_profit / max_loss if max_loss > 0 else 0
            
            strategies.append({
                'strategy': 'Long Put',
                'type': 'Directional',
                'direction': 'Bearish',
                'description': f'Buy {put_strike} Put. Simple bearish strategy with limited risk.',
                'entry': entry_details,
                'total_cost': put_price,
                'max_loss': max_loss,
                'max_profit': max_profit,
                'breakeven': put_strike - put_price,
                'risk_reward': risk_reward,
                'expected_return': (max_profit * 0.5 - max_loss * 0.5) / max_loss if max_loss > 0 else 0,
                'suitability': 'Bearish outlook, limited capital',
                'time_decay': 'Negative (Theta negative)',
                'iv_impact': 'Positive (Vega positive)',
                'explanation': explanation,
                'confidence_score': 0.4  # Lower confidence for fallback
                })
        
        return strategies
