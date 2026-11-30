/**
 * Shown when the board stopped auto watering because the soil didn't get wetter (POST /pump_reset clears it).
 */
import { useState } from 'react';
import { Alert, Pressable, StyleSheet, Text, View } from 'react-native';
import { pumpReset } from '../../api/control';

type Props = {
  plantId: string;
  disabled: boolean;
  onReset: () => void;
};

export default function PumpFaultBanner({ plantId, disabled, onReset }: Props) {
  const [busy, setBusy] = useState(false);

  const reset = async () => {
    setBusy(true);
    try {
      await pumpReset(plantId);
      onReset();
    } catch (e) {
      Alert.alert('Could not reset the pump', e instanceof Error ? e.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={styles.banner}>
      <Text style={styles.title}>Auto watering stopped</Text>
      <Text style={styles.text}>
        The soil stayed dry after watering. Check the reservoir and tubing, then reset the pump.
      </Text>
      <Pressable
        style={[styles.button, (disabled || busy) && styles.buttonDisabled]}
        onPress={reset}
        disabled={disabled || busy}
      >
        <Text style={styles.buttonText}>Reset pump</Text>
      </Pressable>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    backgroundColor: '#FFF5EE',
    borderRadius: 14,
    padding: 16,
    marginBottom: 16,
  },
  title: {
    fontSize: 18,
    fontWeight: '700',
    color: '#FF6B35',
  },
  text: {
    fontSize: 15,
    color: '#68512e',
    marginTop: 4,
  },
  button: {
    backgroundColor: '#FF6B35',
    borderRadius: 10,
    paddingVertical: 10,
    alignItems: 'center',
    marginTop: 12,
  },
  buttonDisabled: {
    opacity: 0.5,
  },
  buttonText: {
    color: '#fff',
    fontSize: 16,
    fontWeight: '600',
  },
});