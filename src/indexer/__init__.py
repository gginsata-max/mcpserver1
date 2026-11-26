"""6-layer generic incremental code indexer."""

from src.indexer.engine import sync_project
from src.indexer.linker import topic_matches

__all__ = ["sync_project", "topic_matches"]
