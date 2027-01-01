"""Quick check: does the Angel One login work and do we get a price? Prints no secrets."""
import sys

try:
    import tomllib
except ImportError:
    import tomli as tomllib
import pyotp
from SmartApi import SmartConnect

with open(".streamlit/secrets.toml", "rb") as f:
    c = tomllib.load(f)["angel_one"]

obj = SmartConnect(api_key=c["api_key"])
data = obj.generateSession(c["client_code"], c["pin"], pyotp.TOTP(c["totp_secret"].replace(" ", "")).now())
if not data or not data.get("status"):
    print("LOGIN FAILED:", (data or {}).get("message"))
    sys.exit()
print("LOGIN OK")
r = obj.getMarketData("LTP", {"NSE": ["3045"]})  # 3045 = SBIN
if r and r.get("status") and r["data"]["fetched"]:
    print("SBIN price from Angel One:", r["data"]["fetched"][0]["ltp"])
else:
    print("PRICE FAILED:", r)