"""CLI: verify your API key and model names.  Usage: python -m scripts.check_gemini"""
from app.config import Config
from app.services.container import build_services

if __name__ == "__main__":
    cfg = Config()
    cfg.validate()
    svc = build_services(cfg)

    names = svc.gemini.list_models()
    print(f"Key OK. {len(names)} models visible.")
    for want in (cfg.chat_model, cfg.fallback_chat_model, cfg.embedding_model):
        if want:
            found = any(n.endswith(want) for n in names)
            print(f"  {want}: {'available' if found else 'NOT FOUND - update your .env'}")

    vec = svc.embedder.embed_query("hello")
    print(f"Embedding test OK (dimension {len(vec)}).")
    print("Chat test OK:", svc.gemini.ping()[:50])
