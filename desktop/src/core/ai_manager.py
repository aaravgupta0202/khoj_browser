import subprocess
import requests

class AIManager:
    """
    Backend manager for Khoj AI capabilities.
    
    This handles all communication with either a local `llama.cpp` server
    or an OpenAI-compatible cloud endpoint. It supports:
    - Threaded inference to prevent UI blocking.
    - Conversation history context building.
    - System prompt injection to ensure the AI behaves as "Khoj".
    """
    def __init__(self, settings_manager):
        self.sm = settings_manager

    def query(self, history: list) -> str:
        """
        Runs the AI query synchronously. Should be called from a worker thread.
        history format: [{"role": "user" | "assistant", "content": "..."}]
        """
        ai_mode = self.sm.get("ai", "mode", "api")
        
        if ai_mode == "local":
            cpp_path = self.sm.get("ai", "cpp_path", "")
            model_path = self.sm.get("ai", "model_path", "")
            if not cpp_path or not model_path:
                return "Error: Local model or llama.cpp path is not configured in Settings."
            
            # Build prompt
            prompt = "You are Khoj Assistant, a helpful AI built into the Khoj Browser. You provide concise answers.\n\n"
            for msg in history:
                role = "User: " if msg["role"] == "user" else "Khoj Assistant: "
                prompt += f"{role}{msg['content']}\n"
            prompt += "Khoj Assistant: "
            
            cmd = [
                cpp_path, 
                "-m", model_path, 
                "-p", prompt, 
                "-n", "256", 
                "-e", 
                "--reverse-prompt", "User:"
            ]
            
            try:
                # Run the subprocess
                # Startup flags for Windows to hide console window if we were compiling to exe
                startupinfo = None
                if hasattr(subprocess, 'STARTUPINFO'):
                    startupinfo = subprocess.STARTUPINFO()
                    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                    
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=120, startupinfo=startupinfo)
                
                out = res.stdout
                
                # Parse output to extract just the newly generated text
                # llama.cpp usually echoes the prompt
                if prompt in out:
                    out = out.split(prompt)[-1]
                else:
                    # Fallback if prompt was altered by tokenization
                    out = out.replace(prompt, "")
                
                if "User:" in out:
                    out = out.split("User:")[0]
                    
                return out.strip() or "Error: The model returned an empty response."
                
            except subprocess.TimeoutExpired:
                return "Error: Local model timed out."
            except Exception as e:
                return f"Error running local model: {e}"
                
        else:
            api_key = self.sm.get("ai", "api_key", "")
            endpoint = self.sm.get("ai", "api_endpoint", "https://api.openai.com/v1/chat/completions")
            model = self.sm.get("ai", "api_model", "gpt-3.5-turbo")
            
            if not api_key:
                return "Error: API key is not configured in Settings."
            
            messages = [{"role": "system", "content": "You are Khoj Assistant, a helpful AI built into the Khoj Browser. Be concise and friendly."}]
            for msg in history:
                messages.append({"role": msg["role"], "content": msg["content"]})
            
            try:
                resp = requests.post(endpoint,
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={"model": model, "messages": messages}, timeout=30)
                resp.raise_for_status()
                return resp.json()["choices"][0]["message"]["content"]
            except Exception as e:
                return f"API Error: {e}"
