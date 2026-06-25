# Khoj Mobile Architecture

The mobile version of Khoj Browser is built using React Native and Expo Router.

## Core Structure

```
mobile/
├── src/
│   └── app/
│       ├── _layout.tsx      # Root layout, StatusBar config, and global app providers
│       └── index.tsx        # Main browser view (WebView + Bottom Navigation)
├── assets/                  # Icons, splash screens, and adaptive app icons
├── app.json                 # Expo configuration and build metadata
├── package.json             # JS dependencies
└── tsconfig.json            # TypeScript configuration
```

## Key Mechanisms

### WebView Integration
The core browsing experience relies on `react-native-webview`. 
It supports standard browser features out of the box:
- Navigation state management (`canGoBack`, `canGoForward`).
- Progress tracking via `onLoadProgress` for the loading bar.
- JavaScript injection (`injectedJavaScript`) used for enforcing `color-scheme: dark` on supported sites and modifying DOM.

### Navigation & UX
We use a custom bottom navigation bar that handles typical browser actions (Home, Back, Forward, Reload).
The UI uses simple inline styles to maintain a glassmorphism/dark-mode aesthetic similar to the desktop app.

### New Tab State
When the URL is set to `about:blank`, a custom React Native View (the "New Tab Overlay") is rendered *over* the empty WebView, providing the Khoj branding and search prompt. Searching from the address bar replaces this URL with a standard Google Search URL.

### File Documentation
Each `.tsx` file in `src/app/` contains a top-level block comment that outlines its purpose. Open-source contributors are encouraged to refer to those comments for specific React Component details.
