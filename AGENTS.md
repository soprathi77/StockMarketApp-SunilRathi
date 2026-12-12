# Repository Guidelines

## Project Structure

- `app.py` runs the Streamlit dashboard. Keep upload controls, session state, and Plotly charts here.
- `portfolio.py` parses Fidelity activity and calculates FIFO lots, positions, and returns.
- `market.py` converts ticker symbols and downloads Yahoo Finance prices through `yfinance`.
- `tests/test_portfolio.py` contains unit tests and a dashboard integration test.
- See `systemdesign/README.md` for the architecture and data flow. Streamlit settings live in `.streamlit/config.toml`.

## Local Development

Use Python 3.13 as pinned in `.python-version`. Run these commands from the repository root.

| Command | Purpose |
| --- | --- |
| `uv sync --locked` | Install application and development dependencies from `uv.lock`. |
| `uv run streamlit run app.py` | Start the dashboard at `http://127.0.0.1:8501`. |
| `uv run pytest -q` | Run the test suite with concise output. |
| `uv run ruff check .` | Lint the Python source and tests. |

## Coding Style

Use four spaces per indentation level, double-quoted strings, and `snake_case` for functions and variables. Follow existing names such as `yahoo_symbol`. Keep portfolio calculations independent of Streamlit so tests can exercise them directly.

## Testing Guidelines

Name test modules `test_*.py` and functions `test_<behavior>`. Add a regression test for each calculation fix using synthetic transactions. Run `uv run pytest -q -k fifo` to focus on FIFO behavior.

The dashboard test uses simulated prices and skips when no local `History_for_Account_*.csv` exists. Report skips when sharing test results. No minimum coverage percentage is configured.

## Commits and Pull Requests

Git history is unavailable in this checkout. As a suggested convention, use short imperative subjects such as `Preserve unknown cost basis on transfers`. Describe the behavior change, link related issues, and include pytest and Ruff results. For dashboard changes, attach a screenshot using synthetic data.

## Account Privacy

Keep CSV exports, logs, and `.streamlit/secrets.toml` out of Git. Bind the server to loopback because the dashboard can load local account files. Price refreshes send ticker and date queries to Yahoo Finance.