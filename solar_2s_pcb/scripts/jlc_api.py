"""
jlc_api.py - minimal client for the JLCPCB Open API (open.jlcpcb.com).

Credentials are NEVER stored in this repo. They are read from environment
variables, or from ~/.jlcpcb.env (one KEY=value per line):
    JLCPCB_APP_ID, JLCPCB_ACCESS_KEY, JLCPCB_SECRET_KEY

Request signing (JLCPCB "API Request Signature" doc):
    string_to_sign = METHOD\\n PATH[?query]\\n TIMESTAMP\\n NONCE\\n BODY\\n   (BODY empty for GET)
    signature      = base64(HMAC-SHA256(secret_key, string_to_sign))
    Authorization: JOP appid="..",accesskey="..",nonce="..",timestamp="..",signature=".."

Usage:
    python scripts/jlc_api.py selftest          # check signing against the doc's sample
    python scripts/jlc_api.py get <path>        # signed GET, prints the JSON reply
"""
import base64, hashlib, hmac, json, os, secrets, string, sys, time, urllib.request, urllib.error

HOST = "https://open.jlcpcb.com"
ENV_FILE = os.path.join(os.path.expanduser("~"), ".jlcpcb.env")

def credentials():
    vals = {}
    if os.path.exists(ENV_FILE):
        for line in open(ENV_FILE, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1); vals[k.strip()] = v.strip()
    get = lambda k: os.environ.get(k) or vals.get(k)
    app, ak, sk = get("JLCPCB_APP_ID"), get("JLCPCB_ACCESS_KEY"), get("JLCPCB_SECRET_KEY")
    if not (app and ak and sk):
        sys.exit(f"Set JLCPCB_APP_ID / JLCPCB_ACCESS_KEY / JLCPCB_SECRET_KEY (env or {ENV_FILE})")
    return app, ak, sk

def sign(secret_key, method, path, timestamp, nonce, body=""):
    s = f"{method.upper()}\n{path}\n{timestamp}\n{nonce}\n{body}\n"
    return base64.b64encode(hmac.new(secret_key.encode(), s.encode(), hashlib.sha256).digest()).decode()

def new_nonce():
    abc = string.ascii_letters + string.digits
    return "".join(secrets.choice(abc) for _ in range(32))

def request(method, path, body=None):
    app, ak, sk = credentials()
    raw = json.dumps(body, separators=(",", ":")) if body is not None else ""
    ts, nonce = str(int(time.time())), new_nonce()
    sig = sign(sk, method, path, ts, nonce, raw if method.upper() != "GET" else "")
    auth = f'JOP appid="{app}",accesskey="{ak}",nonce="{nonce}",timestamp="{ts}",signature="{sig}"'
    req = urllib.request.Request(HOST + path, method=method.upper(),
                                 data=raw.encode() if raw else None,
                                 headers={"Authorization": auth, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")

def selftest():
    # Sample from JLCPCB's signature doc (sample keys, not real ones)
    got = sign("z0BWlikshimuyiwBsH1i2qwnzMb3j3kA", "POST", "/order/v1/createOrder", "1625208260",
               "IZHEJYNIHYZIE8S0LLC0VWTPJVRRTO50",
               '{"goodsId":100,"quantity":52,"createdTime":"2024-03-21 10:03:20"}')
    want = "sygwKhKBkLwHVv0c7D+a/A7JTEJjGH/kLugFKh16918="
    print("signature", "OK" if got == want else f"MISMATCH: got {got}")
    return got == want

if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "selftest":
        sys.exit(0 if selftest() else 1)
    if len(sys.argv) == 3 and sys.argv[1] == "get":
        status, text = request("GET", sys.argv[2])
        print("HTTP", status); print(text)
        sys.exit(0)
    print(__doc__)
