"""
Alpaca Trading Dashboard - Streamlit Application

This dashboard connects to Alpaca's paper trading API and displays:
- Portfolio overview (value, buying power, cash, status)
- Open positions with P&L tracking
- Interactive price charts using Plotly
- Recent orders history

Credentials are loaded from environment variables via python-dotenv.
"""

import streamlit as st
from alpaca.trading.client import TradingClient
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.trading.requests import GetOrdersRequest
from alpaca.common.enums import BaseURL
import plotly.graph_objects as go
from datetime import datetime, timedelta
import pandas as pd
from dotenv import load_dotenv
import os

# Load environment variables from .env file
load_dotenv()


def initialize_api():
    """
    Initialize the Alpaca API clients using credentials from environment variables.
    
    Returns:
        tuple: (TradingClient, StockHistoricalDataClient) instances
        
    Raises:
        ValueError: If required environment variables are not set
    """
    api_key = os.getenv("ALPACA_API_KEY")
    secret_key = os.getenv("ALPACA_SECRET_KEY")
    base_url = os.getenv("ALPACA_BASE_URL")
    
    if not all([api_key, secret_key, base_url]):
        raise ValueError(
            "Missing required environment variables. "
            "Please ensure ALPACA_API_KEY, ALPACA_SECRET_KEY, and ALPACA_BASE_URL are set."
        )
    
    # Determine if using paper trading based on base_url
    oauth_token = None  # Not used for key/secret auth
    
    trading_client = TradingClient(api_key=api_key, secret_key=secret_key, paper=True)
    data_client = StockHistoricalDataClient(api_key=api_key, secret_key=secret_key)
    
    return trading_client, data_client


def get_account_info(trading_client):
    """
    Fetch account information including portfolio value, buying power, and status.
    
    Args:
        trading_client: Alpaca TradingClient instance
        
    Returns:
        dict: Account information dictionary
    """
    try:
        account = trading_client.get_account()
        return {
            "portfolio_value": float(account.portfolio_value),
            "buying_power": float(account.buying_power),
            "cash": float(account.cash),
            "status": account.status,
            "account_blocked": account.account_blocked,
            "trading_blocked": account.trading_blocked
        }
    except Exception as e:
        st.error(f"Error fetching account info: {str(e)}")
        return None


def get_positions(trading_client):
    """
    Fetch all open positions with current prices and P&L calculations.
    
    Args:
        trading_client: Alpaca TradingClient instance
        
    Returns:
        pd.DataFrame: DataFrame containing position information
    """
    try:
        positions = trading_client.get_all_positions()
        
        if not positions:
            return pd.DataFrame()
        
        data = []
        for pos in positions:
            # Calculate P&L percentage
            cost_basis = float(pos.cost_basis) if pos.cost_basis else 0
            unrealized_pl = float(pos.unrealized_pl) if pos.unrealized_pl else 0
            pnl_percent = (unrealized_pl / cost_basis * 100) if cost_basis != 0 else 0
            
            data.append({
                "Symbol": pos.symbol,
                "Shares": float(pos.qty),
                "Entry Price": float(pos.avg_entry_price) if pos.avg_entry_price else 0,
                "Current Price": float(pos.current_price) if pos.current_price else 0,
                "P&L ($)": unrealized_pl,
                "P&L (%)": pnl_percent
            })
        
        df = pd.DataFrame(data)
        return df.sort_values("Symbol").reset_index(drop=True)
        
    except Exception as e:
        st.error(f"Error fetching positions: {str(e)}")
        return pd.DataFrame()


def get_historical_data(data_client, symbol, days=30):
    """
    Fetch historical price data for a given symbol.
    
    Args:
        data_client: Alpaca StockHistoricalDataClient instance
        symbol: Stock ticker symbol
        days: Number of days of historical data to fetch
        
    Returns:
        pd.DataFrame: DataFrame with date, open, high, low, close prices
    """
    try:
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)
        
        # Create request parameters
        request_params = StockBarsRequest(
            symbol_or_symbols=symbol,
            timeframe="1Day",
            start=start_date,
            end=end_date
        )
        
        bars = data_client.get_stock_bars(request_params)
        
        if not bars or symbol not in bars:
            return pd.DataFrame()
        
        # Convert to DataFrame
        bar_data = []
        for bar in bars[symbol]:
            bar_data.append({
                "timestamp": bar.timestamp,
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "volume": bar.volume
            })
        
        df = pd.DataFrame(bar_data)
        
        if df.empty:
            return pd.DataFrame()
        
        df['timestamp'] = pd.to_datetime(df['timestamp']).dt.tz_localize(None)
        
        return df
        
    except Exception as e:
        # Handle case where market is closed or symbol doesn't exist
        error_msg = str(e).lower()
        if "market is closed" in error_msg or "not found" in error_msg or "404" in error_msg:
            st.warning(f"Could not fetch data for {symbol}. Market may be closed or symbol may not exist.")
        else:
            st.error(f"Error fetching historical data for {symbol}: {str(e)}")
        return pd.DataFrame()


def create_price_chart(df, symbol):
    """
    Create an interactive candlestick chart using Plotly.
    
    Args:
        df: DataFrame with OHLC data
        symbol: Stock ticker symbol for chart title
        
    Returns:
        go.Figure: Plotly figure object
    """
    if df.empty:
        fig = go.Figure()
        fig.add_annotation(
            text="No data available",
            xref="paper", yref="paper",
            x=0.5, y=0.5, showarrow=False,
            font=dict(size=20, color="gray")
        )
        fig.update_layout(
            height=400,
            xaxis=dict(showticklabels=False),
            yaxis=dict(showticklabels=False)
        )
        return fig
    
    fig = go.Figure(data=[go.Candlestick(
        x=df['timestamp'],
        open=df['open'],
        high=df['high'],
        low=df['low'],
        close=df['close'],
        name=symbol
    )])
    
    fig.update_layout(
        title=f"{symbol} Price Chart (Last 30 Days)",
        yaxis_title="Price ($)",
        xaxis_title="Date",
        height=400,
        template="plotly_dark",
        xaxis_rangeslider_visible=False
    )
    
    return fig


def get_recent_orders(trading_client, limit=10):
    """
    Fetch recent orders with their details.
    
    Args:
        trading_client: Alpaca TradingClient instance
        limit: Maximum number of orders to fetch
        
    Returns:
        pd.DataFrame: DataFrame containing order information
    """
    try:
        # Use GetOrdersRequest for the new API
        request_params = GetOrdersRequest(limit=limit)
        orders = trading_client.get_orders(request_params)
        
        if not orders:
            return pd.DataFrame()
        
        data = []
        for order in orders:
            submitted_at = order.submitted_at
            if hasattr(submitted_at, 'strftime'):
                date_str = submitted_at.strftime('%Y-%m-%d %H:%M')
            else:
                date_str = str(submitted_at)[:16]
            
            data.append({
                "Date/Time": date_str,
                "Ticker": order.symbol,
                "Side": order.side.capitalize(),
                "Quantity": float(order.qty),
                "Status": order.status
            })
        
        df = pd.DataFrame(data)
        return df
        
    except Exception as e:
        st.error(f"Error fetching orders: {str(e)}")
        return pd.DataFrame()


def main():
    """
    Main function to run the Streamlit dashboard.
    """
    # Page configuration
    st.set_page_config(
        page_title="Alpaca Trading Dashboard",
        page_icon="📈",
        layout="wide"
    )
    
    st.title("📈 Alpaca Trading Dashboard")
    st.markdown("---")
    
    # Initialize session state for refresh button
    if 'refresh_count' not in st.session_state:
        st.session_state.refresh_count = 0
    
    # Refresh button at the top
    col1, col2 = st.columns([1, 4])
    with col1:
        if st.button("🔄 Refresh Data", use_container_width=True):
            st.session_state.refresh_count += 1
            st.rerun()
    
    # Initialize API connection
    try:
        trading_client, data_client = initialize_api()
    except ValueError as e:
        st.error(str(e))
        st.info("Please create a .env file with your Alpaca credentials:")
        st.code("""
ALPACA_API_KEY=your_api_key_here
ALPACA_SECRET_KEY=your_secret_key_here
ALPACA_BASE_URL=https://paper-api.alpaca.markets
        """)
        return
    except Exception as e:
        st.error(f"Failed to connect to Alpaca API: {str(e)}")
        return
    
    # Section 1: Portfolio Overview
    st.header("💼 Portfolio Overview")
    
    account_info = get_account_info(trading_client)
    
    if account_info:
        col1, col2, col3, col4 = st.columns(4)
        
        with col1:
            st.metric(
                label="Portfolio Value",
                value=f"${account_info['portfolio_value']:,.2f}",
                delta=None
            )
        
        with col2:
            st.metric(
                label="Buying Power",
                value=f"${account_info['buying_power']:,.2f}",
                delta=None
            )
        
        with col3:
            st.metric(
                label="Cash Balance",
                value=f"${account_info['cash']:,.2f}",
                delta=None
            )
        
        with col4:
            status_emoji = "✅" if account_info['status'] == 'ACTIVE' else "⚠️"
            st.metric(
                label="Account Status",
                value=f"{status_emoji} {account_info['status']}",
                delta=None
            )
            
            if account_info['trading_blocked']:
                st.warning("⛔ Trading is blocked")
            if account_info['account_blocked']:
                st.warning("⛔ Account is blocked")
    
    st.markdown("---")
    
    # Section 2: Open Positions
    st.header("📊 Open Positions")
    
    positions_df = get_positions(trading_client)
    
    if not positions_df.empty:
        # Format P&L columns with colors
        def color_pnl(val):
            if isinstance(val, (int, float)):
                if val > 0:
                    return 'color: green'
                elif val < 0:
                    return 'color: red'
            return ''
        
        styled_df = positions_df.style.applymap(color_pnl, subset=["P&L ($)", "P&L (%)"])
        st.dataframe(
            styled_df.format({"P&L ($)": "${:,.2f}", "P&L (%)": "{:.2f}%"}),
            use_container_width=True,
            hide_index=True
        )
    else:
        st.info("No open positions")
    
    st.markdown("---")
    
    # Section 3: Interactive Price Chart
    st.header("📉 Price Chart")
    
    col1, col2 = st.columns([3, 1])
    
    with col1:
        ticker_input = st.text_input(
            "Enter Ticker Symbol",
            value="AAPL",
            placeholder="e.g., AAPL, TSLA, MSFT",
            help="Type any stock ticker symbol to view its price history"
        )
    
    with col2:
        st.write("")  # Spacer
        st.write("")  # Spacer
        if st.button("🔍 View Chart", use_container_width=True):
            pass  # Button triggers automatic update via text_input change
    
    if ticker_input:
        historical_data = get_historical_data(data_client, ticker_input.strip().upper())
        chart = create_price_chart(historical_data, ticker_input.strip().upper())
        st.plotly_chart(chart, use_container_width=True)
    
    st.markdown("---")
    
    # Section 4: Recent Orders
    st.header("📋 Recent Orders")
    
    orders_df = get_recent_orders(trading_client)
    
    if not orders_df.empty:
        # Color-code order status
        def color_status(val):
            status_colors = {
                'FILLED': 'color: green',
                'CANCELED': 'color: gray',
                'REJECTED': 'color: red',
                'NEW': 'color: blue',
                'PARTIALLY_FILLED': 'color: orange'
            }
            return status_colors.get(val.upper(), '')
        
        styled_orders = orders_df.style.applymap(color_status, subset=["Status"])
        st.dataframe(
            styled_orders,
            use_container_width=True,
            hide_index=True
        )
    else:
        st.info("No recent orders")
    
    # Footer
    st.markdown("---")
    st.caption(
        f"Dashboard last refreshed: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | "
        f"Data provided by Alpaca Markets"
    )


if __name__ == "__main__":
    main()
