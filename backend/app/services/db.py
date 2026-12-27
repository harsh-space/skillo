"""
Skillo AI v3 — Read-Only In-Memory Taxonomy Store
==================================================

Loads the curated skills, roles, prerequisites, and resources catalogs
directly from JSON seed files at startup. Completely stateless: no external
database, no Firebase, no server-side user or roadmap persistence.
All learner roadmaps and progress are persisted locally in the user's browser.
"""

import json
import logging
import os
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(APP_DIR, "data")

_TAXONOMY_COLLECTIONS = ("skills", "roles", "prerequisites", "resources")


class TaxonomyStore:
    """Read-only in-memory store backed strictly by seed_*.json files."""

    def __init__(self) -> None:
        self._data: Dict[str, Dict[str, Any]] = {col: {} for col in _TAXONOMY_COLLECTIONS}
        self._loaded: bool = False
        self.load()

    def load(self) -> None:
        """Load curated seed collections into memory."""
        try:
            skills_file = os.path.join(DATA_DIR, "seed_skills.json")
            if os.path.exists(skills_file):
                with open(skills_file, "r", encoding="utf-8") as f:
                    skills = json.load(f)
                    self._data["skills"] = {s["skill_id"]: s for s in skills}

            roles_file = os.path.join(DATA_DIR, "seed_roles.json")
            if os.path.exists(roles_file):
                with open(roles_file, "r", encoding="utf-8") as f:
                    roles = json.load(f)
                    self._data["roles"] = {r["role_id"]: r for r in roles}

            prereqs_file = os.path.join(DATA_DIR, "seed_prerequisites.json")
            if os.path.exists(prereqs_file):
                with open(prereqs_file, "r", encoding="utf-8") as f:
                    prereqs = json.load(f)
                    self._data["prerequisites"] = {
                        f"edge_{p['from_skill_id']}_{p['to_skill_id']}": p for p in prereqs
                    }

            res_file = os.path.join(DATA_DIR, "seed_resources.json")
            if os.path.exists(res_file):
                with open(res_file, "r", encoding="utf-8") as f:
                    resources = json.load(f)
                    self._data["resources"] = {r["resource_id"]: r for r in resources}

            self._loaded = all(len(self._data[col]) > 0 for col in _TAXONOMY_COLLECTIONS)
            logger.info(
                "[TaxonomyStore] Loaded %d skills, %d roles, %d prerequisites, %d resources.",
                len(self._data["skills"]),
                len(self._data["roles"]),
                len(self._data["prerequisites"]),
                len(self._data["resources"]),
            )
        except Exception as exc:
            logger.error("[TaxonomyStore] Failed to load seed files: %s", exc)
            self._loaded = False

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def counts(self) -> Dict[str, int]:
        return {col: len(self._data.get(col, {})) for col in _TAXONOMY_COLLECTIONS}

    def get_document(self, collection: str, doc_id: str) -> Optional[Dict[str, Any]]:
        return self._data.get(collection, {}).get(doc_id)

    def list_documents(self, collection: str) -> List[Dict[str, Any]]:
        return list(self._data.get(collection, {}).values())

    def query_documents(self, collection: str, field: str, value: Any) -> List[Dict[str, Any]]:
        return [d for d in self._data.get(collection, {}).values() if d.get(field) == value]

    # Backward-compatible no-op alias for legacy callers during v3 transition
    def _load_local_db(self) -> None:
        if not self._loaded:
            self.load()


# Global read-only singleton instance
db = TaxonomyStore()
