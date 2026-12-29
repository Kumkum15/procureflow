from pydantic import BaseModel

from app.models import Budget


class BudgetOut(BaseModel):
    id: int
    department: str
    fiscal_year: int
    total_paise: int
    reserved_paise: int
    available_paise: int

    @classmethod
    def from_model(cls, budget: Budget) -> "BudgetOut":
        return cls(
            id=budget.id,
            department=budget.department.name,
            fiscal_year=budget.fiscal_year,
            total_paise=budget.total_paise,
            reserved_paise=budget.reserved_paise,
            available_paise=budget.total_paise - budget.reserved_paise,
        )
