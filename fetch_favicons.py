import urllib.request
import os

icons = {
    'chatgpt': 'https://www.google.com/s2/favicons?domain=chatgpt.com&sz=128',
    'gemini': 'https://www.google.com/s2/favicons?domain=gemini.google.com&sz=128',
    'github': 'https://www.google.com/s2/favicons?domain=github.com&sz=128',
    'whatsapp': 'https://www.google.com/s2/favicons?domain=whatsapp.com&sz=128',
    'discord': 'https://www.google.com/s2/favicons?domain=discord.com&sz=128',
    'spotify': 'https://www.google.com/s2/favicons?domain=spotify.com&sz=128',
    'calendar': 'https://www.google.com/s2/favicons?domain=calendar.google.com&sz=128'
}

for name, url in icons.items():
    try:
        path = f'desktop/src/assets/icons/{name}.png'
        if not os.path.exists(path):
            urllib.request.urlretrieve(url, path)
            print(f'Downloaded {name}')
    except Exception as e:
        print(f'Failed {name}: {e}')
