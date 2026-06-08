import { useCallback, useEffect, useMemo, useState } from 'react';
import type { AppState, ModNode, PackageSummary } from '../types';

export const VIRTUAL_SMAPI_UID = '__virtual_smapi_route_start__';

export type SelectionState = {
  packageKey: string | null;
  uid: string | null;
};

export type UseSelectionResult = {
  selection: SelectionState;
  selectedUid: string | null;
  selectedPackageKey: string | null;
  selectedNode: ModNode | null;
  selectedPackage: PackageSummary | null;
  selectedActionTopKey: string | null;
  selectionRequest: number;
  selectPackage(topKey: string, firstUid?: string | null): void;
  selectNode(uid: string): void;
  clearNodeSelection(): void;
  clearSelection(): void;
};

export function useSelection(state: AppState | null): UseSelectionResult {
  const [selection, setSelection] = useState<SelectionState>({ packageKey: null, uid: null });
  const [selectionRequest, setSelectionRequest] = useState(0);
  const nodeMap = useMemo(() => new Map((state?.nodes ?? []).map((node) => [node.unique_id, node])), [state?.nodes]);

  useEffect(() => {
    if (!state) return;
    setSelection((current) => reconcileSelection(current, state));
  }, [state]);

  const selectPackage = useCallback((topKey: string, firstUid: string | null = null) => {
    setSelection({ packageKey: topKey, uid: firstUid });
    if (firstUid) {
      setSelectionRequest((request) => request + 1);
    }
  }, []);

  const selectNode = useCallback(
    (uid: string) => {
      if (uid === VIRTUAL_SMAPI_UID) {
        setSelection({ packageKey: null, uid });
        setSelectionRequest((request) => request + 1);
        return;
      }

      const node = nodeMap.get(uid);
      if (!node || !state?.packages.some((item) => item.top_key === node.top_dir_key)) {
        setSelection((current) => ({ packageKey: current.packageKey, uid: null }));
        return;
      }

      setSelection({ packageKey: node.top_dir_key, uid });
      setSelectionRequest((request) => request + 1);
    },
    [nodeMap, state?.packages]
  );

  const clearNodeSelection = useCallback(() => {
    setSelection((current) => ({ ...current, uid: null }));
  }, []);

  const clearSelection = useCallback(() => {
    setSelection({ packageKey: null, uid: null });
  }, []);

  const selectedUid = selection.uid;
  const selectedPackageKey = selection.packageKey;
  const selectedNode = selectedUid ? nodeMap.get(selectedUid) ?? null : null;
  const selectedPackage = useMemo(
    () => (selectedPackageKey ? state?.packages.find((item) => item.top_key === selectedPackageKey) ?? null : null),
    [selectedPackageKey, state?.packages]
  );
  const selectedActionTopKey = selectedNode?.top_dir_key ?? selectedPackage?.top_key ?? null;

  return {
    selection,
    selectedUid,
    selectedPackageKey,
    selectedNode,
    selectedPackage,
    selectedActionTopKey,
    selectionRequest,
    selectPackage,
    selectNode,
    clearNodeSelection,
    clearSelection
  };
}

export function reconcileSelection(current: SelectionState, nextState: AppState): SelectionState {
  if (current.uid === VIRTUAL_SMAPI_UID) {
    return { packageKey: null, uid: current.uid };
  }

  const visiblePackageKeys = new Set(nextState.packages.map((item) => item.top_key));
  const matchedUids = new Set(nextState.layout?.route?.match_uids ?? nextState.nodes.map((node) => node.unique_id));

  if (current.uid) {
    const nextNode = nextState.nodes.find((node) => node.unique_id === current.uid);
    if (nextNode && matchedUids.has(current.uid) && visiblePackageKeys.has(nextNode.top_dir_key)) {
      return { packageKey: nextNode.top_dir_key, uid: current.uid };
    }
    if (current.packageKey && visiblePackageKeys.has(current.packageKey)) {
      return { packageKey: current.packageKey, uid: null };
    }
    return { packageKey: null, uid: null };
  }

  if (current.packageKey && visiblePackageKeys.has(current.packageKey)) {
    return current;
  }

  return { packageKey: null, uid: null };
}
