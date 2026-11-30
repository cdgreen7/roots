/**
 * Auto watering: water when the soil is drier than soil_min, stop at soil_target.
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

export default function WateringRules({ plantId, rules, disabled, onSaved }: Props) {
  const [auto, setAuto] = useState(rules.water_pump_auto ?? false);
  const [soilMin, setSoilMin] = useState(toText(rules.soil_min));
  const [soilTarget, setSoilTarget] = useState(toText(rules.soil_target));
  const { saving, save } = useSaveRules(plantId, onSaved);

  const onSave = () => save(() => {
    const soil_min = parseField(soilMin, 'Water below', 0, 100);
    const soil_target = parseField(soilTarget, 'Stop at', 0, 100);
    if (soil_target <= soil_min) throw new Error('"Stop at" must be higher than "Water below".');
    return { water_pump_auto: auto, soil_min, soil_target };
  });

  return (
    <SettingsSection title='Watering' onSave={onSave} saving={saving} disabled={disabled}>
      <ToggleRow label='Water automatically' value={auto} onValueChange={setAuto} />
      <NumberField label='Water below' hint='Soil moisture that starts watering' value={soilMin}
        onChangeText={setSoilMin} unit='%' />
      <NumberField label='Stop at' hint='Soil moisture that stops watering' value={soilTarget}
        onChangeText={setSoilTarget} unit='%' />
    </SettingsSection>
  );
}