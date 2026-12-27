import logging
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import api_client as api
from helpers import (BANK_LABELS, RATIO_LABELS, fmt_bank_metric, fmt_ratio,
                     highlight_citations, risk_band)

logger = logging.getLogger("creditlens.ui")

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

st.set_page_config(page_title="CreditLens AI", page_icon="📊", layout="wide")

# Values that must survive Streamlit's reruns
st.session_state.setdefault("analysis", {})   # ticker -> /analyze result
st.session_state.setdefault("compare", None)  # ticker -> result, for the Compare tab
st.session_state.setdefault("qa_last", None)  # last question, response and rated flag
st.session_state.setdefault("export", None)   # (ticker, xlsx bytes)


@contextmanager
def guard(section: str):
    """Show a friendly message instead of a traceback if a tab crashes.
    st.rerun() and st.stop() are not caught: they are not ordinary exceptions."""
    try:
        yield
    except Exception:
        logger.exception("UI error in %s", section)
        st.error(f"Something went wrong in the {section} tab. Please try again, "
                 "or pick another company.")


@st.cache_data(ttl=300, show_spinner=False)
def load_companies() -> list[dict]:
    return api.companies()


def gauge(score: int, color: str) -> go.Figure:
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=score,
        gauge={
            "axis": {"range": [0, 100]},
            "bar": {"color": color},
            "steps": [
                {"range": [0, 35], "color": "#e8f5e9"},
                {"range": [35, 65], "color": "#fff8e1"},
                {"range": [65, 100], "color": "#ffebee"},
            ],
        },
    ))
    fig.update_layout(height=250, margin=dict(l=20, r=20, t=30, b=10))
    return fig


def send_feedback(last: dict, rating: int) -> None:
    resp = last["response"]
    payload = {
        "ticker": last["ticker"],
        "question": last["question"],
        "answer": resp["answer"],
        "citations": resp["citations"],
        "rating": rating,
    }
    try:
        api.feedback(payload)
    except api.ApiError as error:
        st.error(str(error))
        return
    last["rated"] = True
    st.rerun()


def render_answer(last: dict) -> None:
    resp = last["response"]
    st.markdown(f"**Q:** {last['question']}")

    if not resp["found"]:
        st.info("No verified answer was found in the report or recent news for this question.")
    else:
        st.markdown(highlight_citations(resp["answer"]))
        if resp["citations"]:
            st.markdown("**Sources**")
            for c in resp["citations"]:
                with st.expander(c["label"]):
                    st.write(c["quote"] or "The engine did not provide the supporting passage.")

    if last["rated"]:
        st.caption("Thanks, your feedback was saved.")
    else:
        st.caption("Was this answer useful?")
        up, down, _ = st.columns([1, 1, 8])
        if up.button("👍", key="rate_up"):
            send_feedback(last, 1)
        if down.button("👎", key="rate_down"):
            send_feedback(last, -1)


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.title("📊 CreditLens AI")
    st.caption("Grounded credit risk and filings copilot")

    try:
        status = api.health()
        st.success("API online")
        if status.get("mock_engine"):
            st.warning("Analysis uses sample data (mock engine).")
        if status.get("mock_rag"):
            st.warning("Q&A uses sample answers. Nothing is read from a report.")
        companies = load_companies()
    except api.ApiError as error:
        st.error(str(error))
        st.caption("Start the backend with `uvicorn backend.api:app --reload`, then refresh this page.")
        st.stop()

    if not companies:
        st.error("No companies are available. Run ingestion.py inside engine/ to create the data.")
        st.stop()

    tickers = [c["ticker"] for c in companies]
    names = {c["ticker"]: f"{c['company']} ({c['ticker']})" for c in companies}
    ticker = st.selectbox("Company", tickers, format_func=lambda t: names[t])
    info = next(c for c in companies if c["ticker"] == ticker)
    st.caption(f"{info['sector']} · {info['currency']} · period end {info['period_end']}")

    if st.button("Analyze", type="primary"):
        with st.spinner("Analyzing..."):
            try:
                st.session_state.analysis[ticker] = api.analyze(ticker)
            except api.ApiError as error:
                st.error(str(error))

st.title(info["company"])

tab_overview, tab_compare, tab_qa, tab_history, tab_export, tab_eval = st.tabs(
    ["Overview", "Compare", "Cited Q&A", "History", "Export", "Evaluation"]
)

# ------------------------------------------------------------------ overview
with tab_overview, guard("Overview"):
    result = st.session_state.analysis.get(ticker)
    if result is None:
        st.info("Choose a company in the sidebar and click **Analyze**.")
    else:
        score = result["risk_score"]
        band, color = risk_band(score)
        left, right = st.columns([1, 2])
        with left:
            if score is None:
                st.metric("Risk score", "Not rated")
                st.caption("Banks and companies with too little data are not scored.")
            else:
                st.plotly_chart(gauge(score, color))
                st.markdown(f"**{band}** (0 = safest, 100 = riskiest)")
        with right:
            for col, (key, label) in zip(st.columns(4), RATIO_LABELS.items()):
                col.metric(label, fmt_ratio(key, result["ratios"][key]))

        st.subheader("Risk flags")
        if result["flags"]:
            for flag in result["flags"]:
                st.warning(flag)
        else:
            st.success("No red flags")

        bank = result.get("bank_metrics")
        if bank:
            st.subheader("Bank metrics")
            st.caption("Descriptive only: these do not form a risk score. Capital adequacy and "
                       "asset quality (for example non-performing loans) must be read from the "
                       "annual report.")
            for col, (key, label) in zip(st.columns(4), BANK_LABELS.items()):
                col.metric(label, fmt_bank_metric(key, bank.get(key)))

        notes = result.get("data_warnings") or []
        if notes:
            with st.expander(f"Data quality notes ({len(notes)})"):
                for note in notes:
                    st.write(f"• {note}")

# ------------------------------------------------------------------ compare
with tab_compare, guard("Compare"):
    st.caption("Analyzes every company. Each run is also saved to the history.")
    if st.button("Compare all companies"):
        with st.spinner("Analyzing all companies..."):
            data = {}
            for t in tickers:
                try:
                    data[t] = api.analyze(t)
                except api.ApiError as error:
                    st.error(f"{t}: {error}")
            st.session_state.compare = data

    data = st.session_state.compare
    if data:
        rows = [
            {"Company": r["company"], "Risk score": r["risk_score"],
             **{RATIO_LABELS[k]: v for k, v in r["ratios"].items()}}
            for r in data.values()
        ]
        df = pd.DataFrame(rows)
        st.dataframe(df, hide_index=True)

        scored = df.dropna(subset=["Risk score"])
        if not scored.empty:
            st.plotly_chart(px.bar(scored, x="Company", y="Risk score", range_y=[0, 100],
                                   title="Risk score (higher = riskier)"))
        unrated = df[df["Risk score"].isna()]["Company"].tolist()
        if unrated:
            st.caption("Not rated: " + ", ".join(unrated))

        metric = st.selectbox("Ratio to compare", list(RATIO_LABELS.values()))
        sub = df.dropna(subset=[metric])
        if sub.empty:
            st.caption("No company has this ratio available.")
        else:
            st.plotly_chart(px.bar(sub, x="Company", y=metric, title=f"{metric} by company"))

# ------------------------------------------------------------------ Q&A
with tab_qa, guard("Cited Q&A"):
    st.caption("Answers use only the annual report and recent news. Every claim should carry a citation.")
    if not info.get("report_available", True):
        st.warning(f"No annual report has been added for {info['company']} yet, "
                   "so questions can't be answered for this company.")
    else:
        with st.form("ask_form"):
            question = st.text_input(f"Ask about {info['company']}",
                                     placeholder="What are the main credit risks?")
            submitted = st.form_submit_button("Ask")

        if submitted:
            question = question.strip()
            if len(question) < 3:
                st.warning("Please type a longer question.")
            else:
                with st.spinner("Searching the report... the first question can take a minute."):
                    try:
                        st.session_state.qa_last = {
                            "ticker": ticker, "question": question,
                            "response": api.ask(ticker, question), "rated": False,
                        }
                    except api.ApiError as error:
                        st.error(str(error))

        last = st.session_state.qa_last
        if last and last["ticker"] == ticker:
            render_answer(last)

# ------------------------------------------------------------------ history
with tab_history, guard("History"):
    try:
        runs = api.history(ticker, 20)
    except api.ApiError as error:
        st.error(str(error))
        runs = []

    if not runs:
        st.info("No saved runs yet. Click **Analyze** to create one.")
    else:
        df = pd.DataFrame([
            {"Run": r["id"], "Time (UTC)": r["created_at"], "Risk score": r["risk_score"],
             **{RATIO_LABELS[k]: v for k, v in r["ratios"].items()},
             "Flags": "; ".join(r["flags"])}
            for r in runs
        ])
        st.dataframe(df, hide_index=True)
        scored = df.dropna(subset=["Risk score"]).sort_values("Run")
        if len(scored) >= 2:
            st.plotly_chart(px.line(scored, x="Time (UTC)", y="Risk score", markers=True,
                                    range_y=[0, 100], title="Risk score over time"))

# ------------------------------------------------------------------ export
with tab_export, guard("Export"):
    st.caption("Excel credit brief: ratios, risk flags and rated Q&A.")
    if st.button("Prepare Excel brief"):
        with st.spinner("Building the workbook..."):
            try:
                st.session_state.export = (ticker, api.export(ticker))
            except api.ApiError as error:
                st.error(str(error))

    ready = st.session_state.export
    if ready and ready[0] == ticker:
        st.download_button("⬇ Download Excel brief", data=ready[1],
                           file_name=f"creditlens_{ticker}.xlsx", mime=XLSX_MIME)


# ------------------------------------------------------------------ evaluation
with tab_eval, guard("Evaluation"):
    folder = Path(__file__).resolve().parent.parent / "eval_results"
    latest = {}
    for path in sorted(folder.glob("eval_*.csv")):   # oldest first, so newer runs win
        run = pd.read_csv(path, encoding="utf-8-sig")
        run = run[run["outcome"] != "error"]
        for name, group in run.groupby("ticker"):
            latest[name] = group

    if not latest:
        st.info("No evaluation results yet. Run analytics.rag_eval first.")
    else:
        rows = []
        for name, group in latest.items():
            real = group[group["answerable"]]
            trick = group[~group["answerable"]]
            rows.append({
                "Company": name,
                "Correct, expected page (%)": round(100 * (real["outcome"] == "correct").mean()),
                "Correct, any page (%)": round(
                    100 * real["outcome"].isin(["correct", "wrong_page"]).mean()),
                "Trick questions refused":
                    f"{(trick['outcome'] == 'correct_refusal').sum()}/{len(trick)}",
            })
        table = pd.DataFrame(rows)
        st.caption("Latest saved RAG evaluation run for each company.")
        st.dataframe(table, hide_index=True)
        st.plotly_chart(px.bar(
            table, x="Company",
            y=["Correct, expected page (%)", "Correct, any page (%)"],
            barmode="group", range_y=[0, 100]))

        st.subheader("Test questions and answers")
        chosen = st.selectbox("Company to review", sorted(latest))
        labels = {
            "correct": "✅ Correct",
            "wrong_page": "🟡 Right answer, different page",
            "wrong_answer": "❌ Wrong answer",
            "false_refusal": "❌ Not found",
            "correct_refusal": "✅ Trick question refused",
            "hallucination": "❌ Made up an answer",
        }
        detail = latest[chosen]
        st.dataframe(
            pd.DataFrame({
                "Question": detail["question"],
                "Result": detail["outcome"].map(labels),
                "Answer": detail["answer"].fillna(""),
                "Cited": detail["cited"].fillna(""),
            }),
            hide_index=True,
        )