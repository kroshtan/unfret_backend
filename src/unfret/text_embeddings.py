"""
Text embeddings computed locally: a small multilingual sentence-embedding model run in-process on the CPU.

The fallback for the review check's title/review similarity (:mod:`unfret.graph.skills.reviews`) when no remote
embeddings endpoint should be used (``UNFRET_EMBEDDING_PROVIDER=local``). The model is multilingual-e5-small
(intfloat/multilingual-e5-small, MIT), exported to ONNX and int8-quantised by Xenova, pinned by SHA-256 like the
image model (:mod:`unfret.image_index`): ``python -m unfret.text_embeddings <path>`` downloads it and its tokenizer
(about 135 MB). No review or title leaves the server for it; vectors live only for the call.
"""

import asyncio
import hashlib
import threading
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np
from langchain_core.embeddings import Embeddings

from unfret.config import settings

MODEL_NAME = "multilingual-e5-small"
_REVISION = "https://huggingface.co/Xenova/multilingual-e5-small/resolve/761b726dd34fb83930e26aab4e9ac3899aa1fa78"
MODEL_URL = f"{_REVISION}/onnx/model_int8.onnx"
MODEL_SHA256 = "4d24e2bc01a447951524466ef533e52944bf48509e6552810bcee1a2711cb02c"
TOKENIZER_URL = f"{_REVISION}/tokenizer.json"
TOKENIZER_SHA256 = "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"
EMBEDDING_DIM = 384
# E5 is trained with a prefix; "query: " on both sides for a symmetric comparison (the model card's advice).
_PREFIX = "query: "
_MAX_TOKENS = 256  # the callers cut texts to a few hundred characters; this only bounds the odd long one


def tokenizer_path(model_path: Path) -> Path:
    """
    Where the tokenizer sits: next to the model, ``<model stem>.tokenizer.json``.

    :param model_path: The ONNX file.
    :return: The tokenizer's path.
    """
    return model_path.with_name(f"{model_path.stem}.tokenizer.json")


class LocalEmbeddings(Embeddings):
    """The text embedding model, loaded once per process on first use."""

    def __init__(self, path: Path) -> None:
        """
        Use the model at ``path`` and its tokenizer next to it (both loaded lazily).

        :param path: The ONNX file.
        """
        self.path = path
        self._session: Any = None
        self._tokenizer: Any = None
        self._lock = threading.Lock()

    def available(self) -> bool:
        """
        Whether the model and its tokenizer are there.

        :return: ``True`` if they can be loaded.
        """
        return self.path.is_file() and tokenizer_path(self.path).is_file()

    def _load(self) -> None:
        import onnxruntime as ort  # noqa: PLC0415 - heavy; only processes that embed text load it
        from tokenizers import Tokenizer  # noqa: PLC0415

        if not self.available():
            raise FileNotFoundError(f"no text embedding model at {self.path} (python -m unfret.text_embeddings)")
        tokenizer = Tokenizer.from_file(str(tokenizer_path(self.path)))
        tokenizer.enable_truncation(_MAX_TOKENS)
        options = ort.SessionOptions()
        options.intra_op_num_threads = settings.text_model_threads
        options.inter_op_num_threads = 1
        self._session = ort.InferenceSession(str(self.path), options, providers=["CPUExecutionProvider"])
        self._tokenizer = tokenizer

    def _embed(self, texts: list[str]) -> np.ndarray:
        with self._lock:
            if self._session is None:
                self._load()
            # One text per run: the int8 model quantises its activations per run, so a batch (and its padding)
            # would make a text's vector depend on the texts next to it.
            out = []
            for text in texts:
                encoded = self._tokenizer.encode(_PREFIX + text)
                ids = np.array([encoded.ids], dtype=np.int64)
                mask = np.array([encoded.attention_mask], dtype=np.int64)
                hidden = self._session.run(
                    None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
                )[0]
                pooled = hidden[0].mean(axis=0)
                out.append(pooled / max(float(np.linalg.norm(pooled)), 1e-12))
        return np.array(out) if out else np.zeros((0, EMBEDDING_DIM), dtype=np.float32)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """
        Embed texts: mean-pooled, L2-normalised.

        :param texts: The texts.
        :return: One unit vector per text.
        """
        return [[float(x) for x in row] for row in self._embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        """
        Embed one text.

        :param text: The text.
        :return: Its unit vector.
        """
        return self.embed_documents([text])[0]

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        """
        Embed texts in a worker thread, so the CPU work doesn't hold up the event loop.

        :param texts: The texts.
        :return: One unit vector per text.
        """
        return await asyncio.to_thread(self.embed_documents, texts)


_local: LocalEmbeddings | None = None


def local_embeddings() -> LocalEmbeddings:
    """
    The process-wide local model for ``UNFRET_TEXT_MODEL_PATH``.

    :return: The model (possibly without its files: check :meth:`LocalEmbeddings.available`).
    """
    global _local  # noqa: PLW0603 - one model per process
    if _local is None or _local.path != Path(settings.text_model_path):
        _local = LocalEmbeddings(Path(settings.text_model_path))
    return _local


def _fetch(url: str, sha256: str, path: Path) -> None:
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == sha256:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=300) as response:  # noqa: S310 - a pinned https URL
        data = response.read()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError(f"{path.name} download doesn't match its pinned SHA-256")
    tmp = path.with_suffix(".part")
    tmp.write_bytes(data)
    tmp.replace(path)


def ensure_model(path: Path) -> Path:
    """
    Download the pinned model to ``path`` and its tokenizer next to it unless they are there, verifying SHA-256s.

    :param path: Where the model goes.
    :return: The path.
    """
    _fetch(MODEL_URL, MODEL_SHA256, path)
    _fetch(TOKENIZER_URL, TOKENIZER_SHA256, tokenizer_path(path))
    return path


if __name__ == "__main__":
    import sys

    print(ensure_model(Path(sys.argv[1] if len(sys.argv) > 1 else settings.text_model_path)))  # noqa: T201
