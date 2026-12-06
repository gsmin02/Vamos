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
import { ApiError } from '@/api/errors';
import type { CreateTripResponse, Region } from '@/api/types';

import {
  trimTripDate,
  trimTripText,
  tripFieldFromApi,
  validateTrip,
  type TripFieldErrors,
} from './create-trip-validation';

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
  const [fieldErrors, setFieldErrors] = useState<TripFieldErrors>({});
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
    if (submitLock.current) return;
    const input = {
      name: trimTripText(name),
      nickname: trimTripText(nickname),
      region_name: selection === 'custom' ? trimTripText(customRegion) : (selection?.name ?? ''),
      region_code: selection === 'custom' ? null : (selection?.code ?? null),
      start_date: trimTripDate(startDate),
      end_date: trimTripDate(endDate),
    };
    const errors = validateTrip(input);
    setFieldErrors(errors);
    setError(null);
    if (Object.keys(errors).length > 0) return;

    submitLock.current = true;
    setSubmitting(true);
    try {
      const result = await createTrip(input);
      await onCreated(result);
    } catch (error) {
      const field =
        error instanceof ApiError && error.status === 422 ? tripFieldFromApi(error.field) : null;
      if (field) {
        setFieldErrors({ [field]: errorGuidance(error) });
      } else {
        setError(errorGuidance(error));
      }
      submitLock.current = false;
      setSubmitting(false);
    }
  }

  function selectRegion(region: RegionSelection) {
    setSelection(region);
    setFieldErrors((current) => ({ ...current, region_name: undefined }));
  }

  const regions = regionState && 'regions' in regionState ? regionState.regions : [];

  return (
    <ScrollView
      contentContainerStyle={styles.content}
      keyboardShouldPersistTaps="handled"
      style={styles.screen}
    >
      <TripField
        label="여행방 이름"
        value={name}
        onChangeText={setName}
        error={fieldErrors.name}
        editable={!submitting}
      />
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
              onPress={() => selectRegion(region)}
            />
          ))}
          <RegionOption
            label="직접 입력"
            selected={selection === 'custom'}
            disabled={submitting}
            onPress={() => selectRegion('custom')}
          />
        </View>
        {selection === 'custom' ? (
          <TripField
            label="지역 이름"
            value={customRegion}
            onChangeText={setCustomRegion}
            error={fieldErrors.region_name}
            editable={!submitting}
          />
        ) : (
          <FieldError label="지역" error={fieldErrors.region_name} />
        )}
      </View>
      <TripField
        label="시작일 (선택)"
        placeholder="YYYY-MM-DD"
        value={startDate}
        onChangeText={setStartDate}
        error={fieldErrors.start_date}
        editable={!submitting}
      />
      <TripField
        label="종료일 (선택)"
        placeholder="YYYY-MM-DD"
        value={endDate}
        onChangeText={setEndDate}
        error={fieldErrors.end_date}
        editable={!submitting}
      />
      <TripField
        label="내 닉네임"
        value={nickname}
        onChangeText={setNickname}
        error={fieldErrors.nickname}
        editable={!submitting}
      />
      {error ? (
        <Text accessibilityRole="alert" style={styles.error}>
          {error}
        </Text>
      ) : null}
      <Button title={submitting ? '만드는 중' : '만들기'} onPress={submit} disabled={submitting} />
    </ScrollView>
  );
}

function TripField({ label, error, ...input }: TextInputProps & { label: string; error?: string }) {
  return (
    <View style={styles.field}>
      <Text style={styles.label}>{label}</Text>
      <TextInput
        {...input}
        accessibilityLabel={label}
        placeholderTextColor="#52647a"
        style={[styles.input, error && styles.invalidInput]}
      />
      <FieldError label={label} error={error} />
    </View>
  );
}

function FieldError({ label, error }: { label: string; error?: string }) {
  if (!error) return null;
  return (
    <Text
      accessibilityLabel={`${label} 오류. ${error}`}
      accessibilityRole="alert"
      style={styles.error}
    >
      {error}
    </Text>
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
  invalidInput: { borderColor: '#9d241f' },
  error: { color: '#9d241f' },
});
