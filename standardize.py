import os
import re

css_root = """
        :root {
            --bg-gradient-1: #0f1021;
            --bg-gradient-2: #1f113a;
            --bg-gradient-3: #110d29;
            --panel-bg: rgba(22, 22, 38, 0.4);
            --panel-border: rgba(255, 255, 255, 0.08);
            --panel-blur: blur(24px);
            --text-primary: #ffffff;
            --text-secondary: #9999b3;
            --accent: #7c6af7;
            --accent-hover: #9b8cff;
            --success: #34d399;
            --danger: #ff5e5e;
            --warning: #ffaa00;
        }

        @keyframes bg-animate {
            0% { background-position: 0% 50%; }
            50% { background-position: 100% 50%; }
            100% { background-position: 0% 50%; }
        }
"""

css_body = """
        body {
            background: linear-gradient(135deg, var(--bg-gradient-1), var(--bg-gradient-2), var(--bg-gradient-3));
            background-size: 200% 200%;
            animation: bg-animate 15s ease infinite;
            color: var(--text-primary);
            font-family: 'Inter', system-ui, sans-serif;
            margin: 0;
            min-height: 100vh;
"""

html_dir = r"desktop\src\assets\html"
for filename in os.listdir(html_dir):
    if not filename.endswith(".html"): continue
    path = os.path.join(html_dir, filename)
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    
    # Check if we already applied a bg-gradient-1 (like in settings.html or security.html)
    if "--bg-gradient-1" in content and filename not in ["settings.html", "security.html", "profiles.html"]:
        continue
    
    # Replace existing :root { ... } with our root
    root_pattern = re.compile(r":root\s*\{[^}]*\}", re.DOTALL)
    if root_pattern.search(content):
        content = root_pattern.sub(css_root, content)
    else:
        # insert after <style>
        content = content.replace("<style>", f"<style>\n{css_root}")
        
    # Replace body { ... }
    body_pattern = re.compile(r"body\s*\{[^}]*\}", re.DOTALL)
    if body_pattern.search(content):
        # We need to keep display/justify-content if they exist, but for simplicity let's just insert the bg rules
        # Actually it's safer to just replace background and color rules inside body.
        pass
        
    # Let's just do a simpler approach: replace background: ... inside body with our gradient.
    body_match = body_pattern.search(content)
    if body_match:
        body_content = body_match.group(0)
        # remove background and background-color
        body_content = re.sub(r"background(-color)?\s*:[^;]+;", "", body_content)
        body_content = re.sub(r"color\s*:[^;]+;", "", body_content)
        # inject new bg
        inject = """
            background: linear-gradient(135deg, var(--bg-gradient-1), var(--bg-gradient-2), var(--bg-gradient-3));
            background-size: 200% 200%;
            animation: bg-animate 15s ease infinite;
            color: var(--text-primary);
            min-height: 100vh;
"""
        new_body = body_content.replace("body {", "body {\n" + inject)
        content = content.replace(body_match.group(0), new_body)

    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"Updated {filename}")
