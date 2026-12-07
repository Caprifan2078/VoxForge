"""Pure planning model for a future supported driver/INF integration.

No registry, endpoint access, installation, or privileges. A snapshot is supplied
by the caller. Legacy single-effect chains are deliberately not migrated.
"""
from dataclasses import dataclass, replace
from uuid import UUID

VOX = "{9A2B8541-1637-47D3-9642-27139C438EC2}"

def key(value):
    if not isinstance(value, str) or len(value) not in (36, 38):
        raise ValueError("Invalid effect CLSID")
    if len(value) == 38 and not (value.startswith("{") and value.endswith("}")):
        raise ValueError("Invalid effect CLSID")
    return UUID(value)

@dataclass(frozen=True)
class Snapshot:
    endpoint: str
    direction: str
    composite_supported: bool
    effects_disabled: bool
    legacy: str | None
    composite: tuple[str, ...] | None

    def validate(self):
        if not isinstance(self.endpoint, str) or not self.endpoint.strip() or len(self.endpoint) > 1024:
            raise ValueError("Invalid endpoint identity")
        if self.direction != "capture":
            raise ValueError("Only capture endpoints supported")
        if type(self.composite_supported) is not bool or type(self.effects_disabled) is not bool:
            raise ValueError("Invalid capabilities")
        if self.legacy is not None:
            key(self.legacy)
        if self.composite is not None:
            if type(self.composite) is not tuple or len(self.composite) > 64:
                raise ValueError("Invalid composite list")
            ids = [key(v) for v in self.composite]
            if len(set(ids)) != len(ids):
                raise ValueError("Duplicate effects")
        return self

@dataclass(frozen=True)
class Plan:
    before: Snapshot
    after: Snapshot

    def apply_to(self, current):
        # Only a pure comparison, not a transactional OS operation.
        current.validate()
        if current != self.before:
            raise ValueError("Endpoint changed: recompute plan")
        return self.after

    def rollback_from(self, current):
        current.validate()
        if current != self.after:
            raise ValueError("Endpoint changed: refuse destructive rollback")
        return self.before

def plan_add(before):
    before.validate()
    if not before.composite_supported or before.effects_disabled:
        raise ValueError("Composite effects unavailable or disabled")
    if before.legacy is not None:
        raise ValueError("Legacy stream effect present; manual compatibility review required")
    old = before.composite or ()
    if any(key(v) == key(VOX) for v in old):
        return Plan(before, before)
    if len(old) == 64:
        raise ValueError("Chain capacity exceeded")
    return Plan(before, replace(before, composite=old + (VOX,)))
