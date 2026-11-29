/**
 * Auto fan: on when it's hotter than temp_max or more humid than humidity_max.
 * The board uses °C; this screen shows °F and converts when saving.
 */
import { useState } from 'react';
import { Rules } from '../../api/control';
import { cToF, fToC } from '../../utils/units';
import { NumberField, SettingsSection, ToggleRow, parseField, toText, useSaveRules } from './fields';

type Props = {
  plantId: string;
  rules: Rules;
  disabled: boolean;
  onSaved: (rules: Rules) => void;
};

export default function FanRules({ plantId, rules, disabled, onSaved }: Props) {
  const [auto, setAuto] = useState(rules.fan_auto ?? false);
  const [tempMax, setTempMax] = useState(toText(cToF(rules.temp_max)));
  const [humidityMax, setHumidityMax] = useState(toText(rules.humidity_max));
  const { saving, save } = useSaveRules(plantId, onSaved);

  // 32-140 °F is the board's 0-60 °C range.
  const onSave = () => save(() => ({
    fan_auto: auto,
    temp_max: fToC(parseField(tempMax, 'Too hot', 32, 140)),
    humidity_max: parseField(humidityMax, 'Too humid', 0, 100),
  }));

  return (
    <SettingsSection title='Fan' onSave={onSave} saving={saving} disabled={disabled}>
      <ToggleRow label='Run fan automatically' value={auto} onValueChange={setAuto} />
      <NumberField label='Too hot' hint='Fan turns on above this' value={tempMax}
        onChangeText={setTempMax} unit='°F' />
      <NumberField label='Too humid' hint='Fan turns on above this' value={humidityMax}
        onChangeText={setHumidityMax} unit='%' />
    </SettingsSection>
  );
}