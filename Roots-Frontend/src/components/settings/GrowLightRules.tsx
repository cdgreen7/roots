/**
 * Grow light schedule: on at light_on_hour for light_on_hours hours each day (board's local time, Alaska).
 */
import { useState } from 'react';
import { Rules } from '../../api/control';
import { NumberField, SettingsSection, ToggleRow, parseField, toText, useSaveRules } from './fields';

type Props = {
  plantId: string;
  rules: Rules;
  disabled: boolean;
  onSaved: (rules: Rules) => void;
};

export default function GrowLightRules({ plantId, rules, disabled, onSaved }: Props) {
  const [auto, setAuto] = useState(rules.grow_light_auto ?? false);
  const [onHour, setOnHour] = useState(toText(rules.light_on_hour));
  const [onHours, setOnHours] = useState(toText(rules.light_on_hours));
  const { saving, save } = useSaveRules(plantId, onSaved);

  const onSave = () => save(() => ({
    grow_light_auto: auto,
    light_on_hour: parseField(onHour, 'Turn on at', 0, 23, true),
    light_on_hours: parseField(onHours, 'Stay on for', 0, 24, true),
  }));

  return (
    <SettingsSection title='Grow light' onSave={onSave} saving={saving} disabled={disabled}>
      <ToggleRow label='Use schedule' value={auto} onValueChange={setAuto} />
      <NumberField label='Turn on at' hint='Hour of the day, 0-23 (7 = 7 AM, 19 = 7 PM)' value={onHour}
        onChangeText={setOnHour} unit=':00' />
      <NumberField label='Stay on for' value={onHours} onChangeText={setOnHours} unit='hrs' />
    </SettingsSection>
  );
}