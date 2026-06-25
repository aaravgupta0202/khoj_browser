/**
 * Khoj Mobile — _layout.tsx
 * 
 * React Native view / Expo Router entry point.
 */

import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';

export default function Layout() {
  return (
    <>
      <StatusBar style="light" backgroundColor="#0f0f1a" />
      <Stack screenOptions={{ 
        headerShown: false,
        contentStyle: { backgroundColor: '#0b0b16' }
      }}>
        <Stack.Screen name="index" />
      </Stack>
    </>
  );
}
