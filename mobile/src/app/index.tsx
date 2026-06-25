/**
 * Khoj Mobile — index.tsx
 * 
 * React Native view / Expo Router entry point.
 */

import React, { useState, useRef } from 'react';
import { View, TextInput, TouchableOpacity, Text, StyleSheet, Keyboard, Platform, ActivityIndicator } from 'react-native';
import { WebView } from 'react-native-webview';
import { Ionicons } from '@expo/vector-icons';
import { SafeAreaView } from 'react-native-safe-area-context';

// Use a simple new tab URL or about:blank for the start page
const NEW_TAB_URL = 'about:blank';

export default function Browser() {
  const [url, setUrl] = useState(NEW_TAB_URL);
  const [inputUrl, setInputUrl] = useState('');
  const [canGoBack, setCanGoBack] = useState(false);
  const [canGoForward, setCanGoForward] = useState(false);
  const [loading, setLoading] = useState(false);
  const [progress, setProgress] = useState(0);

  const webViewRef = useRef<WebView>(null);

  const processUrl = (text: string) => {
    const trimmed = text.trim();
    if (!trimmed) return NEW_TAB_URL;
    
    // If it has a protocol, use it
    if (trimmed.startsWith('http://') || trimmed.startsWith('https://')) {
      return trimmed;
    }
    
    // If it looks like a domain, add https://
    if (trimmed.includes('.') && !trimmed.includes(' ')) {
      return `https://${trimmed}`;
    }
    
    // Otherwise, treat as a Google search
    return `https://www.google.com/search?q=${encodeURIComponent(trimmed)}`;
  };

  const handleSubmit = () => {
    Keyboard.dismiss();
    setUrl(processUrl(inputUrl));
  };

  const handleHome = () => {
    setUrl(NEW_TAB_URL);
    setInputUrl('');
  };

  const INJECTED_JAVASCRIPT = `
    // Inject system dark mode meta tag for modern sites
    (function() {
      var meta = document.createElement('meta');
      meta.name = 'color-scheme';
      meta.content = 'dark';
      document.head.appendChild(meta);
      var style = document.createElement('style');
      style.textContent = ':root { color-scheme: dark; }';
      document.head.appendChild(style);
      true; // Required for React Native WebView
    })();
  `;

  return (
    <SafeAreaView style={styles.container} edges={['top', 'left', 'right']}>
      {/* ── Top Address Bar ── */}
      <View style={styles.header}>
        <View style={styles.addressBar}>
          <Ionicons 
            name={url.startsWith('https://') ? "lock-closed" : "search"} 
            size={16} 
            color={url.startsWith('https://') ? "#10b981" : "#888"} 
            style={styles.securityIcon} 
          />
          <TextInput
            style={styles.input}
            placeholder="Search or enter web address"
            placeholderTextColor="#888"
            value={inputUrl}
            onChangeText={setInputUrl}
            onSubmitEditing={handleSubmit}
            autoCapitalize="none"
            autoCorrect={false}
            keyboardType="url"
            returnKeyType="go"
            clearButtonMode="while-editing"
            selectTextOnFocus
          />
        </View>
        <TouchableOpacity style={styles.reloadBtn} onPress={() => loading ? webViewRef.current?.stopLoading() : webViewRef.current?.reload()}>
          {loading ? (
            <ActivityIndicator size="small" color="#7c6af7" />
          ) : (
            <Ionicons name="refresh" size={22} color="#bbb" />
          )}
        </TouchableOpacity>
      </View>

      {/* ── Progress Bar ── */}
      {loading && (
        <View style={styles.progressContainer}>
          <View style={[styles.progressBar, { width: `${progress * 100}%` }]} />
        </View>
      )}

      {/* ── WebView ── */}
      <View style={styles.webviewContainer}>
        <WebView
          ref={webViewRef}
          source={{ uri: url }}
          style={styles.webview}
          injectedJavaScript={INJECTED_JAVASCRIPT}
          onNavigationStateChange={(navState) => {
            setCanGoBack(navState.canGoBack);
            setCanGoForward(navState.canGoForward);
            if (navState.url !== NEW_TAB_URL) {
              setInputUrl(navState.url);
            }
          }}
          onLoadStart={() => setLoading(true)}
          onLoadEnd={() => setLoading(false)}
          onLoadProgress={({ nativeEvent }) => setProgress(nativeEvent.progress)}
          allowsBackForwardNavigationGestures
          pullToRefreshEnabled
          sharedCookiesEnabled
          incognito={false}
          javaScriptEnabled={true}
          domStorageEnabled={true}
        />
        
        {url === NEW_TAB_URL && (
          <View style={styles.newTabOverlay}>
            <View style={styles.logoBadge}>
              <Ionicons name="planet" size={64} color="#fff" />
            </View>
            <Text style={styles.newTabTitle}>Khoj Browser</Text>
            <Text style={styles.newTabSubtitle}>Search the web to get started.</Text>
          </View>
        )}
      </View>

      {/* ── Bottom Navigation ── */}
      <View style={styles.bottomNav}>
        <TouchableOpacity 
          style={styles.navBtn} 
          onPress={() => webViewRef.current?.goBack()}
          disabled={!canGoBack}
        >
          <Ionicons name="chevron-back" size={26} color={canGoBack ? "#eee" : "#555"} />
        </TouchableOpacity>
        
        <TouchableOpacity 
          style={styles.navBtn} 
          onPress={() => webViewRef.current?.goForward()}
          disabled={!canGoForward}
        >
          <Ionicons name="chevron-forward" size={26} color={canGoForward ? "#eee" : "#555"} />
        </TouchableOpacity>

        <TouchableOpacity style={styles.navBtnHome} onPress={handleHome}>
          <Ionicons name="home" size={24} color="#fff" />
        </TouchableOpacity>

        <TouchableOpacity style={styles.navBtn}>
          <Ionicons name="bookmarks-outline" size={24} color="#bbb" />
        </TouchableOpacity>

        <TouchableOpacity style={styles.navBtn}>
          <Ionicons name="grid-outline" size={24} color="#bbb" />
        </TouchableOpacity>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: {
    flex: 1,
    backgroundColor: '#0f0f1a', // Match desktop Qt palette Window
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 12,
    paddingVertical: 8,
    backgroundColor: '#0f0f1a',
    borderBottomWidth: 1,
    borderBottomColor: 'rgba(255,255,255,0.05)',
  },
  addressBar: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: 'rgba(255,255,255,0.08)',
    borderRadius: 24,
    paddingHorizontal: 16,
    height: 44,
    borderWidth: 1.5,
    borderColor: 'rgba(255,255,255,0.1)',
  },
  securityIcon: {
    marginRight: 8,
  },
  input: {
    flex: 1,
    color: '#eee',
    fontSize: 15,
    height: '100%',
  },
  reloadBtn: {
    padding: 10,
    marginLeft: 4,
    justifyContent: 'center',
    alignItems: 'center',
    width: 44,
    height: 44,
  },
  progressContainer: {
    height: 3,
    backgroundColor: 'transparent',
    width: '100%',
  },
  progressBar: {
    height: '100%',
    backgroundColor: '#7c6af7', // Khoj Accent
  },
  webviewContainer: {
    flex: 1,
    backgroundColor: '#0a0a14',
  },
  webview: {
    flex: 1,
    backgroundColor: 'transparent',
  },
  newTabOverlay: {
    ...StyleSheet.absoluteFillObject,
    backgroundColor: '#0b0b16',
    justifyContent: 'center',
    alignItems: 'center',
    padding: 24,
  },
  logoBadge: {
    width: 120,
    height: 120,
    borderRadius: 60,
    backgroundColor: '#7c6af7',
    justifyContent: 'center',
    alignItems: 'center',
    marginBottom: 24,
    shadowColor: '#7c6af7',
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.5,
    shadowRadius: 24,
    elevation: 10,
  },
  newTabTitle: {
    fontSize: 32,
    fontWeight: '700',
    color: '#eee',
    marginBottom: 8,
    letterSpacing: -0.5,
  },
  newTabSubtitle: {
    fontSize: 16,
    color: '#888',
  },
  bottomNav: {
    flexDirection: 'row',
    justifyContent: 'space-around',
    alignItems: 'center',
    backgroundColor: '#14142a',
    paddingVertical: Platform.OS === 'ios' ? 24 : 12,
    paddingBottom: Platform.OS === 'ios' ? 32 : 12,
    borderTopWidth: 1,
    borderTopColor: 'rgba(255,255,255,0.05)',
  },
  navBtn: {
    padding: 10,
    justifyContent: 'center',
    alignItems: 'center',
  },
  navBtnHome: {
    width: 52,
    height: 52,
    borderRadius: 26,
    backgroundColor: '#7c6af7',
    justifyContent: 'center',
    alignItems: 'center',
    transform: [{ translateY: -10 }],
    shadowColor: '#7c6af7',
    shadowOffset: { width: 0, height: 4 },
    shadowOpacity: 0.4,
    shadowRadius: 12,
    elevation: 5,
  },
});
