from enum import StrEnum


class Role(StrEnum):
    EMPLOYEE = "employee"
    MANAGER = "manager"
    FINANCE = "finance"
    ADMIN = "admin"


class Category(StrEnum):
    LAPTOP = "laptop"
    MONITOR = "monitor"
    OFFICE_CHAIR = "office_chair"
    PRINTER = "printer"


class RequestStatus(StrEnum):
    PROCESSING = "processing"
    NEEDS_INFO = "needs_info"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"


class Decision(StrEnum):
    APPROVED = "approved"
    REJECTED = "rejected"


class InvoiceStatus(StrEnum):
    MATCHED = "matched"
    MISMATCHED = "mismatched"


class MismatchType(StrEnum):
    SUPPLIER = "supplier"
    QUANTITY = "quantity"
    UNIT_PRICE = "unit_price"
    TOTAL = "total"
    DUPLICATE_NUMBER = "duplicate_number"
