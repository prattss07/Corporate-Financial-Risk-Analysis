"""Load company financial figures from Yahoo Finance and save data/companies.json.

This version keeps yfinance as the only financial-data provider. It:
- fetches companies sequentially to avoid bursts of Yahoo requests;
- avoids the extra stock.info request;
- validates statements and records missing fields as None;
- preserves previously stored non-null values when a new fetch is incomplete;
- does not aggressively retry HTTP 429 / rate-limit failures.
"""

import json
import time
import urllib.parse
import urllib.request
import warnings
from datetime import date
from pathlib import Path

import pdfplumber
import yfinance as yf
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

DATA_FILE = Path(__file__).parent / "data" / "companies.json"

# Pause between companies. This reduces request bursts but cannot bypass a Yahoo rate limit.
REQUEST_DELAY_SECONDS = 15

COMPANIES = {
    "JPM": "JPMorgan Chase",
    "INFY": "Infosys",
    "AAPL": "Apple",
    "TATASTEEL.NS": "Tata Steel",
}

INCOME_ROWS = {
    "revenue": ["Total Revenue", "Operating Revenue"],
    "ebitda": ["EBITDA", "Normalized EBITDA"],
    "ebit": ["EBIT", "Operating Income"],
    "interest_expense": ["Interest Expense", "Interest Expense Non Operating"],
}

BALANCE_ROWS = {
    "total_debt": ["Total Debt"],
    "equity": ["Stockholders Equity", "Common Stock Equity"],
    "current_assets": ["Current Assets"],
    "current_liabilities": ["Current Liabilities"],
}
BANK_INCOME_ROWS = {
    "net_interest_income": ["Net Interest Income"],
    "pretax_income": ["Pretax Income"],
}

BANK_BALANCE_ROWS = {
    "total_assets": ["Total Assets"],
    "total_liabilities": ["Total Liabilities Net Minority Interest"],
}

def _is_two_column(page):
    """True if the page has an empty middle gap with running text on both sides."""
    words = page.extract_words()
    middle = page.width / 2
    if sum(w["x0"] < middle < w["x1"] for w in words) > 2:
        return False
    for side in (
        [w for w in words if w["x1"] <= middle],
        [w for w in words if w["x0"] >= middle],
    ):
        lines = {round(w["top"]) for w in side}
        if not lines or len(side) / len(lines) < 4:
            return False
    return True


def _page_text(page):
    """Read the left column first, then the right."""
    if not _is_two_column(page):
        return page.extract_text() or ""
    x0, top, x1, bottom = page.bbox
    middle = (x0 + x1) / 2
    halves = [(x0, top, middle, bottom), (middle, top, x1, bottom)]
    return "\n".join(page.crop(box).extract_text() or "" for box in halves)


def extract_pages(pdf_path):
    """Return text for every PDF page containing extractable text."""
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for number, page in enumerate(pdf.pages, start=1):
            text = _page_text(page)
            if text.strip():
                pages.append({"page_number": number, "text": text})
            page.close()
    return pages


def parse_news(rss, limit=8):
    """Turn a Google News RSS feed into a list of headline dictionaries."""
    soup = BeautifulSoup(rss, "html.parser")
    news = []
    for item in soup.find_all("item")[:limit]:
        title = item.find("title")
        published = item.find("pubdate")
        link = item.find("link")
        if title:
            news.append(
                {
                    "title": title.get_text(strip=True),
                    "published": published.get_text(strip=True) if published else "",
                    "link": str(link.next_sibling or "").strip() if link else "",
                }
            )
    return news


def fetch_news(rss, limit=8):
    """Fetch headlines for a company. Returns [] if the request fails."""
    query = urllib.parse.quote(f"{rss} company when:30d")
    url = (
        "https://news.google.com/rss/search"
        f"?q={query}&hl=en-US&gl=US&ceid=US:en"
    )
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            return parse_news(response.read().decode("utf-8", "replace"), limit)
    except OSError as error:
        print(f"News fetch failed: {error}")
        return []


def _latest(statement, names):
    """Return the first matching value from the newest statement column."""
    if statement is None or statement.empty:
        return None

    newest_column = max(statement.columns)
    newest = statement[newest_column]

    for name in names:
        value = newest.get(name)
        if value is not None:
            try:
                number = float(value)
                if number == number:  # reject NaN
                    return number
            except (TypeError, ValueError):
                continue
    return None


def _load_existing_dataset():
    if not DATA_FILE.exists():
        return {}
    try:
        return json.loads(DATA_FILE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as error:
        print(f"Could not read existing dataset: {error}")
        return {}


def _merge_preserving_values(new_record, old_record):
    """Keep old non-null values only when both records cover the same period."""
    if not isinstance(old_record, dict):
        return new_record

    # Never combine figures from different reporting periods.
    if old_record.get("period_end") != new_record.get("period_end"):
        return new_record

    for key, old_value in old_record.items():
        if new_record.get(key) is None and old_value is not None:
            new_record[key] = old_value

    return new_record


def fetch_financials(ticker, previous_record=None):
    """Fetch latest annual income statement and balance sheet from yfinance."""
    stock = yf.Ticker(ticker)

    # These statement properties are the required data calls. Avoid stock.info,
    # which makes another Yahoo request and is not needed for the financial fields.
    income = stock.income_stmt
    balance = stock.balance_sheet

    if income is None or income.empty:
        raise ValueError(
            f"Yahoo Finance returned an empty income statement for {ticker}. "
            "This may be a temporary Yahoo/network/rate-limit response."
        )
    if balance is None or balance.empty:
        raise ValueError(
            f"Yahoo Finance returned an empty balance sheet for {ticker}. "
            "This may be a temporary Yahoo/network/rate-limit response."
        )

    period_end = max(income.columns)
    record = {
        "company": COMPANIES.get(ticker, ticker),
        "ticker": ticker,
        "sector": None,
        "currency": None,
        "period_end": str(period_end.date()),
        "fetched_on": str(date.today()),
    }

    for key, names in INCOME_ROWS.items():
        record[key] = _latest(income, names)

    for key, names in BALANCE_ROWS.items():
        record[key] = _latest(balance, names)
    for key, names in BANK_INCOME_ROWS.items():
        record[key] = _latest(income, names)
    for key, names in BANK_BALANCE_ROWS.items():
        record[key] = _latest(balance, names)

    # Keep existing metadata (sector/currency) rather than making an extra
    # stock.info request, which can trigger additional Yahoo requests.
    if isinstance(previous_record, dict):
        record["sector"] = previous_record.get("sector")
        record["currency"] = previous_record.get("currency")

    record = _merge_preserving_values(record, previous_record)

    missing = [
        key
        for key in (*INCOME_ROWS.keys(), *BALANCE_ROWS.keys())
        if record.get(key) is None
    ]
    if missing:
        print(f"{ticker}: warning - missing fields: {', '.join(missing)}")

    return record


def build_dataset(tickers=COMPANIES):
    """Fetch companies one at a time and save data/companies.json."""
    dataset = _load_existing_dataset()

    for index, ticker in enumerate(tickers):
        if index:
            print(f"Waiting {REQUEST_DELAY_SECONDS}s before the next company...")
            time.sleep(REQUEST_DELAY_SECONDS)

        try:
            previous = dataset.get(ticker)
            record = fetch_financials(ticker, previous)
            dataset[ticker] = record
            print(
                f"{ticker}: saved (year ending {record['period_end']}); "
                f"revenue={record.get('revenue')}"
            )
        except Exception as error:
            print(f"{ticker}: FAILED - {error}")
            # Do not erase a previously saved record when Yahoo is unavailable.
            if ticker not in dataset:
                dataset[ticker] = {
                    "company": COMPANIES.get(ticker, ticker),
                    "ticker": ticker,
                    "sector": None,
                    "currency": None,
                    "period_end": None,
                    "fetched_on": str(date.today()),
                    **{key: None for key in INCOME_ROWS},
                    **{key: None for key in BALANCE_ROWS},
                }

    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(dataset, indent=2), encoding="utf-8")
    return dataset


def load_dataset():
    """Load the saved company dataset."""
    return _load_existing_dataset()


if __name__ == "__main__":
    build_dataset()
