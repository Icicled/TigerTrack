"""Build a local persistent vector index from extracted catalog chunks."""
import argparse
import json
import sys
from pathlib import Path
import numpy as np
from .config import CHUNKS_FILE, INDEX_FILE, EMBEDDING_MODEL, DIMENSIONS
from .embeddings import embed, normalize


def build_index(chunks_path, index_path, batch_size=16, embedder=embed):
    if batch_size < 1 or batch_size > 100:
        raise ValueError('Batch size must be between 1 and 100')
    source = json.loads(Path(chunks_path).read_text(encoding='utf-8'))
    chunks = source['chunks']
    if not chunks:
        raise ValueError('No extracted chunks')
    vectors = []
    for start in range(0, len(chunks), batch_size):
        batch = chunks[start:start + batch_size]
        # Include section and year in the embedding input, not in source text.
        texts = [f"{c['metadata']['catalog_year']} | {c['metadata']['section']}\n{c['text']}" for c in batch]
        matrix = normalize(embedder(texts, task='RETRIEVAL_DOCUMENT',
                                    model=EMBEDDING_MODEL, dimensions=DIMENSIONS))
        if matrix.shape != (len(batch), DIMENSIONS):
            raise ValueError('Invalid embedding batch shape')
        vectors.append(matrix)
        print(f'Embedded {min(start + len(batch), len(chunks))}/{len(chunks)} chunks', file=sys.stderr, flush=True)
    metadata = {'version': 2, 'model': EMBEDDING_MODEL, 'dimensions': DIMENSIONS,
                'chunks': chunks, 'skipped_rows': source['skipped_rows'], 'page_basis': source['page_basis']}
    path = Path(index_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    try:
        with temp.open('wb') as file:
            np.savez_compressed(file, vectors=np.concatenate(vectors), metadata=json.dumps(metadata, ensure_ascii=False))
        temp.replace(path)
    finally:
        if temp.exists():
            temp.unlink()
    return len(chunks)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--chunks', type=Path, default=CHUNKS_FILE)
    p.add_argument('--output', type=Path, default=INDEX_FILE)
    p.add_argument('--batch-size', type=int, default=16)
    a = p.parse_args()
    print(f'Saved {build_index(a.chunks, a.output, a.batch_size)} vectors to {a.output}')


if __name__ == '__main__':
    main()
