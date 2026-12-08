import requests


def list_ollama_models(base_url: str) -> tuple[list[str], list[str], str | None]:
    try:
        response = requests.get(f"{base_url}/api/tags", timeout=5)
        response.raise_for_status()
        names = [item["name"] for item in response.json().get("models", [])]
        names = sorted(set(names))
        embedding = [name for name in names if any(token in name.lower() for token in ("embed", "bge", "minilm", "nomic"))]
        chat = [name for name in names if name not in embedding]
        return chat, embedding, None
    except requests.RequestException as exc:
        return [], [], f"Could not reach Ollama at {base_url}: {exc}"
