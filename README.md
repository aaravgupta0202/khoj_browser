<div align="center">
  <img src="desktop/src/assets/icons/browser/khoj_final.png" alt="Khoj Logo" width="120" />

  # Khoj Browser
  
  **A beautiful, fast, and highly customizable browser built with Python (PyQt5) and React Native (Expo).**

  [![License: MIT](https://img.shields.io/badge/License-MIT-purple.svg)](https://opensource.org/licenses/MIT)
  [![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/downloads/)
  [![React Native](https://img.shields.io/badge/React_Native-Expo-black.svg)](https://expo.dev/)
</div>

---

## 🌟 Features

- **Modern UI/UX**: Sleek dark mode, glassmorphism, and a customizable accent color system.
- **Built-in AI Assistant**: Access AI directly from the sidebar. Supports Cloud APIs (OpenAI format) and local offline inference via `llama.cpp`.
- **Profiles System**: Independent browsing profiles with isolated histories, bookmarks, and settings.
- **Built-in Adblocker**: Network-level blocking of known tracking and ad domains.
- **Rich New Tab Page**: Live weather, news feeds (RSS & NewsAPI), quick links, and a customizable clock.
- **Cross-Platform**: Windows, macOS, and Linux support (Desktop), plus iOS and Android (Mobile).

## 🚀 Getting Started

### Desktop (Windows / macOS / Linux)

1. **Clone the repository:**
   ```bash
   git clone https://github.com/aarav/khoj-browser.git
   cd khoj-browser
   ```

2. **Set up a virtual environment and install dependencies:**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. **Configure API Keys (Optional):**
   Copy `.env.example` to `.env` and add your OpenWeather and NewsAPI keys to enable the rich New Tab page widgets.
   ```bash
   cp .env.example .env
   ```

4. **Run the browser:**
   ```bash
   python desktop/src/main.py
   ```

5. **Build Executable (Windows):**
   We provide a helper script to build a standalone `.exe` using PyInstaller.
   ```bash
   python desktop/build_exe.py
   ```

### Mobile (iOS / Android)

1. **Navigate to the mobile directory:**
   ```bash
   cd mobile
   ```

2. **Install dependencies:**
   ```bash
   npm install
   ```

3. **Start the Expo server:**
   ```bash
   npx expo start
   ```

## 🏗 Architecture

Read the detailed architecture documents to understand how Khoj works under the hood. All key files contain module-level docstrings for further reading.
- [Desktop Architecture](desktop/ARCHITECTURE.md)
- [Mobile Architecture](mobile/ARCHITECTURE.md)

## 🤝 Contributing

We welcome contributions from the open-source community! 
- Please see our [Contributing Guide](CONTRIBUTING.md) to get started.
- Make sure you review our [Code of Conduct](CODE_OF_CONDUCT.md) before submitting pull requests or opening issues.

## 📄 License

Khoj Browser is fully open-source and released under the [MIT License](LICENSE).

---
*Developed by Aarav & the Open-Source Community*
