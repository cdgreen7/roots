/**
 * Remove plant: deletes the plant and its history, and frees its board so it can be added again
 * (to this account or another). Works whether or not the board is online.
 */
import { useState } from 'react';
import { Alert, Pressable, StyleSheet, Text } from 'react-native';
import { useRouter } from 'expo-router';
import { removePlant } from '../../api/control';
import { usePlants } from '../../app/context';

type Props = {
  plantId: string;
  plantName: string;
};

export default function RemovePlant({ plantId, plantName }: Props) {
  const router = useRouter();
  const { loadPlants } = usePlants();
  const [busy, setBusy] = useState(false);

  const remove = async () => {
    setBusy(true);
    try {
      await removePlant(plantId);
      router.back();          // leave this screen first, since the plant is gone
      await loadPlants(true); // so Home, Data and Profile drop it straight away
    } catch (e) {
      setBusy(false);
      Alert.alert('Could not remove plant', e instanceof Error ? e.message : 'Something went wrong.');
    }
  };

  const confirm = () =>
    Alert.alert(
      `Remove ${plantName}?`,
      'This deletes its readings and history. The board keeps running and can be added again afterwards.',
      [
        { text: 'Cancel', style: 'cancel' },
        { text: 'Remove', style: 'destructive', onPress: remove },
      ],
    );

  return (
    <Pressable style={styles.button} onPress={confirm} disabled={busy}>
      <Text style={styles.text}>{busy ? 'Removing...' : 'Remove plant'}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    alignItems: 'center',
    padding: 14,
    marginTop: 8,
    marginBottom: 40,
  },
  text: {
    color: '#ff5252',
    fontSize: 16,
    fontWeight: '600',
  },
});