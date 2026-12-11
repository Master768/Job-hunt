"""Step 4: Semantic matcher using sentence-transformers embeddings."""

from collections.abc import Callable

import numpy as np

from jobpilot.core.schemas import ResumeDocument, SemanticMatch


class SemanticMatcher:
    """Finds the best-matching resume bullet for each JD requirement via cosine similarity."""

    def __init__(
        self,
        model_name: str = "all-MiniLM-L6-v2",
        embed_fn: Callable[[list[str]], np.ndarray] | None = None,
    ) -> None:
        self.model_name = model_name
        self._embed_fn = embed_fn
        self._model = None

    def _encode(self, texts: list[str]) -> np.ndarray:
        if self._embed_fn is not None:
            vecs = np.asarray(self._embed_fn(texts), dtype=float)
        else:
            if self._model is None:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(self.model_name)
            vecs = np.asarray(self._model.encode(texts, normalize_embeddings=True), dtype=float)

        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1.0, norms)
        return vecs / norms

    def match_requirements(
        self, requirements: list[str], resume: ResumeDocument
    ) -> list[SemanticMatch]:
        if not requirements:
            return []
        if not resume.bullets:
            return [
                SemanticMatch(requirement=req, similarity=0.0) for req in requirements
            ]

        bullet_texts = [b.text for b in resume.bullets]
        req_vecs = self._encode(requirements)
        bullet_vecs = self._encode(bullet_texts)
        sim_matrix = req_vecs @ bullet_vecs.T

        results: list[SemanticMatch] = []
        for i, req in enumerate(requirements):
            best_idx = int(np.argmax(sim_matrix[i]))
            raw_sim = float(sim_matrix[i, best_idx])
            clamped_sim = max(0.0, min(1.0, raw_sim))
            best_bullet = resume.bullets[best_idx]
            results.append(
                SemanticMatch(
                    requirement=req,
                    best_bullet_id=best_bullet.id,
                    best_bullet_text=best_bullet.text,
                    similarity=round(clamped_sim, 4),
                )
            )
        return results
