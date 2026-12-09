import argparse
import csv
import io
import json
import math
import random
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
TRADER_DIR = Path("trader")
STATE_DIR = TRADER_DIR / "state"
LOGS_DIR = TRADER_DIR / "logs"

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"

FALLBACK_NIFTY = [
    "RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "INFY", "BHARTIARTL", "SBIN",
    "LT", "ITC", "HINDUNILVR", "BAJFINANCE", "HCLTECH", "AXISBANK", "MARUTI",
    "SUNPHARMA", "TITAN", "TMPV", "NTPC", "M&M", "ADANIENT", "BEL",
    "HAL", "TRENT", "ETERNAL", "BHEL", "PFC", "RECLTD", "RVNL", "IRFC", "MAZDOCK",
    "COCHINSHIP", "BDL", "SOLARINDS", "DIXON", "PERSISTENT", "COFORGE", "KPITTECH",
    "POLYCAB", "KEI", "SIEMENS", "ABB", "CUMMINSIND", "CGPOWER", "SUZLON", "TATASTEEL",
    "JSWSTEEL", "HINDALCO", "VEDL", "DLF", "LODHA", "OBEROIRLTY", "GODREJPROP",
    "INDHOTEL", "TVSMOTOR", "BAJAJ-AUTO", "EICHERMOT", "HEROMOTOCO", "APOLLOHOSP",
    "MAXHEALTH", "FORTIS", "CIPLA", "DRREDDY", "DIVISLAB", "LUPIN", "AUROPHARMA",
    "TORNTPHARM", "BANKBARODA", "PNB", "CANBK", "UNIONBANK", "INDUSINDBK",
    "CHOLAFIN", "SHRIRAMFIN", "MUTHOOTFIN", "SBILIFE", "HDFCLIFE", "ICICIPRULI",
    "BAJAJFINSV", "JIOFIN", "BSE", "MCX", "CDSL", "ANGELONE", "IEX", "TATAELXSI",
    "MPHASIS", "LTIM", "TECHM", "WIPRO", "OFSS", "NAUKRI", "PAYTM", "POLICYBZR",
    "MOTHERSON", "NYKAA", "DMART", "POWERGRID", "COALINDIA", "ONGC", "IOC", "BPCL"
]


def ensure_dirs():
    TRADER_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> dict:
    ensure_dirs()
    cfg_path = TRADER_DIR / "config.json"
    defaults = {
        "budget_inr": 100000.0,
        "max_loss_per_trade_inr": 1000.0,
        "cash_buffer_pct": 10.0,
    }
    if cfg_path.exists():
        try:
            defaults.update(json.loads(cfg_path.read_text(encoding="utf-8")))
        except Exception:
            pass
    return defaults


def http_get(url: str, headers: dict | None = None, timeout: int = 12) -> bytes:
    hdrs = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def clean_sym(symbol: str) -> str:
    s = symbol.strip().upper().replace(".NS", "").replace(".BO", "")
    if s == "ZOMATO":
        return "ETERNAL"
    if s == "TATAMOTORS":
        return "TMPV"
    return s


def yf_sym(symbol: str) -> str:
    s = clean_sym(symbol)
    return f"{s}.NS"


def fetch_chart(symbol: str, interval: str = "1d", range_str: str = "3mo") -> dict | None:
    ys = urllib.parse.quote(yf_sym(symbol))
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ys}?interval={interval}&range={range_str}&includePrePost=false"
    try:
        raw = json.loads(http_get(url, timeout=10).decode("utf-8"))
        res = raw.get("chart", {}).get("result", [])
        if not res:
            return None
        r0 = res[0]
        ts = r0.get("timestamp") or []
        q = (r0.get("indicators", {}).get("quote") or [{}])[0]
        opens, highs, lows, closes, vols = (
            q.get("open") or [], q.get("high") or [], q.get("low") or [],
            q.get("close") or [], q.get("volume") or []
        )
        bars = []
        for i in range(len(ts)):
            if i < len(closes) and closes[i] is not None and opens[i] is not None:
                dt_ist = datetime.fromtimestamp(ts[i], tz=IST)
                bars.append({
                    "dt": dt_ist.strftime("%Y-%m-%d %H:%M"),
                    "date": dt_ist.strftime("%Y-%m-%d"),
                    "time": dt_ist.strftime("%H:%M"),
                    "open": float(opens[i]),
                    "high": float(highs[i] if highs[i] is not None else closes[i]),
                    "low": float(lows[i] if lows[i] is not None else closes[i]),
                    "close": float(closes[i]),
                    "volume": int(vols[i] or 0),
                })
        return {"symbol": clean_sym(symbol), "bars": bars}
    except Exception:
        return None


def cmd_universe():
    ensure_dirs()
    sources = [
        "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
        "https://raw.githubusercontent.com/kprohith/nse-stock-analysis/master/ind_nifty500list.csv",
    ]
    symbols = []
    for url in sources:
        try:
            raw = http_get(url, headers={"Referer": "https://www.nseindia.com/"}, timeout=12).decode("utf-8", errors="ignore")
            reader = csv.DictReader(io.StringIO(raw))
            for row in reader:
                sym = clean_sym(row.get("Symbol") or "")
                name = (row.get("Company Name") or sym).strip()
                ind = (row.get("Industry") or "").strip()
                if sym and row.get("Series", "EQ").strip() == "EQ":
                    symbols.append((sym, name, ind))
            if len(symbols) >= 100:
                break
        except Exception:
            continue

    if len(symbols) < 50:
        symbols = [(s, s, "NSE Liquid") for s in FALLBACK_NIFTY]

    lines = [f"{s}|{n}|{ind}" for s, n, ind in symbols]
    (TRADER_DIR / "universe.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"NSE Universe ready: {len(symbols)} cash-equity symbols saved to trader/universe.txt")


def load_universe_symbols() -> list[str]:
    u_path = TRADER_DIR / "universe.txt"
    if not u_path.exists():
        cmd_universe()
    syms = []
    for line in u_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            syms.append(clean_sym(line.split("|")[0]))
    return list(dict.fromkeys(syms))


def calc_rsi(closes: list[float], period: int = 14) -> float:
    if len(closes) <= period:
        return 50.0
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    avg_g = sum(gains[:period]) / period
    avg_l = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_g = (avg_g * (period - 1) + gains[i]) / period
        avg_l = (avg_l * (period - 1) + losses[i]) / period
    return 100.0 if avg_l == 0 else round(100.0 - (100.0 / (1.0 + avg_g / avg_l)), 1)


def cmd_daily():
    ensure_dirs()
    syms = load_universe_symbols()
    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
    print(f"Scanning {len(syms)} NSE cash equities ({now_ist})...")

    hits = []
    scanned = 0
    for sym in syms:
        chart = fetch_chart(sym, interval="1d", range_str="3mo")
        if not chart or len(chart["bars"]) < 22:
            continue
        bars = chart["bars"]
        last, prev = bars[-1], bars[-2]
        if last["close"] < 20 or last["volume"] < 100000:
            continue
        scanned += 1
        closes = [b["close"] for b in bars]
        highs_20 = max(b["high"] for b in bars[-21:-1])
        ma20 = sum(closes[-20:]) / 20.0
        rsi = calc_rsi(closes, 14)
        chg_pct = ((last["close"] - prev["close"]) / prev["close"]) * 100.0
        gap_pct = ((last["open"] - prev["close"]) / prev["close"]) * 100.0

        setups = []
        if last["close"] > highs_20:
            setups.append("20d_breakout")
        if gap_pct >= 3.0 and last["close"] >= last["open"]:
            setups.append("gap_up_hold")
        if prev["close"] < ma20 and last["close"] > ma20:
            setups.append("reclaim_ma20")
        if rsi < 32 and last["close"] > prev["close"]:
            setups.append("oversold_bounce")

        if setups:
            turnover_cr = round((last["close"] * last["volume"]) / 1e7, 2)
            hits.append({
                "symbol": sym,
                "session_date": last["date"],
                "price": round(last["close"], 2),
                "chg_pct": round(chg_pct, 2),
                "rsi": rsi,
                "turnover_cr": turnover_cr,
                "setups": setups,
                "tv_url": f"https://www.tradingview.com/chart/?symbol=NSE%3A{urllib.parse.quote(sym)}",
            })

    hits.sort(key=lambda x: x["turnover_cr"], reverse=True)
    out = {"mode": "daily", "updated_ist": now_ist, "scanned": scanned, "hits": hits}
    (TRADER_DIR / "watchlist.json").write_text(json.dumps(out, indent=2), encoding="utf-8")

    print(f"Daily scan complete ({scanned} liquid stocks): {len(hits)} setups found:")
    for h in hits[:20]:
        print(f"  {h['symbol']:<12} ₹{h['price']:>8.2f} ({h['chg_pct']:+5.2f}%)  RSI {h['rsi']:>4.1f}  ₹{h['turnover_cr']:>6.1f}Cr  [{', '.join(h['setups'])}]")


def cmd_orb(at_time: str):
    ensure_dirs()
    syms = load_universe_symbols()[:220]
    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
    hits = []
    for sym in syms:
        chart = fetch_chart(sym, interval="5m", range_str="5d")
        if not chart or not chart["bars"]:
            continue
        last_date = chart["bars"][-1]["date"]
        day_bars = [b for b in chart["bars"] if b["date"] == last_date and b["time"] <= at_time]
        or_bars = [b for b in day_bars if "09:15" <= b["time"] < "09:30"]
        post_bars = [b for b in day_bars if b["time"] >= "09:30"]
        if len(or_bars) < 2 or not post_bars:
            continue
        or_high = max(b["high"] for b in or_bars)
        or_low = min(b["low"] for b in or_bars)
        latest = post_bars[-1]
        if latest["close"] > or_high:
            ext_pct = ((latest["close"] - or_high) / or_high) * 100.0
            hits.append({
                "symbol": sym,
                "price": round(latest["close"], 2),
                "or_high": round(or_high, 2),
                "or_low": round(or_low, 2),
                "ext_pct": round(ext_pct, 2),
                "bar_time": latest["time"],
                "setups": ["orb_15m"],
                "tv_url": f"https://www.tradingview.com/chart/?symbol=NSE%3A{urllib.parse.quote(sym)}",
            })
    hits.sort(key=lambda x: x["ext_pct"], reverse=True)
    out = {"mode": "orb", "at_time_ist": at_time, "updated_ist": now_ist, "hits": hits}
    (TRADER_DIR / "watchlist.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"ORB scan ({at_time} IST): {len(hits)} breakouts found.")
    for h in hits[:20]:
        print(f"  {h['bar_time']} IST  {h['symbol']:<12} ₹{h['price']:>8.2f}  OR {h['or_low']:.2f}-{h['or_high']:.2f}  (+{h['ext_pct']:.2f}%)")


def fetch_news(symbol: str) -> list[dict]:
    items = []
    try:
        q = urllib.parse.quote(f"{symbol} NSE stock when:14d")
        rss_url = f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
        xml_txt = http_get(rss_url, timeout=10).decode("utf-8", errors="ignore")
        import xml.etree.ElementTree as ET
        root = ET.fromstring(xml_txt)
        for it in root.findall(".//item")[:8]:
            items.append({
                "title": (it.findtext("title") or "").strip(),
                "link": (it.findtext("link") or "").strip(),
                "published": (it.findtext("pubDate") or "").strip(),
                "source": (it.findtext("source") or "News").strip(),
            })
    except Exception:
        pass
    return items


def cmd_research(symbol: str):
    ensure_dirs()
    sym = clean_sym(symbol)
    chart = fetch_chart(sym, interval="5m", range_str="5d")
    if not chart or not chart["bars"]:
        print(f"ERROR: Could not fetch 5m bars for {sym}.NS")
        return

    last_date = chart["bars"][-1]["date"]
    day_bars = [b for b in chart["bars"] if b["date"] == last_date]
    or_bars = [b for b in day_bars if "09:15" <= b["time"] < "09:30"]
    post_bars = [b for b in day_bars if b["time"] >= "09:30"]

    or_high = max(b["high"] for b in (or_bars or day_bars[:3]))
    or_low = min(b["low"] for b in (or_bars or day_bars[:3]))
    trig_bar = next((b for b in post_bars if b["close"] > or_high), None)
    latest = day_bars[-1]
    headlines = fetch_news(sym)

    entry_obj = {
        "symbol": sym,
        "market": "NSE cash-equity",
        "updated_ist": datetime.now(IST).isoformat(),
        "session_date": last_date,
        "opening_range": {
            "high": round(or_high, 2),
            "low": round(or_low, 2),
            "midpoint": round((or_high + or_low) / 2.0, 2),
        },
        "triggered": bool(trig_bar),
        "triggered_at_ist": f"{last_date} {trig_bar['time']} IST" if trig_bar else None,
        "trigger_price": round(trig_bar["close"], 2) if trig_bar else None,
        "latest_price": round(latest["close"], 2),
        "news": {"google_news_india": {"items": headlines}},
        "tradingview": f"https://www.tradingview.com/chart/?symbol=NSE%3A{urllib.parse.quote(sym)}",
    }
    (TRADER_DIR / "entry.json").write_text(json.dumps(entry_obj, indent=2), encoding="utf-8")
    print(f"Research saved for {sym}: LTP ₹{latest['close']:.2f} | OR ₹{or_low:.2f}–₹{or_high:.2f} | Triggered={bool(trig_bar)}")


def run_time_machine_sim(sym: str, entry_px: float, stop_px: float, target_px: float, qty: int, mode: str = "swing") -> dict:
    is_swing = mode.lower() == "swing"
    chart = fetch_chart(sym, interval="1d" if is_swing else "5m", range_str="1y" if is_swing else "60d")
    rets = []
    if chart and len(chart["bars"]) > 15:
        bars = chart["bars"]
        for i in range(1, len(bars)):
            if bars[i - 1]["close"] > 0:
                if is_swing or bars[i]["date"] == bars[i - 1]["date"]:
                    rets.append((bars[i]["close"] - bars[i - 1]["close"]) / bars[i - 1]["close"])
    if len(rets) < 15:
        rets = [0.008, -0.006, 0.012, -0.009, 0.004] if is_swing else [0.0015, -0.0012, 0.002, -0.0015, 0.0005]

    horizon = 15 if is_swing else 48  # 15 trading days for swing, 48 5m bars for intraday
    rng = random.Random(42)
    t_first, s_first, neither = 0, 0, 0
    end_pnls = []

    for _ in range(5000):
        px = entry_px
        outcome = "neither"
        for _ in range(horizon):
            px *= (1.0 + rng.choice(rets))
            if px <= stop_px:
                outcome = "stop"
                px = stop_px
                break
            if px >= target_px:
                outcome = "target"
                px = target_px
                break
        if outcome == "target":
            t_first += 1
        elif outcome == "stop":
            s_first += 1
        else:
            neither += 1
        end_pnls.append((px - entry_px) * max(qty, 1))

    t_pct = round((t_first / 5000) * 100, 1)
    s_pct = round((s_first / 5000) * 100, 1)
    n_pct = round((neither / 5000) * 100, 1)
    avg_pnl = round(sum(end_pnls) / len(end_pnls), 2)
    win_profit = round((target_px - entry_px) * max(qty, 1), 2)
    loss_hit = round((entry_px - stop_px) * max(qty, 1), 2)
    verdict = f"Positive edge (+₹{avg_pnl}/trade)" if avg_pnl > 0 and t_pct > s_pct else f"Negative/flat edge (₹{avg_pnl}/trade)"

    return {
        "symbol": sym,
        "strategy": "5-15d CNC Swing" if is_swing else "Intraday ORB",
        "replays": 5000,
        "entry_price": entry_px,
        "stop_loss": stop_px,
        "target_price": target_px,
        "qty": max(qty, 1),
        "target_first_pct": t_pct,
        "stop_first_pct": s_pct,
        "neither_pct": n_pct,
        "win_profit_inr": win_profit,
        "stop_loss_inr": loss_hit,
        "expected_pnl_inr": avg_pnl,
        "verdict": verdict,
    }


def cmd_plan_and_size(target_r: str = "2R", custom_ticker: str = "", custom_entry: float = 0.0, custom_qty: int = 0, mode: str = "swing"):
    ensure_dirs()
    cfg = load_config()
    sym = clean_sym(custom_ticker) if custom_ticker.strip() else ""

    entry = {}
    if (TRADER_DIR / "entry.json").exists():
        entry = json.loads((TRADER_DIR / "entry.json").read_text(encoding="utf-8"))
    if not sym:
        sym = entry.get("symbol", "")
    if not sym:
        print("ERROR: Enter a ticker or run Research first.")
        return

    # Refresh latest price & OR if ticker was entered directly
    if entry.get("symbol") != sym or custom_entry > 0:
        chart = fetch_chart(sym, interval="5m", range_str="5d")
        if chart and chart["bars"]:
            last_date = chart["bars"][-1]["date"]
            day_bars = [b for b in chart["bars"] if b["date"] == last_date]
            or_bars = [b for b in day_bars if "09:15" <= b["time"] < "09:30"] or day_bars[:3]
            or_high = round(max(b["high"] for b in or_bars), 2)
            or_low = round(min(b["low"] for b in or_bars), 2)
            ltp = round(day_bars[-1]["close"], 2)
        else:
            ltp = custom_entry or 100.0
            or_high, or_low = round(ltp * 1.01, 2), round(ltp * 0.99, 2)
    else:
        ltp = float(entry.get("latest_price") or entry.get("trigger_price") or 100.0)
        or_high = float(entry.get("opening_range", {}).get("high") or ltp * 1.01)
        or_low = float(entry.get("opening_range", {}).get("low") or ltp * 0.99)

    ep = round(custom_entry if custom_entry > 0 else ltp, 2)
    # Stop below OR low (or 2.5% swing buffer if OR is very tight)
    stop_px = round(min(or_low * 0.997, ep * 0.97), 2)
    risk_per_sh = round(max(ep - stop_px, ep * 0.01), 2)
    stop_px = round(ep - risk_per_sh, 2)
    r_mult = 1.0 if target_r.upper() == "1R" else 2.0
    target_px = round(ep + risk_per_sh * r_mult, 2)

    budget = float(cfg["budget_inr"])
    max_loss_cap = float(cfg["max_loss_per_trade_inr"])
    usable_cash = budget * (1.0 - float(cfg["cash_buffer_pct"]) / 100.0)

    if custom_qty > 0:
        qty = custom_qty
    else:
        qty = max(0, min(int(max_loss_cap // risk_per_sh), int(usable_cash // ep)))

    cap_req = round(qty * ep, 2)
    actual_max_loss = round(qty * risk_per_sh, 2)

    plan_obj = {
        "symbol": sym,
        "entry_price": ep,
        "stop_loss": stop_px,
        "target_price": target_px,
        "risk_per_share": risk_per_sh,
        "reward_risk": r_mult,
    }
    (TRADER_DIR / "plan.json").write_text(json.dumps(plan_obj, indent=2), encoding="utf-8")

    tm_obj = run_time_machine_sim(sym, ep, stop_px, target_px, qty, mode=mode)
    (TRADER_DIR / "timemachine.json").write_text(json.dumps(tm_obj, indent=2), encoding="utf-8")

    order_obj = {
        "symbol": sym,
        "product": "CNC",
        "quantity": qty,
        "entry_price": ep,
        "stop_loss": stop_px,
        "target_price": target_px,
        "capital_required_inr": cap_req,
        "max_loss_inr": actual_max_loss,
    }
    (TRADER_DIR / "orders.json").write_text(json.dumps(order_obj, indent=2), encoding="utf-8")

    reasons = []
    if qty <= 0:
        reasons.append("Quantity is 0 (exceeds INR budget/risk cap)")
    if cap_req > usable_cash:
        reasons.append(f"Capital ₹{cap_req:,.2f} exceeds usable cash ₹{usable_cash:,.2f}")
    if actual_max_loss > max_loss_cap:
        reasons.append(f"Max loss ₹{actual_max_loss:,.2f} exceeds cap ₹{max_loss_cap:,.2f}")

    verdict = "PASS" if not reasons else "BLOCK"
    risk_obj = {
        "verdict": verdict,
        "symbol": sym,
        "qty": qty,
        "capital_required_inr": cap_req,
        "max_loss_inr": actual_max_loss,
        "reasons": reasons,
    }
    (STATE_DIR / "risk.json").write_text(json.dumps(risk_obj, indent=2), encoding="utf-8")

    print(f"=== PLAN & TIME MACHINE ({sym} | {tm_obj['strategy']}) ===")
    print(f"Entry: ₹{ep:.2f} | Stop-Loss: ₹{stop_px:.2f} | Target ({target_r}): ₹{target_px:.2f}")
    print(f"CNC Qty: {qty} sh | Capital: ₹{cap_req:,.2f} | Max Loss: ₹{actual_max_loss:,.2f} | Risk Gate: {verdict}")
    print(f"5,000 Replays: {tm_obj['target_first_pct']}% Target (+₹{tm_obj['win_profit_inr']:,.2f}) vs {tm_obj['stop_first_pct']}% Stop (-₹{tm_obj['stop_loss_inr']:,.2f}) | Expected P&L: ₹{tm_obj['expected_pnl_inr']:+,.2f} -> {tm_obj['verdict']}")


def cmd_alerts():
    ensure_dirs()
    plan_path = TRADER_DIR / "plan.json"
    if not plan_path.exists():
        print("No active plan found.")
        return
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    sym = plan["symbol"]
    chart = fetch_chart(sym, interval="5m", range_str="1d")
    if not chart or not chart["bars"]:
        print(f"Could not fetch live quote for {sym}.")
        return
    px = chart["bars"][-1]["close"]
    now_ist = datetime.now(IST).strftime("%H:%M IST")
    status = "HOLDING"
    if px <= plan["stop_loss"]:
        status = "ALERT: STOP-LOSS HIT!"
    elif px >= plan["target_price"]:
        status = "ALERT: TARGET REACHED!"
    print(f"[{now_ist}] {sym} LTP: ₹{px:.2f} | Stop ₹{plan['stop_loss']:.2f} | Target ₹{plan['target_price']:.2f} -> {status}")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("universe")
    sub.add_parser("daily")
    p_orb = sub.add_parser("orb")
    p_orb.add_argument("--at", default="09:45")
    p_res = sub.add_parser("research")
    p_res.add_argument("ticker")
    p_plan = sub.add_parser("plan")
    p_plan.add_argument("--target", default="2R")
    p_plan.add_argument("--ticker", default="")
    p_plan.add_argument("--entry", type=float, default=0.0)
    p_plan.add_argument("--qty", type=int, default=0)
    p_plan.add_argument("--mode", default="swing")
    sub.add_parser("alerts")

    args = parser.parse_args()
    if args.cmd == "universe":
        cmd_universe()
    elif args.cmd == "daily":
        cmd_daily()
    elif args.cmd == "orb":
        cmd_orb(args.at)
    elif args.cmd == "research":
        cmd_research(args.ticker)
    elif args.cmd == "plan":
        cmd_plan_and_size(args.target, args.ticker, args.entry, args.qty, args.mode)
    elif args.cmd == "alerts":
        cmd_alerts()


if __name__ == "__main__":
    main()
import argparse
import csv
import io
import json
import math
import random
import urllib.parse
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
TRADER_DIR = Path("trader")
STATE_DIR = TRADER_DIR / "state"
LOGS_DIR = TRADER_DIR / "logs"

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"

FALLBACK_NIFTY = [
    "RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "INFY", "BHARTIARTL", "SBIN",
    "LT", "ITC", "HINDUNILVR", "BAJFINANCE", "HCLTECH", "AXISBANK", "MARUTI",
    "SUNPHARMA", "TITAN", "TMPV", "NTPC", "M&M", "ADANIENT", "BEL",
    "HAL", "TRENT", "ETERNAL", "BHEL", "PFC", "RECLTD", "RVNL", "IRFC", "MAZDOCK",
    "COCHINSHIP", "BDL", "SOLARINDS", "DIXON", "PERSISTENT", "COFORGE", "KPITTECH",
    "POLYCAB", "KEI", "SIEMENS", "ABB", "CUMMINSIND", "CGPOWER", "SUZLON", "TATASTEEL",
    "JSWSTEEL", "HINDALCO", "VEDL", "DLF", "LODHA", "OBEROIRLTY", "GODREJPROP",
    "INDHOTEL", "TVSMOTOR", "BAJAJ-AUTO", "EICHERMOT", "HEROMOTOCO", "APOLLOHOSP",
    "MAXHEALTH", "FORTIS", "CIPLA", "DRREDDY", "DIVISLAB", "LUPIN", "AUROPHARMA",
    "TORNTPHARM", "BANKBARODA", "PNB", "CANBK", "UNIONBANK", "INDUSINDBK",
    "CHOLAFIN", "SHRIRAMFIN", "MUTHOOTFIN", "SBILIFE", "HDFCLIFE", "ICICIPRULI",
    "BAJAJFINSV", "JIOFIN", "BSE", "MCX", "CDSL", "ANGELONE", "IEX", "TATAELXSI",
    "MPHASIS", "LTIM", "TECHM", "WIPRO", "OFSS", "NAUKRI", "PAYTM", "POLICYBZR",
    "MOTHERSON", "NYKAA", "DMART", "POWERGRID", "COALINDIA", "ONGC", "IOC", "BPCL"
]


def ensure_dirs():
    TRADER_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> dict:
    ensure_dirs()
    cfg_path = TRADER_DIR / "config.json"
    defaults = {
        "budget_inr": 100000.0,
        "max_loss_per_trade_inr": 1000.0,
        "cash_buffer_pct": 10.0,
    }
    if cfg_path.exists():
        try:
            defaults.update(json.loads(cfg_path.read_text(encoding="utf-8")))
        except Exception:
            pass
    return defaults


def http_get(url: str, headers: dict | None = None, timeout: int = 12) -> bytes:
    hdrs = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def clean_sym(symbol: str) -> str:
    s = symbol.strip().upper().replace(".NS", "").replace(".BO", "")
    if s == "ZOMATO":
        return "ETERNAL"
    if s == "TATAMOTORS":
        return "TMPV"
    return s


def yf_sym(symbol: str) -> str:
    s = clean_sym(symbol)
    return f"{s}.NS"


def fetch_chart(symbol: str, interval: str = "1d", range_str: str = "3mo") -> dict | None:
    ys = urllib.parse.quote(yf_sym(symbol))
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ys}?interval={interval}&range={range_str}&includePrePost=false"
    try:
        raw = json.loads(http_get(url, timeout=10).decode("utf-8"))
        res = raw.get("chart", {}).get("result", [])
        if not res:
            return None
        r0 = res[0]
        ts = r0.get("timestamp") or []
        q = (r0.get("indicators", {}).get("quote") or [{}])[0]
        opens, highs, lows, closes, vols = (
            q.get("open") or [], q.get("high") or [], q.get("low") or [],
            q.get("close") or [], q.get("volume") or []
        )
        bars = []
        for i in range(len(ts)):
            if i < len(closes) and closes[i] is not None and opens[i] is not None:
                dt_ist = datetime.fromtimestamp(ts[i], tz=IST)
                bars.append({
                    "dt": dt_ist.strftime("%Y-%m-%d %H:%M"),
                    "date": dt_ist.strftime("%Y-%m-%d"),
                    "time": dt_ist.strftime("%H:%M"),
                    "open": float(opens[i]),
                    "high": float(highs[i] if highs[i] is not None else closes[i]),
                    "low": float(lows[i] if lows[i] is not None else closes[i]),
                    "close": float(closes[i]),
                    "volume": int(vols[i] or 0),
                })
        return {"symbol": clean_sym(symbol), "bars": bars}
    except Exception:
        return None


def cmd_universe():
    ensure_dirs()
    sources = [
        "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
        "https://raw.githubusercontent.com/kprohith/nse-stock-analysis/master/ind_nifty500list.csv",
    ]
    symbols = []
    for url in sources:
        try:
            raw = http_get(url, headers={"Referer": "https://www.nseindia.com/"}, timeout=12).decode("utf-8", errors="ignore")
            reader = csv.DictReader(io.StringIO(raw))
            for row in reader:
                sym = clean_sym(row.get("Symbol") or "")
                name = (row.get("Company Name") or sym).strip()
                ind = (row.get("Industry") or "").strip()
                if sym and row.get("Series", "EQ").strip() == "EQ":
                    symbols.append((sym, name, ind))
            if len(symbols) >= 100:
                break
        except Exception:
            continue

    if len(symbols) < 50:
        symbols = [(s, s, "NSE Liquid") for s in FALLBACK_NIFTY]

    lines = [f"{s}|{n}|{ind}" for s, n, ind in symbols]
    (TRADER_DIR / "universe.txt").write_text("\n".join(lines), encoding="utf-8")
    print(f"NSE Universe ready: {len(symbols)} cash-equity symbols saved to trader/universe.txt")


def load_universe_symbols() -> list[str]:
    u_path = TRADER_DIR / "universe.txt"
    if not u_path.exists():
        cmd_universe()
    syms = []
    for line in u_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            syms.append(clean_sym(line.split("|")[0]))
    return list(dict.fromkeys(syms))


def calc_rsi(closes: list[float], period: int = 14) -> float:
    if len(closes) <= period:
        return 50.0
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    avg_g = sum(gains[:period]) / period
    avg_l = sum(losses[:period]) / period
    for i in range(period, len(gains)):
        avg_g = (avg_g * (period - 1) + gains[i]) / period
        avg_l = (avg_l * (period - 1) + losses[i]) / period
    return 100.0 if avg_l == 0 else round(100.0 - (100.0 / (1.0 + avg_g / avg_l)), 1)


def cmd_daily():
    ensure_dirs()
    syms = load_universe_symbols()
    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
    print(f"Scanning {len(syms)} NSE cash equities ({now_ist})...")

    hits = []
    scanned = 0
    for sym in syms:
        chart = fetch_chart(sym, interval="1d", range_str="3mo")
        if not chart or len(chart["bars"]) < 22:
            continue
        bars = chart["bars"]
        last, prev = bars[-1], bars[-2]
        if last["close"] < 20 or last["volume"] < 100000:
            continue
        scanned += 1
        closes = [b["close"] for b in bars]
        highs_20 = max(b["high"] for b in bars[-21:-1])
        ma20 = sum(closes[-20:]) / 20.0
        rsi = calc_rsi(closes, 14)
        chg_pct = ((last["close"] - prev["close"]) / prev["close"]) * 100.0
        gap_pct = ((last["open"] - prev["close"]) / prev["close"]) * 100.0

        setups = []
        if last["close"] > highs_20:
            setups.append("20d_breakout")
        if gap_pct >= 3.0 and last["close"] >= last["open"]:
            setups.append("gap_up_hold")
        if prev["close"] < ma20 and last["close"] > ma20:
            setups.append("reclaim_ma20")
        if rsi < 32 and last["close"] > prev["close"]:
            setups.append("oversold_bounce")

        if setups:
            turnover_cr = round((last["close"] * last["volume"]) / 1e7, 2)
            hits.append({
                "symbol": sym,
                "session_date": last["date"],
                "price": round(last["close"], 2),
                "chg_pct": round(chg_pct, 2),
                "rsi": rsi,
                "turnover_cr": turnover_cr,
                "setups": setups,
                "tv_url": f"https://www.tradingview.com/chart/?symbol=NSE%3A{urllib.parse.quote(sym)}",
            })

    hits.sort(key=lambda x: x["turnover_cr"], reverse=True)
    out = {"mode": "daily", "updated_ist": now_ist, "scanned": scanned, "hits": hits}
    (TRADER_DIR / "watchlist.json").write_text(json.dumps(out, indent=2), encoding="utf-8")

    print(f"Daily scan complete ({scanned} liquid stocks): {len(hits)} setups found:")
    for h in hits[:20]:
        print(f"  {h['symbol']:<12} ₹{h['price']:>8.2f} ({h['chg_pct']:+5.2f}%)  RSI {h['rsi']:>4.1f}  ₹{h['turnover_cr']:>6.1f}Cr  [{', '.join(h['setups'])}]")


def cmd_orb(at_time: str):
    ensure_dirs()
    syms = load_universe_symbols()[:220]
    now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M IST")
    hits = []
    for sym in syms:
        chart = fetch_chart(sym, interval="5m", range_str="5d")
        if not chart or not chart["bars"]:
            continue
        last_date = chart["bars"][-1]["date"]
        day_bars = [b for b in chart["bars"] if b["date"] == last_date and b["time"] <= at_time]
        or_bars = [b for b in day_bars if "09:15" <= b["time"] < "09:30"]
        post_bars = [b for b in day_bars if b["time"] >= "09:30"]
        if len(or_bars) < 2 or not post_bars:
            continue
        or_high = max(b["high"] for b in or_bars)
        or_low = min(b["low"] for b in or_bars)
        latest = post_bars[-1]
        if latest["close"] > or_high:
            ext_pct = ((latest["close"] - or_high) / or_high) * 100.0
            hits.append({
                "symbol": sym,
                "price": round(latest["close"], 2),
                "or_high": round(or_high, 2),
                "or_low": round(or_low, 2),
                "ext_pct": round(ext_pct, 2),
                "bar_time": latest["time"],
                "setups": ["orb_15m"],
                "tv_url": f"https://www.tradingview.com/chart/?symbol=NSE%3A{urllib.parse.quote(sym)}",
            })
    hits.sort(key=lambda x: x["ext_pct"], reverse=True)
    out = {"mode": "orb", "at_time_ist": at_time, "updated_ist": now_ist, "hits": hits}
    (TRADER_DIR / "watchlist.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"ORB scan ({at_time} IST): {len(hits)} breakouts found.")
    for h in hits[:20]:
        print(f"  {h['bar_time']} IST  {h['symbol']:<12} ₹{h['price']:>8.2f}  OR {h['or_low']:.2f}-{h['or_high']:.2f}  (+{h['ext_pct']:.2f}%)")


def fetch_news(symbol: str) -> list[dict]:
    items = []
    try:
        q = urllib.parse.quote(f"{symbol} NSE stock when:14d")
        rss_url = f"https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
        xml_txt = http_get(rss_url, timeout=10).decode("utf-8", errors="ignore")
        import xml.etree.ElementTree as ET
        root = ET.fromstring(xml_txt)
        for it in root.findall(".//item")[:8]:
            items.append({
                "title": (it.findtext("title") or "").strip(),
                "link": (it.findtext("link") or "").strip(),
                "published": (it.findtext("pubDate") or "").strip(),
                "source": (it.findtext("source") or "News").strip(),
            })
    except Exception:
        pass
    return items


def cmd_research(symbol: str):
    ensure_dirs()
    sym = clean_sym(symbol)
    chart = fetch_chart(sym, interval="5m", range_str="5d")
    if not chart or not chart["bars"]:
        print(f"ERROR: Could not fetch 5m bars for {sym}.NS")
        return

    last_date = chart["bars"][-1]["date"]
    day_bars = [b for b in chart["bars"] if b["date"] == last_date]
    or_bars = [b for b in day_bars if "09:15" <= b["time"] < "09:30"]
    post_bars = [b for b in day_bars if b["time"] >= "09:30"]

    or_high = max(b["high"] for b in (or_bars or day_bars[:3]))
    or_low = min(b["low"] for b in (or_bars or day_bars[:3]))
    trig_bar = next((b for b in post_bars if b["close"] > or_high), None)
    latest = day_bars[-1]
    headlines = fetch_news(sym)

    entry_obj = {
        "symbol": sym,
        "market": "NSE cash-equity",
        "updated_ist": datetime.now(IST).isoformat(),
        "session_date": last_date,
        "opening_range": {
            "high": round(or_high, 2),
            "low": round(or_low, 2),
            "midpoint": round((or_high + or_low) / 2.0, 2),
        },
        "triggered": bool(trig_bar),
        "triggered_at_ist": f"{last_date} {trig_bar['time']} IST" if trig_bar else None,
        "trigger_price": round(trig_bar["close"], 2) if trig_bar else None,
        "latest_price": round(latest["close"], 2),
        "news": {"google_news_india": {"items": headlines}},
        "tradingview": f"https://www.tradingview.com/chart/?symbol=NSE%3A{urllib.parse.quote(sym)}",
    }
    (TRADER_DIR / "entry.json").write_text(json.dumps(entry_obj, indent=2), encoding="utf-8")
    print(f"Research saved for {sym}: LTP ₹{latest['close']:.2f} | OR ₹{or_low:.2f}–₹{or_high:.2f} | Triggered={bool(trig_bar)}")


def run_time_machine_sim(sym: str, entry_px: float, stop_px: float, target_px: float, qty: int, mode: str = "swing") -> dict:
    is_swing = mode.lower() == "swing"
    chart = fetch_chart(sym, interval="1d" if is_swing else "5m", range_str="1y" if is_swing else "60d")
    rets = []
    if chart and len(chart["bars"]) > 15:
        bars = chart["bars"]
        for i in range(1, len(bars)):
            if bars[i - 1]["close"] > 0:
                if is_swing or bars[i]["date"] == bars[i - 1]["date"]:
                    rets.append((bars[i]["close"] - bars[i - 1]["close"]) / bars[i - 1]["close"])
    if len(rets) < 15:
        rets = [0.008, -0.006, 0.012, -0.009, 0.004] if is_swing else [0.0015, -0.0012, 0.002, -0.0015, 0.0005]

    horizon = 15 if is_swing else 48  # 15 trading days for swing, 48 5m bars for intraday
    rng = random.Random(42)
    t_first, s_first, neither = 0, 0, 0
    end_pnls = []

    for _ in range(5000):
        px = entry_px
        outcome = "neither"
        for _ in range(horizon):
            px *= (1.0 + rng.choice(rets))
            if px <= stop_px:
                outcome = "stop"
                px = stop_px
                break
            if px >= target_px:
                outcome = "target"
                px = target_px
                break
        if outcome == "target":
            t_first += 1
        elif outcome == "stop":
            s_first += 1
        else:
            neither += 1
        end_pnls.append((px - entry_px) * max(qty, 1))

    t_pct = round((t_first / 5000) * 100, 1)
    s_pct = round((s_first / 5000) * 100, 1)
    n_pct = round((neither / 5000) * 100, 1)
    avg_pnl = round(sum(end_pnls) / len(end_pnls), 2)
    win_profit = round((target_px - entry_px) * max(qty, 1), 2)
    loss_hit = round((entry_px - stop_px) * max(qty, 1), 2)
    verdict = f"Positive edge (+₹{avg_pnl}/trade)" if avg_pnl > 0 and t_pct > s_pct else f"Negative/flat edge (₹{avg_pnl}/trade)"

    return {
        "symbol": sym,
        "strategy": "5-15d CNC Swing" if is_swing else "Intraday ORB",
        "replays": 5000,
        "entry_price": entry_px,
        "stop_loss": stop_px,
        "target_price": target_px,
        "qty": max(qty, 1),
        "target_first_pct": t_pct,
        "stop_first_pct": s_pct,
        "neither_pct": n_pct,
        "win_profit_inr": win_profit,
        "stop_loss_inr": loss_hit,
        "expected_pnl_inr": avg_pnl,
        "verdict": verdict,
    }


def cmd_plan_and_size(target_r: str = "2R", custom_ticker: str = "", custom_entry: float = 0.0, custom_qty: int = 0, mode: str = "swing"):
    ensure_dirs()
    cfg = load_config()
    sym = clean_sym(custom_ticker) if custom_ticker.strip() else ""

    entry = {}
    if (TRADER_DIR / "entry.json").exists():
        entry = json.loads((TRADER_DIR / "entry.json").read_text(encoding="utf-8"))
    if not sym:
        sym = entry.get("symbol", "")
    if not sym:
        print("ERROR: Enter a ticker or run Research first.")
        return

    # Refresh latest price & OR if ticker was entered directly
    if entry.get("symbol") != sym or custom_entry > 0:
        chart = fetch_chart(sym, interval="5m", range_str="5d")
        if chart and chart["bars"]:
            last_date = chart["bars"][-1]["date"]
            day_bars = [b for b in chart["bars"] if b["date"] == last_date]
            or_bars = [b for b in day_bars if "09:15" <= b["time"] < "09:30"] or day_bars[:3]
            or_high = round(max(b["high"] for b in or_bars), 2)
            or_low = round(min(b["low"] for b in or_bars), 2)
            ltp = round(day_bars[-1]["close"], 2)
        else:
            ltp = custom_entry or 100.0
            or_high, or_low = round(ltp * 1.01, 2), round(ltp * 0.99, 2)
    else:
        ltp = float(entry.get("latest_price") or entry.get("trigger_price") or 100.0)
        or_high = float(entry.get("opening_range", {}).get("high") or ltp * 1.01)
        or_low = float(entry.get("opening_range", {}).get("low") or ltp * 0.99)

    ep = round(custom_entry if custom_entry > 0 else ltp, 2)
    # Stop below OR low (or 2.5% swing buffer if OR is very tight)
    stop_px = round(min(or_low * 0.997, ep * 0.97), 2)
    risk_per_sh = round(max(ep - stop_px, ep * 0.01), 2)
    stop_px = round(ep - risk_per_sh, 2)
    r_mult = 1.0 if target_r.upper() == "1R" else 2.0
    target_px = round(ep + risk_per_sh * r_mult, 2)

    budget = float(cfg["budget_inr"])
    max_loss_cap = float(cfg["max_loss_per_trade_inr"])
    usable_cash = budget * (1.0 - float(cfg["cash_buffer_pct"]) / 100.0)

    if custom_qty > 0:
        qty = custom_qty
    else:
        qty = max(0, min(int(max_loss_cap // risk_per_sh), int(usable_cash // ep)))

    cap_req = round(qty * ep, 2)
    actual_max_loss = round(qty * risk_per_sh, 2)

    plan_obj = {
        "symbol": sym,
        "entry_price": ep,
        "stop_loss": stop_px,
        "target_price": target_px,
        "risk_per_share": risk_per_sh,
        "reward_risk": r_mult,
    }
    (TRADER_DIR / "plan.json").write_text(json.dumps(plan_obj, indent=2), encoding="utf-8")

    tm_obj = run_time_machine_sim(sym, ep, stop_px, target_px, qty, mode=mode)
    (TRADER_DIR / "timemachine.json").write_text(json.dumps(tm_obj, indent=2), encoding="utf-8")

    order_obj = {
        "symbol": sym,
        "product": "CNC",
        "quantity": qty,
        "entry_price": ep,
        "stop_loss": stop_px,
        "target_price": target_px,
        "capital_required_inr": cap_req,
        "max_loss_inr": actual_max_loss,
    }
    (TRADER_DIR / "orders.json").write_text(json.dumps(order_obj, indent=2), encoding="utf-8")

    reasons = []
    if qty <= 0:
        reasons.append("Quantity is 0 (exceeds INR budget/risk cap)")
    if cap_req > usable_cash:
        reasons.append(f"Capital ₹{cap_req:,.2f} exceeds usable cash ₹{usable_cash:,.2f}")
    if actual_max_loss > max_loss_cap:
        reasons.append(f"Max loss ₹{actual_max_loss:,.2f} exceeds cap ₹{max_loss_cap:,.2f}")

    verdict = "PASS" if not reasons else "BLOCK"
    risk_obj = {
        "verdict": verdict,
        "symbol": sym,
        "qty": qty,
        "capital_required_inr": cap_req,
        "max_loss_inr": actual_max_loss,
        "reasons": reasons,
    }
    (STATE_DIR / "risk.json").write_text(json.dumps(risk_obj, indent=2), encoding="utf-8")

    print(f"=== PLAN & TIME MACHINE ({sym} | {tm_obj['strategy']}) ===")
    print(f"Entry: ₹{ep:.2f} | Stop-Loss: ₹{stop_px:.2f} | Target ({target_r}): ₹{target_px:.2f}")
    print(f"CNC Qty: {qty} sh | Capital: ₹{cap_req:,.2f} | Max Loss: ₹{actual_max_loss:,.2f} | Risk Gate: {verdict}")
    print(f"5,000 Replays: {tm_obj['target_first_pct']}% Target (+₹{tm_obj['win_profit_inr']:,.2f}) vs {tm_obj['stop_first_pct']}% Stop (-₹{tm_obj['stop_loss_inr']:,.2f}) | Expected P&L: ₹{tm_obj['expected_pnl_inr']:+,.2f} -> {tm_obj['verdict']}")


def cmd_alerts():
    ensure_dirs()
    plan_path = TRADER_DIR / "plan.json"
    if not plan_path.exists():
        print("No active plan found.")
        return
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    sym = plan["symbol"]
    chart = fetch_chart(sym, interval="5m", range_str="1d")
    if not chart or not chart["bars"]:
        print(f"Could not fetch live quote for {sym}.")
        return
    px = chart["bars"][-1]["close"]
    now_ist = datetime.now(IST).strftime("%H:%M IST")
    status = "HOLDING"
    if px <= plan["stop_loss"]:
        status = "ALERT: STOP-LOSS HIT!"
    elif px >= plan["target_price"]:
        status = "ALERT: TARGET REACHED!"
    print(f"[{now_ist}] {sym} LTP: ₹{px:.2f} | Stop ₹{plan['stop_loss']:.2f} | Target ₹{plan['target_price']:.2f} -> {status}")


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("universe")
    sub.add_parser("daily")
    p_orb = sub.add_parser("orb")
    p_orb.add_argument("--at", default="09:45")
    p_res = sub.add_parser("research")
    p_res.add_argument("ticker")
    p_plan = sub.add_parser("plan")
    p_plan.add_argument("--target", default="2R")
    p_plan.add_argument("--ticker", default="")
    p_plan.add_argument("--entry", type=float, default=0.0)
    p_plan.add_argument("--qty", type=int, default=0)
    p_plan.add_argument("--mode", default="swing")
    sub.add_parser("alerts")

    args = parser.parse_args()
    if args.cmd == "universe":
        cmd_universe()
    elif args.cmd == "daily":
        cmd_daily()
    elif args.cmd == "orb":
        cmd_orb(args.at)
    elif args.cmd == "research":
        cmd_research(args.ticker)
    elif args.cmd == "plan":
        cmd_plan_and_size(args.target, args.ticker, args.entry, args.qty, args.mode)
    elif args.cmd == "alerts":
        cmd_alerts()


if __name__ == "__main__":
    main()
