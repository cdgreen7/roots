/**
 * Soil sensor calibration: the board saves its sensor's current raw reading as 0% (dry air) or 100% (water).
 * Every sensor reads a little differently, so this makes the soil moisture percentage, and the watering rules
 * that use it, accurate. Works on sensor-only boards too.
 */
import { useState } from 'react';
import { Alert, Pressable, StyleSheet, Text, View } from 'react-native';
import { SoilPoint, calibrateSoil } from '../../api/control';
import { SettingsSection } from './fields';

const STEPS: { point: SoilPoint; label: string; text: string; done: string }[] = [
  {
    point: 'dry',
    label: 'Dry',
    text: '1. Wipe the sensor and hold it in dry air, then tap Dry.',
    done: 'The board saved this as 0%. Check the soil moisture on the Data screen in a few seconds.',
  },
  {
    point: 'wet',
    label: 'Wet',
    text: '2. Put the sensor in a glass of water, up to the line on the sensor, then tap Wet.',
    done: 'The board saved this as 100%. Check the soil moisture on the Data screen in a few seconds.',
  },
];

type Props = {
  plantId: string;
  disabled: boolean;
};

export default function SoilCalibration({ plantId, disabled }: Props) {
  const [busy, setBusy] = useState(false);

  const send = async (point: SoilPoint, done: string) => {
    setBusy(true);
    try {
      await calibrateSoil(plantId, point);
      Alert.alert('Sent', done);
    } catch (e) {
      Alert.alert('Could not calibrate', e instanceof Error ? e.message : 'Something went wrong.');
    } finally {
      setBusy(false);
    }
  };

  const resetDefaults = () =>
    Alert.alert('Reset calibration?', 'The board will go back to its default soil sensor values.', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Reset', style: 'destructive', onPress: () => send('reset', 'The board is using its default soil sensor values again.') },
    ]);

  return (
    <SettingsSection title='Soil sensor calibration'>
      <Text style={styles.intro}>
        {"Every sensor reads a little differently. Calibrate yours so soil moisture is accurate."}
      </Text>
      {STEPS.map(step => (
        <View key={step.point} style={styles.row}>
          <Text style={styles.text}>{step.text}</Text>
          <Pressable
            style={[styles.button, (disabled || busy) && styles.buttonDisabled]}
            disabled={disabled || busy}
            onPress={() => send(step.point, step.done)}
          >
            <Text style={styles.buttonText}>{step.label}</Text>
          </Pressable>
        </View>
      ))}
      <Pressable onPress={resetDefaults} disabled={disabled || busy}>
        <Text style={styles.reset}>Reset to defaults</Text>
      </Pressable>
    </SettingsSection>
  );
}

const styles = StyleSheet.create({
  intro: {
    fontSize: 14,
    color: '#555',
    marginBottom: 8,
  },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 8,
  },
  text: {
    flex: 1,
    fontSize: 15,
    color: '#242444',
    marginRight: 10,
  },
  button: {
    backgroundColor: '#e4d8ce',
    borderRadius: 8,
    paddingVertical: 8,
    paddingHorizontal: 14,
  },
  buttonDisabled: {
    opacity: 0.5,
  },
  buttonText: {
    fontSize: 14,
    fontWeight: '600',
    color: '#68512e',
  },
  reset: {
    fontSize: 14,
    color: '#ff5252',
    textAlign: 'center',
    marginTop: 10,
  },
});