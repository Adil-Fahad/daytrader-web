#!/usr/bin/env python3
"""NSE/BSE cash-equity research and risk tools; Python 3.11 standard library only."""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import email.utils
import io
import json
import math
import random
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
TRADER = ROOT / "trader"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30), "IST")
SESSION_OPEN = dt.time(9, 15)
SESSION_CLOSE = dt.time(15, 30)
USER_AGENT = "Mozilla/5.0 (compatible; NSECashEquityHub/1.0; +https://github.com/Adil-Fahad/daytrader-web)"
NSE_CSV = "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv"
NSE_NEWS = "https://www.nseindia.com/api/corporate-announcements"
NEWS_RSS = "https://news.google.com/rss/search"
TV_URL = "https://www.tradingview.com/chart/?symbol=NSE%3A{}"

# A liquid Nifty fallback keeps scheduled scans useful when NSE blocks cloud runners.
FALLBACK_UNIVERSE = [
    ("RELIANCE", "Reliance Industries", "Oil, Gas & Conglomerates"),
    ("HDFCBANK", "HDFC Bank", "Financial Services"),
    ("ICICIBANK", "ICICI Bank", "Financial Services"),
    ("BHARTIARTL", "Bharti Airtel", "Telecommunication"),
    ("INFY", "Infosys", "Information Technology"),
    ("SBIN", "State Bank of India", "Financial Services"),
    ("TCS", "Tata Consultancy Services", "Information Technology"),
    ("ITC", "ITC", "FMCG"),
    ("LICI", "Life Insurance Corporation of India", "Insurance"),
    ("HINDUNILVR", "Hindustan Unilever", "FMCG"),
    ("LT", "Larsen & Toubro", "Construction"),
    ("BAJFINANCE", "Bajaj Finance", "Financial Services"),
    ("HCLTECH", "HCL Technologies", "Information Technology"),
    ("KOTAKBANK", "Kotak Mahindra Bank", "Financial Services"),
    ("MARUTI", "Maruti Suzuki India", "Automobile"),
    ("SUNPHARMA", "Sun Pharmaceutical Industries", "Pharmaceuticals"),
    ("TATAMOTORS", "Tata Motors", "Automobile"),
    ("AXISBANK", "Axis Bank", "Financial Services"),
    ("NTPC", "NTPC", "Power"),
    ("TITAN", "Titan Company", "Consumer Durables"),
    ("ULTRACEMCO", "UltraTech Cement", "Cement"),
    ("ONGC", "Oil and Natural Gas Corporation", "Oil, Gas & Fuels"),
    ("ADANIENT", "Adani Enterprises", "Conglomerates"),
    ("ADANIPORTS", "Adani Ports and Special Economic Zone", "Logistics"),
    ("POWERGRID", "Power Grid Corporation of India", "Power"),
    ("TATASTEEL", "Tata Steel", "Metals"),
    ("COALINDIA", "Coal India", "Mining"),
    ("WIPRO", "Wipro", "Information Technology"),
    ("BAJAJFINSV", "Bajaj Finserv", "Financial Services"),
    ("ASIANPAINT", "Asian Paints", "Consumer Durables"),
    ("M&M", "Mahindra & Mahindra", "Automobile"),
    ("JSWSTEEL", "JSW Steel", "Metals"),
    ("NESTLEIND", "Nestle India", "FMCG"),
    ("GRASIM", "Grasim Industries", "Cement & Materials"),
    ("HINDALCO", "Hindalco Industries", "Metals"),
    ("TECHM", "Tech Mahindra", "Information Technology"),
    ("INDUSINDBK", "IndusInd Bank", "Financial Services"),
    ("DRREDDY", "Dr. Reddy's Laboratories", "Pharmaceuticals"),
    ("CIPLA", "Cipla", "Pharmaceuticals"),
    ("EICHERMOT", "Eicher Motors", "Automobile"),
    ("TATACONSUM", "Tata Consumer Products", "FMCG"),
    ("APOLLOHOSP", "Apollo Hospitals Enterprise", "Healthcare"),
    ("DIVISLAB", "Divi's Laboratories", "Pharmaceuticals"),
    ("BRITANNIA", "Britannia Industries", "FMCG"),
    ("BPCL", "Bharat Petroleum Corporation", "Oil, Gas & Fuels"),
    ("HEROMOTOCO", "Hero MotoCorp", "Automobile"),
    ("BAJAJ-AUTO", "Bajaj Auto", "Automobile"),
    ("SHRIRAMFIN", "Shriram Finance", "Financial Services"),
    ("HDFCLIFE", "HDFC Life Insurance", "Insurance"),
    ("SBILIFE", "SBI Life Insurance", "Insurance"),
    ("DABUR", "Dabur India", "FMCG"),
    ("PIDILITIND", "Pidilite Industries", "Chemicals"),
    ("GAIL", "GAIL India", "Oil, Gas & Fuels"),
    ("INDIGO", "InterGlobe Aviation", "Aviation"),
    ("TRENT", "Trent", "Retail"),
    ("DLF", "DLF", "Real Estate"),
    ("BANKBARODA", "Bank of Baroda", "Financial Services"),
    ("PNB", "Punjab National Bank", "Financial Services"),
    ("CANBK", "Canara Bank", "Financial Services"),
    ("CHOLAFIN", "Cholamandalam Investment and Finance", "Financial Services"),
    ("MOTHERSON", "Samvardhana Motherson International", "Automobile"),
    ("TVSMOTOR", "TVS Motor Company", "Automobile"),
    ("HAL", "Hindustan Aeronautics", "Aerospace & Defence"),
    ("BEL", "Bharat Electronics", "Aerospace & Defence"),
    ("ZOMATO", "Eternal", "Consumer Services"),
    ("JIOFIN", "Jio Financial Services", "Financial Services"),
    ("VEDL", "Vedanta", "Metals"),
    ("IOC", "Indian Oil Corporation", "Oil, Gas & Fuels"),
    ("AMBUJACEM", "Ambuja Cements", "Cement"),
    ("UNITDSPR", "United Spirits", "FMCG"),
    ("NAUKRI", "Info Edge India", "Internet"),
    ("HAVELLS", "Havells India", "Consumer Durables"),
    ("COLPAL", "Colgate-Palmolive India", "FMCG"),
    ("MARICO", "Marico", "FMCG"),
    ("TORNTPHARM", "Torrent Pharmaceuticals", "Pharmaceuticals"),
    ("LUPIN", "Lupin", "Pharmaceuticals"),
    ("BERGEPAINT", "Berger Paints India", "Consumer Durables"),
    ("BOSCHLTD", "Bosch", "Automobile"),
    ("ABB", "ABB India", "Capital Goods"),
    ("SIEMENS", "Siemens", "Capital Goods"),
    ("IRCTC", "Indian Railway Catering and Tourism", "Consumer Services"),
    ("PERSISTENT", "Persistent Systems", "Information Technology"),
    ("COFORGE", "Coforge", "Information Technology"),
    ("MPHASIS", "Mphasis", "Information Technology"),
    ("DMART", "Avenue Supermarts", "Retail"),
    ("ICICIGI", "ICICI Lombard General Insurance", "Insurance"),
    ("ICICIPRULI", "ICICI Prudential Life Insurance", "Insurance"),
    ("AUROPHARMA", "Aurobindo Pharma", "Pharmaceuticals"),
    ("NYKAA", "FSN E-Commerce Ventures", "Retail"),
    ("ADANIPOWER", "Adani Power", "Power"),
    ("IRFC", "Indian Railway Finance Corporation", "Financial Services"),
    ("BHEL", "Bharat Heavy Electricals", "Capital Goods"),
]


def now_ist() -> dt.datetime:
    return dt.datetime.now(IST)


def log(message: str) -> None:
    print(f"[{now_ist():%Y-%m-%d %H:%M:%S} IST] {message}", flush=True)


def write_json(relative: str, payload: Any) -> None:
    path = TRADER / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_json(relative: str) -> Any:
    path = TRADER / relative
    if not path.is_file():
        raise FileNotFoundError(f"Required state file is missing: {path.relative_to(ROOT)}")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {path.relative_to(ROOT)}: {exc}") from exc


def fetch(url: str, *, headers: dict[str, str] | None = None, timeout: int = 20) -> bytes:
    request_headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    request_headers.update(headers or {})
    req = urllib.request.Request(url, headers=request_headers)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read()


def symbol_key(symbol: str) -> str:
    value = symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9&-]{1,30}", value):
        raise ValueError(f"Invalid NSE symbol: {symbol!r}")
    return value


def yahoo_bars(symbol: str, interval: str, range_: str) -> list[dict[str, Any]]:
    ticker = urllib.parse.quote(symbol_key(symbol) + ".NS", safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range={range_}&interval={interval}"
    raw = json.loads(fetch(url, headers={"Accept": "application/json"}, timeout=30))
    result = (raw.get("chart") or {}).get("result")
    if not result:
        error = (raw.get("chart") or {}).get("error") or {}
        raise RuntimeError(f"Yahoo Finance returned no bars for {symbol}: {error.get('description', 'no data')}")
    item = result[0]
    timestamps = item.get("timestamp") or []
    quote_list = (item.get("indicators") or {}).get("quote") or [{}]
    quote = quote_list[0]
    bars = []
    for i, stamp in enumerate(timestamps):
        values = {key: (quote.get(key) or [None] * len(timestamps))[i] for key in ("open", "high", "low", "close", "volume")}
        if any(value is None for value in values.values()):
            continue
        values["timestamp"] = int(stamp)
        values["datetime"] = dt.datetime.fromtimestamp(stamp, IST)
        bars.append(values)
    return bars


def load_universe() -> list[dict[str, str]]:
    path = TRADER / "universe.txt"
    if path.exists():
        rows: list[dict[str, str]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            fields = line.split("|", 2)
            if len(fields) == 3 and fields[0].strip():
                rows.append({"symbol": fields[0].strip(), "name": fields[1].strip(), "industry": fields[2].strip()})
        if rows:
            return rows
    return [{"symbol": symbol, "name": name, "industry": industry} for symbol, name, industry in FALLBACK_UNIVERSE]


def command_universe() -> None:
    try:
        raw = fetch(NSE_CSV, headers={"Accept": "text/csv", "Referer": "https://www.nseindia.com/"}, timeout=30)
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
        rows = []
        for row in reader:
            symbol = (row.get("Symbol") or "").strip().upper()
            name = (row.get("Company Name") or "").strip()
            industry = (row.get("Industry") or "").strip()
            if symbol and name:
                rows.append({"symbol": symbol, "name": name, "industry": industry or "Unclassified"})
        if len(rows) < 400:
            raise RuntimeError(f"NSE returned only {len(rows)} rows; expected a Nifty 500 list")
        source = "NSE Nifty 500"
    except Exception as exc:
        log(f"NSE universe unavailable ({exc}); using built-in {len(FALLBACK_UNIVERSE)}-stock liquid fallback")
        rows = [{"symbol": s, "name": n, "industry": i} for s, n, i in FALLBACK_UNIVERSE]
        source = "built-in liquid Nifty fallback"
    TRADER.mkdir(parents=True, exist_ok=True)
    (TRADER / "universe.txt").write_text(
        "".join(f"{r['symbol']}|{r['name']}|{r['industry']}\n" for r in rows), encoding="utf-8"
    )
    log(f"Saved {len(rows)} symbols from {source} to trader/universe.txt")


def rsi(closes: list[float], period: int = 14) -> float | None:
    if len(closes) <= period:
        return None
    changes = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(change, 0.0) for change in changes[-period:]]
    losses = [max(-change, 0.0) for change in changes[-period:]]
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    if avg_loss == 0:
        return 100.0 if avg_gain else 50.0
    return 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)


def tradingview(symbol: str) -> str:
    return TV_URL.format(urllib.parse.quote(symbol_key(symbol), safe=""))


def scan_daily_symbol(stock: dict[str, str]) -> dict[str, Any] | None:
    bars = yahoo_bars(stock["symbol"], "1d", "3mo")
    if len(bars) < 22:
        return None
    current = bars[-1]
    previous = bars[-2]
    price = float(current["close"])
    volume = int(current["volume"])
    if price < 20 or volume < 100_000:
        return None
    closes = [float(bar["close"]) for bar in bars]
    setups = []
    if price > max(float(bar["high"]) for bar in bars[-21:-1]):
        setups.append("20d_breakout")
    if previous["close"] and float(current["open"]) >= float(previous["close"]) * 1.03 and price >= float(current["open"]):
        setups.append("gap_up_hold")
    ma20 = statistics.fmean(closes[-20:])
    prior_ma20 = statistics.fmean(closes[-21:-1])
    if float(previous["close"]) < prior_ma20 and price > ma20:
        setups.append("reclaim_ma20")
    strength = rsi(closes)
    if strength is not None and strength < 32 and price > float(previous["close"]):
        setups.append("oversold_bounce")
    if not setups:
        return None
    return {
        "symbol": stock["symbol"], "name": stock["name"], "price": round(price, 2),
        "volume": volume, "turnover_cr": round(price * volume / 10_000_000, 2),
        "setups": setups, "rsi14": round(strength, 2) if strength is not None else None,
        "tradingview": tradingview(stock["symbol"]),
    }


def scan_parallel(stocks: list[dict[str, str]], worker, label: str) -> list[Any]:
    successes = []
    failures = 0
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {pool.submit(worker, stock): stock for stock in stocks}
        for future in as_completed(futures):
            try:
                result = future.result()
                if result is not None:
                    successes.append(result)
            except Exception as exc:
                failures += 1
                if failures <= 5:
                    log(f"{label} {futures[future]['symbol']} skipped: {exc}")
    if not successes and failures == len(stocks):
        raise RuntimeError(f"Every {label} data request failed ({failures} symbols)")
    return successes


def command_daily() -> None:
    stocks = load_universe()
    log(f"Scanning {len(stocks)} NSE cash equities on 3-month daily bars")
    hits = scan_parallel(stocks, scan_daily_symbol, "daily")
    hits.sort(key=lambda hit: hit["turnover_cr"], reverse=True)
    write_json("watchlist.json", {
        "market": "NSE cash-equity", "updated_ist": now_ist().isoformat(),
        "count": len(hits), "hits": hits,
    })
    log(f"Daily scan complete: {len(hits)} setups; watchlist sorted by turnover (₹ Cr)")


def parse_clock(value: str) -> dt.time:
    try:
        parsed = dt.datetime.strptime(value, "%H:%M").time()
    except ValueError as exc:
        raise argparse.ArgumentTypeError("time must use HH:MM 24-hour format") from exc
    if not SESSION_OPEN <= parsed <= SESSION_CLOSE:
        raise argparse.ArgumentTypeError("time must be between 09:15 and 15:30 IST")
    return parsed


def session_bars(bars: list[dict[str, Any]]) -> tuple[dt.date | None, list[dict[str, Any]]]:
    if not bars:
        return None, []
    dates = [bar["datetime"].date() for bar in bars if SESSION_OPEN <= bar["datetime"].time() <= SESSION_CLOSE]
    if not dates:
        return None, []
    day = max(dates)
    return day, [
        bar for bar in bars
        if bar["datetime"].date() == day and SESSION_OPEN <= bar["datetime"].time() <= SESSION_CLOSE
    ]


def opening_range(bars: list[dict[str, Any]]) -> dict[str, float] | None:
    opening = [bar for bar in bars if SESSION_OPEN <= bar["datetime"].time() < dt.time(9, 30)]
    if len(opening) < 2:
        return None
    high = max(float(bar["high"]) for bar in opening)
    low = min(float(bar["low"]) for bar in opening)
    return {"high": high, "low": low, "midpoint": (high + low) / 2}


def scan_orb_symbol(stock: dict[str, str], at_time: dt.time) -> dict[str, Any] | None:
    bars = yahoo_bars(stock["symbol"], "5m", "5d")
    day, todays = session_bars(bars)
    if not day:
        return None
    upto = [bar for bar in todays if bar["datetime"].time() <= at_time]
    opening = opening_range(upto)
    if not opening:
        return None
    price = float(upto[-1]["close"]) if upto else 0
    volume = sum(int(bar["volume"]) for bar in todays)
    if price < 20 or volume < 100_000 or not any(float(bar["close"]) > opening["high"] for bar in upto if bar["datetime"].time() >= dt.time(9, 30)):
        return None
    return {
        "symbol": stock["symbol"], "name": stock["name"], "price": round(price, 2),
        "volume": volume, "turnover_cr": round(price * volume / 10_000_000, 2),
        "setups": ["opening_range_breakout"], "opening_range": {k: round(v, 2) for k, v in opening.items()},
        "tradingview": tradingview(stock["symbol"]),
    }


def command_orb(at_time: dt.time) -> None:
    fallback = [{"symbol": s, "name": n, "industry": i} for s, n, i in FALLBACK_UNIVERSE]
    stocks = load_universe()
    # Keep high-liquidity fallback constituents first, then fill to 220 from Nifty 500.
    by_symbol = {stock["symbol"]: stock for stock in stocks}
    ordered = [by_symbol.get(stock["symbol"], stock) for stock in fallback]
    seen = {stock["symbol"] for stock in ordered}
    ordered.extend(stock for stock in stocks if stock["symbol"] not in seen)
    stocks = ordered[:220]
    log(f"Scanning top 220 liquid-universe candidates for ORB through {at_time:%H:%M} IST")
    hits = scan_parallel(stocks, lambda stock: scan_orb_symbol(stock, at_time), "ORB")
    hits.sort(key=lambda hit: hit["turnover_cr"], reverse=True)
    write_json("watchlist.json", {
        "market": "NSE cash-equity", "scan": "opening_range_breakout",
        "updated_ist": now_ist().isoformat(), "at_ist": at_time.strftime("%H:%M"),
        "count": len(hits), "hits": hits,
    })
    log(f"ORB scan complete: {len(hits)} breakouts")


def fetch_nse_announcements(symbol: str) -> dict[str, Any]:
    query = urllib.parse.urlencode({"index": "equities", "symbol": symbol})
    try:
        body = fetch(
            f"{NSE_NEWS}?{query}",
            headers={"Accept": "application/json", "Referer": "https://www.nseindia.com/"},
            timeout=20,
        )
        data = json.loads(body)
        items = data if isinstance(data, list) else data.get("data", [])
        return {"items": items[:20], "error": None}
    except Exception as exc:
        return {"items": [], "error": str(exc)}


def fetch_google_news(symbol: str) -> dict[str, Any]:
    query = urllib.parse.urlencode({"q": f"{symbol} NSE stock", "hl": "en-IN", "gl": "IN", "ceid": "IN:en"})
    try:
        root = ET.fromstring(fetch(f"{NEWS_RSS}?{query}", timeout=20))
        items = []
        for item in root.findall(".//item")[:15]:
            items.append({
                "title": item.findtext("title", default=""),
                "link": item.findtext("link", default=""),
                "published": item.findtext("pubDate", default=""),
                "source": item.findtext("source", default=""),
            })
        return {"items": items, "error": None}
    except Exception as exc:
        return {"items": [], "error": str(exc)}


def command_research(raw_symbol: str) -> None:
    symbol = symbol_key(raw_symbol)
    log(f"Researching {symbol}: NSE announcements, India news, and 5-minute opening range")
    with ThreadPoolExecutor(max_workers=2) as pool:
        announcements_future = pool.submit(fetch_nse_announcements, symbol)
        news_future = pool.submit(fetch_google_news, symbol)
        announcements = announcements_future.result()
        news = news_future.result()
    bars = yahoo_bars(symbol, "5m", "5d")
    day, todays = session_bars(bars)
    opening = opening_range(todays)
    post_open = [bar for bar in todays if bar["datetime"].time() >= dt.time(9, 30)]
    trigger = next((bar for bar in post_open if opening and float(bar["close"]) > opening["high"]), None)
    last = todays[-1] if todays else None
    entry = {
        "symbol": symbol, "market": "NSE cash-equity", "updated_ist": now_ist().isoformat(),
        "session_date": day.isoformat() if day else None,
        "news": {"nse_corporate_announcements": announcements, "google_news_india": news},
        "opening_range": {key: round(value, 2) for key, value in opening.items()} if opening else None,
        "triggered": trigger is not None,
        "triggered_at_ist": trigger["datetime"].isoformat() if trigger else None,
        "trigger_price": round(float(trigger["close"]), 2) if trigger else None,
        "latest_price": round(float(last["close"]), 2) if last else None,
        "tradingview": tradingview(symbol),
    }
    write_json("entry.json", entry)
    log(f"Research saved for {symbol}; OR breakout {'triggered' if trigger else 'not triggered'}")


def bootstrap_odds(bars: list[dict[str, Any]], entry_price: float, stop: float, target: float) -> dict[str, Any]:
    closes = [float(bar["close"]) for bar in bars]
    returns = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes)) if closes[i - 1] > 0]
    if len(returns) < 100 or entry_price <= 0 or stop <= 0 or target <= 0:
        return {"replays": 5000, "sample_bars": len(returns), "probability_target_first_pct": None, "note": "Insufficient 5-minute history for bootstrap"}
    generator = random.Random(20260311)
    target_first = 0
    horizon = 75 * 60  # 60 sessions of 75 five-minute candles.
    for _ in range(5000):
        price = entry_price
        for _bar in range(horizon):
            price *= 1 + returns[generator.randrange(len(returns))]
            if price >= target:
                target_first += 1
                break
            if price <= stop:
                break
    return {
        "replays": 5000, "sample_bars": len(returns), "horizon_sessions": 60,
        "probability_target_first_pct": round(target_first / 50, 2),
    }


def command_plan(target_r: str) -> None:
    if target_r not in {"1R", "2R"}:
        raise ValueError("target must be 1R or 2R")
    entry = read_json("entry.json")
    config = read_json("config.json")
    symbol = symbol_key(str(entry.get("symbol", "")))
    opening = entry.get("opening_range")
    if not isinstance(opening, dict) or not all(isinstance(opening.get(key), (int, float)) for key in ("high", "low")):
        raise ValueError("entry.json must contain a valid opening_range high and low; run research first")
    entry_price = float(entry.get("trigger_price") or entry.get("latest_price") or 0)
    stop = (float(opening["high"]) + float(opening["low"])) / 2
    risk_per_share = entry_price - stop
    multiplier = 1 if target_r == "1R" else 2
    target = entry_price + risk_per_share * multiplier
    budget = float(config.get("budget_inr", 0))
    max_loss = float(config.get("max_loss_per_trade_inr", 0))
    buffer_pct = float(config.get("cash_buffer_pct", 10))
    if budget <= 0 or max_loss <= 0 or not 0 <= buffer_pct < 100:
        raise ValueError("config.json requires positive budget_inr/max_loss_per_trade_inr and cash_buffer_pct in [0, 100)")
    capital_limit = budget * (1 - buffer_pct / 100)
    quantity = 0
    if risk_per_share > 0 and entry_price > 0:
        quantity = max(0, min(math.floor(capital_limit / entry_price), math.floor(max_loss / risk_per_share)))
    capital = quantity * entry_price
    planned_loss = quantity * max(risk_per_share, 0)
    try:
        bars = yahoo_bars(symbol, "5m", "60d")
        time_machine = bootstrap_odds(bars, entry_price, stop, target)
    except Exception as exc:
        bars = []
        time_machine = {"replays": 5000, "sample_bars": 0, "probability_target_first_pct": None, "error": str(exc)}
    plan = {
        "symbol": symbol, "market": "NSE cash-equity", "updated_ist": now_ist().isoformat(),
        "side": "BUY", "product": "CNC", "settlement": "delivery",
        "entry_price_inr": round(entry_price, 2), "stop_loss_inr": round(stop, 2),
        "target_r": target_r, "target_price_inr": round(target, 2),
        "risk_per_share_inr": round(risk_per_share, 2),
        "cash_only": True, "margin": False, "leverage": False, "short_selling": False, "fno": False,
    }
    order = {
        "symbol": symbol, "exchange": "NSE", "side": "BUY", "product": "CNC",
        "quantity": quantity, "capital_required_inr": round(capital, 2),
        "entry_price_inr": round(entry_price, 2), "estimated_max_loss_inr": round(planned_loss, 2),
        "cash_only": True, "status": "READY" if quantity else "BLOCKED",
    }
    reasons = []
    if not entry.get("triggered"):
        reasons.append("opening-range breakout is not triggered")
    if risk_per_share <= 0:
        reasons.append("entry price must be above the opening-range midpoint stop")
    if quantity <= 0:
        reasons.append("whole-share quantity is zero within cash and risk limits")
    if planned_loss > max_loss + 0.005:
        reasons.append("sized loss exceeds max_loss_per_trade_inr")
    if capital > capital_limit + 0.005:
        reasons.append("capital exceeds budget after cash buffer")
    if time_machine.get("probability_target_first_pct") is None:
        reasons.append("60-day 5-minute bootstrap unavailable")
    verdict = "PASS" if not reasons else "BLOCK"
    risk = {
        "verdict": verdict, "symbol": symbol, "updated_ist": now_ist().isoformat(),
        "reasons": reasons, "budget_inr": budget, "max_loss_per_trade_inr": max_loss,
        "cash_buffer_pct": buffer_pct, "available_cash_inr": round(capital_limit, 2),
        "quantity": quantity, "estimated_max_loss_inr": round(planned_loss, 2),
    }
    write_json("plan.json", plan)
    write_json("timemachine.json", time_machine)
    write_json("orders.json", {"currency": "INR", "orders": [order]})
    write_json("state/risk.json", risk)
    log(f"Plan saved for {symbol}: {verdict}; {quantity} CNC shares, capital ₹{capital:,.2f}")


def command_alerts() -> None:
    plan = read_json("plan.json")
    symbol = symbol_key(str(plan.get("symbol", "")))
    bars = yahoo_bars(symbol, "5m", "5d")
    day, todays = session_bars(bars)
    if not todays:
        raise RuntimeError(f"No 5-minute session bars available for {symbol}")
    latest = todays[-1]
    price = float(latest["close"])
    stop = float(plan["stop_loss_inr"])
    target = float(plan["target_price_inr"])
    current_time = now_ist().time()
    triggered = []
    if price <= stop:
        triggered.append("stop_loss")
    if price >= target:
        triggered.append("target")
    if current_time >= dt.time(15, 15):
        triggered.append("intraday_exit_cutoff")
    alert = {
        "symbol": symbol, "updated_ist": now_ist().isoformat(),
        "session_date": day.isoformat() if day else None,
        "latest_price_inr": round(price, 2), "stop_loss_inr": stop,
        "target_price_inr": target, "triggered": triggered,
        "action": "EXIT" if triggered else "HOLD",
    }
    write_json("alerts.json", alert)
    log(f"Alerts for {symbol}: {', '.join(triggered) if triggered else 'no exit condition'} (₹{price:.2f})")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("universe", help="Download Nifty 500 universe or use fallback")
    commands.add_parser("daily", help="Scan Nifty cash equities on daily bars")
    orb = commands.add_parser("orb", help="Scan intraday opening-range breakouts")
    orb.add_argument("--at", type=parse_clock, default=parse_clock("09:45"))
    research = commands.add_parser("research", help="Research a ticker's news and opening range")
    research.add_argument("ticker")
    plan = commands.add_parser("plan", help="Plan cash-only CNC sizing and risk gate")
    plan.add_argument("--target", choices=("1R", "2R"), default="2R")
    commands.add_parser("alerts", help="Check stop, target, and 15:15 IST cutoff")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "universe":
            command_universe()
        elif args.command == "daily":
            command_daily()
        elif args.command == "orb":
            command_orb(args.at)
        elif args.command == "research":
            command_research(args.ticker)
        elif args.command == "plan":
            command_plan(args.target)
        elif args.command == "alerts":
            command_alerts()
        return 0
    except (OSError, ValueError, RuntimeError, urllib.error.URLError) as exc:
        log(f"ERROR: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
