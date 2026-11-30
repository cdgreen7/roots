import { useEffect, useState } from 'react';
import { ActivityIndicator, View } from 'react-native';
import { Redirect } from 'expo-router';
import { restoreSession } from '../api/session';

/*
  Index is the first screen. It checks for a saved session and goes straight to the app if the user
  is still signed in, or to the login screen if not.
*/
export default function Index() {
  const [signedIn, setSignedIn] = useState<boolean | null>(null);

  useEffect(() => {
    restoreSession().then(setSignedIn);
  }, []);

  if (signedIn === null) {
    return (
      <View style={{ flex: 1, justifyContent: 'center', alignItems: 'center' }}>
        <ActivityIndicator />
      </View>
    );
  }
  return <Redirect href={signedIn ? '/(tabs)' : '/login'} />;
}