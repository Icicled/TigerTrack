"""Build a persistent vector index with resumable checkpoints and rate-limit retries."""
import argparse
import hashlib
import json
import math
import re
import sys
import time
from pathlib import Path
import numpy as np
from .config import CHUNKS_FILE, INDEX_FILE, EMBEDDING_MODEL, DIMENSIONS
from .embeddings import embed, normalize


def _save(path, vectors, metadata, *, compressed=False):
    """Replace the destination only after a complete successful write."""
    temp = path.with_name(path.name + '.tmp')
    try:
        with temp.open('wb') as file:
            writer = np.savez_compressed if compressed else np.savez
            writer(file, vectors=vectors,
                   metadata=json.dumps(metadata, ensure_ascii=False))
            file.flush()
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _rate_limit_delay(error):
    """Return a retry hint (seconds) for a retryable 429, or None.

    LangChain wraps Google's API error; inspect the exception chain and
    Google's RetryInfo as rendered in the error text. Daily/zero quotas
    are not solved by waiting a minute.
    """
    seen = set()
    messages = []
    is_429 = False
    current = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        messages.append(str(current))
        for attr in ('code', 'status_code'):
            if str(getattr(current, attr, '')) == '429':
                is_429 = True
        current = current.__cause__ or current.__context__
    message = ' '.join(messages)
    if re.search(r'\b429\b\s*(?:RESOURCE_EXHAUSTED|Too Many Requests)', message, re.I):
        is_429 = True
    if not is_429:
        return None
    if re.search(r'per[ _-]*day|daily|\bRPD\b|["\']?quotaValue["\']?\s*[:=]\s*["\']?0(?:["\']|\s|[,}]|$)|\blimit\s*:\s*0\b', message, re.I):
        return None
    hints = re.findall(r'(?:retry\s+in\s+|retryDelay["\']?\s*:\s*["\']?)(\d+(?:\.\d+)?)\s*s', message, re.I)
    return max((float(hint) for hint in hints), default=0.0)


def _embed_with_retry(embedder, texts, *, max_retries):
    for attempt in range(max_retries + 1):
        try:
            return embedder(texts, task='RETRIEVAL_DOCUMENT',
                            model=EMBEDDING_MODEL, dimensions=DIMENSIONS)
        except Exception as error:
            hint = _rate_limit_delay(error)
            if hint is None or attempt == max_retries:
                raise
            backoff = min(120, 15 * 2 ** min(attempt, 3))
            delay = max(backoff, math.ceil(hint) + 2)
            print(f'Rate limited (HTTP 429); retry {attempt + 1}/{max_retries} '
                  f'in {delay} seconds (same batch)', file=sys.stderr, flush=True)
            time.sleep(delay)


def build_index(chunks_path, index_path, batch_size=16, embedder=embed, *,
                resume=False, batch_delay=0.0, max_retries=8):
    if not 1 <= batch_size <= 100:
        raise ValueError('Batch size must be between 1 and 100')
    if not math.isfinite(batch_delay) or batch_delay < 0:
        raise ValueError('Batch delay must be finite and nonnegative')
    if type(max_retries) is not int or max_retries < 0:
        raise ValueError('Max retries must be a nonnegative integer')
    source_bytes = Path(chunks_path).read_bytes()
    source = json.loads(source_bytes.decode('utf-8-sig'))
    chunks = source['chunks']
    if not chunks:
        raise ValueError('No extracted chunks')
    path = Path(index_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.stem + '.partial.npz')
    identity = {'checkpoint_version': 1,
                'source_sha256': hashlib.sha256(source_bytes).hexdigest(),
                'model': EMBEDDING_MODEL, 'dimensions': DIMENSIONS,
                'total_chunks': len(chunks),
                'input_format': 'catalog_year | section\\ntext',
                'task': 'RETRIEVAL_DOCUMENT'}
    matrix = np.empty((len(chunks), DIMENSIONS), dtype=np.float32)
    completed = 0
    if resume and partial.exists():
        with np.load(partial, allow_pickle=False) as saved:
            saved_meta = json.loads(saved['metadata'].item())
            previous = saved['vectors']
        completed = saved_meta.get('completed')
        if (any(saved_meta.get(k) != v for k, v in identity.items())
                or type(completed) is not int or not 0 <= completed <= len(chunks)
                or previous.shape != (completed, DIMENSIONS)
                or not np.isfinite(previous).all()
                or not np.allclose(np.linalg.norm(previous, axis=1), 1, atol=1e-5)):
            raise ValueError(f'Incompatible checkpoint: {partial}. Move it aside before starting a new build.')
        matrix[:completed] = previous
        print(f'Resuming from {completed}/{len(chunks)} chunks', file=sys.stderr, flush=True)
    elif partial.exists():
        raise ValueError(f'Checkpoint already exists: {partial}. Use --resume or move it aside.')
    for start in range(completed, len(chunks), batch_size):
        batch = chunks[start:start + batch_size]
        texts = [f"{c['metadata']['catalog_year']} | {c['metadata']['section']}\n{c['text']}" for c in batch]
        values = normalize(_embed_with_retry(embedder, texts, max_retries=max_retries))
        if values.shape != (len(batch), DIMENSIONS):
            raise ValueError('Invalid embedding batch shape')
        completed = start + len(batch)
        matrix[start:completed] = values
        if resume:
            _save(partial, matrix[:completed], {**identity, 'completed': completed})
        print(f'Embedded {completed}/{len(chunks)} chunks', file=sys.stderr, flush=True)
        if batch_delay and completed < len(chunks):
            time.sleep(batch_delay)
    metadata = {'version': 2, 'model': EMBEDDING_MODEL, 'dimensions': DIMENSIONS,
                'chunks': chunks, 'skipped_rows': source['skipped_rows'],
                'page_basis': source['page_basis']}
    _save(path, matrix, metadata, compressed=True)
    if resume:
        partial.unlink(missing_ok=True)
    return len(chunks)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--chunks', type=Path, default=CHUNKS_FILE)
    p.add_argument('--output', type=Path, default=INDEX_FILE)
    p.add_argument('--batch-size', type=int, default=16)
    p.add_argument('--resume', action='store_true', help='Save each completed batch and resume a matching checkpoint')
    p.add_argument('--batch-delay', type=float, default=15.0,
                   help='Seconds between successful batches (default: 15)')
    p.add_argument('--max-retries', type=int, default=8,
                   help='Additional attempts per temporarily rate-limited batch (default: 8)')
    a = p.parse_args()
    count = build_index(a.chunks, a.output, a.batch_size, resume=a.resume,
                        batch_delay=a.batch_delay, max_retries=a.max_retries)
    print(f'Saved {count} vectors to {a.output}')


if __name__ == '__main__':
    main()
