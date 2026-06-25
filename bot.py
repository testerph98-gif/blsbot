#!/usr/bin/env python3.11
"""
BLS Appointment Monitor — Full Playwright Automation
- Runs entirely in Chromium (no raw HTTP sessions)
- Auto-solves number-grid captcha with EasyOCR
- Rotates proxy port instantly on CloudFront 403
- Polls /appointment/newappointment every 5s
- Telegram alerts + password auth
"""

import re, os, sys, time, json, logging, threading, traceback
from io import BytesIO
from datetime import datetime
from logging.handlers import RotatingFileHandler

import requests as _req

# ─── Config ───────────────────────────────────────────────────────────────────
EMAIL    = "diyaf31666@preparmy.com"
PASSWORD = "Preparmy@789"

PROXY_USER  = "34a9123c56962b80"
PROXY_PASS  = "OyUxJhYDq4p9vgBe"
PROXY_HOST  = "res.proxy-seller.com"
PROXY_PORTS = [10003, 10004, 10006, 10007, 10008, 10009, 10010]

TELEGRAM_TOKEN = "8809326610:AAFhf1fgVBvoDRWCdIumrUzUK3A4qW7vL04"
BOT_PASSWORD   = "bls2026"

BASE_URL      = "https://morocco.blsportugal.com/MAR"
POLL_INTERVAL = 5
LOGIN_ATTEMPTS = 3
HEADLESS = False

# ─── Logging ──────────────────────────────────────────────────────────────────
class C:
    RESET="\033[0m"; GREEN="\033[92m"; YELLOW="\033[93m"
    RED="\033[91m";  CYAN="\033[96m";  BOLD="\033[1m"

logger = logging.getLogger("bls")
logger.setLevel(logging.DEBUG)
_h = RotatingFileHandler("bot.log", maxBytes=5*1024*1024, backupCount=3, encoding="utf-8")
_h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
logger.addHandler(_h)

def _ts(): return datetime.now().strftime("[%H:%M:%S]")
def log_ok(m):    print(f"{C.GREEN}{_ts()} ✓ {m}{C.RESET}", flush=True); logger.info("✓ %s", m)
def log_wait(m):  print(f"{C.YELLOW}{_ts()} ~ {m}{C.RESET}", flush=True); logger.debug("~ %s", m)
def log_err(m):   print(f"{C.RED}{_ts()} ✗ {m}{C.RESET}", flush=True);   logger.error("✗ %s", m)
def log_info(m):  print(f"{C.CYAN}{_ts()} → {m}{C.RESET}", flush=True);  logger.info("→ %s", m)
def log_alert(m): print(f"{C.GREEN}{C.BOLD}{_ts()} 🚨 {m}{C.RESET}", flush=True); logger.info("🚨 %s", m)

# ─── Proxy ────────────────────────────────────────────────────────────────────
_port_idx = 0

def current_port(): return PROXY_PORTS[_port_idx]

def rotate_proxy():
    global _port_idx
    _port_idx = (_port_idx + 1) % len(PROXY_PORTS)
    log_info(f"Proxy rotated → port {current_port()}")

def playwright_proxy():
    return {"server": f"http://{PROXY_HOST}:{current_port()}",
            "username": PROXY_USER, "password": PROXY_PASS}

def proxy_url():
    return f"http://{PROXY_USER}:{PROXY_PASS}@{PROXY_HOST}:{current_port()}"

def get_external_ip():
    try:
        r = _req.get("https://api.ipify.org",
                     proxies={"http": proxy_url(), "https": proxy_url()}, timeout=8)
        return r.text.strip()
    except Exception:
        return "?"

# ─── Telegram ─────────────────────────────────────────────────────────────────
_authenticated = set()
_pending_auth  = set()
_auth_lock     = threading.Lock()
_tg_offset     = 0
_stop_event    = threading.Event()
TG = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}"

def tg_send(chat_id, text):
    try:
        _req.post(f"{TG}/sendMessage",
                  json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"}, timeout=10)
    except Exception as e:
        logger.error("tg_send: %s", e)

def send_telegram(text):
    with _auth_lock:
        recips = list(_authenticated)
    for cid in recips:
        tg_send(cid, text)

def tg_get_updates(offset=0):
    try:
        r = _req.get(f"{TG}/getUpdates",
                     params={"offset": offset, "timeout": 8, "allowed_updates": ["message"]},
                     timeout=15)
        if r.status_code == 200:
            return r.json().get("result", [])
    except Exception:
        pass
    return []

class TelegramPoller(threading.Thread):
    def __init__(self, stats):
        super().__init__(daemon=True, name="TGPoller")
        self._stats = stats

    def run(self):
        global _tg_offset
        log_info("Telegram bot live — /start to authenticate")
        while not _stop_event.is_set():
            for upd in tg_get_updates(offset=_tg_offset):
                _tg_offset = upd["update_id"] + 1
                self._handle(upd)
            time.sleep(1)

    def _handle(self, upd):
        msg = upd.get("message")
        if not msg: return
        chat_id = msg["chat"]["id"]
        text    = (msg.get("text") or "").strip()
        name    = msg.get("from", {}).get("first_name", "User")
        with _auth_lock:
            is_auth = chat_id in _authenticated
            is_pend = chat_id in _pending_auth

        if text.lower() == "/start":
            with _auth_lock: _pending_auth.add(chat_id)
            tg_send(chat_id, "👋 <b>BLS Bot</b>\n\nEnter the bot password:")
            return
        if is_pend and not is_auth:
            if text == BOT_PASSWORD:
                with _auth_lock:
                    _authenticated.add(chat_id)
                    _pending_auth.discard(chat_id)
                tg_send(chat_id, f"✅ <b>Welcome, {name}!</b>\nCommands: /status  /stop")
            else:
                tg_send(chat_id, "❌ Wrong password.")
            return
        if not is_auth:
            tg_send(chat_id, "🔒 Send /start first.")
            return
        rt = int(time.time() - self._stats.get("start_time", time.time()))
        if text.lower() == "/status":
            tg_send(chat_id,
                f"📊 <b>Status</b>\n"
                f"Polls:   <code>{self._stats.get('polls', 0)}</code>\n"
                f"Runtime: <code>{rt//60}m {rt%60}s</code>\n"
                f"Proxy:   <code>port {current_port()} | {self._stats.get('ip','?')}</code>\n"
                f"Session: <code>{'✓ active' if self._stats.get('session_ok') else '✗'}</code>")
        elif text.lower() == "/stop":
            tg_send(chat_id, "🛑 Stopping...")
            _stop_event.set()
        else:
            tg_send(chat_id, "Commands: /status  /stop")

# ─── OCR (pytesseract — no model download required) ──────────────────────────
# ─── CNN tile reader ─────────────────────────────────────────────────────────
_cnn_model = None

def _load_cnn():
    global _cnn_model
    if _cnn_model is not None:
        return _cnn_model
    model_path = os.path.join(os.path.dirname(__file__), "captcha_model.pth")
    if not os.path.exists(model_path):
        log_err("captcha_model.pth not found — run train_cnn.py first")
        return None
    try:
        import torch
        import numpy as np
        from train_cnn import TileCNN, IMG_SIZE
        m = TileCNN()
        m.load_state_dict(torch.load(model_path, map_location="cpu"))
        m.eval()
        _cnn_model = m
        log_ok("CNN model loaded")
        return _cnn_model
    except Exception as e:
        log_err(f"Failed to load CNN model: {e}")
        return None


def ocr_tile(img_bytes):
    """Predict 3-digit number from captcha tile using trained CNN."""
    try:
        import torch
        import numpy as np
        from PIL import Image as _Image
        from train_cnn import IMG_SIZE

        model = _load_cnn()
        if model is None:
            return ""

        img = _Image.open(BytesIO(img_bytes)).convert("RGB")
        img = img.resize((IMG_SIZE, IMG_SIZE), _Image.LANCZOS)
        arr = np.array(img, dtype=np.float32) / 255.0
        tensor = torch.from_numpy(arr.transpose(2, 0, 1)).unsqueeze(0)

        with torch.no_grad():
            o0, o1, o2 = model(tensor)
        d0 = o0.argmax(1).item()
        d1 = o1.argmax(1).item()
        d2 = o2.argmax(1).item()
        return f"{d0}{d1}{d2}"
    except Exception as e:
        log_err(f"CNN predict error: {e}")
        return ""


# ─── Captcha ──────────────────────────────────────────────────────────────────
def solve_captcha(page):
    try:
        prompt_el   = page.locator("text=/Please select all boxes/").first
        prompt_text = prompt_el.inner_text(timeout=5000)
        match       = re.search(r"\d+", prompt_text)
        if not match:
            log_err(f"Cannot parse target from: '{prompt_text}'")
            return False, 0
        target = match.group(0)
        log_info(f"Captcha target: {target}")
    except Exception as e:
        log_err(f"Captcha prompt not found: {e}")
        return False, 0

    # Collect all unique tile locators by position
    seen = {}
    try:
        all_imgs = page.locator("img").all()
    except Exception as e:
        log_err(f"Could not list images: {e}")
        return False, 0

    for loc in all_imgs:
        try:
            box = loc.bounding_box()
            if not box: continue
            w, h = box["width"], box["height"]
            if not (90 <= w <= 130 and 90 <= h <= 130): continue
            src = loc.get_attribute("src") or ""
            if not src.startswith("data:image"): continue
            pos = (round(box["x"] / 5) * 5, round(box["y"] / 5) * 5)
            if pos not in seen:
                seen[pos] = (loc, box)
        except Exception:
            continue

    if not seen:
        log_err("No captcha tiles found")
        return False, 0

    tiles = sorted(seen.items(), key=lambda t: (t[0][1], t[0][0]))
    log_info(f"Found {len(tiles)} captcha tiles")

    # Save a debug full screenshot showing what the browser currently sees
    try:
        page.screenshot(path="/tmp/bls_captcha_solve.png")
    except Exception:
        pass

    # Ensure finetune dir exists for collecting real labeled samples
    finetune_dir = os.path.join(os.path.dirname(__file__), "finetune")
    os.makedirs(finetune_dir, exist_ok=True)
    session_ts = int(time.time())

    clicked = 0
    for i, (pos, (loc, box)) in enumerate(tiles):
        try:
            # Use Playwright's element screenshot — handles DPR automatically,
            # captures the EXACT current GIF frame being displayed
            img_bytes = loc.screenshot()
            # Save tile to finetune/ for labeling (user renames to e.g. 836.png)
            try:
                ft_path = os.path.join(finetune_dir, f"raw_{session_ts}_{i:02d}.png")
                with open(ft_path, "wb") as f:
                    f.write(img_bytes)
            except Exception:
                pass

            number = ocr_tile(img_bytes)
            mark   = "← CLICK" if number == target else ""
            log_info(f"  Tile[{i}] {pos}: '{number}' {mark}")

            if number == target:
                cx = box["x"] + box["width"]  / 2
                cy = box["y"] + box["height"] / 2
                page.mouse.click(cx, cy)
                time.sleep(0.3)
                clicked += 1
        except Exception as e:
            log_err(f"  Tile[{i}] error: {e}")

    log_ok(f"Clicked {clicked} tiles matching '{target}'")
    return clicked > 0, clicked



# ─── Is Blocked ───────────────────────────────────────────────────────────────
def is_blocked(page):
    try:
        txt = page.content()
        if "Too Many Requests" in txt or "excessive requests" in txt.lower():
            return "rate_limited"
        if any(k in txt for k in ["Request blocked", "CloudFront", "Error 403",
                                   "403 ERROR", "Access Denied"]):
            return "blocked"
        title = page.title()
        if "403" in title: return "blocked"
    except Exception:
        pass
    return False

# ─── Login ────────────────────────────────────────────────────────────────────
def wait_visible_inputs(page, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        inputs  = page.locator("input").element_handles()
        visible = [i for i in inputs if i.is_visible()]
        if visible: return visible
        time.sleep(1.5)
    return []

def login(page):
    log_info("Loading login page...")
    try:
        page.goto(f"{BASE_URL}/account/login", wait_until="domcontentloaded", timeout=60000)
    except Exception as e:
        log_err(f"Login page failed: {e}"); return False

    if is_blocked(page):
        log_err("403 on login page"); return False

    # Step 1: Email
    log_info("Waiting for email input...")
    visible = wait_visible_inputs(page, timeout=60)
    if not visible:
        log_err("Email input never appeared"); return False

    visible[0].fill(EMAIL)
    log_ok(f"Email filled: {EMAIL}")

    # Save diagnostic screenshot of login page to understand its structure
    try:
        page.screenshot(path="/tmp/bls_login_prefill.png")
    except Exception:
        pass

    # Click Verify button — try multiple selectors
    log_info("Looking for Verify button...")
    verify_selectors = [
        "#btnVerify",
        "button:has-text('Verify')",
        "button:has-text('VERIFY')",
        "input[value='Verify']",
        "button:has-text('Next')",
        "button:has-text('Continue')",
        "a:has-text('Verify')",
    ]
    verify_clicked = False
    for sel in verify_selectors:
        try:
            el = page.locator(sel).first
            el.wait_for(state="visible", timeout=4000)
            el.click()
            log_info(f"Clicked Verify via: {sel}")
            verify_clicked = True
            break
        except Exception:
            continue

    if not verify_clicked:
        # Log all visible buttons for diagnostics, then click the first non-Submit one
        try:
            btns = page.locator("button, input[type='submit']").all()
            btn_info = []
            for b in btns:
                try:
                    if b.is_visible():
                        btn_info.append((b.inner_text().strip(), b.get_attribute("id")))
                except Exception:
                    pass
            log_err(f"Verify button not found. Visible buttons: {btn_info}")
            # Click the first one that's not a plain Submit
            for b in btns:
                try:
                    if b.is_visible():
                        txt = b.inner_text().strip().lower()
                        if "submit" not in txt and "password" not in txt:
                            b.click()
                            log_info(f"Clicked first non-submit button: '{txt}'")
                            verify_clicked = True
                            break
                except Exception:
                    pass
        except Exception as e:
            log_err(f"Button diagnostic failed: {e}")

    # Step 2: Wait for captcha (URL change OR grid images appearing at same URL)
    log_info("Waiting for captcha...")
    deadline = time.time() + 90
    captcha_found = False
    while time.time() < deadline:
        time.sleep(2)
        block = is_blocked(page)
        if block == "rate_limited":
            log_err("⚠ Rate limited — dumping page for debug...")
            try:
                page.screenshot(path="/tmp/bls_loginsubmit_debug.png")
                with open("/tmp/bls_ratelimit_page.html", "w") as f:
                    f.write(page.content())
                log_info(f"Page URL at block: {page.url}")
                log_info(f"Page title: {page.title()}")
            except Exception as ex:
                log_err(f"Debug dump failed: {ex}")
            rotate_proxy()
            return False

        if block:
            log_err("403 after Verify"); return False
        url = page.url
        if any(k in url.lower() for k in ["logincaptcha", "newcaptcha"]):
            log_ok(f"Captcha page (URL redirect): {url}")
            captcha_found = True
            break
        # Captcha may render in-place without URL change (e.g. at /LoginSubmit)
        try:
            imgs = page.locator("img").all()
            data_imgs = [i for i in imgs
                         if (i.get_attribute("src") or "").startswith("data:image")
                         and i.is_visible()]
            if len(data_imgs) >= 3:
                log_ok(f"Captcha grid found at: {url}")
                captcha_found = True
                break
        except Exception:
            pass
    if not captcha_found:
        try:
            page.screenshot(path="/tmp/bls_loginsubmit_debug.png")
        except Exception:
            pass
        log_err(f"No captcha found. URL: {page.url}")
        return False


    # Wait for grid to render (slow connection)
    log_info("Waiting for captcha grid...")
    for _ in range(30):
        try:
            imgs = page.locator("img").all()
            data_imgs = [i for i in imgs
                         if (i.get_attribute("src") or "").startswith("data:image")
                         and i.is_visible()]
            if len(data_imgs) >= 3: break
        except Exception:
            pass
        time.sleep(1.5)
    time.sleep(2)

    try:
        page.screenshot(path="/tmp/bls_captcha_debug.png")
        log_info("Captcha screenshot saved → /tmp/bls_captcha_debug.png")
    except Exception:
        pass

    # Solve captcha
    ok, clicked = solve_captcha(page)
    if not ok:
        log_err("Captcha solve failed"); return False

    # Fill password
    log_info("Filling password...")
    try:
        pw_locs = page.locator("input[type='password']").all()
        pw = [i for i in pw_locs if i.is_visible()]
        if not pw:
            pw = [i for i in page.locator("input").all() if i.is_visible()]
    except Exception:
        pw = []
    if not pw:
        log_err("Password field not found!"); return False
    pw[0].fill(PASSWORD)
    log_ok("Password filled")
    time.sleep(0.5)

    # Submit
    log_info("Submitting...")
    try:
        submit = page.locator("button:has-text('Submit')").first
        submit.wait_for(state="visible", timeout=5000)
        submit.click()
        log_info("Clicked Submit")
    except Exception:
        try:
            btns = page.locator("button").all()
            for btn in btns:
                if btn.is_visible():
                    txt = btn.inner_text().strip().lower()
                    if "submit" in txt or "login" in txt or "sign" in txt:
                        btn.click()
                        break
        except Exception as e2:
            log_err(f"Submit fallback failed: {e2}")

    # Wait for dashboard
    log_info("Waiting for dashboard...")
    deadline = time.time() + 60
    while time.time() < deadline:
        time.sleep(2)
        if is_blocked(page): log_err("403 after submit"); return False
        url = page.url
        if not any(k in url.lower() for k in ["login", "captcha"]):
            log_ok(f"Logged in! → {url}"); return True
        try:
            err = page.locator(".alert-danger, .text-danger").first
            if err.is_visible():
                log_err(f"Login error: {err.inner_text()}"); return False
        except Exception:
            pass

    log_err("Login timeout"); return False

# ─── Appointment check ────────────────────────────────────────────────────────
def check_slots(page):
    try:
        page.goto(f"{BASE_URL}/appointment/newappointment",
                  wait_until="domcontentloaded", timeout=30000)
    except Exception as e:
        log_err(f"Appt page error: {e}"); return "error"

    if is_blocked(page): return "blocked"
    if any(k in page.url.lower() for k in ["login", "captcha"]):
        return "session_expired"

    # AJAX check from inside the browser (uses the live session cookies)
    try:
        result = page.evaluate("""async () => {
            try {
                const r = await fetch('/MAR/appointment/GetAppointment', {
                    headers: {'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json'}
                });
                const text = await r.text();
                return {status: r.status, body: text.substring(0, 400)};
            } catch(e) { return {status: 0, body: e.toString()}; }
        }""")
        status = result.get("status", 0)
        body   = result.get("body", "")
        log_info(f"GetAppointment HTTP {status} | {body[:150]}")
        if status == 200 and body not in ("null", "{}", "[]", "", "false"):
            try:
                data = json.loads(body)
                if data and data is not False and data != [] and data != {}:
                    return "available"
            except Exception:
                pass
    except Exception as e:
        log_err(f"AJAX check error: {e}")

    # Fallback: page text indicators
    try:
        text = page.locator("body").inner_text(timeout=5000).lower()
        if any(k in text for k in ["no appointment", "not available", "aucun"]):
            return "none"
        if any(k in text for k in ["available", "select date", "morning", "afternoon", "slot"]):
            return "available"
    except Exception:
        pass

    return "none"


def attempt_booking(page):
    log_alert("Attempting booking...")
    try:
        for label in ["Book", "Select", "Confirm", "Réserver", "Continue"]:
            btn = page.locator(f"button:has-text('{label}'), a:has-text('{label}')").first
            try:
                if btn.is_visible():
                    btn.click(); time.sleep(3)
                    log_ok(f"Clicked '{label}'"); return True
            except Exception:
                continue
        return False
    except Exception as e:
        log_err(f"Booking error: {e}"); return False

# ─── Main ─────────────────────────────────────────────────────────────────────
def main():
    from playwright.sync_api import sync_playwright

    start_time = time.time()
    stats = {"start_time": start_time, "polls": 0, "session_ok": False, "ip": "?"}

    print(f"\n{C.BOLD}{'═'*52}\n  BLS Appointment Monitor Bot\n"
          f"  {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n{'═'*52}{C.RESET}")
    logger.info("Bot started")

    try:
        import pytesseract
        pytesseract.image_to_string(__import__('PIL').Image.new('L',(10,10)))
        log_ok("pytesseract ready")
    except Exception as e:
        log_err(f"pytesseract not found: {e}\nInstall: brew install tesseract && pip3.11 install pytesseract")
        sys.exit(1)

    TelegramPoller(stats).start()

    slot_found = False
    poll_count = 0

    while not _stop_event.is_set():
        ip = get_external_ip()
        stats["ip"] = ip
        log_ok(f"Proxy port {current_port()} | IP: {ip}")

        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=HEADLESS,
                proxy=playwright_proxy(),
                args=["--disable-blink-features=AutomationControlled"],
            )
            ctx = browser.new_context(
                user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"),
                viewport={"width": 1280, "height": 800},
                locale="fr-MA",
            )
            page = ctx.new_page()

            # Login
            login_ok = False
            for attempt in range(LOGIN_ATTEMPTS):
                log_info(f"Login attempt {attempt+1}/{LOGIN_ATTEMPTS}...")
                if login(page):
                    login_ok = True; break
                if is_blocked(page):
                    log_err("Blocked during login — rotating proxy")
                    rotate_proxy(); break
                time.sleep(3)

            if not login_ok:
                browser.close()
                log_err("Login failed — retrying in 10s...")
                time.sleep(10); continue

            stats["session_ok"] = True
            send_telegram(
                f"🤖 <b>Monitoring started</b>\n"
                f"Proxy: <code>port {current_port()} | {ip}</code>\n"
                f"Polling every {POLL_INTERVAL}s"
            )

            print(f"\n{C.BOLD}{'─'*52}\n"
                  f"  Monitoring — every {POLL_INTERVAL}s | Ctrl+C to stop\n"
                  f"{'─'*52}{C.RESET}\n")

            session_broken = False
            while not _stop_event.is_set():
                poll_count += 1
                stats["polls"] = poll_count
                result = check_slots(page)

                if result == "blocked":
                    log_err(f"Poll #{poll_count} — 403! Rotating proxy...")
                    send_telegram(f"⚠️ <b>403 Block</b> at poll #{poll_count}\nRotating proxy...")
                    rotate_proxy(); session_broken = True; break

                elif result == "session_expired":
                    log_err(f"Poll #{poll_count} — Session expired")
                    send_telegram("🔄 Session expired — re-logging in...")
                    session_broken = True; break

                elif result == "available":
                    log_alert(f"Poll #{poll_count} — SLOT FOUND!")
                    try: page.screenshot(path="/tmp/bls_slot_found.png")
                    except Exception: pass
                    send_telegram(
                        f"🚨 <b>SLOT FOUND!</b>\n"
                        f"Poll #{poll_count} | {datetime.now().strftime('%H:%M:%S')}\n"
                        f"<b>Booking now...</b>"
                    )
                    if attempt_booking(page):
                        log_ok("BOOKED!")
                        send_telegram("✅ <b>BOOKED!</b> 🎉")
                        slot_found = True; _stop_event.set()
                    else:
                        send_telegram("❌ Booking failed — still monitoring...")
                else:
                    log_wait(f"Poll #{poll_count:<6} — No slots | {datetime.now().strftime('%H:%M:%S')}")

                if not _stop_event.is_set():
                    time.sleep(POLL_INTERVAL)

            browser.close()
            if not session_broken: break

    rt  = int(time.time() - start_time)
    rts = f"{rt//60}m {rt%60}s"
    print(f"\n{C.BOLD}{'─'*52}\n  Polls:   {poll_count}\n"
          f"  Runtime: {rts}\n  Booked:  {'YES ✅' if slot_found else 'NO'}\n{'═'*52}{C.RESET}")
    logger.info("Stopped — polls=%d runtime=%s booked=%s", poll_count, rts, slot_found)
    if not slot_found:
        send_telegram(f"⛔ <b>Bot stopped</b>\nPolls: {poll_count} | Runtime: {rts}")

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print(f"\n{C.YELLOW}Ctrl+C{C.RESET}")
        _stop_event.set()
