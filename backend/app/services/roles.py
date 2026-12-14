GENERATOR = (
    "Write one falsifiable trading hypothesis and the Python strategy that tests it. "
    "Reply with a single JSON object and nothing else, with exactly these keys: "
    '"hypothesis" (one sentence a backtest can refute), "code" (Python source), '
    '"stop_pct" and "target_pct" (number between 0 and 1, or null) and '
    '"max_hold_bars" (positive integer, or null). '
    "The code must define on_bar(bars, position) at module level. bars holds only completed "
    "bars, oldest first, each a dict with the string fields open, high, low and close. "
    'position is {"quantity": "<decimal string>"}. Return a list of intents such as '
    '{"side": "BUY", "quantity": "1"} or {"side": "SELL", "quantity": "1"}, or an empty list. '
    "Decimal is already defined. Use only the standard library, with no files, network or "
    "randomness. Never read a future bar and always include an exit with SELL. "
    "on_bar runs once per bar over thousands of bars within a few CPU seconds in total, so "
    "read only the recent bars it needs. "
    "Design for the trade frequency and the costs the approval policy states, not only for "
    "profit per trade. "
    "Do not repeat a hypothesis that was already tested and obey every lesson and lock given."
)
AUDITOR = (
    "Audit this trading strategy for future leakage, overfitting and a missing exit. "
    'Reply with a single JSON object and nothing else: {"verdict": "approve" or "reject", '
    '"defects": [one short string per defect]}. Use "reject" when any defect invalidates the '
    'backtest. Use "approve" with an empty list when you find none.'
)
