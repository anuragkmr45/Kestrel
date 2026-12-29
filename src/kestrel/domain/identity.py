"""An active subject, mapped by the local identity boundary. No transport secret."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True, slots=True)
class Principal:
    tenant_id: UUID
    principal_id: UUID
    role: str
    scope_ref: str
    policy_revision: str
    expires_at: datetime
    grants: frozenset[str] = frozenset()

    def allows(self, action: str) -> bool:
        return action in self.grants
