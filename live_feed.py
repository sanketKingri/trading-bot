"""
Angel One SmartAPI helper: login, live prices, real option contracts.
READ ONLY. This file never places, changes or cancels an order.
Your login details are read from .streamlit/secrets.toml on YOUR laptop. Never put that file on GitHub.
"""
import datetime as dt
import time

import requests

MASTER_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"

# index name on screen -> (exchange, token). The option name in Angel One's list is in OPTION_NAMES.
INDEX_TOKENS = {"NIFTY 50": ("NSE", "99926000"), "BANK NIFTY": ("NSE", "99926009"), "SENSEX": ("BSE", "99919000")}
OPTION_NAMES = {"NIFTY 50": "NIFTY", "BANK NIFTY": "BANKNIFTY", "SENSEX": "SENSEX", "CRUDE OIL": "CRUDEOIL"}


def login(api_key, client_code, pin, totp_secret):
    """Logs in. The 6-digit TOTP code is worked out from your TOTP secret. Returns (session or None, message)."""
    try:
        import pyotp
        from SmartApi import SmartConnect
    except Exception as e:  # library not installed
        return None, "Angel One library missing (%s). Run run.bat again." % e
    msg = "login failed"
    try:
        obj = SmartConnect(api_key=api_key)
        secret = str(totp_secret).replace(" ", "")
        for _ in range(3):
            data = obj.generateSession(str(client_code), str(pin), pyotp.TOTP(secret).now())
            if data and data.get("status"):
                return obj, "ok"
            msg = (data or {}).get("message", "login failed")
            if "totp" in str(msg).lower():
                time.sleep(3)  # wait for the next code
                continue
            break
    except Exception as e:
        msg = str(e)
    return None, msg


def _parse_expiry(text):
    try:
        return dt.datetime.strptime(str(text).strip().upper(), "%d%b%Y").date()
    except Exception:
        return None


def load_master():
    """Angel One's list of all instruments (big file, downloaded once per day)."""
    rows = requests.get(MASTER_URL, timeout=90).json()
    equities, options, crude = {}, {}, []
    for x in rows:
        seg, typ, name = x.get("exch_seg"), x.get("instrumenttype", ""), x.get("name", "")
        sym = x.get("symbol", "")
        if seg == "NSE" and sym.endswith("-EQ"):
            equities[name] = x["token"]
        elif typ in ("OPTSTK", "OPTIDX", "OPTFUT"):
            exp = _parse_expiry(x.get("expiry"))
            kind = "CE" if sym.endswith("CE") else ("PE" if sym.endswith("PE") else None)
            if exp is None or kind is None:
                continue
            try:
                strike = float(x["strike"]) / 100.0
                lot = int(float(x.get("lotsize") or 1))
            except Exception:
                continue
            options.setdefault(name, []).append((exp, strike, kind, x["token"], sym, seg, lot))
        elif typ == "FUTCOM" and seg == "MCX" and name == "CRUDEOIL":
            exp = _parse_expiry(x.get("expiry"))
            if exp:
                crude.append((exp, x["token"]))
    return {"equities": equities, "options": options, "crude": sorted(crude)}


def fetch_ltp(sess, exch_tokens):
    """Live last prices. exch_tokens = {"NSE": [tokens], ...}. Returns {(exchange, token): price}."""
    out, calls = {}, 0
    for exch, toks in exch_tokens.items():
        toks = list(dict.fromkeys(toks))
        for i in range(0, len(toks), 50):  # Angel One allows 50 per request, about 1 request per second
            if calls:
                time.sleep(1.1)
            calls += 1
            try:
                r = sess.getMarketData("LTP", {exch: toks[i:i + 50]})
            except Exception:
                continue
            if r and r.get("status"):
                for f in (r.get("data") or {}).get("fetched", []):
                    try:
                        out[(f.get("exchange", exch), str(f["symbolToken"]))] = float(f["ltp"])
                    except Exception:
                        pass
    return out


def spot_prices(sess, master, symbols, today):
    """Live price of every stock, Nifty 50, Bank Nifty, Sensex and Crude Oil. Returns {name: price}."""
    want = {}  # (exchange, token) -> name
    for s in symbols:
        tk = master["equities"].get(s)
        if tk:
            want[("NSE", tk)] = s
    for name, (exch, tk) in INDEX_TOKENS.items():
        want[(exch, tk)] = name
    live = [c for c in master["crude"] if c[0] >= today]
    if live:
        want[("MCX", live[0][1])] = "CRUDE OIL"
    by_exch = {}
    for (exch, tk) in want:
        by_exch.setdefault(exch, []).append(tk)
    got = fetch_ltp(sess, by_exch)
    return {want[k]: v for k, v in got.items() if k in want and v > 0}


def pick_option(master, key, spot, side, today, min_days=2):
    """Real option contract closest to the price. BUY -> CALL (CE), SELL -> PUT (PE).
    Uses the nearest expiry that is at least min_days away (an option that expires today is too risky)."""
    rows = master["options"].get(OPTION_NAMES.get(key, key))
    if not rows:
        return None
    kind = "CE" if side == "BUY" else "PE"
    mine = [r for r in rows if r[2] == kind and (r[0] - today).days >= 0]
    far = [r for r in mine if (r[0] - today).days >= min_days]
    mine = far or mine
    if not mine:
        return None
    expiry = min(r[0] for r in mine)
    cands = [r for r in mine if r[0] == expiry]
    best = min(cands, key=lambda r: abs(r[1] - spot))
    if abs(best[1] - spot) > 0.08 * spot:  # strikes look wrong, do not guess
        return None
    exp, strike, kind, token, symbol, exch, lot = best
    return {"token": token, "symbol": symbol, "exch": exch, "strike": strike, "kind": kind,
            "expiry": exp, "lot": lot, "name": OPTION_NAMES.get(key, key)}


def option_price(sess, contract):
    got = fetch_ltp(sess, {contract["exch"]: [contract["token"]]})
    return got.get((contract["exch"], contract["token"]))