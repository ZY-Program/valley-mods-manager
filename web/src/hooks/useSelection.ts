import { useCallback, useEffect, useMemo, useState } from 'react';
import type { AppState, PackageSummary } from '../types';

export const VIRTUAL_SMAPI_UID = '__virtual_smapi_route_start__';

export type SelectionState = {
  packageKey: string | null;
};

export type UseSelectionResult = {
  selection: SelectionState;
  selectedPackageKey: string | null;
  selectedPackage: PackageSummary | null;
  selectedActionTopKey: string | null;
  selectionRequest: number;
  selectPackage(topKey: string): void;
  clearSelection(): void;
};

export function useSelection(state: AppState | null): UseSelectionResult {
  const [selection, setSelection] = useState<SelectionState>({ packageKey: null });
  const [selectionRequest, setSelectionRequest] = useState(0);

  useEffect(() => {
    if (!state) return;
    setSelection((current) => reconcileSelection(current, state));
  }, [state]);

  const selectPackage = useCallback((topKey: string) => {
    setSelection({ packageKey: topKey });
    setSelectionRequest((request) => request + 1);
  }, []);

  const clearSelection = useCallback(() => {
    setSelection({ packageKey: null });
  }, []);

  const selectedPackageKey = selection.packageKey;
  const selectedPackage = useMemo(
    () => (selectedPackageKey ? state?.packages.find((item) => item.top_key === selectedPackageKey) ?? null : null),
    [selectedPackageKey, state?.packages]
  );
  const selectedActionTopKey = selectedPackage?.top_key ?? null;

  return {
    selection,
    selectedPackageKey,
    selectedPackage,
    selectedActionTopKey,
    selectionRequest,
    selectPackage,
    clearSelection
  };
}

export function reconcileSelection(current: SelectionState, nextState: AppState): SelectionState {
  if (current.packageKey === VIRTUAL_SMAPI_UID) {
    return current;
  }

  const visiblePackageKeys = new Set(nextState.packages.map((item) => item.top_key));

  if (current.packageKey && visiblePackageKeys.has(current.packageKey)) {
    return current;
  }

  return { packageKey: null };
}
