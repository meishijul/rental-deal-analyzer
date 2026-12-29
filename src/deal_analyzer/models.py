"""Models that can read a listing. To add one, write a function like `ollama`."""

import json
import os
import urllib.error
import urllib.request

from .listing import ListingError

DEFAULT_MODEL = "gemma4:e4b"
DEFAULT_HOST = "http://localhost:11434"


def ollama(instructions: str, listing: str, schema: dict) -> str:
    """Ask a free model running on this computer. Nothing leaves the machine.

    Set DEAL_MODEL to try another model, or OLLAMA_URL if Ollama runs elsewhere.
    """
    name = os.environ.get("DEAL_MODEL", DEFAULT_MODEL)
    host = os.environ.get("OLLAMA_URL", DEFAULT_HOST).rstrip("/")
    body = {
        "model": name,
        "messages": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": listing},
        ],
        "format": schema,
        "stream": False,
        # Copying facts doesn't need long reasoning, which is very slow without a GPU.
        "think": False,
        "options": {"temperature": 0},
    }
    request = urllib.request.Request(
        f"{host}/api/chat",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=600) as response:
            return json.load(response)["message"]["content"]
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise ListingError(f"Model {name} isn't installed. Run: ollama pull {name}") from error
        raise ListingError(f"Ollama returned an error ({error.code}).") from error
    except TimeoutError as error:
        raise ListingError(f"{name} took more than 10 minutes to answer.") from error
    except OSError as error:
        raise ListingError(f"Can't reach Ollama at {host}. Is it running?") from error
    except (KeyError, TypeError, ValueError) as error:
        raise ListingError("Ollama sent a reply this version doesn't understand.") from error
