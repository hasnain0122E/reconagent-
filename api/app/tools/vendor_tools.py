"""Read-only vendor lookup."""

from typing import Any

from sqlalchemy import select

from app.domain.vendors import name_score, tax_key
from app.models import Vendor
from app.models.enums import Role
from app.tools.context import ToolContext

MAX_CANDIDATES = 5


async def get_vendor_candidates(
    context: ToolContext, name: str | None = None, tax_id: str | None = None
) -> list[dict[str, Any]]:
    """The 5 most similar vendors with a score from 0 to 100. The code, not the AI, picks one."""
    await context.authorize(
        "get_vendor_candidates",
        {"name": name, "tax_id": tax_id},
        Role.CLERK,
        Role.APPROVER,
        Role.MANAGER,
    )
    wanted = tax_key(tax_id)

    def score(vendor: Vendor) -> float:
        if wanted and tax_key(vendor.tax_id) == wanted:
            return 100.0
        return round(name_score(name, vendor.name), 1) if name else 0.0

    vendors = await context.session.scalars(select(Vendor))
    ranked = sorted(((score(v), v) for v in vendors), key=lambda pair: (-pair[0], pair[1].name))
    result = [
        {"name": vendor.name, "tax_id": vendor.tax_id, "status": vendor.status, "score": points}
        for points, vendor in ranked[:MAX_CANDIDATES]
        if points > 0
    ]
    context.results.append(result)
    return result
