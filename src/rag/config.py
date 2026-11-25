from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PDF_DIR = ROOT / 'data' / 'raw' / 'catalogs'
MANIFEST_PATH = ROOT / 'data' / 'manifests' / 'catalog_sections.csv'
RAG_DIR = ROOT / 'data' / 'processed' / 'rag'
CHUNKS_FILE = RAG_DIR / 'chunks.json'
INDEX_FILE = RAG_DIR / 'catalog_index.npz'
EMBEDDING_MODEL = 'gemini-embedding-001'
DIMENSIONS = 768
CHUNK_SIZE = 1800
CHUNK_OVERLAP = 250