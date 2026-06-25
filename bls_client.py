#!/opt/homebrew/bin/python3.11
"""
BLS Portugal Morocco - Automation Client
=========================================
Target: https://morocco.blsportugal.com

Discovered endpoints:
  GET  /MAR/appointment/GetCaptcha          → UUID captcha token
  GET  /MAR/appointment/GetCaptchaCode      → Captcha image (rate-limited)
  POST /MAR/appointment/VerifyCaptcha       → Verify captcha answer
  GET  /MAR/appointment/GetCenter           → Appointment centers
  GET  /MAR/appointment/GetServices         → Visa services
  GET  /MAR/appointment/GetMissions         → Missions/embassies
  POST /MAR/appointment/SaveNewAppointment  → Book appointment
  GET  /MAR/appointment/GetAppointment      → Get appointment details
  GET  /MAR/account/GetCaptcha              → Captcha for registration
  POST /MAR/account/RegisterUser            → Create account
  POST /MAR/account/Login                   → Login
"""

import requests
import time
import re
import json
import random
import string
from io import BytesIO
from typing import Optional

# Try OCR imports (optional)
try:
    from PIL import Image
    import pytesseract
    OCR_AVAILABLE = True
except ImportError:
    OCR_AVAILABLE = False
    print("[!] pytesseract/Pillow not installed. OCR captcha solving unavailable.")
    print("    Install: pip install pytesseract pillow")

# Try EasyOCR (better accuracy)
try:
    import easyocr
    EASYOCR_AVAILABLE = True
except ImportError:
    EASYOCR_AVAILABLE = False


# ─── Constants ─────────────────────────────────────────────────────────────────

BASE_URL  = "https://morocco.blsportugal.com/MAR"
SITE_ROOT = "https://morocco.blsportugal.com"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "fr-MA,fr;q=0.9,en-US;q=0.8,en;q=0.7",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Sec-CH-UA": '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"',
    "Sec-CH-UA-Mobile": "?0",
    "Sec-CH-UA-Platform": '"Windows"',
}


# ─── BLS Client ───────────────────────────────────────────────────────────────

class BLSClient:
    """
    BLS Portugal Morocco HTTP client with session management.
    Handles rate-limiting, cookies, and CSRF tokens automatically.
    """

    def __init__(self, proxy: Optional[str] = None, debug: bool = False):
        self.session = requests.Session()
        self.session.headers.update(HEADERS)
        self.debug = debug
        self._csrf_token: Optional[str] = None
        
        if proxy:
            self.session.proxies = {"http": proxy, "https": proxy}
            print(f"[*] Using proxy: {proxy}")

    def _get(self, path: str, **kwargs) -> requests.Response:
        url = f"{BASE_URL}/{path.lstrip('/')}"
        if self.debug:
            print(f"[→] GET {url}")
        r = self.session.get(url, timeout=30, **kwargs)
        if self.debug:
            print(f"[←] HTTP {r.status_code} ({len(r.content)} bytes)")
        return r

    def _post(self, path: str, **kwargs) -> requests.Response:
        url = f"{BASE_URL}/{path.lstrip('/')}"
        if self.debug:
            print(f"[→] POST {url}")
        r = self.session.post(url, timeout=45, **kwargs)
        if self.debug:
            print(f"[←] HTTP {r.status_code} ({len(r.content)} bytes)")
        return r

    def _wait_if_rate_limited(self, r: requests.Response, retry_wait: int = 30) -> bool:
        """Returns True if rate limited and we should retry."""
        if r.status_code in (429, 430):
            print(f"[!] Rate limited (HTTP {r.status_code}). Waiting {retry_wait}s...")
            time.sleep(retry_wait)
            return True
        return False

    # ── Captcha ────────────────────────────────────────────────────────────────

    def get_captcha(self, for_account: bool = False) -> str:
        """
        Get a new captcha session UUID.
        Args:
            for_account: If True, uses /account/GetCaptcha (for registration)
                        If False, uses /appointment/GetCaptcha (for booking)
        Returns:
            UUID string, e.g. "f5089c5f-0f0e-460e-b56f-46f6e751767c"
        """
        controller = "account" if for_account else "appointment"
        for attempt in range(3):
            r = self._get(f"{controller}/GetCaptcha", headers={
                "Accept": "text/plain, */*",
                "Referer": f"{BASE_URL}/{controller}/RegisterUser" if for_account else f"{BASE_URL}/appointment/newappointment",
            })
            if not self._wait_if_rate_limited(r):
                captcha_id = r.text.strip().strip('"')
                print(f"[✓] Captcha ID: {captcha_id}")
                return captcha_id
        raise Exception("Failed to get captcha after 3 attempts")

    def get_captcha_image(self, captcha_id: str) -> Optional[bytes]:
        """
        Fetch the captcha image bytes.
        Returns None if not accessible (rate-limited or different endpoint).
        """
        # Try different endpoint patterns
        endpoints = [
            f"appointment/GetCaptchaCode?id={captcha_id}",
            f"appointment/CaptchaImage?id={captcha_id}",
            f"appointment/GetImage?captchaId={captcha_id}",
            f"appointment/GetCaptchaCode/{captcha_id}",
        ]
        for endpoint in endpoints:
            r = self._get(endpoint, headers={"Accept": "image/*"})
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"):
                print(f"[✓] Got captcha image from: {endpoint}")
                return r.content
        print("[!] Could not fetch captcha image automatically")
        return None

    def verify_captcha(self, captcha_id: str, captcha_value: str) -> bool:
        """Submit captcha answer. Returns True if correct."""
        r = self._post(
            "appointment/VerifyCaptcha",
            json={"captchaId": captcha_id, "captchaValue": str(captcha_value)},
            headers={
                "Content-Type": "application/json",
                "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json",
            }
        )
        try:
            result = r.json()
            print(f"[{'✓' if result else '✗'}] Captcha {'correct' if result else 'wrong'}")
            return bool(result)
        except Exception:
            return False

    # ── Authentication ─────────────────────────────────────────────────────────

    def get_registration_page(self) -> Optional[str]:
        """
        Load the registration page and extract CSRF anti-forgery token.
        Returns the CSRF token or None.
        """
        r = self._get("account/RegisterUser", headers={
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
        })
        
        if r.status_code != 200:
            print(f"[!] Registration page returned HTTP {r.status_code}")
            return None

        # Extract CSRF token (ASP.NET MVC anti-forgery)
        patterns = [
            r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"',
            r'__RequestVerificationToken.*?value="([^"]+)"',
            r'<input.*?__RequestVerificationToken.*?value="([^"]+)"',
        ]
        for pattern in patterns:
            m = re.search(pattern, r.text, re.IGNORECASE | re.DOTALL)
            if m:
                token = m.group(1)
                self._csrf_token = token
                print(f"[✓] CSRF Token extracted: {token[:30]}...")
                return token

        # Also extract form fields for debugging
        inputs = re.findall(r'<input[^>]+>', r.text, re.IGNORECASE)
        if inputs:
            print("[*] Form inputs found:")
            for inp in inputs:
                print(f"    {inp}")
        
        print("[!] CSRF token not found")
        return None

    def register_user(
        self,
        first_name: str,
        last_name: str,
        email: str,
        password: str,
        phone: str,
        captcha_id: str,
        captcha_value: str,
        csrf_token: Optional[str] = None,
    ) -> dict:
        """
        Register a new user account.
        Returns dict with 'success' bool and 'response' text.
        """
        token = csrf_token or self._csrf_token or ""
        
        payload = {
            "FirstName": first_name,
            "LastName": last_name,
            "Email": email,
            "ConfirmEmail": email,
            "Password": password,
            "ConfirmPassword": password,
            "PhoneNumber": phone,
            "CaptchaId": captcha_id,
            "CaptchaValue": str(captcha_value),
            "__RequestVerificationToken": token,
        }
        
        r = self._post(
            "account/RegisterUser",
            data=payload,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "text/html,application/xhtml+xml,*/*",
                "Referer": f"{BASE_URL}/account/RegisterUser",
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Site": "same-origin",
            },
            allow_redirects=True,
        )
        
        success = r.status_code in (200, 302) and "error" not in r.url.lower()
        print(f"[{'✓' if success else '✗'}] Registration: HTTP {r.status_code}, URL: {r.url}")
        return {"success": success, "status_code": r.status_code, "url": r.url, "response": r.text[:500]}

    def login(self, email: str, password: str) -> bool:
        """
        Login to an existing account.

        The site uses an obfuscated form with:
        - Randomised field names per page load (honeypots)
        - A JS function (OnSubmitVerify) that packs all field values into
          a ResponseData JSON string before submission
        - A hidden Id + Data blob to map which field is real (server-side)
        - The real form action is /account/LoginSubmit, not /account/Login

        Strategy: extract the field names from the OnSubmitVerify JS, put
        email in the first and password in the second slot (the server
        uses the Data blob to find the real values), then POST to LoginSubmit.
        """
        import html as _html

        # ── Step 1: Load login page ──────────────────────────────────────
        r = self._get("account/login", headers={
            "Accept": "text/html,application/xhtml+xml,*/*",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
        })

        # ── Step 2: Extract CSRF token ───────────────────────────────────
        token_match = re.search(
            r'<input[^>]+name="__RequestVerificationToken"[^>]+value="([^"]+)"',
            r.text, re.IGNORECASE
        )
        if not token_match:
            token_match = re.search(
                r'<input[^>]+value="([^"]+)"[^>]+name="__RequestVerificationToken"',
                r.text, re.IGNORECASE
            )
        token = token_match.group(1) if token_match else ""

        # ── Step 3: Extract hidden Id and Data fields ────────────────────
        id_match   = re.search(r'<input[^>]+name="Id"[^>]+value="([^"]+)"', r.text)
        data_match = re.search(r'<input[^>]+name="Data"[^>]+value="([^"]+)"', r.text)
        id_val   = id_match.group(1)   if id_match   else ""
        data_val = _html.unescape(data_match.group(1)) if data_match else ""

        # ── Step 4: Extract obfuscated field names from JS ───────────────
        # The page JS defines: var submittedData = { fieldName: $("#fieldName").val(), ... }
        # We collect all those randomised names in order.
        submit_fn = re.search(r'function OnSubmitVerify\(\) \{(.*?)\}', r.text, re.DOTALL)
        field_names: list = []
        if submit_fn:
            field_names = re.findall(
                r'(\w+)\s*:\s*\$\("#\1"\)\.val\(\)', submit_fn.group(1)
            )

        # ── Step 5: Build ResponseData JSON ─────────────────────────────
        # Fill all honeypot fields with empty string; put email/password
        # into the first two slots — the server decrypts Data to find which
        # slot holds the real credentials.
        response_data: dict = {fn: "" for fn in field_names}
        if len(field_names) >= 2:
            response_data[field_names[0]] = email
            response_data[field_names[1]] = password
        elif len(field_names) == 1:
            response_data[field_names[0]] = email

        # ── Step 6: POST to LoginSubmit ──────────────────────────────────
        post_data = {
            "ResponseData": json.dumps(response_data, separators=(",", ":")),
            "Id":           id_val,
            "Data":         data_val,
            "ReturnUrl":    "",
            "__RequestVerificationToken": token,
        }
        r2 = self._post(
            "account/LoginSubmit",
            data=post_data,
            headers={
                "Content-Type":     "application/x-www-form-urlencoded",
                "Referer":          f"{BASE_URL}/account/login",
                "X-Requested-With": "XMLHttpRequest",
                "Accept":           "application/json, text/javascript, */*; q=0.01",
                "Origin":           "https://morocco.blsportugal.com",
            },
            allow_redirects=False,
        )

        # ── Step 7: Parse AJAX response ──────────────────────────────────
        # Success response: {"success": true, "IsVerified": true, ...}
        # Failure response: {"success": false, "error": "Invalid credentials"}
        try:
            j = r2.json()
            logged_in = bool(j.get("success"))
            if not logged_in:
                err = j.get("error", j.get("message", "unknown error"))
                print(f"[✗] Login failed: {err}")
            else:
                print(f"[✓] Login: success (userId={j.get('userId', '?')})")
            return logged_in
        except Exception:
            # Fallback: treat a redirect away from /login as success
            logged_in = r2.status_code in (200, 302) and "login" not in r2.headers.get("Location", "login")
            print(f"[{'✓' if logged_in else '✗'}] Login: HTTP {r2.status_code} (raw)")
            return logged_in

    # ── Appointment Data ───────────────────────────────────────────────────────

    def get_centers(self) -> list:
        """Get available appointment centers (Casablanca, Rabat, etc.)"""
        r = self._get("appointment/GetCenter", headers={
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
        })
        if r.status_code == 200:
            try:
                return r.json()
            except Exception:
                pass
        return []

    def get_services(self) -> list:
        """Get available visa services"""
        r = self._get("appointment/GetServices", headers={
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
        })
        if r.status_code == 200:
            try:
                return r.json()
            except Exception:
                pass
        return []

    def get_missions(self) -> list:
        """Get available embassy missions"""
        r = self._get("appointment/GetMissions", headers={
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
        })
        if r.status_code == 200:
            try:
                return r.json()
            except Exception:
                pass
        return []

    def get_appointment(self) -> dict:
        """Get user's current appointment (requires login)"""
        r = self._get("appointment/GetAppointment", headers={
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
        })
        if r.status_code == 200:
            try:
                return r.json()
            except Exception:
                return {"raw": r.text}
        return {"error": f"HTTP {r.status_code}"}

    def book_appointment(
        self,
        mission_id: str,
        service_id: str,
        appointment_date: str,
        time_slot: str,
        num_applicants: int,
        captcha_id: str,
        captcha_value: str,
    ) -> dict:
        """
        Book an appointment slot.
        
        Args:
            mission_id: Center/mission ID from GetMissions
            service_id: Visa service type from GetServices
            appointment_date: Date string "YYYY-MM-DD"
            time_slot: Time string "HH:MM"
            num_applicants: Number of visa applicants (1-5 typically)
            captcha_id: UUID from GetCaptcha
            captcha_value: Solved captcha answer
        """
        payload = {
            "MissionId": mission_id,
            "ServiceId": service_id,
            "AppointmentDate": appointment_date,
            "TimeSlot": time_slot,
            "NoOfApplicants": num_applicants,
            "CaptchaId": captcha_id,
            "CaptchaValue": str(captcha_value),
        }
        
        r = self._post(
            "appointment/SaveNewAppointment",
            json=payload,
            headers={
                "Content-Type": "application/json",
                "X-Requested-With": "XMLHttpRequest",
                "Accept": "application/json",
                "Referer": f"{BASE_URL}/appointment/newappointment",
            }
        )
        
        try:
            return r.json()
        except Exception:
            return {"error": f"HTTP {r.status_code}", "response": r.text[:200]}

    def monitor_slots(self, check_interval: int = 60, callback=None):
        """
        Continuously monitor for available appointment slots.
        
        Args:
            check_interval: Seconds between checks
            callback: Optional function to call when slots are found
        """
        print(f"[*] Starting slot monitor (checking every {check_interval}s)...")
        while True:
            try:
                data = self.get_appointment()
                if data and "error" not in data:
                    print(f"[🎯] SLOTS AVAILABLE! {json.dumps(data, indent=2)}")
                    if callback:
                        callback(data)
                    break
                else:
                    print(f"[*] No slots available ({time.strftime('%H:%M:%S')})")
            except KeyboardInterrupt:
                print("\n[*] Monitor stopped by user")
                break
            except Exception as e:
                print(f"[!] Error during check: {e}")
            
            time.sleep(check_interval)


# ─── Captcha Solver ───────────────────────────────────────────────────────────

class CaptchaSolver:
    """
    OCR-based solver for BLS numeric grid captcha.
    
    The captcha shows a grid of number tiles.
    User must identify all tiles matching a target number.
    Example: "Select all tiles showing: 213"
    """

    def __init__(self, use_easyocr: bool = False):
        self.use_easyocr = use_easyocr and EASYOCR_AVAILABLE
        if self.use_easyocr:
            print("[*] Initializing EasyOCR (may take a moment)...")
            self.reader = easyocr.Reader(['en'], gpu=False)

    def solve(self, image_bytes: bytes, target_number: int) -> list:
        """
        Solve the captcha.
        Returns list of cell indices matching target_number.
        """
        if self.use_easyocr:
            return self._solve_easyocr(image_bytes, target_number)
        elif OCR_AVAILABLE:
            return self._solve_tesseract(image_bytes, target_number)
        else:
            raise RuntimeError("No OCR engine available")

    def _solve_tesseract(self, image_bytes: bytes, target_number: int) -> list:
        """Use pytesseract for OCR."""
        img = Image.open(BytesIO(image_bytes))
        
        # Configure for digit recognition
        config = "--psm 6 --oem 3 -c tessedit_char_whitelist=0123456789"
        text = pytesseract.image_to_string(img, config=config)
        numbers = re.findall(r'\d+', text)
        
        print(f"[*] Tesseract OCR detected: {numbers}")
        matching = [i for i, n in enumerate(numbers) if int(n) == target_number]
        return matching

    def _solve_easyocr(self, image_bytes: bytes, target_number: int) -> list:
        """Use EasyOCR for better accuracy."""
        import numpy as np
        img = Image.open(BytesIO(image_bytes))
        img_array = np.array(img)
        
        results = self.reader.readtext(img_array, detail=0, allowlist='0123456789')
        print(f"[*] EasyOCR detected: {results}")
        matching = [i for i, n in enumerate(results) if n.strip() == str(target_number)]
        return matching

    @staticmethod
    def extract_target_from_html(html: str) -> Optional[int]:
        """
        Extract the target number from page HTML.
        Looks for patterns like "Select boxes showing: 213" or "Captcha: 213"
        """
        patterns = [
            r'(?:showing|select|captcha|number)[:\s]+(\d{3})',
            r'<span[^>]*captcha[^>]*>(\d+)</span>',
            r'captchaNumber["\']?\s*:\s*["\']?(\d+)',
            r'(?:target|question)["\']?\s*:\s*["\']?(\d+)',
        ]
        for pattern in patterns:
            m = re.search(pattern, html, re.IGNORECASE)
            if m:
                return int(m.group(1))
        return None


# ─── Dummy Data Generator ─────────────────────────────────────────────────────

def generate_dummy_user() -> dict:
    """Generate realistic dummy user data for testing."""
    moroccan_first_names = ["Mohammed", "Ahmed", "Youssef", "Omar", "Hassan", "Karim", "Amine", "Rachid"]
    moroccan_last_names = ["Alaoui", "Benali", "El Amrani", "Tazi", "Berrada", "Cherkaoui", "Fassi", "Idrissi"]
    
    first = random.choice(moroccan_first_names)
    last = random.choice(moroccan_last_names)
    rand_str = ''.join(random.choices(string.ascii_lowercase + string.digits, k=6))
    
    return {
        "firstName": first,
        "lastName": last,
        "email": f"{first.lower()}.{last.lower().replace(' ', '').replace('el', '').replace('al', '')}{rand_str}@gmail.com",
        "password": f"Test@2024!{rand_str.upper()}",
        "phone": f"+21260{random.randint(1000000, 9999999)}",
    }


# ─── Main Flow ────────────────────────────────────────────────────────────────

def create_account_flow(proxy: Optional[str] = None, manual_captcha: bool = False):
    """
    Full account creation flow with dummy data.
    
    Args:
        proxy: Optional HTTP proxy (e.g., "http://user:pass@host:port")
        manual_captcha: If True, prompts user to solve captcha manually
    """
    client = BLSClient(proxy=proxy, debug=True)
    solver = CaptchaSolver(use_easyocr=True)
    
    dummy = generate_dummy_user()
    print(f"\n[*] Creating account for: {dummy['firstName']} {dummy['lastName']}")
    print(f"[*] Email: {dummy['email']}")
    
    # Step 1: Load registration page & get CSRF token
    print("\n[1] Loading registration page...")
    csrf = client.get_registration_page()
    if not csrf:
        print("[!] Could not get CSRF token. The registration form may have changed.")
        print("[!] Open the page in browser DevTools to inspect the form manually.")
    
    # Step 2: Get captcha
    print("\n[2] Getting captcha...")
    time.sleep(2)  # Small delay to avoid rate limiting
    captcha_id = client.get_captcha(for_account=True)
    
    # Step 3: Solve captcha
    print("\n[3] Solving captcha...")
    if manual_captcha or not OCR_AVAILABLE:
        print(f"[*] Open: {BASE_URL}/account/GetCaptchaCode?id={captcha_id}")
        captcha_value = input("[?] Enter the captcha answer manually: ").strip()
    else:
        img_bytes = client.get_captcha_image(captcha_id)
        if img_bytes:
            # Extract target number from page HTML  
            r = client._get("account/RegisterUser")
            target = CaptchaSolver.extract_target_from_html(r.text) or 213
            print(f"[*] Target number: {target}")
            
            answer_cells = solver.solve(img_bytes, target)
            captcha_value = ",".join(map(str, answer_cells))
        else:
            print("[!] Captcha image not accessible. Using manual input.")
            captcha_value = input("[?] Enter captcha answer: ").strip()
    
    # Step 4: Verify captcha (optional test)
    print("\n[4] Verifying captcha...")
    is_correct = client.verify_captcha(captcha_id, captcha_value)
    if not is_correct:
        print("[!] Captcha incorrect. Try again.")
        return None
    
    # Step 5: Register
    print("\n[5] Submitting registration...")
    time.sleep(1)
    result = client.register_user(
        first_name=dummy["firstName"],
        last_name=dummy["lastName"],
        email=dummy["email"],
        password=dummy["password"],
        phone=dummy["phone"],
        captcha_id=captcha_id,
        captcha_value=captcha_value,
        csrf_token=csrf,
    )
    
    if result["success"]:
        print(f"\n[🎉] Account created successfully!")
        print(f"     Email: {dummy['email']}")
        print(f"     Password: {dummy['password']}")
        return dummy
    else:
        print(f"\n[✗] Registration failed: HTTP {result['status_code']}")
        print(f"    Response preview: {result['response'][:200]}")
        return None


def explore_api(proxy: Optional[str] = None):
    """Explore available API endpoints and print discovered data."""
    client = BLSClient(proxy=proxy, debug=True)
    
    print("\n=== BLS API Explorer ===\n")
    
    print("[1] Getting captcha...")
    cap_id = client.get_captcha()
    print(f"    Captcha ID: {cap_id}")
    
    time.sleep(2)
    
    print("\n[2] Getting centers...")
    centers = client.get_centers()
    print(f"    Centers: {json.dumps(centers, indent=2)}")
    
    time.sleep(2)
    
    print("\n[3] Getting services...")
    services = client.get_services()
    print(f"    Services: {json.dumps(services, indent=2)}")
    
    time.sleep(2)
    
    print("\n[4] Getting missions...")
    missions = client.get_missions()
    print(f"    Missions: {json.dumps(missions, indent=2)}")


if __name__ == "__main__":
    import sys
    
    mode = sys.argv[1] if len(sys.argv) > 1 else "explore"
    
    if mode == "register":
        # Create a test account
        # Usage: python bls_client.py register [proxy]
        proxy = sys.argv[2] if len(sys.argv) > 2 else None
        user = create_account_flow(proxy=proxy, manual_captcha=True)
        if user:
            print(f"\nAccount ready: {user['email']} / {user['password']}")
    
    elif mode == "explore":
        # Explore API endpoints
        # Usage: python bls_client.py explore [proxy]
        proxy = sys.argv[2] if len(sys.argv) > 2 else None
        explore_api(proxy=proxy)
    
    elif mode == "monitor":
        # Monitor for appointment slots (must be logged in)
        # Usage: python bls_client.py monitor <email> <password> [proxy]
        if len(sys.argv) < 4:
            print("Usage: python bls_client.py monitor <email> <password>")
            sys.exit(1)
        email, password = sys.argv[2], sys.argv[3]
        proxy = sys.argv[4] if len(sys.argv) > 4 else None
        
        client = BLSClient(proxy=proxy)
        if client.login(email, password):
            client.monitor_slots(check_interval=60)
        else:
            print("Login failed!")
    
    else:
        print("Usage: python bls_client.py [register|explore|monitor] [options]")
