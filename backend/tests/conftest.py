import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/t.db"
os.environ["JWT_SECRET"] = "test-secret-that-is-at-least-32-bytes"
# Keep test uploads and vectors out of the real backend/data folder.
os.environ["UPLOAD_DIR"] = os.path.join(_tmp, "uploads")
os.environ["CHROMA_DIR"] = os.path.join(_tmp, "chroma")
os.environ["EMBEDDING_CACHE_DIR"] = os.path.join(_tmp, "embedding-cache")
