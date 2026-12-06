"""Exact offline identities from an explicitly selected, immutable resource.

The resource is input to scientific-policy binding, not an authority issuer.
Loading it never guesses aliases, consults mutable caches or performs IO to a
registry.  Its pin must be authenticated by the caller's policy binding.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .storage import digest, file_hash


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class IdentityAuthority(_Strict):
    registry: str = Field(min_length=1)
    record_id: str = Field(min_length=1)
    source_uri: str = Field(min_length=1)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ScientificIdentityEntry(_Strict):
    kind: Literal["entity", "endpoint", "model_system", "assay"]
    raw_mentions: list[str] = Field(min_length=1)
    canonical_id: str = Field(min_length=1)
    canonical_name: str = Field(min_length=1)
    entity_type: str = Field(min_length=1)
    authority: IdentityAuthority
    measurement_dimension: str | None = None

    @model_validator(mode="after")
    def validate_identity(self):
        if self.canonical_id.startswith(("RUN:", "LOCAL:")):
            raise ValueError("fallback_identity_not_scientific_authority")
        if any(not raw or raw != raw.strip() for raw in self.raw_mentions):
            raise ValueError("identity_alias_must_be_explicit_nonempty_literal")
        if len(set(self.raw_mentions)) != len(self.raw_mentions):
            raise ValueError("duplicate_identity_alias")
        if self.kind == "endpoint":
            from code_engine.schemas.fulltext_observation import MEASUREMENT_DIMENSIONS
            if self.measurement_dimension not in set(MEASUREMENT_DIMENSIONS) - {"unknown"}:
                raise ValueError("endpoint_requires_controlled_dimension")
        elif self.measurement_dimension is not None:
            raise ValueError("assay_or_entity_cannot_define_endpoint_dimension")
        return self


class ScientificIdentityResource(_Strict):
    schema_version: Literal["scientific_identity_resource_v1"]
    resource_id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    entries: list[ScientificIdentityEntry]

    @model_validator(mode="after")
    def unambiguous_aliases(self):
        seen = set()
        for entry in self.entries:
            for raw in entry.raw_mentions:
                key = (entry.kind, raw)
                if key in seen:
                    raise ValueError("ambiguous_scientific_identity_alias")
                seen.add(key)
        # A canonical endpoint cannot silently merge viability, proliferation,
        # apoptosis etc., even when they are measured with the same assay.
        dimensions = {}
        for entry in self.entries:
            if entry.kind == "endpoint":
                previous = dimensions.setdefault(entry.canonical_id, entry.measurement_dimension)
                if previous != entry.measurement_dimension:
                    raise ValueError("endpoint_identity_dimension_collision")
        return self


def load_identity_resource(pin):
    """Return a validated copy and its exact pin, or an empty offline registry."""
    if pin is None:
        return None, None
    if not isinstance(pin, dict) or set(pin) != {"path", "sha256"}:
        raise ValueError("scientific_identity_resource_requires_exact_pin")
    path = Path(pin["path"])
    if not path.is_absolute() or file_hash(path) != pin["sha256"]:
        raise ValueError("scientific_identity_resource_hash_drift")
    resource = ScientificIdentityResource.model_validate_json(path.read_bytes())
    return resource, {"path": str(path), "sha256": pin["sha256"]}


def validate_identity_resources(pin):
    """Policy-binding hook; return the validated manifest without changing it."""
    resource, _ = load_identity_resource(pin)
    return resource


def resolve_scientific_identity(resource, raw, *, kind, source_binding, role,
                                measurement_dimension=None):
    """Exact aliases only. Missing/unsupported identities become scoped tasks."""
    matches = [] if resource is None else [entry for entry in resource.entries
        if entry.kind == kind and raw in entry.raw_mentions]
    reason = "identity_resource_not_configured" if resource is None else "exact_identity_not_mapped"
    if len(matches) == 1:
        entry = matches[0]
        if kind != "endpoint" or measurement_dimension == entry.measurement_dimension:
            return {"status": "resolved", **entry.model_dump(mode="json")}, None
        reason = "endpoint_dimension_mismatch"
    task = {"schema_version": "scientific_identity_resolution_task_v1", "role": role,
            "kind": kind, "raw_mention": raw, "measurement_dimension": measurement_dimension,
            "source_binding": source_binding, "reason": reason,
            "requested_action": "supply_explicit_pinned_authoritative_mapping",
            "cross_publication_reuse_authorized": False}
    task["identity"] = digest(task)
    return {"status": "unresolved", "raw_mention": raw, "reason": reason}, task
