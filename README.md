# Khoj Browser 🌐

**Khoj Browser** is a modern, premium, privacy-first desktop web browser built with Python and PyQt5. Designed to merge the simplicity of Chrome, the aesthetics of Arc, and the customizability of Zen Browser, Khoj delivers a blazing fast and beautiful browsing experience.

![Khoj Browser](desktop/src/assets/icons/browser/khoj_final.png)

## ✨ Features
- **Premium UI/UX:** Glassmorphism, smooth animations, dynamic color themes, and rounded corners for a polished feel.
- **Privacy First:** Built-in adblocker, tracking protection, and HTTPS-only mode.
- **Advanced Tab Management:** Pin tabs, group tabs by color, mute audio, and sleep inactive tabs to save memory.
- **Productivity Workspaces:** Contextual environments for work, personal, and research.
- **AI Integrations:** A collapsible persistent sidebar with native AI assistant integration.
- **Developer Tools:** Comprehensive web inspector, flags page (`khoj://flags`), and performance monitoring (`khoj://performance`).

## 🚀 Getting Started

### Prerequisites
- Python 3.9+
- pip (Python package manager)

### Installation
1. Clone the repository:
   ```bash
   git clone https://github.com/yourusername/khoj-browser.git
   cd khoj-browser
   ```

2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

3. Run the browser:
   ```bash
   python desktop/src/main.py
   ```

## 🛠️ Architecture
Khoj is built on **PyQt5** and **QtWebEngine** (Chromium). The core architecture is modular, separating the UI components, internal `khoj://` pages, and the browser engine logic.

## 🤝 Contributing
Contributions are welcome! Whether you're fixing bugs, adding new features, or improving documentation, please read `CONTRIBUTING.md` before making a pull request.

## 📄 License
This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
