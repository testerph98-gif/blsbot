# BLS Client Analysis

## Overview
`bls_client.py` is an automation script and HTTP client designed to interact with the BLS Portugal Morocco visa appointment system (`https://morocco.blsportugal.com/MAR`). It facilitates account creation, captcha solving, API exploration, and appointment slot monitoring.

## Key Components

### 1. `BLSClient` Class
A robust session manager built on top of `requests.Session`.
- **Session Management**: Automatically handles cookies, standard browser headers, and CSRF token extraction (`__RequestVerificationToken`).
- **Rate Limit Handling**: Detects HTTP 429 and 430 status codes and implements automated sleep/retry logic to bypass temporary blocks.
- **Proxy Support**: Can be instantiated with an HTTP/HTTPS proxy to avoid IP bans.
- **Endpoints Implemented**:
  - **Account**: `/account/RegisterUser`, `/account/Login`, `/account/GetCaptcha`
  - **Appointment**: `/appointment/GetCaptcha`, `/appointment/GetCenter`, `/appointment/GetServices`, `/appointment/GetMissions`, `/appointment/SaveNewAppointment`, `/appointment/GetAppointment`

### 2. Captcha Solving System (`CaptchaSolver` Class)
The BLS system uses a numeric grid captcha where users must select tiles matching a specific target number (e.g., "Select boxes showing: 213").
- **Target Extraction**: Uses regular expressions to parse the target number from the HTML page or JSON data.
- **OCR Integration**: 
  - Supports **EasyOCR** for high accuracy numeric reading.
  - Falls back to **Tesseract OCR** (`pytesseract` / `Pillow`) if EasyOCR is unavailable.
- **Logic**: Reads the grid image, identifies numbers in each tile, and returns the indices of the tiles that match the extracted target number.

### 3. Workflows
- **Account Generation (`create_account_flow`)**: Generates realistic dummy Moroccan identities (name, email, phone) and automates the registration pipeline: loading the page, extracting CSRF, fetching the captcha, solving the captcha, and submitting the registration payload.
- **Slot Monitoring (`monitor_slots`)**: An infinite loop that polls `/appointment/GetAppointment` at defined intervals (e.g., 60 seconds) to check for available visa slots, notifying the user when slots are found.
- **API Exploration (`explore_api`)**: A diagnostic function to test connectivity and print available centers, services, and missions.

## Dependencies
- `requests` for HTTP interactions
- `easyocr` (Optional, Recommended for Captcha)
- `pytesseract` and `Pillow` (Optional, fallback for Captcha)
- Built-in libraries: `re`, `json`, `time`, `random`, `string`, `io`

## Security & Anti-Bot Measures Discovered
The script successfully identifies and bypasses several of BLS's protections:
- **Rate Limiting**: Defeated via `_wait_if_rate_limited()`.
- **CSRF Tokens**: Defeated via regex parsing of hidden form fields in `get_registration_page()`.
- **Image Captchas**: Defeated via OCR image processing.
- **Browser Fingerprinting**: Mitigated by mimicking a modern Chrome browser `User-Agent` and `Sec-CH-UA` headers.
