import { useCallback, useEffect, useState } from 'react';
import { ActivityIndicator, RefreshControl, ScrollView, StyleSheet, Text, View } from 'react-native';
import { Stack, useLocalSearchParams } from 'expo-router';
import { globalStyles } from '@/styles/global';
import { ActuatorState, Rules, getActuators, getRules } from '../../api/control';
import { usePlants } from '../context';
import PumpFaultBanner from '../../components/settings/PumpFaultBanner';
import ActuatorControls from '../../components/settings/ActuatorControls';
import WateringRules from '../../components/settings/WateringRules';
import FanRules from '../../components/settings/FanRules';
import GrowLightRules from '../../components/settings/GrowLightRules';
import AdvancedWatering from '../../components/settings/AdvancedWatering';
import SoilCalibration from '../../components/settings/SoilCalibration';
import RemovePlant from '../../components/settings/RemovePlant';


/*
  PlantSettingsScreen shows a plant's actuators and automation rules, as its board last reported them.
  Changes are sent to the board, so they only work while it's online.
*/
export default function PlantSettingsScreen() {
  const { plantId } = useLocalSearchParams<{ plantId: string }>();
  const { plants, loadPlants } = usePlants();
  const plant = plants.find(p => p.id === plantId);

  const [rules, setRules] = useState<Rules | null>(null);
  const [actuators, setActuators] = useState<ActuatorState | null>(null);
  const [loading, setLoading] = useState(true);

  // showSettings puts fetched settings on screen.
  const showSettings = (settings: { rules: Rules | null; actuators: ActuatorState | null }) => {
    setRules(settings.rules);
    setActuators(settings.actuators);
    setLoading(false);
  };

  // fetchSettings gets rules and actuator state. Either can 404 until the board has reported it; that just leaves it null.
  const fetchSettings = useCallback(async () => {
    const [r, a] = await Promise.allSettled([getRules(plantId), getActuators(plantId)]);
    return {
      rules: r.status === 'fulfilled' ? r.value : null,
      actuators: a.status === 'fulfilled' ? a.value : null,
    };
  }, [plantId]);

  // load fetches the settings and shows them. Used after a command and on pull-to-refresh.
  const load = useCallback(async () => {
    showSettings(await fetchSettings());
  }, [fetchSettings]);

  // First load when the screen opens. State is only set once the request finishes.
  useEffect(() => {
    let cancelled = false; // ignore the answer if the screen closes first
    fetchSettings().then(settings => {
      if (!cancelled) {
        showSettings(settings);
      }
      return () => { cancelled = true; };
    });
    return () => { cancelled = true; };
  }, [fetchSettings]);

  const refresh = useCallback(async () => {
    setLoading(true);
        await Promise.all([load(), loadPlants(true)]); // quietly update the online status
  }, [load, loadPlants]);

  // The board reports its new state a moment after a command; reload then.
  const refreshSoon = useCallback(() => {
    setTimeout(load, 1500);
  }, [load]);

  if (!plant) {
    return (
      <View style={globalStyles.container}>
        <Text style={styles.notice}>Plant not found.</Text>
      </View>
    );
  }

  const offline = !plant.online;

  // Changes whenever the board reports different rules, so the rule forms start over with the new values.
  // Each form adds its own prefix, because sibling keys must be unique.
  const rulesKey = JSON.stringify(rules);

  return (
    <ScrollView
      style={[globalStyles.container, styles.container]}
      refreshControl={<RefreshControl refreshing={loading} onRefresh={refresh} />}
    >
      <Stack.Screen options={{ title: `${plant.name} settings` }} />

      {offline && (
        <Text style={styles.offline}>
          {"The board is offline. Settings can be changed once it reconnects."} 
        </Text>
      )}
      <SoilCalibration plantId={plant.id} disabled={offline} />
      {!plant.has_actuators ? (
        <Text style={styles.notice}>
          {"This board only has sensors, so there is nothing to control. Watering schedules are on the Schedule tab."}
        </Text>
      ) : loading && !rules && !actuators ? (
        <ActivityIndicator style={styles.spinner} />
      ) : (
        <>
          {actuators?.pump_fault && ( <PumpFaultBanner plantId={plant.id} disabled={offline} onReset={refreshSoon} /> )}
          <ActuatorControls plantId={plant.id} state={actuators} disabled={offline} onChanged={refreshSoon} />
          {rules ? (
            <>
              <WateringRules key={`watering-${rulesKey}`} plantId={plant.id} rules={rules} disabled={offline} onSaved={setRules} />
              <FanRules key={`fan-${rulesKey}`} plantId={plant.id} rules={rules} disabled={offline} onSaved={setRules} />
              <GrowLightRules key={`light-${rulesKey}`} plantId={plant.id} rules={rules} disabled={offline} onSaved={setRules} />
              <AdvancedWatering key={`advanced-${rulesKey}`} plantId={plant.id} rules={rules} disabled={offline} onSaved={setRules} />
            </>
          ) : (
            <Text style={styles.notice}>
              {"The board hasn't reported its rules yet. Pull down to refresh once it's online."}
            </Text>
          )}
        </>
      )}
      <RemovePlant plantId={plant.id} plantName={plant.name} />
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  container: {
    paddingTop: 16,
  },
  offline: {
    backgroundColor: '#FFF5EE',
    color: '#FF6B35',
    fontSize: 15,
    padding: 12,
    borderRadius: 10,
    marginBottom: 16,
  },
  notice: {
    fontSize: 16,
    color: '#68512e',
    marginTop: 16,
  },
  spinner: {
    marginTop: 40,
  },
});