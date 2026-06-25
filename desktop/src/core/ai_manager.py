"""
Khoj Browser — AI Manager
===========================

Provides the backend for Khoj AI — the browser's built-in AI assistant.
Supports two modes:

1. **Cloud API** (default) — sends requests to any OpenAI-compatible
   endpoint (OpenAI, Together AI, local vLLM server, etc.).
2. **Local llama.cpp** — runs a GGUF model offline via the ``llama-cli``
   binary, keeping all data on-device.

The mode is selected in Settings → Khoj AI.  All inference is run
synchronously and **must** be called from a worker thread to avoid
freezing the UI (see ``AIWorker`` in ``ai_panel.py``).

System prompt:
    Both modes inject a brief system prompt that identifies the AI as
    "Khoj Assistant", keeping responses concise and browser-relevant.
"""

import subprocess
import requests


class AIManager:
    """Backend manager for Khoj AI.

    Parameters
    ----------
    settings_manager : SettingsManager
        Used to read AI configuration (mode, API key, paths, etc.)
        from the active profile's settings.
    """

    def __init__(self, settings_manager):
        self.sm = settings_manager

    def query(self, history: list[dict]) -> str:
        """Run an AI query and return the response text.

        This method blocks until the response is ready.  Call it from a
        background thread.

        Parameters
        ----------
        history : list[dict]
            Conversation history.  Each dict has ``"role"`` (``"user"``
            or ``"assistant"``) and ``"content"`` (the message text).

        Returns
        -------
        str
            The AI's response, or an error message prefixed with
            ``"Error:"`` / ``"API Error:"``.
        """
        ai_mode = self.sm.get("ai", "mode", "api")

        if ai_mode == "local":
            return self._query_local(history)
        else:
            return self._query_api(history)

    # ── Local llama.cpp mode ──────────────────────────────────────────────

    def _query_local(self, history: list[dict]) -> str:
        """Run inference via a local llama.cpp binary.

        Builds a plain-text prompt from the conversation history and
        invokes the ``llama-cli`` executable as a subprocess.
        """
        cpp_path = self.sm.get("ai", "cpp_path", "")
        model_path = self.sm.get("ai", "model_path", "")
        if not cpp_path or not model_path:
            return "Error: Local model or llama.cpp path is not configured in Settings."

        # Build a multi-turn prompt
        prompt = (
            "You are Khoj Assistant, a helpful AI built into the Khoj Browser. "
            "You provide concise answers.\n\n"
        )
        for msg in history:
            role = "User: " if msg["role"] == "user" else "Khoj Assistant: "
            prompt += f"{role}{msg['content']}\n"
        prompt += "Khoj Assistant: "

        cmd = [
            cpp_path,
            "-m", model_path,
            "-p", prompt,
            "-c", "4096",           # limit context to 4k tokens to prevent huge buffer alloc
            "-n", "256",            # max tokens to generate
            "-e",                   # enable escape-sequence processing
            "--reverse-prompt", "User:",  # stop when the model tries to speak as user
        ]

        try:
            # On Windows, hide the console window that would flash briefly
            startupinfo = None
            if hasattr(subprocess, "STARTUPINFO"):
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

            res = subprocess.run(
                cmd, capture_output=True, text=True,
                timeout=120, startupinfo=startupinfo,
            )

            if res.returncode != 0:
                return f"Error (Local Model): {res.stderr.strip()}"

            out = res.stdout

            # llama.cpp usually echoes the full prompt — strip it
            if prompt in out:
                out = out.split(prompt)[-1]
            else:
                out = out.replace(prompt, "")

            # Stop at the reverse-prompt marker if present
            if "User:" in out:
                out = out.split("User:")[0]

            return out.strip() or "Error: The model returned an empty response."

        except subprocess.TimeoutExpired:
            return "Error: Local model timed out."
        except Exception as e:
            return f"Error running local model: {e}"

    # ── Cloud API mode ────────────────────────────────────────────────────

    def _query_api(self, history: list[dict]) -> str:
        """Send the conversation to an OpenAI-compatible chat endpoint."""
        api_key = self.sm.get("ai", "api_key", "")
        endpoint = self.sm.get(
            "ai", "api_endpoint",
            "https://api.openai.com/v1/chat/completions",
        )
        model = self.sm.get("ai", "api_model", "gpt-3.5-turbo")

        # Auto-detect Gemini API keys
        if api_key.startswith("AIzaSy"):
            endpoint = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
            if model == "gpt-3.5-turbo" or not model:
                model = "gemini-1.5-flash"

        if not api_key:
            return "Error: API key is not configured in Settings."

        # Build the OpenAI-format messages list
        messages = [
            {
                "role": "system",
                "content": (
                    "You are Khoj Assistant, a helpful AI built into the "
                    "Khoj Browser. Be concise and friendly."
                ),
            }
        ]
        for msg in history:
            messages.append({"role": msg["role"], "content": msg["content"]})

        try:
            resp = requests.post(
                endpoint,
                headers={"Authorization": f"Bearer {api_key}"},
                json={"model": model, "messages": messages},
                timeout=30,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
        except Exception as e:
            return f"API Error: {e}"
