import { useCallback, useEffect, useMemo, useState } from 'react';
import { VIRTUAL_SMAPI_UID } from '../graphPresentation';
import type { AppState, PackageSummary } from '../types';

export type SelectionState = {
  packageKey: string | null;
  componentUid: string | null;
};

export type UseSelectionResult = {
  selection: SelectionState;
  selectedPackageKey: string | null;
  selectedPackage: PackageSummary | null;
  selectedComponentUid: string | null;
  selectedComponent: AppState['nodes'][number] | null;
  selectedActionTopKey: string | null;
  selectionRequest: number;
  selectPackage(topKey: string): void;
  selectComponent(uid: string): void;
  clearComponentSelection(): void;
  clearSelection(): void;
};

export function useSelection(state: AppState | null): UseSelectionResult {
  const [selection, setSelection] = useState<SelectionState>({ packageKey: null, componentUid: null });
  const [selectionRequest, setSelectionRequest] = useState(0);

  useEffect(() => {
    if (!state) return;
    setSelection((current) => reconcileSelection(current, state));
  }, [state]);

  const selectPackage = useCallback((topKey: string) => {
    setSelection({ packageKey: topKey, componentUid: null });
    setSelectionRequest((request) => request + 1);
  }, []);

  const selectComponent = useCallback((uid: string) => {
    const node = state?.nodes.find((item) => item.unique_id === uid);
    if (!node) return;
    setSelection({ packageKey: node.top_dir_key, componentUid: uid });
    setSelectionRequest((request) => request + 1);
  }, [state?.nodes]);

  const clearComponentSelection = useCallback(() => {
    setSelection((current) => ({ packageKey: current.packageKey, componentUid: null }));
  }, []);

  const clearSelection = useCallback(() => {
    setSelection({ packageKey: null, componentUid: null });
  }, []);

  const selectedPackageKey = selection.packageKey;
  const selectedComponentUid = selection.componentUid;
  const graphPackages = state?.graph_packages ?? state?.packages ?? [];
  const selectedPackage = useMemo(
    () => (selectedPackageKey ? graphPackages.find((item) => item.top_key === selectedPackageKey) ?? null : null),
    [selectedPackageKey, graphPackages]
  );
  const selectedComponent = useMemo(
    () => (selectedComponentUid ? state?.nodes.find((item) => item.unique_id === selectedComponentUid) ?? null : null),
    [selectedComponentUid, state?.nodes]
  );
  const selectedActionTopKey = selectedComponent?.top_dir_key ?? selectedPackage?.top_key ?? null;

  return {
    selection,
    selectedPackageKey,
    selectedPackage,
    selectedComponentUid,
    selectedComponent,
    selectedActionTopKey,
    selectionRequest,
    selectPackage,
    selectComponent,
    clearComponentSelection,
    clearSelection
  };
}

export function reconcileSelection(current: SelectionState, nextState: AppState): SelectionState {
  const graphPackages = nextState.graph_packages ?? nextState.packages;
  const packageKeys = new Set(graphPackages.map((item) => item.top_key));
  const virtualKeys = new Set(nextState.layout?.package_route?.virtual_keys ?? []);

  if (current.componentUid) {
    const node = nextState.nodes.find((item) => item.unique_id === current.componentUid);
    if (node && packageKeys.has(node.top_dir_key)) {
      return { packageKey: node.top_dir_key, componentUid: current.componentUid };
    }
    if (current.packageKey && packageKeys.has(current.packageKey)) {
      return { packageKey: current.packageKey, componentUid: null };
    }
  }

  if (current.packageKey === VIRTUAL_SMAPI_UID) {
    return virtualKeys.has(current.packageKey)
      ? { packageKey: current.packageKey, componentUid: null }
      : { packageKey: null, componentUid: null };
  }

  if (current.packageKey && packageKeys.has(current.packageKey)) {
    return { packageKey: current.packageKey, componentUid: null };
  }

  return { packageKey: null, componentUid: null };
}
