/**
 * The signed-in account. The token and account are kept in memory for requests (see client.ts) and saved
 * in the phone's secure storage (Keychain on iOS), so users stay signed in when the app restarts.
 */
import * as SecureStore from 'expo-secure-store';
import { ApiError, apiRequest, setAuthToken } from './client';

export type User = {
  id: string;
  username: string;
  name: string;
  email: string;
  created_at: string;
};

const TOKEN_KEY = 'roots.token';
const USER_KEY = 'roots.user';

let currentUser: User | null = null;

// getCurrentUser returns the signed-in account, or null if no one is signed in.
export function getCurrentUser() {
  return currentUser;
}

// saveSession signs in: keeps the token and account in memory and saves them on the phone.
export async function saveSession(token: string, user: User) {
  setAuthToken(token);
  currentUser = user;
  try {
    await SecureStore.setItemAsync(TOKEN_KEY, token);
    await SecureStore.setItemAsync(USER_KEY, JSON.stringify(user));
  } catch {
    // Saving failed (e.g. on web, which has no secure storage): still signed in until the app closes.
  }
}

/*
  restoreSession loads a saved session when the app starts. Returns true if the user is still signed in.
  A token the server rejects (expired) is cleared. If the server can't be reached, the saved session is
  kept, so the app opens signed in and shows its usual connection errors.
*/
export async function restoreSession(): Promise<boolean> {
  let token: string | null = null;
  let userJson: string | null = null;
  try {
    token = await SecureStore.getItemAsync(TOKEN_KEY);
    userJson = await SecureStore.getItemAsync(USER_KEY);
  } catch {
    return false;
  }
  if (!token || !userJson) return false;

  setAuthToken(token);
  try {
    currentUser = JSON.parse(userJson) as User;
  } catch {
    await signOut();
    return false;
  }

  try {
    await apiRequest('/plants'); // cheap check that the token still works
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) {
      await signOut();
      return false;
    }
  }
  return true;
}

// signOut forgets the token and account, in memory and on the phone.
export async function signOut() {
  setAuthToken(null);
  currentUser = null;
  try {
    await SecureStore.deleteItemAsync(TOKEN_KEY);
    await SecureStore.deleteItemAsync(USER_KEY);
  } catch {
    // Nothing saved to delete.
  }
}