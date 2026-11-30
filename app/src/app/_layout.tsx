import { useEffect } from 'react';
import { Alert } from 'react-native';
import { Stack, useRouter } from 'expo-router';
import { PlantProvider, usePlants } from './context';
import { setUnauthorizedHandler } from '../api/client';
import { signOut } from '../api/session';

/*
  SessionExpiryHandler signs the user out and returns to login if the server rejects their token
  (tokens last a week), instead of leaving every screen showing errors. Renders nothing.
*/
function SessionExpiryHandler() {
  const router = useRouter();
  const { setPlants } = usePlants();

  useEffect(() => {
    setUnauthorizedHandler(() => {
      signOut();
      setPlants([]);
      router.replace('/login');
      Alert.alert('Signed out', 'Your session expired. Please sign in again.');
    });
    return () => setUnauthorizedHandler(null);
  }, [router, setPlants]);

  return null;
}

export default function RootLayout() {
  // PlantProvider wraps every screen, so screens outside the tabs (like Add device) share the same plant list.
  return (
    <PlantProvider>
      <SessionExpiryHandler />
      <Stack screenOptions={{ headerShown: false }}>
        <Stack.Screen name='login' />
        <Stack.Screen name='(tabs)' />
        <Stack.Screen name='add-device' options={{ presentation: 'modal', headerShown: true, title: 'Add device', headerTransparent: false }} />
        <Stack.Screen name='settings/[plantId]' options={{ headerShown: true, title: 'Plant settings', headerBackTitle: 'Back', headerTransparent: false }} />
      </Stack>
    </PlantProvider>
  );
}