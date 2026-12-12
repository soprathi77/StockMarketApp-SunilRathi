# Portfolio Analyzer architecture

## New feature approval rule

Before implementing any new feature, discuss it with the project owner and brainstorm possible approaches together. Agree on the scope and a plan, then wait for the project owner's explicit go-ahead before writing code or making implementation changes. A feature request alone does not count as approval.

## Architecture overview

The three tabs share one local Streamlit process. The app can analyze a Fidelity CSV offline. Selecting **Refresh prices** adds Yahoo Finance quotes and the SPY benchmark.

```mermaid
flowchart TB
    file["Fidelity CSV<br/>Upload or local sample"]
    user["Browser<br/>127.0.0.1:8501"]
    yahoo[("Yahoo Finance")]

    subgraph local["Local machine · Streamlit"]
        direction TB
        subgraph ui["app.py · Dashboard"]
            importTab["1 · Import transactions"]
            overview["2 · Portfolio overview"]
            performance["3 · Historical performance"]
        end

        subgraph core["portfolio.py · Calculations"]
            parse["parse<br/>Validate and classify activity"]
            ledger["ledger<br/>FIFO lots and realized gains"]
            evaluate["evaluate<br/>Holdings and daily equity"]
            xirr["annualized<br/>Account XIRR via PyXIRR"]
            parse --> ledger --> evaluate --> xirr
        end

        market["market.py · yfinance<br/>Normalize tickers and fetch daily prices"]
        quotes[("Session quotes<br/>Daily closes and adjusted SPY")]
        importTab --> parse
        importTab -->|Opening lots| ledger
        importTab -->|Opening cash| evaluate
        overview -->|Refresh prices| market
        market --> quotes
        quotes -->|Closing prices| evaluate
        quotes -->|Adjusted SPY| performance
        evaluate -->|Holdings and allocation| overview
        evaluate -->|Equity and transfers| performance
        ledger -->|Realized gains| performance
        xirr -->|When inputs are sufficient| performance
    end

    file --> importTab
    user -->|Open dashboard| ui
    market -->|Tickers and date range| yahoo
    yahoo -->|Prices and split history| market

    classDef tab fill:#172554,stroke:#60a5fa,color:#f8fafc
    classDef calc fill:#134e4a,stroke:#2dd4bf,color:#f0fdfa
    classDef data fill:#312e81,stroke:#a78bfa,color:#f5f3ff
    class importTab,overview,performance tab
    class parse,ledger,evaluate,xirr calc
    class market,quotes,yahoo data
```

## How data moves through the app

1. **Import.** [app.py](../app.py) passes the CSV to [portfolio.py](../portfolio.py), then excludes pending and future activity from calculations. Optional opening lots help reconcile transactions for securities held before the export began.
2. **Valuation.** The FIFO ledger tracks long and short positions separately. The app combines positions with reported cash and available prices. A refresh calls [market.py](../market.py). Without a market quote, the app flags trade-based estimates and leaves gaps where no valuation is possible.
3. **Performance.** Daily equity and external transfers feed the account return calculation. The dashboard compares the portfolio with an investment in SPY using the same transfers. Opening equity can override the first valuation for these calculations.

## Storage and privacy

| Data | Location and lifetime |
| --- | --- |
| Uploaded CSV, opening inputs and analysis | Local Streamlit session. The app uses no portfolio database. |
| Sample CSV | Existing file in the project root. Loading it leaves the file unchanged. |
| Market history | Streamlit caches downloads for 15 minutes. A manual refresh clears that cache. The session keeps the latest successful result for each file. |
| yfinance metadata | Local cache under `.uv-cache/yf`. |

Only market queries leave the app for Yahoo Finance. The CSV, quantities and account balances stay local. The browser can download transaction, holdings and daily value reports as CSV files.
