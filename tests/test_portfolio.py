from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from market import yahoo_symbol
from portfolio import annualized, evaluate, ledger, parse


def data(rows):
    return parse(
        (
            "\nRun Date,Action,Symbol,Quantity,Amount,Price,Cash Balance\n"
            + rows
            + "\nDisclaimer\n"
        ).encode()
    )


def test_fifo():
    df = data("""01/03/2026,YOU SOLD,A,-10,1800,180,1800
01/02/2026,YOU BOUGHT,A,10,-1500,150,0
01/01/2026,YOU BOUGHT,A,10,-1000,100,1500""")
    p, g, issues = ledger(df, [])
    assert not issues
    assert g.Gain.sum() == 800
    h, t = evaluate(
        df, p, pd.DataFrame({"A": [175]}, index=[df.Date.max()]), 2500, df.Date.max()
    )
    assert h["Avg cost"][0] == 150 and h["P&L"][0] == 250
    assert t.Equity.iloc[-1] == 3550


def test_short_and_expiry():
    df = data("""02/03/2026,YOU BOUGHT SHORT COVER,A,4,-40,10,60
02/02/2026,YOU SOLD SHORT SALE,A,-10,200,20,100
02/02/2026,EXPIRED CALL,-XYZ260201C1,-1,0,,0
02/01/2026,YOU BOUGHT OPENING,-XYZ260201C1,1,-100,1,0""")
    p, g, i = ledger(df, [])
    assert not i and g.Gain.sum() == -60
    h, _ = evaluate(df, p, pd.DataFrame(), 100, df.Date.max())
    assert h.Quantity[0] == -6 and h["P&L"][0] == 60
    assert yahoo_symbol("-OPEN260227P5.5") == "OPEN260227P00005500"


def test_unknown_basis_and_transfer():
    df = data("""02/03/2026,TRANSFERRED FROM,X,2,40,,200
02/02/2026,YOU SOLD,A,-1,20,20,200""")
    p, g, i = ledger(df, [])
    assert len(i) == 1 and g.Gain.isna().all()
    h, t = evaluate(df, p, pd.DataFrame(), np.nan, df.Date.max())
    assert h.Basis.isna().all() and t.Flow.sum() == 40 and np.isnan(t.Equity.iloc[-1])
    _, g, i = ledger(df, [("A", 1, 15)])
    assert not i and g.Gain.sum() == 5


def test_return():
    t = pd.DataFrame(
        {"Flow": [0.0, -10.0], "Equity": [100.0, 100.0]},
        index=pd.to_datetime(["2025-01-01", "2026-01-01"]),
    )
    assert annualized(t) == pytest.approx(0.1)


def test_bad_format():
    with pytest.raises(ValueError):
        parse(b"wrong,column")


def test_sample(monkeypatch):
    from streamlit.testing.v1 import AppTest

    if not list(Path(".").glob("History_for_Account_*.csv")):
        pytest.skip("No local sample")

    def fake(symbols, start, end):
        days = pd.date_range(start - pd.Timedelta(days=2), end)
        return pd.DataFrame(100.0, index=days, columns=[*symbols, "Benchmark"])

    monkeypatch.setattr("market.download", fake)
    app = AppTest.from_file(str(Path("app.py").resolve()), default_timeout=120).run()
    app.button[0].click().run()
    assert not app.exception and len(app.tabs) == 3
    app.button[1].click().run()
    assert not app.exception and not app.error
    assert app.metric[4].value.startswith("$")
    app.number_input[1].set_value(100000.0)
    app.checkbox[0].check().run()
    assert not app.exception
    assert next(m.value for m in app.metric if m.label == "Annualized XIRR").endswith(
        "%"
    )
