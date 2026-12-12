"""Fidelity activity, FIFO lots and daily account valuations (USD)."""

import csv
import io
import re
from collections import defaultdict, deque
from datetime import datetime

import numpy as np
import pandas as pd
from pyxirr import xirr


def number(value):
    value = value.strip().replace(",", "").replace("$", "")
    return float(value.replace("(", "-").replace(")", "")) if value else np.nan


def classify(a, s):
    if a.startswith(
        ("PURCHASE INTO CORE", "REDEMPTION FROM CORE", "SHORT VS MARGIN")
    ) or (s == "FZFXX" and a.startswith("REINVESTMENT")):
        return "Internal"
    for prefixes, kind in [
        (("YOU BOUGHT", "REINVESTMENT"), "Buy"),
        ("YOU SOLD", "Sell"),
        (("TRANSFER", "ELECTRONIC FUNDS", "WIRE", "DIRECT DEPOSIT"), "Transfer"),
        ("DIVIDEND", "Dividend"),
        (("MARGIN INTEREST", "CORP INT"), "Interest"),
        ("FOREIGN TAX", "Tax"),
        ("EXPIRED", "Expiry"),
        (("EXERCISED", "ASSIGNED"), "Exercise"),
        (("MERGER", "DISTRIBUTION", "STOCK SPLIT"), "Corporate"),
        ("IN LIEU", "Income"),
    ]:
        if a.startswith(prefixes):
            return kind
    return "Review"


def parse(raw):
    try:
        data = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        data = raw.decode("cp1252")
    reader = csv.reader(io.StringIO(data))
    header = next(([x.strip() for x in row] for row in reader if "Run Date" in row), [])
    required = {
        "Run Date",
        "Action",
        "Symbol",
        "Quantity",
        "Amount",
        "Price",
        "Cash Balance",
    }
    if required - set(header):
        raise ValueError(
            "Missing columns: " + ", ".join(sorted(required - set(header)))
        )
    records = []
    for i, row in enumerate(reader, 1):
        if not row or (len(row) == 1 and not re.match(r"\d+/", row[0])):
            continue
        d = dict(zip(header, [x.strip() for x in row]))
        if len(row) != len(header) or d.get("Currency", "USD") not in ("", "USD"):
            raise ValueError(f"Check row {i} for missing fields or non-USD currency.")
        a = d["Action"].upper()
        s = d["Symbol"].upper()
        kind = classify(a, s)
        if not s and number(d["Quantity"] or "0") != 0:
            m = re.search(r"\(([A-Z0-9]{9})\)", a)
            s = "@" + (m[1] if m else d.get("Description", "") or str(i))
        try:
            day = pd.Timestamp(datetime.strptime(d["Run Date"], "%m/%d/%Y"))
            q = number(d["Quantity"] or "0")
            amount = number(d["Amount"])
            price = number(d["Price"])
            if not np.isfinite([amount, q]).all() or pd.isna(day):
                raise ValueError
            if kind in ("Buy", "Sell") and not q:
                raise ValueError
        except ValueError:
            raise ValueError(
                f"Invalid date, quantity, price or amount on activity row {i}."
            ) from None
        pending = d["Cash Balance"].lower() in ("processing", "pending")
        cash = np.nan if pending else number(d["Cash Balance"])
        short = "SHORT SALE" in a or "SHORT COVER" in a or d.get("Type") == "Short"
        if s.startswith("-"):
            short = (
                "SOLD OPENING" in a
                or "BOUGHT CLOSING" in a
                or (kind in ("Expiry", "Exercise") and q > 0)
            )
        records.append(
            (
                day,
                kind,
                s,
                q,
                price,
                amount,
                cash,
                short,
                pending,
                d["Action"],
                d.get("Description", ""),
            )
        )
    if not records:
        raise ValueError("No Fidelity transactions found.")
    df = pd.DataFrame(
        records,
        columns=[
            "Date",
            "Kind",
            "Symbol",
            "Quantity",
            "Price",
            "Amount",
            "Cash",
            "Short",
            "Pending",
            "Action",
            "Description",
        ],
    )
    # Fidelity lists the newest trade first, including within each day.
    if df.Date.iloc[0] >= df.Date.iloc[-1]:
        df = df.iloc[::-1]
    return df.sort_values("Date", kind="stable").reset_index(drop=True)


def ledger(df, opening):
    changes = defaultdict(list)
    for r in df.itertuples():
        if r.Quantity and r.Kind in (
            "Buy",
            "Sell",
            "Transfer",
            "Corporate",
            "Exercise",
            "Expiry",
        ):
            changes[r.Symbol, r.Short].append(r)
    lots = defaultdict(deque)
    for s, q, c in opening:
        lots[s, q < 0].append([abs(q), c])
    positions = {}
    issues = []
    gains = []
    for key in changes.keys() | lots.keys():
        s, short = key
        sign = -1 if short else 1
        book = lots[key]
        # Exports lack timestamps and can list a same-day close before its open.
        rows = sorted(changes[key], key=lambda r: (r.Date, r.Quantity * sign < 0))
        initial = sum(x[0] for x in book)
        delta = np.array([r.Quantity * sign for r in rows])
        needed = -min(np.cumsum(delta) + initial, default=0)
        if needed > 1e-7:
            issues.append(
                f"{s} · inferred {needed:g} opening {'short' if short else 'long'} units without cost"
            )
            book.appendleft([needed, np.nan])
            initial += needed
        history = {df.Date.min() - pd.Timedelta(days=1): initial * sign}
        qty = initial
        for r, change in zip(rows, delta):
            qty += change
            history[r.Date] = qty * sign if abs(qty) > 1e-7 else 0.0
            unit = (
                abs(r.Amount / change)
                if r.Kind in ("Buy", "Sell", "Expiry", "Exercise")
                else np.nan
            )
            if change > 0:
                book.append([change, unit])
            else:
                left = -change
                while left > 1e-7 and book:
                    n, cost = book[0]
                    matched = min(n, left)
                    if r.Kind not in ("Transfer", "Corporate"):
                        gains.append((r.Date, s, matched * sign * (unit - cost)))
                    left -= matched
                    book[0][0] -= matched
                    if book[0][0] < 1e-7:
                        book.popleft()
        positions[key] = (pd.Series(history), sum(n * c for n, c in book))
    return (
        positions,
        pd.DataFrame(gains, columns=["Date", "Symbol", "Gain"]),
        sorted(issues),
    )


def evaluate(df, positions, quotes, opening_cash, end):
    days = pd.date_range(df.Date.min() - pd.Timedelta(days=1), end)
    cash = df.groupby("Date").Cash.last().reindex(days)
    cash.iloc[0] = opening_cash
    cash = cash.ffill()
    flow = (
        df[df.Kind == "Transfer"]
        .groupby("Date")
        .Amount.sum()
        .reindex(days, fill_value=0.0)
    )
    values = pd.Series(0.0, index=days)
    gaps = pd.Series(False, index=days)
    holdings = []
    trades = (
        df[df.Kind.isin(["Buy", "Sell"]) & (df.Price > 0)]
        .groupby(["Symbol", "Date"])
        .Price.last()
    )
    for (s, short), (history, basis) in sorted(positions.items()):
        if not history.any():
            continue
        q = history.reindex(days).ffill()
        mult = 100 if s.startswith("-") else 1
        market = quotes[s].dropna() if s in quotes else pd.Series(dtype=float)
        trade = (
            trades.loc[s]
            if s in trades.index.get_level_values(0)
            else pd.Series(dtype=float)
        )
        obs = market.combine_first(trade)
        obs.index = pd.DatetimeIndex(obs.index)
        obs = obs.sort_index().loc[:end]
        px = obs.reindex(days, method="ffill")
        dates = pd.Series(obs.index, index=obs.index).reindex(days, method="ffill")
        stale = (
            (days - dates > pd.Timedelta(days=5))
            | dates.isna()
            | ~dates.isin(market.index)
        )
        gaps |= (q != 0) & stale
        values += (q * mult * px).where(q != 0, 0)
        n = q.iloc[-1]
        if not n:
            continue
        last = px.iloc[-1]
        value = n * last * mult
        profit = value + (basis if short else -basis)
        source = (
            "Missing"
            if obs.empty
            else (
                "Trade"
                if obs.index[-1] not in market.index
                else ("Stale" if stale.iloc[-1] else "Market")
            )
        )
        change = (
            (market.iloc[-1] / market.iloc[-2] - 1) * 100
            if len(market) > 1 and source == "Market"
            else np.nan
        )
        holdings.append(
            [
                s,
                "Short" if short else "Long",
                "Option" if mult == 100 else "Stock / ETF",
                n,
                basis / abs(n) / mult,
                basis,
                last,
                value,
                profit,
                100 * profit / basis if basis else np.nan,
                change,
                source,
                obs.index[-1].date() if len(obs) else None,
            ]
        )
    h = pd.DataFrame(
        holdings,
        columns=[
            "Symbol",
            "Side",
            "Asset",
            "Quantity",
            "Avg cost",
            "Basis",
            "Price",
            "Value",
            "P&L",
            "Return %",
            "Day %",
            "Quote",
            "As of",
        ],
    )
    trend = pd.DataFrame(
        {"Equity": values + cash, "Cash": cash, "Flow": flow, "Estimated": gaps}
    )
    trend["Net funding"] = flow.cumsum() + trend.Equity.iloc[0]
    return h, trend


def annualized(t):
    flows = -t.Flow.copy()
    flows.iloc[0] = -t.Equity.iloc[0]
    flows.iloc[-1] += t.Equity.iloc[-1]
    if flows.isna().any() or not (flows.min() < 0 < flows.max()):
        return None
    return xirr(flows.index.date, flows.to_numpy())
