"""USD per 1M tokens (paid tier), checked 2026-12-23 against several public listings of Google's price page.
The Gemini API free tier used for development costs $0; this estimates the paid-tier cost of the same traffic."""

GEMINI_PRICES = {
    "gemini-3.5-flash-lite": {"in": 0.30, "out": 2.50},
    "gemini-3.1-flash-lite": {"in": 0.25, "out": 1.50},
    "gemini-3.5-flash": {"in": 1.50, "out": 9.00},
    "gemini-2.5-flash-lite": {"in": 0.10, "out": 0.40},
}


def cost_usd(model: str, prompt_tokens: int, output_tokens: int) -> float | None:
    p = GEMINI_PRICES.get(model)
    if not p:
        return None
    return prompt_tokens / 1e6 * p["in"] + output_tokens / 1e6 * p["out"]
