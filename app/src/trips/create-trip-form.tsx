import { useEffect, useRef, useState } from 'react';
import {
  ActivityIndicator,
  Button,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
} from 'react-native';

import { createTrip, listRegions } from '@/api/endpoints';
import { errorGuidance } from '@/api/error-guidance';
import type { CreateTripResponse, Region } from '@/api/types';

type RegionState = { regions: Region[] } | { error: string } | null;
type RegionSelection = Region | 'custom' | null;

export function CreateTripForm({
  onCreated,
}: {
  onCreated: (response: CreateTripResponse) => void | Promise<void>;
}) {
  const [name, setName] = useState('');
  const [nickname, setNickname] = useState('');
  const [startDate, setStartDate] = useState('');
  const [endDate, setEndDate] = useState('');
  const [customRegion, setCustomRegion] = useState('');
  const [selection, setSelection] = useState<RegionSelection>(null);
  const [regionState, setRegionState] = useState<RegionState>(null);
  const [regionAttempt, setRegionAttempt] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const submitLock = useRef(false);

  useEffect(() => {
    let active = true;
    listRegions().then(
      ({ regions }) => {
        if (active) setRegionState({ regions });
      },
      (error: unknown) => {
        if (active) setRegionState({ error: errorGuidance(error) });
      },
    );
    return () => {
      active = false;
    };
  }, [regionAttempt]);

  async function submit() {
    if (submitLock.current || selection === null) return;
    submitLock.current = true;
    setSubmitting(true);
    setError(null);
    try {
      const result = await createTrip({
        name: name.trim(),
        nickname: nickname.trim(),
        region_name: selection === 'custom' ? customRegion.trim() : selection.name,
        region_code: selection === 'custom' ? null : selection.code,
        start_date: startDate.trim() || null,
        end_date: endDate.trim() || null,
      });
      await onCreated(result);
    } catch (error) {
      setError(errorGuidance(error));
      submitLock.current = false;
      setSubmitting(false);
    }
  }

  const regions = regionState && 'regions' in regionState ? regionState.regions : [];

  return (
    <ScrollView
      contentContainerStyle={styles.content}
      keyboardShouldPersistTaps="handled"
      style={styles.screen}
    >
      <TripField label="여행방 이름" value={name} onChangeText={setName} editable={!submitting} />
      <View style={styles.field}>
        <Text style={styles.label}>지역</Text>
        {regionState === null ? <ActivityIndicator accessibilityLabel="지역 불러오는 중" /> : null}
        {regionState && 'error' in regionState ? (
          <>
            <Text style={styles.error} accessibilityRole="alert">
              {regionState.error}
            </Text>
            <Button
              title="지역 다시 불러오기"
              onPress={() => {
                setRegionState(null);
                setRegionAttempt(regionAttempt + 1);
              }}
            />
          </>
        ) : null}
        <View style={styles.regions} accessibilityRole="radiogroup">
          {regions.map((region) => (
            <RegionOption
              key={region.code}
              label={region.name}
              selected={selection === region}
              disabled={submitting}
              onPress={() => setSelection(region)}
            />
          ))}
          <RegionOption
            label="직접 입력"
            selected={selection === 'custom'}
            disabled={submitting}
            onPress={() => setSelection('custom')}
          />
        </View>
        {selection === 'custom' ? (
          <TripField
            label="지역 이름"
            value={customRegion}
            onChangeText={setCustomRegion}
            editable={!submitting}
          />
        ) : null}
      </View>
      <TripField
        label="시작일 (선택)"
        placeholder="YYYY-MM-DD"
        value={startDate}
        onChangeText={setStartDate}
        editable={!submitting}
      />
      <TripField
        label="종료일 (선택)"
        placeholder="YYYY-MM-DD"
        value={endDate}
        onChangeText={setEndDate}
        editable={!submitting}
      />
      <TripField
        label="내 닉네임"
        value={nickname}
        onChangeText={setNickname}
        editable={!submitting}
      />
      {error ? (
        <Text accessibilityRole="alert" style={styles.error}>
          {error}
        </Text>
      ) : null}
      <Button
        title={submitting ? '만드는 중' : '만들기'}
        onPress={submit}
        disabled={submitting || selection === null}
      />
    </ScrollView>
  );
}

function TripField({ label, ...input }: TextInputProps & { label: string }) {
  return (
    <View style={styles.field}>
      <Text style={styles.label}>{label}</Text>
      <TextInput
        {...input}
        accessibilityLabel={label}
        placeholderTextColor="#52647a"
        style={styles.input}
      />
    </View>
  );
}

function RegionOption({
  label,
  selected,
  disabled,
  onPress,
}: {
  label: string;
  selected: boolean;
  disabled: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      accessibilityRole="radio"
      accessibilityState={{ selected, disabled }}
      disabled={disabled}
      onPress={onPress}
      style={[styles.region, selected && styles.selectedRegion]}
    >
      <Text style={selected ? styles.selectedText : styles.label}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: '#f3f6fa' },
  content: { gap: 20, padding: 20 },
  field: { gap: 8 },
  label: { color: '#182a40', fontSize: 15, fontWeight: '600' },
  input: {
    backgroundColor: '#fff',
    borderColor: '#a0afc2',
    borderRadius: 8,
    borderWidth: 1,
    color: '#182a40',
    fontSize: 16,
    minHeight: 48,
    paddingHorizontal: 12,
  },
  regions: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  region: {
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: '#fff',
    borderColor: '#a0afc2',
    borderRadius: 8,
    borderWidth: 1,
    minHeight: 44,
    paddingHorizontal: 12,
  },
  selectedRegion: { backgroundColor: '#1456ad', borderColor: '#1456ad' },
  selectedText: { color: '#fff', fontSize: 15, fontWeight: '600' },
  error: { color: '#9d241f' },
});
