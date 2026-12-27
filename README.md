# CreditLens AI: Corporate Credit Risk and Filings Copilot

Analyses a company's financial health and answers risk questions from its annual report, with page citations. Ratios and risk scores are calculated in Python, not by the AI.

## Features
- EBITDA Margin, Debt/Equity, Current Ratio, Interest Coverage and a 0-100 risk score (higher is riskier)
- Descriptive metrics for banks, which are not given a risk score
- Data quality warnings
- Cited question answering over annual reports (RAG)
- Feedback buttons, analysis history and Excel credit brief
- RAG evaluation with trick questions

## Architecture
```mermaid
flowchart LR
    UI[Streamlit dashboard] -->|HTTP| API[FastAPI]
    API --> RISK[Risk engine]
    API --> RAG[RAG pipeline]
    API --> DB[(SQLite)]
    API --> XL[Excel export]
    RISK --> DATA[companies.json]
    RAG --> CHROMA[(ChromaDB)]
    PDF[Annual report PDFs] --> CHROMA
    RAG --> LLM[Gemini API]
```

## Setup (Windows PowerShell)
```powershell
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```
Create `.env` in the project root:
```
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-3.5-flash-lite
USE_MOCK_ENGINE=0
USE_MOCK_RAG=0
```
Put annual reports in `engine/data/reports/`, named `AAPL.pdf`, `INFY.pdf`, `JPM.pdf` and `TATASTEEL.NS.pdf`. PDFs are not stored in this repository.

## Run
```powershell
uvicorn backend.api:app --reload      # terminal 1
streamlit run frontend/app.py         # terminal 2
```
API documentation: http://127.0.0.1:8000/docs

## Database schema
| Table | Columns |
|---|---|
| `companies` | id, ticker (unique), name, sector, currency, period_end |
| `analysis_runs` | id, company_id (FK), risk_score, ebitda_margin, debt_to_equity, current_ratio, interest_coverage, flags, created_at |
| `qa_feedback` | id, company_id (FK), question, answer, citations, rating (-1 or 1), created_at |

## RAG evaluation
32 answerable and 8 trick questions across four annual filings (top 10 passages).

| Company | Correct with expected page | Correct, any page | Trick questions refused |
|---|---|---|---|
| Apple | 6/8 (75%) | 8/8 (100%) | 2/2 |
| Tata Steel | 6/8 (75%) | 6/8 (75%) | 2/2 |
| Infosys | 4/8 (50%) | 4/8 (50%) | 2/2 |
| JPMorgan | 2/8 (25%) | 5/8 (62%) | 2/2 |
| **Total** | **18/32 (56%)** | **23/32 (72%)** | **8/8** |

- No hallucinations on the trick questions.
- "Any page" means the answer contained the expected figure.
- Some figures appear on several pages. Infosys expected pages were updated after checking the alternative cited pages.
- Limitation: the search misses some figures, mostly in tables and summary pages.

```powershell
python -m analytics.rag_eval --ticker AAPL --label k10
python -m analytics.feedback_to_eval   # turn thumbs-down ratings into new test questions
```

## Tests
```powershell
python -m pytest -q
```

## Screenshots
![Overview](screenshots/overview.png)
![Compare](screenshots/compare.png)
![Cited Q&A](screenshots/qa.png)
![Evaluation](screenshots/evaluation.png)