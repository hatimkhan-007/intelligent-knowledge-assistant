"""CLI: verify your API key works and list usable models.  Usage: python -m scripts.check_gemini"""
from google.genai import types

from app.config import Config
from app.services.container import build_services

if __name__ == "__main__":
    cfg = Config()
    cfg.validate()
    svc = build_services(cfg)

    names = svc.gemini.list_models()
    print(f"Key OK. {len(names)} models visible.")
    for want in (cfg.chat_model, cfg.embedding_model):
        found = any(n.endswith(want) for n in names)
        print(f"  {want}: {'available' if found else 'NOT FOUND - update your .env'}")

    print("\nGemini chat models you can use:")
    for n in names:
        if "gemini" in n and "embedding" not in n:
            print("  ", n)

    vec = svc.embedder.embed_query("hello")
    print(f"\nEmbedding test OK (dimension {len(vec)}).")
    reply = svc.gemini.generate(
        [types.Content(role="user", parts=[types.Part(text="Say OK")])], "Reply with one word."
    )
    print("Chat test OK:", reply[:50])
