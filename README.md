# Portfolio Analyzer

A local, dark Streamlit dashboard for one USD Fidelity account and up to one year of activity. The uv project uses Python 3.13.

[View the architecture diagram and data flow](systemdesign/README.md)

## Run

```powershell
uv sync --locked
uv run streamlit run app.py
```

Open [the local dashboard](http://127.0.0.1:8501). Stop it with Ctrl+C in the terminal that launched it.

1. Upload a Fidelity activity CSV or choose **Load sample data** for a local file matching `History_for_Account_*.csv`.
2. Check the inferred opening lots and special events. Add opening cash and lots if available. Enter total opening equity on the day before the first run date to supply a known starting valuation. This overrides only the initial chart point.
3. In **Portfolio overview**, choose **Refresh prices**. Yahoo Finance receives ticker and date queries. The CSV stays local. Check the quote dates, positions and cash against your statement.
4. For histories with inferred holdings or special events, confirm balances, transfers and ending holdings in **Import transactions** after reviewing them. Check **Historical performance** for the annualized account return and SPY comparison.

## Reading results

- Trades use net amounts and FIFO. Within one date opening transactions are processed before closes. Matching fills are retained. Pending and future rows are excluded. Securities with missing symbols use local identifiers when possible.
- The ledger infers the minimum opening quantity needed to match closes. It cannot discover untouched holdings. Unknown costs remain blank. Transfers and corporate distributions do not establish cost basis. Review splits, exercises and mergers manually.
- Short positions have negative market values. Long weights use priced long positions only. Standard options use a 100-share multiplier. Exercise closes the option at zero and relies on separate share records. Adjusted contracts and tax-lot adjustments are outside this model.
- Equity adds signed security values to reported cash including margin. Core sweeps and internal journals do not count as contributions. The latest daily cash balance carries forward. Recent files are valued through today within the year limit. Older files end on the last completed activity date.
- Yahoo daily closes are converted to contemporaneous share units for reported splits. Closed options use recorded trades. Quotes can be delayed. Missing quotes fall back to prior observations, including trade prices. Missing values without an observation leave chart gaps. A trade or a quote over five days old is flagged as an estimate.
- Sales are net of fees. Proceeds add net dividends and other cash income. Purchases include reinvested securities outside the core sweep. Account P&L subtracts opening equity and net transfers from ending equity.
- XIRR uses negative opening equity, reversed external flows including in-kind transfer amounts, and final equity. It requires usable endpoints and opposing cash-flow signs. SPY uses adjusted closes, matches transfers and starts at the first valued day in the selected window. Chart ranges affect the trend and benchmark only.
- CSV files are ignored by Git. Session data resets after a new session. Market data may be cached locally. Keep the server on loopback because the local sample is accessible in the app.

## Verify

```powershell
uv run pytest -q
uv run ruff check .
```

The dashboard integration test uses the local sample with simulated market prices and skips when the sample is absent.
