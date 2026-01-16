"""
QuantDesk - Modern Dashboard UI
A completely redesigned, user-friendly interface with modern design patterns
"""
import logging
import re
import threading
import queue
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Optional, List

import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk, simpledialog

# Backend imports - using consolidated imports from quantdesk
from quantdesk import (
    AlertManager,
    Backtester,
    DataLoader,
    Database,
    IndexData,
    IntradaySignalGenerator,
    NSEMarketHours,
    OptionStrategyGenerator,
    PortfolioManager,
    PositionSizer,
    ScoringEngine,
    SignalExplainer,
    StockLookup,
    SymbolValidator,
    TechnicalSignals,
    OptionsSignals,
    SentimentSignals,
    ValidationError,
    get_market_status,
    load_config,
    save_config,
    setup_logging
)
import pandas as pd

logger = logging.getLogger(__name__)
setup_logging()

# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================

def format_symbol_display(symbol: str) -> str:
    """Format symbol for display by removing exchange suffixes (.NS, .BO)"""
    if not symbol:
        return symbol or ''
    # Remove both NSE and BSE suffixes for cleaner display
    return symbol.replace('.NS', '').replace('.BO', '')

def safe_get(data: dict, *keys, default=None):
    """Safely get nested dictionary values"""
    try:
        result = data
        for key in keys:
            if isinstance(result, dict):
                result = result.get(key, default)
            else:
                return default
        return result if result is not None else default
    except (AttributeError, TypeError, KeyError):
        return default

def safe_float(value, default=0.0):
    """Safely convert value to float"""
    try:
        if value is None:
            return default
        return float(value)
    except (ValueError, TypeError):
        return default

def safe_int(value, default=0):
    """Safely convert value to int"""
    try:
        if value is None:
            return default
        return int(value)
    except (ValueError, TypeError):
        return default

def format_date_safe(date_value, date_format='%d-%b-%Y', default="N/A"):
    """Safely format date value"""
    if not date_value:
        return default
    try:
        from datetime import datetime
        if isinstance(date_value, str):
            # Try ISO format first
            try:
                dt = datetime.fromisoformat(date_value.replace('Z', '+00:00'))
            except:
                # Try other common formats
                for fmt in ['%Y-%m-%d', '%Y-%m-%d %H:%M:%S', '%d-%m-%Y']:
                    try:
                        dt = datetime.strptime(date_value, fmt)
                        break
                    except:
                        continue
                else:
                    return default
        elif isinstance(date_value, datetime):
            dt = date_value
        else:
            return default
        return dt.strftime(date_format)
    except Exception:
        return default


def extract_symbol_from_display_text(text: str) -> Optional[str]:
    """
    Extract the symbol from UI display strings like:
      "Company Name (DIXON) [NSE]"
    while NOT mis-parsing company names that contain parentheses like:
      "DIXON TECHNOLOGIES (INDIA) LTD. [NSE]"
    """
    if not text or not isinstance(text, str):
        return None
    t = text.strip()
    if not t:
        return None
    # We expect our formatted symbol to be the LAST (...) before optional [EXCHANGE] at end.
    m = re.search(r"\(([^)]+)\)\s*(?:\[[^\]]+\])?\s*$", t)
    if not m:
        return None
    candidate = (m.group(1) or "").strip()
    # Basic sanity: symbols should not contain spaces
    if not candidate or " " in candidate:
        return None
    # BSE scrip codes are numeric and are NOT valid Yahoo tickers
    if candidate.isdigit():
        return None
    # Limit to reasonable ticker length
    if len(candidate) > 20:
        return None
    return candidate

# ============================================================================
# MODERN THEME & STYLING
# ============================================================================

class ModernTheme:
    """Modern, professional color scheme"""
    
    COLORS = {
        # Backgrounds
        'bg_main': '#0F172A',           # Dark slate
        'bg_sidebar': '#1E293B',        # Darker slate
        'bg_card': '#1E293B',           # Card background
        'bg_hover': '#334155',          # Hover state
        'bg_input': '#334155',          # Input fields
        'bg_primary': '#3B82F6',        # Primary blue
        'bg_success': '#10B981',        # Success green
        'bg_danger': '#EF4444',         # Danger red
        'bg_warning': '#F59E0B',        # Warning orange
        
        # Text
        'text_primary': '#F8FAFC',      # White
        'text_secondary': '#CBD5E1',    # Light gray
        'text_muted': '#94A3B8',        # Muted gray
        'text_accent': '#60A5FA',       # Accent blue
        
        # Borders & Dividers
        'border': '#334155',
        'divider': '#475569',
        
        # Status Colors
        'long': '#10B981',              # Green for LONG
        'short': '#EF4444',             # Red for SHORT
        'neutral': '#94A3B8',           # Gray for NEUTRAL
        'success': '#10B981',           # Success (alias)
        'error': '#EF4444',             # Error (alias)
        'warning': '#F59E0B',           # Warning (alias)
    }
    
    FONTS = {
        'title': ('Segoe UI', 24, 'bold'),
        'heading': ('Segoe UI', 16, 'bold'),
        'subheading': ('Segoe UI', 12, 'bold'),
        'body': ('Segoe UI', 10),
        'small': ('Segoe UI', 9),
        'mono': ('Consolas', 10),
    }


# ============================================================================
# CUSTOM WIDGETS
# ============================================================================

class ModernButton(tk.Canvas):
    """Modern, clickable button with hover effects"""
    
    def __init__(self, parent, text, command=None, width=120, height=40, 
                 bg_color=None, text_color=None, hover_color=None, icon=None):
        self.bg_color = bg_color or ModernTheme.COLORS['bg_primary']
        self.text_color = text_color or ModernTheme.COLORS['text_primary']
        self.hover_color = hover_color or ModernTheme.COLORS['bg_hover']
        self.command = command
        
        super().__init__(parent, width=width, height=height, 
                        highlightthickness=0, bg=ModernTheme.COLORS['bg_main'])
        
        self.text = text
        self.icon = icon
        self._draw()
        
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)
        self.bind('<Button-1>', self._on_click)
        self.bind('<ButtonRelease-1>', self._on_release)
    
    def _draw(self):
        self.delete('all')
        # Rounded rectangle background
        self.create_rectangle(5, 5, self.winfo_reqwidth()-5, self.winfo_reqheight()-5,
                            fill=self.bg_color, outline='', width=0, tags='bg')
        # Text
        self.create_text(self.winfo_reqwidth()//2, self.winfo_reqheight()//2,
                        text=self.text, fill=self.text_color,
                        font=ModernTheme.FONTS['body'], tags='text')
    
    def _on_enter(self, event):
        self.itemconfig('bg', fill=self.hover_color)
    
    def _on_leave(self, event):
        self.itemconfig('bg', fill=self.bg_color)
    
    def _on_click(self, event):
        self.itemconfig('bg', fill=ModernTheme.COLORS['bg_primary'])
    
    def _on_release(self, event):
        self.itemconfig('bg', fill=self.bg_color)
        if self.command:
            self.command()
    
    def set_text(self, text):
        """Update button label text."""
        self.text = text
        self._draw()


class Card(tk.Frame):
    """Modern card widget with shadow effect"""
    
    def __init__(self, parent, title=None, padding=15, **kwargs):
        bg = kwargs.pop('bg', ModernTheme.COLORS['bg_card'])
        super().__init__(parent, bg=bg, relief=tk.FLAT, bd=0, **kwargs)
        
        self.padding = padding
        
        if title:
            title_frame = tk.Frame(self, bg=bg)
            title_frame.pack(fill=tk.X, padx=padding, pady=(padding, 5))
            
            title_label = tk.Label(title_frame, text=title, 
                                  bg=bg, fg=ModernTheme.COLORS['text_primary'],
                                  font=ModernTheme.FONTS['subheading'], anchor='w')
            title_label.pack(fill=tk.X)
            
            # Divider
            divider = tk.Frame(self, bg=ModernTheme.COLORS['divider'], height=1)
            divider.pack(fill=tk.X, padx=padding, pady=(5, 0))
    
    def add_widget(self, widget, **pack_kwargs):
        """Add widget to card with default padding"""
        pack_kwargs.setdefault('padx', self.padding)
        pack_kwargs.setdefault('pady', 5)
        widget.pack(**pack_kwargs)


class StatCard(Card):
    """Card for displaying statistics/metrics"""
    
    def __init__(self, parent, label, value, unit='', color=None, **kwargs):
        super().__init__(parent, **kwargs)
        
        self.label = label
        self.value = value
        self.unit = unit
        self.color = color or ModernTheme.COLORS['text_primary']
        
        # Label
        label_widget = tk.Label(self, text=label, 
                               bg=self['bg'], fg=ModernTheme.COLORS['text_secondary'],
                               font=ModernTheme.FONTS['small'])
        label_widget.pack(pady=(self.padding, 5))
        
        # Value
        value_text = f"{value}{unit}"
        value_widget = tk.Label(self, text=value_text,
                               bg=self['bg'], fg=self.color,
                               font=ModernTheme.FONTS['heading'])
        value_widget.pack()
        
        self.value_widget = value_widget
    
    def update_value(self, value, unit=''):
        """Update the displayed value"""
        self.value = value
        self.unit = unit or self.unit
        self.value_widget.config(text=f"{value}{unit}")


class TradeIdeaCard(Card):
    """Card for displaying a trade idea"""
    
    def __init__(self, parent, idea, on_click=None, selected_stocks=None, stock_lookup=None, **kwargs):
        super().__init__(parent, **kwargs)
        
        self.idea = idea
        self.on_click = on_click
        self.selected_stocks = selected_stocks or []
        self.stock_lookup = stock_lookup
        
        # Make clickable
        self.bind('<Button-1>', self._on_click)
        for widget in self.winfo_children():
            widget.bind('<Button-1>', self._on_click)
        
        self._build_card()
    
    def _get_company_name(self, symbol):
        """Get company name from symbol, falling back to formatted symbol if not found"""
        if not symbol:
            return ""
        
        # Normalize the input symbol for comparison
        normalized_input = format_symbol_display(symbol).upper()
        
        # First try selected_stocks
        if self.selected_stocks:
            for name, sym in self.selected_stocks:
                normalized_sym = format_symbol_display(sym).upper()
                if normalized_sym == normalized_input:
                    return name
        
        # Try using stock_lookup.get_company_name() method (most efficient)
        if self.stock_lookup and hasattr(self.stock_lookup, 'get_company_name'):
            try:
                company_name = self.stock_lookup.get_company_name(symbol)
                if company_name:
                    return company_name
            except Exception:
                pass
        
        # Fallback: Try reverse lookup in stock_lookup database
        # Use get_company_name method which now uses SQLite
        if self.stock_lookup:
            company_name = self.stock_lookup.get_company_name(symbol)
            if company_name:
                return company_name
        
        # Fall back to formatted symbol
        return format_symbol_display(symbol)
    
    def _build_card(self):
        symbol = self.idea.get('symbol', '')
        company_name = self._get_company_name(symbol)
        # Check both 'action' and 'final_signal' fields (intraday signals use 'final_signal')
        action = self.idea.get('action') or self.idea.get('final_signal', 'NEUTRAL')
        price = self.idea.get('current_price', 0)
        score = self.idea.get('composite_score', 0)
        confidence = self.idea.get('confidence', 0)
        price_age_sec = self.idea.get('price_age_seconds')
        price_source = self.idea.get('price_source')
        src_tag = f" [{str(price_source).upper()}]" if price_source and price_source != 'unknown' else ""

        def _fmt_age(age_s):
            if age_s is None:
                return "N/A"
            if age_s < 60:
                return f"{int(age_s)}s"
            if age_s < 3600:
                return f"{int(age_s//60)}m"
            return f"{int(age_s//3600)}h"
        
        # Header row
        header_frame = tk.Frame(self, bg=self['bg'])
        header_frame.pack(fill=tk.X, padx=self.padding, pady=(self.padding, 10))
        
        # Company name (instead of symbol)
        symbol_label = tk.Label(header_frame, text=company_name,
                               bg=self['bg'], fg=ModernTheme.COLORS['text_primary'],
                               font=ModernTheme.FONTS['subheading'], anchor='w')
        symbol_label.pack(side=tk.LEFT)
        
        # Action badge
        action_color = ModernTheme.COLORS.get(action.lower(), ModernTheme.COLORS['neutral'])
        action_label = tk.Label(header_frame, text=action,
                               bg=action_color, fg=ModernTheme.COLORS['text_primary'],
                               font=ModernTheme.FONTS['small'], padx=10, pady=2)
        action_label.pack(side=tk.RIGHT)
        
        # Metrics row
        metrics_frame = tk.Frame(self, bg=self['bg'])
        metrics_frame.pack(fill=tk.X, padx=self.padding, pady=5)
        
        # Price (+ source tag and age)
        age_txt = f" • age { _fmt_age(price_age_sec) }" if price_age_sec is not None else ""
        price_label = tk.Label(metrics_frame, text=f"₹{price:.2f}{src_tag}{age_txt}",
                              bg=self['bg'], fg=ModernTheme.COLORS['text_secondary'],
                              font=ModernTheme.FONTS['body'], anchor='w')
        price_label.pack(side=tk.LEFT, padx=(0, 20))
        
        # Score
        score_label = tk.Label(metrics_frame, text=f"Score: {score:.0f}",
                              bg=self['bg'], fg=ModernTheme.COLORS['text_accent'],
                              font=ModernTheme.FONTS['body'], anchor='w')
        score_label.pack(side=tk.LEFT, padx=(0, 20))
        
        # Confidence
        conf_label = tk.Label(metrics_frame, text=f"Confidence: {confidence:.0f}%",
                             bg=self['bg'], fg=ModernTheme.COLORS['text_secondary'],
                             font=ModernTheme.FONTS['body'], anchor='w')
        conf_label.pack(side=tk.LEFT)
        
        # Enhanced scores row (if available)
        fund_score = self.idea.get('fundamental_score')
        sector_score = self.idea.get('sector_score')
        rs_rating = self.idea.get('rs_rating')
        
        if fund_score is not None or sector_score is not None or rs_rating is not None:
            enhanced_frame = tk.Frame(self, bg=self['bg'])
            enhanced_frame.pack(fill=tk.X, padx=self.padding, pady=(5, 0))
            
            scores_text = []
            if fund_score is not None:
                scores_text.append(f"Fund: {fund_score:.0f}")
            if sector_score is not None:
                scores_text.append(f"Sector: {sector_score:.0f}")
            if rs_rating is not None:
                scores_text.append(f"RS: {rs_rating:.0f}")
            
            if scores_text:
                enhanced_label = tk.Label(enhanced_frame, text=" | ".join(scores_text),
                                         bg=self['bg'], fg=ModernTheme.COLORS['text_muted'],
                                         font=ModernTheme.FONTS['small'], anchor='w')
                enhanced_label.pack()
        
        # Stop Loss & Target
        stop = self.idea.get('stop_loss', 0)
        target = self.idea.get('target', 0)
        
        if stop and target:
            sl_frame = tk.Frame(self, bg=self['bg'])
            sl_frame.pack(fill=tk.X, padx=self.padding, pady=(5, 5))
            
            sl_label = tk.Label(sl_frame, text=f"SL: ₹{stop:.2f} | Target: ₹{target:.2f}",
                               bg=self['bg'], fg=ModernTheme.COLORS['text_muted'],
                               font=ModernTheme.FONTS['small'], anchor='w')
            sl_label.pack()
        
        # Data date and timestamp
        info_frame = tk.Frame(self, bg=self['bg'])
        info_frame.pack(fill=tk.X, padx=self.padding, pady=(5, 5))
        
        # Data date (last trading day)
        data_date = self.idea.get('data_date')
        timestamp = self.idea.get('timestamp')
        
        date_info = []
        if data_date:
            try:
                from datetime import datetime
                # Parse and format date
                if isinstance(data_date, str):
                    dt = datetime.fromisoformat(data_date.replace('Z', '+00:00'))
                else:
                    dt = data_date
                date_info.append(f"Data: {dt.strftime('%d-%b-%Y')}")
            except (ValueError, AttributeError, TypeError):
                date_info.append(f"Data: {data_date}")
        
        if timestamp:
            try:
                from datetime import datetime
                # Parse and format timestamp
                if isinstance(timestamp, str):
                    dt = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
                else:
                    dt = timestamp
                date_info.append(f"Updated: {dt.strftime('%d-%b-%Y %H:%M')}")
            except (ValueError, AttributeError, TypeError):
                date_info.append(f"Updated: {timestamp}")
        
        if date_info:
            date_label = tk.Label(info_frame, text=" | ".join(date_info),
                                 bg=self['bg'], fg=ModernTheme.COLORS['text_muted'],
                                 font=ModernTheme.FONTS['small'], anchor='w')
            date_label.pack()
        
        # Simple explanation preview (if available)
        simple_exp = self.idea.get('simple_explanation', '')
        if simple_exp:
            exp_frame = tk.Frame(self, bg=self['bg'])
            exp_frame.pack(fill=tk.X, padx=self.padding, pady=(5, self.padding))
            
            # Truncate if too long
            preview = simple_exp[:100] + "..." if len(simple_exp) > 100 else simple_exp
            exp_label = tk.Label(exp_frame, text=f"💡 {preview}",
                               bg=self['bg'], fg=ModernTheme.COLORS['text_secondary'],
                               font=ModernTheme.FONTS['small'], anchor='w', wraplength=300,
                               justify=tk.LEFT)
            exp_label.pack()
            
            # Make explanation clickable too
            exp_label.bind('<Button-1>', self._on_click)
    
    def _on_click(self, event):
        if self.on_click:
            self.on_click(self.idea)


# ============================================================================
# MAIN APPLICATION
# ============================================================================

class QuantDeskApp:
    """Modern dashboard-style QuantDesk application"""
    
    def __init__(self, root):
        self.root = root
        self.root.title("QuantDesk - Trading Analytics Dashboard")
        self.root.geometry("1400x900")
        self.root.configure(bg=ModernTheme.COLORS['bg_main'])
        
        # Load config
        self.config = load_config('config.json')
        if not self.config:
            messagebox.showerror("Error", "Could not load config.json. Please check the file exists and is valid JSON.")
            root.destroy()
            return
        
        # Initialize backend (fast startup: defer heavy warmups/cleanup)
        self.data_loader = DataLoader(self.config, warmup_nse_on_init=False, cleanup_on_init=False)
        self.db = Database()
        self.scoring = ScoringEngine(self.config, self.data_loader)
        self.position_sizer = PositionSizer(self.config)
        self.tech_signals = TechnicalSignals(self.config)
        self.options_signals = OptionsSignals(self.config)
        self.sentiment_signals = SentimentSignals(self.config, self.data_loader)
        # Initialize StockLookup with Database instance for SQLite support
        # (fast startup: defer JSON->SQLite migration; it can be heavy on first run)
        self.stock_lookup = StockLookup(config=self.config, db=self.db, migrate_on_init=False, auto_update_on_init=False)
        self.backtester = Backtester(self.config)
        self.strategy_gen = OptionStrategyGenerator()
        self.explainer = SignalExplainer()
        self.alerts = AlertManager(self.config)
        self.portfolio = PortfolioManager()
        self.intraday_generator = IntradaySignalGenerator(self.config)
        self.index_data = IndexData()
        
        # State
        self.current_trade_ideas = []
        self.selected_idea = None
        self.scan_in_progress = False
        self.selected_stocks = []  # Watchlist: list of (company_name, symbol) tuples
        self.mode_var = tk.StringVar(value="Retail")  # Retail/Quant mode
        self._options_strategies_visible = False
        
        # Performance: Cache stock list to avoid repeated DB queries
        self._stock_list_cache = None
        self._stock_list_cache_time = None
        self._stock_list_cache_ttl = 300  # Cache for 5 minutes
        
        # Performance: Debouncing for search operations
        self._search_debounce_timer = None
        self._search_debounce_delay = 300  # milliseconds
        
        # Performance: Track if stock list is being loaded
        self._stock_list_loading = False
        
        # Thread safety: Track active threads and pending after() calls
        self._active_threads = set()
        self._pending_after_ids = set()
        self._current_view_widgets = []  # Track widgets in current view for cleanup
        self._is_closing = False

        # Thread-safe UI update queue (Tk must be updated only from main thread)
        self._ui_queue: "queue.Queue[tuple]" = queue.Queue()
        # Keep UI queue processing alive across view switches
        self._ui_queue_after_id = self.root.after(50, self._process_ui_queue)
        
        # Build UI
        self._build_ui()

        # Handle window close cleanly (stop scheduling UI updates)
        try:
            self.root.protocol("WM_DELETE_WINDOW", self._on_app_close)
        except Exception:
            pass
        
        # Setup keyboard shortcuts
        self._setup_keyboard_shortcuts()
        
        # Load initial data in background threads to prevent blocking
        self.root.after(100, self._load_recent_signals_async)
        self.root.after(200, self._load_watchlist_from_config_async)
        # Pre-load stock list cache in background for faster search
        self.root.after(300, self._preload_stock_list_cache)
        # Background warmups (do not block UI startup)
        self.root.after(400, self._warm_startup_background_tasks)

    def _warm_startup_background_tasks(self):
        """Run heavy warmups in background after UI is visible."""
        if getattr(self, "_is_closing", False):
            return

        def worker():
            try:
                # 1) Stock DB migration if needed (JSON -> SQLite)
                try:
                    self.stock_lookup._migrate_from_json()
                except Exception:
                    pass

                # 2) Optional stock DB auto-update (already background inside update_database)
                try:
                    stock_db_config = self.config.get('stock_database', {})
                    auto_update_enabled = stock_db_config.get('auto_update_on_startup', True)
                    auto_update_days = stock_db_config.get('auto_update_days', 7)
                    include_bse = stock_db_config.get('include_bse_on_auto_update', False)
                    if auto_update_enabled and getattr(self.stock_lookup, "_should_update", None):
                        if self.stock_lookup._should_update(days=auto_update_days):
                            self.stock_lookup.update_database(background=True, include_bse=include_bse)
                except Exception:
                    pass

                # 3) Cache cleanup / bhavcopy prune (optional)
                try:
                    if bool(self.config.get('data', {}).get('cleanup_on_startup', False)):
                        self.data_loader.cleanup_old_cache()
                        self.data_loader._prune_bhavcopy()
                except Exception:
                    pass

                # 4) NSE warmup (optional)
                try:
                    if bool(self.config.get('data', {}).get('warmup_nse_on_startup', False)):
                        self.data_loader._ensure_nse_session()
                except Exception:
                    pass

                # Invalidate stock cache so searches can pick up migrated DB
                try:
                    self._invalidate_stock_cache()
                except Exception:
                    pass
            finally:
                return

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        self._active_threads.add(t)
        self._active_threads = {th for th in self._active_threads if th.is_alive()}
    
    def _get_cached_stock_list(self, max_items=1000):
        """Get cached stock list to avoid repeated database queries
        
        Args:
            max_items: Maximum number of items to return. If None, returns all stocks.
        """
        import time as time_module
        current_time = time_module.time()
        
        # Return cached list if still valid
        if (self._stock_list_cache is not None and 
            self._stock_list_cache_time is not None and
            current_time - self._stock_list_cache_time < self._stock_list_cache_ttl):
            if max_items is None:
                return self._stock_list_cache if self._stock_list_cache else []
            return self._stock_list_cache[:max_items] if self._stock_list_cache else []
        
        # If cache is expired but we're already loading, return stale cache
        if self._stock_list_loading and self._stock_list_cache:
            if max_items is None:
                return self._stock_list_cache if self._stock_list_cache else []
            return self._stock_list_cache[:max_items] if self._stock_list_cache else []
        
        # Fetch and cache in background if cache is expired
        if not self._stock_list_loading:
            self._stock_list_loading = True
            def load_stocks():
                try:
                    all_stocks = self.stock_lookup.get_all_stocks()
                    import time as time_module
                    current_time = time_module.time()
                    self._stock_list_cache = all_stocks
                    self._stock_list_cache_time = current_time
                    logger.info(f"Loaded {len(all_stocks)} stocks into cache")
                except Exception as e:
                    logger.error(f"Error fetching stock list: {e}")
                finally:
                    self._stock_list_loading = False
            
            thread = threading.Thread(target=load_stocks, daemon=True)
            thread.start()
            self._active_threads.add(thread)
            # Clean up finished threads
            self._active_threads = {t for t in self._active_threads if t.is_alive()}
        
        # Return cached list if available, even if expired
        if max_items is None:
            return self._stock_list_cache if self._stock_list_cache else []
        return self._stock_list_cache[:max_items] if self._stock_list_cache else []
    
    def _preload_stock_list_cache(self):
        """Pre-load stock list cache in background"""
        import time as time_module
        
        # Check if we need to load
        if self._stock_list_loading:
            return
        
        if (self._stock_list_cache is not None and 
            self._stock_list_cache_time is not None and
            time_module.time() - self._stock_list_cache_time < self._stock_list_cache_ttl):
            return  # Cache is still valid
        
        def load_stocks():
            try:
                all_stocks = self.stock_lookup.get_all_stocks()
                current_time = time_module.time()
                self._stock_list_cache = all_stocks
                self._stock_list_cache_time = current_time
                logger.info(f"Stock list cache pre-loaded: {len(all_stocks)} stocks")
            except Exception as e:
                logger.error(f"Error pre-loading stock list cache: {e}")
            finally:
                self._stock_list_loading = False
        
        self._stock_list_loading = True
        thread = threading.Thread(target=load_stocks, daemon=True)
        thread.start()
        self._active_threads.add(thread)
        self._active_threads = {t for t in self._active_threads if t.is_alive()}
    
    def _invalidate_stock_cache(self):
        """Invalidate stock list cache (call after database refresh)"""
        self._stock_list_cache = None
        self._stock_list_cache_time = None
    
    def _safe_ui_update(self, callback, *args, **kwargs):
        """Safely update UI from any thread (Tk updates run on main thread)."""
        if getattr(self, "_is_closing", False):
            return
        # If we're already on the Tk main thread, execute immediately.
        if threading.current_thread() is threading.main_thread():
            try:
                callback(*args, **kwargs)
            except tk.TclError:
                return
            except Exception as e:
                logger.error(f"Error in UI update: {e}", exc_info=True)
            return

        # Otherwise, queue it for the main thread to process.
        try:
            self._ui_queue.put((callback, args, kwargs))
        except Exception:
            # If queueing fails (rare), drop the update
            return

    def _process_ui_queue(self):
        """Process queued UI updates (runs on Tk main thread)."""
        if getattr(self, "_is_closing", False):
            return
        # Limit items processed per cycle to prevent UI blocking
        max_items_per_cycle = 50
        processed = 0
        try:
            while processed < max_items_per_cycle:
                try:
                    callback, args, kwargs = self._ui_queue.get_nowait()
                except queue.Empty:
                    break
                try:
                    callback(*args, **kwargs)
                    processed += 1
                except tk.TclError:
                    # Window/widgets destroyed
                    continue
                except Exception as e:
                    logger.error(f"Error processing queued UI update: {e}", exc_info=True)
        except Exception as e:
            logger.error(f"Error in UI queue processing: {e}", exc_info=True)

        # Reschedule while app is alive
        try:
            if self.root.winfo_exists():
                self._ui_queue_after_id = self.root.after(50, self._process_ui_queue)
        except tk.TclError:
            pass

    def _on_app_close(self):
        """Graceful shutdown: stop UI scheduling and close window."""
        self._is_closing = True
        # Cancel pending after() calls (view-specific)
        for after_id in list(getattr(self, "_pending_after_ids", set())):
            try:
                self.root.after_cancel(after_id)
            except Exception:
                pass
        try:
            self._pending_after_ids.clear()
        except Exception:
            pass
        # Cancel UI queue processing loop
        try:
            if getattr(self, "_ui_queue_after_id", None):
                self.root.after_cancel(self._ui_queue_after_id)
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass
    
    def _safe_widget_check(self, widget):
        """Check if widget still exists"""
        if widget is None:
            return False
        try:
            widget.winfo_exists()
            return True
        except (tk.TclError, AttributeError):
            return False
    
    def _cleanup_view(self):
        """Clean up widgets and pending operations when switching views"""
        # Cancel pending after() calls
        for after_id in list(self._pending_after_ids):
            try:
                self.root.after_cancel(after_id)
            except:
                pass
        self._pending_after_ids.clear()
        
        # Clean up tracked widgets
        for widget_ref in self._current_view_widgets[:]:
            try:
                widget = widget_ref() if hasattr(widget_ref, '__call__') else widget_ref
                if widget and self._safe_widget_check(widget):
                    try:
                        widget.destroy()
                    except (tk.TclError, AttributeError):
                        pass
            except:
                pass
        self._current_view_widgets.clear()
    
    def _setup_keyboard_shortcuts(self):
        """Setup keyboard shortcuts"""
        self.root.bind('<F2>', lambda e: self._scan_market())
        self.root.bind('<F5>', lambda e: self._refresh_stock_database())
        self.root.bind('<Control-r>', lambda e: self._refresh_data())
        self.root.bind('<Control-d>', lambda e: self._clear_watchlist() if hasattr(self, '_clear_watchlist') else None)
    
    def _build_ui(self):
        """Build the complete UI"""
        # Top bar
        self._build_topbar()
        
        # Main container
        main_container = tk.Frame(self.root, bg=ModernTheme.COLORS['bg_main'])
        main_container.pack(fill=tk.BOTH, expand=True)
        
        # Sidebar
        self._build_sidebar(main_container)
        
        # Content area
        self._build_content_area(main_container)
    
    def _build_topbar(self):
        """Build top navigation bar"""
        topbar = tk.Frame(self.root, bg=ModernTheme.COLORS['bg_sidebar'], height=60)
        topbar.pack(fill=tk.X)
        topbar.pack_propagate(False)
        
        # Logo/Title
        title_label = tk.Label(topbar, text="📊 QuantDesk", 
                              bg=ModernTheme.COLORS['bg_sidebar'],
                              fg=ModernTheme.COLORS['text_primary'],
                              font=ModernTheme.FONTS['title'])
        title_label.pack(side=tk.LEFT, padx=20, pady=15)
        
        # Mode switcher (Retail/Quant)
        mode_frame = tk.Frame(topbar, bg=ModernTheme.COLORS['bg_sidebar'])
        mode_frame.pack(side=tk.RIGHT, padx=20, pady=15)
        
        tk.Label(mode_frame, text="Mode:", bg=ModernTheme.COLORS['bg_sidebar'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=5)
        
        retail_btn = tk.Button(mode_frame, text="Retail", command=lambda: self._switch_mode("Retail"),
                              bg=ModernTheme.COLORS['bg_primary'], fg=ModernTheme.COLORS['text_primary'],
                              font=ModernTheme.FONTS['small'], relief=tk.FLAT, padx=10, pady=5)
        retail_btn.pack(side=tk.LEFT, padx=2)
        
        quant_btn = tk.Button(mode_frame, text="Quant", command=lambda: self._switch_mode("Quant"),
                             bg=ModernTheme.COLORS['bg_input'], fg=ModernTheme.COLORS['text_secondary'],
                             font=ModernTheme.FONTS['small'], relief=tk.FLAT, padx=10, pady=5)
        quant_btn.pack(side=tk.LEFT, padx=2)
        
        self.mode_buttons = {'retail': retail_btn, 'quant': quant_btn}
        
        # Status indicator (will show market status)
        self.status_label = tk.Label(topbar, text="● Ready",
                                    bg=ModernTheme.COLORS['bg_sidebar'],
                                    fg=ModernTheme.COLORS['success'],
                                    font=ModernTheme.FONTS['body'])
        self.status_label.pack(side=tk.RIGHT, padx=20, pady=15)
        
        # Update market status on startup
        self._update_market_status()
        
        # Progress bar
        self.progress = ttk.Progressbar(topbar, mode='determinate', length=200, maximum=100)
        self.progress.pack(side=tk.RIGHT, padx=10, pady=15)
        self.progress['value'] = 0
        
        # Time
        self.time_label = tk.Label(topbar, text="",
                                   bg=ModernTheme.COLORS['bg_sidebar'],
                                   fg=ModernTheme.COLORS['text_secondary'],
                                   font=ModernTheme.FONTS['body'])
        self.time_label.pack(side=tk.RIGHT, padx=20, pady=15)
        self._update_time()
    
    def _build_sidebar(self, parent):
        """Build sidebar navigation"""
        sidebar = tk.Frame(parent, bg=ModernTheme.COLORS['bg_sidebar'], width=250)
        sidebar.pack(side=tk.LEFT, fill=tk.Y)
        sidebar.pack_propagate(False)
        
        # Navigation buttons
        nav_items = [
            ("🏠 Dashboard", self._show_dashboard),
            ("💡 Trade Ideas", self._show_trade_ideas),
            ("⚡ Intraday Signals", self._show_intraday_signals),
            ("📈 Options", self._show_options),
            ("💼 Portfolio", self._show_portfolio),
            ("🔬 Backtest", self._show_backtest),
            ("📊 History", self._show_history),
            ("🩺 System Status", self._show_system_status),
            ("⚙️ Settings", self._show_settings),
        ]
        
        self.nav_buttons = []
        for text, command in nav_items:
            btn = tk.Button(sidebar, text=text, command=command,
                           bg=ModernTheme.COLORS['bg_sidebar'],
                           fg=ModernTheme.COLORS['text_primary'],
                           font=ModernTheme.FONTS['body'],
                           anchor='w', relief=tk.FLAT, bd=0,
                           padx=20, pady=15,
                           activebackground=ModernTheme.COLORS['bg_hover'],
                           activeforeground=ModernTheme.COLORS['text_primary'])
            btn.pack(fill=tk.X)
            btn.bind('<Enter>', lambda e, b=btn: b.config(bg=ModernTheme.COLORS['bg_hover']))
            btn.bind('<Leave>', lambda e, b=btn: b.config(bg=ModernTheme.COLORS['bg_sidebar']))
            self.nav_buttons.append(btn)
        
        # Quick actions
        divider = tk.Frame(sidebar, bg=ModernTheme.COLORS['divider'], height=1)
        divider.pack(fill=tk.X, padx=20, pady=20)
        
        quick_label = tk.Label(sidebar, text="Quick Actions",
                              bg=ModernTheme.COLORS['bg_sidebar'],
                              fg=ModernTheme.COLORS['text_muted'],
                              font=ModernTheme.FONTS['small'])
        quick_label.pack(anchor='w', padx=20, pady=(0, 10))
        
        # Scan button
        scan_btn = ModernButton(sidebar, "🔍 Scan Market", 
                               command=self._scan_market,
                               width=200, height=45,
                               bg_color=ModernTheme.COLORS['bg_primary'])
        scan_btn.pack(padx=20, pady=10)
        
        # Refresh button
        refresh_btn = ModernButton(sidebar, "🔄 Refresh", 
                                  command=self._refresh_data,
                                  width=200, height=45,
                                  bg_color=ModernTheme.COLORS['bg_input'])
        refresh_btn.pack(padx=20, pady=10)
    
    def _build_content_area(self, parent):
        """Build main content area"""
        # Content frame with scrollbar
        content_frame = tk.Frame(parent, bg=ModernTheme.COLORS['bg_main'])
        content_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        
        # Canvas for scrolling
        self.content_canvas = tk.Canvas(content_frame, bg=ModernTheme.COLORS['bg_main'],
                                       highlightthickness=0)
        scrollbar = ttk.Scrollbar(content_frame, orient=tk.VERTICAL, 
                                  command=self.content_canvas.yview)
        self.scrollable_frame = tk.Frame(self.content_canvas, bg=ModernTheme.COLORS['bg_main'])
        
        self.scrollable_frame.bind('<Configure>', 
                                  lambda e: self.content_canvas.configure(
                                      scrollregion=self.content_canvas.bbox('all')))
        
        self._canvas_window = self.content_canvas.create_window(
            (0, 0), window=self.scrollable_frame, anchor='nw'
        )
        self.content_canvas.configure(yscrollcommand=scrollbar.set)
        
        self.content_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # Keep scrollable frame width synced to canvas width
        self.content_canvas.bind(
            "<Configure>",
            lambda e: self.content_canvas.itemconfig(self._canvas_window, width=e.width)
        )

        # Bind mousewheel
        self.content_canvas.bind_all('<MouseWheel>', 
                                    lambda e: self.content_canvas.yview_scroll(
                                        int(-1 * (e.delta / 120)), 'units'))
        
        # Container for current view
        self.current_view = None
        self._show_dashboard()
    
    def _clear_content(self):
        """Clear content area and cleanup resources"""
        # Clean up previous view
        self._cleanup_view()
        
        # Clear content area widgets
        try:
            if hasattr(self, 'current_view') and self._safe_widget_check(self.current_view):
                for widget in list(self.current_view.winfo_children()):
                    try:
                        widget.destroy()
                    except (tk.TclError, AttributeError):
                        pass
            self.current_view.destroy()
        except (tk.TclError, AttributeError):
            pass
        
        # Create new content view
        self.current_view = tk.Frame(self.scrollable_frame, bg=ModernTheme.COLORS['bg_main'])
        self.current_view.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)
    
    # ========================================================================
    # VIEWS
    # ========================================================================
    
    def _show_dashboard(self):
        """Show dashboard view"""
        self._clear_content()
        
        # Header with scan button
        header_frame = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        header_frame.pack(fill=tk.X, pady=(0, 20))
        
        header = tk.Label(header_frame, text="Dashboard",
                         bg=ModernTheme.COLORS['bg_main'],
                         fg=ModernTheme.COLORS['text_primary'],
                         font=ModernTheme.FONTS['title'], anchor='w')
        header.pack(side=tk.LEFT)
        
        # Scan button in header
        scan_btn = ModernButton(header_frame, "🔍 Scan Market",
                               command=self._scan_market,
                               width=150, height=40,
                               bg_color=ModernTheme.COLORS['bg_primary'])
        scan_btn.pack(side=tk.RIGHT, padx=10)
        
        # Stats row
        stats_frame = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        stats_frame.pack(fill=tk.X, pady=(0, 20))
        
        # Placeholder stats (will be updated async)
        self.dashboard_stats_frame = stats_frame
        self.dashboard_ideas_grid = None
        
        # Show loading state
        loading_label = tk.Label(stats_frame, text="Loading...",
                                bg=ModernTheme.COLORS['bg_main'],
                                fg=ModernTheme.COLORS['text_muted'],
                                font=ModernTheme.FONTS['body'])
        loading_label.pack(side=tk.LEFT, padx=10, fill=tk.BOTH, expand=True)
        
        # Recent trade ideas
        ideas_label = tk.Label(self.current_view, text="Recent Trade Ideas",
                              bg=ModernTheme.COLORS['bg_main'],
                              fg=ModernTheme.COLORS['text_primary'],
                              font=ModernTheme.FONTS['heading'], anchor='w')
        ideas_label.pack(fill=tk.X, pady=(20, 10))
        
        # Ideas grid
        self.ideas_grid = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        self.ideas_grid.pack(fill=tk.BOTH, expand=True)
        
        # Load dashboard data in background
        def load_dashboard_data():
            try:
                recent_signals = self.db.get_recent_signals(limit=100)
                total_signals = len(recent_signals)
                long_count = sum(1 for s in recent_signals if s.get('action') == 'LONG')
                short_count = sum(1 for s in recent_signals if s.get('action') == 'SHORT')
                avg_score = sum(abs(s.get('composite_score', 0)) for s in recent_signals) / total_signals if total_signals > 0 else 0
                
                # Update UI in main thread
                def update_ui():
                    try:
                        # Clear loading state
                        for widget in stats_frame.winfo_children():
                            widget.destroy()
                        
                        # Add stat cards
                        StatCard(stats_frame, "Total Signals", total_signals, 
                                color=ModernTheme.COLORS['text_accent']).pack(side=tk.LEFT, padx=10, fill=tk.BOTH, expand=True)
                        StatCard(stats_frame, "LONG Signals", long_count,
                                color=ModernTheme.COLORS['long']).pack(side=tk.LEFT, padx=10, fill=tk.BOTH, expand=True)
                        StatCard(stats_frame, "SHORT Signals", short_count,
                                color=ModernTheme.COLORS['short']).pack(side=tk.LEFT, padx=10, fill=tk.BOTH, expand=True)
                        StatCard(stats_frame, "Avg Score", f"{avg_score:.0f}",
                                color=ModernTheme.COLORS['text_primary']).pack(side=tk.LEFT, padx=10, fill=tk.BOTH, expand=True)
                        
                        # Update ideas grid if it exists
                        if hasattr(self, 'ideas_grid') and self.ideas_grid:
                            self._display_ideas_grid(recent_signals[:6])
                    except Exception as e:
                        logger.error(f"Error updating dashboard UI: {e}")
                
                self._safe_ui_update(update_ui)
            except Exception as e:
                logger.error(f"Error loading dashboard data: {e}")
        
        thread = threading.Thread(target=load_dashboard_data, daemon=True)
        thread.start()
        self._active_threads.add(thread)
        self._active_threads = {t for t in self._active_threads if t.is_alive()}
    
    def _show_trade_ideas(self):
        """Show trade ideas view"""
        self._clear_content()
        
        # Header with search
        header_frame = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        header_frame.pack(fill=tk.X, pady=(0, 20))
        
        title = tk.Label(header_frame, text="Trade Ideas",
                        bg=ModernTheme.COLORS['bg_main'],
                        fg=ModernTheme.COLORS['text_primary'],
                        font=ModernTheme.FONTS['title'], anchor='w')
        title.pack(side=tk.LEFT)

        # Quick scan button (user-friendly: no need to go back to Dashboard)
        scan_btn = ModernButton(header_frame, "🔍 Scan Market",
                               command=self._scan_market,
                               width=140, height=35,
                               bg_color=ModernTheme.COLORS['bg_primary'])
        scan_btn.pack(side=tk.LEFT, padx=15)
        
        # Search box with autocomplete for all NSE/BSE stocks
        search_frame = tk.Frame(header_frame, bg=ModernTheme.COLORS['bg_main'])
        search_frame.pack(side=tk.RIGHT, padx=10)
        
        tk.Label(search_frame, text="Search Stocks:", 
                bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=(0, 5))
        
        self.trade_ideas_search_var = tk.StringVar()
        search_combo = ttk.Combobox(search_frame, textvariable=self.trade_ideas_search_var,
                                   width=40, font=ModernTheme.FONTS['body'])
        search_combo.pack(side=tk.LEFT, padx=5)
        
        # Initialize with all stocks
        all_stocks = self._get_cached_stock_list(1000)
        stock_names = sorted([stock['name'] for stock in all_stocks[:1000]])
        search_combo['values'] = stock_names
        
        # Bind events
        search_combo.bind('<KeyRelease>', lambda e: self._on_trade_ideas_search_type(search_combo))
        search_combo.bind('<<ComboboxSelected>>', lambda e: self._on_trade_ideas_stock_selected())
        search_combo.bind('<Return>', lambda e: self._add_stock_from_trade_ideas_search())
        
        # Analyze button (runs full analysis for one stock)
        analyze_btn = ModernButton(search_frame, "🔎 Analyze",
                                  command=self._analyze_stock_from_trade_ideas_search,
                                  width=110, height=35,
                                  bg_color=ModernTheme.COLORS['bg_primary'])
        analyze_btn.pack(side=tk.LEFT, padx=5)

        # Add to watchlist button (doesn't scan immediately; scan is a separate action)
        add_btn = ModernButton(search_frame, "➕ Add",
                              command=self._add_stock_from_trade_ideas_search,
                              width=90, height=35,
                              bg_color=ModernTheme.COLORS['bg_input'])
        add_btn.pack(side=tk.LEFT, padx=5)
        
        # Clear button
        clear_btn = ModernButton(search_frame, "🗑️ Clear",
                                command=self._clear_trade_ideas,
                                width=100, height=35,
                                bg_color=ModernTheme.COLORS['error'])
        clear_btn.pack(side=tk.LEFT, padx=5)
        
        # Store reference
        self.trade_ideas_search_combo = search_combo
        
        # Filter buttons
        filter_frame = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        filter_frame.pack(fill=tk.X, pady=(0, 20))
        
        filter_buttons = [
            ("All", lambda: self._filter_by_action(None)),
            ("LONG", lambda: self._filter_by_action('LONG')),
            ("SHORT", lambda: self._filter_by_action('SHORT')),
            ("NEUTRAL", lambda: self._filter_by_action('NEUTRAL')),
        ]
        
        for text, command in filter_buttons:
            btn = ModernButton(filter_frame, text, command=command,
                              width=100, height=35,
                              bg_color=ModernTheme.COLORS['bg_input'])
            btn.pack(side=tk.LEFT, padx=5)
        
        # Enhanced filters
        enhanced_filter_frame = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        enhanced_filter_frame.pack(fill=tk.X, pady=(10, 20))
        
        tk.Label(enhanced_filter_frame, text="Score Filters:",
                bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['small']).pack(side=tk.LEFT, padx=(0, 10))
        
        # Min composite score
        tk.Label(enhanced_filter_frame, text="Min Score:",
                bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['small']).pack(side=tk.LEFT, padx=(0, 5))
        
        self.min_score_var = tk.StringVar(value="")
        min_score_entry = tk.Entry(enhanced_filter_frame, textvariable=self.min_score_var,
                                   width=8, font=ModernTheme.FONTS['small'])
        min_score_entry.pack(side=tk.LEFT, padx=(0, 10))
        min_score_entry.bind('<KeyRelease>', lambda e: self._apply_enhanced_filters())
        
        # Min fundamental score
        tk.Label(enhanced_filter_frame, text="Min Fund:",
                bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['small']).pack(side=tk.LEFT, padx=(0, 5))
        
        self.min_fund_var = tk.StringVar(value="")
        min_fund_entry = tk.Entry(enhanced_filter_frame, textvariable=self.min_fund_var,
                                  width=8, font=ModernTheme.FONTS['small'])
        min_fund_entry.pack(side=tk.LEFT, padx=(0, 10))
        min_fund_entry.bind('<KeyRelease>', lambda e: self._apply_enhanced_filters())
        
        # Min RS rating
        tk.Label(enhanced_filter_frame, text="Min RS:",
                bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['small']).pack(side=tk.LEFT, padx=(0, 5))
        
        self.min_rs_var = tk.StringVar(value="")
        min_rs_entry = tk.Entry(enhanced_filter_frame, textvariable=self.min_rs_var,
                                width=8, font=ModernTheme.FONTS['small'])
        min_rs_entry.pack(side=tk.LEFT, padx=(0, 10))
        min_rs_entry.bind('<KeyRelease>', lambda e: self._apply_enhanced_filters())
        
        # Clear filters button
        clear_btn = ModernButton(enhanced_filter_frame, "Clear Filters",
                                command=self._clear_enhanced_filters,
                                width=100, height=30,
                                bg_color=ModernTheme.COLORS['bg_input'])
        clear_btn.pack(side=tk.LEFT, padx=10)
        
        # Ideas container
        self.ideas_container = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        self.ideas_container.pack(fill=tk.BOTH, expand=True)
        
        # Display current ideas
        if self.current_trade_ideas:
            self._display_ideas_list(self.current_trade_ideas)
        else:
            self._show_empty_state("No trade ideas yet. Click 'Scan Market' to generate ideas.")
    
    def _show_intraday_signals(self):
        """Show intraday signals view with index selection"""
        self._clear_content()
        
        # Header
        header_frame = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        header_frame.pack(fill=tk.X, pady=(0, 20))
        
        title = tk.Label(header_frame, text="⚡ Intraday Signals",
                        bg=ModernTheme.COLORS['bg_main'],
                        fg=ModernTheme.COLORS['text_primary'],
                        font=ModernTheme.FONTS['title'], anchor='w')
        title.pack(side=tk.LEFT)
        
        # Market overview button
        overview_btn = ModernButton(header_frame, "📊 Market Overview",
                                   command=self._show_intraday_overview,
                                   width=150, height=35,
                                   bg_color=ModernTheme.COLORS['bg_primary'])
        overview_btn.pack(side=tk.RIGHT, padx=10)
        
        # Search mode selection
        mode_card = Card(self.current_view, "Search Mode", padding=20)
        mode_card.pack(fill=tk.X, pady=(0, 20))
        
        mode_frame = tk.Frame(mode_card, bg=mode_card['bg'])
        mode_frame.pack(fill=tk.X, padx=20, pady=10)
        
        self.intraday_search_mode = tk.StringVar(value="index")
        tk.Radiobutton(mode_frame, text="Search by Index", variable=self.intraday_search_mode,
                      value="index", bg=mode_card['bg'], fg=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body'], selectcolor=ModernTheme.COLORS['bg_input'],
                      command=self._toggle_intraday_search_mode).pack(side=tk.LEFT, padx=10)
        tk.Radiobutton(mode_frame, text="Search Individual Stock", variable=self.intraday_search_mode,
                      value="stock", bg=mode_card['bg'], fg=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body'], selectcolor=ModernTheme.COLORS['bg_input'],
                      command=self._toggle_intraday_search_mode).pack(side=tk.LEFT, padx=10)
        
        # Create both cards (stock card first for proper ordering)
        # Individual stock search card (initially hidden)
        stock_card = Card(self.current_view, "Search Individual Stock", padding=20)
        stock_card.pack_forget()  # Hide initially
        self.intraday_stock_card = stock_card
        
        stock_frame = tk.Frame(stock_card, bg=stock_card['bg'])
        stock_frame.pack(fill=tk.X, padx=20, pady=20)
        
        # Search instruction
        instruction_label = tk.Label(stock_frame, 
                                    text="Type company name or symbol to search (e.g., 'Reliance', 'TCS', 'HDFC Bank'):",
                                    bg=stock_card['bg'],
                                    fg=ModernTheme.COLORS['text_secondary'],
                                    font=ModernTheme.FONTS['small'],
                                    anchor='w')
        instruction_label.pack(fill=tk.X, pady=(0, 10))
        
        # Search input frame
        search_input_frame = tk.Frame(stock_frame, bg=stock_card['bg'])
        search_input_frame.pack(fill=tk.X, pady=(0, 10))
        
        tk.Label(search_input_frame, text="Search:", bg=stock_card['bg'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=(0, 10))
        
        self.intraday_stock_search_var = tk.StringVar()
        stock_search_combo = ttk.Combobox(search_input_frame, 
                                         textvariable=self.intraday_stock_search_var,
                                         width=50, 
                                         font=ModernTheme.FONTS['body'],
                                         state='normal')
        stock_search_combo.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)
        
        # Loading label
        self.intraday_stock_loading_label = tk.Label(search_input_frame,
                                                     text="Loading stocks...",
                                                     bg=stock_card['bg'],
                                                     fg=ModernTheme.COLORS['text_muted'],
                                                     font=ModernTheme.FONTS['small'])
        self.intraday_stock_loading_label.pack(side=tk.LEFT, padx=10)
        
        # Selected stock display
        selected_frame = tk.Frame(stock_frame, bg=stock_card['bg'])
        selected_frame.pack(fill=tk.X, pady=(10, 0))
        
        self.intraday_selected_stock_label = tk.Label(selected_frame,
                                                      text="No stock selected",
                                                      bg=stock_card['bg'],
                                                      fg=ModernTheme.COLORS['text_muted'],
                                                      font=ModernTheme.FONTS['small'],
                                                      anchor='w')
        self.intraday_selected_stock_label.pack(fill=tk.X)
        
        # Bind events
        stock_search_combo.bind('<KeyRelease>', lambda e: self._on_intraday_stock_search_type(stock_search_combo))
        stock_search_combo.bind('<<ComboboxSelected>>', lambda e: self._on_intraday_stock_selected())
        stock_search_combo.bind('<FocusIn>', lambda e: self._on_intraday_stock_focus_in(stock_search_combo))
        
        self.intraday_stock_search_combo = stock_search_combo
        
        # Load stocks in background
        self._load_intraday_stock_list()
        
        # Index selection card
        index_card = Card(self.current_view, "Select Index", padding=20)
        index_card.pack(fill=tk.X, pady=(0, 20))
        self.intraday_index_card = index_card
        
        index_frame = tk.Frame(index_card, bg=index_card['bg'])
        index_frame.pack(fill=tk.X, padx=20, pady=20)
        
        tk.Label(index_frame, text="Index:", bg=index_card['bg'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=5)
        
        # Get available indices
        indices = self.index_data.get_available_indices()
        index_names = [f"{idx['name']} ({idx['exchange']})" for idx in indices]
        
        self.intraday_index_var = tk.StringVar()
        index_combo = ttk.Combobox(index_frame, textvariable=self.intraday_index_var,
                                  values=index_names, width=40, font=ModernTheme.FONTS['body'],
                                  state='readonly')
        index_combo.pack(side=tk.LEFT, padx=5)
        index_combo.set(index_names[0] if index_names else "")
        
        # Exchange filter
        tk.Label(index_frame, text="Exchange:", bg=index_card['bg'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=(20, 5))
        
        self.intraday_exchange_var = tk.StringVar(value="ALL")
        exchange_combo = ttk.Combobox(index_frame, textvariable=self.intraday_exchange_var,
                                     values=["ALL", "NSE", "BSE"], width=15,
                                     font=ModernTheme.FONTS['body'], state='readonly')
        exchange_combo.pack(side=tk.LEFT, padx=5)
        
        # Store reference
        self.intraday_index_combo = index_combo
        
        # Days to keep option
        settings_frame = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        settings_frame.pack(fill=tk.X, pady=(0, 20))
        
        tk.Label(settings_frame, text="Days to Keep Signals:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=5)
        
        self.intraday_days_to_keep_var = tk.StringVar(value="7")
        days_spinbox = tk.Spinbox(settings_frame, from_=1, to=365, textvariable=self.intraday_days_to_keep_var,
                                 width=10, font=ModernTheme.FONTS['body'],
                                 bg=ModernTheme.COLORS['bg_input'],
                                 fg=ModernTheme.COLORS['text_primary'],
                                 selectbackground=ModernTheme.COLORS['bg_primary'])
        days_spinbox.pack(side=tk.LEFT, padx=5)
        
        tk.Label(settings_frame, text="(Signals older than this will be removed)", 
                bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_muted'],
                font=ModernTheme.FONTS['small']).pack(side=tk.LEFT, padx=10)
        
        # Generate button (shared for both modes)
        action_frame = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        action_frame.pack(fill=tk.X, pady=(0, 20))
        
        generate_btn = ModernButton(action_frame, "🚀 Generate Signals",
                                   command=self._generate_intraday_signals,
                                   width=150, height=35,
                                   bg_color=ModernTheme.COLORS['bg_primary'])
        generate_btn.pack(side=tk.LEFT, padx=5)
        
        # Filter buttons
        filter_frame = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        filter_frame.pack(fill=tk.X, pady=(0, 20))
        
        filter_buttons = [
            ("All", lambda: self._filter_intraday_by_action(None)),
            ("LONG", lambda: self._filter_intraday_by_action('LONG')),
            ("SHORT", lambda: self._filter_intraday_by_action('SHORT')),
            ("NEUTRAL", lambda: self._filter_intraday_by_action('NEUTRAL')),
        ]
        
        for text, command in filter_buttons:
            btn = ModernButton(filter_frame, text, command=command,
                              width=100, height=35,
                              bg_color=ModernTheme.COLORS['bg_input'])
            btn.pack(side=tk.LEFT, padx=5)
        
        # Signals container
        self.intraday_signals_container = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        self.intraday_signals_container.pack(fill=tk.BOTH, expand=True)
        
        # Store signals
        self.current_intraday_signals = []
        self.intraday_filtered_signals = []
        
        # Show empty state
        self._show_intraday_empty_state("Select an index and click 'Generate Signals' to get intraday trading signals.")
    
    def _show_intraday_overview(self):
        """Show market overview popup"""
        popup = tk.Toplevel(self.root)
        popup.title("Market Overview")
        popup.geometry("800x600")
        popup.configure(bg=ModernTheme.COLORS['bg_main'])
        
        header = tk.Label(popup, text="Market Overview",
                         bg=ModernTheme.COLORS['bg_main'],
                         fg=ModernTheme.COLORS['text_primary'],
                         font=ModernTheme.FONTS['title'])
        header.pack(pady=20)
        
        text_widget = scrolledtext.ScrolledText(popup,
                                               bg=ModernTheme.COLORS['bg_card'],
                                               fg=ModernTheme.COLORS['text_primary'],
                                               font=ModernTheme.FONTS['mono'],
                                               wrap=tk.WORD, relief=tk.FLAT, bd=10)
        text_widget.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)
        text_widget.insert(tk.END, "Loading market overview...\n\n")
        
        def load_overview():
            try:
                overview = self.intraday_generator.get_market_overview()

                def update_ui():
                    try:
                        text_widget.delete(1.0, tk.END)
                        text_widget.insert(tk.END, f"Market Overview - {overview.get('timestamp', '')}\n")
                        text_widget.insert(tk.END, "="*60 + "\n\n")
                        
                        text_widget.insert(tk.END, f"Overall Sentiment: {overview.get('overall_sentiment', 'N/A')}\n")
                        text_widget.insert(tk.END, f"Recommendation: {overview.get('recommendation', 'N/A')}\n")
                        text_widget.insert(tk.END, f"Global Sentiment Score: {overview.get('global_sentiment_score', 0):.1f}/100\n\n")
                        
                        if 'global_markets' in overview:
                            text_widget.insert(tk.END, "Global Markets:\n")
                            if 'sgx_nifty' in overview['global_markets']:
                                sgx = overview['global_markets']['sgx_nifty']
                                text_widget.insert(tk.END, f"  SGX Nifty: ₹{sgx['price']:.2f} ({sgx['change_pct']:+.2f}%)\n")
                            if 'dow_futures' in overview['global_markets']:
                                dow = overview['global_markets']['dow_futures']
                                text_widget.insert(tk.END, f"  Dow Futures: ${dow['price']:.2f} ({dow['change_pct']:+.2f}%)\n")
                            text_widget.insert(tk.END, "\n")
                        
                        if 'vix' in overview.get('volatility', {}):
                            vix = overview['volatility']['vix']
                            text_widget.insert(tk.END, f"Volatility:\n")
                            text_widget.insert(tk.END, f"  India VIX: {vix['vix']:.2f} ({vix['change_pct']:+.2f}%) - {vix['sentiment']}\n\n")
                        
                        if 'market_breadth' in overview:
                            breadth = overview['market_breadth']
                            text_widget.insert(tk.END, f"Market Breadth:\n")
                            text_widget.insert(tk.END, f"  Advancers: {breadth['advancers']} | Decliners: {breadth['decliners']}\n")
                            text_widget.insert(tk.END, f"  A/D Ratio: {breadth['advance_decline_ratio']:.2f}\n\n")
                        
                        if 'fii_dii' in overview:
                            fii_dii = overview['fii_dii']
                            text_widget.insert(tk.END, f"FII/DII Activity:\n")
                            text_widget.insert(tk.END, f"  FII Net: ₹{fii_dii.get('fii_net', 0):,.2f} Cr\n")
                            text_widget.insert(tk.END, f"  DII Net: ₹{fii_dii.get('dii_net', 0):,.2f} Cr\n")
                            if 'source' in fii_dii:
                                text_widget.insert(tk.END, f"  Source: {fii_dii['source'].upper()}\n")
                            text_widget.insert(tk.END, "\n")
                        
                        if 'indices' in overview and overview['indices']:
                            text_widget.insert(tk.END, "Market Indices:\n")
                            for name, idx_data in overview['indices'].items():
                                if idx_data:
                                    source = idx_data.get('source', 'unknown')
                                    text_widget.insert(tk.END, f"  {name}: {idx_data['price']:.2f} ({idx_data['change_pct']:+.2f}%) [{source}]\n")
                            text_widget.insert(tk.END, "\n")
                        
                        if 'news' in overview and overview['news']:
                            text_widget.insert(tk.END, "Latest Market News:\n")
                            for i, article in enumerate(overview['news'][:5], 1):
                                text_widget.insert(tk.END, f"  {i}. {article.get('title', 'N/A')}\n")
                                if article.get('link'):
                                    text_widget.insert(tk.END, f"     {article['link']}\n")
                            text_widget.insert(tk.END, "\n")
                        
                        if 'data_sources' in overview and overview['data_sources']:
                            text_widget.insert(tk.END, f"Data Sources: {', '.join(overview['data_sources'])}\n")
                    except Exception as e:
                        try:
                            text_widget.insert(tk.END, f"\nError: {e}")
                        except Exception:
                            pass

                self._safe_ui_update(update_ui)
            except Exception as e:
                err_msg = str(e)
                self._safe_ui_update(lambda: text_widget.insert(tk.END, f"\nError: {err_msg}"))
        
        thread = threading.Thread(target=load_overview, daemon=True)
        thread.start()
        self._active_threads.add(thread)
        self._active_threads = {t for t in self._active_threads if t.is_alive()}
    
    def _toggle_intraday_search_mode(self):
        """Toggle between index and individual stock search"""
        mode = self.intraday_search_mode.get()
        if mode == "index":
            self.intraday_stock_card.pack_forget()
            self.intraday_index_card.pack(fill=tk.X, pady=(0, 20))
        else:
            self.intraday_index_card.pack_forget()
            self.intraday_stock_card.pack(fill=tk.X, pady=(0, 20))
    
    def _load_intraday_stock_list(self):
        """Load stock list in background for intraday search"""
        def load_stocks():
            try:
                # Load ALL stocks without limit
                all_stocks = self._get_cached_stock_list(max_items=None)  # None = no limit
                stock_names = sorted([stock['name'] for stock in all_stocks])
                
                # Update UI on main thread
                self._safe_ui_update(self._update_intraday_stock_list, stock_names, all_stocks)
            except Exception as e:
                logger.error(f"Error loading stock list: {e}")
                self._safe_ui_update(self._update_intraday_stock_list_error, str(e))
        
        threading.Thread(target=load_stocks, daemon=True).start()
    
    def _update_intraday_stock_list(self, stock_names, all_stocks=None):
        """Update stock list in combobox"""
        try:
            if hasattr(self, 'intraday_stock_search_combo'):
                # Store full stock list for searching
                self.intraday_stock_search_combo['values'] = stock_names
                if all_stocks:
                    # Store full stock data for symbol lookup
                    self._intraday_full_stock_list = all_stocks
                
                if hasattr(self, 'intraday_stock_loading_label'):
                    count = len(stock_names)
                    self.intraday_stock_loading_label.config(
                        text=f"✓ {count:,} stocks loaded",
                        fg=ModernTheme.COLORS.get('success', '#28a745')
                    )
        except Exception as e:
            logger.error(f"Error updating stock list: {e}")
    
    def _update_intraday_stock_list_error(self, error_msg):
        """Update loading label with error"""
        try:
            if hasattr(self, 'intraday_stock_loading_label'):
                self.intraday_stock_loading_label.config(
                    text=f"Error loading stocks",
                    fg=ModernTheme.COLORS.get('error', '#dc3545')
                )
        except Exception:
            pass
    
    def _on_intraday_stock_focus_in(self, combo):
        """Handle focus in on stock search"""
        # Show initial suggestions when user clicks
        value = self.intraday_stock_search_var.get().strip()
        if not value:
            # Show popular stocks
            popular_stocks = [
                'RELIANCE', 'TCS', 'HDFC Bank', 'Infosys', 'ICICI Bank',
                'Hindustan Unilever', 'Bharti Airtel', 'ITC', 'Bajaj Finance', 'State Bank of India'
            ]
            combo['values'] = popular_stocks[:20]
    
    def _on_intraday_stock_search_type(self, combo):
        """Filter stock search combobox as user types"""
        value = self.intraday_stock_search_var.get().strip()
        if not value:
            # Show popular stocks when empty
            popular_stocks = [
                'RELIANCE', 'TCS', 'HDFC Bank', 'Infosys', 'ICICI Bank',
                'Hindustan Unilever', 'Bharti Airtel', 'ITC', 'Bajaj Finance', 'State Bank of India'
            ]
            combo['values'] = popular_stocks[:20]
            return
        
        value_lower = value.lower()
        # Get all stocks without limit for search
        all_stocks = self._get_cached_stock_list(max_items=None)
        
        # Search in both name and symbol
        filtered = []
        for stock in all_stocks:
            name = stock.get('name', '')
            symbol = stock.get('symbol', '')
            if (value_lower in name.lower() or 
                value_lower in symbol.upper() or
                value_lower in symbol.replace('.NS', '').replace('.BO', '').upper()):
                # Format: "Company Name (SYMBOL)"
                display_name = f"{name} ({symbol})"
                filtered.append(display_name)
                if len(filtered) >= 50:  # Limit to 50 suggestions
                    break
        
        combo['values'] = filtered
        
        # Auto-select if only one match
        if len(filtered) == 1 and value_lower in filtered[0].lower():
            combo.set(filtered[0])
            self._on_intraday_stock_selected()
    
    def _on_intraday_stock_selected(self):
        """Handle stock selection"""
        selected = self.intraday_stock_search_var.get()
        if selected and hasattr(self, 'intraday_selected_stock_label'):
            # Extract symbol if format is "Name (SYMBOL)"
            if '(' in selected and ')' in selected:
                self.intraday_selected_stock_label.config(
                    text=f"Selected: {selected}",
                    fg=ModernTheme.COLORS['text_primary']
                )
            else:
                self.intraday_selected_stock_label.config(
                    text=f"Selected: {selected}",
                    fg=ModernTheme.COLORS['text_primary']
                )
    
    def _generate_intraday_signals(self):
        """Generate intraday signals for selected index or individual stock"""
        mode = self.intraday_search_mode.get()
        
        if mode == "index":
            index_name = self.intraday_index_var.get()
            if not index_name:
                messagebox.showwarning("No Index Selected", "Please select an index first.")
                return
            
            # Extract index name (remove exchange part)
            index_name = index_name.split(' (')[0]
            
            # Determine symbols to scan
            symbols = None  # Will be fetched from index
        else:
            # Individual stock mode
            stock_input = self.intraday_stock_search_var.get().strip()
            if not stock_input:
                messagebox.showwarning("No Stock Selected", "Please search and select a stock first.")
                return
            
            # Extract symbol if format is "Name (SYMBOL)"
            if '(' in stock_input and ')' in stock_input:
                symbol = stock_input.split('(')[1].split(')')[0].strip()
                stock_name = stock_input.split('(')[0].strip()
            else:
                # Try to find by name - search all stocks
                all_stocks = self._get_cached_stock_list(max_items=None)
                stock_info = next((s for s in all_stocks 
                                 if s['name'].upper() == stock_input.upper() or 
                                    s['symbol'].upper() == stock_input.upper()), None)
                if not stock_info:
                    messagebox.showerror("Stock Not Found", 
                                       f"Could not find stock: {stock_input}\n\n"
                                       "Please search by company name or symbol (e.g., 'RELIANCE' or 'TCS')")
                    return
                symbol = stock_info['symbol']
                stock_name = stock_info['name']
            
            # Validate symbol
            if not symbol:
                messagebox.showerror("Invalid Stock", "Could not determine stock symbol. Please try again.")
                return
            
            symbols = [symbol]
            index_name = None
            
            # Show confirmation
            logger.info(f"Generating intraday signal for {stock_name} ({symbol})")
        
        # Clear container
        for widget in self.intraday_signals_container.winfo_children():
            widget.destroy()
        
        # Show loading with progress
        loading_frame = tk.Frame(self.intraday_signals_container,
                                bg=ModernTheme.COLORS['bg_main'])
        loading_frame.pack(pady=50, fill=tk.BOTH, expand=True)
        
        loading_label = tk.Label(loading_frame,
                                text="Fetching market data...",
                                bg=ModernTheme.COLORS['bg_main'],
                                fg=ModernTheme.COLORS['text_primary'],
                                font=(ModernTheme.FONTS['body'][0], 12, 'bold'))
        loading_label.pack(pady=10)
        
        progress_label = tk.Label(loading_frame,
                                 text="Initializing...",
                                 bg=ModernTheme.COLORS['bg_main'],
                                 fg=ModernTheme.COLORS['text_secondary'],
                                 font=ModernTheme.FONTS['body'])
        progress_label.pack(pady=5)
        
        # Progress bar
        progress_var = tk.DoubleVar()
        progress_bar = ttk.Progressbar(loading_frame,
                                          variable=progress_var,
                                          maximum=100,
                                          length=400,
                                          mode='determinate')
        progress_bar.pack(pady=10)
        
        # Store references for updates
        self.intraday_progress_label = progress_label
        self.intraday_progress_bar = progress_bar
        self.intraday_progress_var = progress_var
        self.intraday_loading_frame = loading_frame
        
        def progress_callback(completed, total, symbol):
            """Update progress in GUI"""
            percent = (completed / total) * 100 if total > 0 else 0
            # Update loading text when first stock starts processing
            if completed == 1:
                self._safe_ui_update(update_loading_text, f"Processing {total} stocks...")
            self._safe_ui_update(self._update_intraday_progress, completed, total, symbol, percent)
        
        def update_loading_text(text):
            """Update loading text"""
            try:
                if hasattr(self, 'intraday_loading_frame') and self._safe_widget_check(self.intraday_loading_frame):
                    for widget in self.intraday_loading_frame.winfo_children():
                        if isinstance(widget, tk.Label) and widget.cget('font')[1] == 12:
                            widget.config(text=text)
            except (tk.TclError, AttributeError):
                pass
        
        def generate():
            try:
                # Update to show market data fetching
                self._safe_ui_update(update_loading_text, "Fetching market data...")
                
                if symbols:
                    # Individual stock mode
                    signals = self.intraday_generator.generate_signals_batch(
                        symbols,
                        progress_callback=progress_callback
                    )
                else:
                    # Index mode
                    signals = self.intraday_generator.generate_signals_from_index(
                        index_name, 
                        progress_callback=progress_callback
                    )
                
                # Clean up old signals based on days to keep
                try:
                    days_to_keep = int(self.intraday_days_to_keep_var.get())
                    if days_to_keep > 0:
                        from datetime import datetime, timedelta
                        cutoff_date = datetime.now() - timedelta(days=days_to_keep)
                        signals = [s for s in signals 
                                 if datetime.fromisoformat(s.get('timestamp', datetime.now().isoformat()).replace('Z', '+00:00')) >= cutoff_date]
                except Exception as e:
                    logger.warning(f"Error filtering signals by date: {e}")
                
                # Update to show completion
                self._safe_ui_update(update_loading_text, "Generating signals...")
                
                self.current_intraday_signals = signals
                self.intraday_filtered_signals = signals
                
                # Update UI in main thread
                self._safe_ui_update(self._display_intraday_signals, signals)
            except Exception as e:
                logger.error(f"Error generating intraday signals: {e}", exc_info=True)
                err_msg = str(e)
                self._safe_ui_update(lambda: messagebox.showerror("Error", f"Failed to generate signals: {err_msg}"))
                self._safe_ui_update(self._show_intraday_empty_state, "Error generating signals. Please try again.")
        
        thread = threading.Thread(target=generate, daemon=True)
        thread.start()
        self._active_threads.add(thread)
        self._active_threads = {t for t in self._active_threads if t.is_alive()}
    
    def _update_intraday_progress(self, completed, total, symbol, percent):
        """Update progress display"""
        try:
            if hasattr(self, 'intraday_progress_label') and self._safe_widget_check(self.intraday_progress_label):
                self.intraday_progress_label.config(
                    text=f"Processing {symbol}... ({completed}/{total} stocks)"
                )
            if hasattr(self, 'intraday_progress_var'):
                self.intraday_progress_var.set(percent)
        except (tk.TclError, AttributeError):
            pass  # Widget was destroyed
    
    def _display_intraday_signals(self, signals):
        """Display intraday signals"""
        # Clear container
        for widget in self.intraday_signals_container.winfo_children():
            widget.destroy()
        
        if not signals:
            self._show_intraday_empty_state("No signals generated. Please try again.")
            return
        
        # Filter by exchange if needed
        exchange_filter = self.intraday_exchange_var.get()
        if exchange_filter != "ALL":
            filtered = []
            for signal in signals:
                symbol = signal.get('symbol', '')
                exchange = self.index_data.get_stock_exchange(symbol)
                if exchange == exchange_filter:
                    filtered.append(signal)
            signals = filtered
        
        # Sort by confidence
        signals.sort(key=lambda x: x.get('confidence', 0), reverse=True)
        
        # Display signals
        for signal in signals:
            card = TradeIdeaCard(self.intraday_signals_container, signal,
                                on_click=lambda s=signal: self._show_idea_details(s),
                                selected_stocks=self.selected_stocks,
                                stock_lookup=self.stock_lookup,
                                padding=15)
            card.pack(fill=tk.X, pady=10)
    
    def _filter_intraday_by_action(self, action):
        """Filter intraday signals by action"""
        if not self.current_intraday_signals:
            return
        
        if action is None:
            self.intraday_filtered_signals = self.current_intraday_signals
        else:
            self.intraday_filtered_signals = [s for s in self.current_intraday_signals 
                                             if s.get('final_signal') == action]
        
        self._display_intraday_signals(self.intraday_filtered_signals)
    
    def _show_intraday_empty_state(self, message):
        """Show empty state for intraday signals"""
        for widget in self.intraday_signals_container.winfo_children():
            widget.destroy()
        
        empty_label = tk.Label(self.intraday_signals_container,
                              text=message,
                              bg=ModernTheme.COLORS['bg_main'],
                              fg=ModernTheme.COLORS['text_secondary'],
                              font=ModernTheme.FONTS['body'])
        empty_label.pack(pady=50)
    
    def _show_options(self):
        """Show options view with symbol search"""
        self._clear_content()
        
        header = tk.Label(self.current_view, text="Options Analysis",
                         bg=ModernTheme.COLORS['bg_main'],
                         fg=ModernTheme.COLORS['text_primary'],
                         font=ModernTheme.FONTS['title'], anchor='w')
        header.pack(fill=tk.X, pady=(0, 20))
        
        # Symbol input with search
        input_card = Card(self.current_view, "Load Option Chain", padding=20)
        input_card.pack(fill=tk.X, pady=(0, 20))
        
        input_frame = tk.Frame(input_card, bg=input_card['bg'])
        input_frame.pack(fill=tk.X, padx=20, pady=20)
        
        # Company name search
        search_row1 = tk.Frame(input_frame, bg=input_card['bg'])
        search_row1.pack(fill=tk.X, pady=5)
        
        tk.Label(search_row1, text="Company Name:", bg=input_card['bg'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=5)
        
        self.options_search_var = tk.StringVar()
        options_search_combo = ttk.Combobox(search_row1, textvariable=self.options_search_var,
                                           width=35, font=ModernTheme.FONTS['body'])
        options_search_combo.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)
        
        # Initialize with stocks + indices (limit to 1000 for performance)
        all_stocks = self._get_cached_stock_list(1000)
        stock_names = []
        for stock in all_stocks[:1000]:
            name = stock.get('name', '')
            symbol = stock.get('symbol', '')
            exchange = stock.get('exchange', '')
            if not name:
                continue
            if symbol and exchange:
                display_name = f"{name} ({format_symbol_display(symbol)}) [{exchange}]"
            elif symbol:
                display_name = f"{name} ({format_symbol_display(symbol)})"
            else:
                display_name = name
            stock_names.append(display_name)
        # Add indices for easy access (e.g., NIFTY, BANKNIFTY)
        try:
            indices = self.index_data.get_available_indices()
            for idx in indices:
                name = idx.get('name', '')
                symbol = idx.get('symbol', '')
                exchange = idx.get('exchange', '')
                if name and symbol:
                    stock_names.append(f"{name} ({format_symbol_display(symbol)}) [{exchange}]")
        except Exception:
            pass
        options_search_combo['values'] = sorted(stock_names)
        options_search_combo.bind('<KeyRelease>', lambda e: self._on_options_search_type(options_search_combo))
        options_search_combo.bind('<<ComboboxSelected>>', lambda e: self._on_options_stock_selected())
        
        # Direct symbol input
        search_row2 = tk.Frame(input_frame, bg=input_card['bg'])
        search_row2.pack(fill=tk.X, pady=5)
        
        tk.Label(search_row2, text="OR Symbol:", bg=input_card['bg'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=5)
        
        self.options_symbol_var = tk.StringVar()
        symbol_entry = tk.Entry(search_row2, textvariable=self.options_symbol_var,
                               bg=ModernTheme.COLORS['bg_input'],
                               fg=ModernTheme.COLORS['text_primary'],
                               font=ModernTheme.FONTS['body'],
                               width=30, relief=tk.FLAT, bd=5)
        symbol_entry.pack(side=tk.LEFT, padx=5)
        symbol_entry.bind('<Return>', lambda e: self._load_option_chain_from_input())
        
        load_btn = ModernButton(search_row2, "Load Option Chain", 
                               command=self._load_option_chain_from_input,
                               width=150, height=35,
                               bg_color=ModernTheme.COLORS['bg_primary'])
        load_btn.pack(side=tk.LEFT, padx=10)
        
        # Results area
        self.options_results = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        self.options_results.pack(fill=tk.BOTH, expand=True)
    
    def _show_backtest(self):
        """Show backtest view with symbol search"""
        self._clear_content()
        
        header = tk.Label(self.current_view, text="Strategy Backtesting",
                         bg=ModernTheme.COLORS['bg_main'],
                         fg=ModernTheme.COLORS['text_primary'],
                         font=ModernTheme.FONTS['title'], anchor='w')
        header.pack(fill=tk.X, pady=(0, 20))
        
        # Backtest form
        form_card = Card(self.current_view, "Backtest Configuration", padding=20)
        form_card.pack(fill=tk.X, pady=(0, 20))
        
        form_frame = tk.Frame(form_card, bg=form_card['bg'])
        form_frame.pack(fill=tk.X, padx=20, pady=20)
        
        # Symbol - Company name search
        search_row1 = tk.Frame(form_frame, bg=form_card['bg'])
        search_row1.pack(fill=tk.X, pady=10)
        
        tk.Label(search_row1, text="Company Name:", bg=form_card['bg'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=5)
        
        self.backtest_search_var = tk.StringVar()
        backtest_search_combo = ttk.Combobox(search_row1, textvariable=self.backtest_search_var,
                                            width=35, font=ModernTheme.FONTS['body'])
        backtest_search_combo.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)
        
        # Initialize with all stocks (limit to 1000 for performance)
        all_stocks = self._get_cached_stock_list(1000)
        stock_names = sorted([stock['name'] for stock in all_stocks[:1000]])
        backtest_search_combo['values'] = stock_names
        backtest_search_combo.bind('<KeyRelease>', lambda e: self._on_backtest_search_type(backtest_search_combo))
        backtest_search_combo.bind('<<ComboboxSelected>>', lambda e: self._on_backtest_stock_selected())
        
        # Symbol - Direct input
        search_row2 = tk.Frame(form_frame, bg=form_card['bg'])
        search_row2.pack(fill=tk.X, pady=10)
        
        tk.Label(search_row2, text="OR Symbol:", bg=form_card['bg'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=5)
        
        self.backtest_symbol_var = tk.StringVar()
        symbol_entry = tk.Entry(search_row2, textvariable=self.backtest_symbol_var,
                               bg=ModernTheme.COLORS['bg_input'],
                               fg=ModernTheme.COLORS['text_primary'],
                               font=ModernTheme.FONTS['body'], width=30, relief=tk.FLAT, bd=5)
        symbol_entry.pack(side=tk.LEFT, padx=5)
        
        # Strategy
        strategy_row = tk.Frame(form_frame, bg=form_card['bg'])
        strategy_row.pack(fill=tk.X, pady=10)
        
        tk.Label(strategy_row, text="Strategy:", bg=form_card['bg'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=5)
        
        strategy_var = tk.StringVar(value="RSI > 30")
        strategy_combo = ttk.Combobox(strategy_row, textvariable=strategy_var,
                                     values=["RSI > 30", "RSI < 70", "SMA Crossover"],
                                     width=30, state='readonly', font=ModernTheme.FONTS['body'])
        strategy_combo.pack(side=tk.LEFT, padx=5)
        
        # Run button
        run_btn = ModernButton(form_frame, "Run Backtest",
                              command=lambda: self._run_backtest_from_input(strategy_var.get()),
                              width=150, height=40,
                              bg_color=ModernTheme.COLORS['bg_primary'])
        run_btn.pack(pady=20)
        
        # Results area
        self.backtest_results = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        self.backtest_results.pack(fill=tk.BOTH, expand=True)
    
    def _show_history(self):
        """Show history view"""
        self._clear_content()
        
        header_frame = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        header_frame.pack(fill=tk.X, pady=(0, 20))
        
        title = tk.Label(header_frame, text="History",
                        bg=ModernTheme.COLORS['bg_main'],
                        fg=ModernTheme.COLORS['text_primary'],
                        font=ModernTheme.FONTS['title'], anchor='w')
        title.pack(side=tk.LEFT)
        
        clear_btn = ModernButton(header_frame, "Clear History",
                                command=self._clear_history,
                                width=120, height=35,
                                bg_color=ModernTheme.COLORS['bg_danger'])
        clear_btn.pack(side=tk.RIGHT)
        
        # History list
        history_list = self.db.get_recent_signals(limit=100)
        
        if history_list:
            for signal in history_list:
                self._display_history_item(signal)
        else:
            self._show_empty_state("No history available.")

    def _show_system_status(self):
        """Show system/data health status"""
        self._clear_content()
        
        header = tk.Label(self.current_view, text="System Status",
                         bg=ModernTheme.COLORS['bg_main'],
                         fg=ModernTheme.COLORS['text_primary'],
                         font=ModernTheme.FONTS['title'], anchor='w')
        header.pack(fill=tk.X, pady=(0, 20))

        health = {}
        try:
            health = self.data_loader.get_health_snapshot()
        except Exception as e:
            logger.error(f"Error getting health snapshot: {e}")

        cfg_data = self.config.get('data', {})
        card = Card(self.current_view, "Data Health", padding=20)
        card.pack(fill=tk.X, pady=(0, 20))

        def add_line(text):
            tk.Label(card, text=text,
                     bg=card['bg'],
                     fg=ModernTheme.COLORS['text_primary'],
                     font=ModernTheme.FONTS['body'],
                     anchor='w', justify=tk.LEFT).pack(fill=tk.X, pady=2)

        add_line(f"Price cache entries: {health.get('price_cache_entries', 'N/A')}")
        add_line(f"Price age min/max: {health.get('price_age_min_seconds')}s / {health.get('price_age_max_seconds')}s")
        add_line(f"Option-chain block remaining: {int(health.get('option_chain_block_remaining_sec', 0))}s")
        add_line(f"YFinance timeouts: {health.get('yf_timeouts', 0)}")
        add_line(f"YFinance errors: {health.get('yf_errors', 0)}")
        add_line(f"OHLCV auto-adjust: {cfg_data.get('ohlcv_auto_adjust', True)}")
        add_line(f"Option-chain cooldown (s): {cfg_data.get('option_chain_block_ttl_seconds', 0)}")
        add_line(f"Price cache TTL (market/after hours): "
                 f"{cfg_data.get('price_cache_ttl_market_hours', 60)}s / "
                 f"{cfg_data.get('price_cache_ttl_after_hours', 300)}s")

        # Quick actions
        btn_frame = tk.Frame(card, bg=card['bg'])
        btn_frame.pack(fill=tk.X, pady=(10, 0))

        def clear_price_cache():
            try:
                with self.data_loader._price_cache_lock:
                    self.data_loader._price_cache.clear()
                    self.data_loader._last_price_source.clear()
                messagebox.showinfo("Cleared", "Price cache cleared.")
            except Exception as e:
                messagebox.showerror("Error", f"Could not clear cache: {e}")

        def reset_option_block():
            try:
                with self.data_loader._option_chain_block_lock:
                    self.data_loader._option_chain_blocked_until = 0.0
                messagebox.showinfo("Reset", "Option-chain cooldown reset.")
            except Exception as e:
                messagebox.showerror("Error", f"Could not reset cooldown: {e}")


        ModernButton(btn_frame, "Clear Price Cache", command=clear_price_cache,
                     width=160, height=35, bg_color=ModernTheme.COLORS.get('bg_warning', '#f59e0b')).pack(side=tk.LEFT, padx=5)
        ModernButton(btn_frame, "Reset Option Chain Cooldown", command=reset_option_block,
                     width=220, height=35, bg_color=ModernTheme.COLORS['bg_primary']).pack(side=tk.LEFT, padx=5)
        ModernButton(btn_frame, "Validate Symbol", command=self._prompt_validate_symbol,
                     width=150, height=35, bg_color=ModernTheme.COLORS.get('bg_secondary', ModernTheme.COLORS['bg_primary'])).pack(side=tk.LEFT, padx=5)

        # ------------------------------------------------------------------
        # Symbol maintenance (delisted / rename handling)
        # ------------------------------------------------------------------
        sym_card = Card(self.current_view, "Symbol Maintenance", padding=20)
        sym_card.pack(fill=tk.X, pady=(0, 20))

        sym_info = tk.Label(
            sym_card,
            text=(
                "Keeps your stock master clean:\n"
                "- Marks delisted/inactive symbols after a DB refresh\n"
                "- Detects symbol renames via ISIN and stores an alias map\n"
                "- Can auto-fix Portfolio + Watchlist symbols using the alias map"
            ),
            bg=sym_card['bg'],
            fg=ModernTheme.COLORS['text_secondary'],
            font=ModernTheme.FONTS['body'],
            justify=tk.LEFT,
            anchor='w',
        )
        sym_info.pack(fill=tk.X, padx=10, pady=(0, 10))

        sym_btns = tk.Frame(sym_card, bg=sym_card['bg'])
        sym_btns.pack(fill=tk.X, padx=10, pady=(0, 5))

        def sync_stock_master():
            self._update_status("Syncing stock master (this can take ~30-60s)...", ModernTheme.COLORS['warning'])

            def worker():
                try:
                    include_bse = bool(self.config.get('stock_database', {}).get('include_bse_on_auto_update', False))
                    ok = self.stock_lookup.update_database(background=False, include_bse=include_bse)
                    if not ok:
                        self._safe_ui_update(lambda: messagebox.showerror("Sync failed", "Could not update stock database."))
                        return

                    # Invalidate cache so searches use updated DB
                    try:
                        self._invalidate_stock_cache()
                    except Exception:
                        pass

                    self._safe_ui_update(lambda: messagebox.showinfo(
                        "Stock master synced",
                        "Stock database refreshed.\n\n"
                        "Delisted symbols are hidden from search.\n"
                        "Rename aliases (ISIN-based) are stored automatically.",
                    ))
                finally:
                    self._safe_ui_update(self._update_status, "Ready", ModernTheme.COLORS['success'])

            t = threading.Thread(target=worker, daemon=True)
            t.start()
            self._active_threads.add(t)
            self._active_threads = {th for th in self._active_threads if th.is_alive()}

        def apply_symbol_fixes():
            self._update_status("Applying symbol fixes (watchlist + portfolio)...", ModernTheme.COLORS['warning'])

            def worker():
                try:
                    result = self.stock_lookup.apply_symbol_fixes(config_path="config.json")
                    msg = (
                        f"Alias entries: {result.get('aliases', 0)}\n"
                        f"Watchlist updated: {result.get('watchlist_updated', 0)}\n"
                        f"Portfolio stocks updated: {result.get('portfolio_stocks_updated', 0)}\n"
                        f"Portfolio options updated: {result.get('portfolio_options_updated', 0)}"
                    )
                    self._safe_ui_update(lambda: messagebox.showinfo("Symbol fixes applied", msg))
                finally:
                    self._safe_ui_update(self._update_status, "Ready", ModernTheme.COLORS['success'])

            t = threading.Thread(target=worker, daemon=True)
            t.start()
            self._active_threads.add(t)
            self._active_threads = {th for th in self._active_threads if th.is_alive()}

        ModernButton(sym_btns, "Sync Stock Master", command=sync_stock_master,
                     width=170, height=35, bg_color=ModernTheme.COLORS['bg_primary']).pack(side=tk.LEFT, padx=5)
        ModernButton(sym_btns, "Apply Symbol Fixes", command=apply_symbol_fixes,
                     width=190, height=35, bg_color=ModernTheme.COLORS.get('bg_secondary', ModernTheme.COLORS['bg_primary'])).pack(side=tk.LEFT, padx=5)

    def _prompt_validate_symbol(self):
        """Ask user for a ticker and show normalized/valid format info"""
        try:
            raw = simpledialog.askstring(
                "Validate Symbol",
                "Enter ticker (e.g., RELIANCE.NS, INFY.NS, ^NSEI):",
                parent=self.root,
            )
            if not raw:
                return
            symbol = raw.strip()
            is_valid, normalized, error_msg = SymbolValidator.validate_symbol(symbol)
            if not is_valid:
                messagebox.showerror("Invalid symbol", f"{symbol}\n\nReason: {error_msg}")
                return

            # Describe type / exchange
            if normalized.startswith('^'):
                sym_type = "Index (Yahoo-style, keep the ^ prefix)"
            elif normalized.endswith('.NS'):
                sym_type = "NSE equity (use .NS suffix)"
            elif normalized.endswith('.BO'):
                sym_type = "BSE equity (use .BO suffix)"
            else:
                sym_type = "Equity (no suffix given; .NS will be tried first)"

            msg = (
                f"Input: {symbol}\n"
                f"Normalized: {normalized}\n"
                f"Type: {sym_type}"
            )
            messagebox.showinfo("Symbol is valid", msg)
        except Exception as e:
            logger.error(f"Symbol validation prompt failed: {e}")
            messagebox.showerror("Error", f"Could not validate symbol:\n{e}")
    
    def _show_settings(self):
        """Show settings view with watchlist management"""
        self._clear_content()
        
        header = tk.Label(self.current_view, text="Settings & Watchlist",
                         bg=ModernTheme.COLORS['bg_main'],
                         fg=ModernTheme.COLORS['text_primary'],
                         font=ModernTheme.FONTS['title'], anchor='w')
        header.pack(fill=tk.X, pady=(0, 20))
        
        # Watchlist Management Card
        watchlist_card = Card(self.current_view, "Stock Watchlist Management", padding=20)
        watchlist_card.pack(fill=tk.X, pady=(0, 20))
        
        watchlist_frame = tk.Frame(watchlist_card, bg=watchlist_card['bg'])
        watchlist_frame.pack(fill=tk.X, padx=20, pady=20)
        
        # Search by Company Name
        search_row1 = tk.Frame(watchlist_frame, bg=watchlist_card['bg'])
        search_row1.pack(fill=tk.X, pady=10)
        
        tk.Label(search_row1, text="Company Name:", bg=watchlist_card['bg'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=5)
        
        self.search_var = tk.StringVar()
        self.search_combo = ttk.Combobox(search_row1, textvariable=self.search_var,
                                        width=40, font=ModernTheme.FONTS['body'])
        self.search_combo.pack(side=tk.LEFT, padx=5, fill=tk.X, expand=True)
        
        # Initialize combobox with all stocks
        # Initialize with all stocks (limit to 1000 for performance)
        all_stocks = self._get_cached_stock_list(1000)
        stock_names = sorted([stock['name'] for stock in all_stocks[:1000]])
        self.search_combo['values'] = stock_names
        self.search_combo.bind('<KeyRelease>', self._on_search_type)
        self.search_combo.bind('<Return>', lambda e: self._add_stock())
        
        # Direct Symbol Input
        search_row2 = tk.Frame(watchlist_frame, bg=watchlist_card['bg'])
        search_row2.pack(fill=tk.X, pady=10)
        
        tk.Label(search_row2, text="OR Symbol:", bg=watchlist_card['bg'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=5)
        
        self.symbol_direct_var = tk.StringVar()
        symbol_entry = tk.Entry(search_row2, textvariable=self.symbol_direct_var,
                               bg=ModernTheme.COLORS['bg_input'],
                               fg=ModernTheme.COLORS['text_primary'],
                               font=ModernTheme.FONTS['body'],
                               width=30, relief=tk.FLAT, bd=5)
        symbol_entry.pack(side=tk.LEFT, padx=5)
        symbol_entry.bind('<Return>', lambda e: self._add_stock())
        
        # Buttons
        btn_frame = tk.Frame(watchlist_frame, bg=watchlist_card['bg'])
        btn_frame.pack(fill=tk.X, pady=10)
        
        add_btn = ModernButton(btn_frame, "➕ Add Stock",
                              command=self._add_stock,
                              width=120, height=35,
                              bg_color=ModernTheme.COLORS['bg_primary'])
        add_btn.pack(side=tk.LEFT, padx=5)
        
        refresh_btn = ModernButton(btn_frame, "🔄 Refresh DB",
                                  command=self._refresh_stock_database,
                                  width=150, height=35,
                                  bg_color=ModernTheme.COLORS['bg_primary'])
        refresh_btn.pack(side=tk.LEFT, padx=5)
        
        # Help text
        help_text = tk.Label(btn_frame, 
                           text="💡 Tip: Click 'Refresh DB' to fetch all NSE and BSE stocks",
                           bg=watchlist_card['bg'],
                           fg=ModernTheme.COLORS['text_muted'],
                           font=ModernTheme.FONTS['small'],
                           anchor='w')
        help_text.pack(side=tk.LEFT, padx=10)
        
        clear_btn = ModernButton(btn_frame, "Clear Watchlist",
                                command=self._clear_watchlist,
                                width=120, height=35,
                                bg_color=ModernTheme.COLORS['bg_danger'])
        clear_btn.pack(side=tk.LEFT, padx=5)
        
        # Selected Stocks Display
        selected_frame = tk.Frame(watchlist_frame, bg=watchlist_card['bg'])
        selected_frame.pack(fill=tk.BOTH, expand=True, pady=10)
        
        tk.Label(selected_frame, text="Current Watchlist:",
                bg=watchlist_card['bg'],
                fg=ModernTheme.COLORS['text_primary'],
                font=ModernTheme.FONTS['subheading']).pack(anchor='w', pady=(0, 5))
        
        # Scrollable list of selected stocks
        list_frame = tk.Frame(selected_frame, bg=ModernTheme.COLORS['bg_input'], relief=tk.FLAT, bd=1)
        list_frame.pack(fill=tk.BOTH, expand=True)
        
        scrollbar = ttk.Scrollbar(list_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.watchlist_listbox = tk.Listbox(list_frame,
                                           bg=ModernTheme.COLORS['bg_input'],
                                           fg=ModernTheme.COLORS['text_primary'],
                                           font=ModernTheme.FONTS['body'],
                                           selectmode=tk.SINGLE,
                                           yscrollcommand=scrollbar.set,
                                           relief=tk.FLAT, bd=0)
        self.watchlist_listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.watchlist_listbox.yview)
        
        # Remove selected button
        remove_btn = ModernButton(selected_frame, "Remove Selected",
                                 command=self._remove_selected_stock,
                                 width=150, height=35,
                                 bg_color=ModernTheme.COLORS['bg_danger'])
        remove_btn.pack(pady=10)
        
        # Database Info
        db_info_frame = tk.Frame(watchlist_frame, bg=watchlist_card['bg'])
        db_info_frame.pack(fill=tk.X, pady=10)
        
        self.db_info_label = tk.Label(db_info_frame, text="",
                                     bg=watchlist_card['bg'],
                                     fg=ModernTheme.COLORS['text_muted'],
                                     font=ModernTheme.FONTS['small'],
                                     anchor='w')
        self.db_info_label.pack(fill=tk.X)
        self._update_db_info()
        
        # Update watchlist display
        self._update_watchlist_display()
        
        # Market Status Card
        market_card = Card(self.current_view, "Market Status", padding=20)
        market_card.pack(fill=tk.X, pady=(0, 20))
        
        market_open, status_msg = get_market_status()
        market_status_text = f"Status: {status_msg}\n"
        market_status_text += f"Current Time (IST): {NSEMarketHours.get_current_ist_time().strftime('%Y-%m-%d %H:%M:%S %Z')}\n\n"
        market_status_text += NSEMarketHours.get_trading_hours_info()
        
        if not market_open:
            next_trading_day = NSEMarketHours.get_next_trading_day()
            market_status_text += f"\n\nNext Trading Day: {next_trading_day.strftime('%A, %B %d, %Y')}"
        
        market_status_label = tk.Label(market_card, text=market_status_text,
                                       bg=market_card['bg'],
                                       fg=ModernTheme.COLORS['text_primary'],
                                       font=ModernTheme.FONTS['body'],
                                       justify=tk.LEFT, anchor='w')
        market_status_label.pack(fill=tk.X, padx=10, pady=10)
        
        # Configuration Card
        config_card = Card(self.current_view, "Configuration", padding=20)
        config_card.pack(fill=tk.X, pady=(0, 20))
        
        config_frame = tk.Frame(config_card, bg=config_card['bg'])
        config_frame.pack(fill=tk.X, padx=20, pady=20)
        
        info_text = f"""
Max Position Size: {self.config['risk']['max_position_size']*100}%
Commission: {self.config['backtest']['commission']*100}%
Initial Capital: ₹{self.config['backtest']['initial_capital']:,}
        """
        
        info_label = tk.Label(config_frame, text=info_text.strip(),
                             bg=config_card['bg'],
                             fg=ModernTheme.COLORS['text_secondary'],
                             font=ModernTheme.FONTS['body'],
                             justify=tk.LEFT, anchor='w')
        info_label.pack(fill=tk.X)
    
    # ========================================================================
    # FUNCTIONALITY
    # ========================================================================

    def _compute_trade_idea_for_symbol(self, symbol: str):
        """Compute full trade idea for a single symbol (used by scan + single-stock analysis)."""
        if getattr(self, "_is_closing", False):
            return None
        try:
            # Resolve symbol renames (old -> new) if alias mapping exists
            try:
                resolved = self.stock_lookup.resolve_symbol(symbol) if hasattr(self, "stock_lookup") else symbol
                if resolved and resolved != symbol:
                    symbol = resolved
            except Exception:
                pass

            # Parallel data fetching for this symbol
            def fetch_ohlcv():
                try:
                    period = self.config.get('data', {}).get('ohlcv_period', '3mo')
                    return self.data_loader.get_ohlcv(symbol, period=period)
                except Exception as e:
                    logger.warning(f"Error loading OHLCV for {symbol}: {e}")
                    return pd.DataFrame()

            def fetch_price():
                try:
                    return self.data_loader.get_current_price(symbol)
                except Exception as e:
                    logger.warning(f"Error loading price for {symbol}: {e}")
                    return 0.0

            def fetch_options():
                try:
                    return self.data_loader.get_option_chain(symbol)
                except Exception as e:
                    logger.debug(f"Error loading options for {symbol}: {e}")
                    return None

            with ThreadPoolExecutor(max_workers=3) as executor:
                future_ohlcv = executor.submit(fetch_ohlcv)
                future_price = executor.submit(fetch_price)
                future_options = executor.submit(fetch_options)

                try:
                    df = future_ohlcv.result(timeout=20)
                    current_price = future_price.result(timeout=15)
                    option_data = future_options.result(timeout=20)
                except Exception as e:
                    # Timeouts/network hiccups shouldn't crash the scan; just skip this symbol.
                    logger.debug(f"Timeout/exception fetching data for {symbol}: {e}")
                    return None

            if df.empty or len(df) < 50:
                logger.debug(f"Skipping {symbol}: insufficient data ({len(df) if not df.empty else 0} rows)")
                return None

            if current_price == 0 or current_price is None:
                logger.debug(f"Skipping {symbol}: invalid price ({current_price})")
                return None

            price_age = None
            try:
                price_age = self.data_loader.get_price_age_seconds(symbol)
            except Exception:
                price_age = None

            # Signals
            try:
                tech_sigs = self.tech_signals.analyze(df)
            except Exception as e:
                logger.warning(f"Error generating technical signals for {symbol}: {e}")
                tech_sigs = {}

            try:
                options_sigs = self.options_signals.analyze(option_data, current_price)
            except Exception as e:
                logger.warning(f"Error generating options signals for {symbol}: {e}")
                options_sigs = {}

            sentiment_score = 0.0
            try:
                sentiment_result = self.sentiment_signals.analyze(symbol)
                sentiment_score_raw = sentiment_result.get('sentiment_score', 50.0)
                sentiment_score = (sentiment_score_raw - 50) * 2
            except Exception as e:
                logger.debug(f"Error generating sentiment signals for {symbol}: {e}")
                sentiment_score = 0.0

            # Scoring
            tech_score, tech_reasons = self.scoring.compute_technical_score(tech_sigs)
            options_score, options_reasons = self.scoring.compute_options_score(options_sigs)

            enhanced = {}
            skip_enhanced = self.config.get('screener', {}).get('skip_enhanced_analysis', False)
            if not skip_enhanced:
                try:
                    enhanced = self.scoring.get_enhanced_analysis(symbol)
                except Exception as e:
                    logger.debug(f"Error in enhanced analysis for {symbol}: {e}")

            composite_score = self.scoring.compute_composite_score(
                tech_score, options_score, sentiment_score,
                fundamental_score=enhanced.get('fundamental_score'),
                sector_score=enhanced.get('sector_score'),
                rs_score=enhanced.get('rs_score'),
                tech_score_for_gating=tech_score
            )

            # Trade idea
            idea = self.scoring.get_trade_idea(
                symbol, tech_score, options_score, composite_score,
                tech_reasons, options_reasons, current_price, df,
                fundamental_data=enhanced.get('fundamental_data'),
                sector_data=enhanced.get('sector_data'),
                rs_data=enhanced.get('rs_data'),
                option_data=option_data,
                regime_data=enhanced.get('regime_data'),
                multitimeframe_data=enhanced.get('multitimeframe_data')
            )

            # Ensure required fields are present
            if not idea.get('action'):
                idea['action'] = 'NEUTRAL'
            if not idea.get('current_price'):
                idea['current_price'] = current_price
            idea['price_age_seconds'] = price_age
            if not idea.get('composite_score'):
                idea['composite_score'] = composite_score
            try:
                idea['price_source'] = self.data_loader.get_last_price_source(symbol)
            except Exception:
                idea['price_source'] = 'unknown'

            # Position sizing
            try:
                position_info = self.position_sizer.size_position(
                    composite_score, 100000,
                    df=df, entry_price=current_price, stop_loss=idea.get('stop_loss', current_price * 0.98)
                )
                idea.update(position_info)
                idea = self.scoring.apply_post_sizing_gates(idea)
            except Exception as e:
                logger.warning(f"Error calculating position size for {symbol}: {e}")

            # Explanations
            if not idea.get('simple_explanation'):
                try:
                    idea['simple_explanation'] = self.explainer.explain_action(
                        idea.get('action', 'NEUTRAL'), composite_score)
                except Exception:
                    idea['simple_explanation'] = f"{idea.get('action', 'NEUTRAL')} signal with score {composite_score:.1f}"

            if not idea.get('detailed_explanation'):
                try:
                    idea['detailed_explanation'] = self.explainer.generate_trade_explanation(idea)
                except Exception:
                    idea['detailed_explanation'] = idea.get('simple_explanation', '')

            return idea
        except Exception as e:
            logger.error(f"Error processing {symbol}: {e}", exc_info=True)
            return None
    
    def _scan_market(self):
        """Scan market for trade ideas"""
        if self.scan_in_progress:
            messagebox.showinfo("Scan in Progress", "Please wait for the current scan to complete.")
            return
        
        # Ensure stock database is fresh (updated within last 5 minutes) before analysis
        stock_db_config = self.config.get('stock_database', {})
        max_age_minutes = stock_db_config.get('freshness_minutes_for_analysis', 5)
        include_bse = stock_db_config.get('include_bse_on_auto_update', False)
        
        if not self.stock_lookup.is_database_fresh(max_age_minutes):
            # Show progress and update database
            self._update_status(f"Updating stock database (must be fresh within {max_age_minutes} min)...", 
                              ModernTheme.COLORS['warning'])
            
            # Update database synchronously to ensure it's fresh before analysis
            update_success = self.stock_lookup.ensure_database_fresh(
                max_age_minutes=max_age_minutes,
                include_bse=include_bse,
                wait_for_completion=True
            )
            
            if not update_success:
                response = messagebox.askyesno(
                    "Database Update Failed",
                    f"Could not update stock database to ensure freshness.\n"
                    f"Database may be older than {max_age_minutes} minutes.\n\n"
                    f"Do you want to continue with the scan anyway?",
                    icon='warning'
                )
                if not response:
                    self._update_status("Ready", ModernTheme.COLORS['success'])
                    return
            else:
                self._update_status("Stock database updated. Starting scan...", ModernTheme.COLORS['success'])
                # Small delay to show the message
                self.root.update()
                import time
                time.sleep(0.5)
        
        # Check market hours if enabled in config
        if self.config.get('market', {}).get('check_market_hours', True):
            market_open, status_msg = get_market_status()
            if not market_open:
                if self.config.get('market', {}).get('warn_if_closed', True):
                    response = messagebox.askyesno(
                        "Market Closed",
                        f"{status_msg}\n\n"
                        f"Market data may be stale or unavailable.\n"
                        f"Do you want to continue with the scan anyway?",
                        icon='warning'
                    )
                    if not response:
                        return
                else:
                    self._update_status(status_msg, ModernTheme.COLORS['warning'])
        
        # Use watchlist from selected_stocks if available, else config
        if self.selected_stocks:
            watchlist = [symbol for _, symbol in self.selected_stocks]
        else:
            watchlist = self.config['screener']['watchlist']

        # Expand friendly aliases (e.g., "India" -> NIFTY 50 constituents)
        try:
            expanded: List[str] = []
            for s in watchlist:
                if isinstance(s, str) and s.strip().lower() == "india":
                    expanded.extend(self.index_data.get_stocks_from_index("NIFTY 50"))
                else:
                    expanded.append(s)
            # Remove obvious non-symbol entries and de-dup while preserving order
            seen = set()
            normalized_watchlist: List[str] = []
            for s in expanded:
                if not isinstance(s, str):
                    continue
                ss = s.strip()
                if not ss:
                    continue
                if ss not in seen:
                    seen.add(ss)
                    normalized_watchlist.append(ss)
            watchlist = normalized_watchlist
        except Exception:
            pass
        
        if not watchlist:
            messagebox.showwarning("No Stocks", "Please add stocks to watchlist in Settings first.")
            return
        
        self.scan_in_progress = True
        self._update_status("Scanning...", ModernTheme.COLORS['warning'])
        
        def process_symbol(symbol):
            """Process a single symbol - designed for parallel execution"""
            return self._compute_trade_idea_for_symbol(symbol)
        
        def scan_worker():
            """Main scan worker with parallel symbol processing"""
            try:
                trade_ideas = []
                ideas_to_save = []
                
                # Determine max workers based on watchlist size and config
                # Allow configurable max workers (default 5, can be overridden in config)
                max_workers_config = self.config.get('screener', {}).get('max_parallel_workers', 5)
                max_workers = min(max_workers_config, len(watchlist))
                
                # Process symbols in parallel
                with ThreadPoolExecutor(max_workers=max_workers) as executor:
                    # Submit all symbols
                    future_to_symbol = {executor.submit(process_symbol, symbol): symbol for symbol in watchlist}
                    
                    completed = 0
                    for future in as_completed(future_to_symbol):
                        if getattr(self, "_is_closing", False):
                            break
                        symbol = future_to_symbol[future]
                        completed += 1
                        
                        try:
                            idea = future.result(timeout=60)  # 60s timeout per symbol
                            if idea:
                                trade_ideas.append(idea)
                                ideas_to_save.append(idea)
                        except Exception as e:
                            logger.error(f"Error getting result for {symbol}: {e}")
                        
                        # Update progress every 2 symbols or on completion
                        if completed % 2 == 0 or completed == len(watchlist):
                            progress = (completed / len(watchlist)) * 100
                            self._safe_ui_update(
                                lambda p=progress, c=completed, n=len(watchlist):
                                    self._update_progress(p, f"Processed {c}/{n} symbols")
                            )
                
                # Batch save to database (much more efficient)
                if ideas_to_save:
                    try:
                        # Use batch save method if available (faster)
                        if hasattr(self.db, 'save_signals_batch'):
                            self.db.save_signals_batch(ideas_to_save)
                        else:
                            # Fallback to individual saves
                            for idea in ideas_to_save:
                                try:
                                    self.db.save_signal(idea)
                                except Exception as e:
                                    logger.warning(f"Failed to save signal to database for {idea.get('symbol', 'unknown')}: {e}")
                    except Exception as e:
                        logger.error(f"Error in batch database save: {e}")
                
                # Send alerts (non-blocking, but sequential to avoid rate limits)
                if self.alerts:
                    for idea in ideas_to_save:
                        try:
                            if self.alerts.send_alert(idea):
                                logger.info(f"Alert sent for {idea.get('symbol', 'unknown')}")
                        except Exception as e:
                            logger.warning(f"Failed to send alert for {idea.get('symbol', 'unknown')}: {e}")
                
                # Update UI
                if not getattr(self, "_is_closing", False):
                    self._safe_ui_update(lambda ideas=trade_ideas: self._scan_complete(ideas))
                
            except Exception as e:
                logger.error(f"Scan error: {e}", exc_info=True)
                if not getattr(self, "_is_closing", False):
                    self._safe_ui_update(lambda msg=str(e): self._scan_error(msg))
        
        thread = threading.Thread(target=scan_worker, daemon=True)
        thread.start()
        self._active_threads.add(thread)
        self._active_threads = {t for t in self._active_threads if t.is_alive()}
    
    def _scan_complete(self, trade_ideas):
        """Handle scan completion"""
        self.scan_in_progress = False
        self.current_trade_ideas = trade_ideas
        self._update_status("Ready", ModernTheme.COLORS['success'])
        self._update_progress(0, "")
        
        # Show trade ideas view
        self._show_trade_ideas()
        messagebox.showinfo("Scan Complete", f"Found {len(trade_ideas)} trade ideas!")
    
    def _scan_error(self, error_msg):
        """Handle scan error"""
        self.scan_in_progress = False
        self._update_status("Error", ModernTheme.COLORS['error'])
        messagebox.showerror("Scan Error", f"Error during scan: {error_msg}")
    
    def _display_ideas_grid(self, ideas):
        """Display ideas in a grid layout"""
        for widget in self.ideas_grid.winfo_children():
            widget.destroy()
        
        cols = 3
        for i, idea in enumerate(ideas):
            row = i // cols
            col = i % cols
            
            card = TradeIdeaCard(self.ideas_grid, idea, 
                                on_click=lambda idea=idea: self._show_idea_details(idea),
                                selected_stocks=self.selected_stocks,
                                stock_lookup=self.stock_lookup,
                                padding=15)
            card.grid(row=row, column=col, padx=10, pady=10, sticky='nsew')
        
        # Configure grid weights
        for i in range(cols):
            self.ideas_grid.columnconfigure(i, weight=1)
    
    def _display_ideas_list(self, ideas):
        """Display ideas in a list layout"""
        for widget in self.ideas_container.winfo_children():
            widget.destroy()
        
        for idea in ideas:
            card = TradeIdeaCard(self.ideas_container, idea,
                                on_click=lambda idea=idea: self._show_idea_details(idea),
                                selected_stocks=self.selected_stocks,
                                stock_lookup=self.stock_lookup,
                                padding=15)
            card.pack(fill=tk.X, pady=10)
    
    def _show_idea_details(self, idea):
        """Show comprehensive detailed view of a trade idea with full explanations"""
        # Create popup window - larger for better layout
        popup = tk.Toplevel(self.root)
        popup.title(f"Trade Idea: {idea.get('symbol', '')}")
        popup.geometry("1200x850")
        popup.configure(bg=ModernTheme.COLORS['bg_main'])
        
        # Main container with scrollable canvas
        main_frame = tk.Frame(popup, bg=ModernTheme.COLORS['bg_main'])
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Create canvas for scrolling
        canvas = tk.Canvas(main_frame, bg=ModernTheme.COLORS['bg_main'], highlightthickness=0)
        scrollbar = ttk.Scrollbar(main_frame, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg=ModernTheme.COLORS['bg_main'])
        
        def configure_scroll_region(event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
            # Update canvas window width to match canvas width
            canvas_width = canvas.winfo_width()
            if canvas_width > 1:
                canvas.itemconfig(canvas_window, width=canvas_width)
        
        def on_canvas_configure(event):
            canvas_width = event.width
            canvas.itemconfig(canvas_window, width=canvas_width)
        
        scrollable_frame.bind("<Configure>", configure_scroll_region)
        canvas.bind('<Configure>', on_canvas_configure)
        
        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        # Header section
        symbol = idea.get('symbol', '')
        company_name = next((name for name, sym in self.selected_stocks if sym == symbol), 
                           format_symbol_display(symbol))
        
        header_card = Card(scrollable_frame, "", padding=20)
        header_card.pack(fill=tk.X, pady=(0, 15))
        
        # Company name and symbol
        header_title = tk.Label(header_card, text=company_name,
                               bg=header_card['bg'],
                         fg=ModernTheme.COLORS['text_primary'],
                               font=('Arial', 18, 'bold'))
        header_title.pack(anchor='w')
        
        header_symbol = tk.Label(header_card, text=symbol,
                                bg=header_card['bg'],
                                fg=ModernTheme.COLORS['text_secondary'],
                                font=ModernTheme.FONTS['body'])
        header_symbol.pack(anchor='w', pady=(5, 0))
        
        # Action badge - prominent
        action = idea.get('action', 'NEUTRAL')
        action_color = ModernTheme.COLORS.get(action.lower(), ModernTheme.COLORS['neutral'])
        action_badge = tk.Label(header_card, text=action,
                               bg=action_color,
                                                fg=ModernTheme.COLORS['text_primary'],
                               font=('Arial', 14, 'bold'),
                               padx=20, pady=8)
        action_badge.pack(anchor='e', side=tk.RIGHT)
        
        # Quick stats row
        stats_frame = tk.Frame(header_card, bg=header_card['bg'])
        stats_frame.pack(fill=tk.X, pady=(15, 0))
        
        current_price = idea.get('current_price', 0)
        composite_score = idea.get('composite_score', 0)
        confidence = idea.get('confidence', 0)
        price_age_sec = idea.get('price_age_seconds')
        
        # Price (+ source)
        price_source = idea.get('price_source')
        source_txt = f" [{str(price_source).upper()}]" if price_source and price_source != 'unknown' else ""
        def _fmt_age(age_s):
            if age_s is None:
                return "N/A"
            if age_s < 60:
                return f"{int(age_s)}s"
            if age_s < 3600:
                return f"{int(age_s//60)}m"
            return f"{int(age_s//3600)}h"

        age_txt = f" • age {_fmt_age(price_age_sec)}" if price_age_sec is not None else ""
        price_label = tk.Label(stats_frame, text=f"Price: ₹{current_price:.2f}{source_txt}{age_txt}",
                              bg=header_card['bg'],
                              fg=ModernTheme.COLORS['text_primary'],
                              font=ModernTheme.FONTS['subheading'])
        price_label.pack(side=tk.LEFT, padx=(0, 30))
        
        # Score
        score_label = tk.Label(stats_frame, text=f"Score: {composite_score:.1f}",
                              bg=header_card['bg'],
                              fg=ModernTheme.COLORS['text_primary'],
                              font=ModernTheme.FONTS['subheading'])
        score_label.pack(side=tk.LEFT, padx=(0, 30))
        
        # Confidence
        conf_label = tk.Label(stats_frame, text=f"Confidence: {confidence:.0f}%",
                             bg=header_card['bg'],
                             fg=ModernTheme.COLORS['text_primary'],
                             font=ModernTheme.FONTS['subheading'])
        conf_label.pack(side=tk.LEFT)
        
        # Report generation button
        button_frame = tk.Frame(scrollable_frame, bg=ModernTheme.COLORS['bg_main'])
        button_frame.pack(fill=tk.X, pady=(0, 15))
        
        def generate_report():
            try:
                from quantdesk import IdeaReportGenerator
                generator = IdeaReportGenerator(self.config)
                
                # Prepare additional data
                additional_data = {}
                if idea.get('fundamental_data'):
                    additional_data['fundamental'] = idea['fundamental_data']
                if idea.get('sector_data'):
                    additional_data['sector'] = idea['sector_data']
                if idea.get('rs_data'):
                    additional_data['rs'] = idea['rs_data']
                
                # Generate report
                report = generator.generate_idea_report(idea, additional_data)
                report_text = generator.format_report_text(report)
                
                # Save to file
                from datetime import datetime
                symbol_clean = idea.get('symbol', 'UNKNOWN').replace('.NS', '').replace('.BO', '')
                filename = f"trade_idea_report_{symbol_clean}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
                
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(report_text)
                
                messagebox.showinfo("Report Generated", 
                                  f"Trade idea report saved to:\n{filename}")
            except Exception as e:
                logger.error(f"Error generating report: {e}", exc_info=True)
                messagebox.showerror("Error", f"Failed to generate report: {str(e)}")
        
        report_btn = ModernButton(button_frame, "📄 Generate Report",
                                 command=generate_report,
                                 width=150, height=35,
                                 bg_color=ModernTheme.COLORS['bg_primary'])
        report_btn.pack(side=tk.LEFT)
        
        # Create container for dynamic content
        content_container = tk.Frame(scrollable_frame, bg=ModernTheme.COLORS['bg_main'])
        content_container.pack(fill=tk.BOTH, expand=True)
        
        # Show basic details immediately
        self._display_basic_details_structured(content_container, idea)
        
        # Show loading indicator
        loading_label = tk.Label(content_container, 
                                text="⏳ Loading detailed analysis...",
                                bg=ModernTheme.COLORS['bg_main'],
                                fg=ModernTheme.COLORS['text_secondary'],
                                font=ModernTheme.FONTS['body'])
        loading_label.pack(pady=20)
        
        # Fetch detailed data in background
        def fetch_detailed_data():
            try:
                symbol = idea.get('symbol', '')
                df = self.data_loader.get_ohlcv(symbol, period="1y")
                current_price = self.data_loader.get_current_price(symbol)
                option_data = self.data_loader.get_option_chain(symbol)
                
                # Generate fresh signals
                tech_sigs = {}
                options_sigs = {}
                if df is not None and not df.empty and len(df) >= 50:
                    try:
                        tech_sigs = self.tech_signals.analyze(df)
                    except Exception as e:
                        logger.warning(f"Error analyzing technical signals for {symbol}: {e}")
                        tech_sigs = {}
                else:
                    tech_sigs = {}
                if option_data and current_price and current_price > 0:
                    try:
                        options_sigs = self.options_signals.analyze(option_data, current_price)
                    except Exception as e:
                        logger.warning(f"Error analyzing options signals for {symbol}: {e}")
                        options_sigs = {}
                else:
                    options_sigs = {}
                
                # Build comprehensive details
                details = self._build_comprehensive_details(idea, df, option_data, tech_sigs, options_sigs)
                
                # Add detailed explanation if available (for intraday signals)
                if idea.get('detailed_explanation'):
                    details['detailed_explanation'] = idea['detailed_explanation']
                if idea.get('short_explanation'):
                    details['short_explanation'] = idea['short_explanation']
                
                # Update UI in main thread
                def update_ui():
                    try:
                        # Check if widget still exists
                        try:
                            content_container.winfo_exists()
                        except tk.TclError:
                            logger.warning("Details popup was closed, skipping update")
                            return
                        
                        self._display_detailed_signals_structured(content_container, details)
                    except tk.TclError as e:
                        # Widget was destroyed
                        logger.warning(f"Widget destroyed during update: {e}")
                        return
                    except Exception as e:
                        logger.error(f"Error displaying detailed signals: {e}")
                        try:
                            if content_container.winfo_exists():
                                error_label = tk.Label(content_container, 
                                                      text=f"⚠️ Error loading detailed analysis: {str(e)}",
                                                      bg=ModernTheme.COLORS['bg_main'],
                                                      fg=ModernTheme.COLORS.get('error', '#ff4444'),
                                                      font=ModernTheme.FONTS['body'])
                                error_label.pack(pady=10)
                        except tk.TclError:
                            pass  # Widget was destroyed
                
                self._safe_ui_update(update_ui)
            except Exception as e:
                logger.error(f"Error loading detailed data: {e}")
                def show_error():
                    try:
                        # Check if widget still exists
                        if content_container.winfo_exists():
                            error_label = tk.Label(content_container,
                                                  text=f"⚠️ Could not load detailed data: {str(e)}",
                                                  bg=ModernTheme.COLORS['bg_main'],
                                                  fg=ModernTheme.COLORS.get('error', '#ff4444'),
                                                  font=ModernTheme.FONTS['body'])
                            error_label.pack(pady=10)
                    except tk.TclError:
                        pass  # Widget was destroyed
                self._safe_ui_update(show_error)
        
        # Fetch in background
        thread = threading.Thread(target=fetch_detailed_data, daemon=True)
        thread.start()
        self._active_threads.add(thread)
        self._active_threads = {t for t in self._active_threads if t.is_alive()}
    
    def _display_basic_details_in_popup(self, details_text, idea):
        """Display basic details immediately"""
        mode = self.mode_var.get()
        is_quant = (mode == "Quant")
        
        symbol = idea.get('symbol', '')
        company_name = next((name for name, sym in self.selected_stocks if sym == symbol), 
                           format_symbol_display(symbol))
        action = idea.get('action', 'NEUTRAL')
        price = idea.get('current_price', 0)
        
        # Format dates using safe formatter
        data_date_str = format_date_safe(idea.get('data_date'), '%d-%b-%Y')
        timestamp_str = format_date_safe(idea.get('timestamp'), '%d-%b-%Y %H:%M')
        
        if is_quant:
            content = f"📈 QUANTITATIVE SIGNAL ANALYSIS: {company_name} ({symbol})\n"
            content += "=" * 90 + "\n"
            content += f"Mode: QUANT DESK | Loading detailed data...\n"
            content += f"Data Date: {data_date_str} | Analysis Time: {timestamp_str}\n"
            content += "=" * 90 + "\n\n"
            
            content += f"🎯 QUICK SUMMARY\n"
            content += "-" * 90 + "\n"
            content += f"ACTION: {action:8s} | PRICE: ₹{price:>10.2f}\n"
            content += f"COMPOSITE SCORE: {idea.get('composite_score', 0):>6.1f} (Range: -100 to +100)\n"
            content += f"  ├─ Technical Score:    {idea.get('tech_score', 0):>6.1f}\n"
            content += f"  ├─ Options Score:      {idea.get('options_score', 0):>6.1f}\n"
            
            # Enhanced scores
            fund_score = idea.get('fundamental_score')
            sector_score = idea.get('sector_score')
            rs_rating = idea.get('rs_rating')
            
            if fund_score is not None:
                content += f"  ├─ Fundamental Score:  {fund_score:>6.1f}\n"
            if sector_score is not None:
                content += f"  ├─ Sector Score:       {sector_score:>6.1f}\n"
            if rs_rating is not None:
                content += f"  └─ RS Rating:          {rs_rating:>6.1f}\n"
            else:
                content += "\n"
            
            content += f"RISK PARAMETERS:\n"
            content += f"  ├─ Stop Loss:          ₹{idea.get('stop_loss', price):>10.2f}\n"
            content += f"  ├─ Target:             ₹{idea.get('target', price):>10.2f}\n"
            content += f"  ├─ Position Size:      {idea.get('position_size_pct', 0):>5.2f}%\n"
            content += f"  └─ Confidence:         {idea.get('confidence', 0):>5.0f}%\n\n"
        else:
            content = f"📊 COMPREHENSIVE SIGNAL ANALYSIS: {company_name} ({symbol})\n"
            content += "=" * 80 + "\n\n"
            content += f"Action: {action} @ ₹{price:.2f}\n"
            content += f"Composite Score: {idea.get('composite_score', 0):.1f}\n"
            content += f"Tech Score: {idea.get('tech_score', 0):.1f} | Options Score: {idea.get('options_score', 0):.1f}\n\n"
        
        if idea.get('tech_reasons'):
            content += "📈 Technical Signals:\n"
            for reason in idea['tech_reasons'][:5]:
                if reason:
                    content += f"  • {reason}\n"
            content += "\n"
        
        if idea.get('options_reasons'):
            content += "📊 Options Signals:\n"
            for reason in idea['options_reasons'][:5]:
                if reason:
                    content += f"  • {reason}\n"
            content += "\n"
        
        if idea.get('simple_explanation'):
            content += f"💡 EXPLANATION:\n{idea.get('simple_explanation')}\n\n"
        
        if is_quant:
            content += "─" * 90 + "\n"
            content += "⏳ Loading comprehensive quantitative analysis...\n"
            content += "   (This includes detailed indicators, options metrics, and risk analysis)\n"
        
        details_text.insert('1.0', content)
    
    def _display_basic_details_structured(self, container, idea):
        """Display basic trade idea details in structured card format"""
        try:
            symbol = idea.get('symbol', '')
            company_name = format_symbol_display(symbol)
            
            # Try to get company name from selected_stocks or stock_lookup
            if hasattr(self, 'selected_stocks') and self.selected_stocks:
                for name, sym in self.selected_stocks:
                    if sym == symbol:
                        company_name = name
                        break
            
            # Fallback to stock_lookup if available
            if company_name == format_symbol_display(symbol) and hasattr(self, 'stock_lookup') and self.stock_lookup:
                try:
                    lookup_name = self.stock_lookup.get_company_name(symbol)
                    if lookup_name:
                        company_name = lookup_name
                except Exception:
                    pass
            
            price = idea.get('current_price', 0)
            composite_score = idea.get('composite_score', 0)
            tech_score = idea.get('tech_score', 0)
            options_score = idea.get('options_score', 0)
            confidence = idea.get('confidence', 0)
            stop_loss = idea.get('stop_loss', 0)
            target = idea.get('target', 0)
            
            # QUICK SUMMARY CARD
            summary_card = Card(container, "📊 QUICK SUMMARY", padding=15)
            summary_card.pack(fill=tk.X, pady=(0, 15))
            
            summary_grid = tk.Frame(summary_card, bg=summary_card['bg'])
            summary_grid.pack(fill=tk.X, padx=10, pady=10)
            
            # Scores row
            scores_frame = tk.Frame(summary_grid, bg=summary_card['bg'])
            scores_frame.pack(fill=tk.X, pady=(0, 10))
            
            # Composite Score
            score_frame = tk.Frame(scores_frame, bg=summary_card['bg'], relief=tk.RIDGE, bd=1, padx=15, pady=10)
            score_frame.pack(side=tk.LEFT, padx=(0, 10))
            tk.Label(score_frame, text="Composite Score", bg=score_frame['bg'],
                    fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
            tk.Label(score_frame, text=f"{composite_score:.1f}", bg=score_frame['bg'],
                    fg=ModernTheme.COLORS['text_primary'], font=('Arial', 16, 'bold')).pack()
            
            # Tech Score
            tech_frame = tk.Frame(scores_frame, bg=summary_card['bg'], relief=tk.RIDGE, bd=1, padx=15, pady=10)
            tech_frame.pack(side=tk.LEFT, padx=(0, 10))
            tk.Label(tech_frame, text="Technical Score", bg=tech_frame['bg'],
                    fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
            tk.Label(tech_frame, text=f"{tech_score:.1f}", bg=tech_frame['bg'],
                    fg=ModernTheme.COLORS['text_primary'], font=('Arial', 14, 'bold')).pack()
            
            # Options Score
            opt_frame = tk.Frame(scores_frame, bg=summary_card['bg'], relief=tk.RIDGE, bd=1, padx=15, pady=10)
            opt_frame.pack(side=tk.LEFT, padx=(0, 10))
            tk.Label(opt_frame, text="Options Score", bg=opt_frame['bg'],
                    fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
            tk.Label(opt_frame, text=f"{options_score:.1f}", bg=opt_frame['bg'],
                    fg=ModernTheme.COLORS['text_primary'], font=('Arial', 14, 'bold')).pack()
            
            # Confidence
            conf_frame = tk.Frame(scores_frame, bg=summary_card['bg'], relief=tk.RIDGE, bd=1, padx=15, pady=10)
            conf_frame.pack(side=tk.LEFT)
            tk.Label(conf_frame, text="Confidence", bg=conf_frame['bg'],
                    fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
            tk.Label(conf_frame, text=f"{confidence:.0f}%", bg=conf_frame['bg'],
                    fg=ModernTheme.COLORS['text_primary'], font=('Arial', 14, 'bold')).pack()
            
            # Enhanced scores row (if available)
            fund_score = idea.get('fundamental_score')
            sector_score = idea.get('sector_score')
            rs_rating = idea.get('rs_rating')
            
            if fund_score is not None or sector_score is not None or rs_rating is not None:
                enhanced_frame = tk.Frame(summary_grid, bg=summary_card['bg'])
                enhanced_frame.pack(fill=tk.X, pady=(10, 0))
                
                if fund_score is not None:
                    fund_label = tk.Label(enhanced_frame, 
                                         text=f"Fundamental: {fund_score:.1f}",
                                         bg=summary_card['bg'],
                                         fg=ModernTheme.COLORS['text_muted'],
                                         font=ModernTheme.FONTS['small'])
                    fund_label.pack(side=tk.LEFT, padx=(0, 15))
                
                if sector_score is not None:
                    sector_label = tk.Label(enhanced_frame,
                                           text=f"Sector: {sector_score:.1f}",
                                           bg=summary_card['bg'],
                                           fg=ModernTheme.COLORS['text_muted'],
                                           font=ModernTheme.FONTS['small'])
                    sector_label.pack(side=tk.LEFT, padx=(0, 15))
                
                if rs_rating is not None:
                    rs_label = tk.Label(enhanced_frame,
                                       text=f"RS Rating: {rs_rating:.1f}",
                                       bg=summary_card['bg'],
                                       fg=ModernTheme.COLORS['text_muted'],
                                       font=ModernTheme.FONTS['small'])
                    rs_label.pack(side=tk.LEFT)
            
            # RISK PARAMETERS CARD
            risk_card = Card(container, "🎯 RISK PARAMETERS", padding=15)
            risk_card.pack(fill=tk.X, pady=(0, 15))
            
            risk_grid = tk.Frame(risk_card, bg=risk_card['bg'])
            risk_grid.pack(fill=tk.X, padx=10, pady=10)
            
            # Price
            price_frame = tk.Frame(risk_grid, bg=risk_card['bg'], relief=tk.RIDGE, bd=1, padx=15, pady=10)
            price_frame.pack(side=tk.LEFT, padx=(0, 10))
            tk.Label(price_frame, text="Current Price", bg=price_frame['bg'],
                    fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
            tk.Label(price_frame, text=f"₹{price:.2f}", bg=price_frame['bg'],
                    fg=ModernTheme.COLORS['text_primary'], font=('Arial', 14, 'bold')).pack()
            
            # Stop Loss
            if stop_loss > 0:
                sl_frame = tk.Frame(risk_grid, bg=risk_card['bg'], relief=tk.RIDGE, bd=1, padx=15, pady=10)
                sl_frame.pack(side=tk.LEFT, padx=(0, 10))
                tk.Label(sl_frame, text="Stop Loss", bg=sl_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                tk.Label(sl_frame, text=f"₹{stop_loss:.2f}", bg=sl_frame['bg'],
                        fg=ModernTheme.COLORS['error'], font=('Arial', 14, 'bold')).pack()
            
            # Target
            if target > 0:
                target_frame = tk.Frame(risk_grid, bg=risk_card['bg'], relief=tk.RIDGE, bd=1, padx=15, pady=10)
                target_frame.pack(side=tk.LEFT)
                tk.Label(target_frame, text="Target", bg=target_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                tk.Label(target_frame, text=f"₹{target:.2f}", bg=target_frame['bg'],
                        fg=ModernTheme.COLORS['success'], font=('Arial', 14, 'bold')).pack()
            
            # SIGNALS CARD
            if idea.get('tech_reasons') or idea.get('options_reasons'):
                signals_card = Card(container, "📈 SIGNALS", padding=15)
                signals_card.pack(fill=tk.X, pady=(0, 15))
                
                signals_content = tk.Frame(signals_card, bg=signals_card['bg'])
                signals_content.pack(fill=tk.X, padx=10, pady=10)
                
                if idea.get('tech_reasons'):
                    tech_label = tk.Label(signals_content, text="Technical Signals:",
                                         bg=signals_card['bg'],
                                         fg=ModernTheme.COLORS['text_primary'],
                                         font=ModernTheme.FONTS['subheading'],
                                         anchor='w')
                    tech_label.pack(fill=tk.X, pady=(0, 5))
                    
                    for reason in idea['tech_reasons'][:5]:
                        if reason:
                            reason_label = tk.Label(signals_content,
                                                   text=f"  • {reason}",
                                                   bg=signals_card['bg'],
                                                   fg=ModernTheme.COLORS['text_secondary'],
                                                   font=ModernTheme.FONTS['body'],
                                                   anchor='w', justify=tk.LEFT)
                            reason_label.pack(fill=tk.X, pady=2)
                
                if idea.get('options_reasons'):
                    opt_label = tk.Label(signals_content, text="Options Signals:",
                                        bg=signals_card['bg'],
                                        fg=ModernTheme.COLORS['text_primary'],
                                        font=ModernTheme.FONTS['subheading'],
                                        anchor='w')
                    opt_label.pack(fill=tk.X, pady=(10, 5))
                    
                    for reason in idea['options_reasons'][:5]:
                        if reason:
                            reason_label = tk.Label(signals_content,
                                                   text=f"  • {reason}",
                                                   bg=signals_card['bg'],
                                                   fg=ModernTheme.COLORS['text_secondary'],
                                                   font=ModernTheme.FONTS['body'],
                                                   anchor='w', justify=tk.LEFT)
                            reason_label.pack(fill=tk.X, pady=2)
            
            # EXPLANATION CARD
            if idea.get('simple_explanation'):
                exp_card = Card(container, "💡 EXPLANATION", padding=15)
                exp_card.pack(fill=tk.X, pady=(0, 15))
                
                exp_text = scrolledtext.ScrolledText(exp_card, height=6,
                                                    bg=exp_card['bg'],
                                                    fg=ModernTheme.COLORS['text_primary'],
                                                    font=ModernTheme.FONTS['body'],
                                                    wrap=tk.WORD, relief=tk.FLAT)
                exp_text.insert('1.0', idea.get('simple_explanation', ''))
                exp_text.config(state=tk.DISABLED)
                exp_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        except Exception as e:
            logger.error(f"Error displaying basic details: {e}", exc_info=True)
            error_label = tk.Label(container,
                                  text=f"⚠️ Error displaying basic details: {str(e)}",
                                  bg=ModernTheme.COLORS['bg_main'],
                                  fg=ModernTheme.COLORS.get('error', '#ff4444'),
                                  font=ModernTheme.FONTS['body'])
            error_label.pack(pady=10)
    
    def _build_comprehensive_details(self, idea, df, option_data, tech_sigs, options_sigs):
        """Build comprehensive signal details"""
        details = {}
        details['idea'] = idea
        details['df'] = df
        details['option_data'] = option_data
        details['tech_sigs'] = tech_sigs
        details['options_sigs'] = options_sigs
        
        # Extract technical indicator values
        if not df.empty and len(df) >= 50:
            import pandas_ta as ta
            # Validate DataFrame has required columns
            if 'Close' not in df.columns:
                logger.warning(f"DataFrame missing 'Close' column for indicators")
                details['indicators'] = {}
                return details
            
            latest = df.iloc[-1]
            
            # Calculate indicators if not present
            try:
                if 'RSI' not in df.columns:
                    rsi_data = ta.rsi(df['Close'], length=14)
                    if rsi_data is not None and not rsi_data.empty:
                        df['RSI'] = rsi_data
            except Exception as e:
                logger.debug(f"Error calculating RSI: {e}")
            try:
                if 'MACD' not in df.columns:
                    macd_data = ta.macd(df['Close'])
                    if isinstance(macd_data, pd.DataFrame) and not macd_data.empty:
                        df['MACD'] = macd_data.get('MACD_12_26_9', pd.Series(index=df.index, dtype=float))
                        df['MACD_signal'] = macd_data.get('MACDs_12_26_9', pd.Series(index=df.index, dtype=float))
            except Exception as e:
                logger.debug(f"Error calculating MACD: {e}")
            
            try:
                if 'SMA_20' not in df.columns:
                    sma20 = ta.sma(df['Close'], length=20)
                    if sma20 is not None and not sma20.empty:
                        df['SMA_20'] = sma20
            except Exception as e:
                logger.debug(f"Error calculating SMA_20: {e}")
            
            try:
                if 'SMA_50' not in df.columns:
                    sma50 = ta.sma(df['Close'], length=50)
                    if sma50 is not None and not sma50.empty:
                        df['SMA_50'] = sma50
            except Exception as e:
                logger.debug(f"Error calculating SMA_50: {e}")
            
            try:
                if 'BB_upper' not in df.columns:
                    bb_data = ta.bbands(df['Close'], length=20)
                    if isinstance(bb_data, pd.DataFrame) and not bb_data.empty:
                        df['BB_upper'] = bb_data.get('BBU_20_2.0', pd.Series(index=df.index, dtype=float))
                        df['BB_middle'] = bb_data.get('BBM_20_2.0', pd.Series(index=df.index, dtype=float))
                        df['BB_lower'] = bb_data.get('BBL_20_2.0', pd.Series(index=df.index, dtype=float))
            except Exception as e:
                logger.debug(f"Error calculating Bollinger Bands: {e}")
            
            try:
                if 'Volume_MA' not in df.columns and 'Volume' in df.columns:
                    df['Volume_MA'] = df['Volume'].rolling(20).mean()
            except Exception as e:
                logger.debug(f"Error calculating Volume MA: {e}")
            
            # Safely get latest row
            try:
                if len(df) == 0:
                    details['indicators'] = {}
                    return details
                latest = df.iloc[-1]
            except (IndexError, KeyError) as e:
                logger.warning(f"Error accessing latest row: {e}")
                details['indicators'] = {}
                return details
            
            # Safely extract indicator values
            def safe_get_indicator(col_name, default=None):
                """Safely get indicator value from latest row"""
                try:
                    if col_name in df.columns:
                        # Handle both Series and dict-like access
                        if hasattr(latest, 'get'):
                            value = latest.get(col_name)
                        elif hasattr(latest, '__getitem__'):
                            value = latest[col_name] if col_name in latest.index else None
                        else:
                            value = None
                        
                        if value is not None and not pd.isna(value):
                            return float(value)
                except (KeyError, IndexError, ValueError, TypeError, AttributeError):
                    pass
                return default
            
            details['indicators'] = {
                'rsi': safe_get_indicator('RSI'),
                'macd': safe_get_indicator('MACD'),
                'macd_signal': safe_get_indicator('MACD_signal'),
                'sma_20': safe_get_indicator('SMA_20'),
                'sma_50': safe_get_indicator('SMA_50'),
                'bb_upper': safe_get_indicator('BB_upper'),
                'bb_middle': safe_get_indicator('BB_middle'),
                'bb_lower': safe_get_indicator('BB_lower'),
                'volume': safe_get_indicator('Volume'),
                'volume_ma': safe_get_indicator('Volume_MA'),
                'close': safe_get_indicator('Close') or safe_float(idea.get('current_price'), 0),
                'high': safe_get_indicator('High'),
                'low': safe_get_indicator('Low'),
            }
        
        # Extract options metrics
        if option_data:
            records = option_data.get('records', {})
            data = records.get('data', [])
            
            # Calculate PCR with safe access
            total_call_oi = sum(safe_int(safe_get(item, 'CE', 'openInterest'), 0) for item in data if isinstance(item, dict))
            total_put_oi = sum(safe_int(safe_get(item, 'PE', 'openInterest'), 0) for item in data if isinstance(item, dict))
            pcr = total_put_oi / total_call_oi if total_call_oi > 0 else 0.0
            
            # Calculate IV with safe access
            all_ivs = []
            for item in data:
                if not isinstance(item, dict):
                    continue
                ce_iv = safe_get(item, 'CE', 'impliedVolatility')
                pe_iv = safe_get(item, 'PE', 'impliedVolatility')
                if ce_iv is not None:
                    iv_val = safe_float(ce_iv)
                    if iv_val > 0:
                        all_ivs.append(iv_val)
                if pe_iv is not None:
                    iv_val = safe_float(pe_iv)
                    if iv_val > 0:
                        all_ivs.append(iv_val)
            avg_iv = sum(all_ivs) / len(all_ivs) if all_ivs else 0.0
            
            details['options_metrics'] = {
                'pcr': pcr,
                'avg_iv': avg_iv,
                'total_call_oi': total_call_oi,
                'total_put_oi': total_put_oi,
                'underlying_value': safe_get(records, 'underlyingValue') or safe_float(idea.get('current_price'), 0),
            }
        else:
            details['options_metrics'] = {}
        
        # Calculate Risk-Adjusted Metrics
        try:
            if not df.empty and len(df) >= 30:
                from quantdesk.analytics import PerformanceMetrics
                returns = df['Close'].pct_change().dropna()
                
                # Get benchmark returns (Nifty)
                try:
                    benchmark_df = self.data_loader.get_ohlcv('^NSEI', period="1y")
                    if not benchmark_df.empty and len(benchmark_df) >= 30:
                        benchmark_returns = benchmark_df['Close'].pct_change().dropna()
                        # Align dates
                        aligned = pd.DataFrame({'asset': returns, 'benchmark': benchmark_returns}).dropna()
                        if len(aligned) >= 30:
                            risk_metrics = PerformanceMetrics.calculate_all_risk_metrics(
                                aligned['asset'], aligned['benchmark'], risk_free_rate=0.06
                            )
                        else:
                            risk_metrics = PerformanceMetrics.calculate_all_risk_metrics(returns, risk_free_rate=0.06)
                    else:
                        risk_metrics = PerformanceMetrics.calculate_all_risk_metrics(returns, risk_free_rate=0.06)
                except Exception as e:
                    logger.debug(f"Error getting benchmark for risk metrics: {e}")
                    risk_metrics = PerformanceMetrics.calculate_all_risk_metrics(returns, risk_free_rate=0.06)
                
                details['risk_metrics'] = risk_metrics
        except Exception as e:
            logger.debug(f"Error calculating risk metrics: {e}")
            details['risk_metrics'] = {}
        
        # Fetch Institutional Activity Data
        try:
            symbol = idea.get('symbol', '')
            if symbol:
                from quantdesk.institutional import InstitutionalActivity
                institutional = InstitutionalActivity(self.config)
                
                fii_dii = institutional.get_fii_dii_holdings(symbol)
                mf_activity = institutional.get_mutual_fund_activity(symbol)
                insider = institutional.get_insider_trading(symbol, days=90)
                
                institutional_data = {}
                if fii_dii.get('data_available'):
                    institutional_data.update(fii_dii)
                if mf_activity.get('data_available'):
                    institutional_data.update(mf_activity)
                if insider:
                    institutional_data['insider_trades'] = insider[:5]
                
                if institutional_data:
                    details['institutional_data'] = institutional_data
        except Exception as e:
            logger.debug(f"Error fetching institutional data: {e}")
            details['institutional_data'] = {}
        
        # Fetch Event-Driven Strategy Data
        try:
            symbol = idea.get('symbol', '')
            if symbol:
                from quantdesk.events import EventDrivenStrategy
                events = EventDrivenStrategy(self.config, self.data_loader)
                
                earnings = events.get_earnings_calendar(days_ahead=60)
                # Filter for this symbol
                symbol_earnings = [e for e in earnings if e.get('symbol') == symbol or symbol.replace('.NS', '').replace('.BO', '') in e.get('company_name', '')]
                
                corp_actions = events.get_corporate_actions(symbol, days=90)
                regulatory = events.get_regulatory_events(symbol, days=90)
                
                event_data = {}
                if symbol_earnings:
                    event_data['upcoming_earnings'] = symbol_earnings[:3]
                if corp_actions:
                    event_data['corporate_actions'] = corp_actions[:5]
                if regulatory:
                    event_data['regulatory_events'] = regulatory[:5]
                
                if event_data:
                    details['event_data'] = event_data
        except Exception as e:
            logger.debug(f"Error fetching event data: {e}")
            details['event_data'] = {}
        
        # Fetch Enhanced Sentiment Data
        try:
            symbol = idea.get('symbol', '')
            if symbol:
                from quantdesk.sentiment_enhanced import EnhancedSentimentAnalysis
                enhanced_sentiment = EnhancedSentimentAnalysis(self.config)
                
                # No external news source (Moneycontrol removed)
                news_items = []
                
                comprehensive = enhanced_sentiment.get_comprehensive_sentiment(symbol, news_items)
                if comprehensive:
                    details['sentiment_data'] = comprehensive
        except Exception as e:
            logger.debug(f"Error fetching enhanced sentiment: {e}")
            details['sentiment_data'] = {}
        
        # Fetch Indian Market Features
        try:
            symbol = idea.get('symbol', '')
            if symbol:
                from quantdesk.indian_market import IndianMarketFeatures
                indian = IndianMarketFeatures(self.config, self.data_loader)
                
                # Build features dict
                features = {
                    'is_fno_stock': indian.is_fno_stock(symbol),
                    'settlement_cycle': 'T+1'
                }
                
                # Get circuit status
                circuit = indian.check_circuit_status(symbol, self.data_loader)
                if circuit:
                    change_pct = abs(circuit.get('change_pct', 0))
                    # Determine circuit limit based on change percentage
                    if change_pct >= 19.5:
                        features['circuit_limit'] = 20.0
                    elif change_pct >= 9.5:
                        features['circuit_limit'] = 10.0
                    elif change_pct >= 4.5:
                        features['circuit_limit'] = 5.0
                    features['circuit_status'] = circuit.get('circuit_type', 'Normal')
                
                # Get delivery data if available
                delivery = indian.get_delivery_analysis(symbol)
                if delivery and delivery.get('data_available'):
                    features['delivery_percentage'] = delivery.get('delivery_pct')
                
                # Get tax optimization ideas (if we have entry price/date)
                current_price = idea.get('current_price', 0)
                if current_price > 0:
                    from datetime import datetime
                    tax_ideas = indian.get_tax_optimization_ideas(
                        symbol, datetime.now(), current_price, current_price
                    )
                    if tax_ideas:
                        features['tax_optimization_tips'] = [t.get('description', '') for t in tax_ideas]
                
                details['indian_features'] = features
        except Exception as e:
            logger.debug(f"Error fetching Indian market features: {e}")
            details['indian_features'] = {}
        
        # Fetch Enhanced Position Sizing
        try:
            from quantdesk.position_sizing_enhanced import EnhancedPositionSizing
            enhanced_sizing = EnhancedPositionSizing(self.config)
            
            composite_score = idea.get('composite_score', 0)
            current_price = idea.get('current_price', 0)
            stop_loss = idea.get('stop_loss', 0)
            equity = self.config.get('backtest', {}).get('initial_capital', 100000)
            
            if current_price > 0 and stop_loss > 0:
                # Calculate win rate and avg win/loss from composite score
                # Higher score = higher win rate
                win_rate = min(0.7, max(0.3, 0.5 + (composite_score / 200)))  # 30-70% range
                avg_win = abs((idea.get('target', current_price) - current_price) / current_price) if idea.get('target') else 0.05
                avg_loss = abs((current_price - stop_loss) / current_price) if stop_loss > 0 else 0.03
                
                # Get Kelly sizing
                kelly_result = enhanced_sizing.kelly_criterion_sizing(win_rate, avg_win, avg_loss, equity)
                
                # Get volatility-based sizing
                vol_result = enhanced_sizing.volatility_based_sizing(
                    idea.get('symbol', ''), 0.15, equity, self.data_loader
                ) if self.data_loader else {}
                
                # Combine results
                sizing_result = {
                    'kelly_fraction': kelly_result.get('kelly_fraction'),
                    'risk_parity_size': None,  # Would need portfolio context
                    'factor_based_size': None,  # Would need factor analysis
                    'volatility_based_size': vol_result.get('position_size_pct', 0) / 100 if vol_result else None,
                    'recommended_size_pct': kelly_result.get('position_size_pct', 0),
                    'sizing_factors': {
                        'conviction_score': min(100, max(0, 50 + composite_score)),
                        'liquidity_score': 50,  # Placeholder
                        'volatility_adjustment': 1.0
                    }
                }
                
                if sizing_result.get('kelly_fraction') or sizing_result.get('volatility_based_size'):
                    details['position_sizing'] = sizing_result
        except Exception as e:
            logger.debug(f"Error calculating enhanced position sizing: {e}")
            details['position_sizing'] = {}
        
        return details
    
    def _display_detailed_signals_in_popup(self, details_text, details):
        """Display comprehensive signal details - mode-aware"""
        try:
            # Check if widget still exists
            try:
                details_text.winfo_exists()
            except tk.TclError:
                logger.warning("Details popup was closed, skipping display")
                return
            
            idea = details['idea']
            indicators = details.get('indicators', {})
            options_metrics = details.get('options_metrics', {})
            tech_sigs = details.get('tech_sigs', {})
            options_sigs = details.get('options_sigs', {})
            
            mode = self.mode_var.get()
            is_quant_mode = (mode == "Quant")
            
            # Clear and add detailed content
            try:
                details_text.delete(1.0, tk.END)
            except tk.TclError:
                logger.warning("Widget destroyed during delete")
                return
            
            symbol = idea.get('symbol', '')
            if not symbol:
                logger.warning("Missing symbol in idea data")
                symbol = 'UNKNOWN'
            company_name = next((name for name, sym in self.selected_stocks if sym == symbol), 
                               format_symbol_display(symbol))
            action = idea.get('action') or idea.get('final_signal', 'NEUTRAL')
            
            # Format dates using safe formatter
            data_date_str = format_date_safe(idea.get('data_date'), '%d-%b-%Y')
            timestamp_str = format_date_safe(idea.get('timestamp'), '%d-%b-%Y %H:%M:%S')
            
            if is_quant_mode:
                header = f"📈 QUANTITATIVE SIGNAL ANALYSIS: {company_name} ({symbol})\n"
                header += "=" * 90 + "\n"
                header += f"Mode: QUANT DESK\n"
                header += f"Data Date: {data_date_str} | Analysis Time: {timestamp_str}\n"
                header += "=" * 90 + "\n\n"
            else:
                header = f"📊 COMPREHENSIVE SIGNAL ANALYSIS: {company_name} ({symbol})\n"
                header += "=" * 80 + "\n"
                header += f"Data Date: {data_date_str} | Analysis Time: {timestamp_str}\n"
                header += "=" * 80 + "\n\n"
            details_text.insert(tk.END, header)
            
            # Overall Summary - Make Action and Stop Loss Prominent
            current_price = idea.get('current_price', 0)
            stop_loss = idea.get('stop_loss', 0)
            target = idea.get('target', 0)
            
            if is_quant_mode:
                summary = f"🎯 QUANTITATIVE TRADE SUMMARY\n"
                summary += "=" * 90 + "\n"
                summary += f"📊 TRADE RECOMMENDATION\n"
                summary += "-" * 90 + "\n"
                
                # Make action very prominent
                action_emoji = "🟢" if action == "LONG" else "🔴" if action == "SHORT" else "🟡"
                summary += f"{action_emoji} ACTION: {action:8s} @ ₹{current_price:>10.2f}\n"
                summary += f"   Confidence: {idea.get('confidence', 0):>5.0f}%\n"
                summary += "-" * 90 + "\n"
                
                # Prominent Stop Loss and Target section
                summary += f"🛡️  RISK MANAGEMENT (Based on Market Analysis)\n"
                summary += "-" * 90 + "\n"
                if current_price > 0 and stop_loss > 0 and target > 0:
                    stop_loss_pct = abs((stop_loss - current_price) / current_price * 100)
                    target_pct = abs((target - current_price) / current_price * 100)
                    risk_reward = abs((target - current_price) / (current_price - stop_loss)) if abs(current_price - stop_loss) > 0 else 0
                    
                    summary += f"   ⚠️  STOP LOSS:    ₹{stop_loss:>10.2f} ({stop_loss_pct:>5.2f}% from entry)\n"
                    summary += f"   🎯 TARGET:       ₹{target:>10.2f} ({target_pct:>5.2f}% from entry)\n"
                    summary += f"   📈 RISK:REWARD:  1:{risk_reward:>5.2f}\n"
                    
                    # Add recommendation based on action
                    if action == "LONG":
                        summary += f"\n   💡 RECOMMENDATION: Buy at ₹{current_price:.2f} or lower\n"
                        summary += f"      → Set Stop Loss at ₹{stop_loss:.2f} (protect {stop_loss_pct:.2f}% downside)\n"
                        summary += f"      → Take Profit at ₹{target:.2f} (target {target_pct:.2f}% upside)\n"
                    elif action == "SHORT":
                        summary += f"\n   💡 RECOMMENDATION: Sell at ₹{current_price:.2f} or higher\n"
                        summary += f"      → Set Stop Loss at ₹{stop_loss:.2f} (protect {abs((stop_loss - current_price) / current_price * 100):.2f}% upside)\n"
                        summary += f"      → Take Profit at ₹{target:.2f} (target {target_pct:.2f}% downside)\n"
                    else:
                        summary += f"\n   💡 RECOMMENDATION: Wait for clearer signal (NEUTRAL)\n"
                else:
                    # Calculate stop loss and target if missing
                    if current_price > 0:
                        if action == "LONG":
                            # Default 2% stop loss, 3% target for LONG
                            calculated_stop = current_price * 0.98
                            calculated_target = current_price * 1.03
                        elif action == "SHORT":
                            # Default 2% stop loss, 3% target for SHORT
                            calculated_stop = current_price * 1.02
                            calculated_target = current_price * 0.97
                        else:
                            calculated_stop = current_price * 0.99
                            calculated_target = current_price * 1.01
                        
                        stop_loss_pct = abs((calculated_stop - current_price) / current_price * 100)
                        target_pct = abs((calculated_target - current_price) / current_price * 100)
                        risk_reward = abs((calculated_target - current_price) / (current_price - calculated_stop)) if abs(current_price - calculated_stop) > 0 else 0
                        
                        summary += f"   ⚠️  STOP LOSS:    ₹{calculated_stop:>10.2f} ({stop_loss_pct:>5.2f}% from entry) [Calculated]\n"
                        summary += f"   🎯 TARGET:       ₹{calculated_target:>10.2f} ({target_pct:>5.2f}% from entry) [Calculated]\n"
                        summary += f"   📈 RISK:REWARD:  1:{risk_reward:>5.2f}\n"
                        
                        if action == "LONG":
                            summary += f"\n   💡 RECOMMENDATION: Buy at ₹{current_price:.2f} or lower\n"
                            summary += f"      → Set Stop Loss at ₹{calculated_stop:.2f} (protect {stop_loss_pct:.2f}% downside)\n"
                            summary += f"      → Take Profit at ₹{calculated_target:.2f} (target {target_pct:.2f}% upside)\n"
                        elif action == "SHORT":
                            summary += f"\n   💡 RECOMMENDATION: Sell at ₹{current_price:.2f} or higher\n"
                            summary += f"      → Set Stop Loss at ₹{calculated_stop:.2f} (protect {stop_loss_pct:.2f}% upside)\n"
                            summary += f"      → Take Profit at ₹{calculated_target:.2f} (target {target_pct:.2f}% downside)\n"
                    else:
                        summary += f"   ⚠️  STOP LOSS:    Not available (price data missing)\n"
                        summary += f"   🎯 TARGET:       Not available (price data missing)\n"
                
                summary += "=" * 90 + "\n\n"
                summary += f"COMPOSITE SCORE: {idea.get('composite_score', 0):>6.1f} (Range: -100 to +100)\n"
                tech_score = idea.get('tech_score', idea.get('scores', {}).get('technical', 50))
                options_score = idea.get('options_score', 0)
                # Convert options_score if it's in 0-100 range to -100 to +100
                if isinstance(options_score, (int, float)) and 0 <= options_score <= 100:
                    options_score = (options_score - 50) * 2
                summary += f"  ├─ Technical Score:    {tech_score:>6.1f} (Weight: {self.config['signals']['composite_weights']['technical']*100:.0f}%)\n"
                summary += f"  ├─ Options Score:      {options_score:>6.1f} (Weight: {self.config['signals']['composite_weights']['options']*100:.0f}%)\n"
                
                # Enhanced scores
                fund_score = idea.get('fundamental_score')
                sector_score = idea.get('sector_score')
                rs_rating = idea.get('rs_rating')
                
                if fund_score is not None:
                    fund_weight = self.config['signals'].get('fundamental_weight', 0.15) * 100
                    summary += f"  ├─ Fundamental Score:  {fund_score:>6.1f} (Weight: {fund_weight:.0f}%)\n"
                if sector_score is not None:
                    sector_weight = self.config['signals'].get('sector_weight', 0.10) * 100
                    summary += f"  ├─ Sector Score:       {sector_score:>6.1f} (Weight: {sector_weight:.0f}%)\n"
                if rs_rating is not None:
                    rs_weight = self.config['signals'].get('rs_weight', 0.10) * 100
                    summary += f"  └─ RS Rating:          {rs_rating:>6.1f} (Weight: {rs_weight:.0f}%)\n"
                else:
                    summary += "\n"
                summary += "\n"
                summary += f"📊 POSITION SIZING & RISK DETAILS:\n"
                summary += "-" * 90 + "\n"
                summary += f"  ├─ Position Size:      {idea.get('position_size_pct', 0):>5.2f}% of portfolio\n"
                summary += f"  ├─ Kelly Fraction:     {idea.get('kelly_fraction', 0):>5.4f} (Max: {self.config['risk']['max_kelly_fraction']})\n"
                if idea.get('shares'):
                    summary += f"  ├─ Recommended Shares: {idea['shares']:>6.0f}\n"
                    summary += f"  └─ Risk Amount:        ₹{idea.get('risk_amount', 0):>10.2f}\n"
                else:
                    summary += f"  └─ Estimated Win Rate: {idea.get('estimated_win_rate', 0):>5.1f}%\n"
                summary += "\n"
            else:
                # Retail mode - simpler but still prominent
                summary = f"🎯 TRADE RECOMMENDATION\n"
                summary += "=" * 80 + "\n"
                
                # Make action very prominent
                action_emoji = "🟢" if action == "LONG" else "🔴" if action == "SHORT" else "🟡"
                summary += f"{action_emoji} ACTION: {action} @ ₹{current_price:.2f}\n"
                summary += f"   Confidence: {idea.get('confidence', 0):.0f}%\n"
                summary += "-" * 80 + "\n"
                
                # Prominent Stop Loss and Target
                summary += f"🛡️  RISK MANAGEMENT\n"
                summary += "-" * 80 + "\n"
                stop_loss = idea.get('stop_loss', 0)
                target = idea.get('target', 0)
                
                if current_price > 0 and stop_loss > 0 and target > 0:
                    stop_loss_pct = abs((stop_loss - current_price) / current_price * 100)
                    target_pct = abs((target - current_price) / current_price * 100)
                    price_diff = abs(current_price - stop_loss)
                    risk_reward = abs((target - current_price) / price_diff) if price_diff > 0.01 else 0.0
                    
                    summary += f"   ⚠️  STOP LOSS: ₹{stop_loss:.2f} ({stop_loss_pct:.2f}%)\n"
                    summary += f"   🎯 TARGET: ₹{target:.2f} ({target_pct:.2f}%)\n"
                    summary += f"   📈 RISK:REWARD: 1:{risk_reward:.2f}\n"
                    
                    if action == "LONG":
                        summary += f"\n   💡 RECOMMENDATION: Buy at ₹{current_price:.2f}\n"
                        summary += f"      → Stop Loss: ₹{stop_loss:.2f} | Target: ₹{target:.2f}\n"
                    elif action == "SHORT":
                        summary += f"\n   💡 RECOMMENDATION: Sell at ₹{current_price:.2f}\n"
                        summary += f"      → Stop Loss: ₹{stop_loss:.2f} | Target: ₹{target:.2f}\n"
                else:
                    # Calculate if missing
                    if current_price > 0:
                        if action == "LONG":
                            calculated_stop = current_price * 0.98
                            calculated_target = current_price * 1.03
                        elif action == "SHORT":
                            calculated_stop = current_price * 1.02
                            calculated_target = current_price * 0.97
                        else:
                            calculated_stop = current_price * 0.99
                            calculated_target = current_price * 1.01
                        
                        stop_loss_pct = abs((calculated_stop - current_price) / current_price * 100)
                        target_pct = abs((calculated_target - current_price) / current_price * 100)
                        price_diff = abs(current_price - calculated_stop)
                        risk_reward = abs((calculated_target - current_price) / price_diff) if price_diff > 0.01 else 0.0
                        
                        summary += f"   ⚠️  STOP LOSS: ₹{calculated_stop:.2f} ({stop_loss_pct:.2f}%) [Calculated]\n"
                        summary += f"   🎯 TARGET: ₹{calculated_target:.2f} ({target_pct:.2f}%) [Calculated]\n"
                        summary += f"   📈 RISK:REWARD: 1:{risk_reward:.2f}\n"
                        
                        if action == "LONG":
                            summary += f"\n   💡 RECOMMENDATION: Buy at ₹{current_price:.2f}\n"
                            summary += f"      → Stop Loss: ₹{calculated_stop:.2f} | Target: ₹{calculated_target:.2f}\n"
                        elif action == "SHORT":
                            summary += f"\n   💡 RECOMMENDATION: Sell at ₹{current_price:.2f}\n"
                            summary += f"      → Stop Loss: ₹{calculated_stop:.2f} | Target: ₹{calculated_target:.2f}\n"
                    else:
                        summary += f"   ⚠️  STOP LOSS: Not available\n"
                        summary += f"   🎯 TARGET: Not available\n"
                
                summary += "=" * 80 + "\n\n"
                summary += f"Composite Score: {idea.get('composite_score', 0):.1f}\n"
                tech_score = idea.get('tech_score', idea.get('scores', {}).get('technical', 50))
                options_score = idea.get('options_score', 0)
                if isinstance(options_score, (int, float)) and 0 <= options_score <= 100:
                    options_score = (options_score - 50) * 2
                summary += f"  → Tech Score: {tech_score:.1f} | Options Score: {options_score:.1f}\n"
                summary += f"Position Size: {idea.get('position_size_pct', 0):.2f}% | Kelly Fraction: {idea.get('kelly_fraction', 0):.4f}\n"
                if idea.get('shares'):
                    summary += f"Recommended Shares: {idea['shares']} | Risk Amount: ₹{idea.get('risk_amount', 0):.2f}\n"
                summary += "\n"
            details_text.insert(tk.END, summary)
            
            # Strategy Bible (actionable summary)
            bible_lines = []
            insights = idea.get('insight_summary', []) or []
            risk_flags = idea.get('risk_flags', []) or []
            gate_notes = idea.get('gate_notes', []) or []
            data_quality = idea.get('data_quality', {}) or {}
            if insights or risk_flags or gate_notes:
                bible = "📜 STRATEGY BIBLE\n"
                bible += "-" * 80 + "\n"
                if insights:
                    bible += "Primary Insights:\n"
                    for line in insights:
                        bible += f"  • {line}\n"
                if gate_notes:
                    bible += "\nGates / Restrictions:\n"
                    for note in gate_notes:
                        bible += f"  • {note}\n"
                if risk_flags:
                    bible += "\nRisk Flags:\n"
                    for note in risk_flags:
                        bible += f"  • {note}\n"
                if data_quality:
                    bible += "\nData Quality:\n"
                    bible += f"  • Price OK: {data_quality.get('price_ok', False)}\n"
                    bible += f"  • OHLCV OK: {data_quality.get('has_ohlcv', False)}\n"
                    bible += f"  • Options OK: {data_quality.get('has_options', False)}\n"
                    if data_quality.get('data_date'):
                        bible += f"  • Data Date: {data_quality.get('data_date')}\n"
                bible += "\n"
                details_text.insert(tk.END, bible)

            # Probability & Expected Value
            prob = idea.get('success_probability')
            ev = idea.get('expected_value')
            ev_rr = idea.get('expected_value_rr')
            rr = idea.get('risk_reward')
            if prob is not None or ev is not None:
                prob_section = "🎯 PROBABILITY & EXPECTED VALUE\n"
                prob_section += "-" * 80 + "\n"
                if prob is not None:
                    prob_section += f"Estimated Success Probability: {prob*100:.1f}%\n"
                if rr is not None:
                    prob_section += f"Risk:Reward: {rr:.2f}:1\n"
                if ev is not None:
                    prob_section += f"Expected Value (₹): {ev:.2f}\n"
                if ev_rr is not None:
                    prob_section += f"Expected Value (R-multiple): {ev_rr:.2f}\n"
                prob_section += "\n"
                details_text.insert(tk.END, prob_section)

            # Entry checklist
            checklist = idea.get('entry_checklist', []) or []
            if checklist:
                checklist_section = "✅ ENTRY CHECKLIST\n"
                checklist_section += "-" * 80 + "\n"
                for item in checklist:
                    ok = item.get('ok', False)
                    status = "PASS" if ok else "FAIL"
                    checklist_section += f"  • {status}: {item.get('item', '')} — {item.get('note', '')}\n"
                checklist_section += "\n"
                details_text.insert(tk.END, checklist_section)

            # Strategy recommendations
            strategies = idea.get('strategy_recommendations', []) or []
            if strategies:
                strat_section = "🧭 STRATEGY RECOMMENDATIONS\n"
                strat_section += "-" * 80 + "\n"
                for s in strategies:
                    strat_section += f"  • {s.get('name', '')}: {s.get('why', '')}\n"
                strat_section += "\n"
                details_text.insert(tk.END, strat_section)
            
            # Technical Indicators Section
            if indicators:
                tech_section = f"📈 TECHNICAL INDICATORS\n"
                tech_section += "-" * 80 + "\n"
                
                # RSI
                if indicators.get('rsi') is not None:
                    rsi = indicators['rsi']
                    rsi_status = ""
                    if rsi < 30:
                        rsi_status = "OVERSOLD (Bullish) - Stock may bounce"
                    elif rsi > 70:
                        rsi_status = "OVERBOUGHT (Bearish) - Stock may pullback"
                    elif 30 <= rsi <= 50:
                        rsi_status = "Neutral-Bearish - Weak momentum"
                    else:
                        rsi_status = "Neutral-Bullish - Moderate momentum"
                    tech_section += f"RSI (14): {rsi:.2f} → {rsi_status}\n"
                
                # MACD
                if indicators.get('macd') is not None and indicators.get('macd_signal') is not None:
                    macd = indicators['macd']
                    macd_sig = indicators['macd_signal']
                    macd_status = "BULLISH" if macd > macd_sig else "BEARISH"
                    macd_cross = "Above signal line" if macd > macd_sig else "Below signal line"
                    tech_section += f"MACD: {macd:.2f} | Signal: {macd_sig:.2f} → {macd_status} ({macd_cross})\n"
                
                # Moving Averages
                if indicators.get('sma_20') is not None and indicators.get('sma_50') is not None:
                    sma20 = indicators['sma_20']
                    sma50 = indicators['sma_50']
                    current = indicators.get('close', idea['current_price'])
                    ma_status = ""
                    if current > sma20 > sma50:
                        ma_status = "STRONG BULLISH - Price above both MAs"
                    elif current > sma20 and sma20 < sma50:
                        ma_status = "MIXED - Short-term bullish, long-term bearish"
                    elif current < sma20 < sma50:
                        ma_status = "STRONG BEARISH - Price below both MAs"
                    else:
                        ma_status = "MIXED - Short-term bearish, long-term bullish"
                    tech_section += f"SMA 20: ₹{sma20:.2f} | SMA 50: ₹{sma50:.2f} | Current: ₹{current:.2f}\n"
                    tech_section += f"  → {ma_status}\n"
                
                # Bollinger Bands
                if indicators.get('bb_upper') is not None and indicators.get('bb_lower') is not None:
                    bb_upper = indicators['bb_upper']
                    bb_lower = indicators['bb_lower']
                    bb_middle = indicators.get('bb_middle', (bb_upper + bb_lower) / 2)
                    current = indicators.get('close', idea['current_price'])
                    bb_width = ((bb_upper - bb_lower) / bb_middle) * 100 if bb_middle > 0 else 0
                    
                    bb_status = ""
                    if current > bb_upper:
                        bb_status = "ABOVE UPPER BAND - Strong momentum, may be overextended"
                    elif current < bb_lower:
                        bb_status = "BELOW LOWER BAND - Oversold, may bounce"
                    elif bb_width < 2:
                        bb_status = "SQUEEZE - Low volatility, potential for big move"
                    else:
                        bb_status = "WITHIN BANDS - Normal volatility"
                    
                    tech_section += f"Bollinger Bands: Upper ₹{bb_upper:.2f} | Middle ₹{bb_middle:.2f} | Lower ₹{bb_lower:.2f}\n"
                    tech_section += f"Band Width: {bb_width:.2f}% | Current: ₹{current:.2f}\n"
                    tech_section += f"  → {bb_status}\n"
                
                # Volume
                if indicators.get('volume') is not None and indicators.get('volume_ma') is not None:
                    volume = indicators['volume']
                    volume_ma = indicators['volume_ma']
                    volume_ratio = volume / volume_ma if volume_ma > 0 else 1
                    vol_status = ""
                    if volume_ratio > 2.0:
                        vol_status = "VERY HIGH - Strong conviction move"
                    elif volume_ratio > 1.5:
                        vol_status = "HIGH - Above average interest"
                    elif volume_ratio > 1.0:
                        vol_status = "ABOVE AVERAGE - Moderate interest"
                    else:
                        vol_status = "BELOW AVERAGE - Weak interest"
                    tech_section += f"Volume: {volume:,.0f} | 20-day Avg: {volume_ma:,.0f} | Ratio: {volume_ratio:.2f}x\n"
                    tech_section += f"  → {vol_status}\n"
                
                tech_section += "\n"
                details_text.insert(tk.END, tech_section)
            
            # Technical Signals Breakdown
            if tech_sigs:
                if is_quant_mode:
                    signals_section = f"🔍 TECHNICAL SIGNALS BREAKDOWN - QUANTITATIVE METRICS\n"
                    signals_section += "-" * 90 + "\n"
                else:
                    signals_section = f"🔍 TECHNICAL SIGNALS BREAKDOWN\n"
                    signals_section += "-" * 80 + "\n"
                
                signal_names = {
                    'breakout': 'Price Breakout',
                    'rsi': 'RSI Signal',
                    'macd': 'MACD Signal',
                    'bollinger': 'Bollinger Bands',
                    'volume': 'Volume Signal'
                }
                
                for signal_name, signal_value in tech_sigs.items():
                    # Handle different signal formats
                    if isinstance(signal_value, tuple) and len(signal_value) >= 3:
                        triggered, strength, reason = signal_value[0], signal_value[1], signal_value[2]
                    elif isinstance(signal_value, bool):
                        triggered = signal_value
                        strength = 1.0 if triggered else 0.0
                        reason = f"{signal_name} signal {'triggered' if triggered else 'not triggered'}"
                    elif isinstance(signal_value, dict):
                        triggered = signal_value.get('triggered', signal_value.get('signal', False))
                        strength = signal_value.get('strength', 1.0 if triggered else 0.0)
                        reason = signal_value.get('reason', f"{signal_name} signal")
                    else:
                        continue
                    
                    signal_display = signal_names.get(signal_name, signal_name.title())
                    status = "✅ TRIGGERED" if triggered else "❌ NOT TRIGGERED"
                    strength_pct = strength * 100
                    
                    if is_quant_mode:
                        weight = self.config['signals']['technical_weights'].get(signal_name, 0) * 100
                        contribution = strength * weight
                        signals_section += f"{signal_display:20s} | Status: {status:15s} | Strength: {strength_pct:>5.1f}% | Weight: {weight:>5.1f}% | Contribution: {contribution:>5.2f}\n"
                        if triggered and reason:
                            signals_section += f"  {'':20s} | Reason: {reason}\n"
                            try:
                                explanation = self.explainer.explain_signal(reason)
                                if explanation:
                                    signals_section += f"  {'':20s} | 💡 {explanation}\n"
                            except Exception:
                                pass  # Ignore explanation errors, continue with signal display
                    else:
                        signals_section += f"{signal_display}: {status}\n"
                        if triggered and reason:
                            signals_section += f"  Strength: {strength_pct:.1f}% | Reason: {reason}\n"
                            try:
                                explanation = self.explainer.explain_signal(reason)
                                if explanation:
                                    signals_section += f"  💡 {explanation}\n"
                            except:
                                pass
                    signals_section += "\n"
                
                details_text.insert(tk.END, signals_section)
            
            # Options Market Analysis
            if options_metrics:
                if is_quant_mode:
                    options_section = f"📊 OPTIONS MARKET ANALYSIS - QUANTITATIVE METRICS\n"
                    options_section += "-" * 90 + "\n"
                else:
                    options_section = f"📊 OPTIONS MARKET ANALYSIS\n"
                    options_section += "-" * 80 + "\n"
                
                pcr = options_metrics.get('pcr', 0)
                pcr_status = ""
                if pcr > 1.2:
                    pcr_status = "BEARISH - More puts than calls (traders expecting downside)"
                elif pcr < 0.8:
                    pcr_status = "BULLISH - More calls than puts (traders expecting upside)"
                else:
                    pcr_status = "NEUTRAL - Balanced sentiment"
                
                if is_quant_mode:
                    options_section += f"PUT-CALL RATIO (PCR): {pcr:>6.3f} → {pcr_status}\n"
                    options_section += f"  ├─ Total Call OI:    {options_metrics.get('total_call_oi', 0):>15,}\n"
                    options_section += f"  ├─ Total Put OI:     {options_metrics.get('total_put_oi', 0):>15,}\n"
                    options_section += f"  └─ OI Difference:    {options_metrics.get('total_put_oi', 0) - options_metrics.get('total_call_oi', 0):>15,}\n"
                else:
                    options_section += f"Put-Call Ratio (PCR): {pcr:.3f} → {pcr_status}\n"
                    options_section += f"  Total Call OI: {options_metrics.get('total_call_oi', 0):,}\n"
                    options_section += f"  Total Put OI: {options_metrics.get('total_put_oi', 0):,}\n"
                
                avg_iv = options_metrics.get('avg_iv', 0)
                if avg_iv > 0:
                    iv_status = ""
                    if avg_iv > 0.30:
                        iv_status = "HIGH - Options expensive, good for selling"
                    elif avg_iv < 0.20:
                        iv_status = "LOW - Options cheap, good for buying"
                    else:
                        iv_status = "MODERATE - Normal pricing"
                    options_section += f"Average Implied Volatility: {avg_iv*100:.2f}% → {iv_status}\n"
                
                options_section += "\n"
                details_text.insert(tk.END, options_section)
            
            # Options Signals Breakdown
            if options_sigs:
                if is_quant_mode:
                    opt_signals_section = f"🔍 OPTIONS SIGNALS BREAKDOWN - QUANTITATIVE METRICS\n"
                    opt_signals_section += "-" * 90 + "\n"
                else:
                    opt_signals_section = f"🔍 OPTIONS SIGNALS BREAKDOWN\n"
                    opt_signals_section += "-" * 80 + "\n"
                
                for signal_name, signal_value in options_sigs.items():
                    # Handle different signal formats
                    if isinstance(signal_value, tuple) and len(signal_value) >= 3:
                        triggered, strength, reason = signal_value[0], signal_value[1], signal_value[2]
                    elif isinstance(signal_value, bool):
                        triggered = signal_value
                        strength = 1.0 if triggered else 0.0
                        reason = f"{signal_name} signal {'triggered' if triggered else 'not triggered'}"
                    elif isinstance(signal_value, dict):
                        triggered = signal_value.get('triggered', signal_value.get('signal', False))
                        strength = signal_value.get('strength', 1.0 if triggered else 0.0)
                        reason = signal_value.get('reason', f"{signal_name} signal")
                    else:
                        continue
                    
                    status = "✅ TRIGGERED" if triggered else "❌ NOT TRIGGERED"
                    strength_pct = strength * 100
                    
                    if is_quant_mode:
                        weight = self.config['signals']['options_weights'].get(signal_name, 0) * 100
                        contribution = strength * weight
                        opt_signals_section += f"{signal_name.upper():20s} | Status: {status:15s} | Strength: {strength_pct:>5.1f}% | Weight: {weight:>5.1f}% | Contribution: {contribution:>5.2f}\n"
                        if triggered and reason:
                            opt_signals_section += f"  {'':20s} | Reason: {reason}\n"
                            try:
                                explanation = self.explainer.explain_signal(reason)
                                if explanation:
                                    opt_signals_section += f"  {'':20s} | 💡 {explanation}\n"
                            except Exception:
                                pass  # Ignore explanation errors, continue with signal display
                    else:
                        opt_signals_section += f"{signal_name.upper()}: {status}\n"
                        if triggered and reason:
                            opt_signals_section += f"  Strength: {strength_pct:.1f}% | Reason: {reason}\n"
                            try:
                                explanation = self.explainer.explain_signal(reason)
                                if explanation:
                                    opt_signals_section += f"  💡 {explanation}\n"
                            except:
                                pass
                    opt_signals_section += "\n"
                
                details_text.insert(tk.END, opt_signals_section)
            
            # Fundamental Analysis Section
            fund_data = idea.get('fundamental_data')
            if fund_data:
                if is_quant_mode:
                    fund_section = f"💰 FUNDAMENTAL ANALYSIS - QUANTITATIVE METRICS\n"
                    fund_section += "-" * 90 + "\n"
                else:
                    fund_section = f"💰 FUNDAMENTAL ANALYSIS\n"
                    fund_section += "-" * 80 + "\n"
                
                fund_score = fund_data.get('fundamental_score', 50)
                fund_section += f"Fundamental Score: {fund_score:.1f}/100\n\n"
                
                # Key ratios
                pe = fund_data.get('pe_ratio')
                pb = fund_data.get('price_to_book')
                roe = fund_data.get('roe')
                roce = fund_data.get('roce')
                debt_equity = fund_data.get('debt_to_equity')
                current_ratio = fund_data.get('current_ratio')
                
                if pe is not None:
                    pe_status = "Undervalued" if pe < 20 else "Fair" if pe < 30 else "Overvalued"
                    fund_section += f"P/E Ratio: {pe:.2f} → {pe_status}\n"
                
                if pb is not None:
                    pb_status = "Undervalued" if pb < 2 else "Fair" if pb < 4 else "Overvalued"
                    fund_section += f"P/B Ratio: {pb:.2f} → {pb_status}\n"
                
                if roe is not None:
                    roe_pct = roe * 100 if roe < 1 else roe
                    roe_status = "Excellent" if roe_pct > 20 else "Good" if roe_pct > 15 else "Fair" if roe_pct > 10 else "Poor"
                    fund_section += f"ROE: {roe_pct:.2f}% → {roe_status}\n"
                
                if roce is not None:
                    roce_pct = roce * 100 if roce < 1 else roce
                    fund_section += f"ROCE: {roce_pct:.2f}%\n"
                
                if debt_equity is not None:
                    de_status = "Low Debt" if debt_equity < 1 else "Moderate" if debt_equity < 2 else "High Debt"
                    fund_section += f"Debt-to-Equity: {debt_equity:.2f} → {de_status}\n"
                
                if current_ratio is not None:
                    cr_status = "Strong" if current_ratio > 2 else "Adequate" if current_ratio > 1 else "Weak"
                    fund_section += f"Current Ratio: {current_ratio:.2f} → {cr_status}\n"
                
                fund_section += "\n"
                details_text.insert(tk.END, fund_section)
            
            # Sector Analysis Section
            sector_data = idea.get('sector_data')
            if sector_data:
                if is_quant_mode:
                    sector_section = f"🏭 SECTOR ANALYSIS - QUANTITATIVE METRICS\n"
                    sector_section += "-" * 90 + "\n"
                else:
                    sector_section = f"🏭 SECTOR ANALYSIS\n"
                    sector_section += "-" * 80 + "\n"
                
                sector_name = sector_data.get('sector', 'Unknown')
                sector_score = sector_data.get('sector_momentum_score', 50)
                return_rank = sector_data.get('return_rank')
                percentile = sector_data.get('percentile')
                is_outperformer = sector_data.get('is_outperformer', False)
                
                sector_section += f"Sector: {sector_name}\n"
                sector_section += f"Sector Momentum Score: {sector_score:.1f}/100\n"
                
                if return_rank is not None:
                    sector_section += f"Return Rank: #{return_rank} in sector\n"
                
                if percentile is not None:
                    percentile_status = "Top Performer" if percentile > 80 else "Above Average" if percentile > 50 else "Below Average"
                    sector_section += f"Percentile: {percentile:.0f}th → {percentile_status}\n"
                
                if is_outperformer:
                    sector_section += f"Status: ✅ OUTPERFORMING sector peers\n"
                else:
                    sector_section += f"Status: ⚠️ Underperforming sector peers\n"
                
                sector_section += "\n"
                details_text.insert(tk.END, sector_section)
            
            # Relative Strength Section
            rs_data = idea.get('rs_data')
            if rs_data:
                if is_quant_mode:
                    rs_section = f"📊 RELATIVE STRENGTH ANALYSIS - QUANTITATIVE METRICS\n"
                    rs_section += "-" * 90 + "\n"
                else:
                    rs_section = f"📊 RELATIVE STRENGTH ANALYSIS\n"
                    rs_section += "-" * 80 + "\n"
                
                rs_rating = rs_data.get('rs_rating', 50)
                momentum_rank = rs_data.get('momentum_rank')
                beta = rs_data.get('beta')
                alpha = rs_data.get('alpha')
                correlation = rs_data.get('correlation')
                
                rs_status = "Very Strong" if rs_rating > 80 else "Strong" if rs_rating > 70 else "Moderate" if rs_rating > 50 else "Weak"
                rs_section += f"RS Rating: {rs_rating:.1f}/100 → {rs_status}\n"
                
                if momentum_rank is not None:
                    rs_section += f"Momentum Rank: #{momentum_rank}\n"
                
                if beta is not None:
                    beta_status = "High Volatility" if beta > 1.2 else "Moderate" if beta > 0.8 else "Low Volatility"
                    rs_section += f"Beta: {beta:.2f} → {beta_status}\n"
                
                if alpha is not None:
                    alpha_pct = alpha * 100 if abs(alpha) < 1 else alpha
                    alpha_status = "Outperforming" if alpha_pct > 0 else "Underperforming"
                    rs_section += f"Alpha: {alpha_pct:.2f}% → {alpha_status}\n"
                
                if correlation is not None:
                    corr_status = "High Correlation" if correlation > 0.7 else "Moderate" if correlation > 0.5 else "Low Correlation"
                    rs_section += f"Correlation with Benchmark: {correlation:.2f} → {corr_status}\n"
                
                rs_section += "\n"
                details_text.insert(tk.END, rs_section)
            
            # Market Regime Section
            regime_data = idea.get('regime_data')
            if regime_data:
                if is_quant_mode:
                    regime_section = f"🌍 MARKET REGIME ANALYSIS - QUANTITATIVE METRICS\n"
                    regime_section += "-" * 90 + "\n"
                else:
                    regime_section = f"🌍 MARKET REGIME ANALYSIS\n"
                    regime_section += "-" * 80 + "\n"
                
                regime = regime_data.get('regime', 'Unknown')
                regime_score = regime_data.get('regime_score', 0)
                trend = regime_data.get('trend', '')
                volatility_regime = regime_data.get('volatility_regime', '')
                momentum = regime_data.get('momentum', '')
                
                regime_section += f"Current Regime: {regime}\n"
                regime_section += f"Regime Score: {regime_score:.2f}\n"
                regime_section += f"Trend: {trend}\n"
                regime_section += f"Volatility: {volatility_regime}\n"
                regime_section += f"Momentum: {momentum}\n"
                
                # Get regime strategies
                try:
                    from quantdesk import MarketRegimeDetection
                    regime_detector = MarketRegimeDetection(self.config, self.data_loader)
                    strategies = regime_detector.get_regime_strategies(regime_data)
                    if strategies:
                        regime_section += "\nRecommended Strategies:\n"
                        for strategy in strategies[:3]:
                            regime_section += f"  • {strategy.get('strategy', '')}: {strategy.get('description', '')}\n"
                except Exception:
                    pass
                
                regime_section += "\n"
                details_text.insert(tk.END, regime_section)
            
            # Multi-Timeframe Section
            mtf_data = idea.get('multitimeframe_data')
            if mtf_data:
                if is_quant_mode:
                    mtf_section = f"📅 MULTI-TIMEFRAME ANALYSIS - QUANTITATIVE METRICS\n"
                    mtf_section += "-" * 90 + "\n"
                else:
                    mtf_section = f"📅 MULTI-TIMEFRAME ANALYSIS\n"
                    mtf_section += "-" * 80 + "\n"
                
                alignment = mtf_data.get('alignment', {})
                daily = mtf_data.get('daily', {})
                weekly = mtf_data.get('weekly', {})
                monthly = mtf_data.get('monthly', {})
                
                if alignment:
                    mtf_section += f"Timeframe Alignment: {alignment.get('alignment', 'Mixed')}\n"
                    mtf_section += f"Alignment Strength: {alignment.get('strength', 'Weak')}\n"
                    mtf_section += f"Recommendation: {alignment.get('recommendation', 'Neutral')}\n\n"
                
                if daily:
                    mtf_section += f"Daily: {daily.get('trend', 'N/A')} | RSI: {daily.get('rsi', 50):.1f} | Momentum: {daily.get('momentum_1m', 0):.2f}%\n"
                if weekly:
                    mtf_section += f"Weekly: {weekly.get('trend', 'N/A')} | RSI: {weekly.get('rsi', 50):.1f} | Momentum: {weekly.get('momentum_1m', 0):.2f}%\n"
                if monthly:
                    mtf_section += f"Monthly: {monthly.get('trend', 'N/A')} | RSI: {monthly.get('rsi', 50):.1f} | Momentum: {monthly.get('momentum_1m', 0):.2f}%\n"
                
                # Add signals
                mtf_signals = idea.get('multitimeframe_signals')
                if mtf_signals and mtf_signals.get('signals'):
                    mtf_section += "\nTimeframe Signals:\n"
                    for signal in mtf_signals['signals'][:3]:
                        mtf_section += f"  • {signal}\n"
                
                mtf_section += "\n"
                details_text.insert(tk.END, mtf_section)
            
            # Options Flow Section
            options_flow = idea.get('options_flow')
            if options_flow:
                if is_quant_mode:
                    flow_section = f"🌊 OPTIONS FLOW ANALYSIS - QUANTITATIVE METRICS\n"
                    flow_section += "-" * 90 + "\n"
                else:
                    flow_section = f"🌊 OPTIONS FLOW ANALYSIS\n"
                    flow_section += "-" * 80 + "\n"
                
                flow_section += f"Overall Flow Signal: {options_flow.get('overall_signal', 'Neutral')}\n"
                flow_section += f"Flow Direction: {options_flow.get('flow_direction', 'Neutral')}\n"
                flow_section += f"PCR (OI): {options_flow.get('pcr_oi', 0):.3f}\n"
                flow_section += f"PCR (Volume): {options_flow.get('pcr_volume', 0):.3f}\n"
                flow_section += f"Confidence: {options_flow.get('confidence', 0):.0f}%\n"
                
                unusual = options_flow.get('unusual_activities', [])
                if unusual:
                    flow_section += "\nUnusual Activities:\n"
                    for activity in unusual[:3]:
                        flow_section += f"  • {activity.get('type', '')} at ₹{activity.get('strike', 0):.0f} - {activity.get('signal', 'Neutral')}\n"
                
                flow_section += "\n"
                details_text.insert(tk.END, flow_section)
            
            # Risk-Adjusted Metrics Section
            risk_metrics = details.get('risk_metrics')
            if risk_metrics:
                if is_quant_mode:
                    risk_section = f"📉 RISK-ADJUSTED METRICS - QUANTITATIVE ANALYSIS\n"
                    risk_section += "-" * 90 + "\n"
                else:
                    risk_section = f"📉 RISK-ADJUSTED METRICS\n"
                    risk_section += "-" * 80 + "\n"
                
                sharpe = risk_metrics.get('sharpe_ratio')
                sortino = risk_metrics.get('sortino_ratio')
                calmar = risk_metrics.get('calmar_ratio')
                max_dd = risk_metrics.get('max_drawdown')
                info_ratio = risk_metrics.get('information_ratio')
                volatility = risk_metrics.get('volatility')
                
                if sharpe is not None:
                    sharpe_status = "Excellent" if sharpe > 2 else "Good" if sharpe > 1 else "Fair" if sharpe > 0.5 else "Poor"
                    risk_section += f"Sharpe Ratio: {sharpe:.2f} → {sharpe_status} (risk-adjusted returns)\n"
                
                if sortino is not None:
                    sortino_status = "Excellent" if sortino > 2 else "Good" if sortino > 1 else "Fair" if sortino > 0.5 else "Poor"
                    risk_section += f"Sortino Ratio: {sortino:.2f} → {sortino_status} (downside risk-adjusted)\n"
                
                if calmar is not None:
                    calmar_status = "Excellent" if calmar > 3 else "Good" if calmar > 1 else "Fair" if calmar > 0.5 else "Poor"
                    risk_section += f"Calmar Ratio: {calmar:.2f} → {calmar_status} (return vs max drawdown)\n"
                
                if max_dd is not None:
                    dd_pct = max_dd * 100 if abs(max_dd) < 1 else max_dd
                    dd_status = "Low Risk" if abs(dd_pct) < 10 else "Moderate" if abs(dd_pct) < 20 else "High Risk"
                    risk_section += f"Maximum Drawdown: {dd_pct:.2f}% → {dd_status}\n"
                
                if info_ratio is not None:
                    ir_status = "Excellent" if info_ratio > 1 else "Good" if info_ratio > 0.5 else "Fair" if info_ratio > 0 else "Poor"
                    risk_section += f"Information Ratio: {info_ratio:.2f} → {ir_status} (active return vs tracking error)\n"
                
                if volatility is not None:
                    vol_pct = volatility * 100 if abs(volatility) < 1 else volatility
                    vol_status = "Low Volatility" if vol_pct < 20 else "Moderate" if vol_pct < 30 else "High Volatility"
                    risk_section += f"Volatility (Annualized): {vol_pct:.2f}% → {vol_status}\n"
                
                risk_section += "\n"
                details_text.insert(tk.END, risk_section)
            
            # Institutional Activity Section
            institutional_data = details.get('institutional_data')
            if institutional_data:
                if is_quant_mode:
                    inst_section = f"🏛️ INSTITUTIONAL ACTIVITY - SMART MONEY TRACKING\n"
                    inst_section += "-" * 90 + "\n"
                else:
                    inst_section = f"🏛️ INSTITUTIONAL ACTIVITY\n"
                    inst_section += "-" * 80 + "\n"
                
                fii_holding = institutional_data.get('fii_holding_pct')
                dii_holding = institutional_data.get('dii_holding_pct')
                fii_change = institutional_data.get('fii_holding_change_qoq')
                dii_change = institutional_data.get('dii_holding_change_qoq')
                mf_holding = institutional_data.get('mf_holding_pct')
                mf_change = institutional_data.get('mf_holding_change_qoq')
                promoter_holding = institutional_data.get('promoter_holding_pct')
                
                if fii_holding is not None:
                    fii_trend = "📈 Increasing" if fii_change and fii_change > 0 else "📉 Decreasing" if fii_change and fii_change < 0 else ""
                    inst_section += f"FII Holding: {fii_holding:.2f}% {fii_trend}\n"
                    if fii_change is not None:
                        inst_section += f"  QoQ Change: {fii_change:+.2f}%\n"
                
                if dii_holding is not None:
                    dii_trend = "📈 Increasing" if dii_change and dii_change > 0 else "📉 Decreasing" if dii_change and dii_change < 0 else ""
                    inst_section += f"DII Holding: {dii_holding:.2f}% {dii_trend}\n"
                    if dii_change is not None:
                        inst_section += f"  QoQ Change: {dii_change:+.2f}%\n"
                
                if mf_holding is not None:
                    mf_trend = "📈 Increasing" if mf_change and mf_change > 0 else "📉 Decreasing" if mf_change and mf_change < 0 else ""
                    inst_section += f"Mutual Fund Holding: {mf_holding:.2f}% {mf_trend}\n"
                    if mf_change is not None:
                        inst_section += f"  QoQ Change: {mf_change:+.2f}%\n"
                
                if promoter_holding is not None:
                    inst_section += f"Promoter Holding: {promoter_holding:.2f}%\n"
                
                # Top holders
                top_mf = institutional_data.get('top_mf_holders', [])
                if top_mf:
                    inst_section += "\nTop Mutual Fund Holders:\n"
                    for mf in top_mf[:3]:
                        inst_section += f"  • {mf.get('name', 'Unknown')}: {mf.get('holding_pct', 0):.2f}%\n"
                
                # Insider trading
                insider_trades = institutional_data.get('insider_trades', [])
                if insider_trades:
                    inst_section += "\nRecent Insider Activity:\n"
                    for trade in insider_trades[:3]:
                        trade_type = trade.get('type', 'Unknown')
                        quantity = trade.get('quantity', 0)
                        date = trade.get('date', '')
                        inst_section += f"  • {trade_type}: {quantity:,} shares ({date})\n"
                
                inst_section += "\n"
                details_text.insert(tk.END, inst_section)
            
            # Event-Driven Strategy Section
            event_data = details.get('event_data')
            if event_data:
                if is_quant_mode:
                    event_section = f"📅 EVENT-DRIVEN STRATEGY - CATALYST ANALYSIS\n"
                    event_section += "-" * 90 + "\n"
                else:
                    event_section = f"📅 EVENT-DRIVEN STRATEGY\n"
                    event_section += "-" * 80 + "\n"
                
                # Upcoming earnings
                earnings = event_data.get('upcoming_earnings', [])
                if earnings:
                    event_section += "Upcoming Earnings:\n"
                    for earning in earnings[:3]:
                        date = earning.get('date', '')
                        event_section += f"  • {date}: {earning.get('company_name', symbol)}\n"
                
                # Corporate actions
                corp_actions = event_data.get('corporate_actions', [])
                if corp_actions:
                    event_section += "\nCorporate Actions:\n"
                    for action in corp_actions[:3]:
                        action_type = action.get('type', 'Unknown')
                        ex_date = action.get('ex_date', '')
                        event_section += f"  • {action_type}: Ex-date {ex_date}\n"
                
                # Regulatory events
                regulatory = event_data.get('regulatory_events', [])
                if regulatory:
                    event_section += "\nRegulatory Events:\n"
                    for event in regulatory[:3]:
                        event_type = event.get('type', 'Unknown')
                        date = event.get('date', '')
                        event_section += f"  • {event_type}: {date}\n"
                
                event_section += "\n"
                details_text.insert(tk.END, event_section)
            
            # Enhanced Sentiment Analysis Section
            sentiment_data = details.get('sentiment_data')
            if sentiment_data:
                if is_quant_mode:
                    sent_section = f"💬 ENHANCED SENTIMENT ANALYSIS - MULTI-SOURCE\n"
                    sent_section += "-" * 90 + "\n"
                else:
                    sent_section = f"💬 ENHANCED SENTIMENT ANALYSIS\n"
                    sent_section += "-" * 80 + "\n"
                
                comprehensive_score = sentiment_data.get('comprehensive_sentiment_score', 50)
                sent_section += f"Overall Sentiment Score: {comprehensive_score:.1f}/100\n\n"
                
                # News sentiment
                news_sent = sentiment_data.get('news_sentiment', {})
                if news_sent:
                    news_score = news_sent.get('sentiment_score', 50)
                    news_count = news_sent.get('news_analyzed', 0)
                    positive = news_sent.get('positive_count', 0)
                    negative = news_sent.get('negative_count', 0)
                    sent_section += f"News Sentiment: {news_score:.1f}/100 ({news_count} articles)\n"
                    sent_section += f"  Positive: {positive} | Negative: {negative}\n\n"
                
                # Social sentiment (Reddit)
                social_sent = sentiment_data.get('social_sentiment', {})
                if social_sent and social_sent.get('data_available'):
                    reddit_score = social_sent.get('reddit_sentiment', 50)
                    posts_count = social_sent.get('reddit_posts_analyzed', 0)
                    reddit_pos = social_sent.get('reddit_positive_count', 0)
                    reddit_neg = social_sent.get('reddit_negative_count', 0)
                    sent_section += f"Reddit Sentiment: {reddit_score:.1f}/100 ({posts_count} posts)\n"
                    sent_section += f"  Positive: {reddit_pos} | Negative: {reddit_neg}\n"
                    
                    # Recent Reddit posts
                    recent_posts = social_sent.get('reddit_recent_posts', [])
                    if recent_posts:
                        sent_section += "\nRecent Reddit Discussions:\n"
                        for post in recent_posts[:3]:
                            title = post.get('title', '')[:60]
                            sentiment = post.get('sentiment', 'Neutral')
                            score = post.get('score', 0)
                            sent_section += f"  • [{sentiment}] {title}... (↑{score})\n"
                    sent_section += "\n"
                
                # Analyst sentiment
                analyst_sent = sentiment_data.get('analyst_sentiment', {})
                if analyst_sent and analyst_sent.get('data_available'):
                    buy = analyst_sent.get('buy_count', 0)
                    hold = analyst_sent.get('hold_count', 0)
                    sell = analyst_sent.get('sell_count', 0)
                    target = analyst_sent.get('average_target', 0)
                    sent_section += f"Analyst Sentiment: Buy {buy} | Hold {hold} | Sell {sell}\n"
                    if target > 0:
                        current = idea.get('current_price', 0)
                        upside = ((target - current) / current * 100) if current > 0 else 0
                        sent_section += f"  Average Target: ₹{target:.2f} ({upside:+.1f}% upside)\n"
                
                sent_section += "\n"
                details_text.insert(tk.END, sent_section)
            
            # Indian Market Features Section
            indian_features = details.get('indian_features')
            if indian_features:
                if is_quant_mode:
                    indian_section = f"🇮🇳 INDIAN MARKET FEATURES - LOCAL CONTEXT\n"
                    indian_section += "-" * 90 + "\n"
                else:
                    indian_section = f"🇮🇳 INDIAN MARKET FEATURES\n"
                    indian_section += "-" * 80 + "\n"
                
                is_fno = indian_features.get('is_fno_stock', False)
                circuit_limit = indian_features.get('circuit_limit')
                delivery_pct = indian_features.get('delivery_percentage')
                settlement = indian_features.get('settlement_cycle', 'T+1')
                
                indian_section += f"F&O Stock: {'✅ Yes' if is_fno else '❌ No'}\n"
                
                if circuit_limit is not None:
                    indian_section += f"Circuit Limit: {circuit_limit:.2f}%\n"
                
                if delivery_pct is not None:
                    delivery_status = "High Delivery" if delivery_pct > 50 else "Moderate" if delivery_pct > 30 else "Low Delivery"
                    indian_section += f"Delivery Percentage: {delivery_pct:.2f}% → {delivery_status}\n"
                
                indian_section += f"Settlement Cycle: {settlement}\n"
                
                # Tax optimization
                tax_tips = indian_features.get('tax_optimization_tips', [])
                if tax_tips:
                    indian_section += "\nTax Optimization Tips:\n"
                    for tip in tax_tips[:3]:
                        indian_section += f"  • {tip}\n"
                
                indian_section += "\n"
                details_text.insert(tk.END, indian_section)
            
            # Enhanced Position Sizing Section
            position_sizing = details.get('position_sizing')
            if position_sizing:
                if is_quant_mode:
                    sizing_section = f"💰 ENHANCED POSITION SIZING - MULTI-METHOD ANALYSIS\n"
                    sizing_section += "-" * 90 + "\n"
                else:
                    sizing_section = f"💰 ENHANCED POSITION SIZING\n"
                    sizing_section += "-" * 80 + "\n"
                
                kelly = position_sizing.get('kelly_fraction')
                risk_parity = position_sizing.get('risk_parity_size')
                factor_based = position_sizing.get('factor_based_size')
                vol_based = position_sizing.get('volatility_based_size')
                recommended = position_sizing.get('recommended_size_pct')
                
                if kelly is not None:
                    sizing_section += f"Kelly Criterion: {kelly:.4f} ({kelly*100:.2f}% of portfolio)\n"
                
                if risk_parity is not None:
                    sizing_section += f"Risk Parity: {risk_parity*100:.2f}% of portfolio\n"
                
                if factor_based is not None:
                    sizing_section += f"Factor-Based: {factor_based*100:.2f}% of portfolio\n"
                
                if vol_based is not None:
                    sizing_section += f"Volatility-Based: {vol_based*100:.2f}% of portfolio\n"
                
                if recommended is not None:
                    sizing_section += f"\nRecommended Size: {recommended:.2f}% of portfolio\n"
                
                # Sizing factors
                factors = position_sizing.get('sizing_factors', {})
                if factors:
                    sizing_section += "\nSizing Factors:\n"
                    conviction = factors.get('conviction_score', 0)
                    liquidity = factors.get('liquidity_score', 0)
                    volatility_adj = factors.get('volatility_adjustment', 1.0)
                    sizing_section += f"  Conviction: {conviction:.1f}/100\n"
                    sizing_section += f"  Liquidity: {liquidity:.1f}/100\n"
                    sizing_section += f"  Volatility Adjustment: {volatility_adj:.2f}x\n"
                
                sizing_section += "\n"
                details_text.insert(tk.END, sizing_section)
            
            # Human-Friendly Explanation
            detailed_exp = details.get('detailed_explanation') or idea.get('detailed_explanation')
            if detailed_exp:
                exp_section = f"💡 COMPLETE TRADE EXPLANATION\n"
                exp_section += "-" * 80 + "\n"
                exp_section += detailed_exp + "\n\n"
                details_text.insert(tk.END, exp_section)
            elif idea.get('simple_explanation'):
                exp_section = f"💡 TRADE EXPLANATION\n"
                exp_section += "-" * 80 + "\n"
                exp_section += idea['simple_explanation'] + "\n\n"
                details_text.insert(tk.END, exp_section)
            
        except tk.TclError as e:
            # Widget was destroyed
            logger.warning(f"Widget destroyed: {e}")
            return
        except Exception as e:
            logger.error(f"Error in _display_detailed_signals_in_popup: {e}", exc_info=True)
            try:
                if details_text.winfo_exists():
                    details_text.insert(tk.END, f"\n\n⚠️ Error displaying details: {str(e)}\n")
            except tk.TclError:
                pass
    
    def _display_detailed_signals_structured(self, container, details):
        """Display detailed signals in a structured, user-friendly card layout"""
        try:
            # Remove loading indicator
            for widget in container.winfo_children():
                try:
                    widget_text = widget.cget('text')
                    if isinstance(widget, tk.Label) and ("Loading" in widget_text or "⏳" in widget_text):
                        widget.destroy()
                except (tk.TclError, AttributeError):
                    pass
            
            idea = details['idea']
            indicators = details.get('indicators', {})
            options_metrics = details.get('options_metrics', {})
            
            # TECHNICAL INDICATORS CARD
            if indicators:
                tech_card = Card(container, "📈 TECHNICAL INDICATORS", padding=15)
                tech_card.pack(fill=tk.X, pady=(0, 15))
                
                tech_grid = tk.Frame(tech_card, bg=tech_card['bg'])
                tech_grid.pack(fill=tk.X)
                
                # RSI
                if indicators.get('rsi') is not None:
                    rsi = indicators['rsi']
                    rsi_frame = tk.Frame(tech_grid, bg=tech_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
                    rsi_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
                    tk.Label(rsi_frame, text="RSI", bg=rsi_frame['bg'],
                            fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                    tk.Label(rsi_frame, text=f"{rsi:.1f}", bg=rsi_frame['bg'],
                            fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
                
                # MACD
                if indicators.get('macd') is not None:
                    macd_frame = tk.Frame(tech_grid, bg=tech_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
                    macd_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
                    tk.Label(macd_frame, text="MACD", bg=macd_frame['bg'],
                            fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                    macd_val = indicators['macd']
                    tk.Label(macd_frame, text=f"{macd_val:.2f}", bg=macd_frame['bg'],
                            fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
            
            # OPTIONS METRICS CARD
            if options_metrics:
                opt_card = Card(container, "📊 OPTIONS METRICS", padding=15)
                opt_card.pack(fill=tk.X, pady=(0, 15))
                
                opt_grid = tk.Frame(opt_card, bg=opt_card['bg'])
                opt_grid.pack(fill=tk.X)
                
                if options_metrics.get('pcr') is not None:
                    pcr_frame = tk.Frame(opt_grid, bg=opt_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
                    pcr_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
                    tk.Label(pcr_frame, text="PCR", bg=pcr_frame['bg'],
                            fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                    tk.Label(pcr_frame, text=f"{options_metrics['pcr']:.2f}", bg=pcr_frame['bg'],
                            fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
                
                if options_metrics.get('avg_iv') is not None:
                    iv_frame = tk.Frame(opt_grid, bg=opt_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
                    iv_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
                    tk.Label(iv_frame, text="Avg IV", bg=iv_frame['bg'],
                            fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                    tk.Label(iv_frame, text=f"{options_metrics['avg_iv']*100:.1f}%", bg=iv_frame['bg'],
                            fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
            
            # EXPLANATION CARD
            detailed_exp = details.get('detailed_explanation') or idea.get('detailed_explanation')
            if detailed_exp:
                exp_card = Card(container, "💡 TRADE EXPLANATION", padding=15)
                exp_card.pack(fill=tk.X, pady=(0, 15))
                
                exp_text = scrolledtext.ScrolledText(exp_card, height=8,
                                                    bg=exp_card['bg'],
                                                    fg=ModernTheme.COLORS['text_primary'],
                                                    font=ModernTheme.FONTS['body'],
                                                    wrap=tk.WORD, relief=tk.FLAT)
                exp_text.insert('1.0', detailed_exp)
                exp_text.config(state=tk.DISABLED)
                exp_text.pack(fill=tk.BOTH, expand=True)
            
        except Exception as e:
            logger.error(f"Error in _display_detailed_signals_structured: {e}", exc_info=True)
            try:
                if container.winfo_exists():
                    error_label = tk.Label(container,
                                          text=f"⚠️ Error displaying detailed analysis: {str(e)}",
                                          bg=ModernTheme.COLORS['bg_main'],
                                          fg=ModernTheme.COLORS.get('error', '#ff4444'),
                                          font=ModernTheme.FONTS['body'])
                    error_label.pack(pady=10)
            except tk.TclError:
                pass  # Widget was destroyed
    
    def _filter_ideas(self, search_text):
        """Filter ideas by search text"""
        if not search_text or search_text == "Search symbols...":
            self._display_ideas_list(self.current_trade_ideas)
            return
        
        filtered = [idea for idea in self.current_trade_ideas
                   if search_text.lower() in idea.get('symbol', '').lower()]
        self._display_ideas_list(filtered)
    
    def _on_trade_ideas_search_type(self, combo):
        """Filter trade ideas search combobox - shows up to 50 matches (debounced) - respects exchange preference"""
        # Cancel previous debounce timer
        if hasattr(self, '_trade_ideas_search_timer') and self._trade_ideas_search_timer:
            self.root.after_cancel(self._trade_ideas_search_timer)
        
        # Schedule search after debounce delay
        def do_search():
            value = self.trade_ideas_search_var.get().strip()
            if not value:
                # Don't show all stocks when empty (for performance)
                combo['values'] = []
            else:
                # Use stock_lookup.search() which respects exchange preference
                try:
                    results = self.stock_lookup.search(value, limit=50)
                    stock_names = []
                    for result in results:
                        name = result['name']
                        symbol = result.get('symbol', '')
                        exchange = result.get('exchange', '')
                        if exchange:
                            display_name = f"{name} ({format_symbol_display(symbol)}) [{exchange}]"
                        else:
                            display_name = f"{name} ({format_symbol_display(symbol)})"
                        stock_names.append(display_name)
                    combo['values'] = stock_names if stock_names else ["No matches found"]
                except Exception as e:
                    logger.error(f"Error in trade ideas search: {e}")
                    # Fallback
                    all_stocks = self._get_cached_stock_list(1000)
                    filtered = [stock['name'] for stock in all_stocks 
                               if value.lower() in stock['name'].lower()][:50]
                    combo['values'] = filtered if filtered else ["No matches found"]
        
        self._trade_ideas_search_timer = self.root.after(self._search_debounce_delay, do_search)
    
    def _on_trade_ideas_stock_selected(self):
        """When user selects stock from trade ideas search dropdown"""
        company_name = self.trade_ideas_search_var.get().strip()
        if company_name and company_name != "No matches found":
            # Auto-fill is already done by combobox
            pass
    
    def _add_stock_from_trade_ideas_search(self):
        """Add stock from trade ideas search and optionally scan it"""
        company_name = self.trade_ideas_search_var.get().strip()
        if not company_name or company_name == "No matches found":
            messagebox.showwarning("Warning", "Please select a stock from the dropdown")
            return
        
        # Extract symbol from display format if it includes exchange info
        symbol = None
        if '(' in company_name and ')' in company_name:
            # Extract symbol from parentheses
            import re
            match = re.search(r'\(([^)]+)\)', company_name)
            if match:
                symbol = match.group(1)
        
        # If we couldn't extract symbol, try lookup by name
        if not symbol:
            # Remove exchange info if present
            name_part = company_name.split('[')[0].strip() if '[' in company_name else company_name
            symbol = self.stock_lookup.get_symbol(name_part)
        
        if not symbol:
            messagebox.showerror("Error", 
                f"Could not find symbol for: {company_name}\n\n"
                f"Please try a different search term or check if the stock exists.")
            return
        
        # Check if already in watchlist
        symbol_only = format_symbol_display(symbol)
        already_in_watchlist = any(s == symbol or s == symbol_only 
                                   for _, s in self.selected_stocks)
        
        if not already_in_watchlist:
            # Add to watchlist
            self.selected_stocks.append((company_name, symbol))
            
            # Update config
            if symbol not in self.config['screener']['watchlist']:
                self.config['screener']['watchlist'].append(symbol)
                self._save_config()
            
            messagebox.showinfo("Added", 
                f"Added {company_name} ({symbol}) to watchlist!\n\n"
                f"Click 'Scan Market' to generate trade ideas.")
        else:
            messagebox.showinfo("Already Added", 
                f"{company_name} is already in your watchlist.\n\n"
                f"Click 'Scan Market' to generate trade ideas.")
        
        # Clear search
        self.trade_ideas_search_var.set("")

    def _analyze_stock_from_trade_ideas_search(self):
        """Analyze a single stock immediately from the Trade Ideas search box."""
        if getattr(self, '_analysis_in_progress', False) or self.scan_in_progress:
            messagebox.showinfo("Busy", "Please wait for the current task to finish.")
            return

        company_name = self.trade_ideas_search_var.get().strip()
        if not company_name or company_name == "No matches found":
            messagebox.showwarning("Warning", "Please select a stock from the dropdown")
            return

        # Extract symbol from display format if it includes exchange info
        symbol = None
        if '(' in company_name and ')' in company_name:
            import re
            match = re.search(r'\(([^)]+)\)', company_name)
            if match:
                symbol = match.group(1)

        # If we couldn't extract symbol, try lookup by name
        if not symbol:
            name_part = company_name.split('[')[0].strip() if '[' in company_name else company_name
            symbol = self.stock_lookup.get_symbol(name_part)

        if not symbol:
            messagebox.showerror(
                "Error",
                f"Could not find symbol for: {company_name}\n\n"
                f"Please try a different search term or check if the stock exists."
            )
            return

        # Normalize / validate (lets users paste tickers too)
        try:
            is_valid, normalized, error_msg = SymbolValidator.validate_symbol(symbol)
            if not is_valid:
                messagebox.showerror("Invalid symbol", f"{symbol}\n\nReason: {error_msg}")
                return
            symbol = normalized
        except Exception:
            pass

        self._analysis_in_progress = True
        self._update_status(f"Analyzing {format_symbol_display(symbol)}...", ModernTheme.COLORS['warning'])

        def worker():
            try:
                idea = self._compute_trade_idea_for_symbol(symbol)
                def done():
                    self._analysis_in_progress = False
                    self._update_status("Ready", ModernTheme.COLORS['success'])
                    if not idea:
                        messagebox.showwarning("No Result", f"Could not generate an analysis for {symbol}.")
                        return

                    # Upsert into current list
                    if not hasattr(self, 'current_trade_ideas') or self.current_trade_ideas is None:
                        self.current_trade_ideas = []
                    self.current_trade_ideas = [i for i in self.current_trade_ideas if i.get('symbol') != symbol]
                    self.current_trade_ideas.insert(0, idea)

                    # Refresh view if we're on Trade Ideas screen
                    try:
                        if hasattr(self, 'ideas_container') and self.ideas_container:
                            self._display_ideas_list(self.current_trade_ideas)
                    except Exception:
                        pass

                    self._show_idea_details(idea)
                    self.trade_ideas_search_var.set("")
                self._safe_ui_update(done)
            except Exception as e:
                err_msg = str(e)
                def err():
                    self._analysis_in_progress = False
                    self._update_status("Error", ModernTheme.COLORS['error'])
                    messagebox.showerror("Analysis Error", err_msg)
                self._safe_ui_update(err)

        t = threading.Thread(target=worker, daemon=True)
        t.start()
        self._active_threads.add(t)
        self._active_threads = {th for th in self._active_threads if th.is_alive()}
    
    def _clear_trade_ideas(self):
        """Clear all trade ideas from the view"""
        if not self.current_trade_ideas:
            messagebox.showinfo("Info", "No trade ideas to clear.")
            return
        
        if messagebox.askyesno(
            "Confirm Clear",
            f"Are you sure you want to clear all {len(self.current_trade_ideas)} trade ideas?\n\n"
            "This will remove them from the view but won't delete them from the database.",
            icon='question'
        ):
            self.current_trade_ideas = []
            self._display_ideas_list([])
            self._show_empty_state("No trade ideas. Click 'Scan Market' to generate new ideas.")
            messagebox.showinfo("Cleared", "All trade ideas cleared from view.")
    
    def _apply_enhanced_filters(self):
        """Apply enhanced filters (score, fundamental, RS)"""
        if not self.current_trade_ideas:
            return
        
        filtered = self.current_trade_ideas.copy()
        
        # Filter by min composite score
        if hasattr(self, 'min_score_var'):
            min_score = self.min_score_var.get().strip()
            if min_score:
                try:
                    min_score_val = float(min_score)
                    filtered = [idea for idea in filtered 
                               if idea.get('composite_score', 0) >= min_score_val]
                except ValueError:
                    pass
        
        # Filter by min fundamental score
        if hasattr(self, 'min_fund_var'):
            min_fund = self.min_fund_var.get().strip()
            if min_fund:
                try:
                    min_fund_val = float(min_fund)
                    filtered = [idea for idea in filtered 
                               if idea.get('fundamental_score', 0) >= min_fund_val]
                except ValueError:
                    pass
        
        # Filter by min RS rating
        if hasattr(self, 'min_rs_var'):
            min_rs = self.min_rs_var.get().strip()
            if min_rs:
                try:
                    min_rs_val = float(min_rs)
                    filtered = [idea for idea in filtered 
                               if idea.get('rs_rating', 0) >= min_rs_val]
                except ValueError:
                    pass
        
        # Apply action filter if set
        if hasattr(self, '_current_action_filter') and self._current_action_filter:
            filtered = [idea for idea in filtered 
                       if (idea.get('action') or idea.get('final_signal', 'NEUTRAL')) == self._current_action_filter]
        
        self._display_ideas_list(filtered)
    
    def _clear_enhanced_filters(self):
        """Clear all enhanced filters"""
        if hasattr(self, 'min_score_var'):
            self.min_score_var.set("")
        if hasattr(self, 'min_fund_var'):
            self.min_fund_var.set("")
        if hasattr(self, 'min_rs_var'):
            self.min_rs_var.set("")
        if hasattr(self, '_current_action_filter'):
            self._current_action_filter = None
        if self.current_trade_ideas:
            self._display_ideas_list(self.current_trade_ideas)
    
    def _filter_by_action(self, action):
        """Filter ideas by action"""
        if not self.current_trade_ideas:
            return
        
        # Store current action filter
        self._current_action_filter = action
        
        # Apply action filter along with enhanced filters
        self._apply_enhanced_filters()
    
    def _load_option_chain(self, symbol):
        """Load option chain for symbol"""
        if not symbol:
            messagebox.showwarning("Input Required", "Please enter a symbol")
            return
        
        # Check if this is a BSE symbol - BSE doesn't have options
        normalized_symbol = SymbolValidator.normalize_symbol(symbol)
        if normalized_symbol and normalized_symbol.endswith('.BO'):
            messagebox.showinfo("Info", 
                f"Option chain is not available for BSE stocks.\n\n"
                f"Symbol: {symbol}\n"
                f"Options trading is only available on NSE.\n\n"
                f"Please use an NSE stock symbol (e.g., RELIANCE.NS) to view option chain.")
            return
        
        self._update_status("Loading...", ModernTheme.COLORS['warning'])
        # Show loading state in results area
        if hasattr(self, "options_results") and self._safe_widget_check(self.options_results):
            for widget in self.options_results.winfo_children():
                widget.destroy()
            loading_label = tk.Label(
                self.options_results,
                text="Loading option chain...",
                bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_secondary'],
                font=ModernTheme.FONTS['body']
            )
            loading_label.pack(pady=30)
        
        def load_worker():
            try:
                logger.info(f"Loading option chain for {symbol}")
                option_data = self.data_loader.get_option_chain(symbol)
                if option_data:
                    try:
                        current_price = self.data_loader.get_current_price(symbol)
                    except Exception as e:
                        logger.warning(f"Error fetching current price for {symbol}: {e}")
                        current_price = None
                    logger.info(f"Option chain data received for {symbol}: keys={list(option_data.keys())}")
                    # Log data structure for debugging
                    if 'records' in option_data:
                        records = option_data.get('records', {})
                        data = records.get('data', []) if isinstance(records, dict) else []
                        logger.info(f"Option chain has {len(data)} strikes in records.data")
                    if 'call' in option_data and 'put' in option_data:
                        logger.info(f"Option chain has {len(option_data.get('call', {}))} call strikes and {len(option_data.get('put', {}))} put strikes")
                    self._safe_ui_update(self._display_option_chain, symbol, option_data, current_price)
                else:
                    logger.warning(f"No option chain data returned for {symbol}")
                    # Check if it's a BSE symbol for better error message
                    if normalized_symbol and normalized_symbol.endswith('.BO'):
                        error_msg = (f"Option chain not available for BSE stocks.\n\n"
                                   f"Options trading is only available on NSE stocks and indices.")
                    else:
                        error_msg = ("Could not load option chain. Please check if the symbol is valid and has options trading.\n\n"
                                   "Possible reasons:\n"
                                   "• Symbol doesn't have options trading\n"
                                   "• Market is closed\n"
                                   "• Data source timeout or unavailable")
                    self._safe_ui_update(lambda: messagebox.showerror("Error", error_msg))
                    self._safe_ui_update(self._update_status, "Ready", ModernTheme.COLORS['success'])
                    # Also render error in results area for visibility
                    def show_error():
                        if hasattr(self, "options_results") and self._safe_widget_check(self.options_results):
                            for widget in self.options_results.winfo_children():
                                widget.destroy()
                            error_label = tk.Label(
                                self.options_results,
                                text=f"⚠️ {error_msg}",
                                bg=ModernTheme.COLORS['bg_main'],
                                fg=ModernTheme.COLORS['warning'],
                                font=ModernTheme.FONTS['body'],
                                justify=tk.LEFT
                            )
                            error_label.pack(pady=30, padx=20)
                    self._safe_ui_update(show_error)
            except Exception as e:
                logger.error(f"Error loading option chain for {symbol}: {e}", exc_info=True)
                err_msg = str(e)
                self._safe_ui_update(lambda: messagebox.showerror("Error", f"Error loading option chain: {err_msg}"))
                self._safe_ui_update(self._update_status, "Ready", ModernTheme.COLORS['success'])
                # Render error in results area
                def show_error():
                    if hasattr(self, "options_results") and self._safe_widget_check(self.options_results):
                        for widget in self.options_results.winfo_children():
                            widget.destroy()
                        error_label = tk.Label(
                            self.options_results,
                            text=f"⚠️ Error loading option chain: {err_msg}",
                            bg=ModernTheme.COLORS['bg_main'],
                            fg=ModernTheme.COLORS['error'],
                            font=ModernTheme.FONTS['body'],
                            justify=tk.LEFT
                        )
                        error_label.pack(pady=30, padx=20)
                self._safe_ui_update(show_error)
        
        thread = threading.Thread(target=load_worker, daemon=True)
        thread.start()
        self._active_threads.add(thread)
        self._active_threads = {t for t in self._active_threads if t.is_alive()}
    
    def _display_option_chain(self, symbol, option_data, current_price=None):
        """Display option chain data with table and strategies"""
        try:
            logger.info(f"Rendering option chain UI for {symbol}")
            if not hasattr(self, "options_results") or not self._safe_widget_check(self.options_results):
                logger.warning("Options results container not available; skipping render")
                return
            for widget in self.options_results.winfo_children():
                widget.destroy()
            
            self._update_status("Ready", ModernTheme.COLORS['success'])
            
            # Validate option data structure
            if not option_data or not isinstance(option_data, dict):
                error_label = tk.Label(self.options_results,
                                      text="⚠️ Invalid option chain data received.",
                                      bg=ModernTheme.COLORS['bg_main'],
                                      fg=ModernTheme.COLORS['error'],
                                      font=ModernTheme.FONTS['heading'])
                error_label.pack(pady=50)
                return
            
            # Option Chain Summary
            summary_card = Card(self.options_results, "Option Chain Summary", padding=15)
            summary_card.pack(fill=tk.X, pady=10)
            
            records = option_data.get('records', {})
            data = records.get('data', []) if isinstance(records, dict) else []
            
            # If no records.data, try to create it from call/put maps (fallback)
            if not data and 'call' in option_data and 'put' in option_data:
                call_map = option_data.get('call', {})
                put_map = option_data.get('put', {})
                all_strikes = set()
                for strike_key in list(call_map.keys()) + list(put_map.keys()):
                    try:
                        all_strikes.add(float(strike_key))
                    except (ValueError, TypeError):
                        pass
                data = []
                for strike in sorted(all_strikes):
                    strike_key = str(float(strike)).rstrip('0').rstrip('.')
                    row = {'strikePrice': strike}
                    row['CE'] = call_map.get(strike_key, {})
                    row['PE'] = put_map.get(strike_key, {})
                    data.append(row)
            
            if not data:
                error_label = tk.Label(self.options_results,
                                      text="⚠️ No option chain data available.\n\n"
                                           "This could be due to:\n"
                                           "• Symbol doesn't have options trading\n"
                                           "• Market is closed\n"
                                           "• Data source unavailable\n\n"
                                           "Please try a different symbol or check back later.",
                                      bg=ModernTheme.COLORS['bg_main'],
                                      fg=ModernTheme.COLORS['warning'],
                                      font=ModernTheme.FONTS['body'],
                                      justify=tk.LEFT)
                error_label.pack(pady=50)
                return
            
            logger.info(f"Rendering {len(data)} strikes for {symbol}")
            
            if current_price is None:
                try:
                    current_price = float(records.get('underlyingValue')) if isinstance(records, dict) else None
                except Exception:
                    current_price = None
            if current_price is None:
                current_price = 0.0
        except Exception as e:
            logger.error(f"Error preparing option chain UI for {symbol}: {e}", exc_info=True)
            try:
                for widget in self.options_results.winfo_children():
                    widget.destroy()
                error_label = tk.Label(
                    self.options_results,
                    text=f"⚠️ Error preparing option chain UI: {e}",
                    bg=ModernTheme.COLORS['bg_main'],
                    fg=ModernTheme.COLORS['error'],
                    font=ModernTheme.FONTS['body'],
                    justify=tk.LEFT
                )
                error_label.pack(pady=30, padx=20)
            except Exception:
                pass
            return
        
        # Calculate summary metrics
        total_call_oi = sum(item.get('CE', {}).get('openInterest', 0) for item in data)
        total_put_oi = sum(item.get('PE', {}).get('openInterest', 0) for item in data)
        pcr = total_put_oi / total_call_oi if total_call_oi > 0 else 0
        
        summary_text = f"Symbol: {symbol} | Current Price: ₹{current_price:.2f} | PCR: {pcr:.2f}"
        summary_label = tk.Label(summary_card, text=summary_text,
                                bg=summary_card['bg'],
                                fg=ModernTheme.COLORS['text_primary'],
                                font=ModernTheme.FONTS['body'])
        summary_label.pack(padx=15, pady=10)
        
        # Option Chain Table
        table_card = Card(self.options_results, "Option Chain Data", padding=15)
        table_card.pack(fill=tk.BOTH, expand=True, pady=10)
        
        # Create treeview for option chain
        table_frame = tk.Frame(table_card, bg=table_card['bg'])
        table_frame.pack(fill=tk.BOTH, expand=True, padx=15, pady=15)
        
        columns = ("Strike", "CallOI", "CallIV", "CallLTP", "PutLTP", "PutIV", "PutOI")
        options_tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=15)
        
        for col in columns:
            options_tree.heading(col, text=col)
            options_tree.column(col, width=100, anchor=tk.CENTER)
        
        # Add scrollbars
        v_scroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=options_tree.yview)
        h_scroll = ttk.Scrollbar(table_frame, orient=tk.HORIZONTAL, command=options_tree.xview)
        options_tree.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)
        
        options_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        v_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        h_scroll.pack(side=tk.BOTTOM, fill=tk.X)
        
        # Populate table
        for item in data[:50]:  # Show first 50 strikes
            strike = item.get('strikePrice', 0)
            ce = item.get('CE', {})
            pe = item.get('PE', {})
            
            options_tree.insert("", tk.END, values=(
                strike,
                ce.get('openInterest', 0),
                f"{ce.get('impliedVolatility', 0)*100:.1f}%" if ce.get('impliedVolatility') else "N/A",
                ce.get('lastPrice', 0),
                pe.get('lastPrice', 0),
                f"{pe.get('impliedVolatility', 0)*100:.1f}%" if pe.get('impliedVolatility') else "N/A",
                pe.get('openInterest', 0)
            ))
        
            # Strategies section (async to avoid blocking UI)
            strategies_container = tk.Frame(self.options_results, bg=ModernTheme.COLORS['bg_main'])
            # Ensure only one toggle button exists
            try:
                if hasattr(self, "_strategies_toggle_btn") and self._safe_widget_check(self._strategies_toggle_btn):
                    self._strategies_toggle_btn.destroy()
            except Exception:
                pass
            toggle_btn = ModernButton(
                self.options_results,
                "Show Strategies",
                command=lambda: self._toggle_option_strategies(strategies_container, toggle_btn),
                width=160,
                height=35,
                bg_color=ModernTheme.COLORS['bg_input']
            )
            toggle_btn.pack(pady=(5, 0))
            self._strategies_toggle_btn = toggle_btn
            # Start hidden to reduce clutter
            self._options_strategies_visible = False
            loading_label = tk.Label(
                strategies_container,
                text="Loading strategies...",
                bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_muted'],
                font=ModernTheme.FONTS['body']
            )
            loading_label.pack(pady=10)
            self._load_option_strategies_async(symbol, option_data, current_price, strategies_container)

    def _toggle_option_strategies(self, container, button):
        """Show/hide strategies section to reduce clutter."""
        if not self._safe_widget_check(container):
            return
        if self._options_strategies_visible:
            try:
                container.pack_forget()
            except Exception:
                pass
            self._options_strategies_visible = False
            if hasattr(button, "set_text"):
                button.set_text("Show Strategies")
            else:
                button.itemconfig('text', text="Show Strategies")
        else:
            try:
                container.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)
            except Exception:
                pass
            self._options_strategies_visible = True
            if hasattr(button, "set_text"):
                button.set_text("Hide Strategies")
            else:
                button.itemconfig('text', text="Hide Strategies")

    def _load_option_strategies_async(self, symbol, option_data, current_price, container):
        """Compute strategies in background to avoid UI freeze."""
        def worker():
            try:
                if isinstance(symbol, str) and symbol.startswith("^"):
                    df = pd.DataFrame()
                    tech_sigs = {}
                else:
                    df = self.data_loader.get_ohlcv(symbol, period="1y")
                    tech_sigs = self.tech_signals.analyze(df) if not df.empty and len(df) >= 50 else {}
            except Exception as e:
                logger.warning(f"Error loading data for strategies: {e}")
                df = pd.DataFrame()
                tech_sigs = {}
            try:
                strategies = self.strategy_gen.analyze_and_generate(
                    option_data, current_price, symbol, df, tech_sigs
                )
            except Exception as e:
                logger.error(f"Error generating strategies: {e}", exc_info=True)
                strategies = []
            self._safe_ui_update(self._render_option_strategies, symbol, strategies, container)
        t = threading.Thread(target=worker, daemon=True)
        t.start()
        self._active_threads.add(t)
        self._active_threads = {th for th in self._active_threads if th.is_alive()}

    def _render_option_strategies(self, symbol, strategies, container):
        """Render strategies section."""
        for widget in container.winfo_children():
            widget.destroy()
        if not strategies:
            no_strategies_label = tk.Label(
                container,
                text="⚠️ No strategies generated. This could be due to:\n"
                     "• Insufficient option chain data\n"
                     "• Missing option prices\n"
                     "• No valid strikes available\n\n"
                     "Please try a different symbol or check if options are available for this stock.",
                bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_muted'],
                font=ModernTheme.FONTS['body'],
                justify=tk.LEFT
            )
            no_strategies_label.pack(pady=10, padx=10)
            logger.warning(f"No strategies generated for {symbol}")
            return
        # Header with best strategy indicator
        strategies_header = tk.Frame(container, bg=ModernTheme.COLORS['bg_main'])
        strategies_header.pack(fill=tk.X, pady=(10, 10))
        strategies_label = tk.Label(
            strategies_header,
            text="📊 Generated Strategies",
            bg=ModernTheme.COLORS['bg_main'],
            fg=ModernTheme.COLORS['text_primary'],
            font=ModernTheme.FONTS['heading']
        )
        strategies_label.pack(side=tk.LEFT)
        best_strategy = next((s for s in strategies if s.get('is_best', False)), None)
        if best_strategy:
            best_label = tk.Label(
                strategies_header,
                text=f"⭐ BEST: {best_strategy.get('strategy', '')} ({best_strategy.get('recommendation', '')})",
                bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['success'],
                font=ModernTheme.FONTS['subheading']
            )
            best_label.pack(side=tk.RIGHT, padx=10)
        info_label = tk.Label(
            container,
            text="💡 Click on any strategy to see detailed explanation, entry/exit rules, and risk management tips",
            bg=ModernTheme.COLORS['bg_main'],
            fg=ModernTheme.COLORS['text_muted'],
            font=ModernTheme.FONTS['small'],
            anchor='w'
        )
        info_label.pack(fill=tk.X, pady=(0, 10))
        strat_table_frame = tk.Frame(container, bg=ModernTheme.COLORS['bg_main'])
        strat_table_frame.pack(fill=tk.BOTH, expand=True, pady=10)
        strat_columns = ("⭐", "Strategy", "Type", "Direction", "Recommendation", "Confidence", "Cost", "Max Profit", "Max Loss", "R:R")
        strategies_tree = ttk.Treeview(strat_table_frame, columns=strat_columns, show="headings", height=10)
        strategies_tree.heading("⭐", text="⭐")
        strategies_tree.column("⭐", width=30, anchor=tk.CENTER)
        strategies_tree.heading("Strategy", text="Strategy")
        strategies_tree.column("Strategy", width=150, anchor=tk.W)
        strategies_tree.heading("Type", text="Type")
        strategies_tree.column("Type", width=100, anchor=tk.CENTER)
        strategies_tree.heading("Direction", text="Direction")
        strategies_tree.column("Direction", width=80, anchor=tk.CENTER)
        strategies_tree.heading("Recommendation", text="Recommendation")
        strategies_tree.column("Recommendation", width=120, anchor=tk.CENTER)
        strategies_tree.heading("Confidence", text="Confidence")
        strategies_tree.column("Confidence", width=90, anchor=tk.CENTER)
        strategies_tree.heading("Cost", text="Cost")
        strategies_tree.column("Cost", width=80, anchor=tk.CENTER)
        strategies_tree.heading("Max Profit", text="Max Profit")
        strategies_tree.column("Max Profit", width=100, anchor=tk.CENTER)
        strategies_tree.heading("Max Loss", text="Max Loss")
        strategies_tree.column("Max Loss", width=100, anchor=tk.CENTER)
        strategies_tree.heading("R:R", text="R:R")
        strategies_tree.column("R:R", width=70, anchor=tk.CENTER)
        strat_v_scroll = ttk.Scrollbar(strat_table_frame, orient=tk.VERTICAL, command=strategies_tree.yview)
        strategies_tree.configure(yscrollcommand=strat_v_scroll.set)
        strategies_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        strat_v_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        # Store strategies with their tree items for easy lookup
        strategy_items = {}
        # Populate strategies
        for idx, strategy in enumerate(strategies[:10]):
            # Safely convert values to float, handling strings
            def safe_float(value, default=0.0):
                try:
                    if isinstance(value, str):
                        return float(value)
                    return float(value) if value is not None else default
                except (ValueError, TypeError):
                    return default
            confidence = safe_float(strategy.get('confidence_score', 0)) * 100
            total_cost = safe_float(strategy.get('total_cost', 0))
            max_profit = safe_float(strategy.get('max_profit', 0))
            max_loss = safe_float(strategy.get('max_loss', 0))
            risk_reward = safe_float(strategy.get('risk_reward', 0))
            recommendation = strategy.get('recommendation', 'N/A')
            is_best = strategy.get('is_best', False)
            # Best strategy indicator
            best_indicator = "⭐ BEST" if is_best else ""
            item_id = strategies_tree.insert("", tk.END, values=(
                best_indicator,
                strategy.get('strategy', ''),
                strategy.get('type', ''),
                strategy.get('direction', ''),
                recommendation,
                f"{confidence:.0f}%",
                f"₹{total_cost:.2f}",
                f"₹{max_profit:.2f}",
                f"₹{max_loss:.2f}",
                f"{risk_reward:.2f}:1" if risk_reward > 0 else "N/A"
            ))
            # Color code recommendation
            rec_color = strategy.get('recommendation_color', 'neutral')
            if rec_color == 'success':
                strategies_tree.set(item_id, "Recommendation", f"✓ {recommendation}")
            elif rec_color == 'warning':
                strategies_tree.set(item_id, "Recommendation", f"⚠ {recommendation}")
            elif rec_color == 'error':
                strategies_tree.set(item_id, "Recommendation", f"✗ {recommendation}")
            # Store strategy object with item_id
            strategy_items[item_id] = strategy
        # Track if a popup is already open to prevent multiple popups
        self._strategy_popup_open = False
        # Bind selection for details - make it work on single click
        def on_strategy_select(event=None):
            if self._strategy_popup_open:
                return
            selection = strategies_tree.selection()
            if not selection:
                return
            item_id = selection[0]
            strategy = strategy_items.get(item_id)
            if not strategy:
                # Fallback: try to find by name in table values
                try:
                    item = strategies_tree.item(item_id)
                    values = item.get('values', [])
                    strategy_name = values[1] if len(values) > 1 else ""
                    strategy = next((s for s in strategies if s.get('strategy') == strategy_name), None)
                except Exception:
                    strategy = None
            if strategy:
                self._strategy_popup_open = True
                self._show_strategy_details(strategy)
                def reset_flag():
                    self._strategy_popup_open = False
                self.root.after(100, reset_flag)
        # Handle double-click - get the item directly from event
        def on_double_click(event):
            item_id = strategies_tree.identify_row(event.y)
            if item_id:
                strategies_tree.selection_set(item_id)
                on_strategy_select()
        # Bind only TreeviewSelect for single click (fires after selection is updated)
        strategies_tree.bind("<<TreeviewSelect>>", lambda e: on_strategy_select())
        # Bind double-click separately
        strategies_tree.bind("<Double-1>", on_double_click)
        # Add hint text
        hint_label = tk.Label(
            container,
            text="💡 Click on any strategy row to see detailed explanation",
            bg=ModernTheme.COLORS['bg_main'],
            fg=ModernTheme.COLORS['text_muted'],
            font=ModernTheme.FONTS['small']
        )
        hint_label.pack(pady=(5, 10))
    
    def _run_backtest(self, symbol, strategy):
        """Run backtest"""
        if not symbol:
            messagebox.showwarning("Input Required", "Please enter a symbol")
            return
        
        self._update_status("Backtesting...", ModernTheme.COLORS['warning'])
        
        def backtest_worker():
            try:
                df = self.data_loader.get_ohlcv(symbol, period="1y")
                if df.empty:
                    self._safe_ui_update(lambda: messagebox.showerror("Error", "No data available"))
                    return
                
                # Create entry rule based on strategy
                if "RSI >" in strategy:
                    value = float(strategy.split(">")[1].strip())
                    entry_rule = self.backtester.create_simple_rule('RSI', '>', value)
                elif "RSI <" in strategy:
                    value = float(strategy.split("<")[1].strip())
                    entry_rule = self.backtester.create_simple_rule('RSI', '<', value)
                else:
                    entry_rule = lambda df: pd.Series(False, index=df.index)
                
                results = self.backtester.run_backtest(df, entry_rule)
                
                self._safe_ui_update(self._display_backtest_results, results)
                self._safe_ui_update(self._update_status, "Ready", ModernTheme.COLORS['success'])
                
            except Exception as e:
                err_msg = str(e)
                self._safe_ui_update(lambda: messagebox.showerror("Error", err_msg))
                self._safe_ui_update(self._update_status, "Ready", ModernTheme.COLORS['success'])
        
        thread = threading.Thread(target=backtest_worker, daemon=True)
        thread.start()
        self._active_threads.add(thread)
        self._active_threads = {t for t in self._active_threads if t.is_alive()}
    
    def _display_backtest_results(self, results):
        """Display backtest results"""
        for widget in self.backtest_results.winfo_children():
            widget.destroy()
        
        if 'error' in results:
            error_label = tk.Label(self.backtest_results, text=f"Error: {results['error']}",
                                  bg=ModernTheme.COLORS['bg_main'],
                                  fg=ModernTheme.COLORS['error'],
                                  font=ModernTheme.FONTS['body'])
            error_label.pack(pady=20)
            return
        
        results_card = Card(self.backtest_results, "Backtest Results", padding=20)
        results_card.pack(fill=tk.X, pady=10)
        
        results_text = f"""
Total Return: {results.get('total_return', 0):.2f}%
CAGR: {results.get('cagr', 0):.2f}%
Sharpe Ratio: {results.get('sharpe_ratio', 0):.2f}
Max Drawdown: {results.get('max_drawdown', 0):.2f}%
Win Rate: {results.get('win_rate', 0):.2f}%
Total Trades: {results.get('total_trades', 0)}
Final Value: ₹{results.get('final_value', 0):.2f}
        """
        
        results_label = tk.Label(results_card, text=results_text.strip(),
                                bg=results_card['bg'],
                                fg=ModernTheme.COLORS['text_primary'],
                                font=ModernTheme.FONTS['mono'],
                                justify=tk.LEFT, anchor='w')
        results_label.pack(padx=20, pady=20, fill=tk.X)
    
    def _display_history_item(self, signal):
        """Display a history item"""
        card = Card(self.current_view, padding=10)
        card.pack(fill=tk.X, pady=5)
        
        content = f"{signal.get('symbol', '')} | {signal.get('action', '')} | " \
                 f"Score: {signal.get('composite_score', 0):.1f} | " \
                 f"Price: ₹{signal.get('current_price', 0):.2f} | " \
                 f"{signal.get('timestamp', '')}"
        
        label = tk.Label(card, text=content,
                        bg=card['bg'],
                        fg=ModernTheme.COLORS['text_secondary'],
                        font=ModernTheme.FONTS['body'],
                        anchor='w')
        label.pack(padx=10, pady=5, fill=tk.X)
    
    def _clear_history(self):
        """Clear all history"""
        if messagebox.askyesno("Confirm", "Are you sure you want to clear all history?"):
            count = self.db.clear_all_signals()
            messagebox.showinfo("Cleared", f"Cleared {count} signals from history.")
            self._show_history()
    
    def _refresh_data(self):
        """Refresh current view data"""
        if hasattr(self, '_show_dashboard'):
            self._show_dashboard()
        messagebox.showinfo("Refreshed", "Data refreshed successfully.")
    
    def _load_recent_signals_async(self):
        """Load recent signals on startup in background thread"""
        def load_worker():
            try:
                recent = self.db.get_recent_signals(limit=50)
                trade_ideas = []
                for signal in recent:
                    # Convert database signal to trade idea format
                    idea = {
                        'symbol': signal.get('symbol', ''),
                        'action': signal.get('action', 'NEUTRAL'),
                        'current_price': signal.get('current_price', 0),
                        'composite_score': signal.get('composite_score', 0),
                        'confidence': abs(signal.get('composite_score', 0)),
                        'stop_loss': signal.get('stop_loss', 0),
                        'target': signal.get('target', 0),
                        'tech_reasons': signal.get('reasons', {}).get('tech_reasons', []),
                        'options_reasons': signal.get('reasons', {}).get('options_reasons', []),
                    }
                    trade_ideas.append(idea)
                
                # Update UI in main thread
                def update_ui():
                    self.current_trade_ideas = trade_ideas
                    # Refresh dashboard if it's currently shown
                    if hasattr(self, 'current_view') and self.current_view:
                        try:
                            # Check if we're on dashboard
                            if hasattr(self, 'ideas_grid'):
                                self._display_ideas_grid(trade_ideas[:6])
                        except:
                            pass  # View might have changed
                
                self._safe_ui_update(update_ui)
            except Exception as e:
                logger.error(f"Error loading recent signals: {e}")
        
        thread = threading.Thread(target=load_worker, daemon=True)
        thread.start()
        self._active_threads.add(thread)
        self._active_threads = {t for t in self._active_threads if t.is_alive()}
    
    def _load_watchlist_from_config_async(self):
        """Load watchlist from config file in background thread"""
        def load_worker():
            try:
                watchlist = self.config.get('screener', {}).get('watchlist', [])
                stocks_to_add = []
                for symbol in watchlist:
                    company_name = SymbolValidator.get_display_name(symbol) or symbol
                    stocks_to_add.append((company_name, symbol))
                
                # Update UI in main thread
                def update_ui():
                    for company_name, symbol in stocks_to_add:
                        if (company_name, symbol) not in self.selected_stocks:
                            self.selected_stocks.append((company_name, symbol))
                    # Update watchlist display if it exists
                    if hasattr(self, 'watchlist_listbox'):
                        self._update_watchlist_display()
                
                self._safe_ui_update(update_ui)
            except Exception as e:
                logger.error(f"Error loading watchlist: {e}")
        
        thread = threading.Thread(target=load_worker, daemon=True)
        thread.start()
        self._active_threads.add(thread)
        self._active_threads = {t for t in self._active_threads if t.is_alive()}
    
    def _show_empty_state(self, message):
        """Show empty state message"""
        empty_label = tk.Label(self.current_view if hasattr(self, 'current_view') else self.ideas_container,
                              text=message,
                              bg=ModernTheme.COLORS['bg_main'],
                              fg=ModernTheme.COLORS['text_muted'],
                              font=ModernTheme.FONTS['body'])
        empty_label.pack(pady=50)
    
    def _update_status(self, text, color):
        """Update status indicator"""
        self.status_label.config(text=f"● {text}", fg=color)
    
    def _update_market_status(self):
        """Update status with current market status"""
        market_open, status_msg = get_market_status()
        if market_open:
            self.status_label.config(
                text=f"● {status_msg}",
                fg=ModernTheme.COLORS['success']
            )
        else:
            self.status_label.config(
                text=f"● {status_msg}",
                fg=ModernTheme.COLORS['warning']
            )
        
        # Update every 60 seconds (lazy start to speed up initialization)
        self.root.after(2000, self._schedule_market_status_update)
    
    def _schedule_market_status_update(self):
        """Schedule next market status update"""
        if self.root.winfo_exists():
            self._update_market_status()
            self.root.after(60000, self._schedule_market_status_update)
    
    def _update_progress(self, percentage, message):
        """Update progress bar"""
        if hasattr(self, 'progress'):
            self.progress['value'] = percentage
            if percentage >= 100:
                self.progress['value'] = 0
    
    def _update_time(self):
        """Update time display"""
        if not self.root.winfo_exists():
            return
        current_time = datetime.now().strftime("%H:%M:%S")
        if hasattr(self, 'time_label'):
            self.time_label.config(text=current_time)
        self.root.after(1000, self._update_time)
    
    def _switch_mode(self, mode):
        """Switch between Retail and Quant modes"""
        self.mode_var.set(mode)
        
        # Update button styles
        if mode == "Retail":
            self.mode_buttons['retail'].config(bg=ModernTheme.COLORS['bg_primary'],
                                              fg=ModernTheme.COLORS['text_primary'])
            self.mode_buttons['quant'].config(bg=ModernTheme.COLORS['bg_input'],
                                             fg=ModernTheme.COLORS['text_secondary'])
        else:
            self.mode_buttons['quant'].config(bg=ModernTheme.COLORS['bg_primary'],
                                             fg=ModernTheme.COLORS['text_primary'])
            self.mode_buttons['retail'].config(bg=ModernTheme.COLORS['bg_input'],
                                              fg=ModernTheme.COLORS['text_secondary'])
        
        # Refresh trade ideas display if available
        if self.current_trade_ideas:
            self._show_trade_ideas()
    
    def _show_strategy_details(self, strategy):
        """Show detailed strategy explanation in popup - mode-aware"""
        popup = tk.Toplevel(self.root)
        popup.title(f"Strategy Details: {strategy.get('strategy', '')}")
        popup.geometry("1000x750")
        popup.configure(bg=ModernTheme.COLORS['bg_main'])
        
        # Reset popup flag when window is closed
        def on_close():
            if hasattr(self, '_strategy_popup_open'):
                self._strategy_popup_open = False
            popup.destroy()
        popup.protocol("WM_DELETE_WINDOW", on_close)
        
        # Get current mode
        mode = self.mode_var.get()
        is_quant_mode = (mode == "Quant")
        
        # Header
        header_frame = tk.Frame(popup, bg=ModernTheme.COLORS['bg_main'])
        header_frame.pack(fill=tk.X, pady=20, padx=20)
        
        strategy_name = strategy.get('strategy', '')
        if is_quant_mode:
            header_text = f"📊 QUANTITATIVE STRATEGY ANALYSIS: {strategy_name}"
        else:
            header_text = f"📈 Strategy Details: {strategy_name}"
        
        header = tk.Label(header_frame, text=header_text,
                         bg=ModernTheme.COLORS['bg_main'],
                         fg=ModernTheme.COLORS['text_primary'],
                         font=ModernTheme.FONTS['title'])
        header.pack()
        
        # Mode indicator
        mode_label = tk.Label(header_frame, text=f"Mode: {mode.upper()}",
                             bg=ModernTheme.COLORS['bg_main'],
                             fg=ModernTheme.COLORS['text_muted'],
                             font=ModernTheme.FONTS['small'])
        mode_label.pack(pady=(5, 0))
        
        # Strategy type and direction badges
        badge_frame = tk.Frame(header_frame, bg=ModernTheme.COLORS['bg_main'])
        badge_frame.pack(pady=10)
        
        type_label = tk.Label(badge_frame, text=f"Type: {strategy.get('type', 'N/A')}",
                             bg=ModernTheme.COLORS['bg_input'],
                             fg=ModernTheme.COLORS['text_primary'],
                             font=ModernTheme.FONTS['body'], padx=10, pady=5)
        type_label.pack(side=tk.LEFT, padx=5)
        
        direction_label = tk.Label(badge_frame, text=f"Direction: {strategy.get('direction', 'N/A')}",
                                  bg=ModernTheme.COLORS['bg_input'],
                                  fg=ModernTheme.COLORS['text_primary'],
                                  font=ModernTheme.FONTS['body'], padx=10, pady=5)
        direction_label.pack(side=tk.LEFT, padx=5)
        
        confidence = strategy.get('confidence_score', 0) * 100
        conf_label = tk.Label(badge_frame, text=f"Confidence: {confidence:.0f}%",
                             bg=ModernTheme.COLORS['bg_input'],
                             fg=ModernTheme.COLORS['text_primary'],
                             font=ModernTheme.FONTS['body'], padx=10, pady=5)
        conf_label.pack(side=tk.LEFT, padx=5)
        
        # Details
        details_text = scrolledtext.ScrolledText(popup,
                                                bg=ModernTheme.COLORS['bg_card'],
                                                fg=ModernTheme.COLORS['text_primary'],
                                                font=ModernTheme.FONTS['mono'],
                                                wrap=tk.WORD, relief=tk.FLAT, bd=10)
        details_text.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)
        
        # Add recommendation badge if available
        recommendation = strategy.get('recommendation', '')
        is_best = strategy.get('is_best', False)
        if recommendation or is_best:
            rec_frame = tk.Frame(header_frame, bg=ModernTheme.COLORS['bg_main'])
            rec_frame.pack(pady=10)
            
            if is_best:
                best_badge = tk.Label(rec_frame, text="⭐ BEST STRATEGY",
                                     bg=ModernTheme.COLORS['success'],
                                     fg=ModernTheme.COLORS['text_primary'],
                                     font=('Arial', 12, 'bold'), padx=15, pady=5)
                best_badge.pack(side=tk.LEFT, padx=5)
            
            if recommendation:
                rec_color = strategy.get('recommendation_color', 'neutral')
                rec_bg = ModernTheme.COLORS.get(rec_color, ModernTheme.COLORS['bg_input'])
                rec_badge = tk.Label(rec_frame, text=f"Recommendation: {recommendation}",
                                    bg=rec_bg,
                                    fg=ModernTheme.COLORS['text_primary'],
                                    font=ModernTheme.FONTS['subheading'], padx=15, pady=5)
                rec_badge.pack(side=tk.LEFT, padx=5)
        
        # Build comprehensive details content - mode-aware
        explanation = strategy.get('explanation', '')
        if explanation:
            # Enhanced explanation with additional details
            enhanced_explanation = explanation
            
            # Add recommendation score if available
            rec_score = strategy.get('recommendation_score', 0)
            if rec_score > 0:
                enhanced_explanation += f"\n\n🎯 RECOMMENDATION SCORE: {rec_score*100:.1f}/100\n"
                enhanced_explanation += "   (Based on confidence, risk/reward ratio, and expected return)\n"
            
            # Add entry/exit rules
            enhanced_explanation += "\n\n📝 ENTRY RULES:\n"
            enhanced_explanation += f"   {strategy.get('entry', 'N/A')}\n"
            enhanced_explanation += f"   {strategy.get('description', '')}\n"
            
            # Add exit rules
            strategy_name_for_exit = strategy.get('strategy', '')
            enhanced_explanation += "\n\n🚪 EXIT RULES:\n"
            if "Straddle" in strategy_name_for_exit:
                enhanced_explanation += "   • Take profit: Close when you've captured 50-70% of max profit\n"
                enhanced_explanation += "   • Stop loss: Close if IV drops significantly or at 50% of max loss\n"
                enhanced_explanation += "   • Time-based: Close 1-2 days before expiration if not profitable\n"
            elif "Spread" in strategy_name_for_exit:
                enhanced_explanation += "   • Take profit: Close at 50-70% of max profit\n"
                enhanced_explanation += "   • Stop loss: Close at 50% of max loss\n"
                enhanced_explanation += "   • Target: Close when stock reaches the upper/lower strike\n"
            else:
                enhanced_explanation += "   • Take profit: Close at 50-70% of max profit\n"
                enhanced_explanation += "   • Stop loss: Close at 50% of max loss\n"
                enhanced_explanation += "   • Monitor daily and adjust based on market conditions\n"
            
            details_text.insert('1.0', enhanced_explanation)
        else:
            # Build detailed content with mode-aware formatting
            if is_quant_mode:
                separator = "=" * 90
                content = f"""
{separator}
QUANTITATIVE STRATEGY ANALYSIS: {strategy_name}
{separator}

OVERVIEW:
  Type: {strategy.get('type', 'N/A')}
  Direction: {strategy.get('direction', 'N/A')}
  Confidence Score: {confidence:.0f}%

ENTRY SPECIFICATIONS:
  Entry: {strategy.get('entry', 'N/A')}
  Description: {strategy.get('description', 'N/A')}

RISK/REWARD QUANTITATIVE ANALYSIS:
  Total Cost:        ₹{strategy.get('total_cost', 0):>12.2f}
  Maximum Profit:    ₹{strategy.get('max_profit', 0):>12.2f}
  Maximum Loss:      ₹{strategy.get('max_loss', 0):>12.2f}
  Risk:Reward Ratio: {strategy.get('risk_reward', 'N/A'):>15s}

BREAKEVEN ANALYSIS:
  {strategy.get('breakeven', 'N/A')}

STRATEGY CHARACTERISTICS:
  Suitability:       {strategy.get('suitability', 'N/A'):>15s}
  Time Decay Impact: {strategy.get('time_decay', 'N/A'):>15s}
  IV Impact:         {strategy.get('iv_impact', 'N/A'):>15s}

"""
            else:
                separator = "=" * 80
                content = f"""
{separator}
STRATEGY DETAILS: {strategy_name}
{separator}

OVERVIEW:
  Type: {strategy.get('type', 'N/A')}
  Direction: {strategy.get('direction', 'N/A')}
  Confidence: {confidence:.0f}%

ENTRY DETAILS:
  Entry: {strategy.get('entry', 'N/A')}
  Description: {strategy.get('description', 'N/A')}

RISK/REWARD ANALYSIS:
  Total Cost: ₹{strategy.get('total_cost', 0):.2f}
  Maximum Profit: ₹{strategy.get('max_profit', 0):.2f}
  Maximum Loss: ₹{strategy.get('max_loss', 0):.2f}
  Risk:Reward Ratio: {strategy.get('risk_reward', 'N/A')}

BREAKEVEN POINTS:
  {strategy.get('breakeven', 'N/A')}

STRATEGY CHARACTERISTICS:
  Suitability: {strategy.get('suitability', 'N/A')}
  Time Decay Impact: {strategy.get('time_decay', 'N/A')}
  IV Impact: {strategy.get('iv_impact', 'N/A')}

"""
            
            # Add any additional fields
            for key, value in strategy.items():
                if key not in ['strategy', 'type', 'direction', 'confidence_score', 
                              'total_cost', 'max_profit', 'max_loss', 'risk_reward',
                              'entry', 'description', 'breakeven', 'suitability',
                              'time_decay', 'iv_impact', 'explanation']:
                    if value:
                        if is_quant_mode:
                            content += f"  {key.replace('_', ' ').title():25s}: {value}\n"
                        else:
                            content += f"  {key.replace('_', ' ').title()}: {value}\n"
            
            details_text.insert('1.0', content.strip())
        
        details_text.config(state=tk.DISABLED)
    
    # ========================================================================
    # STOCK SEARCH & WATCHLIST MANAGEMENT
    # ========================================================================
    
    def _on_search_type(self, event=None):
        """Filter combobox values as user types - shows up to 50 matches (debounced)"""
        # Cancel previous debounce timer
        if self._search_debounce_timer:
            self.root.after_cancel(self._search_debounce_timer)
        
        # Schedule search after debounce delay
        def do_search():
            value = self.search_var.get().strip()
            if not value:
                # Show all stocks when empty (limit to 1000 for performance)
                # Use get_all_stocks which respects exchange preference
                all_stocks = self._get_cached_stock_list(1000)
                stock_names = sorted([stock['name'] for stock in all_stocks[:1000]])
                self.search_combo['values'] = stock_names
            else:
                # Use stock_lookup.search() which respects exchange preference and shows exchange info
                try:
                    results = self.stock_lookup.search(value, limit=50)
                    # Format: "Company Name (SYMBOL) [NSE/BSE]"
                    stock_names = []
                    for result in results:
                        name = result['name']
                        symbol = result.get('symbol', '')
                        exchange = result.get('exchange', '')
                        if exchange:
                            display_name = f"{name} ({format_symbol_display(symbol)}) [{exchange}]"
                        else:
                            display_name = f"{name} ({format_symbol_display(symbol)})"
                        stock_names.append(display_name)
                    self.search_combo['values'] = stock_names if stock_names else ["No matches found"]
                except Exception as e:
                    logger.error(f"Error in search: {e}")
                    # Fallback to cached list
                    all_stocks = self._get_cached_stock_list(1000)
                    filtered = [stock['name'] for stock in all_stocks 
                               if value.lower() in stock['name'].lower()][:50]
                    self.search_combo['values'] = filtered if filtered else ["No matches found"]
        
        self._search_debounce_timer = self.root.after(self._search_debounce_delay, do_search)
    
    def _add_stock(self):
        """Add selected stock to watchlist"""
        # Try direct symbol input first
        direct_symbol = self.symbol_direct_var.get().strip()
        company_name = None
        symbol = None
        
        if direct_symbol:
            # Validate and normalize symbol
            is_valid, normalized_symbol, error_msg = SymbolValidator.validate_symbol(direct_symbol)
            if is_valid:
                symbol = normalized_symbol
                company_name = SymbolValidator.get_display_name(symbol)
            else:
                # Try lookup as fallback
                symbol = self.stock_lookup.get_symbol(direct_symbol)
                if symbol:
                    company_name = SymbolValidator.get_display_name(symbol) or direct_symbol.upper()
                else:
                    messagebox.showerror("Error", 
                        f"Invalid symbol: {direct_symbol}\n\n"
                        f"Error: {error_msg}\n\n"
                        f"Valid formats:\n"
                        f"• NSE stocks: HDFCBANK, RELIANCE, HDFCBANK.NS\n"
                        f"• BSE stocks: 500325.BO (use security ID), RELIANCE.BO\n"
                        f"• Indices: BANKNIFTY, NIFTY, ^NSEBANK")
                    return
        else:
            # Use company name search
            company_name = self.search_var.get().strip()
            if not company_name:
                messagebox.showwarning("Warning", "Please enter a company name or symbol")
                return
            
            # Extract symbol from display format if it includes exchange info
            symbol = None
            if '(' in company_name and ')' in company_name:
                # Extract symbol from parentheses
                import re
                match = re.search(r'\(([^)]+)\)', company_name)
                if match:
                    symbol = match.group(1)
            
            # If we couldn't extract symbol, try lookup by name
            if not symbol:
                # Remove exchange info if present
                name_part = company_name.split('[')[0].strip() if '[' in company_name else company_name
                symbol = self.stock_lookup.get_symbol(name_part)
            
            if not symbol:
                messagebox.showerror("Error", 
                    f"Could not find symbol for: {company_name}\n\n"
                    f"Try:\n"
                    f"• Entering the symbol directly (e.g., HDFCBANK, RELIANCE)\n"
                    f"• Using company name search (searches both NSE and BSE)\n"
                    f"• For BSE stocks: Use security ID with .BO suffix (e.g., 500325.BO)\n"
                    f"• For indices: BANKNIFTY, NIFTY")
                return
            
            # Get proper display name
            company_name = SymbolValidator.get_display_name(symbol) or company_name
        
        # Check if already added
        if any(s == symbol for _, s in self.selected_stocks):
            messagebox.showinfo("Info", f"{company_name} ({symbol}) is already in the watchlist")
            return
        
        # Add to list
        self.selected_stocks.append((company_name, symbol))
        self._update_watchlist_display()
        self.search_var.set("")
        self.symbol_direct_var.set("")
        
        # Update config watchlist
        if symbol not in self.config['screener']['watchlist']:
            self.config['screener']['watchlist'].append(symbol)
            self._save_config()
    
    def _clear_watchlist(self):
        """Clear watchlist"""
        if messagebox.askyesno("Confirm", "Are you sure you want to clear the watchlist?"):
            self.selected_stocks = []
            self._update_watchlist_display()
            self.config['screener']['watchlist'] = []
            self._save_config()
    
    def _remove_selected_stock(self):
        """Remove selected stock from watchlist"""
        selection = self.watchlist_listbox.curselection()
        if not selection:
            messagebox.showwarning("Warning", "Please select a stock to remove")
            return
        
        index = selection[0]
        if index < len(self.selected_stocks):
            company_name, symbol = self.selected_stocks.pop(index)
            self._update_watchlist_display()
            
            # Update config
            if symbol in self.config['screener']['watchlist']:
                self.config['screener']['watchlist'].remove(symbol)
                self._save_config()
    
    def _update_watchlist_display(self):
        """Update watchlist listbox display"""
        if hasattr(self, 'watchlist_listbox'):
            self.watchlist_listbox.delete(0, tk.END)
            for company_name, symbol in self.selected_stocks:
                display_text = f"{company_name} ({symbol})"
                self.watchlist_listbox.insert(tk.END, display_text)
    
    def _refresh_stock_database(self):
        """Refresh stock database from NSE and BSE"""
        self._update_status("Updating stock database (NSE & BSE)...", ModernTheme.COLORS['warning'])
        
        def update_worker():
            try:
                # Update both NSE and BSE stocks (include_bse=True by default)
                success = self.stock_lookup.update_database(background=False, include_bse=True)
                self._safe_ui_update(self._on_database_refresh_complete, success)
            except Exception as e:
                err_msg = str(e)
                self._safe_ui_update(self._on_database_refresh_complete, False, err_msg)
        
        thread = threading.Thread(target=update_worker, daemon=True)
        thread.start()
        self._active_threads.add(thread)
        self._active_threads = {t for t in self._active_threads if t.is_alive()}
    
    def _on_database_refresh_complete(self, success: bool, error: str = None):
        """Handle database refresh completion"""
        if success:
            # Invalidate stock cache after refresh
            self._invalidate_stock_cache()
            
            # Reload combobox values
            all_stocks = self._get_cached_stock_list(1000)
            unique_symbols = len(set(stock['symbol'] for stock in all_stocks))
            stock_names = sorted([stock['name'] for stock in all_stocks[:1000]])
            
            if hasattr(self, 'search_combo'):
                self.search_combo['values'] = stock_names
            
            self._update_db_info()
            self._update_status("Database updated!", ModernTheme.COLORS['success'])
            # Count NSE and BSE stocks by unique symbols (not entries)
            nse_symbols = set()
            bse_symbols = set()
            # Get stock counts from database
            all_stocks = self.stock_lookup.get_all_stocks()
            for stock in all_stocks:
                symbol = stock.get('symbol', '')
                if symbol.endswith('.NS'):
                    nse_symbols.add(symbol)
                elif symbol.endswith('.BO'):
                    bse_symbols.add(symbol)
            
            nse_count = len(nse_symbols)
            bse_count = len(bse_symbols)
            total_entries = len(all_stocks)
            
            messagebox.showinfo("Success", 
                f"Stock database updated successfully!\n\n"
                f"Total entries: {total_entries}\n"
                f"Unique symbols: {unique_symbols}\n"
                f"NSE stocks: {nse_count} unique symbols\n"
                f"BSE stocks: {bse_count} unique symbols\n\n"
                f"You can now search for any NSE/BSE stock by company name.\n"
                f"NSE stocks are prioritized when both exchanges are available.\n"
                f"Try typing a company name in the search box to see autocomplete suggestions.")
        else:
            error_msg = error or "Unknown error"
            self._update_status("Update failed", ModernTheme.COLORS['error'])
            messagebox.showerror("Error", 
                f"Failed to update stock database:\n{error_msg}\n\n"
                f"Using existing database. You can try again later.")
    
    def _update_db_info(self):
        """Update database info display"""
        if not hasattr(self, 'db_info_label'):
            return
        
        info = self.stock_lookup.get_database_info()
        total = info['total_stocks']
        unique = info['unique_symbols']
        last_updated = info['last_updated']
        
        if last_updated:
            try:
                from datetime import datetime
                dt = datetime.fromisoformat(last_updated.replace('Z', '+00:00'))
                days_ago = (datetime.now() - dt.replace(tzinfo=None)).days
                if days_ago == 0:
                    time_str = "Today"
                elif days_ago == 1:
                    time_str = "Yesterday"
                else:
                    time_str = f"{days_ago} days ago"
            except:
                time_str = last_updated
        else:
            time_str = "Never"
        
        info_text = f"Database: {total} stocks ({unique} unique symbols) | Last updated: {time_str}"
        self.db_info_label.config(text=info_text)
    
    def _save_config(self):
        """Save configuration to file"""
        if not save_config(self.config, 'config.json'):
            logger.error("Failed to save config file")
    
    def _on_options_search_type(self, combo):
        """Filter options search combobox - shows up to 50 matches (debounced) - respects exchange preference"""
        # Cancel previous debounce timer
        if hasattr(self, '_options_search_timer') and self._options_search_timer:
            self.root.after_cancel(self._options_search_timer)
        
        # Schedule search after debounce delay
        def do_search():
            value = self.options_search_var.get().strip()
            if not value:
                # Show all stocks when empty (limit to 1000 for performance)
                all_stocks = self._get_cached_stock_list(1000)
                stock_names = sorted([stock['name'] for stock in all_stocks[:1000]])
                combo['values'] = stock_names
            else:
                # Use stock_lookup.search() which respects exchange preference
                try:
                    results = self.stock_lookup.search(value, limit=50)
                    stock_names = []
                    for result in results:
                        name = result['name']
                        symbol = result.get('symbol', '')
                        exchange = result.get('exchange', '')
                        if exchange:
                            display_name = f"{name} ({format_symbol_display(symbol)}) [{exchange}]"
                        else:
                            display_name = f"{name} ({format_symbol_display(symbol)})"
                        stock_names.append(display_name)
                    combo['values'] = stock_names if stock_names else ["No matches found"]
                except Exception as e:
                    logger.error(f"Error in options search: {e}")
                    # Fallback
                    all_stocks = self._get_cached_stock_list(1000)
                    filtered = [stock['name'] for stock in all_stocks 
                               if value.lower() in stock['name'].lower()][:50]
                    combo['values'] = filtered if filtered else ["No matches found"]
        
        self._options_search_timer = self.root.after(self._search_debounce_delay, do_search)
    
    def _on_options_stock_selected(self):
        """When user selects stock from options dropdown"""
        company_name = self.options_search_var.get().strip()
        if company_name:
            # Extract symbol from display format if it includes exchange info
            symbol = extract_symbol_from_display_text(company_name)
            if not symbol:
                # Remove exchange info if present
                name_part = company_name.split('[')[0].strip() if '[' in company_name else company_name
                symbol = self.stock_lookup.get_symbol(name_part)
            if symbol:
                self.options_symbol_var.set(symbol)
    
    def _load_option_chain_from_input(self):
        """Load option chain from input fields"""
        # Try symbol first
        symbol = self.options_symbol_var.get().strip()
        if not symbol:
            # Try company name
            company_name = self.options_search_var.get().strip()
            if company_name:
                # Extract symbol from display format if it includes exchange info
                symbol = extract_symbol_from_display_text(company_name)
                if not symbol:
                    # Remove exchange info if present
                    name_part = company_name.split('[')[0].strip() if '[' in company_name else company_name
                    symbol = self.stock_lookup.get_symbol(name_part)
        
        if symbol:
            self._load_option_chain(symbol)
        else:
            messagebox.showwarning("Input Required", "Please enter a symbol or company name")
    
    def _on_backtest_search_type(self, combo):
        """Filter backtest search combobox - shows up to 50 matches (debounced) - respects exchange preference"""
        # Cancel previous debounce timer
        if hasattr(self, '_backtest_search_timer') and self._backtest_search_timer:
            self.root.after_cancel(self._backtest_search_timer)
        
        # Schedule search after debounce delay
        def do_search():
            value = self.backtest_search_var.get().strip()
            if not value:
                # Show all stocks when empty (limit to 1000 for performance)
                all_stocks = self._get_cached_stock_list(1000)
                stock_names = sorted([stock['name'] for stock in all_stocks[:1000]])
                combo['values'] = stock_names
            else:
                # Use stock_lookup.search() which respects exchange preference
                try:
                    results = self.stock_lookup.search(value, limit=50)
                    stock_names = []
                    for result in results:
                        name = result['name']
                        symbol = result.get('symbol', '')
                        exchange = result.get('exchange', '')
                        if exchange:
                            display_name = f"{name} ({format_symbol_display(symbol)}) [{exchange}]"
                        else:
                            display_name = f"{name} ({format_symbol_display(symbol)})"
                        stock_names.append(display_name)
                    combo['values'] = stock_names if stock_names else ["No matches found"]
                except Exception as e:
                    logger.error(f"Error in backtest search: {e}")
                    # Fallback
                    all_stocks = self._get_cached_stock_list(1000)
                    filtered = [stock['name'] for stock in all_stocks 
                               if value.lower() in stock['name'].lower()][:50]
                    combo['values'] = filtered if filtered else ["No matches found"]
        
        self._backtest_search_timer = self.root.after(self._search_debounce_delay, do_search)
    
    def _on_backtest_stock_selected(self):
        """When user selects stock from backtest dropdown"""
        company_name = self.backtest_search_var.get().strip()
        if company_name:
            # Extract symbol from display format if it includes exchange info
            symbol = None
            if '(' in company_name and ')' in company_name:
                import re
                match = re.search(r'\(([^)]+)\)', company_name)
                if match:
                    symbol = match.group(1)
            
            if not symbol:
                # Remove exchange info if present
                name_part = company_name.split('[')[0].strip() if '[' in company_name else company_name
                symbol = self.stock_lookup.get_symbol(name_part)
            if symbol:
                self.backtest_symbol_var.set(symbol)
    
    def _run_backtest_from_input(self, strategy):
        """Run backtest from input fields"""
        # Try symbol first
        symbol = self.backtest_symbol_var.get().strip()
        if not symbol:
            # Try company name
            company_name = self.backtest_search_var.get().strip()
            if company_name:
                # Extract symbol from display format if it includes exchange info
                if '(' in company_name and ')' in company_name:
                    import re
                    match = re.search(r'\(([^)]+)\)', company_name)
                    if match:
                        symbol = match.group(1)
                
                if not symbol:
                    # Remove exchange info if present
                    name_part = company_name.split('[')[0].strip() if '[' in company_name else company_name
                    symbol = self.stock_lookup.get_symbol(name_part)
        
        if symbol:
            self._run_backtest(symbol, strategy)
        else:
            messagebox.showwarning("Input Required", "Please enter a symbol or company name")
    
    def _show_portfolio(self):
        """Show portfolio management view"""
        self._clear_content()
        
        header = tk.Label(self.current_view, text="Portfolio Management",
                         bg=ModernTheme.COLORS['bg_main'],
                         fg=ModernTheme.COLORS['text_primary'],
                         font=ModernTheme.FONTS['title'], anchor='w')
        header.pack(fill=tk.X, pady=(0, 20))
        
        # Buttons for adding positions
        btn_frame = tk.Frame(self.current_view, bg=ModernTheme.COLORS['bg_main'])
        btn_frame.pack(fill=tk.X, pady=(0, 10))
        
        add_stock_btn = ModernButton(btn_frame, "➕ Add Stock Position",
                                    command=self._show_add_stock_dialog,
                                    width=180, height=40,
                                    bg_color=ModernTheme.COLORS['bg_primary'])
        add_stock_btn.pack(side=tk.LEFT, padx=5)
        
        add_options_btn = ModernButton(btn_frame, "➕ Add Options Position",
                                      command=self._show_add_options_dialog,
                                      width=200, height=40,
                                      bg_color=ModernTheme.COLORS['bg_primary'])
        add_options_btn.pack(side=tk.LEFT, padx=5)
        
        refresh_btn = ModernButton(btn_frame, "🔄 Refresh & Analyze",
                                  command=self._refresh_portfolio_analysis,
                                  width=180, height=40,
                                  bg_color=ModernTheme.COLORS['bg_input'])
        refresh_btn.pack(side=tk.LEFT, padx=5)
        
        clear_all_btn = ModernButton(btn_frame, "🗑️ Clear All",
                                     command=self._clear_all_portfolio,
                                     width=120, height=40,
                                     bg_color=ModernTheme.COLORS['error'])
        clear_all_btn.pack(side=tk.LEFT, padx=5)
        
        # Portfolio Summary Card
        summary_card = Card(self.current_view, "Portfolio Summary", padding=20)
        summary_card.pack(fill=tk.X, padx=20, pady=10)
        
        self.portfolio_summary_frame = tk.Frame(summary_card, bg=summary_card['bg'])
        self.portfolio_summary_frame.pack(fill=tk.X, padx=10, pady=10)
        
        # Stock Positions Card
        stocks_card = Card(self.current_view, "Stock Positions", padding=20)
        stocks_card.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)
        
        # Create treeview for stocks
        stocks_frame = tk.Frame(stocks_card, bg=stocks_card['bg'])
        stocks_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        stocks_tree = ttk.Treeview(stocks_frame, columns=(
            'Name', 'Quantity', 'Entry Price', 'Current Price', 
            'Cost Basis', 'Current Value', 'P&L', 'P&L %', 'Action', 'id'
        ), show='headings', height=8)
        
        for col in stocks_tree['columns']:
            if col == 'id':
                stocks_tree.column(col, width=0, stretch=False)  # Hide id column
            else:
                stocks_tree.heading(col, text=col)
                stocks_tree.column(col, width=100, anchor='center')
        
        stocks_scroll = ttk.Scrollbar(stocks_frame, orient=tk.VERTICAL, command=stocks_tree.yview)
        stocks_tree.configure(yscrollcommand=stocks_scroll.set)
        
        stocks_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        stocks_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.stocks_tree = stocks_tree
        
        # Options Positions Card
        options_card = Card(self.current_view, "Options Positions", padding=20)
        options_card.pack(fill=tk.BOTH, expand=True, padx=20, pady=10)
        
        options_frame = tk.Frame(options_card, bg=options_card['bg'])
        options_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        options_tree = ttk.Treeview(options_frame, columns=(
            'Strategy', 'Underlying', 'Type', 'Strike', 'Expiry', 
            'Qty', 'Entry', 'Current', 'P&L', 'Days Left', 'Action', 'id'
        ), show='headings', height=8)
        
        for col in options_tree['columns']:
            if col == 'id':
                options_tree.column(col, width=0, stretch=False)  # Hide id column
            else:
                options_tree.heading(col, text=col)
                options_tree.column(col, width=90, anchor='center')
        
        options_scroll = ttk.Scrollbar(options_frame, orient=tk.VERTICAL, command=options_tree.yview)
        options_tree.configure(yscrollcommand=options_scroll.set)
        
        options_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        options_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        
        self.options_tree = options_tree
        
        # Insights Card
        insights_card = Card(self.current_view, "Portfolio Insights & Recommendations", padding=20)
        insights_card.pack(fill=tk.X, padx=20, pady=10)
        
        self.insights_text = scrolledtext.ScrolledText(insights_card, 
                                                       bg=ModernTheme.COLORS['bg_input'],
                                                       fg=ModernTheme.COLORS['text_primary'],
                                                       font=ModernTheme.FONTS['body'],
                                                       height=8, wrap=tk.WORD)
        self.insights_text.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Load portfolio data asynchronously to prevent UI blocking
        self._update_status("Loading portfolio...", ModernTheme.COLORS['warning'])
        self._load_portfolio_data_async()
    
    def _load_portfolio_data_async(self):
        """Load portfolio data asynchronously"""
        def load_worker():
            try:
                # First, load positions without fetching prices (fast)
                stock_positions = self.portfolio.get_stock_positions()
                options_positions = self.portfolio.get_options_positions()
                
                # Build reverse lookup map for company names (optimize lookup)
                symbol_to_name = {}
                try:
                    # Get all stocks from SQLite
                    all_stocks = self.stock_lookup.get_all_stocks()
                    for stock in all_stocks:
                        symbol = stock.get('symbol')
                        name = stock.get('name')
                        if symbol and name and symbol not in symbol_to_name:
                            symbol_to_name[symbol] = name
                except Exception:
                    pass
                
                def update_ui_immediate():
                    # Clear summary frame
                    try:
                        # Get children list first to avoid issues if widgets are destroyed during iteration
                        children = list(self.portfolio_summary_frame.winfo_children())
                        for widget in children:
                            try:
                                widget.destroy()
                            except tk.TclError:
                                pass  # Widget already destroyed, skip
                    except (tk.TclError, AttributeError):
                        pass  # Frame doesn't exist or has been destroyed, continue anyway
                    
                    # Show loading message
                    try:
                        tk.Label(self.portfolio_summary_frame, 
                                text="Loading portfolio data...",
                                bg=self.portfolio_summary_frame['bg'],
                                fg=ModernTheme.COLORS['text_secondary'],
                                font=ModernTheme.FONTS['body']).pack(anchor='w')
                    except (tk.TclError, AttributeError):
                        return  # Frame was destroyed, exit early
                    
                    # Load stock positions immediately (without prices)
                    self.stocks_tree.delete(*self.stocks_tree.get_children())
                    for pos in stock_positions:
                        symbol = pos['symbol']
                        company_name = symbol_to_name.get(symbol) or SymbolValidator.get_display_name(symbol)
                        
                        if company_name and company_name != format_symbol_display(symbol):
                            display_name = f"{company_name} ({format_symbol_display(symbol)})"
                        else:
                            display_name = company_name or format_symbol_display(symbol)
                        
                        self.stocks_tree.insert("", tk.END, values=(
                            display_name,
                            pos['quantity'],
                            f"₹{pos['entry_price']:.2f}",
                            "Loading...",  # Will update with price later
                            f"₹{pos['cost_basis']:,.2f}",
                            "Loading...",  # Will update with value later
                            "Loading...",  # Will update with P&L later
                            "Loading...",  # Will update with P&L% later
                            "Delete",
                            pos['id']
                        ), tags=('neutral',))
                    
                    # Load options positions immediately
                    self.options_tree.delete(*self.options_tree.get_children())
                    for pos in options_positions:
                        expiry_date = pos.get('expiry_date', '')
                        days_left = self.portfolio._days_to_expiry(expiry_date) if expiry_date else 0
                        days_display = f"{days_left} days" if days_left > 0 else "EXPIRED"
                        
                        self.options_tree.insert("", tk.END, values=(
                            pos['strategy_name'] or 'Single',
                            pos['underlying_symbol'],
                            pos['option_type'],
                            pos['strike_price'],
                            expiry_date,
                            pos['quantity'],
                            f"₹{pos['entry_price']:.2f}",
                            "Loading...",  # Will update with price later
                            "Loading...",  # Will update with P&L later
                            days_display,
                            "Delete",
                            pos['id']
                        ))
                    
                    # Bind context menus
                    self.stocks_tree.bind('<Button-3>', lambda e: self._show_stock_context_menu(e))
                    self.options_tree.bind('<Button-3>', lambda e: self._show_options_context_menu(e))
                
                self._safe_ui_update(update_ui_immediate)
                
                # Now fetch prices and update in background (silently handle errors)
                try:
                    summary = self.portfolio.calculate_portfolio_value(self.data_loader)
                except Exception as e:
                    logger.error(f"Error calculating portfolio value: {e}")
                    # Create a basic summary without prices if calculation fails
                    stock_positions = self.portfolio.get_stock_positions()
                    options_positions = self.portfolio.get_options_positions()
                    total_cost = sum(p['cost_basis'] for p in stock_positions) + sum(p['cost_basis'] for p in options_positions)
                    summary = {
                        'total_cost': total_cost,
                        'total_value': total_cost,  # Use cost as fallback
                        'total_pnl': 0,
                        'total_pnl_percentage': 0,
                        'stock_count': len(stock_positions),
                        'options_count': len(options_positions),
                    }
                
                def update_ui_with_prices():
                    # Update summary
                    try:
                        # Get children list first to avoid issues if widgets are destroyed during iteration
                        children = list(self.portfolio_summary_frame.winfo_children())
                        for widget in children:
                            try:
                                widget.destroy()
                            except tk.TclError:
                                pass  # Widget already destroyed, skip
                    except (tk.TclError, AttributeError):
                        return  # Frame doesn't exist or has been destroyed, exit early
                    
                    # Check if frame still exists before creating new widgets
                    try:
                        summary_text = f"""
Total Cost: ₹{summary['total_cost']:,.2f}  |  Total Value: ₹{summary['total_value']:,.2f}
Total P&L: ₹{summary['total_pnl']:,.2f}  |  P&L %: {summary['total_pnl_percentage']:.2f}%
Stock Positions: {summary['stock_count']}  |  Options Positions: {summary['options_count']}
                        """
                        
                        tk.Label(self.portfolio_summary_frame, text=summary_text.strip(),
                                bg=self.portfolio_summary_frame['bg'],
                                fg=ModernTheme.COLORS['text_primary'],
                                font=ModernTheme.FONTS['body']).pack(anchor='w')
                    except (tk.TclError, AttributeError):
                        return  # Frame was destroyed, exit early
                    
                    # Update stock positions with prices
                    try:
                        stock_positions = self.portfolio.get_stock_positions()
                        for item_id in self.stocks_tree.get_children():
                            self.stocks_tree.delete(item_id)
                    except (tk.TclError, AttributeError):
                        return  # Tree widget was destroyed, exit early
                    
                    for pos in stock_positions:
                        try:
                            pnl_color = 'green' if (pos.get('pnl') or 0) >= 0 else 'red'
                            pnl_text = f"₹{pos.get('pnl', 0):,.2f}" if pos.get('pnl') is not None else "N/A"
                            pnl_pct_text = f"{pos.get('pnl_percentage', 0):.2f}%" if pos.get('pnl_percentage') is not None else "N/A"
                            
                            symbol = pos['symbol']
                            company_name = symbol_to_name.get(symbol) or SymbolValidator.get_display_name(symbol)
                            
                            if company_name and company_name != format_symbol_display(symbol):
                                display_name = f"{company_name} ({format_symbol_display(symbol)})"
                            else:
                                display_name = company_name or format_symbol_display(symbol)
                            
                            self.stocks_tree.insert("", tk.END, values=(
                                display_name,
                                pos['quantity'],
                                f"₹{pos['entry_price']:.2f}",
                                f"₹{pos.get('current_price', 'N/A')}" if pos.get('current_price') else "N/A",
                                f"₹{pos['cost_basis']:,.2f}",
                                f"₹{pos.get('current_value', 0):,.2f}" if pos.get('current_value') else "N/A",
                                pnl_text,
                                pnl_pct_text,
                                "Delete",
                                pos['id']
                            ), tags=(pnl_color,))
                        except (tk.TclError, AttributeError):
                            continue  # Tree widget was destroyed, skip this item
                    
                    # Update options positions with prices
                    try:
                        options_positions = self.portfolio.get_options_positions()
                        for item_id in self.options_tree.get_children():
                            self.options_tree.delete(item_id)
                    except (tk.TclError, AttributeError):
                        return  # Tree widget was destroyed, exit early
                    
                    for pos in options_positions:
                        try:
                            expiry_date = pos.get('expiry_date', '')
                            days_left = self.portfolio._days_to_expiry(expiry_date) if expiry_date else 0
                            pnl_text = f"₹{pos.get('pnl', 0):,.2f}" if pos.get('pnl') is not None else "N/A"
                            days_display = f"{days_left} days" if days_left > 0 else "EXPIRED"
                            
                            self.options_tree.insert("", tk.END, values=(
                                pos['strategy_name'] or 'Single',
                                pos['underlying_symbol'],
                                pos['option_type'],
                                pos['strike_price'],
                                expiry_date,
                                pos['quantity'],
                                f"₹{pos['entry_price']:.2f}",
                                f"₹{pos.get('current_price', 'N/A')}" if pos.get('current_price') else "N/A",
                                pnl_text,
                                days_display,
                                "Delete",
                                pos['id']
                            ))
                        except (tk.TclError, AttributeError):
                            continue  # Tree widget was destroyed, skip this item
                    
                    # Bind context menus
                    self.stocks_tree.bind('<Button-3>', lambda e: self._show_stock_context_menu(e))
                    self.options_tree.bind('<Button-3>', lambda e: self._show_options_context_menu(e))
                    
                    # Load insights in background
                    self._load_portfolio_insights()
                    
                    self._update_status("Ready", ModernTheme.COLORS['success'])
                
                self._safe_ui_update(update_ui_with_prices)
                
            except Exception as e:
                logger.error(f"Error loading portfolio data: {e}")
                self._safe_ui_update(self._update_status, "Error loading portfolio", ModernTheme.COLORS['error'])
        
        thread = threading.Thread(target=load_worker, daemon=True)
        thread.start()
        self._active_threads.add(thread)
        self._active_threads = {t for t in self._active_threads if t.is_alive()}
    
    def _load_portfolio_data(self):
        """Load and display portfolio data (kept for backward compatibility, now calls async version)"""
        self._load_portfolio_data_async()
    
    def _show_stock_context_menu(self, event):
        """Show right-click context menu for stock positions"""
        item = self.stocks_tree.identify_row(event.y)
        if not item:
            return
        
        self.stocks_tree.selection_set(item)
        position_id = self.stocks_tree.set(item, 'id')
        
        menu = tk.Menu(self.root, tearoff=0,
                      bg=ModernTheme.COLORS['bg_card'],
                      fg=ModernTheme.COLORS['text_primary'],
                      activebackground=ModernTheme.COLORS['bg_hover'],
                      activeforeground=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body'])
        
        menu.add_command(label="Edit Position", 
                        command=lambda: self._edit_stock_position(int(position_id)))
        menu.add_command(label="Update Price", 
                        command=lambda: self._update_stock_price(int(position_id)))
        menu.add_command(label="Delete Position", 
                        command=lambda: self._delete_stock_position(int(position_id)))
        menu.add_separator()
        menu.add_command(label="View Details", 
                        command=lambda: self._view_stock_details(int(position_id)))
        
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
    
    def _show_options_context_menu(self, event):
        """Show right-click context menu for options positions"""
        item = self.options_tree.identify_row(event.y)
        if not item:
            return
        
        self.options_tree.selection_set(item)
        position_id = self.options_tree.set(item, 'id')
        
        menu = tk.Menu(self.root, tearoff=0,
                      bg=ModernTheme.COLORS['bg_card'],
                      fg=ModernTheme.COLORS['text_primary'],
                      activebackground=ModernTheme.COLORS['bg_hover'],
                      activeforeground=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body'])
        
        menu.add_command(label="Edit Position", 
                        command=lambda: self._edit_options_position(int(position_id)))
        menu.add_command(label="Update Price", 
                        command=lambda: self._update_options_price(int(position_id)))
        menu.add_command(label="Delete Position", 
                        command=lambda: self._delete_options_position(int(position_id)))
        menu.add_separator()
        menu.add_command(label="View Details", 
                        command=lambda: self._view_options_details(int(position_id)))
        
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
    
    def _delete_stock_position(self, position_id):
        """Delete stock position"""
        if messagebox.askyesno("Confirm", "Delete this stock position?"):
            if self.portfolio.delete_stock_position(position_id):
                messagebox.showinfo("Success", "Position deleted!")
                self._load_portfolio_data()
    
    def _delete_options_position(self, position_id):
        """Delete options position"""
        if messagebox.askyesno("Confirm", "Delete this options position?"):
            if self.portfolio.delete_options_position(position_id):
                messagebox.showinfo("Success", "Position deleted!")
                self._load_portfolio_data()
    
    def _edit_stock_position(self, position_id):
        """Edit stock position"""
        positions = self.portfolio.get_stock_positions()
        position = next((p for p in positions if p['id'] == position_id), None)
        if not position:
            return
        
        dialog = tk.Toplevel(self.root)
        dialog.title("Edit Stock Position")
        dialog.geometry("500x400")
        dialog.configure(bg=ModernTheme.COLORS['bg_main'])
        dialog.transient(self.root)
        dialog.grab_set()
        
        # Symbol (read-only)
        tk.Label(dialog, text="Symbol:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        symbol_label = tk.Label(dialog, text=position['symbol'], 
                               bg=ModernTheme.COLORS['bg_input'],
                               fg=ModernTheme.COLORS['text_primary'],
                               font=ModernTheme.FONTS['body'], anchor='w', width=30)
        symbol_label.pack(pady=5)
        
        # Quantity
        tk.Label(dialog, text="Quantity:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        qty_var = tk.StringVar(value=str(position['quantity']))
        qty_entry = tk.Entry(dialog, textvariable=qty_var, width=30,
                           bg=ModernTheme.COLORS['bg_input'],
                           fg=ModernTheme.COLORS['text_primary'],
                           font=ModernTheme.FONTS['body'],
                           insertbackground=ModernTheme.COLORS['text_primary'])
        qty_entry.pack(pady=5)
        
        # Entry Price
        tk.Label(dialog, text="Entry Price (₹):", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        price_var = tk.StringVar(value=str(position['entry_price']))
        price_entry = tk.Entry(dialog, textvariable=price_var, width=30,
                             bg=ModernTheme.COLORS['bg_input'],
                             fg=ModernTheme.COLORS['text_primary'],
                             font=ModernTheme.FONTS['body'],
                             insertbackground=ModernTheme.COLORS['text_primary'])
        price_entry.pack(pady=5)
        
        # Entry Date
        tk.Label(dialog, text="Entry Date (YYYY-MM-DD):", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        date_var = tk.StringVar(value=position.get('entry_date', '').split('T')[0] if position.get('entry_date') else '')
        date_entry = tk.Entry(dialog, textvariable=date_var, width=30,
                            bg=ModernTheme.COLORS['bg_input'],
                            fg=ModernTheme.COLORS['text_primary'],
                            font=ModernTheme.FONTS['body'],
                            insertbackground=ModernTheme.COLORS['text_primary'])
        date_entry.pack(pady=5)
        
        # Notes
        tk.Label(dialog, text="Notes:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        notes_var = tk.StringVar(value=position.get('notes', ''))
        notes_entry = tk.Entry(dialog, textvariable=notes_var, width=30,
                             bg=ModernTheme.COLORS['bg_input'],
                             fg=ModernTheme.COLORS['text_primary'],
                             font=ModernTheme.FONTS['body'],
                             insertbackground=ModernTheme.COLORS['text_primary'])
        notes_entry.pack(pady=5)
        
        def save():
            try:
                quantity = int(qty_var.get())
                entry_price = float(price_var.get())
                entry_date = date_var.get().strip() or None
                notes = notes_var.get().strip()
                
                # Delete old and add new
                if self.portfolio.delete_stock_position(position_id):
                    if self.portfolio.add_stock_position(
                        position['symbol'], quantity, entry_price, entry_date, notes
                    ):
                        messagebox.showinfo("Success", "Position updated!")
                        dialog.destroy()
                        self._load_portfolio_data()
                    else:
                        messagebox.showerror("Error", "Failed to update position")
            except ValidationError as e:
                messagebox.showerror("Validation Error", f"Invalid input:\n{str(e)}")
            except ValueError:
                messagebox.showerror("Error", "Invalid input values. Please check your entries.")
            except Exception as e:
                logger.error(f"Error updating position: {e}", exc_info=True)
                messagebox.showerror("Error", f"Error: {str(e)}")
        
        btn_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        btn_frame.pack(pady=20)
        
        tk.Button(btn_frame, text="Save Changes", command=save,
                 bg=ModernTheme.COLORS['bg_primary'],
                 fg=ModernTheme.COLORS['text_primary'],
                 font=ModernTheme.FONTS['body'],
                 relief=tk.FLAT, padx=20, pady=5).pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="Cancel", command=dialog.destroy,
                 bg=ModernTheme.COLORS['bg_input'],
                 fg=ModernTheme.COLORS['text_primary'],
                 font=ModernTheme.FONTS['body'],
                 relief=tk.FLAT, padx=20, pady=5).pack(side=tk.LEFT, padx=5)
    
    def _edit_options_position(self, position_id):
        """Edit options position"""
        positions = self.portfolio.get_options_positions()
        position = next((p for p in positions if p['id'] == position_id), None)
        if not position:
            return
        
        # Show edit dialog (similar to add dialog but pre-filled)
        dialog = tk.Toplevel(self.root)
        dialog.title("Edit Options Position")
        dialog.geometry("600x700")
        dialog.configure(bg=ModernTheme.COLORS['bg_main'])
        dialog.transient(self.root)
        dialog.grab_set()
        
        # Underlying Symbol (read-only)
        tk.Label(dialog, text="Underlying Symbol:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        underlying_label = tk.Label(dialog, text=position['underlying_symbol'],
                                   bg=ModernTheme.COLORS['bg_input'],
                                   fg=ModernTheme.COLORS['text_primary'],
                                   font=ModernTheme.FONTS['body'], anchor='w', width=30)
        underlying_label.pack(pady=5)
        
        # Option Type
        tk.Label(dialog, text="Option Type:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        opt_type_var = tk.StringVar(value=position['option_type'])
        opt_type_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        opt_type_frame.pack(pady=5)
        
        tk.Radiobutton(opt_type_frame, text="Call (CE)", variable=opt_type_var, 
                      value="CE", bg=ModernTheme.COLORS['bg_main'],
                      fg=ModernTheme.COLORS['text_primary'],
                      selectcolor=ModernTheme.COLORS['bg_input'],
                      activebackground=ModernTheme.COLORS['bg_main'],
                      activeforeground=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=10)
        tk.Radiobutton(opt_type_frame, text="Put (PE)", variable=opt_type_var, 
                      value="PE", bg=ModernTheme.COLORS['bg_main'],
                      fg=ModernTheme.COLORS['text_primary'],
                      selectcolor=ModernTheme.COLORS['bg_input'],
                      activebackground=ModernTheme.COLORS['bg_main'],
                      activeforeground=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=10)
        
        # Strike Price
        tk.Label(dialog, text="Strike Price:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        strike_var = tk.StringVar(value=str(position['strike_price']))
        strike_entry = tk.Entry(dialog, textvariable=strike_var, width=30,
                              bg=ModernTheme.COLORS['bg_input'],
                              fg=ModernTheme.COLORS['text_primary'],
                              font=ModernTheme.FONTS['body'],
                              insertbackground=ModernTheme.COLORS['text_primary'])
        strike_entry.pack(pady=5)
        
        # Expiry Date
        tk.Label(dialog, text="Expiry Date (YYYY-MM-DD):", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        expiry_var = tk.StringVar(value=position['expiry_date'])
        expiry_entry = tk.Entry(dialog, textvariable=expiry_var, width=30,
                              bg=ModernTheme.COLORS['bg_input'],
                              fg=ModernTheme.COLORS['text_primary'],
                              font=ModernTheme.FONTS['body'],
                              insertbackground=ModernTheme.COLORS['text_primary'])
        expiry_entry.pack(pady=5)
        
        # Quantity
        tk.Label(dialog, text="Quantity:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        qty_var = tk.StringVar(value=str(position['quantity']))
        qty_entry = tk.Entry(dialog, textvariable=qty_var, width=30,
                           bg=ModernTheme.COLORS['bg_input'],
                           fg=ModernTheme.COLORS['text_primary'],
                           font=ModernTheme.FONTS['body'],
                           insertbackground=ModernTheme.COLORS['text_primary'])
        qty_entry.pack(pady=5)
        
        # Entry Price
        tk.Label(dialog, text="Entry Price (₹ per contract):", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        price_var = tk.StringVar(value=str(position['entry_price']))
        price_entry = tk.Entry(dialog, textvariable=price_var, width=30,
                             bg=ModernTheme.COLORS['bg_input'],
                             fg=ModernTheme.COLORS['text_primary'],
                             font=ModernTheme.FONTS['body'],
                             insertbackground=ModernTheme.COLORS['text_primary'])
        price_entry.pack(pady=5)
        
        # Strategy Name
        tk.Label(dialog, text="Strategy Name:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        strategy_var = tk.StringVar(value=position.get('strategy_name', ''))
        strategy_entry = tk.Entry(dialog, textvariable=strategy_var, width=30,
                                bg=ModernTheme.COLORS['bg_input'],
                                fg=ModernTheme.COLORS['text_primary'],
                                font=ModernTheme.FONTS['body'],
                                insertbackground=ModernTheme.COLORS['text_primary'])
        strategy_entry.pack(pady=5)
        
        # Leg Type
        tk.Label(dialog, text="Leg Type:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        leg_type_var = tk.StringVar(value=position.get('leg_type', 'single'))
        leg_type_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        leg_type_frame.pack(pady=5)
        
        tk.Radiobutton(leg_type_frame, text="Single", variable=leg_type_var, 
                      value="single", bg=ModernTheme.COLORS['bg_main'],
                      fg=ModernTheme.COLORS['text_primary'],
                      selectcolor=ModernTheme.COLORS['bg_input'],
                      activebackground=ModernTheme.COLORS['bg_main'],
                      activeforeground=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=5)
        tk.Radiobutton(leg_type_frame, text="Long", variable=leg_type_var, 
                      value="long", bg=ModernTheme.COLORS['bg_main'],
                      fg=ModernTheme.COLORS['text_primary'],
                      selectcolor=ModernTheme.COLORS['bg_input'],
                      activebackground=ModernTheme.COLORS['bg_main'],
                      activeforeground=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=5)
        tk.Radiobutton(leg_type_frame, text="Short", variable=leg_type_var, 
                      value="short", bg=ModernTheme.COLORS['bg_main'],
                      fg=ModernTheme.COLORS['text_primary'],
                      selectcolor=ModernTheme.COLORS['bg_input'],
                      activebackground=ModernTheme.COLORS['bg_main'],
                      activeforeground=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body']).pack(side=tk.LEFT, padx=5)
        
        # Notes
        tk.Label(dialog, text="Notes:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        notes_var = tk.StringVar(value=position.get('notes', ''))
        notes_entry = tk.Entry(dialog, textvariable=notes_var, width=30,
                             bg=ModernTheme.COLORS['bg_input'],
                             fg=ModernTheme.COLORS['text_primary'],
                             font=ModernTheme.FONTS['body'],
                             insertbackground=ModernTheme.COLORS['text_primary'])
        notes_entry.pack(pady=5)
        
        def save():
            try:
                opt_type = opt_type_var.get()
                strike = float(strike_var.get())
                expiry = expiry_var.get().strip()
                
                # Convert expiry date to YYYY-MM-DD format if needed
                expiry = self._normalize_expiry_date(expiry)
                if not expiry:
                    messagebox.showerror("Error", "Invalid expiry date format. Please use YYYY-MM-DD format (e.g., 2025-11-25)")
                    return
                
                quantity = int(qty_var.get())
                entry_price = float(price_var.get())
                strategy = strategy_var.get().strip() or ""
                leg_type = leg_type_var.get()
                notes = notes_var.get().strip()
                entry_date = position.get('entry_date', '').split('T')[0] if position.get('entry_date') else None
                
                # Delete old and add new
                if self.portfolio.delete_options_position(position_id):
                    if self.portfolio.add_options_position(
                        position['underlying_symbol'], opt_type, strike, expiry, quantity, entry_price,
                        leg_type, strategy, entry_date, notes
                    ):
                        messagebox.showinfo("Success", "Position updated!")
                        dialog.destroy()
                        self._load_portfolio_data()
                    else:
                        messagebox.showerror("Error", "Failed to update position")
            except ValidationError as e:
                messagebox.showerror("Validation Error", f"Invalid input:\n{str(e)}")
            except ValueError:
                messagebox.showerror("Error", "Invalid input values. Please check your entries.")
            except Exception as e:
                logger.error(f"Error updating position: {e}", exc_info=True)
                messagebox.showerror("Error", f"Error: {str(e)}")
        
        btn_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        btn_frame.pack(pady=20)
        
        tk.Button(btn_frame, text="Save Changes", command=save,
                 bg=ModernTheme.COLORS['bg_primary'],
                 fg=ModernTheme.COLORS['text_primary'],
                 font=ModernTheme.FONTS['body'],
                 relief=tk.FLAT, padx=20, pady=5).pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="Cancel", command=dialog.destroy,
                 bg=ModernTheme.COLORS['bg_input'],
                 fg=ModernTheme.COLORS['text_primary'],
                 font=ModernTheme.FONTS['body'],
                 relief=tk.FLAT, padx=20, pady=5).pack(side=tk.LEFT, padx=5)
    
    def _update_stock_price(self, position_id):
        """Update current price for stock position"""
        positions = self.portfolio.get_stock_positions()
        position = next((p for p in positions if p['id'] == position_id), None)
        if not position:
            return
        
        symbol = position['symbol']
        try:
            # Try to get price with better error handling
            current_price = self.data_loader.get_current_price(symbol)
            if current_price and current_price > 0:
                if self.portfolio.update_stock_price(symbol, current_price):
                    messagebox.showinfo("Success", f"Price updated to ₹{current_price:.2f}")
                    self._load_portfolio_data()
                else:
                    messagebox.showerror("Error", "Failed to update price in database")
            else:
                # Try to find the correct symbol if price fetch failed
                # Check if symbol needs .NS or .BO suffix
                test_symbols = [symbol]
                if not symbol.endswith('.NS') and not symbol.endswith('.BO'):
                    test_symbols = [symbol + '.NS', symbol + '.BO']
                elif symbol.endswith('.NS'):
                    test_symbols = [symbol, symbol.replace('.NS', '.BO')]
                
                price_found = False
                for test_symbol in test_symbols:
                    test_price = self.data_loader.get_current_price(test_symbol)
                    if test_price and test_price > 0:
                        # Update with correct symbol
                        if self.portfolio.update_stock_price(position['symbol'], test_price):
                            messagebox.showinfo("Success", f"Price updated to ₹{test_price:.2f} (using {test_symbol})")
                            self._load_portfolio_data()
                            price_found = True
                            break
                
                if not price_found:
                    messagebox.showerror("Error", 
                        f"Could not fetch current price for {symbol}.\n\n"
                        f"Possible reasons:\n"
                        f"- Stock symbol may be incorrect\n"
                        f"- Market may be closed\n"
                        f"- Stock may be delisted or suspended")
        except Exception as e:
            logger.error(f"Error updating price for {symbol}: {e}")
            messagebox.showerror("Error", f"Error updating price: {str(e)}")
    
    def _update_options_price(self, position_id):
        """Update current price for options position"""
        positions = self.portfolio.get_options_positions()
        position = next((p for p in positions if p['id'] == position_id), None)
        if not position:
            return
        
        # For options, we need to fetch option chain and find matching strike/expiry
        underlying = position['underlying_symbol']
        strike = position['strike_price']
        expiry = position['expiry_date']
        opt_type = position['option_type']
        
        # Normalize expiry date to YYYY-MM-DD format for comparison
        expiry_normalized = self._normalize_expiry_date(expiry)
        if not expiry_normalized:
            self._safe_ui_update(lambda: messagebox.showerror("Error", f"Invalid expiry date format: {expiry}"))
            return
        
        def fetch_price():
            try:
                option_data = self.data_loader.get_option_chain(underlying)
                if not option_data:
                    self._safe_ui_update(lambda: messagebox.showerror("Error", "Could not load option chain"))
                    return
                
                data = option_data.get('records', {}).get('data', [])
                current_price = 0
                
                for item in data:
                    # Get expiry date from option chain (NSE format: DD-MMM-YYYY)
                    item_expiry = item.get('expiryDate', '')
                    if not item_expiry:
                        continue
                    
                    # Normalize item expiry date to YYYY-MM-DD for comparison
                    item_expiry_normalized = self._normalize_expiry_date(item_expiry)
                    if not item_expiry_normalized:
                        continue
                    
                    # Compare normalized dates and strike prices
                    if (item.get('strikePrice') == strike and 
                        item_expiry_normalized == expiry_normalized):
                        option = item.get(opt_type, {})
                        if option:
                            current_price = option.get('lastPrice', 0) or option.get('bidPrice', 0) or 0
                            break
                
                def update_ui():
                    if current_price > 0:
                        if self.portfolio.update_options_price(position_id, current_price):
                            messagebox.showinfo("Success", f"Price updated to ₹{current_price:.2f}")
                            self._load_portfolio_data()
                        else:
                            messagebox.showerror("Error", "Failed to update price")
                    else:
                        messagebox.showerror("Error", "Could not find matching option in chain")
                
                self._safe_ui_update(update_ui)
            except Exception as e:
                err_msg = str(e)
                self._safe_ui_update(lambda: messagebox.showerror("Error", f"Error: {err_msg}"))
        
        threading.Thread(target=fetch_price, daemon=True).start()
        messagebox.showinfo("Updating", "Fetching current option price...")
    
    def _view_stock_details(self, position_id):
        """View detailed stock position information with insights and recommendations"""
        positions = self.portfolio.get_stock_positions()
        position = next((p for p in positions if p['id'] == position_id), None)
        if not position:
            return
        
        dialog = tk.Toplevel(self.root)
        dialog.title("Stock Position Details & Analysis")
        dialog.geometry("1200x850")
        dialog.configure(bg=ModernTheme.COLORS['bg_main'])
        dialog.transient(self.root)
        
        # Main container with scrollable canvas
        main_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Create canvas for scrolling
        canvas = tk.Canvas(main_frame, bg=ModernTheme.COLORS['bg_main'], highlightthickness=0)
        scrollbar = ttk.Scrollbar(main_frame, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg=ModernTheme.COLORS['bg_main'])
        
        def configure_scroll_region(event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
            # Update canvas window width to match canvas width
            canvas_width = canvas.winfo_width()
            if canvas_width > 1:
                canvas.itemconfig(canvas_window, width=canvas_width)
        
        def on_canvas_configure(event):
            canvas_width = event.width
            canvas.itemconfig(canvas_window, width=canvas_width)
        
        scrollable_frame.bind("<Configure>", configure_scroll_region)
        canvas.bind('<Configure>', on_canvas_configure)
        
        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        # Show basic details immediately
        pnl = position.get('pnl')
        pnl_pct = position.get('pnl_percentage')
        current_price = position.get('current_price')
        
        # Handle None values for pnl calculations
        if pnl is None:
            pnl = 0
        if pnl_pct is None:
            pnl_pct = 0
        
        # Calculate days held
        try:
            from datetime import datetime
            entry_date = datetime.fromisoformat(position.get('entry_date', '').replace('Z', '+00:00'))
            days_held = (datetime.now() - entry_date.replace(tzinfo=None)).days
        except (ValueError, AttributeError, TypeError, KeyError):
            days_held = 0
        
        # Handle None values safely
        current_value = position.get('current_value') or 0
        current_value_str = f"₹{current_value:,.2f}" if current_value else "N/A"
        
        # HEADER CARD
        header_card = Card(scrollable_frame, "", padding=20)
        header_card.pack(fill=tk.X, pady=(0, 15))
        
        symbol = position['symbol']
        company_name = self.stock_lookup.get_company_name(symbol) if hasattr(self, 'stock_lookup') else symbol
        
        header_title = tk.Label(header_card, text=company_name,
                               bg=header_card['bg'],
                               fg=ModernTheme.COLORS['text_primary'],
                               font=('Arial', 18, 'bold'))
        header_title.pack(anchor='w')
        
        header_symbol = tk.Label(header_card, text=symbol,
                                bg=header_card['bg'],
                                fg=ModernTheme.COLORS['text_secondary'],
                                font=ModernTheme.FONTS['body'])
        header_symbol.pack(anchor='w', pady=(5, 0))
        
        # P&L Badge
        pnl_color = ModernTheme.COLORS.get('success', '#44ff44') if pnl >= 0 else ModernTheme.COLORS.get('error', '#ff4444')
        pnl_badge = tk.Label(header_card, text=f"P&L: ₹{pnl:,.2f} ({pnl_pct:+.2f}%)",
                            bg=pnl_color,
                            fg=ModernTheme.COLORS['text_primary'],
                            font=('Arial', 12, 'bold'),
                            padx=15, pady=8)
        pnl_badge.pack(anchor='e', side=tk.RIGHT)
        
        # POSITION SUMMARY CARD
        summary_card = Card(scrollable_frame, "📊 POSITION SUMMARY", padding=20)
        summary_card.pack(fill=tk.X, pady=(0, 15))
        
        summary_grid = tk.Frame(summary_card, bg=summary_card['bg'])
        summary_grid.pack(fill=tk.X)
        
        # Entry Details
        entry_frame = tk.Frame(summary_grid, bg=summary_card['bg'], relief=tk.RIDGE, bd=1, padx=15, pady=10)
        entry_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
        tk.Label(entry_frame, text="Entry Price", bg=entry_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
        tk.Label(entry_frame, text=f"₹{position['entry_price']:.2f}", bg=entry_frame['bg'],
                fg=ModernTheme.COLORS['text_primary'], font=('Arial', 14, 'bold')).pack()
        tk.Label(entry_frame, text=f"Qty: {position['quantity']}", bg=entry_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack(pady=(5, 0))
        
        # Current Details
        current_frame = tk.Frame(summary_grid, bg=summary_card['bg'], relief=tk.RIDGE, bd=1, padx=15, pady=10)
        current_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
        tk.Label(current_frame, text="Current Price", bg=current_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
        tk.Label(current_frame, text=f"₹{current_price:.2f}" if current_price else "N/A", 
                bg=current_frame['bg'],
                fg=ModernTheme.COLORS['text_primary'], font=('Arial', 14, 'bold')).pack()
        tk.Label(current_frame, text=f"Days Held: {days_held}", bg=current_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack(pady=(5, 0))
        
        # Value Details
        value_frame = tk.Frame(summary_grid, bg=summary_card['bg'], relief=tk.RIDGE, bd=1, padx=15, pady=10)
        value_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tk.Label(value_frame, text="Current Value", bg=value_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
        tk.Label(value_frame, text=current_value_str, bg=value_frame['bg'],
                fg=ModernTheme.COLORS['text_primary'], font=('Arial', 14, 'bold')).pack()
        tk.Label(value_frame, text=f"Cost: ₹{position['cost_basis']:,.2f}", bg=value_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack(pady=(5, 0))
        
        # Create container for dynamic content
        content_container = tk.Frame(scrollable_frame, bg=ModernTheme.COLORS['bg_main'])
        content_container.pack(fill=tk.BOTH, expand=True)
        
        # Loading indicator
        loading_label = tk.Label(content_container, text="⏳ Loading detailed analysis and recommendations...",
                                bg=ModernTheme.COLORS['bg_main'],
                                fg=ModernTheme.COLORS['text_secondary'],
                                font=ModernTheme.FONTS['body'])
        loading_label.pack(pady=20)
        
        # Load detailed analysis in background
        def load_analysis():
            try:
                symbol = position['symbol']
                
                # Get technical analysis
                df = self.data_loader.get_ohlcv(symbol, period="1y")
                if df.empty or len(df) < 50:
                    raise Exception("Insufficient data for analysis")
                
                current_price = self.data_loader.get_current_price(symbol) or position.get('current_price', 0)
                if current_price == 0:
                    raise Exception("Could not fetch current price")
                
                # Generate technical signals
                try:
                    tech_sigs = self.tech_signals.analyze(df)
                    if not tech_sigs:
                        tech_sigs = {}
                except Exception as e:
                    logger.warning(f"Error analyzing technical signals for {symbol}: {e}")
                    tech_sigs = {}
                
                try:
                    tech_result = self.scoring.compute_technical_score(tech_sigs)
                    # Handle case where result might be a tuple or single value
                    if isinstance(tech_result, tuple):
                        tech_score, tech_reasons = tech_result
                    else:
                        tech_score = tech_result
                        tech_reasons = []
                    
                    # Ensure tech_score is a number
                    if not isinstance(tech_score, (int, float)):
                        tech_score = 0
                except Exception as e:
                    logger.warning(f"Error computing technical score for {symbol}: {e}")
                    tech_score = 0
                    tech_reasons = []
                
                # Get options signals if available
                try:
                    option_data = self.data_loader.get_option_chain(symbol)
                    if option_data:
                        options_sigs = self.options_signals.analyze(option_data, current_price)
                        if not options_sigs:
                            options_sigs = {}
                    else:
                        options_sigs = {}
                except Exception as e:
                    logger.debug(f"Error getting options data for {symbol}: {e}")
                    options_sigs = {}
                
                try:
                    if options_sigs:
                        options_result = self.scoring.compute_options_score(options_sigs)
                        # Handle case where result might be a tuple or single value
                        if isinstance(options_result, tuple):
                            options_score, options_reasons = options_result
                        else:
                            options_score = options_result
                            options_reasons = []
                    else:
                        options_score = 0
                        options_reasons = []
                    
                    # Ensure options_score is a number
                    if not isinstance(options_score, (int, float)):
                        options_score = 0
                except Exception as e:
                    logger.warning(f"Error computing options score for {symbol}: {e}")
                    options_score = 0
                    options_reasons = []
                
                composite_score = self.scoring.compute_composite_score(tech_score, options_score, 0)
                
                # Ensure composite_score is a number
                if not isinstance(composite_score, (int, float)):
                    composite_score = 0
                
                # Generate recommendations
                recommendations = self._generate_position_recommendations(
                    position, current_price, tech_score, options_score, composite_score,
                    tech_sigs, tech_reasons, options_reasons, days_held, df
                )
                
                # Update UI in main thread
                def update_ui():
                    try:
                        if not content_container.winfo_exists():
                            return
                        
                        # Remove loading indicator
                        for widget in content_container.winfo_children():
                            if isinstance(widget, tk.Label) and "Loading" in widget.cget('text'):
                                widget.destroy()
                        
                        # Display structured analysis
                        self._display_position_analysis_structured(
                            content_container, position, current_price, tech_sigs, tech_score,
                            tech_reasons, options_score, options_reasons, composite_score,
                            recommendations, days_held
                        )
                    except Exception as e:
                        logger.error(f"Error updating position details: {e}")
                        try:
                            if content_container.winfo_exists():
                                error_label = tk.Label(content_container,
                                                      text=f"⚠️ Error displaying analysis: {str(e)}",
                                                      bg=ModernTheme.COLORS['bg_main'],
                                                      fg=ModernTheme.COLORS.get('error', '#ff4444'),
                                                      font=ModernTheme.FONTS['body'])
                                error_label.pack(pady=10)
                        except:
                            pass
                
                self._safe_ui_update(update_ui)
            except Exception as e:
                logger.error(f"Error loading position analysis: {e}")
                def show_error():
                    try:
                        if content_container.winfo_exists():
                            # Remove loading indicator
                            for widget in content_container.winfo_children():
                                if isinstance(widget, tk.Label) and "Loading" in widget.cget('text'):
                                    widget.destroy()
                            
                            error_label = tk.Label(content_container,
                                                  text=f"⚠️ Error loading analysis: {str(e)}",
                                                  bg=ModernTheme.COLORS['bg_main'],
                                                  fg=ModernTheme.COLORS.get('error', '#ff4444'),
                                                  font=ModernTheme.FONTS['body'])
                            error_label.pack(pady=10)
                    except:
                        pass
                self._safe_ui_update(show_error)
        
        threading.Thread(target=load_analysis, daemon=True).start()
        
        tk.Button(dialog, text="Close", command=dialog.destroy,
                 bg=ModernTheme.COLORS['bg_primary'],
                 fg=ModernTheme.COLORS['text_primary'],
                 font=ModernTheme.FONTS['body'],
                 relief=tk.FLAT, padx=20, pady=5).pack(pady=10)
    
    def _generate_position_recommendations(self, position, current_price, tech_score, 
                                          options_score, composite_score, tech_sigs,
                                          tech_reasons, options_reasons, days_held, df):
        """Generate actionable recommendations for the position"""
        pnl = position.get('pnl', 0)
        pnl_pct = position.get('pnl_percentage', 0)
        quantity = position['quantity']
        
        # Ensure all values are numbers, not tuples or None
        if not isinstance(pnl, (int, float)) or pnl is None:
            pnl = 0
        if not isinstance(pnl_pct, (int, float)) or pnl_pct is None:
            pnl_pct = 0
        if not isinstance(tech_score, (int, float)) or tech_score is None:
            tech_score = 0
        if not isinstance(options_score, (int, float)) or options_score is None:
            options_score = 0
        if not isinstance(composite_score, (int, float)) or composite_score is None:
            composite_score = 0
        if not isinstance(days_held, (int, float)) or days_held is None:
            days_held = 0
        
        recommendations = {
            'primary_action': 'HOLD',
            'confidence': 'MEDIUM',
            'actions': [],
            'reasons': [],
            'risk_level': 'MEDIUM',
            'target_price': None,
            'stop_loss': None,
            'suggested_actions': []
        }
        
        # Risk assessment
        if abs(pnl_pct) > 10:
            recommendations['risk_level'] = 'HIGH'
        elif abs(pnl_pct) > 5:
            recommendations['risk_level'] = 'MEDIUM'
        else:
            recommendations['risk_level'] = 'LOW'
        
        # Generate recommendations based on multiple factors
        reasons = []
        actions = []
        
        # Factor 1: P&L Performance
        if pnl_pct < -10:
            recommendations['primary_action'] = 'CONSIDER_EXIT'
            reasons.append(f"Position is down {abs(pnl_pct):.2f}%, indicating significant loss")
            actions.append("Consider setting a stop-loss or partial exit to limit further losses")
            recommendations['confidence'] = 'HIGH'
        elif pnl_pct < -5:
            recommendations['primary_action'] = 'MONITOR_CLOSELY'
            reasons.append(f"Position is down {abs(pnl_pct):.2f}%, monitor for reversal or exit signals")
            actions.append("Set a stop-loss at entry price or 5% below current price")
            recommendations['confidence'] = 'MEDIUM'
        elif pnl_pct > 15:
            recommendations['primary_action'] = 'CONSIDER_PARTIAL_PROFIT'
            reasons.append(f"Position is up {pnl_pct:.2f}%, consider taking partial profits")
            actions.append("Consider selling 25-50% to lock in profits while letting winners run")
            recommendations['confidence'] = 'MEDIUM'
        elif pnl_pct > 8:
            recommendations['primary_action'] = 'HOLD_WITH_TRAILING_STOP'
            reasons.append(f"Position is up {pnl_pct:.2f}%, protect profits with trailing stop")
            actions.append("Set trailing stop-loss 5-7% below current price to protect gains")
            recommendations['confidence'] = 'MEDIUM'
        
        # Factor 2: Technical Analysis
        if tech_score > 50:
            if pnl_pct < 0:
                reasons.append("Strong technical signals suggest potential recovery - consider holding")
                actions.append("If fundamentals are intact, consider averaging down on pullbacks")
            else:
                reasons.append("Strong technical momentum supports continued holding")
                actions.append("Consider adding to position on any pullbacks to support levels")
        elif tech_score < -50:
            if pnl_pct > 0:
                reasons.append("Weak technical signals despite profit - consider taking profits")
                actions.append("Consider partial exit to protect gains as momentum weakens")
            else:
                recommendations['primary_action'] = 'CONSIDER_EXIT'
                reasons.append("Weak technical signals suggest further downside risk")
                actions.append("Consider exiting or setting tight stop-loss to limit losses")
                recommendations['confidence'] = 'HIGH'
        
        # Factor 3: Time Held
        if days_held < 5:
            reasons.append("Position is very recent - allow time for thesis to play out")
            actions.append("Avoid making hasty decisions, monitor for 1-2 weeks")
        elif days_held > 90 and pnl_pct < 0:
            reasons.append("Position held for 3+ months with losses - review original thesis")
            actions.append("Re-evaluate investment thesis and consider exit if fundamentals changed")
        elif days_held > 180 and pnl_pct > 0:
            reasons.append("Long-term holding with profits - consider tax-efficient exit strategy")
            actions.append("Consider partial exit to realize gains while maintaining exposure")
        
        # Factor 4: Options Flow (if available)
        if options_score > 30:
            reasons.append("Positive options flow suggests institutional interest")
            actions.append("Options activity supports holding - monitor for continuation signals")
        elif options_score < -30:
            reasons.append("Negative options flow suggests bearish sentiment")
            actions.append("Consider defensive positioning or reducing exposure")
        
        # Calculate suggested stop-loss and targets using ATR from DataFrame
        try:
            import pandas_ta as ta
            if df is not None and not df.empty and len(df) >= 14:
                # Calculate ATR (14-period) from DataFrame
                atr_data = ta.atr(df['High'], df['Low'], df['Close'], length=14)
                if not atr_data.empty and not pd.isna(atr_data.iloc[-1]):
                    atr = float(atr_data.iloc[-1])
                    # Stop loss: 2x ATR below current price for longs
                    recommendations['stop_loss'] = max(0, current_price - (2 * atr))
                    # Target: 3x ATR above current price
                    recommendations['target_price'] = current_price + (3 * atr)
                else:
                    # Fallback: 5% stop, 10% target
                    recommendations['stop_loss'] = current_price * 0.95
                    recommendations['target_price'] = current_price * 1.10
            else:
                # Fallback: 5% stop, 10% target
                recommendations['stop_loss'] = current_price * 0.95
                recommendations['target_price'] = current_price * 1.10
        except Exception as e:
            logger.debug(f"Error calculating ATR for stop-loss/target: {e}")
            # Fallback: 5% stop, 10% target
            recommendations['stop_loss'] = current_price * 0.95
            recommendations['target_price'] = current_price * 1.10
        
        # Suggested actions based on primary recommendation
        if recommendations['primary_action'] == 'CONSIDER_EXIT':
            recommendations['suggested_actions'] = [
                f"Exit {quantity} shares at market price",
                f"Set stop-loss at ₹{recommendations['stop_loss']:.2f}",
                "Review and learn from this trade"
            ]
        elif recommendations['primary_action'] == 'CONSIDER_PARTIAL_PROFIT':
            partial_qty = max(1, quantity // 3)
            recommendations['suggested_actions'] = [
                f"Sell {partial_qty} shares to lock in {pnl_pct * partial_qty / quantity:.2f}% profit",
                f"Set trailing stop at ₹{recommendations['stop_loss']:.2f}",
                f"Keep remaining {quantity - partial_qty} shares with target ₹{recommendations['target_price']:.2f}"
            ]
        elif recommendations['primary_action'] == 'HOLD_WITH_TRAILING_STOP':
            recommendations['suggested_actions'] = [
                f"Set trailing stop-loss at ₹{recommendations['stop_loss']:.2f}",
                f"Target price: ₹{recommendations['target_price']:.2f}",
                "Monitor technical indicators for exit signals"
            ]
        else:
            recommendations['suggested_actions'] = [
                f"Set stop-loss at ₹{recommendations['stop_loss']:.2f}",
                f"Target price: ₹{recommendations['target_price']:.2f}",
                "Continue monitoring position and market conditions"
            ]
        
        recommendations['reasons'] = reasons
        recommendations['actions'] = actions
        
        return recommendations
    
    def _build_position_analysis(self, position, current_price, tech_sigs, tech_score,
                                 tech_reasons, options_score, options_reasons, composite_score,
                                 recommendations, days_held, df):
        """Build comprehensive position analysis text"""
        pnl = position.get('pnl')
        pnl_pct = position.get('pnl_percentage')
        entry_price = position['entry_price']
        
        # Handle None values
        if pnl is None:
            pnl = 0
        if pnl_pct is None:
            pnl_pct = 0
        
        # Format action emoji
        action_emoji = {
            'CONSIDER_EXIT': '⚠️',
            'CONSIDER_PARTIAL_PROFIT': '💰',
            'HOLD_WITH_TRAILING_STOP': '📈',
            'MONITOR_CLOSELY': '👀',
            'HOLD': '📊'
        }
        emoji = action_emoji.get(recommendations['primary_action'], '📊')
        
        # Build analysis text
        analysis = f"""
STOCK POSITION DETAILS & ANALYSIS
{'=' * 70}

POSITION SUMMARY
{'=' * 70}
Symbol: {position['symbol']}
Quantity: {position['quantity']}
Entry Price: ₹{entry_price:.2f}
Current Price: ₹{current_price:.2f}
Price Change: {((current_price - entry_price) / entry_price * 100):+.2f}%
Days Held: {days_held} days

COST BASIS & PERFORMANCE
{'=' * 70}
Total Cost: ₹{position['cost_basis']:,.2f}
Current Value: {f"₹{position.get('current_value', 0):,.2f}" if position.get('current_value') else "N/A"}
P&L: {f"₹{pnl:,.2f} ({pnl_pct:+.2f}%)" if pnl is not None else "N/A"}

{emoji} PRIMARY RECOMMENDATION: {recommendations['primary_action'].replace('_', ' ').title()}
Confidence: {recommendations['confidence']} | Risk Level: {recommendations['risk_level']}

TECHNICAL ANALYSIS
{'=' * 70}
Technical Score: {tech_score:.0f}/100
Composite Score: {composite_score:.0f}/100
Options Flow Score: {options_score:.0f}/100

Key Technical Indicators:
"""
        
        # Add technical indicators
        if tech_sigs.get('rsi'):
            rsi = tech_sigs['rsi']
            rsi_status = "Overbought" if rsi > 70 else "Oversold" if rsi < 30 else "Neutral"
            analysis += f"  • RSI: {rsi:.1f} ({rsi_status})\n"
        
        if tech_sigs.get('macd_signal'):
            macd_sig = tech_sigs['macd_signal']
            analysis += f"  • MACD: {'Bullish' if macd_sig == 'BUY' else 'Bearish' if macd_sig == 'SELL' else 'Neutral'}\n"
        
        if tech_sigs.get('trend'):
            analysis += f"  • Trend: {tech_sigs['trend']}\n"
        
        if tech_sigs.get('support_level'):
            analysis += f"  • Support: ₹{tech_sigs['support_level']:.2f}\n"
        
        if tech_sigs.get('resistance_level'):
            analysis += f"  • Resistance: ₹{tech_sigs['resistance_level']:.2f}\n"
        
        if tech_sigs.get('atr'):
            analysis += f"  • ATR (Volatility): ₹{tech_sigs['atr']:.2f}\n"
        
        # Add technical reasons
        if tech_reasons:
            analysis += f"\nTechnical Analysis Insights:\n"
            for reason in tech_reasons[:3]:  # Top 3 reasons
                analysis += f"  • {reason}\n"
        
        # Add options insights
        if options_reasons:
            analysis += f"\nOptions Flow Insights:\n"
            for reason in options_reasons[:2]:  # Top 2 reasons
                analysis += f"  • {reason}\n"
        
        # Recommendations section
        analysis += f"""
RECOMMENDATIONS & ACTIONS
{'=' * 70}
"""
        
        if recommendations['reasons']:
            analysis += "Why this recommendation?\n"
            for i, reason in enumerate(recommendations['reasons'], 1):
                analysis += f"  {i}. {reason}\n"
            analysis += "\n"
        
        if recommendations['actions']:
            analysis += "What to do:\n"
            for i, action in enumerate(recommendations['actions'], 1):
                analysis += f"  {i}. {action}\n"
            analysis += "\n"
        
        # Suggested actions
        if recommendations['suggested_actions']:
            analysis += "Suggested Actions:\n"
            for i, action in enumerate(recommendations['suggested_actions'], 1):
                analysis += f"  {i}. {action}\n"
            analysis += "\n"
        
        # Risk management
        stop_loss_pct = ((recommendations['stop_loss'] - current_price) / current_price * 100) if current_price > 0 else 0
        target_pct = ((recommendations['target_price'] - current_price) / current_price * 100) if current_price > 0 else 0
        risk_amount = current_price - recommendations['stop_loss']
        reward_amount = recommendations['target_price'] - current_price
        risk_reward = (reward_amount / risk_amount) if risk_amount > 0 else 0
        
        analysis += f"""
RISK MANAGEMENT
{'=' * 70}
Suggested Stop-Loss: ₹{recommendations['stop_loss']:.2f} ({stop_loss_pct:.2f}% from current)
Target Price: ₹{recommendations['target_price']:.2f} ({target_pct:.2f}% from current)
Risk-Reward Ratio: 1:{risk_reward:.2f}

Risk Level: {recommendations['risk_level']}
"""
        
        # Position notes
        if position.get('notes'):
            analysis += f"""
NOTES
{'=' * 70}
{position.get('notes')}
"""
        
        analysis += f"""
{'=' * 70}
Last Updated: {position.get('last_updated', 'N/A')}
Analysis Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
        
        return analysis
    
    def _display_position_analysis_structured(self, container, position, current_price, tech_sigs,
                                             tech_score, tech_reasons, options_score, options_reasons,
                                             composite_score, recommendations, days_held):
        """Display position analysis in a structured, user-friendly card layout"""
        try:
            # RECOMMENDATION CARD - Most Important
            rec_card = Card(container, "🎯 RECOMMENDATION", padding=20)
            rec_card.pack(fill=tk.X, pady=(0, 15))
            
            action = recommendations['primary_action'].replace('_', ' ').title()
            action_emoji = {
                'Consider Exit': '🔴',
                'Consider Partial Profit': '💰',
                'Hold With Trailing Stop': '📈',
                'Monitor Closely': '👀',
                'Hold': '🟢'
            }
            emoji = action_emoji.get(action, '📊')
            
            action_frame = tk.Frame(rec_card, bg=rec_card['bg'])
            action_frame.pack(fill=tk.X, pady=(0, 15))
            
            tk.Label(action_frame, text=f"{emoji} {action}",
                    bg=rec_card['bg'],
                    fg=ModernTheme.COLORS['text_primary'],
                    font=('Arial', 16, 'bold')).pack(side=tk.LEFT)
            
            tk.Label(action_frame, text=f"Confidence: {recommendations['confidence']} | Risk: {recommendations['risk_level']}",
                    bg=rec_card['bg'],
                    fg=ModernTheme.COLORS['text_secondary'],
                    font=ModernTheme.FONTS['body']).pack(side=tk.RIGHT)
            
            # Stop Loss and Target
            risk_frame = tk.Frame(rec_card, bg=rec_card['bg'])
            risk_frame.pack(fill=tk.X, pady=(10, 0))
            
            # Stop Loss
            sl_frame = tk.Frame(risk_frame, bg=ModernTheme.COLORS['bg_card'], relief=tk.RAISED, bd=2)
            sl_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
            
            tk.Label(sl_frame, text="⚠️ STOP LOSS",
                    bg=ModernTheme.COLORS.get('error', '#ff4444'),
                    fg=ModernTheme.COLORS['text_primary'],
                    font=('Arial', 11, 'bold'),
                    pady=8).pack(fill=tk.X)
            
            if recommendations.get('stop_loss'):
                stop_loss = recommendations['stop_loss']
                stop_loss_pct = abs((stop_loss - current_price) / current_price * 100) if current_price > 0 else 0
                tk.Label(sl_frame, text=f"₹{stop_loss:.2f}",
                        bg=sl_frame['bg'],
                        fg=ModernTheme.COLORS['text_primary'],
                        font=('Arial', 14, 'bold'),
                        pady=8).pack()
                tk.Label(sl_frame, text=f"({stop_loss_pct:.2f}% from current)",
                        bg=sl_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'],
                        font=ModernTheme.FONTS['small']).pack(pady=(0, 8))
            
            # Target
            target_frame = tk.Frame(risk_frame, bg=ModernTheme.COLORS['bg_card'], relief=tk.RAISED, bd=2)
            target_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
            
            tk.Label(target_frame, text="🎯 TARGET",
                    bg=ModernTheme.COLORS.get('success', '#44ff44'),
                    fg=ModernTheme.COLORS['text_primary'],
                    font=('Arial', 11, 'bold'),
                    pady=8).pack(fill=tk.X)
            
            if recommendations.get('target_price'):
                target = recommendations['target_price']
                target_pct = abs((target - current_price) / current_price * 100) if current_price > 0 else 0
                tk.Label(target_frame, text=f"₹{target:.2f}",
                        bg=target_frame['bg'],
                        fg=ModernTheme.COLORS['text_primary'],
                        font=('Arial', 14, 'bold'),
                        pady=8).pack()
                tk.Label(target_frame, text=f"({target_pct:.2f}% from current)",
                        bg=target_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'],
                        font=ModernTheme.FONTS['small']).pack(pady=(0, 8))
            
            # Suggested Actions
            if recommendations.get('suggested_actions'):
                actions_text = "\n".join(f"• {action}" for action in recommendations['suggested_actions'])
                tk.Label(rec_card, text=actions_text,
                        bg=rec_card['bg'],
                        fg=ModernTheme.COLORS['text_primary'],
                        font=ModernTheme.FONTS['body'],
                        justify=tk.LEFT,
                        anchor='w').pack(fill=tk.X, pady=(15, 0))
            
            # SCORES CARD
            scores_card = Card(container, "📊 SCORES", padding=20)
            scores_card.pack(fill=tk.X, pady=(0, 15))
            
            scores_grid = tk.Frame(scores_card, bg=scores_card['bg'])
            scores_grid.pack(fill=tk.X)
            
            # Technical Score
            tech_frame = tk.Frame(scores_grid, bg=scores_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=10)
            tech_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
            tk.Label(tech_frame, text="Technical", bg=tech_frame['bg'],
                    fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
            tk.Label(tech_frame, text=f"{tech_score:.1f}", bg=tech_frame['bg'],
                    fg=ModernTheme.COLORS['text_primary'], font=('Arial', 14, 'bold')).pack()
            
            # Options Score
            opt_frame = tk.Frame(scores_grid, bg=scores_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=10)
            opt_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
            tk.Label(opt_frame, text="Options", bg=opt_frame['bg'],
                    fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
            tk.Label(opt_frame, text=f"{options_score:.1f}", bg=opt_frame['bg'],
                    fg=ModernTheme.COLORS['text_primary'], font=('Arial', 14, 'bold')).pack()
            
            # Composite Score
            comp_frame = tk.Frame(scores_grid, bg=scores_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=10)
            comp_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            tk.Label(comp_frame, text="Composite", bg=comp_frame['bg'],
                    fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
            tk.Label(comp_frame, text=f"{composite_score:.1f}", bg=comp_frame['bg'],
                    fg=ModernTheme.COLORS['text_primary'], font=('Arial', 16, 'bold')).pack()
            
            # TECHNICAL INDICATORS CARD
            if tech_sigs:
                tech_card = Card(container, "📈 TECHNICAL INDICATORS", padding=15)
                tech_card.pack(fill=tk.X, pady=(0, 15))
                
                tech_grid = tk.Frame(tech_card, bg=tech_card['bg'])
                tech_grid.pack(fill=tk.X)
                
                # RSI
                if tech_sigs.get('rsi') is not None:
                    rsi = tech_sigs['rsi']
                    rsi_frame = tk.Frame(tech_grid, bg=tech_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
                    rsi_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
                    tk.Label(rsi_frame, text="RSI", bg=rsi_frame['bg'],
                            fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                    tk.Label(rsi_frame, text=f"{rsi:.1f}", bg=rsi_frame['bg'],
                            fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
                    status = "Overbought" if rsi > 70 else "Oversold" if rsi < 30 else "Neutral"
                    tk.Label(rsi_frame, text=status, bg=rsi_frame['bg'],
                            fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                
                # MACD
                if tech_sigs.get('macd_signal'):
                    macd_frame = tk.Frame(tech_grid, bg=tech_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
                    macd_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
                    tk.Label(macd_frame, text="MACD", bg=macd_frame['bg'],
                            fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                    macd_sig = tech_sigs['macd_signal']
                    macd_text = 'Bullish' if macd_sig == 'BUY' else 'Bearish' if macd_sig == 'SELL' else 'Neutral'
                    tk.Label(macd_frame, text=macd_text, bg=macd_frame['bg'],
                            fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
            
            # REASONS CARD
            if recommendations.get('reasons'):
                reasons_card = Card(container, "💡 ANALYSIS REASONS", padding=15)
                reasons_card.pack(fill=tk.X, pady=(0, 15))
                
                reasons_text = "\n".join(f"• {reason}" for reason in recommendations['reasons'])
                reasons_label = tk.Label(reasons_card, text=reasons_text,
                                        bg=reasons_card['bg'],
                                        fg=ModernTheme.COLORS['text_primary'],
                                        font=ModernTheme.FONTS['body'],
                                        justify=tk.LEFT,
                                        anchor='w')
                reasons_label.pack(fill=tk.X)
            
            # NOTES CARD
            if position.get('notes'):
                notes_card = Card(container, "📝 NOTES", padding=15)
                notes_card.pack(fill=tk.X, pady=(0, 15))
                
                notes_text = scrolledtext.ScrolledText(notes_card, height=4,
                                                      bg=notes_card['bg'],
                                                      fg=ModernTheme.COLORS['text_primary'],
                                                      font=ModernTheme.FONTS['body'],
                                                      wrap=tk.WORD, relief=tk.FLAT)
                notes_text.insert('1.0', position.get('notes', ''))
                notes_text.config(state=tk.DISABLED)
                notes_text.pack(fill=tk.BOTH, expand=True)
            
        except Exception as e:
            logger.error(f"Error in _display_position_analysis_structured: {e}", exc_info=True)
            try:
                if container.winfo_exists():
                    error_label = tk.Label(container,
                                          text=f"⚠️ Error displaying analysis: {str(e)}",
                                          bg=ModernTheme.COLORS['bg_main'],
                                          fg=ModernTheme.COLORS.get('error', '#ff4444'),
                                          font=ModernTheme.FONTS['body'])
                    error_label.pack(pady=10)
            except tk.TclError:
                pass
    
    def _view_options_details(self, position_id):
        """View detailed options position information with insights and recommendations"""
        positions = self.portfolio.get_options_positions()
        position = next((p for p in positions if p['id'] == position_id), None)
        if not position:
            return
        
        dialog = tk.Toplevel(self.root)
        dialog.title("Options Position Details & Analysis")
        dialog.geometry("1200x850")
        dialog.configure(bg=ModernTheme.COLORS['bg_main'])
        dialog.transient(self.root)
        
        # Main container with scrollable canvas
        main_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        main_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
        
        # Create canvas for scrolling
        canvas = tk.Canvas(main_frame, bg=ModernTheme.COLORS['bg_main'], highlightthickness=0)
        scrollbar = ttk.Scrollbar(main_frame, orient="vertical", command=canvas.yview)
        scrollable_frame = tk.Frame(canvas, bg=ModernTheme.COLORS['bg_main'])
        
        def configure_scroll_region(event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))
            # Update canvas window width to match canvas width
            canvas_width = canvas.winfo_width()
            if canvas_width > 1:
                canvas.itemconfig(canvas_window, width=canvas_width)
        
        def on_canvas_configure(event):
            canvas_width = event.width
            canvas.itemconfig(canvas_window, width=canvas_width)
        
        scrollable_frame.bind("<Configure>", configure_scroll_region)
        canvas.bind('<Configure>', on_canvas_configure)
        
        canvas_window = canvas.create_window((0, 0), window=scrollable_frame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        
        # Show basic details immediately
        days_to_expiry = self.portfolio._days_to_expiry(position['expiry_date'])
        pnl = position.get('pnl', 0)
        pnl_pct = position.get('pnl_percentage', 0)
        current_price = position.get('current_price', 0)
        
        # HEADER CARD
        header_card = Card(scrollable_frame, "", padding=20)
        header_card.pack(fill=tk.X, pady=(0, 15))
        
        underlying = position['underlying_symbol']
        opt_type = position['option_type']
        strike = position['strike_price']
        
        header_title = tk.Label(header_card, text=f"{underlying} {opt_type} @ ₹{strike:.2f}",
                               bg=header_card['bg'],
                               fg=ModernTheme.COLORS['text_primary'],
                               font=('Arial', 18, 'bold'))
        header_title.pack(anchor='w')
        
        header_subtitle = tk.Label(header_card, text=f"Expiry: {position['expiry_date']} | Days Left: {days_to_expiry}",
                                  bg=header_card['bg'],
                                  fg=ModernTheme.COLORS['text_secondary'],
                                  font=ModernTheme.FONTS['body'])
        header_subtitle.pack(anchor='w', pady=(5, 0))
        
        # P&L Badge
        pnl_color = ModernTheme.COLORS.get('success', '#44ff44') if pnl >= 0 else ModernTheme.COLORS.get('error', '#ff4444')
        pnl_badge = tk.Label(header_card, text=f"P&L: ₹{pnl:,.2f} ({pnl_pct:+.2f}%)",
                            bg=pnl_color,
                            fg=ModernTheme.COLORS['text_primary'],
                            font=('Arial', 12, 'bold'),
                            padx=15, pady=8)
        pnl_badge.pack(anchor='e', side=tk.RIGHT)
        
        # POSITION SUMMARY CARD
        summary_card = Card(scrollable_frame, "📊 POSITION SUMMARY", padding=20)
        summary_card.pack(fill=tk.X, pady=(0, 15))
        
        summary_grid = tk.Frame(summary_card, bg=summary_card['bg'])
        summary_grid.pack(fill=tk.X)
        
        # Entry Details
        entry_frame = tk.Frame(summary_grid, bg=summary_card['bg'], relief=tk.RIDGE, bd=1, padx=15, pady=10)
        entry_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
        tk.Label(entry_frame, text="Entry Price", bg=entry_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
        tk.Label(entry_frame, text=f"₹{position['entry_price']:.2f}", bg=entry_frame['bg'],
                fg=ModernTheme.COLORS['text_primary'], font=('Arial', 14, 'bold')).pack()
        tk.Label(entry_frame, text=f"Qty: {position['quantity']} ({'Long' if position['quantity'] > 0 else 'Short'})", 
                bg=entry_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack(pady=(5, 0))
        tk.Label(entry_frame, text=f"Cost: ₹{position['cost_basis']:,.2f}", bg=entry_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
        
        # Current Details
        current_frame = tk.Frame(summary_grid, bg=summary_card['bg'], relief=tk.RIDGE, bd=1, padx=15, pady=10)
        current_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
        tk.Label(current_frame, text="Current Price", bg=current_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
        tk.Label(current_frame, text=f"₹{current_price:.2f}" if current_price else "N/A", 
                bg=current_frame['bg'],
                fg=ModernTheme.COLORS['text_primary'], font=('Arial', 14, 'bold')).pack()
        current_value = position.get('current_value', 0)
        tk.Label(current_frame, text=f"Value: ₹{current_value:,.2f}" if current_value else "Value: N/A", 
                bg=current_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack(pady=(5, 0))
        tk.Label(current_frame, text=f"Days to Expiry: {days_to_expiry}", bg=current_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
        
        # Option Details
        option_frame = tk.Frame(summary_grid, bg=summary_card['bg'], relief=tk.RIDGE, bd=1, padx=15, pady=10)
        option_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tk.Label(option_frame, text="Option Type", bg=option_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
        tk.Label(option_frame, text=opt_type, bg=option_frame['bg'],
                fg=ModernTheme.COLORS['text_primary'], font=('Arial', 14, 'bold')).pack()
        tk.Label(option_frame, text=f"Strike: ₹{strike:.2f}", bg=option_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack(pady=(5, 0))
        tk.Label(option_frame, text=f"Strategy: {position.get('strategy_name', 'Single')}", bg=option_frame['bg'],
                fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
        
        # Create container for dynamic content
        content_container = tk.Frame(scrollable_frame, bg=ModernTheme.COLORS['bg_main'])
        content_container.pack(fill=tk.BOTH, expand=True)
        
        # Loading indicator
        loading_label = tk.Label(content_container, text="⏳ Loading detailed analysis and recommendations...",
                                bg=ModernTheme.COLORS['bg_main'],
                                fg=ModernTheme.COLORS['text_secondary'],
                                font=ModernTheme.FONTS['body'])
        loading_label.pack(pady=20)
        
        # Load detailed analysis in background
        def load_analysis():
            try:
                underlying = position['underlying_symbol']
                strike = position['strike_price']
                expiry = position['expiry_date']
                opt_type = position['option_type']
                entry_price = position['entry_price']
                current_price = position.get('current_price', 0)
                quantity = position['quantity']
                
                # Get underlying stock data
                df = self.data_loader.get_ohlcv(underlying, period="3mo")
                underlying_current = self.data_loader.get_current_price(underlying) or 0
                
                # Get technical signals
                tech_signals = {}
                if not df.empty and len(df) >= 20:
                    tech_signals = self.tech_signals.analyze(df)
                
                # Get option chain data
                option_data = self.data_loader.get_option_chain(underlying)
                
                # Calculate option metrics
                analysis = self._analyze_option_position(
                    position, underlying_current, strike, expiry, opt_type,
                    entry_price, current_price, df, tech_signals, option_data
                )
                analysis['tech_signals'] = tech_signals  # Pass tech signals for recommendation
                
                # Perform trend analysis for recommendation
                trend_analysis = self._analyze_underlying_trend(df, tech_signals, opt_type)
                analysis['trend_analysis'] = trend_analysis
                
                # Generate recommendation
                recommendation = self._generate_option_recommendation(
                    position, analysis, days_to_expiry
                )
                
                # Store variables for use in update_ui
                is_long = quantity > 0
                pnl_pct = position.get('pnl_percentage', 0)
                
                def update_ui():
                    try:
                        if not content_container.winfo_exists():
                            return
                        
                        # Remove loading indicator
                        for widget in content_container.winfo_children():
                            if isinstance(widget, tk.Label) and "Loading" in widget.cget('text'):
                                widget.destroy()
                        
                        # Access variables from outer scope
                        nonlocal is_long, pnl_pct, underlying_current, opt_type, underlying, current_price, entry_price
                        
                        # Store trend analysis in recommendation for display
                        recommendation['trend_analysis'] = analysis.get('trend_analysis', {})
                        
                        # Display structured analysis
                        self._display_options_analysis_structured(
                            content_container, position, recommendation, tech_signals, analysis,
                            underlying_current, strike, opt_type, underlying, current_price,
                            entry_price, is_long, pnl_pct, days_to_expiry
                        )
                    except tk.TclError:
                        pass  # Widget destroyed
                    except Exception as e:
                        logger.error(f"Error updating options details: {e}")
                        try:
                            if content_container.winfo_exists():
                                error_label = tk.Label(content_container,
                                                      text=f"⚠️ Error loading analysis: {str(e)}",
                                                      bg=ModernTheme.COLORS['bg_main'],
                                                      fg=ModernTheme.COLORS.get('error', '#ff4444'),
                                                      font=ModernTheme.FONTS['body'])
                                error_label.pack(pady=10)
                        except:
                            pass
                
                self._safe_ui_update(update_ui)
            except Exception as e:
                logger.error(f"Error loading options analysis: {e}")
                def show_error():
                    try:
                        if content_container.winfo_exists():
                            # Remove loading indicator
                            for widget in content_container.winfo_children():
                                if isinstance(widget, tk.Label) and "Loading" in widget.cget('text'):
                                    widget.destroy()
                            
                            error_label = tk.Label(content_container,
                                                  text=f"⚠️ Error loading analysis: {str(e)}",
                                                  bg=ModernTheme.COLORS['bg_main'],
                                                  fg=ModernTheme.COLORS.get('error', '#ff4444'),
                                                  font=ModernTheme.FONTS['body'])
                            error_label.pack(pady=10)
                    except:
                        pass
                self._safe_ui_update(show_error)
        
        threading.Thread(target=load_analysis, daemon=True).start()
        
        tk.Button(dialog, text="Close", command=dialog.destroy,
                 bg=ModernTheme.COLORS['bg_primary'],
                 fg=ModernTheme.COLORS['text_primary'],
                 font=ModernTheme.FONTS['body'],
                 relief=tk.FLAT, padx=20, pady=5).pack(pady=10)
    
    def _display_options_analysis_structured(self, container, position, recommendation, tech_signals, analysis,
                                            underlying_current, strike, opt_type, underlying, current_price,
                                            entry_price, is_long, pnl_pct, days_to_expiry):
        """Display options analysis in a structured, user-friendly card layout"""
        try:
            # RECOMMENDATION CARD - Most Important
            rec_card = Card(container, "🎯 RECOMMENDATION", padding=20)
            rec_card.pack(fill=tk.X, pady=(0, 15))
            
            action = recommendation['action']
            action_emoji = "🟢" if action in ['HOLD', 'ADD'] else "🔴" if action in ['EXIT', 'REDUCE', 'EXIT / CUT LOSS', 'EXIT / ROLL'] else "🟡"
            
            action_frame = tk.Frame(rec_card, bg=rec_card['bg'])
            action_frame.pack(fill=tk.X, pady=(0, 15))
            
            tk.Label(action_frame, text=f"{action_emoji} {action}",
                    bg=rec_card['bg'],
                    fg=ModernTheme.COLORS['text_primary'],
                    font=('Arial', 16, 'bold')).pack(side=tk.LEFT)
            
            tk.Label(action_frame, text=f"Confidence: {recommendation.get('confidence', 'Medium')} | Risk: {recommendation.get('risk_level', 'MODERATE')}",
                    bg=rec_card['bg'],
                    fg=ModernTheme.COLORS['text_secondary'],
                    font=ModernTheme.FONTS['body']).pack(side=tk.RIGHT)
            
            # Explanation
            tk.Label(rec_card, text=recommendation['explanation'],
                    bg=rec_card['bg'],
                    fg=ModernTheme.COLORS['text_primary'],
                    font=ModernTheme.FONTS['body'],
                    justify=tk.LEFT,
                    anchor='w').pack(fill=tk.X, pady=(0, 15))
            
            # Stop Loss and Target
            risk_frame = tk.Frame(rec_card, bg=rec_card['bg'])
            risk_frame.pack(fill=tk.X, pady=(10, 0))
            
            # Calculate stop loss and target
            if current_price > 0:
                if is_long:
                    if pnl_pct > 20:
                        stop_loss_price = max(entry_price, current_price * 0.85)
                    elif pnl_pct < -30:
                        stop_loss_price = max(entry_price * 0.70, current_price * 0.90)
                    else:
                        stop_loss_price = max(entry_price * 0.80, current_price * 0.85)
                    
                    if pnl_pct > 0:
                        target_price = current_price * 1.30
                    else:
                        target_price = entry_price * 1.10
                else:
                    stop_loss_price = current_price * 1.10
                    target_price = entry_price * 0.90
                
                # Stop Loss
                sl_frame = tk.Frame(risk_frame, bg=ModernTheme.COLORS['bg_card'], relief=tk.RAISED, bd=2)
                sl_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
                
                tk.Label(sl_frame, text="⚠️ STOP LOSS",
                        bg=ModernTheme.COLORS.get('error', '#ff4444'),
                        fg=ModernTheme.COLORS['text_primary'],
                        font=('Arial', 11, 'bold'),
                        pady=8).pack(fill=tk.X)
                
                stop_loss_pct = abs((stop_loss_price - current_price) / current_price * 100) if current_price > 0 else 0
                tk.Label(sl_frame, text=f"₹{stop_loss_price:.2f}",
                        bg=sl_frame['bg'],
                        fg=ModernTheme.COLORS['text_primary'],
                        font=('Arial', 14, 'bold'),
                        pady=8).pack()
                tk.Label(sl_frame, text=f"({stop_loss_pct:.1f}% from current)",
                        bg=sl_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'],
                        font=ModernTheme.FONTS['small']).pack(pady=(0, 8))
                
                # Target
                target_frame = tk.Frame(risk_frame, bg=ModernTheme.COLORS['bg_card'], relief=tk.RAISED, bd=2)
                target_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
                
                tk.Label(target_frame, text="🎯 TARGET",
                        bg=ModernTheme.COLORS.get('success', '#44ff44'),
                        fg=ModernTheme.COLORS['text_primary'],
                        font=('Arial', 11, 'bold'),
                        pady=8).pack(fill=tk.X)
                
                target_pct = abs((target_price - current_price) / current_price * 100) if current_price > 0 else 0
                tk.Label(target_frame, text=f"₹{target_price:.2f}",
                        bg=target_frame['bg'],
                        fg=ModernTheme.COLORS['text_primary'],
                        font=('Arial', 14, 'bold'),
                        pady=8).pack()
                tk.Label(target_frame, text=f"({target_pct:.1f}% from current)",
                        bg=target_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'],
                        font=ModernTheme.FONTS['small']).pack(pady=(0, 8))
                
                # Underlying Stop
                if underlying_current > 0:
                    if opt_type == 'PE':
                        underlying_stop = underlying_current * 1.05
                        stop_text = f"If {underlying} rises above ₹{underlying_stop:.2f}"
                    else:
                        underlying_stop = underlying_current * 0.95
                        stop_text = f"If {underlying} falls below ₹{underlying_stop:.2f}"
                    
                    underlying_frame = tk.Frame(risk_frame, bg=ModernTheme.COLORS['bg_card'], relief=tk.RAISED, bd=2)
                    underlying_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
                    
                    tk.Label(underlying_frame, text="📊 UNDERLYING STOP",
                            bg=ModernTheme.COLORS['bg_primary'],
                            fg=ModernTheme.COLORS['text_primary'],
                            font=('Arial', 11, 'bold'),
                            pady=8).pack(fill=tk.X)
                    
                    tk.Label(underlying_frame, text=stop_text,
                            bg=underlying_frame['bg'],
                            fg=ModernTheme.COLORS['text_primary'],
                            font=('Arial', 10, 'bold'),
                            pady=8,
                            wraplength=180,
                            justify=tk.CENTER).pack()
            
            # Next Steps
            if recommendation.get('next_steps'):
                next_steps_text = recommendation['next_steps'].replace('• ', '')
                tk.Label(rec_card, text=f"Next Steps:\n{next_steps_text}",
                        bg=rec_card['bg'],
                        fg=ModernTheme.COLORS['text_primary'],
                        font=ModernTheme.FONTS['body'],
                        justify=tk.LEFT,
                        anchor='w').pack(fill=tk.X, pady=(15, 0))
            
            # TECHNICAL ANALYSIS CARD
            if tech_signals:
                tech_card = Card(container, "📈 TECHNICAL ANALYSIS OF UNDERLYING", padding=15)
                tech_card.pack(fill=tk.X, pady=(0, 15))
                
                tech_grid = tk.Frame(tech_card, bg=tech_card['bg'])
                tech_grid.pack(fill=tk.X)
                
                # Underlying Price
                price_frame = tk.Frame(tech_grid, bg=tech_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
                price_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
                tk.Label(price_frame, text="Underlying Price", bg=price_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                tk.Label(price_frame, text=f"₹{underlying_current:.2f}", bg=price_frame['bg'],
                        fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
                
                # Moneyness
                if opt_type == 'CE':
                    moneyness = (underlying_current - strike) / strike * 100 if strike > 0 else 0
                    status = "ITM" if underlying_current > strike else "OTM" if underlying_current < strike else "ATM"
                else:
                    moneyness = (strike - underlying_current) / strike * 100 if strike > 0 else 0
                    status = "ITM" if underlying_current < strike else "OTM" if underlying_current > strike else "ATM"
                
                moneyness_frame = tk.Frame(tech_grid, bg=tech_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
                moneyness_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
                tk.Label(moneyness_frame, text="Moneyness", bg=moneyness_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                tk.Label(moneyness_frame, text=status, bg=moneyness_frame['bg'],
                        fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
                tk.Label(moneyness_frame, text=f"({moneyness:+.2f}%)", bg=moneyness_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                
                # RSI
                rsi_sig = tech_signals.get('rsi', (False, 0, ''))
                if rsi_sig[0]:
                    rsi_frame = tk.Frame(tech_grid, bg=tech_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
                    rsi_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
                    tk.Label(rsi_frame, text="RSI", bg=rsi_frame['bg'],
                            fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                    tk.Label(rsi_frame, text=rsi_sig[2], bg=rsi_frame['bg'],
                            fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
            
            # OPTION METRICS CARD
            metrics_card = Card(container, "📊 OPTION METRICS", padding=15)
            metrics_card.pack(fill=tk.X, pady=(0, 15))
            
            metrics_grid = tk.Frame(metrics_card, bg=metrics_card['bg'])
            metrics_grid.pack(fill=tk.X)
            
            # Days to Expiry
            days_frame = tk.Frame(metrics_grid, bg=metrics_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
            days_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
            tk.Label(days_frame, text="Days to Expiry", bg=days_frame['bg'],
                    fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
            tk.Label(days_frame, text=f"{days_to_expiry}", bg=days_frame['bg'],
                    fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
            
            # Time Decay Risk
            time_decay_risk = 'HIGH' if days_to_expiry < 7 else 'MODERATE' if days_to_expiry < 14 else 'LOW'
            risk_frame_metrics = tk.Frame(metrics_grid, bg=metrics_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
            risk_frame_metrics.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
            tk.Label(risk_frame_metrics, text="Time Decay Risk", bg=risk_frame_metrics['bg'],
                    fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
            tk.Label(risk_frame_metrics, text=time_decay_risk, bg=risk_frame_metrics['bg'],
                    fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
            
            # IV
            if analysis.get('iv'):
                iv_frame = tk.Frame(metrics_grid, bg=metrics_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
                iv_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
                tk.Label(iv_frame, text="Implied Volatility", bg=iv_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                tk.Label(iv_frame, text=f"{analysis['iv']:.2f}%", bg=iv_frame['bg'],
                        fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
            
            # TREND ANALYSIS CARD (if available)
            trend_analysis = recommendation.get('trend_analysis', {})
            if trend_analysis and trend_analysis.get('trend_direction'):
                trend_card = Card(container, "📊 MARKET TREND ANALYSIS", padding=15)
                trend_card.pack(fill=tk.X, pady=(0, 15))
                
                trend_grid = tk.Frame(trend_card, bg=trend_card['bg'])
                trend_grid.pack(fill=tk.X)
                
                # Trend Direction
                trend_dir = trend_analysis.get('trend_direction', 'neutral')
                trend_color = ModernTheme.COLORS.get('success', '#44ff44') if trend_analysis.get('favorable_for_position') else ModernTheme.COLORS.get('error', '#ff4444')
                
                trend_frame = tk.Frame(trend_grid, bg=trend_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
                trend_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
                tk.Label(trend_frame, text="Trend Direction", bg=trend_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                tk.Label(trend_frame, text=trend_dir.upper(), bg=trend_frame['bg'],
                        fg=trend_color, font=('Arial', 12, 'bold')).pack()
                favorability = "Favorable" if trend_analysis.get('favorable_for_position') else "Unfavorable"
                tk.Label(trend_frame, text=f"({favorability} for {opt_type})", bg=trend_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                
                # Trend Strength
                strength_frame = tk.Frame(trend_grid, bg=trend_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
                strength_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 10))
                tk.Label(strength_frame, text="Trend Strength", bg=strength_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                strength_pct = trend_analysis.get('trend_strength', 0) * 100
                tk.Label(strength_frame, text=f"{strength_pct:.0f}%", bg=strength_frame['bg'],
                        fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
                
                # Volume Confirmation
                vol_frame = tk.Frame(trend_grid, bg=trend_card['bg'], relief=tk.RIDGE, bd=1, padx=10, pady=8)
                vol_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
                tk.Label(vol_frame, text="Volume", bg=vol_frame['bg'],
                        fg=ModernTheme.COLORS['text_secondary'], font=ModernTheme.FONTS['small']).pack()
                vol_status = "Confirmed" if trend_analysis.get('volume_confirmation') else "Not Confirmed"
                tk.Label(vol_frame, text=vol_status, bg=vol_frame['bg'],
                        fg=ModernTheme.COLORS['text_primary'], font=('Arial', 12, 'bold')).pack()
            
            # RATIONALE CARD
            if recommendation.get('rationale'):
                rationale_card = Card(container, "💡 DETAILED RATIONALE & ANALYSIS", padding=15)
                rationale_card.pack(fill=tk.BOTH, expand=True, pady=(0, 15))
                
                # Use ScrolledText for detailed rationale
                from tkinter import scrolledtext
                try:
                    from tkinter import font as tkfont
                    font_families = tkfont.families()
                    use_font = ('Consolas', 9) if 'Consolas' in font_families else ModernTheme.FONTS['body']
                except:
                    use_font = ModernTheme.FONTS['body']
                
                rationale_text_widget = scrolledtext.ScrolledText(
                    rationale_card,
                    wrap=tk.WORD,
                    bg=rationale_card['bg'],
                    fg=ModernTheme.COLORS['text_primary'],
                    font=use_font,
                    relief=tk.FLAT,
                    padx=10,
                    pady=10,
                    height=20
                )
                rationale_text_widget.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)
                
                # Insert rationale text
                rationale_text = recommendation['rationale']
                rationale_text_widget.insert('1.0', rationale_text)
                rationale_text_widget.config(state=tk.DISABLED)  # Make read-only
            
            # NOTES CARD
            if position.get('notes'):
                notes_card = Card(container, "📝 NOTES", padding=15)
                notes_card.pack(fill=tk.X, pady=(0, 15))
                
                notes_text = scrolledtext.ScrolledText(notes_card, height=4,
                                                      bg=notes_card['bg'],
                                                      fg=ModernTheme.COLORS['text_primary'],
                                                      font=ModernTheme.FONTS['body'],
                                                      wrap=tk.WORD, relief=tk.FLAT)
                notes_text.insert('1.0', position.get('notes', ''))
                notes_text.config(state=tk.DISABLED)
                notes_text.pack(fill=tk.BOTH, expand=True)
            
        except Exception as e:
            logger.error(f"Error in _display_options_analysis_structured: {e}", exc_info=True)
            try:
                if container.winfo_exists():
                    error_label = tk.Label(container,
                                          text=f"⚠️ Error displaying analysis: {str(e)}",
                                          bg=ModernTheme.COLORS['bg_main'],
                                          fg=ModernTheme.COLORS.get('error', '#ff4444'),
                                          font=ModernTheme.FONTS['body'])
                    error_label.pack(pady=10)
            except tk.TclError:
                pass
    
    def _analyze_underlying_trend(self, df, tech_signals, opt_type):
        """Analyze underlying trend direction and strength for option recommendation"""
        trend_analysis = {
            'trend_direction': None,  # 'bullish', 'bearish', 'neutral'
            'trend_strength': 0.0,  # 0.0 to 1.0
            'momentum': 0.0,  # -1.0 to 1.0
            'volume_confirmation': False,
            'favorable_for_position': False
        }
        
        if not tech_signals or df.empty:
            return trend_analysis
        
        # Analyze trend direction
        bullish_signals = 0
        bearish_signals = 0
        signal_strength = 0.0
        
        # RSI analysis
        rsi_sig = tech_signals.get('rsi', (False, 0, ''))
        if rsi_sig[0]:
            rsi_triggered, rsi_strength, rsi_reason = rsi_sig
            if 'oversold' in rsi_reason.lower():
                bullish_signals += 1
                signal_strength += rsi_strength
            elif 'overbought' in rsi_reason.lower():
                bearish_signals += 1
                signal_strength += rsi_strength
        
        # MACD analysis
        macd_sig = tech_signals.get('macd', (False, 0, ''))
        if macd_sig[0]:
            macd_triggered, macd_strength, macd_reason = macd_sig
            if macd_strength > 0.3:
                bullish_signals += 1
                signal_strength += abs(macd_strength)
            elif macd_strength < -0.3:
                bearish_signals += 1
                signal_strength += abs(macd_strength)
        
        # Breakout analysis
        breakout_sig = tech_signals.get('breakout', (False, 0, ''))
        if breakout_sig[0]:
            breakout_triggered, breakout_strength, breakout_reason = breakout_sig
            if 'upward' in breakout_reason.lower() or 'bullish' in breakout_reason.lower():
                bullish_signals += 2
                signal_strength += breakout_strength * 1.5
            elif 'downward' in breakout_reason.lower() or 'bearish' in breakout_reason.lower():
                bearish_signals += 2
                signal_strength += breakout_strength * 1.5
        
        # Regime analysis
        regime_sig = tech_signals.get('regime', (False, 0, ''))
        if regime_sig[0]:
            regime_triggered, regime_strength, regime_reason = regime_sig
            if 'uptrend' in regime_reason.lower():
                bullish_signals += 1
                signal_strength += regime_strength
            elif 'downtrend' in regime_reason.lower():
                bearish_signals += 1
                signal_strength += regime_strength
        
        # Momentum analysis
        momentum_sig = tech_signals.get('momentum', (False, 0, ''))
        if momentum_sig[0]:
            momentum_triggered, momentum_strength, momentum_reason = momentum_sig
            if momentum_strength > 0.3:
                bullish_signals += 1
                signal_strength += momentum_strength
            elif momentum_strength < -0.3:
                bearish_signals += 1
                signal_strength += momentum_strength
        
        # Volume confirmation
        volume_sig = tech_signals.get('volume', (False, 0, ''))
        if volume_sig[0]:
            volume_triggered, volume_strength, volume_reason = volume_sig
            if volume_triggered:
                trend_analysis['volume_confirmation'] = True
        
        # Determine overall trend
        if bullish_signals > bearish_signals + 1:
            trend_analysis['trend_direction'] = 'bullish'
            trend_analysis['trend_strength'] = min(signal_strength / max(bullish_signals, 1), 1.0)
            trend_analysis['momentum'] = min(signal_strength / max(bullish_signals, 1), 1.0)
        elif bearish_signals > bullish_signals + 1:
            trend_analysis['trend_direction'] = 'bearish'
            trend_analysis['trend_strength'] = min(signal_strength / max(bearish_signals, 1), 1.0)
            trend_analysis['momentum'] = -min(signal_strength / max(bearish_signals, 1), 1.0)
        else:
            trend_analysis['trend_direction'] = 'neutral'
            trend_analysis['trend_strength'] = 0.3
        
        # Determine if trend is favorable for the option position
        if opt_type == 'PE':
            trend_analysis['favorable_for_position'] = (trend_analysis['trend_direction'] == 'bearish')
        else:  # CE
            trend_analysis['favorable_for_position'] = (trend_analysis['trend_direction'] == 'bullish')
        
        return trend_analysis
    
    def _analyze_option_position(self, position, underlying_price, strike, expiry, opt_type,
                                 entry_price, current_price, df, tech_signals, option_data):
        """Analyze option position and return metrics"""
        analysis = {}
        
        # Calculate moneyness
        if opt_type == 'CE':
            moneyness = (underlying_price - strike) / strike * 100 if strike > 0 else 0
            is_itm = underlying_price > strike
        else:  # PE
            moneyness = (strike - underlying_price) / strike * 100 if strike > 0 else 0
            is_itm = underlying_price < strike
        
        analysis['moneyness'] = moneyness
        analysis['is_itm'] = is_itm
        
        # Try to get IV and Greeks from option chain
        if option_data:
            data = option_data.get('records', {}).get('data', [])
            for item in data:
                if (item.get('strikePrice') == strike and 
                    item.get('expiryDate') == expiry):
                    option = item.get(opt_type, {})
                    if option:
                        analysis['iv'] = option.get('impliedVolatility', 0) * 100
                        analysis['delta'] = abs(option.get('delta', 0))
                        break
        
        return analysis
    
    def _build_detailed_rationale(self, position, analysis, recommendation, trend_analysis,
                                  stop_loss_price, current_price, entry_price, pnl_pct,
                                  breach_pct, days_to_expiry, opt_type, strike, underlying):
        """Build comprehensive detailed rationale explaining the recommendation"""
        rationale_parts = []
        
        # 1. Position Status Summary
        rationale_parts.append("📊 POSITION STATUS:")
        rationale_parts.append(f"   • Entry Price: ₹{entry_price:.2f}")
        rationale_parts.append(f"   • Current Price: ₹{current_price:.2f}")
        rationale_parts.append(f"   • P&L: {pnl_pct:+.1f}% ({'Profit' if pnl_pct > 0 else 'Loss'})")
        rationale_parts.append(f"   • Option Type: {opt_type} @ Strike ₹{strike:.2f}")
        rationale_parts.append(f"   • Days to Expiry: {days_to_expiry}")
        
        # 2. Stop Loss Analysis
        if stop_loss_price:
            rationale_parts.append(f"\n🛡️ RISK MANAGEMENT:")
            rationale_parts.append(f"   • Calculated Stop Loss: ₹{stop_loss_price:.2f}")
            if breach_pct > 0:
                rationale_parts.append(f"   • Stop Loss Breach: {breach_pct:.2f}% below stop loss level")
                rationale_parts.append(f"   • Current price (₹{current_price:.2f}) is ₹{abs(current_price - stop_loss_price):.2f} below stop loss")
            else:
                rationale_parts.append(f"   • Stop Loss Status: Not breached (₹{abs(current_price - stop_loss_price):.2f} away)")
        
        # 3. Market Trend Analysis
        if trend_analysis and trend_analysis.get('trend_direction'):
            rationale_parts.append(f"\n📈 MARKET TREND ANALYSIS:")
            trend_dir = trend_analysis.get('trend_direction', 'neutral')
            trend_strength = trend_analysis.get('trend_strength', 0) * 100
            is_favorable = trend_analysis.get('favorable_for_position', False)
            volume_confirmed = trend_analysis.get('volume_confirmation', False)
            
            rationale_parts.append(f"   • Trend Direction: {trend_dir.upper()}")
            rationale_parts.append(f"   • Trend Strength: {trend_strength:.0f}%")
            rationale_parts.append(f"   • Favorability for {opt_type}: {'✅ FAVORABLE' if is_favorable else '❌ UNFAVORABLE'}")
            rationale_parts.append(f"   • Volume Confirmation: {'✅ Confirmed' if volume_confirmed else '⚠️ Not Confirmed'}")
            
            # Explain what this means for the position
            if opt_type == 'PE':
                if trend_dir == 'bearish':
                    rationale_parts.append(f"   • Interpretation: Bearish trend is FAVORABLE for PUT options as underlying price decline increases put value")
                elif trend_dir == 'bullish':
                    rationale_parts.append(f"   • Interpretation: Bullish trend is UNFAVORABLE for PUT options as underlying price rise decreases put value")
                else:
                    rationale_parts.append(f"   • Interpretation: Neutral trend provides no clear directional bias for PUT options")
            else:  # CE
                if trend_dir == 'bullish':
                    rationale_parts.append(f"   • Interpretation: Bullish trend is FAVORABLE for CALL options as underlying price rise increases call value")
                elif trend_dir == 'bearish':
                    rationale_parts.append(f"   • Interpretation: Bearish trend is UNFAVORABLE for CALL options as underlying price decline decreases call value")
                else:
                    rationale_parts.append(f"   • Interpretation: Neutral trend provides no clear directional bias for CALL options")
        
        # 4. Technical Analysis Details
        tech_signals = analysis.get('tech_signals', {})
        if tech_signals:
            rationale_parts.append(f"\n🔍 TECHNICAL INDICATORS:")
            
            # RSI
            rsi_sig = tech_signals.get('rsi', (False, 0, ''))
            if rsi_sig[0]:
                rsi_triggered, rsi_strength, rsi_reason = rsi_sig
                rationale_parts.append(f"   • RSI: {rsi_reason} (Strength: {rsi_strength:.1%})")
            
            # MACD
            macd_sig = tech_signals.get('macd', (False, 0, ''))
            if macd_sig[0]:
                macd_triggered, macd_strength, macd_reason = macd_sig
                macd_direction = "Bullish" if macd_strength > 0.3 else "Bearish" if macd_strength < -0.3 else "Neutral"
                rationale_parts.append(f"   • MACD: {macd_direction} momentum (Strength: {abs(macd_strength):.1%})")
            
            # Breakout
            breakout_sig = tech_signals.get('breakout', (False, 0, ''))
            if breakout_sig[0]:
                breakout_triggered, breakout_strength, breakout_reason = breakout_sig
                rationale_parts.append(f"   • Breakout: {breakout_reason} (Strength: {breakout_strength:.1%})")
            
            # Regime
            regime_sig = tech_signals.get('regime', (False, 0, ''))
            if regime_sig[0]:
                regime_triggered, regime_strength, regime_reason = regime_sig
                rationale_parts.append(f"   • Market Regime: {regime_reason} (Strength: {regime_strength:.1%})")
        
        # 5. Option-Specific Metrics
        is_itm = analysis.get('is_itm', False)
        moneyness = analysis.get('moneyness', 0)
        iv = analysis.get('iv', 0)
        
        rationale_parts.append(f"\n⚙️ OPTION METRICS:")
        rationale_parts.append(f"   • Moneyness: {moneyness:+.2f}% ({'ITM' if is_itm else 'OTM'})")
        if iv > 0:
            rationale_parts.append(f"   • Implied Volatility: {iv:.2f}%")
        rationale_parts.append(f"   • Time Decay Risk: {'HIGH' if days_to_expiry < 7 else 'MODERATE' if days_to_expiry < 14 else 'LOW'} ({days_to_expiry} days remaining)")
        
        # Explain time decay impact
        if days_to_expiry < 7:
            rationale_parts.append(f"   • Time Decay Impact: Critical - theta decay accelerates rapidly in final week, eroding option value quickly")
        elif days_to_expiry < 14:
            rationale_parts.append(f"   • Time Decay Impact: Moderate - theta decay is increasing, option value will erode faster as expiry approaches")
        else:
            rationale_parts.append(f"   • Time Decay Impact: Low - sufficient time remaining, but monitor as expiry approaches")
        
        # 6. Risk Assessment
        rationale_parts.append(f"\n⚠️ RISK ASSESSMENT:")
        if pnl_pct < -30:
            rationale_parts.append(f"   • Loss Severity: CRITICAL ({abs(pnl_pct):.1f}% loss) - position is in deep drawdown")
        elif pnl_pct < -15:
            rationale_parts.append(f"   • Loss Severity: HIGH ({abs(pnl_pct):.1f}% loss) - significant unrealized loss")
        elif pnl_pct < 0:
            rationale_parts.append(f"   • Loss Severity: MODERATE ({abs(pnl_pct):.1f}% loss) - manageable but requires attention")
        else:
            rationale_parts.append(f"   • Profit Status: {pnl_pct:.1f}% profit - position is in positive territory")
        
        if stop_loss_price and breach_pct > 0:
            rationale_parts.append(f"   • Stop Loss Status: BREACHED - risk management rule triggered")
        elif stop_loss_price:
            rationale_parts.append(f"   • Stop Loss Status: ACTIVE - risk management in place")
        
        # 7. Recommendation Reasoning
        rationale_parts.append(f"\n💡 RECOMMENDATION REASONING:")
        action = recommendation.get('action', 'HOLD')
        confidence = recommendation.get('confidence', 'Medium')
        risk_level = recommendation.get('risk_level', 'MODERATE')
        
        rationale_parts.append(f"   • Recommended Action: {action}")
        rationale_parts.append(f"   • Confidence Level: {confidence}")
        rationale_parts.append(f"   • Risk Level: {risk_level}")
        
        # Detailed reasoning based on action
        if action in ['EXIT / CUT LOSS', 'EXIT']:
            rationale_parts.append(f"   • Primary Reason: Stop loss breach combined with unfavorable market conditions")
            if trend_analysis and not trend_analysis.get('favorable_for_position'):
                rationale_parts.append(f"   • Market Context: {trend_analysis.get('trend_direction', 'neutral').upper()} trend is working against this {opt_type} position")
            rationale_parts.append(f"   • Risk Management: Exiting now limits further losses and preserves capital for better opportunities")
        elif action == 'REDUCE / PARTIAL EXIT':
            rationale_parts.append(f"   • Primary Reason: Stop loss breached but some favorable factors present")
            rationale_parts.append(f"   • Strategy: Reduce position size to manage risk while maintaining partial exposure")
            rationale_parts.append(f"   • Benefit: Limits downside while preserving upside potential if trend improves")
        elif action == 'HOLD / MONITOR':
            rationale_parts.append(f"   • Primary Reason: Stop loss slightly breached but strong favorable trend forming")
            rationale_parts.append(f"   • Strategy: Monitor closely with tighter stop loss, exit if trend reverses")
            rationale_parts.append(f"   • Benefit: Allows participation in favorable trend while managing risk")
        elif action in ['BOOK PROFIT', 'PARTIAL BOOK']:
            rationale_parts.append(f"   • Primary Reason: Strong profit position - lock in gains")
            rationale_parts.append(f"   • Strategy: Book profits to secure gains while potentially keeping exposure")
            rationale_parts.append(f"   • Benefit: Realizes profits and reduces risk exposure")
        else:
            rationale_parts.append(f"   • Primary Reason: Position is within acceptable risk parameters")
            rationale_parts.append(f"   • Strategy: Continue monitoring and adjust if conditions change")
        
        # 8. Key Considerations
        rationale_parts.append(f"\n🎯 KEY CONSIDERATIONS:")
        if days_to_expiry < 7:
            rationale_parts.append(f"   • ⏰ URGENT: Only {days_to_expiry} days to expiry - time decay will accelerate rapidly")
        if not is_itm and days_to_expiry < 14:
            rationale_parts.append(f"   • 📍 OTM Position: Option is out-of-the-money with limited time - probability of profit is low")
        if trend_analysis and not trend_analysis.get('favorable_for_position'):
            rationale_parts.append(f"   • 📉 Unfavorable Trend: Market trend is working against this position type")
        if pnl_pct < -20:
            rationale_parts.append(f"   • 💸 Significant Loss: Position is down {abs(pnl_pct):.1f}% - consider cutting losses")
        
        return "\n".join(rationale_parts)
    
    def _generate_option_recommendation(self, position, analysis, days_to_expiry):
        """Generate detailed recommendation for option position"""
        underlying = position['underlying_symbol']
        opt_type = position['option_type']
        strike = position['strike_price']
        entry_price = position['entry_price']
        current_price = position.get('current_price', 0)
        pnl_pct = position.get('pnl_percentage', 0)
        quantity = position['quantity']
        is_long = quantity > 0
        
        recommendation = {
            'action': 'HOLD',
            'explanation': '',
            'rationale': '',
            'next_steps': '',
            'confidence': 'Medium',
            'risk_level': 'MODERATE'
        }
        
        # Decision logic
        reasons = []
        action_reasons = []
        next_steps = []
        
        # 0. Analyze market trends and technical indicators FIRST (before stop loss check)
        tech_signals = analysis.get('tech_signals', {})
        trend_analysis = {
            'trend_direction': None,  # 'bullish', 'bearish', 'neutral'
            'trend_strength': 0.0,  # 0.0 to 1.0
            'momentum': 0.0,  # -1.0 to 1.0
            'volume_confirmation': False,
            'favorable_for_position': False  # True if trend favors the option position
        }
        
        if tech_signals:
            # Analyze trend direction and strength
            rsi_sig = tech_signals.get('rsi', (False, 0, ''))
            macd_sig = tech_signals.get('macd', (False, 0, ''))
            breakout_sig = tech_signals.get('breakout', (False, 0, ''))
            regime_sig = tech_signals.get('regime', (False, 0, ''))
            momentum_sig = tech_signals.get('momentum', (False, 0, ''))
            volume_sig = tech_signals.get('volume', (False, 0, ''))
            
            # Determine trend direction
            bullish_signals = 0
            bearish_signals = 0
            signal_strength = 0.0
            
            # RSI analysis
            if rsi_sig[0]:
                rsi_triggered, rsi_strength, rsi_reason = rsi_sig
                if 'oversold' in rsi_reason.lower():
                    bullish_signals += 1
                    signal_strength += rsi_strength
                elif 'overbought' in rsi_reason.lower():
                    bearish_signals += 1
                    signal_strength += rsi_strength
            
            # MACD analysis
            if macd_sig[0]:
                macd_triggered, macd_strength, macd_reason = macd_sig
                if macd_strength > 0.3:
                    bullish_signals += 1
                    signal_strength += abs(macd_strength)
                elif macd_strength < -0.3:
                    bearish_signals += 1
                    signal_strength += abs(macd_strength)
            
            # Breakout analysis
            if breakout_sig[0]:
                breakout_triggered, breakout_strength, breakout_reason = breakout_sig
                if 'upward' in breakout_reason.lower() or 'bullish' in breakout_reason.lower():
                    bullish_signals += 2  # Breakouts are strong signals
                    signal_strength += breakout_strength * 1.5
                elif 'downward' in breakout_reason.lower() or 'bearish' in breakout_reason.lower():
                    bearish_signals += 2
                    signal_strength += breakout_strength * 1.5
            
            # Regime analysis
            if regime_sig[0]:
                regime_triggered, regime_strength, regime_reason = regime_sig
                if 'uptrend' in regime_reason.lower():
                    bullish_signals += 1
                    signal_strength += regime_strength
                elif 'downtrend' in regime_reason.lower():
                    bearish_signals += 1
                    signal_strength += regime_strength
            
            # Momentum analysis
            if momentum_sig[0]:
                momentum_triggered, momentum_strength, momentum_reason = momentum_sig
                if momentum_strength > 0.3:
                    bullish_signals += 1
                    signal_strength += momentum_strength
                elif momentum_strength < -0.3:
                    bearish_signals += 1
                    signal_strength += momentum_strength
            
            # Volume confirmation
            if volume_sig[0]:
                volume_triggered, volume_strength, volume_reason = volume_sig
                if volume_triggered:
                    trend_analysis['volume_confirmation'] = True
            
            # Determine overall trend
            if bullish_signals > bearish_signals + 1:
                trend_analysis['trend_direction'] = 'bullish'
                trend_analysis['trend_strength'] = min(signal_strength / max(bullish_signals, 1), 1.0)
                trend_analysis['momentum'] = min(signal_strength / max(bullish_signals, 1), 1.0)
            elif bearish_signals > bullish_signals + 1:
                trend_analysis['trend_direction'] = 'bearish'
                trend_analysis['trend_strength'] = min(signal_strength / max(bearish_signals, 1), 1.0)
                trend_analysis['momentum'] = -min(signal_strength / max(bearish_signals, 1), 1.0)
            else:
                trend_analysis['trend_direction'] = 'neutral'
                trend_analysis['trend_strength'] = 0.3
            
            # Determine if trend is favorable for the option position
            # For PUT options: bearish trend is favorable (underlying going down)
            # For CALL options: bullish trend is favorable (underlying going up)
            if opt_type == 'PE':
                trend_analysis['favorable_for_position'] = (trend_analysis['trend_direction'] == 'bearish')
            else:  # CE
                trend_analysis['favorable_for_position'] = (trend_analysis['trend_direction'] == 'bullish')
        
        # 1. Check if stop loss has been breached (with trend consideration)
        stop_loss_breached = False
        stop_loss_price = None
        
        if current_price > 0 and entry_price > 0:
            # Calculate appropriate stop loss based on position
            if is_long:
                if pnl_pct > 20:
                    # In profit - use trailing stop (protect 15% of profit)
                    stop_loss_price = max(entry_price, current_price * 0.85)
                elif pnl_pct < -30:
                    # Deep loss - exit at 30% loss or 10% below current
                    stop_loss_price = max(entry_price * 0.70, current_price * 0.90)
                else:
                    # Moderate position - use 20% loss from entry or 15% below current
                    stop_loss_price = max(entry_price * 0.80, current_price * 0.85)
            else:
                # Short positions
                stop_loss_price = current_price * 1.10
            
            # Check if stop loss is breached
            if is_long and current_price < stop_loss_price:
                stop_loss_breached = True
            elif not is_long and current_price > stop_loss_price:
                stop_loss_breached = True
            
            # If stop loss is breached, analyze with trend context
            if stop_loss_breached:
                # Calculate breach severity
                breach_pct = abs((current_price - stop_loss_price) / stop_loss_price * 100) if stop_loss_price > 0 else 0
                
                # If strong favorable trend forming, be more lenient
                if trend_analysis['favorable_for_position'] and trend_analysis['trend_strength'] > 0.6:
                    # Strong favorable trend - consider HOLD or REDUCE instead of EXIT
                    if breach_pct < 5 and pnl_pct > -25:  # Small breach, not too deep in loss
                        recommendation['action'] = 'HOLD / MONITOR'
                        recommendation['confidence'] = 'Medium'
                        recommendation['risk_level'] = 'MODERATE'
                        action_reasons.append(f"Stop loss slightly breached (₹{current_price:.2f} vs ₹{stop_loss_price:.2f})")
                        action_reasons.append(f"BUT strong {trend_analysis['trend_direction']} trend forming - favorable for {opt_type} position")
                        action_reasons.append(f"Trend strength: {trend_analysis['trend_strength']:.1%}")
                        if trend_analysis['volume_confirmation']:
                            action_reasons.append("Volume confirms trend direction")
                        next_steps.append("Monitor closely - exit if trend reverses or breach widens")
                        next_steps.append(f"Set tighter stop loss at ₹{stop_loss_price * 0.98:.2f} if holding")
                    else:
                        # Breach is significant or loss is deep - still recommend exit but note trend
                        recommendation['action'] = 'EXIT / REDUCE'
                        recommendation['confidence'] = 'High'
                        recommendation['risk_level'] = 'HIGH'
                        action_reasons.append(f"Stop loss breached - current price (₹{current_price:.2f}) is below stop loss (₹{stop_loss_price:.2f})")
                        action_reasons.append(f"Position is down {abs(pnl_pct):.1f}% - exit to limit further losses")
                        action_reasons.append(f"Note: {trend_analysis['trend_direction']} trend forming (favorable) but breach is significant")
                        next_steps.append("Consider partial exit (50-70%) to reduce risk while keeping exposure to favorable trend")
                        next_steps.append("Exit remaining if breach widens or trend reverses")
                elif trend_analysis['favorable_for_position'] and trend_analysis['trend_strength'] > 0.4:
                    # Moderate favorable trend - REDUCE position
                    recommendation['action'] = 'REDUCE / PARTIAL EXIT'
                    recommendation['confidence'] = 'Medium'
                    recommendation['risk_level'] = 'MODERATE'
                    action_reasons.append(f"Stop loss breached - current price (₹{current_price:.2f}) is below stop loss (₹{stop_loss_price:.2f})")
                    action_reasons.append(f"Moderate {trend_analysis['trend_direction']} trend forming - favorable for position")
                    next_steps.append("Reduce position by 30-50% to manage risk")
                    next_steps.append("Hold remaining if trend continues, exit if it reverses")
                else:
                    # No favorable trend or unfavorable trend - EXIT
                    recommendation['action'] = 'EXIT / CUT LOSS'
                    recommendation['confidence'] = 'High'
                    recommendation['risk_level'] = 'HIGH'
                    action_reasons.append(f"Stop loss breached - current price (₹{current_price:.2f}) is below stop loss (₹{stop_loss_price:.2f})")
                    action_reasons.append(f"Position is down {abs(pnl_pct):.1f}% - exit to limit further losses")
                    if trend_analysis['trend_direction']:
                        if not trend_analysis['favorable_for_position']:
                            action_reasons.append(f"{trend_analysis['trend_direction'].upper()} trend forming - unfavorable for {opt_type} position")
                        else:
                            action_reasons.append(f"Trend not strong enough to justify holding through stop loss breach")
                    next_steps.append("Exit position immediately to prevent further losses")
                    next_steps.append("Reassess strategy and entry criteria")
                
                # Build detailed explanation and rationale
                if not recommendation['explanation']:
                    recommendation['explanation'] = f"Stop loss breached. {recommendation['action']} based on breach severity and market trend analysis."
                
                # Build comprehensive detailed rationale
                detailed_rationale = self._build_detailed_rationale(
                    position, analysis, recommendation, trend_analysis, 
                    stop_loss_price, current_price, entry_price, pnl_pct, 
                    breach_pct, days_to_expiry, opt_type, strike, underlying
                )
                recommendation['rationale'] = detailed_rationale
                recommendation['next_steps'] = "\n".join(f"• {step}" for step in next_steps)
                return recommendation
        
        # 1. Check P&L status
        if pnl_pct > 50:
            recommendation['action'] = 'BOOK PROFIT'
            action_reasons.append(f"Strong profit of {pnl_pct:.1f}% - consider booking to lock gains")
            next_steps.append("Consider booking 50-70% of position to lock profits")
            next_steps.append("Keep remaining position if trend is strong")
        elif pnl_pct < -50:
            recommendation['action'] = 'EXIT / CUT LOSS'
            action_reasons.append(f"Deep loss of {pnl_pct:.1f}% - consider exit to limit further loss")
            next_steps.append("Exit position to prevent further losses")
            next_steps.append("Reassess strategy and entry criteria")
        elif pnl_pct > 20:
            recommendation['action'] = 'PARTIAL BOOK'
            action_reasons.append(f"Good profit of {pnl_pct:.1f}% - consider partial booking")
            next_steps.append("Book 30-50% of position")
            next_steps.append("Hold remaining for further upside if trend continues")
        
        # 2. Check time decay
        if days_to_expiry < 7:
            if recommendation['action'] == 'HOLD':
                recommendation['action'] = 'EXIT / ROLL'
            action_reasons.append(f"Only {days_to_expiry} days to expiry - time decay accelerating rapidly")
            next_steps.append("Exit if profit target achieved or stop loss hit")
            next_steps.append("Consider rolling to next expiry if trend is strong")
        elif days_to_expiry < 14:
            action_reasons.append(f"Only {days_to_expiry} days to expiry - monitor time decay closely")
            next_steps.append("Set clear exit targets based on profit/loss")
            next_steps.append("Watch for rapid time decay in final week")
        
        # 3. Check moneyness
        is_itm = analysis.get('is_itm', False)
        if not is_itm and days_to_expiry < 14:
            if recommendation['action'] == 'HOLD':
                recommendation['action'] = 'EXIT'
            action_reasons.append("Option is Out-of-the-Money with limited time - low probability of profit")
            next_steps.append("Exit to recover remaining time value")
        elif is_itm:
            reasons.append("Option is In-the-Money - has intrinsic value")
            if days_to_expiry > 7:
                next_steps.append("Consider holding if trend continues in your favor")
        
        # 2. Check if unfavorable trend is forming (even without stop loss breach)
        if trend_analysis['trend_direction'] and not trend_analysis['favorable_for_position']:
            if trend_analysis['trend_strength'] > 0.6:
                # Strong unfavorable trend - consider exit even if stop loss not breached
                if recommendation['action'] == 'HOLD':
                    recommendation['action'] = 'EXIT / REDUCE'
                    recommendation['confidence'] = 'High'
                    recommendation['risk_level'] = 'HIGH'
                action_reasons.append(f"Strong {trend_analysis['trend_direction'].upper()} trend forming - unfavorable for {opt_type} position")
                action_reasons.append(f"Trend strength: {trend_analysis['trend_strength']:.1%}")
                if trend_analysis['volume_confirmation']:
                    action_reasons.append("Volume confirms unfavorable trend direction")
                next_steps.append("Consider exiting or reducing position to avoid further losses")
                next_steps.append("Re-enter if trend reverses in your favor")
        
        # 3. Check if favorable trend is strengthening (good for holding)
        if trend_analysis['favorable_for_position'] and trend_analysis['trend_strength'] > 0.5:
            if recommendation['action'] == 'HOLD':
                reasons.append(f"Strong {trend_analysis['trend_direction']} trend forming - favorable for {opt_type} position")
                reasons.append(f"Trend strength: {trend_analysis['trend_strength']:.1%}")
                if trend_analysis['volume_confirmation']:
                    reasons.append("Volume confirms favorable trend direction")
                # Keep HOLD recommendation if trend is favorable
        
        # 4. Technical indicators (detailed analysis)
        if tech_signals:
            rsi_sig = tech_signals.get('rsi', (False, 0, ''))
            macd_sig = tech_signals.get('macd', (False, 0, ''))
            breakout_sig = tech_signals.get('breakout', (False, 0, ''))
            
            tech_bullish = False
            tech_bearish = False
            
            # Analyze RSI
            if rsi_sig[0]:
                if 'overbought' in rsi_sig[2].lower():
                    tech_bearish = True
                    if opt_type == 'CE':
                        reasons.append("RSI overbought - underlying may correct (negative for calls)")
                elif 'oversold' in rsi_sig[2].lower():
                    tech_bullish = True
                    if opt_type == 'PE':
                        reasons.append("RSI oversold - underlying may bounce (negative for puts)")
            
            # Analyze MACD
            if macd_sig[0]:
                if macd_sig[1] > 0.5:
                    tech_bullish = True
                    if opt_type == 'CE':
                        reasons.append("MACD bullish - positive for call options")
                elif macd_sig[1] < -0.5:
                    tech_bearish = True
                    if opt_type == 'PE':
                        reasons.append("MACD bearish - positive for put options")
            
            # Analyze Breakout
            if breakout_sig[0] and breakout_sig[1] > 0.7:
                if opt_type == 'CE':
                    reasons.append("Breakout confirmed - bullish momentum for calls")
                else:
                    reasons.append("Breakout confirmed - may reverse put position")
            
            # Overall technical assessment
            if tech_bullish and opt_type == 'CE' and pnl_pct > 0:
                reasons.append("Technical indicators align with call position - trend favorable")
            elif tech_bearish and opt_type == 'PE' and pnl_pct > 0:
                reasons.append("Technical indicators align with put position - trend favorable")
            elif (tech_bearish and opt_type == 'CE') or (tech_bullish and opt_type == 'PE'):
                if recommendation['action'] == 'HOLD':
                    recommendation['action'] = 'EXIT'
                reasons.append("Technical indicators suggest trend reversal - consider exit")
        
        # Build explanation
        if recommendation['action'] == 'HOLD':
            recommendation['explanation'] = "Continue holding this position. Monitor closely for exit signals."
        elif recommendation['action'] == 'BOOK PROFIT':
            recommendation['explanation'] = "Strong profit position. Consider booking profits to lock gains."
        elif recommendation['action'] == 'PARTIAL BOOK':
            recommendation['explanation'] = "Good profit position. Consider partial booking while holding remaining."
        elif recommendation['action'] == 'EXIT / CUT LOSS':
            recommendation['explanation'] = "Deep loss position. Exit to prevent further losses."
        elif recommendation['action'] == 'EXIT / ROLL':
            recommendation['explanation'] = "Expiring soon. Exit if targets met, or roll to next expiry."
        else:
            recommendation['explanation'] = "Exit position based on risk management rules."
        
        # Calculate stop loss for rationale (if not already calculated)
        calculated_stop_loss = None
        if current_price > 0 and entry_price > 0:
            if is_long:
                if pnl_pct > 20:
                    calculated_stop_loss = max(entry_price, current_price * 0.85)
                elif pnl_pct < -30:
                    calculated_stop_loss = max(entry_price * 0.70, current_price * 0.90)
                else:
                    calculated_stop_loss = max(entry_price * 0.80, current_price * 0.85)
            else:
                calculated_stop_loss = current_price * 1.10
        
        # Build detailed rationale
        detailed_rationale = self._build_detailed_rationale(
            position, analysis, recommendation, trend_analysis,
            calculated_stop_loss, current_price, entry_price, pnl_pct, 0,
            days_to_expiry, opt_type, strike, underlying
        )
        recommendation['rationale'] = detailed_rationale
        
        # Build next steps
        if not next_steps:
            next_steps.append("Monitor position daily")
            next_steps.append("Set stop loss at entry price or break-even if in profit")
            next_steps.append("Review position if underlying moves significantly")
        
        recommendation['next_steps'] = "\n".join(f"• {step}" for step in next_steps)
        
        # Set confidence and risk level based on action and conditions
        if recommendation['action'] in ['BOOK PROFIT', 'PARTIAL BOOK']:
            recommendation['confidence'] = 'High'
            recommendation['risk_level'] = 'LOW'
        elif recommendation['action'] in ['EXIT / CUT LOSS', 'EXIT']:
            recommendation['confidence'] = 'High'
            recommendation['risk_level'] = 'HIGH'
        elif days_to_expiry < 7:
            recommendation['confidence'] = 'High'
            recommendation['risk_level'] = 'HIGH'
        elif days_to_expiry < 14:
            recommendation['confidence'] = 'Medium'
            recommendation['risk_level'] = 'MODERATE'
        elif pnl_pct < -30:
            recommendation['confidence'] = 'High'
            recommendation['risk_level'] = 'HIGH'
        elif pnl_pct > 20:
            recommendation['confidence'] = 'Medium'
            recommendation['risk_level'] = 'LOW'
        else:
            recommendation['confidence'] = 'Medium'
            recommendation['risk_level'] = 'MODERATE'
        
        return recommendation
    
    def _load_portfolio_insights(self):
        """Load portfolio insights with technical indicators"""
        if not hasattr(self, 'insights_text') or not self._safe_widget_check(self.insights_text):
            return
        
        try:
            self.insights_text.delete(1.0, tk.END)
            self.insights_text.insert(tk.END, "Loading insights...\n")
        except tk.TclError:
            return  # Widget was destroyed
        
        def load_insights():
            try:
                insights = self.portfolio.get_portfolio_insights(self.data_loader, self.tech_signals, self.config)
                
                def update_ui():
                    # Check if widget still exists
                    if not hasattr(self, 'insights_text') or not self._safe_widget_check(self.insights_text):
                        return
                    
                    try:
                        self.insights_text.delete(1.0, tk.END)
                    except tk.TclError:
                        return  # Widget was destroyed
                    
                    try:
                        # Portfolio Summary
                        summary = insights['portfolio_summary']
                        self.insights_text.insert(tk.END, "=" * 80 + "\n")
                        self.insights_text.insert(tk.END, "PORTFOLIO SUMMARY\n")
                        self.insights_text.insert(tk.END, "=" * 80 + "\n")
                        self.insights_text.insert(tk.END, 
                            f"Total Value: ₹{summary['total_value']:,.2f}\n"
                            f"Total Cost: ₹{summary['total_cost']:,.2f}\n"
                            f"Total P&L: ₹{summary['total_pnl']:,.2f} ({summary['total_pnl_percentage']:.2f}%)\n"
                            f"Stock P&L: ₹{summary['stock_pnl']:,.2f}\n"
                            f"Options P&L: ₹{summary['options_pnl']:,.2f}\n\n"
                        )
                    except tk.TclError:
                        return  # Widget was destroyed
                    
                    try:
                        # Risk Metrics
                        risk = insights['risk_metrics']
                        advanced_risk = insights.get('advanced_risk_metrics', {})
                        performance = insights.get('performance_metrics', {})
                        
                        self.insights_text.insert(tk.END, "=" * 80 + "\n")
                        self.insights_text.insert(tk.END, "RISK METRICS\n")
                        self.insights_text.insert(tk.END, "=" * 80 + "\n")
                        self.insights_text.insert(tk.END,
                        f"Concentration Risk: {risk['concentration_risk']:.2f}%\n"
                        f"Win Rate: {risk['win_rate']:.2f}%\n"
                        f"Average P&L: ₹{risk['average_pnl']:,.2f}\n"
                        f"Total Positions: {risk['total_positions']}\n"
                        f"Winning Positions: {risk['winning_positions']}\n\n"
                        )
                        
                        # Advanced Risk Metrics
                        if advanced_risk:
                            self.insights_text.insert(tk.END, "=" * 80 + "\n")
                            self.insights_text.insert(tk.END, "ADVANCED RISK METRICS (Hedge Fund Level)\n")
                            self.insights_text.insert(tk.END, "=" * 80 + "\n")
                            
                            if 'var_95' in advanced_risk:
                                self.insights_text.insert(tk.END,
                                    f"Value at Risk (95%): {advanced_risk['var_95']:.2f}%\n"
                                    f"Value at Risk (99%): {advanced_risk['var_99']:.2f}%\n"
                                    f"Conditional VaR (95%): {advanced_risk['cvar_95']:.2f}%\n"
                                    f"Conditional VaR (99%): {advanced_risk['cvar_99']:.2f}%\n"
                                )
                            
                            if 'beta' in advanced_risk:
                                self.insights_text.insert(tk.END,
                                    f"Beta (vs Nifty): {advanced_risk['beta']:.4f}\n"
                                    f"Alpha (vs Nifty): {advanced_risk['alpha']:.4f}%\n"
                                )
                            
                            if 'portfolio_volatility' in advanced_risk:
                                self.insights_text.insert(tk.END,
                                    f"Portfolio Volatility: {advanced_risk['portfolio_volatility']:.2f}%\n"
                                )
                            
                            self.insights_text.insert(tk.END, "\n")
                        
                        # Performance Metrics
                        if performance:
                            self.insights_text.insert(tk.END, "=" * 80 + "\n")
                            self.insights_text.insert(tk.END, "PERFORMANCE METRICS\n")
                            self.insights_text.insert(tk.END, "=" * 80 + "\n")
                            
                            if 'sortino_ratio' in performance:
                                self.insights_text.insert(tk.END,
                                    f"Sortino Ratio: {performance['sortino_ratio']:.4f}\n"
                                )
                            
                            if 'calmar_ratio' in performance:
                                self.insights_text.insert(tk.END,
                                    f"Calmar Ratio: {performance['calmar_ratio']:.4f}\n"
                                )
                            
                            if 'information_ratio' in performance:
                                self.insights_text.insert(tk.END,
                                    f"Information Ratio: {performance['information_ratio']:.4f}\n"
                                )
                            
                            self.insights_text.insert(tk.END, "\n")
                    except tk.TclError:
                        return  # Widget was destroyed
                    
                    try:
                        # Stock Analysis
                        if insights['stock_analysis']:
                            self.insights_text.insert(tk.END, "=" * 80 + "\n")
                            self.insights_text.insert(tk.END, "STOCK POSITIONS ANALYSIS\n")
                            self.insights_text.insert(tk.END, "=" * 80 + "\n")
                            
                            for stock in insights['stock_analysis']:
                                self.insights_text.insert(tk.END, f"\n{stock['symbol']}:\n")
                                self.insights_text.insert(tk.END, 
                                    f"  P&L: ₹{stock['pnl']:,.2f} ({stock['pnl_percentage']:.2f}%)\n"
                                )
                                
                                # Technical signals
                                signals = stock['technical_signals']
                                if signals['rsi']['triggered']:
                                    self.insights_text.insert(tk.END, 
                                        f"  RSI: {signals['rsi']['reason']}\n"
                                    )
                                if signals['macd']['triggered']:
                                    self.insights_text.insert(tk.END,
                                        f"  MACD: {signals['macd']['reason']}\n"
                                    )
                                if signals['breakout']['triggered']:
                                    self.insights_text.insert(tk.END,
                                        f"  Breakout: {signals['breakout']['reason']}\n"
                                    )
                                
                                if stock['recommendation']:
                                    self.insights_text.insert(tk.END,
                                        f"  💡 Recommendation: {stock['recommendation']}\n"
                                    )
                    except tk.TclError:
                        return  # Widget was destroyed
                    
                    try:
                        # Options Analysis
                        if insights['options_analysis']:
                            self.insights_text.insert(tk.END, "\n" + "=" * 80 + "\n")
                            self.insights_text.insert(tk.END, "OPTIONS POSITIONS ANALYSIS\n")
                            self.insights_text.insert(tk.END, "=" * 80 + "\n")
                            
                            for opt in insights['options_analysis']:
                                self.insights_text.insert(tk.END,
                                    f"\n{opt['underlying']} {opt['option_type']} {opt['strike']}:\n"
                                    f"  Expiry: {opt['expiry']} ({opt['days_to_expiry']} days left)\n"
                                )
                                if opt['recommendation']:
                                    self.insights_text.insert(tk.END,
                                        f"  💡 Recommendation: {opt['recommendation']}\n"
                                    )
                    except tk.TclError:
                        return  # Widget was destroyed
                    
                    try:
                        # Recommendations
                        if insights['recommendations']:
                            self.insights_text.insert(tk.END, "\n" + "=" * 80 + "\n")
                            # Diversification Analysis
                            diversification = insights.get('diversification', {})
                            if diversification:
                                self.insights_text.insert(tk.END, "\n" + "="*80 + "\n")
                                self.insights_text.insert(tk.END, "DIVERSIFICATION ANALYSIS\n")
                                self.insights_text.insert(tk.END, "="*80 + "\n\n")
                                
                                div_score = diversification.get('diversification_score', 0)
                                div_status = "Excellent" if div_score > 80 else "Good" if div_score > 60 else "Fair" if div_score > 40 else "Poor"
                                self.insights_text.insert(tk.END, f"Diversification Score: {div_score:.1f}/100 ({div_status})\n\n")
                                
                                # Correlation matrix summary
                                high_corr = diversification.get('high_correlation_pairs', [])
                                if high_corr:
                                    self.insights_text.insert(tk.END, "High Correlation Pairs (>0.7):\n")
                                    for pair in high_corr[:5]:
                                        self.insights_text.insert(tk.END, f"  • {pair.get('symbol1', '')} ↔ {pair.get('symbol2', '')}: {pair.get('correlation', 0):.2f}\n")
                                    self.insights_text.insert(tk.END, "\n")
                                
                                # Sector concentration
                                sector_concentration = diversification.get('sector_concentration', {})
                                if sector_concentration:
                                    self.insights_text.insert(tk.END, "Sector Concentration:\n")
                                    for sector, weight in sorted(sector_concentration.items(), key=lambda x: x[1], reverse=True)[:5]:
                                        self.insights_text.insert(tk.END, f"  • {sector}: {weight*100:.1f}%\n")
                                    self.insights_text.insert(tk.END, "\n")
                                
                                # Recommendations
                                recommendations = diversification.get('recommendations', [])
                                if recommendations:
                                    self.insights_text.insert(tk.END, "Diversification Recommendations:\n")
                                    for rec in recommendations[:3]:
                                        self.insights_text.insert(tk.END, f"  • {rec}\n")
                                    self.insights_text.insert(tk.END, "\n")
                            
                            self.insights_text.insert(tk.END, "PORTFOLIO RECOMMENDATIONS\n")
                            self.insights_text.insert(tk.END, "=" * 80 + "\n")
                            for rec in insights['recommendations']:
                                self.insights_text.insert(tk.END, f"• {rec}\n")
                    except tk.TclError:
                        return  # Widget was destroyed
                
                self._safe_ui_update(update_ui)
            except Exception as e:
                logger.error(f"Error loading portfolio insights: {e}")
                def show_error():
                    # Check if widget still exists
                    if hasattr(self, 'insights_text') and self._safe_widget_check(self.insights_text):
                        try:
                            self.insights_text.delete(1.0, tk.END)
                            self.insights_text.insert(tk.END, f"Error loading insights: {str(e)}\n")
                        except tk.TclError:
                            pass  # Widget was destroyed
                self._safe_ui_update(show_error)
        
        threading.Thread(target=load_insights, daemon=True).start()
    
    def _refresh_portfolio_analysis(self):
        """Refresh portfolio analysis"""
        self._update_status("Refreshing portfolio...", ModernTheme.COLORS['warning'])
        self._load_portfolio_data_async()
        # Status will be updated by _load_portfolio_data_async when complete
    
    def _clear_all_portfolio(self):
        """Clear all portfolio entries"""
        # Confirm with user
        if not messagebox.askyesno(
            "Confirm Clear All",
            "Are you sure you want to delete ALL portfolio entries?\n\n"
            "This will remove:\n"
            "- All stock positions\n"
            "- All options positions\n"
            "- All portfolio analytics\n\n"
            "This action cannot be undone!",
            icon='warning'
        ):
            return
        
        # Double confirmation
        if not messagebox.askyesno(
            "Final Confirmation",
            "This will permanently delete all portfolio data.\n\n"
            "Are you absolutely sure?",
            icon='warning'
        ):
            return
        
        # Clear all positions
        result = self.portfolio.clear_all_positions()
        
        if result['total_deleted'] > 0:
            messagebox.showinfo(
                "Cleared",
                f"All portfolio entries cleared!\n\n"
                f"Deleted:\n"
                f"- {result['stocks_deleted']} stock position(s)\n"
                f"- {result['options_deleted']} options position(s)\n"
                f"- Total: {result['total_deleted']} position(s)"
            )
            # Refresh the display
            self._load_portfolio_data()
        else:
            messagebox.showinfo("No Data", "Portfolio was already empty.")
    
    def _show_add_stock_dialog(self):
        """Show dialog to add stock position"""
        dialog = tk.Toplevel(self.root)
        dialog.title("Add Stock Position")
        dialog.geometry("500x450")
        dialog.configure(bg=ModernTheme.COLORS['bg_main'])
        dialog.transient(self.root)
        dialog.grab_set()
        
        # Symbol with company name search
        symbol_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        symbol_frame.pack(pady=10, fill=tk.X, padx=20)
        
        tk.Label(symbol_frame, text="Company Name or Symbol:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(anchor='w')
        
        symbol_var = tk.StringVar()
        symbol_combo = ttk.Combobox(symbol_frame, textvariable=symbol_var, width=30)
        symbol_combo.pack(fill=tk.X, pady=5)
        
        # Initialize with empty list - will populate on search
        symbol_combo['values'] = []
        symbol_combo.bind('<KeyRelease>', lambda e: self._on_stock_dialog_search(symbol_combo, symbol_var))
        symbol_combo.bind('<<ComboboxSelected>>', lambda e: self._on_stock_dialog_selected(symbol_var))
        
        # Add placeholder text
        def on_focus_in(event):
            if symbol_combo.get() == "Type to search stocks...":
                symbol_combo.delete(0, tk.END)
        
        def on_focus_out(event):
            if not symbol_combo.get():
                symbol_combo.insert(0, "Type to search stocks...")
        
        symbol_combo.insert(0, "Type to search stocks...")
        symbol_combo.bind('<FocusIn>', on_focus_in)
        symbol_combo.bind('<FocusOut>', on_focus_out)
        
        # Quantity
        tk.Label(dialog, text="Quantity:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        qty_var = tk.StringVar()
        qty_entry = tk.Entry(dialog, textvariable=qty_var, width=30,
                           bg=ModernTheme.COLORS['bg_input'],
                           fg=ModernTheme.COLORS['text_primary'],
                           font=ModernTheme.FONTS['body'],
                           insertbackground=ModernTheme.COLORS['text_primary'])
        qty_entry.pack(pady=5)
        
        # Entry Price
        tk.Label(dialog, text="Entry Price (₹):", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        price_var = tk.StringVar()
        price_entry = tk.Entry(dialog, textvariable=price_var, width=30,
                             bg=ModernTheme.COLORS['bg_input'],
                             fg=ModernTheme.COLORS['text_primary'],
                             font=ModernTheme.FONTS['body'],
                             insertbackground=ModernTheme.COLORS['text_primary'])
        price_entry.pack(pady=5)
        
        # Entry Date
        tk.Label(dialog, text="Entry Date (YYYY-MM-DD, optional):", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        date_var = tk.StringVar()
        date_entry = tk.Entry(dialog, textvariable=date_var, width=30,
                            bg=ModernTheme.COLORS['bg_input'],
                            fg=ModernTheme.COLORS['text_primary'],
                            font=ModernTheme.FONTS['body'],
                            insertbackground=ModernTheme.COLORS['text_primary'])
        date_entry.pack(pady=5)
        
        # Notes
        tk.Label(dialog, text="Notes (optional):", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        notes_var = tk.StringVar()
        notes_entry = tk.Entry(dialog, textvariable=notes_var, width=30,
                             bg=ModernTheme.COLORS['bg_input'],
                             fg=ModernTheme.COLORS['text_primary'],
                             font=ModernTheme.FONTS['body'],
                             insertbackground=ModernTheme.COLORS['text_primary'])
        notes_entry.pack(pady=5)
        
        def save():
            try:
                symbol_input = symbol_var.get().strip()
                
                # Extract symbol from display format if it includes exchange info
                # Format might be: "Company Name (SYMBOL) [NSE]" or just "Company Name"
                if '[' in symbol_input and ']' in symbol_input:
                    # Extract the part before the bracket
                    symbol_input = symbol_input.split('[')[0].strip()
                extracted = extract_symbol_from_display_text(symbol_input)
                if extracted:
                    symbol_input = extracted
                
                # Convert company name to symbol if needed
                if symbol_input and not symbol_input.endswith('.NS') and not symbol_input.endswith('.BO') and not symbol_input.startswith('^'):
                    symbol = self.stock_lookup.get_symbol(symbol_input)
                    if symbol:
                        symbol_input = symbol
                    else:
                        messagebox.showerror("Error", f"Could not find symbol for: {symbol_input}")
                        return
                
                quantity = int(qty_var.get())
                entry_price = float(price_var.get())
                entry_date = date_var.get().strip() or None
                notes = notes_var.get().strip()
                
                if self.portfolio.add_stock_position(symbol_input, quantity, entry_price, entry_date, notes):
                    messagebox.showinfo("Success", "Stock position added!")
                    dialog.destroy()
                    self._load_portfolio_data()
                else:
                    messagebox.showerror("Error", "Failed to add stock position")
            except ValidationError as e:
                messagebox.showerror("Validation Error", f"Invalid input:\n{str(e)}")
            except ValueError:
                messagebox.showerror("Error", "Invalid input values. Please check your entries.")
            except Exception as e:
                logger.error(f"Error adding stock position: {e}", exc_info=True)
                messagebox.showerror("Error", f"Error: {str(e)}")
        
        btn_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        btn_frame.pack(pady=20)
        
        tk.Button(btn_frame, text="Add Position", command=save,
                 bg=ModernTheme.COLORS['bg_primary'],
                 fg=ModernTheme.COLORS['text_primary'],
                 font=ModernTheme.FONTS['body'],
                 relief=tk.FLAT, padx=20, pady=5).pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="Cancel", command=dialog.destroy,
                 bg=ModernTheme.COLORS['bg_input'],
                 fg=ModernTheme.COLORS['text_primary'],
                 font=ModernTheme.FONTS['body'],
                 relief=tk.FLAT, padx=20, pady=5).pack(side=tk.LEFT, padx=5)
    
    def _on_stock_dialog_search(self, combo, symbol_var):
        """Filter stock search in add stock dialog (debounced) - searches full database"""
        # Cancel previous debounce timer
        if hasattr(self, '_stock_dialog_search_timer') and self._stock_dialog_search_timer:
            self.root.after_cancel(self._stock_dialog_search_timer)
        
        # Schedule search after debounce delay
        def do_search():
            value = combo.get().strip()
            
            # If empty or just hint text, show empty
            if not value or value == "Type to search stocks...":
                combo['values'] = []
                return
            
            # Search full database (not limited to 1000)
            try:
                # Use stock_lookup.search() which searches the full database
                # Increase limit to show more results (up to 200 for better coverage)
                results = self.stock_lookup.search(value, limit=200)  # Get top 200 matches
                # Format: "Company Name (SYMBOL) [NSE/BSE]" to show exchange
                stock_names = []
                for result in results:
                    name = result['name']
                    symbol = result.get('symbol', '')
                    exchange = result.get('exchange', '')
                    # Format: "Company Name (SYMBOL) [NSE]" or just "Company Name (SYMBOL)" if exchange not available
                    if exchange:
                        display_name = f"{name} ({format_symbol_display(symbol)}) [{exchange}]"
                    else:
                        display_name = f"{name} ({format_symbol_display(symbol)})"
                    stock_names.append(display_name)
                combo['values'] = stock_names
                
                # If no results, try searching by symbol as well
                if not stock_names and len(value) >= 2:
                    # Try direct symbol search
                    # Search by symbol using SQLite
                    all_stocks = self.stock_lookup.get_all_stocks()
                    for stock in all_stocks:
                        symbol = stock.get('symbol', '')
                        name = stock.get('name', '')
                        if value.upper() in symbol.upper():
                            stock_names.append(name)
                            if len(stock_names) >= 50:  # Limit symbol search results
                                break
                    if stock_names:
                        combo['values'] = stock_names[:200]
            except Exception as e:
                logger.error(f"Error searching stocks: {e}")
                combo['values'] = []
        
        self._stock_dialog_search_timer = self.root.after(self._search_debounce_delay, do_search)
    
    def _on_stock_dialog_selected(self, symbol_var):
        """Auto-fill symbol when company name is selected"""
        selected_text = symbol_var.get()
        if selected_text:
            # Extract symbol from display format if it includes exchange info
            # Format might be: "Company Name (SYMBOL) [NSE]" or just "Company Name"
            symbol = extract_symbol_from_display_text(selected_text)
            
            # If we couldn't extract symbol, try lookup by name
            if not symbol:
                # Remove exchange info if present
                name_part = selected_text.split('[')[0].strip() if '[' in selected_text else selected_text
                symbol = self.stock_lookup.get_symbol(name_part)
            
            # Keep company name visible but store symbol
            # Symbol will be converted in save()
    
    def _normalize_expiry_date(self, expiry_date: str) -> Optional[str]:
        """
        Normalize expiry date to YYYY-MM-DD format
        Handles various input formats including NSE format (DD-MMM-YYYY)
        
        Args:
            expiry_date: Date string in various formats
            
        Returns:
            Date string in YYYY-MM-DD format, or None if invalid
        """
        if not expiry_date or not isinstance(expiry_date, str):
            return None
        
        expiry_date = expiry_date.strip()
        if not expiry_date:
            return None
        
        # If already in YYYY-MM-DD format, return as is
        if re.match(r'^\d{4}-\d{2}-\d{2}$', expiry_date):
            try:
                datetime.strptime(expiry_date, '%Y-%m-%d')
                return expiry_date
            except ValueError:
                pass
        
        # Try various date formats
        date_formats = [
            '%d-%b-%Y',      # 25-Nov-2025 (NSE format)
            '%d-%B-%Y',      # 25-November-2025
            '%Y-%m-%d',      # 2025-11-25
            '%Y-%m-%dT%H:%M:%S',  # 2025-11-25T10:30:00
            '%d-%m-%Y',      # 25-11-2025
            '%m/%d/%Y',      # 11/25/2025
            '%d/%m/%Y',      # 25/11/2025
        ]
        
        # Clean the date string (remove time if present)
        date_str = expiry_date.split('T')[0].strip()
        
        for fmt in date_formats:
            try:
                dt = datetime.strptime(date_str, fmt)
                return dt.strftime('%Y-%m-%d')
            except ValueError:
                continue
        
        return None
    
    def _show_add_options_dialog(self):
        """Show dialog to add options position with leg details"""
        dialog = tk.Toplevel(self.root)
        dialog.title("Add Options Position")
        dialog.geometry("600x750")
        dialog.configure(bg=ModernTheme.COLORS['bg_main'])
        dialog.transient(self.root)
        dialog.grab_set()
        
        # Underlying Symbol with search
        symbol_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        symbol_frame.pack(pady=10, fill=tk.X, padx=20)
        
        tk.Label(symbol_frame, text="Underlying Symbol:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(anchor='w')
        
        underlying_search_frame = tk.Frame(symbol_frame, bg=ModernTheme.COLORS['bg_main'])
        underlying_search_frame.pack(fill=tk.X, pady=5)
        
        underlying_var = tk.StringVar()
        underlying_combo = ttk.Combobox(underlying_search_frame, textvariable=underlying_var, width=25)
        underlying_combo.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        
        # Initialize with empty list - will populate on search
        underlying_combo['values'] = []
        underlying_combo.bind('<KeyRelease>', lambda e: self._on_options_underlying_search(underlying_combo))
        
        # Load button
        load_btn = tk.Button(underlying_search_frame, text="Load Chain", 
                           command=lambda: self._load_options_chain_for_dialog(
                               underlying_var, strike_var, expiry_var, price_var, opt_type_var, dialog),
                           bg=ModernTheme.COLORS['bg_primary'],
                           fg=ModernTheme.COLORS['text_primary'],
                           font=ModernTheme.FONTS['small'], relief=tk.FLAT, padx=10)
        load_btn.pack(side=tk.LEFT)
        
        # Option Type - Improved contrast
        tk.Label(dialog, text="Option Type:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        opt_type_var = tk.StringVar(value="CE")
        opt_type_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        opt_type_frame.pack(pady=5)
        
        ce_radio = tk.Radiobutton(opt_type_frame, text="Call (CE)", variable=opt_type_var, 
                      value="CE", bg=ModernTheme.COLORS['bg_main'],
                      fg=ModernTheme.COLORS['text_primary'],
                      selectcolor=ModernTheme.COLORS['bg_input'],
                      activebackground=ModernTheme.COLORS['bg_main'],
                      activeforeground=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body'])
        ce_radio.pack(side=tk.LEFT, padx=10)
        
        pe_radio = tk.Radiobutton(opt_type_frame, text="Put (PE)", variable=opt_type_var, 
                      value="PE", bg=ModernTheme.COLORS['bg_main'],
                      fg=ModernTheme.COLORS['text_primary'],
                      selectcolor=ModernTheme.COLORS['bg_input'],
                      activebackground=ModernTheme.COLORS['bg_main'],
                      activeforeground=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body'])
        pe_radio.pack(side=tk.LEFT, padx=10)
        
        # Strike Price with dropdown
        strike_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        strike_frame.pack(pady=10, fill=tk.X, padx=20)
        
        tk.Label(strike_frame, text="Strike Price:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(anchor='w')
        strike_var = tk.StringVar()
        strike_combo = ttk.Combobox(strike_frame, textvariable=strike_var, width=30)
        strike_combo.pack(fill=tk.X, pady=5)
        
        # Expiry Date with dropdown
        expiry_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        expiry_frame.pack(pady=10, fill=tk.X, padx=20)
        
        tk.Label(expiry_frame, text="Expiry Date (YYYY-MM-DD):", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(anchor='w')
        expiry_var = tk.StringVar()
        expiry_combo = ttk.Combobox(expiry_frame, textvariable=expiry_var, width=30)
        expiry_combo.pack(fill=tk.X, pady=5)
        
        # Quantity (positive for long, negative for short)
        tk.Label(dialog, text="Quantity (positive=long, negative=short):", 
                bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        qty_var = tk.StringVar()
        qty_entry = tk.Entry(dialog, textvariable=qty_var, width=30,
                           bg=ModernTheme.COLORS['bg_input'],
                           fg=ModernTheme.COLORS['text_primary'],
                           font=ModernTheme.FONTS['body'],
                           insertbackground=ModernTheme.COLORS['text_primary'])
        qty_entry.pack(pady=5)
        
        # Entry Price
        tk.Label(dialog, text="Entry Price (₹ per contract):", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        price_var = tk.StringVar()
        price_entry = tk.Entry(dialog, textvariable=price_var, width=30,
                             bg=ModernTheme.COLORS['bg_input'],
                             fg=ModernTheme.COLORS['text_primary'],
                             font=ModernTheme.FONTS['body'],
                             insertbackground=ModernTheme.COLORS['text_primary'])
        price_entry.pack(pady=5)
        
        # Strategy Name (optional, for multi-leg)
        tk.Label(dialog, text="Strategy Name (optional, e.g., Straddle, Strangle):", 
                bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        strategy_var = tk.StringVar()
        strategy_entry = tk.Entry(dialog, textvariable=strategy_var, width=30,
                                bg=ModernTheme.COLORS['bg_input'],
                                fg=ModernTheme.COLORS['text_primary'],
                                font=ModernTheme.FONTS['body'],
                                insertbackground=ModernTheme.COLORS['text_primary'])
        strategy_entry.pack(pady=5)
        
        # Leg Type - Improved contrast
        tk.Label(dialog, text="Leg Type:", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        leg_type_var = tk.StringVar(value="single")
        leg_type_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        leg_type_frame.pack(pady=5)
        
        single_radio = tk.Radiobutton(leg_type_frame, text="Single", variable=leg_type_var, 
                      value="single", bg=ModernTheme.COLORS['bg_main'],
                      fg=ModernTheme.COLORS['text_primary'],
                      selectcolor=ModernTheme.COLORS['bg_input'],
                      activebackground=ModernTheme.COLORS['bg_main'],
                      activeforeground=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body'])
        single_radio.pack(side=tk.LEFT, padx=5)
        
        long_radio = tk.Radiobutton(leg_type_frame, text="Long", variable=leg_type_var, 
                      value="long", bg=ModernTheme.COLORS['bg_main'],
                      fg=ModernTheme.COLORS['text_primary'],
                      selectcolor=ModernTheme.COLORS['bg_input'],
                      activebackground=ModernTheme.COLORS['bg_main'],
                      activeforeground=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body'])
        long_radio.pack(side=tk.LEFT, padx=5)
        
        short_radio = tk.Radiobutton(leg_type_frame, text="Short", variable=leg_type_var, 
                      value="short", bg=ModernTheme.COLORS['bg_main'],
                      fg=ModernTheme.COLORS['text_primary'],
                      selectcolor=ModernTheme.COLORS['bg_input'],
                      activebackground=ModernTheme.COLORS['bg_main'],
                      activeforeground=ModernTheme.COLORS['text_primary'],
                      font=ModernTheme.FONTS['body'])
        short_radio.pack(side=tk.LEFT, padx=5)
        
        # Notes
        tk.Label(dialog, text="Notes (optional):", bg=ModernTheme.COLORS['bg_main'],
                fg=ModernTheme.COLORS['text_primary'], font=ModernTheme.FONTS['body']).pack(pady=(10, 5))
        notes_var = tk.StringVar()
        notes_entry = tk.Entry(dialog, textvariable=notes_var, width=30,
                             bg=ModernTheme.COLORS['bg_input'],
                             fg=ModernTheme.COLORS['text_primary'],
                             font=ModernTheme.FONTS['body'],
                             insertbackground=ModernTheme.COLORS['text_primary'])
        notes_entry.pack(pady=5)
        
        # Store references for auto-population
        dialog.strike_combo = strike_combo
        dialog.expiry_combo = expiry_combo
        
        def save():
            try:
                underlying = underlying_var.get().strip()
                # Extract symbol from display format if it includes exchange info
                if underlying:
                    # Check if it's in display format: "Company Name (SYMBOL) [NSE]"
                    extracted = extract_symbol_from_display_text(underlying)
                    if extracted:
                        underlying = extracted
                    # Convert company name to symbol if needed
                    elif not underlying.endswith('.NS') and not underlying.endswith('.BO') and not underlying.startswith('^'):
                        # Remove exchange info if present
                        name_part = underlying.split('[')[0].strip() if '[' in underlying else underlying
                        symbol = self.stock_lookup.get_symbol(name_part)
                        if symbol:
                            underlying = symbol
                
                opt_type = opt_type_var.get()
                strike = float(strike_var.get())
                expiry = expiry_var.get().strip()
                
                # Convert expiry date to YYYY-MM-DD format if needed
                # NSE option chain returns dates in DD-MMM-YYYY format (e.g., "25-Nov-2025")
                expiry = self._normalize_expiry_date(expiry)
                if not expiry:
                    messagebox.showerror("Error", "Invalid expiry date format. Please use YYYY-MM-DD format (e.g., 2025-11-25)")
                    return
                
                quantity = int(qty_var.get())
                entry_price = float(price_var.get())
                strategy = strategy_var.get().strip() or ""
                leg_type = leg_type_var.get()
                notes = notes_var.get().strip()
                
                if self.portfolio.add_options_position(
                    underlying, opt_type, strike, expiry, quantity, entry_price,
                    leg_type, strategy, None, notes
                ):
                    messagebox.showinfo("Success", "Options position added!")
                    dialog.destroy()
                    self._load_portfolio_data()
                else:
                    messagebox.showerror("Error", "Failed to add options position")
            except ValidationError as e:
                messagebox.showerror("Validation Error", f"Invalid input:\n{str(e)}")
            except ValueError:
                messagebox.showerror("Error", "Invalid input values. Please check your entries.")
            except Exception as e:
                logger.error(f"Error adding options position: {e}", exc_info=True)
                messagebox.showerror("Error", f"Error: {str(e)}")
        
        btn_frame = tk.Frame(dialog, bg=ModernTheme.COLORS['bg_main'])
        btn_frame.pack(pady=20)
        
        tk.Button(btn_frame, text="Add Position", command=save,
                 bg=ModernTheme.COLORS['bg_primary'],
                 fg=ModernTheme.COLORS['text_primary'],
                 font=ModernTheme.FONTS['body'],
                 relief=tk.FLAT, padx=20, pady=5).pack(side=tk.LEFT, padx=5)
        tk.Button(btn_frame, text="Cancel", command=dialog.destroy,
                 bg=ModernTheme.COLORS['bg_input'],
                 fg=ModernTheme.COLORS['text_primary'],
                 font=ModernTheme.FONTS['body'],
                 relief=tk.FLAT, padx=20, pady=5).pack(side=tk.LEFT, padx=5)
    
    def _on_options_underlying_search(self, combo):
        """Filter options underlying search combobox (debounced) - respects exchange preference"""
        # Cancel previous debounce timer
        if hasattr(self, '_options_underlying_search_timer') and self._options_underlying_search_timer:
            self.root.after_cancel(self._options_underlying_search_timer)
        
        # Schedule search after debounce delay
        def do_search():
            value = combo.get().strip()
            if not value:
                combo['values'] = []
            else:
                # Use stock_lookup.search() which respects exchange preference
                try:
                    results = self.stock_lookup.search(value, limit=50)
                    stock_names = []
                    for result in results:
                        name = result['name']
                        symbol = result.get('symbol', '')
                        exchange = result.get('exchange', '')
                        if exchange:
                            display_name = f"{name} ({format_symbol_display(symbol)}) [{exchange}]"
                        else:
                            display_name = f"{name} ({format_symbol_display(symbol)})"
                        stock_names.append(display_name)
                    combo['values'] = stock_names if stock_names else []
                except Exception as e:
                    logger.error(f"Error in options underlying search: {e}")
                    # Fallback
                    all_stocks = self._get_cached_stock_list(1000)
                    filtered = [stock['name'] for stock in all_stocks 
                               if value.lower() in stock['name'].lower()][:50]
                    combo['values'] = filtered
        
        self._options_underlying_search_timer = self.root.after(self._search_debounce_delay, do_search)
    
    def _load_options_chain_for_dialog(self, underlying_var, strike_var, expiry_var, 
                                       price_var, opt_type_var, dialog):
        """Load option chain and auto-populate fields"""
        underlying = underlying_var.get().strip()
        if not underlying:
            messagebox.showwarning("Input Required", "Please enter an underlying symbol")
            return
        
        # Extract symbol from display format if it includes exchange info
        if underlying:
            # Check if it's in display format: "Company Name (SYMBOL) [NSE]"
            extracted = extract_symbol_from_display_text(underlying)
            if extracted:
                underlying = extracted
                underlying_var.set(underlying)
            # Convert company name to symbol if needed
            elif not underlying.endswith('.NS') and not underlying.endswith('.BO') and not underlying.startswith('^'):
                # Remove exchange info if present
                name_part = underlying.split('[')[0].strip() if '[' in underlying else underlying
                symbol = self.stock_lookup.get_symbol(name_part)
                if symbol:
                    underlying = symbol
                    underlying_var.set(underlying)
        
        def load_chain():
            try:
                option_data = self.data_loader.get_option_chain(underlying)
                if not option_data:
                    self._safe_ui_update(lambda: messagebox.showerror("Error", "Could not load option chain"))
                    return
                
                records = option_data.get('records', {})
                data = records.get('data', [])
                
                if not data:
                    self._safe_ui_update(lambda: messagebox.showerror("Error", "No option chain data available"))
                    return
                
                # Extract expiry dates
                expiry_dates = sorted(set(item.get('expiryDate') for item in data if item.get('expiryDate')))
                
                # Extract strikes for selected expiry (default to nearest)
                nearest_expiry = expiry_dates[0] if expiry_dates else None
                strikes = sorted(set(item.get('strikePrice', 0) for item in data 
                                   if item.get('expiryDate') == nearest_expiry and item.get('strikePrice', 0) > 0))
                
                # Get current price for selected option type and strike
                opt_type = opt_type_var.get()
                current_price = 0
                if strikes and nearest_expiry:
                    # Find ATM strike (closest to underlying value)
                    underlying_value = records.get('underlyingValue', 0)
                    if underlying_value:
                        atm_strike = min(strikes, key=lambda x: abs(x - underlying_value))
                        for item in data:
                            if (item.get('strikePrice') == atm_strike and 
                                item.get('expiryDate') == nearest_expiry):
                                option = item.get(opt_type, {})
                                if option:
                                    current_price = option.get('lastPrice', 0) or option.get('bidPrice', 0) or 0
                                    break
                
                def update_ui():
                    # Get underlying value for ATM calculation
                    underlying_value = records.get('underlyingValue', 0)
                    
                    # Populate expiry dates
                    dialog.expiry_combo['values'] = expiry_dates
                    if nearest_expiry:
                        expiry_var.set(nearest_expiry)
                    
                    # Populate strikes
                    dialog.strike_combo['values'] = [str(s) for s in strikes]
                    if strikes:
                        # Set to ATM strike
                        if underlying_value:
                            atm_strike = min(strikes, key=lambda x: abs(x - underlying_value))
                            strike_var.set(str(atm_strike))
                        else:
                            strike_var.set(str(strikes[len(strikes)//2]))  # Middle strike
                    
                    # Set current price
                    if current_price > 0:
                        price_var.set(str(current_price))
                    
                    messagebox.showinfo("Loaded", f"Option chain loaded! Found {len(strikes)} strikes and {len(expiry_dates)} expiry dates.")
                
                self._safe_ui_update(update_ui)
                
            except Exception as e:
                logger.error(f"Error loading option chain: {e}")
                err_msg = str(e)
                self._safe_ui_update(lambda: messagebox.showerror("Error", f"Error loading option chain: {err_msg}"))
        
        threading.Thread(target=load_chain, daemon=True).start()


# ============================================================================
# MAIN ENTRY POINT
# ============================================================================

def main():
    root = tk.Tk()
    QuantDeskApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

