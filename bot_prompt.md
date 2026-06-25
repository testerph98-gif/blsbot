# BLS Appointment Scraping Bot - Implementation Prompt

## Objective
Create an automated bot to continuously scrape the BLS appointment website, detecting when new appointments drop down to the second. The bot needs to run reliably from a single account to monitor availability patterns and alert the user immediately.

## Tech Stack & Tools
- **Language**: Python 3.x
- **Browser Automation**: Playwright or Selenium (Playwright preferred for anti-bot evasion and headless speed).
- **HTTP Requests**: `requests` or `httpx` (for lightweight API calls when possible).
- **Anti-Bot Bypass**: Use stealth extensions (e.g., `playwright-stealth` or `undetected-chromedriver`).
- **Proxies**: Integration with residential/mobile proxies that rotate on block.
- **Captcha Solving**: Use an API service (like 2Captcha, AntiCaptcha, or CapSolver) for bypassing any visual or reCAPTCHA challenges dynamically.

## Core Features & Logic
1. **Login Module**:
   - Navigate to the BLS login page.
   - Inject credentials securely via environment variables or a `.env` file.
   - Handle any login captchas by routing them to the solver API.
   - Maintain the session state (cookies/tokens) to avoid repeated logins. 

2. **Scraping & Monitoring Loop**:
   - Once logged in, navigate to the appointment booking page.
   - Extract the available dates and times from the DOM or hidden API responses (Network tab analysis).
   - Implement a fast polling mechanism (e.g., every 5-15 seconds) using randomized delays to mimic human behavior.
   - Compare the current state of available slots against the previous state.

3. **Proxy Management & Rotation**:
   - Configure the bot to route all traffic through a proxy.
   - Implement error handling for HTTP 403 (Forbidden), 429 (Too Many Requests), or timeouts.
   - Upon block detection, automatically fetch a new proxy IP (e.g., via the Proxy-Cheap API or by rotating the proxy session string) and restart the session seamlessly.

4. **Alerting System**:
   - When a new appointment is detected, trigger an immediate alert.
   - Support Discord Webhooks or Telegram Bot API for push notifications directly to a mobile device.

## Operational Constraints
- **Single Account Rule**: Do not attempt to register or manage multiple accounts. Run this purely as a 1-account observer.
- **Headless Mode**: Ensure the bot can run headlessly on a remote server/VPS for 24/7 uptime.
- **Robustness**: Implement extensive `try/except` blocks around network calls and element selectors to handle page timeouts and sudden DOM changes without crashing the script.

## Example File Structure
```
bls_monitor/
├── .env                  # Credentials and API keys
├── main.py               # Entry point and monitoring loop
├── login.py              # Authentication handler
├── proxy_manager.py      # Proxy rotation and validation logic
├── captcha_solver.py     # Integration with 2Captcha/CapSolver
└── notifier.py           # Discord/Telegram alert methods
```
