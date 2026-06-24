import React, { useState, useEffect, useRef } from 'react';
import { StyleSheet, View, TextInput, TouchableOpacity, Text, SafeAreaView, Dimensions, Keyboard } from 'react-native';
import { LinearGradient } from 'expo-linear-gradient';
import { Ionicons } from '@expo/vector-icons';
import { WebView } from 'react-native-webview';

const { width, height } = Dimensions.get('window');

const SEARCH_ENGINES = [
  { id: 'google', name: 'Google', url: 'https://www.google.com/search?q=' },
  { id: 'bing', name: 'Bing', url: 'https://www.bing.com/search?q=' },
  { id: 'duckduckgo', name: 'DuckDuckGo', url: 'https://duckduckgo.com/?q=' },
];

const QUICK_LINKS = [
  { id: 'google', name: 'Google', url: 'https://www.google.com', icon: 'logo-google' },
  { id: 'youtube', name: 'YouTube', url: 'https://www.youtube.com', icon: 'logo-youtube' },
  { id: 'github', name: 'GitHub', url: 'https://github.com', icon: 'logo-github' },
  { id: 'reddit', name: 'Reddit', url: 'https://www.reddit.com', icon: 'logo-reddit' },
  { id: 'twitter', name: 'Twitter', url: 'https://twitter.com', icon: 'logo-twitter' },
];

export default function App() {
  const [time, setTime] = useState(new Date());
  const [url, setUrl] = useState('');
  const [inputUrl, setInputUrl] = useState('');
  const [searchEngine, setSearchEngine] = useState(SEARCH_ENGINES[0]);
  const webViewRef = useRef(null);

  useEffect(() => {
    const timer = setInterval(() => setTime(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  const handleSearch = () => {
    let finalUrl = inputUrl.trim();
    if (!finalUrl) return;
    
    if (finalUrl.startsWith('http://') || finalUrl.startsWith('https://')) {
      // It's a full URL
    } else if (finalUrl.includes('.') && !finalUrl.includes(' ')) {
      finalUrl = 'https://' + finalUrl;
    } else {
      finalUrl = searchEngine.url + encodeURIComponent(finalUrl);
    }
    setUrl(finalUrl);
    Keyboard.dismiss();
  };

  const goHome = () => {
    setUrl('');
    setInputUrl('');
  };

  if (url) {
    return (
      <SafeAreaView style={{ flex: 1, backgroundColor: '#0b0b16' }}>
        <View style={styles.browserHeader}>
          <TouchableOpacity onPress={goHome} style={styles.iconBtn}>
            <Ionicons name="home-outline" size={20} color="#e2e2ef" />
          </TouchableOpacity>
          <View style={styles.browserInputContainer}>
            <TextInput
              style={styles.browserInput}
              value={inputUrl}
              onChangeText={setInputUrl}
              onSubmitEditing={handleSearch}
              autoCapitalize="none"
              autoCorrect={false}
              selectTextOnFocus
            />
          </View>
        </View>
        <WebView
          ref={webViewRef}
          source={{ uri: url }}
          style={{ flex: 1 }}
          onNavigationStateChange={(navState) => {
            setInputUrl(navState.url);
          }}
        />
      </SafeAreaView>
    );
  }

  const formatTime = (d: Date) => {
    let h = d.getHours();
    let m = d.getMinutes();
    const hStr = h < 10 ? '0' + h : h;
    const mStr = m < 10 ? '0' + m : m;
    return `${hStr}:${mStr}`;
  };

  return (
    <LinearGradient
      colors={['#0b0b16', '#110a24', '#091414']}
      style={styles.container}
      start={{ x: 0, y: 0 }}
      end={{ x: 1, y: 1 }}
    >
      <SafeAreaView style={styles.safeArea}>
        <View style={styles.content}>
          <Text style={styles.clockText}>{formatTime(time)}</Text>
          <Text style={styles.dateText}>{time.toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' })}</Text>
          
          <View style={styles.searchContainer}>
            <Ionicons name="search" size={20} color="#7c6af7" style={styles.searchIcon} />
            <TextInput
              style={styles.searchInput}
              placeholder="Search the web or enter a URL..."
              placeholderTextColor="#565672"
              value={inputUrl}
              onChangeText={setInputUrl}
              onSubmitEditing={handleSearch}
              autoCapitalize="none"
              autoCorrect={false}
            />
            <TouchableOpacity style={styles.goBtn} onPress={handleSearch}>
              <Ionicons name="arrow-forward" size={20} color="#fff" />
            </TouchableOpacity>
          </View>

          <View style={styles.enginesContainer}>
            {SEARCH_ENGINES.map((eng) => (
              <TouchableOpacity
                key={eng.id}
                style={[styles.enginePill, searchEngine.id === eng.id && styles.enginePillActive]}
                onPress={() => setSearchEngine(eng)}
              >
                <Text style={[styles.engineText, searchEngine.id === eng.id && styles.engineTextActive]}>
                  {eng.name}
                </Text>
              </TouchableOpacity>
            ))}
          </View>

          <Text style={styles.quickAccessTitle}>QUICK ACCESS</Text>
          <View style={styles.grid}>
            {QUICK_LINKS.map((link) => (
              <TouchableOpacity
                key={link.id}
                style={styles.gridItem}
                onPress={() => setUrl(link.url)}
              >
                <Ionicons name={link.icon as any} size={28} color="#e2e2ef" />
                <Text style={styles.gridText}>{link.name}</Text>
              </TouchableOpacity>
            ))}
          </View>
        </View>
      </SafeAreaView>
    </LinearGradient>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1 },
  safeArea: { flex: 1 },
  content: {
    flex: 1,
    alignItems: 'center',
    paddingTop: height * 0.15,
    paddingHorizontal: 20,
  },
  clockText: {
    fontSize: 72,
    color: '#e2e2ef',
    fontFamily: 'serif',
    fontWeight: '300',
  },
  dateText: {
    fontSize: 14,
    color: '#565672',
    marginTop: -10,
    marginBottom: 40,
  },
  searchContainer: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: 'rgba(255,255,255,0.04)',
    borderRadius: 25,
    paddingHorizontal: 15,
    paddingVertical: 12,
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.08)',
    width: '100%',
    maxWidth: 600,
  },
  searchIcon: { marginRight: 10 },
  searchInput: {
    flex: 1,
    color: '#fff',
    fontSize: 16,
  },
  goBtn: {
    backgroundColor: '#7c6af7',
    borderRadius: 20,
    width: 32,
    height: 32,
    alignItems: 'center',
    justifyContent: 'center',
  },
  enginesContainer: {
    flexDirection: 'row',
    marginTop: 20,
    gap: 10,
    flexWrap: 'wrap',
    justifyContent: 'center',
  },
  enginePill: {
    paddingHorizontal: 16,
    paddingVertical: 6,
    borderRadius: 20,
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.08)',
  },
  enginePillActive: {
    backgroundColor: 'rgba(124, 106, 247, 0.2)',
    borderColor: '#7c6af7',
  },
  engineText: {
    color: '#565672',
    fontSize: 12,
  },
  engineTextActive: {
    color: '#7c6af7',
  },
  quickAccessTitle: {
    marginTop: 50,
    color: '#565672',
    fontSize: 11,
    letterSpacing: 2,
    marginBottom: 20,
  },
  grid: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'center',
    gap: 15,
    width: '100%',
    maxWidth: 500,
  },
  gridItem: {
    backgroundColor: 'rgba(255,255,255,0.03)',
    borderRadius: 16,
    padding: 15,
    alignItems: 'center',
    width: 80,
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.05)',
  },
  gridText: {
    color: '#aaa',
    fontSize: 11,
    marginTop: 10,
  },
  browserHeader: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 10,
    paddingVertical: 8,
    backgroundColor: '#110a24',
    borderBottomWidth: 1,
    borderBottomColor: '#222',
  },
  iconBtn: { padding: 10 },
  browserInputContainer: {
    flex: 1,
    backgroundColor: 'rgba(255,255,255,0.06)',
    borderRadius: 20,
    paddingHorizontal: 15,
    paddingVertical: 8,
    marginHorizontal: 10,
  },
  browserInput: {
    color: '#fff',
    fontSize: 14,
  },
});
