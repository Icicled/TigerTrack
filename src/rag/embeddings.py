"""Gemini embedding adapter, separate from generative model calls."""
import os
import numpy as np
from .config import ROOT, EMBEDDING_MODEL, DIMENSIONS


def embed(texts, *, task, model=EMBEDDING_MODEL, dimensions=DIMENSIONS):
    from dotenv import load_dotenv
    from langchain_google_genai import GoogleGenerativeAIEmbeddings
    load_dotenv(ROOT / '.env')
    key = os.getenv('GEMINI_API_KEY')
    if not key:
        raise ValueError('GEMINI_API_KEY missing in .env')
    texts = list(texts)
    if not texts:
        raise ValueError('No text to embed')
    client = GoogleGenerativeAIEmbeddings(
        model=model, google_api_key=key, vertexai=False,
        output_dimensionality=dimensions, request_options={'timeout': 60},
    )
    if task == 'RETRIEVAL_DOCUMENT':
        values = client.embed_documents(texts, task_type=task,
                                        output_dimensionality=dimensions)
    elif task == 'RETRIEVAL_QUERY':
        values = [client.embed_query(text, task_type=task,
                                     output_dimensionality=dimensions) for text in texts]
    else:
        raise ValueError(f'Unsupported embedding task: {task}')
    vectors = np.asarray(values, dtype=np.float32)
    if vectors.shape != (len(texts), dimensions) or not np.isfinite(vectors).all():
        raise ValueError('Unexpected embedding shape or invalid values')
    return vectors


def normalize(vectors):
    vectors = np.asarray(vectors, dtype=np.float32)
    if vectors.ndim != 2 or not np.isfinite(vectors).all():
        raise ValueError('Expected finite embedding matrix')
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    if (norms == 0).any() or not np.isfinite(norms).all():
        raise ValueError('Invalid embedding norm')
    return vectors / norms
