"""Deterministic ratios and risk score. No AI is used for any number."""
import numpy as np
import pandas as pd

from ingestion import load_dataset

# ratio: (value that scores 0 risk, value that scores 100 risk, weight)
SCORING = {
    "ebitda_margin": (0.30, 0.00, 0.20),
    "debt_to_equity": (0.50, 3.00, 0.30),
    "current_ratio": (2.00, 0.80, 0.20),
    "interest_coverage": (8.00, 1.00, 0.30),
}


def _divide(top, bottom):
    if top is None or bottom is None or bottom == 0:
        return None
    return top / bottom


class CreditRiskAnalyzer:
    def __init__(self, financials):
        self.data = financials
        # Banks borrow and lend as their business, so these ratios do not fit them.
        industry = financials.get("sector", "")
        self.is_financial = industry == "Financial Services"

    def ratios(self):
        d = self.data
        equity = d.get("equity")
        interest = d.get("interest_expense")
        ratios = {
            "ebitda_margin": _divide(d.get("ebitda"), d.get("revenue")),
            "debt_to_equity": _divide(d.get("total_debt"), equity) if equity and equity > 0 else None,
            "current_ratio": _divide(d.get("current_assets"), d.get("current_liabilities")),
            "interest_coverage": _divide(d.get("ebit"), abs(interest) if interest else None),
        }
        if self.is_financial:
            for name in ("ebitda_margin", "current_ratio", "interest_coverage"):
                ratios[name] = None
        return {k: None if v is None else round(v, 2) for k, v in ratios.items()}

    def risk_score(self):
        """0 = safest, 100 = riskiest. None if it cannot be judged fairly."""
        if self.is_financial:
            return None
        ratios = self.ratios()
        scores, weights = [], []
        for name, (safe, risky, weight) in SCORING.items():
            value = ratios[name]
            if name == "debt_to_equity" and (self.data.get("equity") or 0) < 0:
                scores.append(100.0)
                weights.append(weight)
            elif value is not None:
                # np.interp needs increasing x values
                x, y = (safe, risky), (0, 100)
                if safe > risky:
                    x, y = (risky, safe), (100, 0)
                scores.append(float(np.interp(value, x, y)))
                weights.append(weight)
        if len(scores) < 2:  # too little data to give a score
            return None
        return int(round(float(np.average(scores, weights=weights))))

    def flags(self):
        ratios = self.ratios()
        flags = []
        rules = [
            ("debt_to_equity", lambda v: v > 2, "High leverage (Debt/Equity above 2)"),
            ("interest_coverage", lambda v: v < 2.5, "Low interest coverage (below 2.5x)"),
            ("current_ratio", lambda v: v < 1, "Liquidity risk (Current Ratio below 1)"),
            ("ebitda_margin", lambda v: v < 0.10, "Thin EBITDA margin (below 10%)"),
        ]
        for name, is_bad, message in rules:
            if ratios[name] is not None and is_bad(ratios[name]):
                flags.append(message)
        if (self.data.get("equity") or 0) < 0:
            flags.append("Negative shareholder equity")
        if self.is_financial:
            flags.append("Financial company: no score. Assess with capital adequacy and "
                         "asset quality figures from the annual report.")
        else:
            missing = [name for name, value in ratios.items() if value is None]
            if missing:
                flags.append("Data not available for: " + ", ".join(missing))
        return flags

    def analyze(self):
        """The JSON contract shared with the API teammate."""
        return {
            "company": self.data["company"],
            "risk_score": self.risk_score(),
            "ratios": self.ratios(),
            "flags": self.flags(),
        }


if __name__ == "__main__":
    results = [CreditRiskAnalyzer(record).analyze() for record in load_dataset().values()]
    table = pd.json_normalize(results)
    print(table.drop(columns="flags").to_string(index=False))
    for result in results:
        print(f"\n{result['company']}: {result['flags'] or 'no red flags'}")
