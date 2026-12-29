#!/usr/bin/env python3
"""
Order Status Fetch Utility
Fetches order history using single_order_history API
Uses the EXACT same OAuth login process as Dev_ScalpingBOT_FINAL20_SOUVIK_APPEND_28_TANU_V22.py
"""

import os
import sys
import yaml
import json
import time
import hashlib
import urllib.parse
import requests
import pyotp
from pprint import pprint
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# Import NorenApi - same as main bot
try:
    from NorenRestApiOAuth.NorenApi import NorenApi
except ImportError:
    from NorenRestApiPy.NorenApi import NorenApi

def login_to_shoonya():
    """
    Login to Shoonya using OAuth flow - EXACT COPY from main bot
    """
    
    # Read credentials
    cred_path = "cred.yml"
    if not os.path.exists(cred_path):
        print(f"❌ ERROR: {cred_path} not found")
        return None
    
    with open(cred_path, "r", encoding="utf-8") as f:
        config = yaml.safe_load(f) or {}
    
    creds = config.get("shoonya", {})
    
    uid         = str(creds.get("UID", "")).strip()
    password    = str(creds.get("password", "")).strip()
    totp_secret = str(creds.get("totp_secret", "")).strip()
    client_id   = str(creds.get("client_id", "")).strip()
    secret_code = str(creds.get("Secret_Code", "")).strip()
    host        = str(creds.get("host", "https://api.shoonya.com/NorenWClientAPI/")).strip()
    ws_url      = str(creds.get("websocket_url", "wss://api.shoonya.com/NorenWSAPI/")).strip()
    imei        = str(creds.get("imei", "abc1234")).strip()
    
    for k, v in {"UID": uid, "password": password, "totp_secret": totp_secret,
                 "client_id": client_id, "Secret_Code": secret_code}.items():
        if not v:
            print(f"❌ ERROR: Missing cred.yml field: {k}")
            return None
    
    print(f"👤 Logging in as: {uid}")
    print(f"🔑 OAuth client: {client_id}")
    print(f"🌐 Host: {host}")
    print(f"🔌 WebSocket: {ws_url}")
    
    # Selenium setup for OAuth
    chromium_bin = next(
        (p for p in ["/usr/bin/chromium-browser", "/usr/bin/chromium", "/snap/bin/chromium"]
         if os.path.exists(p)), None
    )
    if not chromium_bin:
        print("❌ ERROR: Chromium not found")
        return None
    
    chromedriver_bin = next(
        (p for p in ["/usr/bin/chromedriver", "/usr/local/bin/chromedriver"]
         if os.path.exists(p)), None
    )
    if not chromedriver_bin:
        print("❌ ERROR: chromedriver not found")
        return None
    
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1366,900")
    opts.add_argument("--disable-extensions")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_argument("--ignore-certificate-errors")
    opts.set_capability("goog:loggingPrefs", {"performance": "ALL"})
    opts.binary_location = chromium_bin
    
    def extract_code(url):
        try:
            return urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("code", [None])[0]
        except Exception:
            return None
    
    def scan_network(drv):
        try:
            for entry in drv.get_log("performance"):
                try:
                    msg = json.loads(entry["message"])["message"]
                    if msg.get("method") == "Network.requestWillBeSent":
                        u = msg.get("params", {}).get("request", {}).get("url", "")
                        if "code=" in u:
                            code = extract_code(u)
                            if code:
                                return code
                except Exception:
                    continue
        except Exception:
            pass
        return None
    
    driver = None
    auth_code = None
    
    try:
        driver = webdriver.Chrome(service=Service(chromedriver_bin), options=opts)
        driver.execute_cdp_cmd(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"}
        )
        
        login_url = (
            "https://trade.shoonya.com/OAuthlogin/investor-entry-level/login"
            f"?api_key={urllib.parse.quote(client_id)}&route_to={urllib.parse.quote(uid)}"
        )
        print(f"🌐 Loading login URL...")
        driver.get(login_url)
        
        wait = WebDriverWait(driver, 30)
        wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[type='password']")))
        time.sleep(1)
        
        visible = [
            e for e in driver.find_elements(
                By.CSS_SELECTOR,
                "input:not([type='hidden']):not([type='checkbox']):not([type='radio'])"
            ) if e.is_displayed()
        ]
        
        if len(visible) < 3:
            print(f"❌ ERROR: Expected 3 inputs, found {len(visible)}")
            return None
        
        visible[0].clear(); visible[0].send_keys(uid)
        visible[1].clear(); visible[1].send_keys(password)
        current_totp = pyotp.TOTP(totp_secret).now()
        visible[2].clear()
        visible[2].send_keys(current_totp)
        
        print(f"🔑 TOTP: {current_totp}")
        
        btn = wait.until(EC.element_to_be_clickable((By.XPATH, "//button[normalize-space()='LOGIN']")))
        driver.execute_script("arguments[0].click();", btn)
        print("✅ Login submitted")
        
        deadline = time.time() + 90
        while time.time() < deadline:
            auth_code = extract_code(driver.current_url) or scan_network(driver)
            if auth_code:
                print(f"✅ OAuth code captured: {auth_code[:8]}...")
                break
            try:
                ab = driver.find_element(
                    By.XPATH,
                    "//button[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'authorize')]"
                )
                if ab.is_displayed() and ab.is_enabled():
                    driver.execute_script("arguments[0].click();", ab)
                    time.sleep(2)
                    continue
            except Exception:
                pass
            time.sleep(1)
        
        if not auth_code:
            print(f"❌ ERROR: OAuth code not found. Final URL: {driver.current_url}")
            return None
    
    finally:
        if driver:
            driver.quit()
    
    # Generate access token
    checksum = hashlib.sha256(f"{client_id}{secret_code}{auth_code}".encode()).hexdigest()
    raw_body = f"jData={json.dumps({'code': auth_code, 'checksum': checksum}, separators=(',', ':'))}"
    gen_url  = "https://trade.shoonya.com/NorenWClientAPI/GenAcsTok"
    print(f"🔄 Calling GenAcsTok...")
    
    tok_resp = requests.post(
        gen_url,
        data=raw_body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=20
    )
    
    if not tok_resp.text.strip() or tok_resp.text.strip().startswith("<"):
        print(f"❌ ERROR: GenAcsTok bad response: {tok_resp.text[:200]}")
        return None
    
    token_data = tok_resp.json()
    
    if token_data.get("stat") != "Ok":
        print(f"❌ ERROR: GenAcsTok failed: {token_data.get('emsg', 'Unknown')}")
        return None
    
    access_token = (
        token_data.get("access_token") or
        token_data.get("accesstoken")
    )
    ws_session_token = (
        token_data.get("usertoken") or
        token_data.get("susertoken") or
        token_data.get("sUserToken") or
        token_data.get("sessionToken")
    )
    account_id = token_data.get("actid") or uid
    
    if not access_token:
        print(f"❌ ERROR: No access_token in GenAcsTok")
        return None
    
    if not ws_session_token:
        print(f"❌ ERROR: No susertoken in GenAcsTok")
        return None
    
    print(f"✅ REST token prefix: {str(access_token)[:30]}")
    print(f"✅ WS token prefix: {str(ws_session_token)[:30]}")
    
    # Initialize NorenApi with host and websocket - CRITICAL!
    api = NorenApi(host=host, websocket=ws_url)
    
    # Set all credentials - same as main bot
    for k, v in {
        "userid": uid, "accountid": account_id, "susertoken": ws_session_token,
        "uid": uid, "actid": account_id, "jKey": ws_session_token,
        "wsurl": ws_url, "websocket": ws_url,
        "_NorenApi__username": uid, "_NorenApi__userid": uid,
        "_NorenApi__accountid": account_id, "_NorenApi__susertoken": ws_session_token,
        "_NorenApi__password": password, "_NorenApi__imei": imei,
        "_NorenApi__websocket": ws_url, "_NorenApi__host": host,
        "_NorenApi__jKey": ws_session_token, "_NorenApi__uid": uid,
        "_NorenApi__actid": account_id,
    }.items():
        try:
            setattr(api, k, v)
        except Exception:
            pass
    
    # Inject OAuth header
    try:
        if hasattr(api, "injectOAuthHeader"):
            api.injectOAuthHeader(access_token, uid, account_id)
            print("✅ OAuth header injected")
    except Exception as exc:
        print(f"⚠️ injectOAuthHeader failed: {exc}")
    
    # Set credentials
    try:
        if hasattr(api, "setcredentials"):
            api.setcredentials(ws_session_token, uid, account_id)
            print("✅ Credentials set via setcredentials()")
        elif hasattr(api, "set_credentials"):
            api.set_credentials(ws_session_token, uid, account_id)
        elif hasattr(api, "setCredentials"):
            api.setCredentials(ws_session_token, uid, account_id)
        elif hasattr(api, "setSession"):
            api.setSession(userid=uid, password=password, usertoken=ws_session_token)
    except Exception as exc:
        print(f"⚠️ Credential setup warning: {exc}")
    
    print("✅ Login successful!")
    return api

def get_order_history(api, order_number):
    """Fetch and display order history for given order number"""
    print("\n" + "=" * 70)
    print(f"📋 FETCHING ORDER HISTORY FOR: {order_number}")
    print("=" * 70)
    
    try:
        history = api.single_order_history(orderno=order_number)
        
        if not history:
            print("❌ No history returned for this order number")
            return
        
        # Check if it's a list or single record
        if isinstance(history, list):
            print(f"\n✅ Received {len(history)} record(s)")
            print("\n" + "=" * 70)
            print("📊 ORDER HISTORY RECORDS (Newest to Oldest)")
            print("=" * 70)
            
            for idx, record in enumerate(history):
                print(f"\n{'─' * 70}")
                print(f"RECORD #{idx + 1} (Index {idx})")
                print(f"{'─' * 70}")
                
                if isinstance(record, dict):
                    # Display key fields
                    print(f"  Status      : {record.get('status', 'N/A')}")
                    print(f"  Report Type : {record.get('rpt', 'N/A')}")
                    print(f"  Fill Shares : {record.get('fillshares', 'N/A')}")
                    print(f"  Quantity    : {record.get('qty', 'N/A')}")
                    print(f"  Avg Price   : {record.get('avgprc', 'N/A')}")
                    print(f"  Order Time  : {record.get('norentm', 'N/A')}")
                    print(f"  Exchange    : {record.get('exch', 'N/A')}")
                    print(f"  Symbol      : {record.get('tsym', 'N/A')}")
                    print(f"  Order No    : {record.get('norenordno', 'N/A')}")
                    print(f"  Exch Ord ID : {record.get('exchordid', 'N/A')}")
                    
                    # Show rejection reason if any
                    if record.get('rejreason'):
                        print(f"  ⚠️ Reject   : {record.get('rejreason')}")
                    
                    print(f"\n  📄 Full Record:")
                    pprint(record, indent=4, width=100)
                else:
                    print(f"  ⚠️ Record is not a dictionary: {type(record)}")
                    print(f"  {record}")
        else:
            print("\n✅ Received single record")
            print("\n" + "=" * 70)
            print("📊 ORDER HISTORY RECORD")
            print("=" * 70)
            
            if isinstance(history, dict):
                print(f"  Status      : {history.get('status', 'N/A')}")
                print(f"  Report Type : {history.get('rpt', 'N/A')}")
                print(f"  Fill Shares : {history.get('fillshares', 'N/A')}")
                print(f"  Quantity    : {history.get('qty', 'N/A')}")
                print(f"  Avg Price   : {history.get('avgprc', 'N/A')}")
                
                print(f"\n  📄 Full Record:")
                pprint(history, indent=4, width=100)
            else:
                print(f"  ⚠️ History is not a dictionary: {type(history)}")
                print(f"  {history}")
        
        # Save to JSON file for reference
        filename = f"order_history_{order_number}.json"
        with open(filename, 'w') as f:
            json.dump(history, f, indent=2)
        print(f"\n💾 Full response saved to: {filename}")
        
    except Exception as e:
        print(f"❌ Error fetching order history: {e}")
        import traceback
        traceback.print_exc()

def main():
    """Main function"""
    print("\n" + "=" * 70)
    print("🔍 SHOONYA ORDER HISTORY TESTER")
    print("=" * 70)
    
    # Login
    api = login_to_shoonya()
    
    if not api:
        print("❌ Login failed!")
        exit(1)
    
    # Get order number from user
    print("\n" + "=" * 70)
    order_number = input("📝 Enter Order Number: ").strip()
    
    if not order_number:
        print("❌ No order number provided!")
        exit(1)
    
    # Fetch and display order history
    get_order_history(api, order_number)
    
    # Ask if user wants to check another order
    while True:
        print("\n" + "=" * 70)
        choice = input("🔄 Check another order? (y/n): ").strip().lower()
        
        if choice == 'y':
            order_number = input("📝 Enter Order Number: ").strip()
            if order_number:
                get_order_history(api, order_number)
            else:
                print("❌ No order number provided!")
        else:
            break
    
    print("\n" + "=" * 70)
    print("✅ DONE!")
    print("=" * 70)

if __name__ == "__main__":
    main()

