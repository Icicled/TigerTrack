"""Metadata-filtered cosine retrieval. Returns passages, never academic decisions."""
import argparse
import json
from pathlib import Path
from langchain_core.runnables import RunnableLambda
import numpy as np
from .config import INDEX_FILE, EMBEDDING_MODEL, DIMENSIONS
from .embeddings import embed, normalize


def retrieve(query, *, catalog_year, document_type=None, program=None,
             section=None, course_code=None, k=6, index_path=INDEX_FILE, embedder=embed):
    if not query.strip() or not catalog_year or k < 1:
        raise ValueError('Nonempty query, catalog year and positive k required')
    with np.load(Path(index_path), allow_pickle=False) as data:
        meta = json.loads(data['metadata'].item())
        vectors = data['vectors']
    chunks = meta['chunks']
    if (meta['version'] != 2 or meta['model'] != EMBEDDING_MODEL or
            meta['dimensions'] != DIMENSIONS or vectors.shape != (len(chunks), DIMENSIONS)
            or not np.isfinite(vectors).all()):
        raise ValueError('Incompatible or corrupt index; rebuild it')
    filters = {'catalog_year': catalog_year, 'document_type': document_type,
               'program': program, 'section': section, 'course_code': course_code}
    # Strict pre-filter: no fallback to another year or category.
    eligible = [i for i, c in enumerate(chunks) if all(
        value is None or c['metadata'].get(key) == value for key, value in filters.items())]
    base = {'filters': filters, 'embedding_model': meta['model'], 'matches': [],
            'skipped_manifest_rows': meta['skipped_rows'],
            'eligible_count': len(eligible),
            'notice': 'Retrieved passages are candidate evidence, not verified answers.'}
    if not eligible:
        return {**base, 'status': 'NO_INDEXED_COVERAGE'}
    # LCEL composes query embedding and ranking; metadata filtering happens
    # before ranking, so a wrong-year passage can never enter the result.
    def embed_query(text):
        vector = normalize(embedder([text], task='RETRIEVAL_QUERY',
                                    model=meta['model'], dimensions=DIMENSIONS))
        if vector.shape != (1, DIMENSIONS):
            raise ValueError('Invalid query embedding shape')
        return vector[0]

    def rank(vector):
        scores = vectors[eligible] @ vector
        ranked = np.argsort(-scores, kind='stable')[:k]
        return {**base, 'status': 'EVIDENCE_RETRIEVED', 'matches': [
            {**chunks[eligible[i]], 'cosine_similarity': float(scores[i])}
            for i in ranked]}

    chain = RunnableLambda(embed_query) | RunnableLambda(rank)
    return chain.invoke(query)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('query')
    p.add_argument('--catalog-year', required=True)
    p.add_argument('--document-type')
    p.add_argument('--program')
    p.add_argument('--section')
    p.add_argument('--course-code')
    p.add_argument('--k', type=int, default=6)
    p.add_argument('--index', type=Path, default=INDEX_FILE)
    a = p.parse_args()
    print(json.dumps(retrieve(a.query, catalog_year=a.catalog_year, document_type=a.document_type,
        program=a.program, section=a.section, course_code=a.course_code, k=a.k, index_path=a.index), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
