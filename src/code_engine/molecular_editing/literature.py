"""Compatibility API for the explicitly paper-specific first-trial profile.

The O-insertion adapter is not generic. New workflows use declarative source
selectors in incremental.py; archived receipts and first-trial artifacts remain.
"""
from .profiles.oxygen_insertion import literature_inventory, reconcile_inventory
__all__ = ['literature_inventory', 'reconcile_inventory']
