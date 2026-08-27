import streamlit as st
import yfinance as yf
import pandas as pd
from kiteconnect import KiteConnect

st.set_page_config(page_title="Zerodha Swing Terminal", layout="wide")
st.title("🎯 Stage 2 / VCP Swing Screener (Zerodha Kite)")

# --- Sidebar: Zerodha Credentials ---
st.sidebar.header("🔑 Kite Connect Auth")
api_key = st.sidebar.text_input("API Key", type="password")
access_token = st.sidebar.text_input("Access Token", type="password")

kite = None
if api_key and access_token:
    try:
        kite = KiteConnect(api_key=api_key)
        kite.set_access_token(access_token)
        st.sidebar.success("Kite Connected ✅")
    except Exception as e:
        st.sidebar.error(f"Auth Error: {e}")

# Watchlist universe
WATCHLIST = [
    "RELIANCE.NS", "TCS.NS", "INFY.NS", "ICICIBANK.NS", "LT.NS",
    "TATAMOTORS.NS", "BHARTIARTL.NS", "HINDALCO.NS", "DIXON.NS", "TRENT.NS"
]

def scan_stage2_vcp(symbol):
    try:
        df = yf.download(symbol, period="1y", interval="1d", progress=False)
        if len(df) < 200:
            return None
        
        # Flatten MultiIndex columns if present
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = [col[0] for col in df.columns]

        # Native Pandas Calculations (No external TA library needed)
        df['SMA20'] = df['Close'].rolling(window=20).mean()
        df['SMA50'] = df['Close'].rolling(window=50).mean()
        df['SMA200'] = df['Close'].rolling(window=200).mean()
        df['Vol_SMA50'] = df['Volume'].rolling(window=50).mean()

        curr = df.iloc[-1]
        high_52w = float(df['High'].max())
        low_52w = float(df['Low'].min())

        # 1. Stage 2 Trend Template Rules
        c1 = curr['Close'] > curr['SMA50'] > curr['SMA200']
        c2 = curr['SMA200'] > df.iloc[-20]['SMA200']  # 200 SMA trending up
        c3 = curr['Close'] >= 0.75 * high_52w         # Within 25% of 52w high
        c4 = curr['Close'] >= 1.30 * low_52w         # At least 30% above 52w low

        if not (c1 and c2 and c3 and c4):
            return None

        # 2. VCP Contraction & Pivot (Last 10 trading sessions)
        recent_10d = df.iloc[-10:]
        pivot_price = round(float(recent_10d['High'].max()), 2)
        base_low = round(float(recent_10d['Low'].min()), 2)
        risk_pct = round(((pivot_price - base_low) / pivot_price) * 100, 2)

        vol_surge = float(curr['Volume'] / curr['Vol_SMA50'])
        is_breakout = (curr['Close'] >= pivot_price) and (vol_surge >= 1.3)
        is_ready = (risk_pct <= 6.0) and (curr['Close'] <= pivot_price)

        if is_breakout or is_ready:
            target_price = round(pivot_price + (pivot_price - base_low) * 3, 2)
            return {
                "Symbol": symbol.replace(".NS", ""),
                "LTP": round(float(curr['Close']), 2),
                "Signal": "🟢 BUY TRIGGER" if is_breakout else "🟡 READY (Tight Base)",
                "Pivot Entry": pivot_price,
                "Stop Loss": base_low,
                "Target (1:3)": target_price,
                "Risk %": risk_pct,
                "Vol Ratio": round(vol_surge, 2)
            }
    except Exception:
        return None

# --- Scanner UI ---
if st.button("🔄 Scan Market Now"):
    results = []
    with st.spinner("Screening for Stage 2 & VCP setups..."):
        for ticker in WATCHLIST:
            data = scan_stage2_vcp(ticker)
            if data:
                results.append(data)
    st.session_state['scan_results'] = results

if 'scan_results' in st.session_state and st.session_state['scan_results']:
    df_results = pd.DataFrame(st.session_state['scan_results'])
    st.dataframe(df_results, use_container_width=True)

    # --- Zerodha 1-Click GTT Placement Section ---
    st.markdown("### ⚡ 1-Click Zerodha GTT Order Placement")
    
    col1, col2, col3 = st.columns(3)
    selected_stock = col1.selectbox("Select Setup", [r['Symbol'] for r in st.session_state['scan_results']])
    qty = col2.number_input("Quantity", min_value=1, value=10, step=1)
    
    selected_row = next(item for item in st.session_state['scan_results'] if item["Symbol"] == selected_stock)
    
    if col3.button(f"Place GTT for {selected_stock}"):
        if not kite:
            st.error("Please provide valid Kite credentials in the sidebar first.")
        else:
            try:
                orders_payload = [{
                    "exchange": "NSE",
                    "tradingsymbol": selected_stock,
                    "transaction_type": kite.TRANSACTION_TYPE_BUY,
                    "quantity": int(qty),
                    "order_type": "LIMIT",
                    "product": "CNC",
                    "price": float(selected_row["Pivot Entry"])
                }]
                
                trigger = kite.place_gtt(
                    trigger_type=kite.GTT_TYPE_SINGLE,
                    tradingsymbol=selected_stock,
                    exchange="NSE",
                    trigger_values=[float(selected_row["Pivot Entry"])],
                    last_price=float(selected_row["LTP"]),
                    orders=orders_payload
                )
                st.success(f"GTT Placed Successfully! Trigger ID: {trigger['trigger_id']}")
            except Exception as e:
                st.error(f"Failed to place GTT order: {e}")