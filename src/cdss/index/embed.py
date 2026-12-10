"""MedCPT encoders. Article encoder for indexing, query encoder at question time."""

from __future__ import annotations

from functools import cached_property

import numpy as np

_ARTICLE = "ncbi/MedCPT-Article-Encoder"
_QUERY = "ncbi/MedCPT-Query-Encoder"


class MedCPT:
    def __init__(self) -> None:
        import torch

        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

    def _load(self, model_id: str):
        from transformers import AutoModel, AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(model_id)
        model = AutoModel.from_pretrained(model_id).to(self.device).eval()
        return model, tokenizer

    @cached_property
    def _article_encoder(self):
        return self._load(_ARTICLE)

    @cached_property
    def _query_encoder(self):
        return self._load(_QUERY)

    def _cls(self, model, tokenizer, batch, max_length: int) -> np.ndarray:
        encoded = tokenizer(
            batch,
            truncation=True,
            padding=True,
            return_tensors="pt",
            max_length=max_length,
        )
        encoded = {key: value.to(self.device) for key, value in encoded.items()}
        with self.torch.no_grad():
            hidden = model(**encoded).last_hidden_state[:, 0, :]
        return hidden.detach().cpu().numpy().astype("float32")

    def encode_articles(self, pairs: list[list[str]], batch_size: int = 8) -> np.ndarray:
        if not pairs:
            return np.zeros((0, 768), dtype="float32")
        model, tokenizer = self._article_encoder
        parts: list[np.ndarray] = []
        for start in range(0, len(pairs), batch_size):
            parts.append(self._cls(model, tokenizer, pairs[start : start + batch_size], 512))
        return np.vstack(parts)

    def encode_query(self, text: str) -> np.ndarray:
        model, tokenizer = self._query_encoder
        return self._cls(model, tokenizer, [text], 64)
