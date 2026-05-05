"""
PORTO · Stock Tracker v1.0
Tkinter + yfinance  |  Real-time stock & crypto dashboard
"""

import tkinter as tk
from tkinter import ttk
import threading
import datetime

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
import matplotlib.dates as mdates
import matplotlib.ticker as mticker
import matplotlib.pyplot as plt

import yfinance as yf

# ─── WATCHLIST ────────────────────────────────────────────────────────────────
WATCHLIST = [
    {"name": "BBCA",    "ticker": "BBCA.JK",  "label": "Bank Central Asia",     "currency": "IDR"},
    {"name": "TSMC",    "ticker": "TSM",       "label": "Taiwan Semiconductor",  "currency": "USD"},
    {"name": "Bitcoin", "ticker": "BTC-USD",   "label": "Bitcoin",               "currency": "USD"},
    {"name": "NVIDIA",  "ticker": "NVDA",      "label": "NVIDIA Corp",           "currency": "USD"},
    {"name": "Apple",   "ticker": "AAPL",      "label": "Apple Inc",             "currency": "USD"},
    {"name": "Telkom",  "ticker": "TLKM.JK",   "label": "Telkom Indonesia",      "currency": "IDR"},
]

# period label, yfinance period, yfinance interval
PERIODS = [
    ("1D",  "1d",  "5m"),
    ("1W",  "5d",  "30m"),
    ("1M",  "1mo", "1d"),
    ("3M",  "3mo", "1d"),
    ("1Y",  "1y",  "1wk"),
]

AUTO_REFRESH_MS = 60_000  # 60 seconds

# ─── PALETTE ──────────────────────────────────────────────────────────────────
BG      = "#0d0d1a"
CARD    = "#13132a"
PANEL   = "#1c1c38"
SEL     = "#252550"
ACCENT  = "#7c6af7"
GREEN   = "#00e5a0"
RED     = "#ff5252"
YELLOW  = "#ffd740"
TEXT    = "#e8eaf6"
MUTED   = "#6b7280"
BORDER  = "#2a2a50"

# ─── HELPERS ──────────────────────────────────────────────────────────────────
def fmt_price(price, currency):
    if price is None:
        return "—"
    if currency == "IDR":
        return f"Rp {price:,.0f}"
    if price >= 1_000:
        return f"${price:,.2f}"
    return f"${price:.4f}"


def fmt_change(change_pct):
    if change_pct is None:
        return "—", MUTED
    arrow = "▲" if change_pct >= 0 else "▼"
    color = GREEN if change_pct >= 0 else RED
    return f"{arrow} {abs(change_pct):.2f}%", color


def fmt_volume(vol):
    if vol is None:
        return "—"
    if vol >= 1_000_000_000:
        return f"{vol/1_000_000_000:.2f}B"
    if vol >= 1_000_000:
        return f"{vol/1_000_000:.2f}M"
    if vol >= 1_000:
        return f"{vol/1_000:.1f}K"
    return str(int(vol))


# ─── STOCK CARD (sidebar) ─────────────────────────────────────────────────────
class StockCard(tk.Frame):
    def __init__(self, parent, stock, on_click):
        super().__init__(parent, bg=CARD, cursor="hand2")
        self.stock    = stock
        self.on_click = on_click

        # Ticker label
        self.name_lbl = tk.Label(self, text=stock["name"], bg=CARD,
                                 fg=TEXT, font=("Segoe UI", 11, "bold"), anchor="w")
        self.name_lbl.pack(fill="x", padx=14, pady=(10, 0))

        # Company label
        self.sub_lbl = tk.Label(self, text=stock["label"], bg=CARD,
                                fg=MUTED, font=("Segoe UI", 8), anchor="w")
        self.sub_lbl.pack(fill="x", padx=14)

        # Price row
        row = tk.Frame(self, bg=CARD)
        row.pack(fill="x", padx=14, pady=(4, 10))

        self.price_lbl  = tk.Label(row, text="…", bg=CARD, fg=TEXT,
                                   font=("Segoe UI", 10, "bold"), anchor="w")
        self.price_lbl.pack(side="left")

        self.change_lbl = tk.Label(row, text="", bg=CARD, fg=MUTED,
                                   font=("Segoe UI", 9), anchor="e")
        self.change_lbl.pack(side="right")

        tk.Frame(self, bg=BORDER, height=1).pack(fill="x")

        # Bind clicks on all children
        for w in [self, self.name_lbl, self.sub_lbl, row,
                  self.price_lbl, self.change_lbl]:
            w.bind("<Button-1>", self._click)

    def _click(self, _=None):
        self.on_click(self.stock)

    def update_price(self, price, change_pct):
        self.price_lbl.config(text=fmt_price(price, self.stock["currency"]))
        txt, col = fmt_change(change_pct)
        self.change_lbl.config(text=txt, fg=col)

    def set_selected(self, selected):
        bg = SEL if selected else CARD
        widgets = [self, self.name_lbl, self.sub_lbl, self.price_lbl, self.change_lbl]
        for w in widgets:
            w.config(bg=bg)
        # also fix inner row frames
        for child in self.winfo_children():
            try:
                child.config(bg=bg)
            except tk.TclError:
                pass


# ─── MAIN APP ─────────────────────────────────────────────────────────────────
class StockTrackerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("PORTO · Stock Tracker")
        self.root.geometry("1150x700")
        self.root.minsize(900, 580)
        self.root.configure(bg=BG)

        self.selected_stock  = WATCHLIST[0]
        self.selected_period = PERIODS[2]   # default 1M
        self.cards: dict[str, StockCard] = {}
        self.price_cache: dict[str, tuple] = {}

        self._build_ui()
        self._refresh_all_prices()
        self._load_chart()

    # ── UI BUILD ──────────────────────────────────────────────────────────────
    def _build_ui(self):
        # Header
        hdr = tk.Frame(self.root, bg=CARD, height=58)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)

        tk.Label(hdr, text="⬡  PORTO", bg=CARD, fg=ACCENT,
                 font=("Segoe UI", 16, "bold")).pack(side="left", padx=20)
        tk.Label(hdr, text="Stock & Crypto Tracker", bg=CARD, fg=MUTED,
                 font=("Segoe UI", 10)).pack(side="left")

        self.update_lbl = tk.Label(hdr, text="", bg=CARD, fg=MUTED,
                                   font=("Segoe UI", 9))
        self.update_lbl.pack(side="right", padx=10)

        tk.Button(hdr, text="⟳  Refresh", bg=ACCENT, fg="#fff",
                  font=("Segoe UI", 10, "bold"), relief="flat",
                  padx=16, pady=5, cursor="hand2",
                  command=self._on_refresh).pack(side="right", padx=(0, 16), pady=10)

        # Body
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True)

        # ── Sidebar
        side = tk.Frame(body, bg=CARD, width=230)
        side.pack(side="left", fill="y")
        side.pack_propagate(False)

        tk.Label(side, text="  WATCHLIST", bg=CARD, fg=MUTED,
                 font=("Segoe UI", 8, "bold")).pack(anchor="w", pady=(14, 6))

        for stock in WATCHLIST:
            card = StockCard(side, stock, self._on_stock_select)
            card.pack(fill="x")
            self.cards[stock["ticker"]] = card

        self.cards[WATCHLIST[0]["ticker"]].set_selected(True)

        # ── Main panel
        main = tk.Frame(body, bg=BG)
        main.pack(side="left", fill="both", expand=True)

        # Stock name + ticker
        info_row = tk.Frame(main, bg=BG)
        info_row.pack(fill="x", padx=24, pady=(18, 0))

        self.name_lbl = tk.Label(info_row, text="", bg=BG, fg=TEXT,
                                 font=("Segoe UI", 20, "bold"))
        self.name_lbl.pack(side="left")

        self.ticker_lbl = tk.Label(info_row, text="", bg=BG, fg=MUTED,
                                   font=("Segoe UI", 11))
        self.ticker_lbl.pack(side="left", padx=(10, 0), pady=(4, 0))

        # Main price + change
        price_row = tk.Frame(main, bg=BG)
        price_row.pack(fill="x", padx=24, pady=(6, 0))

        self.price_lbl = tk.Label(price_row, text="—", bg=BG, fg=TEXT,
                                  font=("Segoe UI", 32, "bold"))
        self.price_lbl.pack(side="left")

        self.change_lbl = tk.Label(price_row, text="", bg=BG, fg=MUTED,
                                   font=("Segoe UI", 14, "bold"))
        self.change_lbl.pack(side="left", padx=(14, 0), pady=(12, 0))

        # Period buttons
        per_row = tk.Frame(main, bg=BG)
        per_row.pack(fill="x", padx=20, pady=(14, 0))

        self.period_btns: dict[str, tk.Button] = {}
        for lbl, period, interval in PERIODS:
            is_default = (lbl == "1M")
            btn = tk.Button(per_row, text=lbl,
                            bg=ACCENT if is_default else PANEL, fg=TEXT,
                            font=("Segoe UI", 9, "bold"),
                            relief="flat", padx=14, pady=5, cursor="hand2",
                            command=lambda t=(lbl, period, interval): self._on_period(t))
            btn.pack(side="left", padx=3)
            self.period_btns[lbl] = btn

        # Chart
        chart_frame = tk.Frame(main, bg=BG)
        chart_frame.pack(fill="both", expand=True, padx=20, pady=(10, 0))

        self.fig = Figure(figsize=(8, 3.8), dpi=100, facecolor=BG)
        self.ax  = self.fig.add_subplot(111)
        self._style_axes()

        self.canvas = FigureCanvasTkAgg(self.fig, master=chart_frame)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)

        # Stats row
        stats_row = tk.Frame(main, bg=BG)
        stats_row.pack(fill="x", padx=20, pady=(8, 14))

        self.stat_vals: dict[str, tk.Label] = {}
        for key in ["Open", "High", "Low", "Volume", "Mkt Cap"]:
            f = tk.Frame(stats_row, bg=PANEL, padx=14, pady=8)
            f.pack(side="left", padx=4)
            tk.Label(f, text=key, bg=PANEL, fg=MUTED,
                     font=("Segoe UI", 8)).pack(anchor="w")
            lbl = tk.Label(f, text="—", bg=PANEL, fg=TEXT,
                           font=("Segoe UI", 10, "bold"))
            lbl.pack(anchor="w")
            self.stat_vals[key] = lbl

        # Status bar
        self.status_lbl = tk.Label(
            self.root,
            text="Ready · Data by Yahoo Finance",
            bg=CARD, fg=MUTED, font=("Segoe UI", 8), anchor="w", padx=16, pady=5)
        self.status_lbl.pack(fill="x", side="bottom")

        self._refresh_header_display()

    # ── STYLE HELPERS ─────────────────────────────────────────────────────────
    def _style_axes(self):
        self.ax.set_facecolor(BG)
        self.ax.tick_params(colors=MUTED, labelsize=8)
        for spine in self.ax.spines.values():
            spine.set_color(BORDER)
        self.ax.grid(True, color=BORDER, linewidth=0.5, alpha=0.6)
        self.fig.tight_layout(pad=1.2)

    # ── DISPLAY REFRESH ───────────────────────────────────────────────────────
    def _refresh_header_display(self):
        s = self.selected_stock
        self.name_lbl.config(text=s["label"])
        self.ticker_lbl.config(text=f"({s['ticker']})")

        cached = self.price_cache.get(s["ticker"])
        if cached:
            price, chg = cached
            self.price_lbl.config(text=fmt_price(price, s["currency"]))
            txt, col = fmt_change(chg)
            self.change_lbl.config(text=txt, fg=col)
        else:
            self.price_lbl.config(text="…")
            self.change_lbl.config(text="")

    # ── EVENT HANDLERS ────────────────────────────────────────────────────────
    def _on_stock_select(self, stock):
        for card in self.cards.values():
            card.set_selected(False)
        self.selected_stock = stock
        self.cards[stock["ticker"]].set_selected(True)
        self._refresh_header_display()
        self._load_chart()

    def _on_period(self, period_tuple):
        lbl, _, _ = period_tuple
        self.selected_period = period_tuple
        for k, btn in self.period_btns.items():
            btn.config(bg=ACCENT if k == lbl else PANEL)
        self._load_chart()

    def _on_refresh(self):
        self._refresh_all_prices()
        self._load_chart()

    # ── DATA FETCHING (threaded) ───────────────────────────────────────────────
    def _refresh_all_prices(self):
        self.status_lbl.config(text="Fetching prices…")

        def fetch():
            for stock in WATCHLIST:
                try:
                    info  = yf.Ticker(stock["ticker"]).fast_info
                    price = info.last_price
                    prev  = info.previous_close
                    chg   = ((price - prev) / prev * 100) if price and prev else None
                    self.price_cache[stock["ticker"]] = (price, chg)
                    self.root.after(0, lambda s=stock, p=price, c=chg:
                                    self.cards[s["ticker"]].update_price(p, c))
                except Exception as e:
                    print(f"Price fetch error [{stock['ticker']}]: {e}")

            now = datetime.datetime.now().strftime("%H:%M:%S")
            self.root.after(0, lambda: self.update_lbl.config(text=f"Updated {now}"))
            self.root.after(0, lambda: self.status_lbl.config(
                text="Ready · Data by Yahoo Finance · Auto-refresh 60s"))
            self.root.after(0, self._refresh_header_display)

        threading.Thread(target=fetch, daemon=True).start()
        self.root.after(AUTO_REFRESH_MS, self._refresh_all_prices)

    def _load_chart(self):
        s = self.selected_stock
        self.status_lbl.config(text=f"Loading chart — {s['name']}…")

        def fetch():
            try:
                lbl, period, interval = self.selected_period
                hist = yf.Ticker(s["ticker"]).history(period=period, interval=interval)
                if hist.empty:
                    self.root.after(0, lambda: self.status_lbl.config(text="No chart data."))
                    return
                self.root.after(0, lambda h=hist: self._draw_chart(h))
                self.root.after(0, lambda h=hist: self._update_stats(h))
            except Exception as e:
                print(f"Chart error [{s['ticker']}]: {e}")
                self.root.after(0, lambda: self.status_lbl.config(text=f"Chart error: {e}"))

        threading.Thread(target=fetch, daemon=True).start()

    # ── CHART DRAWING ─────────────────────────────────────────────────────────
    def _draw_chart(self, hist):
        self.ax.clear()
        self._style_axes()

        closes = hist["Close"]
        dates  = hist.index

        up    = closes.iloc[-1] >= closes.iloc[0]
        color = GREEN if up else RED

        self.ax.plot(dates, closes, color=color, linewidth=2, zorder=3)
        self.ax.fill_between(dates, closes, closes.min() * 0.999,
                             color=color, alpha=0.12, zorder=2)

        # X axis format
        lbl = self.selected_period[0]
        if lbl == "1D":
            self.ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
        elif lbl == "1W":
            self.ax.xaxis.set_major_formatter(mdates.DateFormatter("%a %d"))
        else:
            self.ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b '%y" if lbl == "1Y" else "%d %b"))

        # Y axis format
        curr = self.selected_stock["currency"]
        if curr == "IDR":
            self.ax.yaxis.set_major_formatter(
                mticker.FuncFormatter(lambda x, _: f"Rp {x:,.0f}"))
        elif closes.max() >= 1_000:
            self.ax.yaxis.set_major_formatter(
                mticker.FuncFormatter(lambda x, _: f"${x:,.0f}"))
        else:
            self.ax.yaxis.set_major_formatter(
                mticker.FuncFormatter(lambda x, _: f"${x:,.2f}"))

        self.fig.autofmt_xdate(rotation=25)
        self.fig.tight_layout(pad=1.2)
        self.canvas.draw()
        self.status_lbl.config(text="Ready · Data by Yahoo Finance")

    # ── STATS UPDATE ──────────────────────────────────────────────────────────
    def _update_stats(self, hist):
        s    = self.selected_stock
        curr = s["currency"]
        last = hist.iloc[-1]

        self.stat_vals["Open"].config(text=fmt_price(last.get("Open"), curr))
        self.stat_vals["High"].config(text=fmt_price(hist["High"].max(), curr))
        self.stat_vals["Low"].config(text=fmt_price(hist["Low"].min(), curr))
        self.stat_vals["Volume"].config(text=fmt_volume(last.get("Volume")))

        # Market cap (best effort)
        try:
            mc = yf.Ticker(s["ticker"]).fast_info.market_cap
            self.stat_vals["Mkt Cap"].config(text=fmt_volume(mc) if mc else "—")
        except Exception:
            self.stat_vals["Mkt Cap"].config(text="—")


# ─── ENTRY POINT ──────────────────────────────────────────────────────────────
if __name__ == "__main__":
    root = tk.Tk()
    root.configure(bg=BG)

    # Try to set app icon color via title bar (Windows)
    try:
        root.iconbitmap(default="")
    except Exception:
        pass

    app = StockTrackerApp(root)
    root.mainloop()
