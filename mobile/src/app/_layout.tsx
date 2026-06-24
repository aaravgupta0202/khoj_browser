import { Stack } from 'expo-router';

export default function Layout() {
  return (
    <Stack screenOptions={{ 
      headerShown: false,
      contentStyle: { backgroundColor: '#0b0b16' }
    }}>
      <Stack.Screen name="index" />
    </Stack>
  );
}
