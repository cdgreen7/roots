/**
 * How auto watering runs: the pump runs in short pulses with soak time between them, and gives up
 * (pump fault) after max_pulses if the soil still isn't wet enough.
 */
import { useState } from 'react';
import { Rules } from '../../api/control';
import { NumberField, SettingsSection, parseField, toText, useSaveRules } from './fields';

type Props = {
  plantId: string;
  rules: Rules;
  disabled: boolean;
  onSaved: (rules: Rules) => void;
};

export default function AdvancedWatering({ plantId, rules, disabled, onSaved }: Props) {
  const [pulse, setPulse] = useState(toText(rules.pulse_s));
  const [soak, setSoak] = useState(toText(rules.soak_s));
  const [maxPulses, setMaxPulses] = useState(toText(rules.max_pulses));
  const { saving, save } = useSaveRules(plantId, onSaved);

  // Ranges match the API and firmware.
  const onSave = () => save(() => ({
    pulse_s: parseField(pulse, 'Pump runs for', 1, 30, true),
    soak_s: parseField(soak, 'Wait between', 10, 3600, true),
    max_pulses: parseField(maxPulses, 'Give up after', 1, 50, true),
  }));

  return (
    <SettingsSection title='Advanced watering' onSave={onSave} saving={saving} disabled={disabled}>
      <NumberField label='Pump runs for' hint='Each watering pulse' value={pulse} onChangeText={setPulse} unit='s' />
      <NumberField label='Wait between' hint='Lets the water soak in' value={soak} onChangeText={setSoak} unit='s' />
      <NumberField label='Give up after' hint='Pulses before a pump fault' value={maxPulses}
        onChangeText={setMaxPulses} unit='tries' />
    </SettingsSection>
  );
}