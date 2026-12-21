"""APEX AI TRADING BOT — strategy engine adapted from the user's supplied file.

The 15 strategy conditions and 8-confirmation final rule are retained.
Signals are calculated from completed OHLC candles. No order execution.
"""
import pandas as pd
import numpy as np

STRATEGY_NAMES = [
    "EMA Crossover", "RSI Reversal", "MACD", "Bollinger", "Stochastic",
    "Trend", "EMA50", "RSI Momentum", "ADX Trend", "CCI", "Donchian",
    "SAR", "Ichimoku", "Pin Bar", "Engulfing"
]

def calculate_indicators(df):
    df = df.copy()
    for col in ("open", "high", "low", "close"):
        if col not in df.columns:
            raise ValueError(f"Missing required OHLC column: {col}")
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
    if len(df) < 220:
        raise ValueError(f"At least 220 candles are required; received {len(df)}.")

    df["ema9"] = df.close.ewm(span=9).mean()
    df["ema21"] = df.close.ewm(span=21).mean()
    df["ema50"] = df.close.ewm(span=50).mean()
    df["ema200"] = df.close.ewm(span=200).mean()

    delta = df.close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14).mean()
    rs = gain / loss.replace(0, np.nan)
    df["rsi"] = 100 - (100 / (1 + rs))

    fast = df.close.ewm(span=12).mean()
    slow = df.close.ewm(span=26).mean()
    df["macd"] = fast - slow
    df["macd_signal"] = df.macd.ewm(span=9).mean()

    mid = df.close.rolling(20).mean()
    std = df.close.rolling(20).std()
    df["bb_upper"] = mid + 2 * std
    df["bb_lower"] = mid - 2 * std

    low = df.low.rolling(14).min()
    high = df.high.rolling(14).max()
    df["stoch"] = 100 * (df.close - low) / (high - low).replace(0, np.nan)

    tp = (df.high + df.low + df.close) / 3
    ma = tp.rolling(20).mean()
    md = tp.rolling(20).apply(lambda x: np.mean(np.abs(x - np.mean(x))))
    df["cci"] = (tp - ma) / (0.015 * md)

    up = df.high.diff()
    down = -df.low.diff()
    plus_dm = up.where((up > down) & (up > 0), 0)
    minus_dm = down.where((down > up) & (down > 0), 0)
    tr = pd.concat([
        df.high - df.low,
        (df.high - df.close.shift()).abs(),
        (df.low - df.close.shift()).abs(),
    ], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / 14, adjust=False).mean()
    plus_di = 100 * plus_dm.ewm(alpha=1 / 14, adjust=False).mean() / atr.replace(0, np.nan)
    minus_di = 100 * minus_dm.ewm(alpha=1 / 14, adjust=False).mean() / atr.replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    df["adx"] = dx.ewm(alpha=1 / 14, adjust=False).mean()

    df["don_high"] = df.high.shift(1).rolling(20).max()
    df["don_low"] = df.low.shift(1).rolling(20).min()
    df["sar_up"] = df.close > df.low.rolling(5).min().shift(1)
    df["sar_down"] = df.close < df.high.rolling(5).max().shift(1)

    body = (df.close - df.open).abs()
    df["bull_engulf"] = (
        (df.close > df.open) & (df.close.shift(1) < df.open.shift(1))
        & (df.close > df.open.shift(1)) & (df.open < df.close.shift(1))
    )
    df["bear_engulf"] = (
        (df.close < df.open) & (df.close.shift(1) > df.open.shift(1))
        & (df.close < df.open.shift(1)) & (df.open > df.close.shift(1))
    )
    df["bull_pin"] = ((df.open - df.low) > 2 * body) & (df.close > df.open)
    df["bear_pin"] = ((df.high - df.open) > 2 * body) & (df.close < df.open)
    return df

def generate_signals(raw_df):
    df = calculate_indicators(raw_df)
    last, prev = df.iloc[-1], df.iloc[-2]
    tenkan = (df.high.rolling(9).max() + df.low.rolling(9).min()) / 2
    kijun = (df.high.rolling(26).max() + df.low.rolling(26).min()) / 2

    strategies = {
        "EMA Crossover": (last.ema9 > last.ema21 and prev.ema9 <= prev.ema21,
                          last.ema9 < last.ema21 and prev.ema9 >= prev.ema21),
        "RSI Reversal": (last.rsi < 30, last.rsi > 70),
        "MACD": (last.macd > last.macd_signal and prev.macd <= prev.macd_signal,
                 last.macd < last.macd_signal and prev.macd >= prev.macd_signal),
        "Bollinger": (last.close < last.bb_lower, last.close > last.bb_upper),
        "Stochastic": (last.stoch < 20, last.stoch > 80),
        "Trend": (last.ema9 > last.ema21, last.ema9 < last.ema21),
        "EMA50": (last.close > last.ema50, last.close < last.ema50),
        "RSI Momentum": (last.rsi > 50, last.rsi < 50),
        "ADX Trend": (last.adx > 20 and last.ema9 > last.ema21,
                      last.adx > 20 and last.ema9 < last.ema21),
        "CCI": (last.cci < -100, last.cci > 100),
        "Donchian": (last.close > last.don_high, last.close < last.don_low),
        "SAR": (bool(last.sar_up), bool(last.sar_down)),
        "Ichimoku": (tenkan.iloc[-1] > kijun.iloc[-1],
                     tenkan.iloc[-1] < kijun.iloc[-1]),
        "Pin Bar": (bool(last.bull_pin), bool(last.bear_pin)),
        "Engulfing": (bool(last.bull_engulf), bool(last.bear_engulf)),
    }
    details = []
    for name, (buy, sell) in strategies.items():
        state = "BUY" if bool(buy) else "SELL" if bool(sell) else "WAIT"
        details.append({"name": name, "signal": state})
    buy_count = sum(1 for x in strategies.values() if bool(x[0]))
    sell_count = sum(1 for x in strategies.values() if bool(x[1]))
    final = "BUY" if buy_count >= 8 and buy_count > sell_count else (
        "SELL" if sell_count >= 8 and sell_count > buy_count else "WAIT"
    )
    def safe(v):
        return None if pd.isna(v) else float(v)
    indicators = {
        "rsi": safe(last.rsi), "ema9": safe(last.ema9), "ema21": safe(last.ema21),
        "ema50": safe(last.ema50), "macd": safe(last.macd),
        "macd_signal": safe(last.macd_signal), "adx": safe(last.adx),
        "stoch": safe(last.stoch), "cci": safe(last.cci),
    }
    return {
        "signal": final, "buy_count": int(buy_count), "sell_count": int(sell_count),
        "required": 8, "strategies": details, "indicators": indicators,
        "candle_count": int(len(df)),
    }
