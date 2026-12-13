"""Minimal stand-ins for third-party packages, used ONLY when the real package is not installed.

They let the offline test-suite exercise our own logic (retries, error mapping, ids, metadata,
dimension checks, search ordering) in environments without network access. They are NOT a
substitute for the real libraries: run `python -m scripts.verify_integration` (live) once on a
machine that has `pip install -r requirements.txt` and a real GEMINI_API_KEY.

`install_missing()` returns the list of package names that were stubbed.
"""
import importlib.util
import math
import sys
import types as pytypes
from dataclasses import dataclass, field


# --------------------------------------------------------------------- google.genai
def _build_genai():
    genai = pytypes.ModuleType("google.genai")
    errors = pytypes.ModuleType("google.genai.errors")
    types = pytypes.ModuleType("google.genai.types")

    class APIError(Exception):
        def __init__(self, code, response_json=None, response=None):
            body = (response_json or {}).get("error", {}) if isinstance(response_json, dict) else {}
            self.code = code
            self.status = body.get("status")
            self.message = body.get("message", "")
            super().__init__(f"{code} {self.status}. {self.message}")

    class ClientError(APIError):
        pass

    class ServerError(APIError):
        pass

    errors.APIError, errors.ClientError, errors.ServerError = APIError, ClientError, ServerError

    class _Record:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    class Part(_Record):
        pass

    class Content(_Record):
        pass

    class GenerateContentConfig(_Record):
        pass

    class EmbedContentConfig(_Record):
        pass

    class HttpOptions(_Record):
        pass

    for cls in (Part, Content, GenerateContentConfig, EmbedContentConfig, HttpOptions):
        setattr(types, cls.__name__, cls)

    class Client:
        def __init__(self, api_key=None, http_options=None, **kw):
            self.api_key, self.http_options = api_key, http_options

    genai.Client, genai.errors, genai.types = Client, errors, types
    return genai, errors, types


# --------------------------------------------------------------------- chromadb
def _build_chromadb():
    chromadb = pytypes.ModuleType("chromadb")
    _STORE: dict[str, dict] = {}  # path -> {collection name -> _Collection}; mimics persistence

    class InvalidDimensionException(Exception):
        pass

    def _check_metadata(m):
        for k, v in (m or {}).items():
            if not isinstance(v, (str, int, float, bool)):  # real Chroma rejects None/lists
                raise ValueError(f"Expected metadata value to be a str, int, float or bool, got {v!r}")

    def _match(meta, where):
        return all(meta.get(k) == v for k, v in (where or {}).items())

    @dataclass
    class _Collection:
        name: str
        metadata: dict | None = None
        rows: dict = field(default_factory=dict)  # id -> (doc, emb, meta)
        dim: int | None = None

        def _check_dim(self, embs):
            for e in embs:
                if self.dim is None:
                    self.dim = len(e)
                elif len(e) != self.dim:
                    raise InvalidDimensionException(
                        f"Embedding dimension {len(e)} does not match collection dimensionality {self.dim}")

        def upsert(self, ids, documents=None, embeddings=None, metadatas=None):
            for m in metadatas or []:
                _check_metadata(m)
            self._check_dim(embeddings)
            for i, id_ in enumerate(ids):
                self.rows[id_] = (documents[i], list(embeddings[i]), dict(metadatas[i]))

        add = upsert

        def update(self, ids, documents=None, embeddings=None, metadatas=None):
            self._check_dim(embeddings or [])
            for i, id_ in enumerate(ids):
                d, e, m = self.rows[id_]
                self.rows[id_] = (documents[i] if documents else d,
                                  list(embeddings[i]) if embeddings else e,
                                  {**m, **(metadatas[i] if metadatas else {})})

        def get(self, ids=None, where=None, include=None, limit=None, offset=0):
            keys = [k for k, (_, _, m) in self.rows.items()
                    if (ids is None or k in ids) and _match(m, where)]
            keys = keys[offset: offset + limit if limit else None]
            include = include if include is not None else ["documents", "metadatas"]
            return {"ids": keys,
                    "documents": [self.rows[k][0] for k in keys] if "documents" in include else None,
                    "metadatas": [self.rows[k][2] for k in keys] if "metadatas" in include else None}

        def delete(self, ids=None, where=None):
            for k in [k for k, (_, _, m) in self.rows.items()
                      if (ids is None or k in ids) and _match(m, where)]:
                del self.rows[k]

        def count(self):
            return len(self.rows)

        def modify(self, name=None, metadata=None):
            if metadata is not None:
                _check_metadata(metadata)
                self.metadata = dict(metadata)

        def query(self, query_embeddings, n_results=10, where=None, include=None):
            self._check_dim(query_embeddings)
            q = query_embeddings[0]
            scored = []
            for k, (doc, emb, meta) in self.rows.items():
                if not _match(meta, where):
                    continue
                dot = sum(a * b for a, b in zip(q, emb))
                nq = math.sqrt(sum(a * a for a in q)) or 1.0
                ne = math.sqrt(sum(a * a for a in emb)) or 1.0
                scored.append((1 - dot / (nq * ne), k, doc, meta))  # cosine distance
            scored.sort(key=lambda t: t[0])
            top = scored[:n_results]
            return {"ids": [[t[1] for t in top]], "documents": [[t[2] for t in top]],
                    "metadatas": [[t[3] for t in top]], "distances": [[t[0] for t in top]]}

    class PersistentClient:
        def __init__(self, path):
            self._cols = _STORE.setdefault(str(path), {})

        def get_or_create_collection(self, name, configuration=None, metadata=None,
                                     embedding_function=None):
            _check_metadata(metadata)
            return self._cols.setdefault(name, _Collection(name=name, metadata=metadata))

        def delete_collection(self, name):
            if name not in self._cols:
                raise ValueError(f"Collection {name} does not exist.")
            del self._cols[name]

    chromadb.PersistentClient = PersistentClient
    chromadb.InvalidDimensionException = InvalidDimensionException
    return chromadb


# --------------------------------------------------------------------- flask_cors
def _build_flask_cors():
    mod = pytypes.ModuleType("flask_cors")

    def CORS(app, resources=None, allow_headers=None):
        """Emulates flask-cors: allow-listed origins only, and answers OPTIONS preflights."""
        conf = next(iter((resources or {}).values()), {})
        origins = conf.get("origins", [])
        methods = conf.get("methods", ["GET", "POST", "OPTIONS"])
        headers = conf.get("allow_headers", allow_headers or [])
        expose = conf.get("expose_headers", [])

        def decorate(resp):
            from flask import request
            origin = request.headers.get("Origin")
            if origin and ("*" in origins or origin in origins):
                resp.headers["Access-Control-Allow-Origin"] = origin if "*" not in origins else "*"
                resp.headers["Vary"] = "Origin"
                if expose:
                    resp.headers["Access-Control-Expose-Headers"] = ", ".join(expose)
                if request.method == "OPTIONS":
                    resp.headers["Access-Control-Allow-Methods"] = ", ".join(methods)
                    resp.headers["Access-Control-Allow-Headers"] = ", ".join(headers)
                    resp.headers["Access-Control-Max-Age"] = str(conf.get("max_age", 5))
            return resp

        @app.before_request
        def preflight():
            from flask import request
            if request.method == "OPTIONS" and request.headers.get("Access-Control-Request-Method"):
                return decorate(app.make_response(("", 204)))

        app.after_request(decorate)

    mod.CORS = CORS
    return mod


def install_missing() -> list[str]:
    stubbed = []
    if importlib.util.find_spec("google.genai") is None if importlib.util.find_spec("google") else True:
        genai, errors, types = _build_genai()
        google = sys.modules.get("google") or pytypes.ModuleType("google")
        if not hasattr(google, "__path__"):
            google.__path__ = []
        google.genai = genai
        sys.modules.update({"google": google, "google.genai": genai,
                            "google.genai.errors": errors, "google.genai.types": types})
        stubbed.append("google-genai")
    if importlib.util.find_spec("chromadb") is None:
        sys.modules["chromadb"] = _build_chromadb()
        stubbed.append("chromadb")
    if importlib.util.find_spec("flask_cors") is None:
        sys.modules["flask_cors"] = _build_flask_cors()
        stubbed.append("flask-cors")
    return stubbed
