"""Stable, in-memory assignment persistence for the Phase 2 vertical slice."""

from __future__ import annotations

import hashlib
import hmac
from math import isfinite
from uuid import UUID

from .models import Assignment


def derive_assignment_key(salt: bytes, workspace_id: UUID, experiment_id: UUID) -> bytes:
    """Separate assignment HMAC namespaces across workspaces and experiments."""
    namespace = b"experimentlift:assignment:v1:" + workspace_id.bytes + experiment_id.bytes
    return hmac.new(salt, namespace, hashlib.sha256).digest()


def choose_variant(salt: bytes, experiment_key: str, revision: int,
                   participant_id: str, allocation: dict[str, float]) -> str:
    """Select an arm reproducibly from a revision-scoped HMAC bucket."""
    digest = hmac.new(
        salt, f"{experiment_key}:{revision}:{participant_id}".encode("utf-8"),
        hashlib.sha256,
    ).digest()
    bucket = int.from_bytes(digest[:8], "big") / 2**64
    return "control" if bucket < allocation["control"] else "treatment"


class AssignmentStore:
    """Persists first assignment in process; a later database store replaces this."""

    def __init__(
        self,
        experiment_key: str,
        salt: str,
        allocation: dict[str, float] | None = None,
        revision: int = 1,
    ) -> None:
        if not experiment_key:
            raise ValueError("experiment_key is required")
        if not salt:
            raise ValueError("salt is required")
        if revision < 1:
            raise ValueError("revision must be at least 1")
        self.experiment_key = experiment_key
        self.revision = revision
        self._salt = salt.encode("utf-8")
        self.allocation = (
            {"control": 0.5, "treatment": 0.5}
            if allocation is None
            else dict(allocation)
        )
        if set(self.allocation) != {"control", "treatment"}:
            raise ValueError("Allocation requires exactly control and treatment arms")
        if any(not isfinite(value) for value in self.allocation.values()):
            raise ValueError("Allocation values must be finite")
        if any(value <= 0 for value in self.allocation.values()):
            raise ValueError("Allocation values must be positive")
        if abs(sum(self.allocation.values()) - 1.0) > 1e-12:
            raise ValueError("Allocation must sum to 1.0")
        self._assignments: dict[str, Assignment] = {}

    @property
    def count(self) -> int:
        return len(self._assignments)

    @property
    def salt_hash(self) -> str:
        return hashlib.sha256(self._salt).hexdigest()

    def assign(self, participant_id: str) -> Assignment:
        """Return the persisted first assignment; never re-randomize."""
        if participant_id in self._assignments:
            return self._assignments[participant_id]

        variant = choose_variant(
            self._salt, self.experiment_key, self.revision, participant_id,
            self.allocation,
        )
        assignment_digest = hmac.new(
            self._salt,
            (
                f"assignment:{self.experiment_key}:{self.revision}:{participant_id}"
            ).encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        assignment = Assignment(
            experiment_key=self.experiment_key,
            experiment_revision=self.revision,
            participant_id=participant_id,
            variant=variant,
            assignment_id=assignment_digest,
        )
        self._assignments[participant_id] = assignment
        return assignment
