import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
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
  /** 만든 여행방을 받는다. isCurrent()가 false면 요청한 뒤 화면을 떠났던 것이므로 화면을 바꾸지 않는다. */
  onCreated: (response: CreateTripResponse, isCurrent: () => boolean) => void | Promise<void>;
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
  const [notice, setNotice] = useState<string | null>(null);
  const submitLock = useRef(false);
  /** 화면을 떠날 때마다 1씩 올린다. 요청을 보낼 때의 값과 다르면 그 요청의 응답으로 화면을 바꾸지 않는다. */
  const leaveCount = useRef(0);

  // 화면을 떠나면(다른 화면이 위에 열림, 뒤로 가기) 진행 중인 요청의 잠금을 풀어 돌아왔을 때 폼을 쓸 수 있게 한다.
  useFocusEffect(
    useCallback(
      () => () => {
        leaveCount.current += 1;
        submitLock.current = false;
        setSubmitting(false);
      },
      [],
    ),
  );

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
    setNotice(null);
    if (Object.keys(errors).length > 0) return;

    submitLock.current = true;
    setSubmitting(true);
    const sentAt = leaveCount.current;
    const isCurrent = () => sentAt === leaveCount.current;
    try {
      const result = await createTrip(input);
      await onCreated(result, isCurrent);
      if (!isCurrent()) {
        // 떠난 사이 만들어진 여행방이다. 같은 여행방을 또 만들지 않도록 알린다.
        setNotice('이전에 요청한 여행방을 만들었어요. 여행방 목록에서 확인할 수 있어요.');
      }
    } catch (error) {
      if (!isCurrent()) return;
      const field =
        error instanceof ApiError && error.code === 'INVALID_INPUT'
          ? tripFieldFromApi(error.field)
          : null;
      if (field) {
        setFieldErrors({ [field]: errorGuidance(error) });
      } else {
        setError(errorGuidance(error));
      }
      submitLock.current = false;
      setSubmitting(false);
    }
  }

  function clearFieldError(field: keyof TripFieldErrors) {
    setFieldErrors((current) => ({ ...current, [field]: undefined }));
  }

  function selectRegion(region: RegionSelection) {
    setSelection(region);
    clearFieldError('region_name');
  }

  /** 입력을 고치면 그 입력란의 오류를 지운다. */
  function edit(field: keyof TripFieldErrors, setValue: (value: string) => void) {
    return (value: string) => {
      setValue(value);
      clearFieldError(field);
    };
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
        onChangeText={edit('name', setName)}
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
              disabled={submitting}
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
              selected={selection !== 'custom' && selection?.code === region.code}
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
            onChangeText={edit('region_name', setCustomRegion)}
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
        onChangeText={edit('start_date', setStartDate)}
        error={fieldErrors.start_date}
        editable={!submitting}
      />
      <TripField
        label="종료일 (선택)"
        placeholder="YYYY-MM-DD"
        value={endDate}
        onChangeText={edit('end_date', setEndDate)}
        error={fieldErrors.end_date}
        editable={!submitting}
      />
      <TripField
        label="내 닉네임"
        value={nickname}
        onChangeText={edit('nickname', setNickname)}
        error={fieldErrors.nickname}
        editable={!submitting}
      />
      {error ? (
        <Text accessibilityRole="alert" style={styles.error}>
          {error}
        </Text>
      ) : null}
      {notice ? (
        <Text accessibilityLiveRegion="polite" style={styles.label}>
          {notice}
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
