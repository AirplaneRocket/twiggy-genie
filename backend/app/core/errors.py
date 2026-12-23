from typing import Any

CODES = frozenset({
    "NOT_FOUND", "ALLERGEN_CONFLICT", "DIET_CONFLICT", "RESTAURANT_CLOSED", "CART_RESTAURANT_MISMATCH",
    "CART_EMPTY", "INVALID_QTY", "INVALID_CONFIRMATION", "CONFIRMATION_EXPIRED", "CONFIRMATION_USED",
    "CART_CHANGED", "HIGH_VALUE_ACK_REQUIRED", "BUDGET_ACK_REQUIRED", "CANNOT_CANCEL", "INVALID_INPUT",
})


class DomainError(Exception):
    """A business-rule failure. `message` always tells the caller what to do next."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None):
        assert code in CODES, code
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {"error_code": self.code, "message": self.message, "details": self.details}
