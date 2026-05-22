"""Scraping integrations that render JS-heavy pages for the research pipeline.

The raw-HTTP research extractor (``eva_api.research.extractor``) can't read sites that
build their event listings client-side (luganoeventi.ch, LAC, ...). Apify *actors* render
the JS server-side and return clean text/markdown, which we then feed to the SAME LLM
extraction step. This package is the Apify boundary; nothing here fabricates events — it
only fetches page text for the existing extract-never-fabricate logic.

COST: the Apify account is on the FREE plan. Apify-backed fetching is gated behind
``settings.apify_research_enabled`` and is intended for on-demand/batch ingestion
(``scripts/ingest_research.py``), never per-request.
"""

from __future__ import annotations

from eva_api.scraping.apify import ApifyClient, fetch_page_text

__all__ = ["ApifyClient", "fetch_page_text"]
