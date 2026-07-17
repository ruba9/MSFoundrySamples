"""Multilingual (English + Arabic) knowledge base with vector search.

Embeddings are produced by the Azure OpenAI text-embedding-3-small deployment.
The index is cached to disk so repeated startups are fast.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
from openai import AzureOpenAI

from . import config

KB_DIR = Path(__file__).resolve().parent.parent / "kb"
ARTICLES_PATH = KB_DIR / "articles.json"
CACHE_PATH = KB_DIR / "index_cache.npz"


class KnowledgeBase:
    def __init__(self) -> None:
        self.articles: list[dict] = []
        self.matrix: np.ndarray | None = None
        self._client: AzureOpenAI | None = None

    # -- embedding client -------------------------------------------------
    def _embed_client(self) -> AzureOpenAI:
        if self._client is None:
            self._client = AzureOpenAI(
                azure_endpoint=config.AZURE_OPENAI_ENDPOINT,
                azure_ad_token_provider=config.get_token_provider(),
                api_version=config.AZURE_OPENAI_API_VERSION,
            )
        return self._client

    def _embed(self, texts: list[str]) -> np.ndarray:
        resp = self._embed_client().embeddings.create(
            model=config.EMBEDDING_DEPLOYMENT, input=texts
        )
        vecs = np.array([d.embedding for d in resp.data], dtype=np.float32)
        # normalise for cosine similarity via dot product
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return vecs / norms

    @staticmethod
    def _doc_text(a: dict) -> str:
        return f"{a['title']}\n{a['problem']}\n{a['solution']}\n{' '.join(a.get('tags', []))}"

    # -- build / load -----------------------------------------------------
    def load(self) -> None:
        self.articles = json.loads(ARTICLES_PATH.read_text(encoding="utf-8"))
        ids = [a["id"] for a in self.articles]

        if CACHE_PATH.exists():
            cached = np.load(CACHE_PATH, allow_pickle=True)
            if list(cached["ids"]) == ids:
                self.matrix = cached["matrix"].astype(np.float32)
                return

        self.matrix = self._embed([self._doc_text(a) for a in self.articles])
        np.savez(CACHE_PATH, ids=np.array(ids), matrix=self.matrix)

    # -- search -----------------------------------------------------------
    def search(self, query: str, lang: str | None = None, top_k: int = 3) -> list[dict]:
        if self.matrix is None:
            self.load()
        q = self._embed([query])[0]
        scores = self.matrix @ q  # cosine similarity (both normalised)

        ranked = sorted(
            range(len(self.articles)), key=lambda i: float(scores[i]), reverse=True
        )
        results: list[dict] = []
        for i in ranked:
            a = self.articles[i]
            if lang and a["lang"] != lang:
                continue
            results.append(
                {
                    "id": a["id"],
                    "lang": a["lang"],
                    "category": a["category"],
                    "title": a["title"],
                    "solution": a["solution"],
                    "score": round(float(scores[i]), 4),
                }
            )
            if len(results) >= top_k:
                break
        # If a language filter removed everything, fall back to language-agnostic.
        if not results and lang:
            return self.search(query, lang=None, top_k=top_k)
        return results


kb = KnowledgeBase()
