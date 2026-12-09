import json
import os
import subprocess
import sys
import urllib.request
import urllib.error
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI(title="Day-Trader Skill Control Center")

ROOT_DIR = Path(__file__).resolve().parent
TRADER_DIR = ROOT_DIR / "trader"
SKILLS_DIR = ROOT_DIR / "skills"


def ensure_config():
    TRADER_DIR.mkdir(parents=True, exist_ok=True)
    cfg_path = TRADER_DIR / "config.json"
    if not cfg_path.exists():
        default_cfg = {
            "budget": float(os.getenv("TRADER_BUDGET", "5000")),
            "max_loss_per_trade_usd": float(os.getenv("TRADER_MAX_LOSS", "50")),
            "cash_buffer_pct": float(os.getenv("TRADER_CASH_BUFFER", "10")),
            "sec_user_agent": os.getenv("SEC_USER_AGENT", "Adil Qureshi adil@example.com"),
            "paper": True,
            "alpaca_api_key": os.getenv("ALPACA_API_KEY", ""),
            "alpaca_secret_key": os.getenv("ALPACA_SECRET_KEY", ""),
        }
        cfg_path.write_text(json.dumps(default_cfg, indent=2), encoding="utf-8")


def run_skill(rel_script: str, args: list[str]) -> dict:
    ensure_config()
    script_path = SKILLS_DIR / rel_script
    if not script_path.exists():
        raise HTTPException(status_code=404, detail=f"Script not found: {script_path}")
    cmd = [sys.executable, str(script_path)] + args
    proc = subprocess.run(
        cmd,
        cwd=str(ROOT_DIR),
        capture_output=True,
        text=True,
        timeout=300,
    )
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


def read_json_safe(path: Path):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        return {"_error": str(e)}


@app.get("/")
def serve_ui():
    return FileResponse(ROOT_DIR / "index.html")


@app.get("/api/state")
def get_state():
    ensure_config()
    return {
        "config": read_json_safe(TRADER_DIR / "config.json"),
        "watchlist": read_json_safe(TRADER_DIR / "watchlist.json"),
        "entry": read_json_safe(TRADER_DIR / "entry.json"),
        "plan": read_json_safe(TRADER_DIR / "plan.json"),
        "timemachine": read_json_safe(TRADER_DIR / "timemachine.json"),
        "orders": read_json_safe(TRADER_DIR / "orders.json"),
        "risk": read_json_safe(TRADER_DIR / "state" / "risk.json"),
        "broker": read_json_safe(TRADER_DIR / "state" / "broker.json"),
        "alerts": read_json_safe(TRADER_DIR / "alerts.json"),
    }


class ConfigUpdate(BaseModel):
    budget: float = 5000
    max_loss_per_trade_usd: float = 50
    cash_buffer_pct: float = 10
    sec_user_agent: str = "Adil Qureshi adil@example.com"
    paper: bool = True
    alpaca_api_key: str = ""
    alpaca_secret_key: str = ""


@app.post("/api/config")
def save_config(cfg: ConfigUpdate):
    ensure_config()
    existing = read_json_safe(TRADER_DIR / "config.json") or {}
    if not isinstance(existing, dict):
        existing = {}
    existing.update(cfg.model_dump())
    (TRADER_DIR / "config.json").write_text(json.dumps(existing, indent=2), encoding="utf-8")
    return {"ok": True, "config": existing}


@app.post("/api/scan/{mode}")
def run_scan(mode: str, at_time: str = ""):
    if mode == "universe":
        return run_skill("trader-scanner/scan.py", ["universe"])
    elif mode == "daily":
        return run_skill("trader-scanner/scan.py", ["daily"])
    elif mode == "orb":
        args = ["orb"]
        if at_time.strip():
            args += ["--at", at_time.strip()]
        return run_skill("trader-scanner/scan.py", args)
    raise HTTPException(status_code=400, detail="Invalid scan mode")


@app.post("/api/research/{ticker}")
def research_ticker(ticker: str):
    sym = ticker.upper().strip()
    news_res = run_skill("trader-news/news.py", ["--tickers", sym])
    entry_res = run_skill("trader-entry/entry.py", [sym, "--write"])
    return {"news": news_res, "entry": entry_res, "state": get_state()}


@app.post("/api/plan-and-size")
def plan_and_size(target_r: str = "2R"):
    exit_res = run_skill("trader-exit/exit.py", ["--target", target_r, "--write"])
    tm_res = run_skill("trader-timemachine/timemachine.py", ["run", "--write"])
    budget_res = run_skill("trader-budget/size.py", ["--write"])
    risk_res = run_skill("trader-risk/check.py", [])
    return {
        "exit": exit_res,
        "timemachine": tm_res,
        "budget": budget_res,
        "risk": risk_res,
        "state": get_state(),
    }


@app.post("/api/alerts/{action}")
def manage_alerts(action: str):
    if action == "add":
        return run_skill("trader-alerts/alerts.py", ["add", "--from-plan"])
    elif action == "check":
        return run_skill("trader-alerts/alerts.py", ["check"])
    raise HTTPException(status_code=400, detail="Invalid alert action")


@app.post("/api/execute-paper")
def execute_paper_order():
    ensure_config()
    cfg = read_json_safe(TRADER_DIR / "config.json") or {}
    orders_data = read_json_safe(TRADER_DIR / "orders.json")

    if not orders_data:
        raise HTTPException(status_code=400, detail="No orders.json found. Run Plan & Size first.")

    orders_list = orders_data.get("orders", [orders_data]) if isinstance(orders_data, dict) else orders_data
    if not orders_list:
        raise HTTPException(status_code=400, detail="orders.json has no orders.")
    order = orders_list[0]

    api_key = (cfg.get("alpaca_api_key") or os.getenv("ALPACA_API_KEY", "")).strip()
    secret_key = (cfg.get("alpaca_secret_key") or os.getenv("ALPACA_SECRET_KEY", "")).strip()
    if not api_key or not secret_key:
        return {
            "ok": False,
            "simulated": True,
            "message": "Alpaca Paper API keys not set. Order ready in trader/orders.json:",
            "order": order,
        }

    url = "https://paper-api.alpaca.markets/v2/orders"
    req = urllib.request.Request(
        url,
        data=json.dumps(order).encode("utf-8"),
        headers={
            "APCA-API-KEY-ID": api_key,
            "APCA-API-SECRET-KEY": secret_key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return {"ok": True, "alpaca_response": body}
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="ignore")
        return {"ok": False, "status": e.code, "error": err_body}