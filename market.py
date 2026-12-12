import re

import pandas as pd
import yfinance as yf


def yahoo_symbol(s):
    match = re.fullmatch(r"-([A-Z]+)(\d{6}[CP])(\d+(?:\.\d+)?)", s)
    if match:
        root, contract, strike = match.groups()
        return f"{root}{contract}{round(float(strike) * 1000):08d}"
    if re.fullmatch(r"[A-Z][A-Z0-9.-]{0,12}", s):
        return s.replace(".", "-")


def download(symbols, start, end):
    yf.set_tz_cache_location(".uv-cache/yf")
    mapping = {yahoo_symbol(s): s for s in symbols if yahoo_symbol(s)}
    result = {}
    names = list(mapping)
    for i in range(0, len(names), 30):
        batch = names[i : i + 30]
        data = yf.download(
            batch,
            start=start - pd.Timedelta(days=8),
            end=end + pd.Timedelta(days=1),
            progress=False,
            threads=5,
            timeout=10,
            auto_adjust=False,
            actions=True,
            multi_level_index=True,
        )
        if data.empty:
            continue
        for name in batch:
            if ("Close", name) not in data:
                continue
            close = data["Close", name].dropna()
            # Match unadjusted share quantities from the transaction ledger.
            if ("Stock Splits", name) in data:
                splits = (
                    data["Stock Splits", name]
                    .reindex(close.index)
                    .fillna(0)
                    .replace(0, 1)
                )
                close = close * splits.iloc[::-1].cumprod().iloc[::-1].div(splits)
            result[mapping[name]] = close
            if name == "SPY" and ("Adj Close", name) in data:
                result["Benchmark"] = data["Adj Close", name]
    frame = pd.DataFrame(result)
    if not frame.empty:
        frame.index = frame.index.tz_localize(None).normalize()
    return frame
