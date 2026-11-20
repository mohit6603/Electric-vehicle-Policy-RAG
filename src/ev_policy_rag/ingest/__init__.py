"""PDF ingestion: load pages, link related pages, split into chunks, check and save."""
from .pipeline import run_ingestion

__all__ = ['run_ingestion']
