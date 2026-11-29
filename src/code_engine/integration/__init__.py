"""Non-invasive integration contracts between System A and downstream consumers."""

from .atlas_handoff import HANDOFF_SCHEMA_VERSION, HandoffError, publish_atlas_handoff, validate_handoff
def publish_completed_scientific_run(*args, **kwargs):
    """Load the publication service only when requested, avoiding adapter cycles."""
    from .atlas_publish import publish_completed_scientific_run as publish
    return publish(*args, **kwargs)

__all__ = ["HANDOFF_SCHEMA_VERSION", "HandoffError", "publish_atlas_handoff", "publish_completed_scientific_run", "validate_handoff"]
