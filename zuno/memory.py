import json
import math
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Optional

from .models import MemoryEntry


class MemorySystem:
    def __init__(self, memory_path: str = None):
        self.path = Path(memory_path or os.getenv("MEMORY_PATH", "memory"))
        self.investigations: dict[str, MemoryEntry] = {}
        self.patterns: dict[str, MemoryEntry] = {}
        self.knowledge: dict[str, MemoryEntry] = {}
        self._idf_cache: dict[str, float] = {}
        self._doc_count = 0

    def load_all(self):
        self.investigations = self._load_type("investigations")
        self.patterns = self._load_type("patterns")
        self.knowledge = self._load_type("knowledge")
        self._build_idf_index()

    def _load_type(self, type_name: str) -> dict[str, MemoryEntry]:
        entries = {}
        folder = self.path / type_name
        if not folder.exists():
            folder.mkdir(parents=True, exist_ok=True)
            return entries
        for file in folder.glob("*.json"):
            try:
                data = json.loads(file.read_text())
                entry = MemoryEntry(
                    key=data.get("key", file.stem),
                    type=type_name,
                    content=data.get("content", data),
                    created_at=data.get("created_at", ""),
                    updated_at=data.get("updated_at", ""),
                    tags=data.get("tags", [])
                )
                entries[entry.key] = entry
            except (json.JSONDecodeError, KeyError):
                continue
        return entries

    def _build_idf_index(self):
        all_entries = list(self.investigations.values()) + list(self.patterns.values()) + list(self.knowledge.values())
        self._doc_count = len(all_entries)
        if self._doc_count == 0:
            return

        doc_freq: Counter = Counter()
        for entry in all_entries:
            terms = set(self._tokenize(self._entry_text(entry)))
            for term in terms:
                doc_freq[term] += 1

        self._idf_cache = {
            term: math.log((1 + self._doc_count) / (1 + freq)) + 1
            for term, freq in doc_freq.items()
        }

    def _tokenize(self, text: str) -> list[str]:
        text = text.lower()
        text = re.sub(r'[^a-z0-9\-_.]', ' ', text)
        return [t for t in text.split() if len(t) > 1]

    def _entry_text(self, entry: MemoryEntry) -> str:
        return (
            entry.key + " "
            + " ".join(entry.tags) + " "
            + json.dumps(entry.content, default=str)
        )

    def search(self, query: str, type_filter: Optional[str] = None) -> list[dict]:
        query_terms = self._tokenize(query)
        if not query_terms:
            return []

        results = []
        sources = []
        if type_filter in (None, "investigations"):
            sources.append(self.investigations)
        if type_filter in (None, "patterns"):
            sources.append(self.patterns)
        if type_filter in (None, "knowledge"):
            sources.append(self.knowledge)

        for source in sources:
            for key, entry in source.items():
                score = self._score_entry(query_terms, entry)
                if score > 0:
                    results.append({
                        "key": entry.key,
                        "type": entry.type,
                        "content": entry.content,
                        "tags": entry.tags,
                        "score": round(score, 3),
                        "created_at": entry.created_at,
                    })

        results.sort(key=lambda x: x["score"], reverse=True)
        return results[:5]

    def _score_entry(self, query_terms: list[str], entry: MemoryEntry) -> float:
        entry_text = self._entry_text(entry)
        entry_tokens = self._tokenize(entry_text)
        if not entry_tokens:
            return 0

        entry_tf = Counter(entry_tokens)
        max_tf = max(entry_tf.values())
        score = 0.0

        for term in query_terms:
            tf = entry_tf.get(term, 0)
            if tf == 0:
                for entry_term in entry_tf:
                    if term in entry_term or entry_term in term:
                        tf = entry_tf[entry_term] * 0.5
                        break
            if tf > 0:
                normalized_tf = 0.5 + 0.5 * (tf / max_tf)
                idf = self._idf_cache.get(term, math.log(self._doc_count + 1))
                score += normalized_tf * idf

        # Boost exact key matches
        key_lower = entry.key.lower()
        for term in query_terms:
            if term in key_lower:
                score *= 1.5

        # Boost tag matches
        tags_lower = " ".join(entry.tags).lower()
        for term in query_terms:
            if term in tags_lower:
                score *= 1.3

        # Slight recency boost
        if entry.updated_at or entry.created_at:
            try:
                ts = datetime.fromisoformat(entry.updated_at or entry.created_at)
                days_old = (datetime.now() - ts).days
                recency_factor = max(0.8, 1.0 - (days_old / 365) * 0.2)
                score *= recency_factor
            except (ValueError, TypeError):
                pass

        return score

    def save(self, key: str, type_name: str, content: dict, tags: list[str] = None):
        now = datetime.now().isoformat()
        entry = MemoryEntry(
            key=key,
            type=type_name,
            content=content,
            created_at=now,
            updated_at=now,
            tags=tags or []
        )

        folder = self.path / type_name
        folder.mkdir(parents=True, exist_ok=True)

        safe_key = key.replace("/", "_").replace(" ", "_")
        file_path = folder / f"{safe_key}.json"
        file_path.write_text(json.dumps({
            "key": entry.key,
            "type": entry.type,
            "content": entry.content,
            "created_at": entry.created_at,
            "updated_at": entry.updated_at,
            "tags": entry.tags
        }, indent=2, default=str))

        store = getattr(self, type_name, None)
        if store is not None:
            store[key] = entry

        self._build_idf_index()
        return True

    def get_context_for_prompt(self, query: str) -> str:
        results = self.search(query)
        corrections = self._get_recent_corrections()

        parts = []
        if corrections:
            parts.append("=== Past Corrections (learn from these) ===")
            for c in corrections:
                content = c.get("content", {})
                parts.append(f"- Query: {content.get('query', '?')[:80]} → Correction: {content.get('correction', '?')[:120]}")

        if results:
            parts.append("=== Related Past Findings ===")
            for r in results[:3]:
                content_str = json.dumps(r["content"], default=str)
                if len(content_str) > 400:
                    content_str = content_str[:400] + "..."
                parts.append(f"[{r['type'].upper()}] {r['key']} (score: {r['score']}): {content_str}")

        if not parts:
            return "No relevant past investigations or patterns found."
        return "\n".join(parts)

    def _get_recent_corrections(self, limit: int = 3) -> list[dict]:
        corrections = []
        for entry in self.knowledge.values():
            if isinstance(entry.content, dict) and entry.content.get("type") == "correction":
                corrections.append({
                    "content": entry.content,
                    "date": entry.updated_at or entry.created_at,
                })
        corrections.sort(key=lambda x: x.get("date", ""), reverse=True)
        return corrections[:limit]

    def get_recent(self, limit: int = 5) -> list[dict]:
        all_entries = (
            list(self.investigations.values())
            + list(self.patterns.values())
            + list(self.knowledge.values())
        )
        all_entries.sort(
            key=lambda e: e.updated_at or e.created_at or "",
            reverse=True
        )
        return [
            {"key": e.key, "type": e.type, "tags": e.tags, "date": e.updated_at or e.created_at}
            for e in all_entries[:limit]
        ]

    def total_entries(self) -> int:
        return len(self.investigations) + len(self.patterns) + len(self.knowledge)
