# 🪐 Khoj Browser

Khoj (Discovery) is a highly customizable, modern, privacy-respecting browser built in Python (Desktop) and React Native (Mobile). 

Khoj is packed with beautiful UI elements, integrated local AI capabilities, and features designed to make browsing an elegant experience.

---

## 🎨 Features
- **Integrated Local AI (Khoj AI)**: A built-in sidebar to chat with AI directly, without sending data to the cloud. Integrates beautifully with `llama.cpp` or compatible OpenAI endpoints.
- **Glassmorphism & Rich Aesthetics**: Highly polished, modern UI using PyQt5, injected CSS, and dynamic lighting.
- **Dynamic New Tab Page**: Integrated Weather, News headlines, Quick Links with live Favicons, and background image/gradient customization.
- **Privacy-First Profiles**: Complete control over cache, history, and cookies using the integrated profile manager. Built-in Adblocking.
- **Dual Platform**: Native codebases for Windows/Linux Desktop (Python) and Android (React Native).

---

## 💻 Desktop Setup (Python / PyQt5)

The Desktop version is written in Python using `PyQt5.QtWebEngine`.

### Prerequisites
- Python 3.9+
- Recommended: A virtual environment

### Installation
1. Clone the repository.
2. Install the requirements:
   ```bash
   pip install -r desktop/requirements.txt
   ```
3. Set up the `.env` file (copy `.env.example` to `.env`) with your API keys if you want weather and news features.
4. Run the browser:
   ```bash
   python desktop/src/main.py
   ```

### Desktop Architecture
The desktop app is organized inside `desktop/src/`:
- `main.py`: The entry point and main window (`QMainWindow`).
- `core/`: Backend logic including `settings_manager`, `ai_manager`, `url_interceptor`, and `profiles_manager`.
- `ui/`: PyQt UI components like `dialogs`, `modern_ribbon`, and `ai_panel`.
- `assets/html/`: Integrated offline pages like the New Tab page (`landing_page.html`) and error pages.

---

## 📱 Mobile Setup (React Native / Expo)

The mobile version is built using React Native and Expo, utilizing `react-native-webview` for maximum performance and native feel on Android.

### Prerequisites
- Node.js (v18+)
- Android Studio (for emulator or local compilation) or the Expo Go app.

### Installation
1. Navigate to the mobile directory:
   ```bash
   cd mobile
   ```
2. Install dependencies:
   ```bash
   npm install
   ```
3. Run the development server:
   ```bash
   npx expo start
   ```

### Building the APK
To build the Android `.apk` file for physical devices:
1. Ensure you have the EAS CLI installed (`npm install -g eas-cli`).
2. Login to your Expo account (`eas login`).
3. Run the build command:
   ```bash
   eas build -p android --profile preview
   ```
   Or use local compilation if you have Android Studio installed:
   ```bash
   npx expo run:android
   ```

---

## 🤝 Contributing
Khoj is entirely Open Source. Feel free to submit issues or pull requests. 
Make sure you respect the folder organization:
- PRs related to desktop go to `/desktop/src/`
- PRs related to the mobile app go to `/mobile/`

## 📄 License
This project is open-sourced under the MIT License.
