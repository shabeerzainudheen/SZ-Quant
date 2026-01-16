"""
Enhanced News & Sentiment Analysis Module
Provides news sentiment scoring, social media sentiment, and analyst sentiment tracking
"""
import logging
from typing import Dict, List, Optional, Any
import warnings

import requests

logger = logging.getLogger(__name__)
warnings.filterwarnings('ignore', category=RuntimeWarning)


class EnhancedSentimentAnalysis:
    """Enhanced sentiment analysis for Indian stocks"""
    
    def __init__(self, config: Optional[Dict] = None):
        self.config = config or {}
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        # Reddit rate limiting (60 requests per minute)
        self.reddit_last_request_time = 0
        self.reddit_min_delay = 1.0  # 1 second between requests
        
        # Sentiment keywords
        self.positive_keywords = [
            'profit', 'growth', 'surge', 'rally', 'gain', 'upgrade', 'beat', 'exceed',
            'strong', 'positive', 'bullish', 'outperform', 'buy', 'outperform'
        ]
        self.negative_keywords = [
            'loss', 'decline', 'fall', 'drop', 'downgrade', 'miss', 'weak', 'negative',
            'bearish', 'underperform', 'sell', 'concern', 'risk', 'warning'
        ]
        
    def analyze_news_sentiment(self, symbol: str, news_items: List[Dict]) -> Dict[str, Any]:
        """
        Analyze sentiment from news items
        
        Args:
            symbol: Stock symbol
            news_items: List of news items with 'title' and optionally 'description'
            
        Returns:
            Dictionary with sentiment analysis
        """
        if not news_items:
            return {
                'symbol': symbol,
                'sentiment_score': 50.0,
                'sentiment': 'Neutral',
                'positive_count': 0,
                'negative_count': 0,
                'neutral_count': 0,
                'news_analyzed': 0
            }
        
        positive_count = 0
        negative_count = 0
        neutral_count = 0
        high_impact_count = 0
        
        for news in news_items:
            title = news.get('title', '').lower()
            description = news.get('description', '').lower()
            text = f"{title} {description}"
            
            # Count keywords
            positive_score = sum(1 for keyword in self.positive_keywords if keyword in text)
            negative_score = sum(1 for keyword in self.negative_keywords if keyword in text)
            
            # Determine sentiment
            if positive_score > negative_score:
                positive_count += 1
            elif negative_score > positive_score:
                negative_count += 1
            else:
                neutral_count += 1
            
            # High impact news (earnings, results, major announcements)
            high_impact_keywords = ['results', 'earnings', 'quarterly', 'announcement', 'guidance']
            if any(keyword in text for keyword in high_impact_keywords):
                high_impact_count += 1
        
        total_news = len(news_items)
        
        # Calculate sentiment score (0-100)
        if total_news > 0:
            sentiment_score = 50 + ((positive_count - negative_count) / total_news) * 50
        else:
            sentiment_score = 50.0
        
        sentiment_score = max(0, min(100, sentiment_score))
        
        # Determine sentiment
        if sentiment_score > 60:
            sentiment = 'Positive'
        elif sentiment_score < 40:
            sentiment = 'Negative'
        else:
            sentiment = 'Neutral'
        
        return {
            'symbol': symbol,
            'sentiment_score': round(sentiment_score, 2),
            'sentiment': sentiment,
            'positive_count': positive_count,
            'negative_count': negative_count,
            'neutral_count': neutral_count,
            'high_impact_count': high_impact_count,
            'news_analyzed': total_news
        }
    
    def get_analyst_sentiment(self, symbol: str) -> Dict[str, Any]:
        """
        Get analyst recommendations and sentiment
        
        Note: Placeholder - requires analyst data source
        
        Returns:
            Dictionary with analyst sentiment
        """
        # TODO: Implement analyst sentiment tracking
        # Sources:
        # - yfinance ticker.recommendations
        # - NSE/BSE analyst reports
        # - MoneyControl analyst ratings
        
        return {
            'symbol': symbol,
            'buy_count': 0,
            'hold_count': 0,
            'sell_count': 0,
            'average_target': 0,
            'current_price': 0,
            'upside_potential': 0,
            'data_available': False
        }
    
    def get_social_sentiment(self, symbol: str) -> Dict[str, Any]:
        """
        Get social media sentiment from Reddit
        
        Returns:
            Dictionary with social sentiment
        """
        # Get Reddit sentiment
        reddit_data = self._get_reddit_sentiment(symbol)
        
        # Calculate overall social sentiment
        scores = []
        if reddit_data.get('data_available', False):
            scores.append(reddit_data.get('reddit_sentiment', 50))
        
        if scores:
            overall_sentiment = sum(scores) / len(scores)
            data_available = True
        else:
            overall_sentiment = 50.0
            data_available = False
        
        return {
            'symbol': symbol,
            'twitter_sentiment': 50.0,  # Placeholder for future Twitter integration
            'stocktwits_sentiment': 50.0,  # Placeholder for future StockTwits integration
            'reddit_sentiment': reddit_data.get('reddit_sentiment', 50.0),
            'reddit_posts_analyzed': reddit_data.get('posts_analyzed', 0),
            'reddit_positive_count': reddit_data.get('positive_count', 0),
            'reddit_negative_count': reddit_data.get('negative_count', 0),
            'reddit_recent_posts': reddit_data.get('recent_posts', []),
            'overall_social_sentiment': round(overall_sentiment, 2),
            'data_available': data_available
        }
    
    def _get_reddit_sentiment(self, symbol: str, limit: int = 25) -> Dict[str, Any]:
        """
        Get Reddit sentiment for a stock symbol
        
        Args:
            symbol: Stock symbol (e.g., 'RELIANCE.NS')
            limit: Maximum number of posts to analyze
            
        Returns:
            Dictionary with Reddit sentiment data
        """
        try:
            # Clean symbol for search (remove .NS/.BO suffix)
            clean_symbol = symbol.replace('.NS', '').replace('.BO', '').upper()
            
            # Indian stock market subreddits
            subreddits = [
                'IndianStockMarket',
                'IndiaInvestments',
                'DalalStreetTalks',
                'StockMarketIndia',
                'IndianStreetBets'
            ]
            
            all_posts = []
            
            # Search in each subreddit
            for subreddit in subreddits:
                try:
                    posts = self._search_reddit_posts(subreddit, clean_symbol, limit=10)
                    all_posts.extend(posts)
                except Exception as e:
                    logger.debug(f"Error searching r/{subreddit} for {symbol}: {e}")
                    continue
            
            if not all_posts:
                return {
                    'reddit_sentiment': 50.0,
                    'posts_analyzed': 0,
                    'positive_count': 0,
                    'negative_count': 0,
                    'neutral_count': 0,
                    'recent_posts': [],
                    'data_available': False
                }
            
            # Analyze sentiment from posts
            positive_count = 0
            negative_count = 0
            neutral_count = 0
            recent_posts = []
            
            for post in all_posts[:limit]:
                title = post.get('title', '').lower()
                selftext = post.get('selftext', '').lower()
                text = f"{title} {selftext}"
                
                # Count keywords
                positive_score = sum(1 for keyword in self.positive_keywords if keyword in text)
                negative_score = sum(1 for keyword in self.negative_keywords if keyword in text)
                
                # Determine sentiment
                if positive_score > negative_score:
                    positive_count += 1
                    sentiment = 'Positive'
                elif negative_score > positive_score:
                    negative_count += 1
                    sentiment = 'Negative'
                else:
                    neutral_count += 1
                    sentiment = 'Neutral'
                
                # Store recent posts
                recent_posts.append({
                    'title': post.get('title', '')[:100],
                    'subreddit': post.get('subreddit', ''),
                    'score': post.get('score', 0),
                    'sentiment': sentiment,
                    'url': post.get('url', '')
                })
            
            total_posts = len(all_posts[:limit])
            
            # Calculate sentiment score (0-100)
            if total_posts > 0:
                sentiment_score = 50 + ((positive_count - negative_count) / total_posts) * 50
            else:
                sentiment_score = 50.0
            
            sentiment_score = max(0, min(100, sentiment_score))
            
            return {
                'reddit_sentiment': round(sentiment_score, 2),
                'posts_analyzed': total_posts,
                'positive_count': positive_count,
                'negative_count': negative_count,
                'neutral_count': neutral_count,
                'recent_posts': recent_posts[:5],  # Top 5 recent posts
                'data_available': True
            }
            
        except Exception as e:
            logger.debug(f"Error getting Reddit sentiment for {symbol}: {e}")
            return {
                'reddit_sentiment': 50.0,
                'posts_analyzed': 0,
                'positive_count': 0,
                'negative_count': 0,
                'neutral_count': 0,
                'recent_posts': [],
                'data_available': False
            }
    
    def _search_reddit_posts(self, subreddit: str, search_term: str, limit: int = 10) -> List[Dict[str, Any]]:
        """
        Search for posts in a Reddit subreddit
        
        Args:
            subreddit: Subreddit name (without r/)
            search_term: Search term (stock symbol or company name)
            limit: Maximum number of posts to return
            
        Returns:
            List of post dictionaries
        """
        posts = []
        
        try:
            # Rate limiting - respect Reddit's 60 requests/minute limit
            import time
            current_time = time.time()
            time_since_last = current_time - self.reddit_last_request_time
            if time_since_last < self.reddit_min_delay:
                time.sleep(self.reddit_min_delay - time_since_last)
            self.reddit_last_request_time = time.time()
            
            # Reddit JSON API (no authentication required for public data)
            # Search endpoint: https://www.reddit.com/r/subreddit/search.json?q=term&limit=limit&sort=relevance
            url = f"https://www.reddit.com/r/{subreddit}/search.json"
            
            headers = {
                'User-Agent': 'QuantDesk/1.0 (Trading Analytics Tool)'
            }
            
            params = {
                'q': search_term,
                'limit': min(limit, 25),  # Reddit API max is 25
                'sort': 'relevance',
                'restrict_sr': 'true',  # Restrict to subreddit
                't': 'month'  # Time filter: past month
            }
            
            response = self.session.get(url, headers=headers, params=params, timeout=10)
            
            if response.status_code == 200:
                data = response.json()
                
                if 'data' in data and 'children' in data['data']:
                    for child in data['data']['children']:
                        post_data = child.get('data', {})
                        
                        # Extract relevant post information
                        post = {
                            'title': post_data.get('title', ''),
                            'selftext': post_data.get('selftext', ''),
                            'score': post_data.get('score', 0),
                            'num_comments': post_data.get('num_comments', 0),
                            'created_utc': post_data.get('created_utc', 0),
                            'subreddit': post_data.get('subreddit', subreddit),
                            'url': f"https://www.reddit.com{post_data.get('permalink', '')}",
                            'author': post_data.get('author', '')
                        }
                        
                        posts.append(post)
            
            elif response.status_code == 429:
                # Rate limited - Reddit allows 60 requests per minute
                logger.debug(f"Reddit rate limit hit for r/{subreddit}")
            else:
                logger.debug(f"Reddit API returned {response.status_code} for r/{subreddit}")
                
        except Exception as e:
            logger.debug(f"Error searching Reddit r/{subreddit}: {e}")
        
        return posts
    
    def get_comprehensive_sentiment(self, symbol: str, news_items: Optional[List[Dict]] = None) -> Dict[str, Any]:
        """
        Get comprehensive sentiment analysis combining all sources
        
        Returns:
            Dictionary with comprehensive sentiment
        """
        # News sentiment
        news_sentiment = self.analyze_news_sentiment(symbol, news_items or [])
        
        # Analyst sentiment
        analyst_sentiment = self.get_analyst_sentiment(symbol)
        
        # Social sentiment
        social_sentiment = self.get_social_sentiment(symbol)
        
        # Combine scores (weighted average)
        scores = []
        weights = []
        
        if news_sentiment.get('news_analyzed', 0) > 0:
            scores.append(news_sentiment.get('sentiment_score', 50))
            weights.append(0.5)
        
        if analyst_sentiment.get('data_available', False):
            # Convert analyst ratings to score
            buy = analyst_sentiment.get('buy_count', 0)
            hold = analyst_sentiment.get('hold_count', 0)
            sell = analyst_sentiment.get('sell_count', 0)
            total = buy + hold + sell
            if total > 0:
                analyst_score = 50 + ((buy - sell) / total) * 50
                scores.append(analyst_score)
                weights.append(0.3)
        
        if social_sentiment.get('data_available', False):
            scores.append(social_sentiment.get('overall_social_sentiment', 50))
            weights.append(0.2)
        
        # Calculate weighted average
        if scores and weights:
            total_weight = sum(weights)
            if total_weight > 0:
                comprehensive_score = sum(s * w for s, w in zip(scores, weights)) / total_weight
            else:
                comprehensive_score = 50.0
        else:
            comprehensive_score = news_sentiment.get('sentiment_score', 50)
        
        comprehensive_score = max(0, min(100, comprehensive_score))
        
        return {
            'symbol': symbol,
            'comprehensive_sentiment_score': round(comprehensive_score, 2),
            'sentiment': 'Positive' if comprehensive_score > 60 else 'Negative' if comprehensive_score < 40 else 'Neutral',
            'news_sentiment': news_sentiment,
            'analyst_sentiment': analyst_sentiment,
            'social_sentiment': social_sentiment,
            'confidence': min(100, len(scores) * 25)  # Higher confidence with more data sources
        }

