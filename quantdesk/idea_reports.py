"""
Idea Report Generation Module
Creates structured, professional reports for trade ideas with charts and comparisons
"""
import logging
from typing import Dict, List, Optional, Any
from datetime import datetime
import warnings


logger = logging.getLogger(__name__)
warnings.filterwarnings('ignore', category=RuntimeWarning)


class IdeaReportGenerator:
    """Generate structured trade idea reports"""
    
    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        
    def generate_idea_report(self, idea: Dict, additional_data: Optional[Dict] = None) -> Dict[str, Any]:
        """
        Generate comprehensive trade idea report
        
        Args:
            idea: Trade idea dictionary
            additional_data: Optional additional data (fundamentals, sector, etc.)
            
        Returns:
            Dictionary with structured report
        """
        symbol = idea.get('symbol', '')
        
        report = {
            'symbol': symbol,
            'generated_at': datetime.now().isoformat(),
            'executive_summary': self._generate_executive_summary(idea),
            'investment_thesis': self._generate_investment_thesis(idea, additional_data),
            'key_risks': self._identify_key_risks(idea, additional_data),
            'catalysts': self._identify_catalysts(idea, additional_data),
            'price_targets': self._generate_price_targets(idea),
            'position_sizing': self._generate_position_sizing_rationale(idea),
            'technical_analysis': self._summarize_technical_analysis(idea),
            'fundamental_analysis': self._summarize_fundamental_analysis(additional_data),
            'sector_analysis': self._summarize_sector_analysis(additional_data),
            'risk_metrics': self._summarize_risk_metrics(idea, additional_data),
            'comparison_tables': self._generate_comparison_tables(idea, additional_data)
        }
        
        return report
    
    def _generate_executive_summary(self, idea: Dict) -> str:
        """Generate 1-paragraph executive summary"""
        symbol = idea.get('symbol', '')
        action = idea.get('action') or idea.get('final_signal', 'NEUTRAL')
        score = idea.get('composite_score', 50)
        price = idea.get('current_price', 0)
        confidence = idea.get('confidence', 0)
        
        summary = f"{symbol}: {action} recommendation with composite score of {score:.1f}/100 "
        summary += f"at current price of ₹{price:.2f}. "
        summary += f"Confidence level: {confidence:.0f}%. "
        
        if idea.get('stop_loss') and idea.get('target'):
            sl = idea.get('stop_loss')
            target = idea.get('target')
            summary += f"Risk management: Stop loss at ₹{sl:.2f}, Target at ₹{target:.2f}. "
        
        return summary
    
    def _generate_investment_thesis(self, idea: Dict, additional_data: Optional[Dict]) -> str:
        """Generate 2-3 paragraph investment thesis"""
        thesis = ""
        
        # Technical thesis
        tech_reasons = idea.get('tech_reasons', [])
        if tech_reasons:
            thesis += "Technical Analysis: "
            thesis += ". ".join(tech_reasons[:3]) + ". "
        
        # Options thesis
        options_reasons = idea.get('options_reasons', [])
        if options_reasons:
            thesis += "Options Analysis: "
            thesis += ". ".join(options_reasons[:2]) + ". "
        
        # Fundamental thesis
        if additional_data and additional_data.get('fundamental'):
            fund_data = additional_data['fundamental']
            pe = fund_data.get('pe_ratio')
            roe = fund_data.get('roe')
            if pe and roe:
                roe_pct = roe * 100 if roe < 1 else roe
                thesis += f"Fundamentals: Trading at P/E of {pe:.1f} with ROE of {roe_pct:.1f}%. "
        
        # Sector thesis
        if additional_data and additional_data.get('sector'):
            sector_data = additional_data['sector']
            if sector_data.get('is_outperformer'):
                thesis += "Sector Context: Stock is outperforming its sector peers. "
        
        if not thesis:
            thesis = idea.get('simple_explanation', 'No detailed thesis available.')
        
        return thesis
    
    def _identify_key_risks(self, idea: Dict, additional_data: Optional[Dict]) -> List[str]:
        """Identify key risks"""
        risks = []
        
        # Volatility risk
        volatility = idea.get('volatility') or (additional_data.get('risk_metrics', {}).get('volatility') if additional_data else None)
        if volatility and volatility > 40:
            risks.append(f"High volatility ({volatility:.1f}%) - significant price swings expected")
        
        # Fundamental risks
        if additional_data and additional_data.get('fundamental'):
            fund_data = additional_data['fundamental']
            debt_equity = fund_data.get('debt_to_equity')
            if debt_equity and debt_equity > 2:
                risks.append(f"High debt-to-equity ratio ({debt_equity:.2f}) - financial risk")
        
        # Technical risks
        score = idea.get('composite_score', 50)
        if 45 <= score <= 55:
            risks.append("Neutral score - weak conviction, consider waiting for stronger signals")
        
        # Market risks
        if additional_data and additional_data.get('regime'):
            regime = additional_data['regime'].get('regime', '')
            if 'Bear' in regime or 'Volatile' in regime:
                risks.append(f"Market regime: {regime} - consider defensive positioning")
        
        if not risks:
            risks.append("Standard market risks apply")
        
        return risks
    
    def _identify_catalysts(self, idea: Dict, additional_data: Optional[Dict]) -> List[str]:
        """Identify upcoming catalysts"""
        catalysts = []
        
        # Event-based catalysts
        if additional_data and additional_data.get('events'):
            events = additional_data['events']
            earnings = events.get('earnings_ideas', [])
            if earnings:
                catalysts.append(f"Upcoming earnings in {earnings[0].get('days_until', 'N/A')} days")
            
            corporate_actions = events.get('corporate_action_ideas', [])
            if corporate_actions:
                catalysts.append(f"Corporate action: {corporate_actions[0].get('action_type', 'N/A')}")
        
        # Technical catalysts
        tech_reasons = idea.get('tech_reasons', [])
        breakout_signals = [r for r in tech_reasons if 'breakout' in r.lower()]
        if breakout_signals:
            catalysts.append("Technical breakout pattern - potential momentum continuation")
        
        # Fundamental catalysts
        if additional_data and additional_data.get('fundamental'):
            fund_data = additional_data['fundamental']
            earnings_growth = fund_data.get('earnings_growth')
            if earnings_growth:
                growth_pct = earnings_growth * 100 if earnings_growth < 1 else earnings_growth
                if growth_pct > 20:
                    catalysts.append(f"Strong earnings growth ({growth_pct:.1f}%) - fundamental strength")
        
        if not catalysts:
            catalysts.append("Monitor for upcoming events and news")
        
        return catalysts
    
    def _generate_price_targets(self, idea: Dict) -> Dict[str, Any]:
        """Generate price targets with timeframes"""
        targets = {}
        
        current_price = idea.get('current_price', 0)
        stop_loss = idea.get('stop_loss', 0)
        target = idea.get('target', 0)
        
        if current_price > 0:
            if target > 0:
                upside = ((target - current_price) / current_price) * 100
                targets['target_1'] = {
                    'price': target,
                    'timeframe': '3-6 months',
                    'upside_pct': round(upside, 2),
                    'basis': 'ATR-based target'
                }
            
            if stop_loss > 0:
                downside = ((stop_loss - current_price) / current_price) * 100
                targets['stop_loss'] = {
                    'price': stop_loss,
                    'timeframe': 'Immediate',
                    'downside_pct': round(downside, 2),
                    'basis': 'ATR-based stop loss'
                }
        
        return targets
    
    def _generate_position_sizing_rationale(self, idea: Dict) -> str:
        """Generate position sizing rationale"""
        size_pct = idea.get('position_size_pct', 0)
        kelly = idea.get('kelly_fraction', 0)
        confidence = idea.get('confidence', 0)
        
        rationale = f"Recommended position size: {size_pct:.2f}% of portfolio. "
        
        if kelly > 0:
            rationale += f"Kelly Criterion suggests {kelly*100:.2f}% allocation. "
        
        if confidence > 70:
            rationale += "High confidence signal - consider larger position size."
        elif confidence < 50:
            rationale += "Lower confidence - consider smaller position size."
        
        return rationale
    
    def _summarize_technical_analysis(self, idea: Dict) -> Dict[str, Any]:
        """Summarize technical analysis"""
        return {
            'composite_score': idea.get('composite_score', 50),
            'tech_score': idea.get('tech_score', 50),
            'signals': idea.get('tech_reasons', [])[:5],
            'trend': 'Bullish' if idea.get('composite_score', 50) > 55 else 'Bearish' if idea.get('composite_score', 50) < 45 else 'Neutral'
        }
    
    def _summarize_fundamental_analysis(self, additional_data: Optional[Dict]) -> Dict[str, Any]:
        """Summarize fundamental analysis"""
        if not additional_data or not additional_data.get('fundamental'):
            return {}
        
        fund_data = additional_data['fundamental']
        return {
            'pe_ratio': fund_data.get('pe_ratio'),
            'pb_ratio': fund_data.get('price_to_book'),
            'roe': fund_data.get('roe'),
            'debt_to_equity': fund_data.get('debt_to_equity'),
            'fundamental_score': fund_data.get('fundamental_score', 50),
            'assessment': fund_data.get('signals', {})
        }
    
    def _summarize_sector_analysis(self, additional_data: Optional[Dict]) -> Dict[str, Any]:
        """Summarize sector analysis"""
        if not additional_data or not additional_data.get('sector'):
            return {}
        
        sector_data = additional_data['sector']
        return {
            'sector': sector_data.get('sector'),
            'return_rank': sector_data.get('return_rank'),
            'percentile': sector_data.get('percentile'),
            'is_outperformer': sector_data.get('is_outperformer', False),
            'sector_avg_return': sector_data.get('sector_avg_return')
        }
    
    def _summarize_risk_metrics(self, idea: Dict, additional_data: Optional[Dict]) -> Dict[str, Any]:
        """Summarize risk metrics"""
        risk_metrics = {}
        
        if additional_data and additional_data.get('risk_metrics'):
            risk_metrics = additional_data['risk_metrics']
        else:
            # Basic risk metrics from idea
            risk_metrics = {
                'volatility': idea.get('volatility'),
                'beta': idea.get('beta'),
                'max_drawdown': idea.get('max_drawdown')
            }
        
        return risk_metrics
    
    def _generate_comparison_tables(self, idea: Dict, additional_data: Optional[Dict]) -> Dict[str, Any]:
        """Generate comparison tables"""
        tables = {}
        
        # Peer comparison
        if additional_data and additional_data.get('sector'):
            sector_data = additional_data['sector']
            peers = sector_data.get('peers', [])
            if peers:
                tables['peer_comparison'] = {
                    'headers': ['Symbol', '6M Return', 'Volatility', 'Rank'],
                    'rows': [
                        [
                            p.get('symbol', ''),
                            f"{p.get('return_6m', 0):.2f}%",
                            f"{p.get('volatility', 0):.2f}%",
                            f"#{i+1}" if p.get('is_target') else f"#{i+1}"
                        ]
                        for i, p in enumerate(peers[:5])
                    ]
                }
        
        return tables
    
    def format_report_text(self, report: Dict) -> str:
        """Format report as readable text"""
        text = f"TRADE IDEA REPORT: {report.get('symbol', '')}\n"
        text += "=" * 80 + "\n\n"
        
        text += "EXECUTIVE SUMMARY\n"
        text += "-" * 80 + "\n"
        text += report.get('executive_summary', '') + "\n\n"
        
        text += "INVESTMENT THESIS\n"
        text += "-" * 80 + "\n"
        text += report.get('investment_thesis', '') + "\n\n"
        
        text += "KEY RISKS\n"
        text += "-" * 80 + "\n"
        for risk in report.get('key_risks', []):
            text += f"• {risk}\n"
        text += "\n"
        
        text += "CATALYSTS\n"
        text += "-" * 80 + "\n"
        for catalyst in report.get('catalysts', []):
            text += f"• {catalyst}\n"
        text += "\n"
        
        text += "PRICE TARGETS\n"
        text += "-" * 80 + "\n"
        for target_name, target_data in report.get('price_targets', {}).items():
            text += f"{target_name}: ₹{target_data.get('price', 0):.2f} "
            text += f"({target_data.get('upside_pct', target_data.get('downside_pct', 0)):+.2f}%) "
            text += f"- {target_data.get('timeframe', 'N/A')}\n"
        text += "\n"
        
        text += "POSITION SIZING\n"
        text += "-" * 80 + "\n"
        text += report.get('position_sizing', '') + "\n"
        
        return text

