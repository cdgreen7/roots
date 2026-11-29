/**
 * Manual control of the pump, grow light and fan (POST /actuators).
 * "Auto" hands an actuator back to the board's rules.
 */
import { useState } from 'react';
import { Alert, Pressable, StyleSheet, Text, View } from 'react-native';
import { ActuatorMode, ActuatorName, ActuatorState, setActuator } from '../../api/control';
import { SettingsSection } from './fields';

// How long "Water now" runs the pump. The board caps every run at 30 seconds.
const WATER_NOW_S = 5;

type Button = { label: string; mode: ActuatorMode; durationS?: number };

const ACTUATORS: { name: ActuatorName; label: string; buttons: Button[] }[] = [
  {
    name: 'water_pump',
    label: 'Water pump',
    buttons: [
      { label: `Water ${WATER_NOW_S}s`, mode: 'on', durationS: WATER_NOW_S },
      { label: 'Stop', mode: 'off' },
      { label: 'Auto', mode: 'auto' },
    ],
  },
  {
    name: 'grow_light',
    label: 'Grow light',
    buttons: [{ label: 'On', mode: 'on' }, { label: 'Off', mode: 'off' }, { label: 'Auto', mode: 'auto' }],
  },
  {
    name: 'fan',
    label: 'Fan',
    buttons: [{ label: 'On', mode: 'on' }, { label: 'Off', mode: 'off' }, { label: 'Auto', mode: 'auto' }],
  },
];

type Props = {
  plantId: string;
  state: ActuatorState | null; // null until the board has reported it
  disabled: boolean;
  onChanged: () => void;
};

export default function ActuatorControls({ plantId, state, disabled, onChanged }: Props) {
  const [busy, setBusy] = useState<ActuatorName | null>(null);

  const send = async (actuator: ActuatorName, button: Button) => {
    setBusy(actuator);
    try {
      await setActuator(plantId, actuator, button.mode, button.durationS);
      onChanged();
    } catch (e) {
      Alert.alert('Could not send command', e instanceof Error ? e.message : 'Something went wrong.');
    } finally {
      setBusy(null);
    }
  };

  return (
    <SettingsSection title='Controls'>
      {ACTUATORS.map(({ name, label, buttons }) => {
        const on = state?.[name];
        return (
          <View key={name} style={styles.row}>
            <View style={styles.labelBox}>
              <Text style={styles.label}>{label}</Text>
              <Text style={[styles.state, on && styles.stateOn]}>
                {on == null ? 'Unknown' : on ? 'On' : 'Off'}
              </Text>
            </View>
            {buttons.map(button => (
              <Pressable
                key={button.label}
                style={[styles.button, (disabled || busy !== null) && styles.buttonDisabled]}
                disabled={disabled || busy !== null}
                onPress={() => send(name, button)}
              >
                <Text style={styles.buttonText}>{button.label}</Text>
              </Pressable>
            ))}
          </View>
        );
      })}
    </SettingsSection>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: 8,
  },
  labelBox: {
    flex: 1,
  },
  label: {
    fontSize: 16,
    color: '#242444',
  },
  state: {
    fontSize: 13,
    color: '#777',
  },
  stateOn: {
    color: '#27641f',
    fontWeight: '600',
  },
  button: {
    backgroundColor: '#e4d8ce',
    borderRadius: 8,
    paddingVertical: 8,
    paddingHorizontal: 10,
    marginLeft: 6,
  },
  buttonDisabled: {
    opacity: 0.5,
  },
  buttonText: {
    fontSize: 14,
    fontWeight: '600',
    color: '#68512e',
  },
});