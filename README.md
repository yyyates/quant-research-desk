# Quant research desk

**Live site:** https://quanttraderdesk.netlify.app

A research-only investing site: 60 fictional traders, 28 model portfolios, stock and market research. It never places trades and is not financial advice.

## What's here

- `site/`: the website itself (one HTML page plus eight data files). It is a static site, so any static host works.
- `code/`: the model pipeline that rebuilds the data files from market data.
- `.github/workflows/daily.yml`: runs the pipeline every weekday after the US close, checks the data with `code/validate_data.py`, and deploys to Netlify only if every check passes. If a check fails, the live site keeps the previous day's data and the run shows as failed in the Actions tab.

## One-time setup

1. **Netlify site**: create the site (drag `site/` onto app.netlify.com/drop, or use the Netlify dashboard). In *Site configuration > General*, copy the **Site ID**.
2. **Netlify token**: in Netlify, *User settings > Applications > Personal access tokens > New access token*. Copy it.
3. **GitHub secrets**: in this repository, *Settings > Secrets and variables > Actions > New repository secret*. Add:
   - `NETLIFY_AUTH_TOKEN`: the token from step 2
   - `NETLIFY_SITE_ID`: the Site ID from step 1
4. **Test it**: *Actions > Daily data refresh and deploy > Run workflow*.
5. **Custom domain (optional)**: Netlify *Domain management > Add a domain*.

## Checking that it's working

- **Actions tab:** each weekday run shows a summary with the data date and how many stocks were graded. A red X means the site kept yesterday's data; open the run to see which step failed. GitHub also emails you when a run fails.
- **On the site:** the home page shows the data date. If the data falls two or more trading days behind, a banner says so at the top of every page.
- **Bad data never goes live:** `validate_data.py` stops the deploy if prices look wrong, key tickers are missing or the data is stale.

## Data sources

Prices, fundamentals and earnings dates come from Yahoo Finance through the open-source `yfinance` library, which is meant for personal use. Before promoting the site publicly, switch to a licensed data provider (see the launch readiness notes). News headlines come from a separate research step and are not refreshed by this workflow.
