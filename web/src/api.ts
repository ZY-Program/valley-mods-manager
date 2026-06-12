import type {
  AppState,
  ActionPlanResponse,
  AppStateResponse,
  DirectoryChoiceResponse,
  PreviewActionKind,
  ValleyWireApi
} from './types';

const PYWEBVIEW_API_TIMEOUT_MS = 5000;

export class ValleyClient {
  constructor(private readonly wireApi: ValleyWireApi) {}

  loadApp(): Promise<AppStateResponse> {
    return this.wireApi.load_app();
  }

  scanGame(gamePath: string): Promise<AppStateResponse> {
    return this.wireApi.scan_game({ game_path: gamePath });
  }

  setViewOptions(search: string, statusFilter: string): Promise<AppStateResponse> {
    return this.wireApi.set_view_options({ search, status_filter: statusFilter });
  }

  chooseGameDirectory(): Promise<DirectoryChoiceResponse> {
    return this.wireApi.choose_game_directory();
  }

  saveProfile(name: string): Promise<AppStateResponse> {
    return this.wireApi.save_profile({ name });
  }

  previewAction(kind: PreviewActionKind, target: string): Promise<ActionPlanResponse> {
    return this.wireApi.preview_action({ kind, target });
  }

  previewDisableTop(topKey: string): Promise<ActionPlanResponse> {
    return this.previewAction('disable_top', topKey);
  }

  previewEnableTop(topKey: string): Promise<ActionPlanResponse> {
    return this.previewAction('enable_top', topKey);
  }

  previewApplyProfile(name: string): Promise<ActionPlanResponse> {
    return this.previewAction('apply_profile', name);
  }

  applyPlan(planId: string): Promise<AppStateResponse> {
    return this.wireApi.apply_plan({ plan_id: planId });
  }

}

export async function resolveClient(): Promise<ValleyClient> {
  return new ValleyClient(await resolveWireApi());
}

export async function resolveWireApi(): Promise<ValleyWireApi> {
  const currentApi = normalizePywebviewApi(window.pywebview?.api);
  if (currentApi) {
    return currentApi;
  }

  const injected = await waitForPywebviewApi();
  const resolvedApi = normalizePywebviewApi(injected);
  if (resolvedApi) {
    return resolvedApi;
  }
  if (canUseMockFallback()) {
    return mockWireApi;
  }
  throw new Error('API 未连接');
}

function waitForPywebviewApi(): Promise<unknown | null> {
  return new Promise((resolve) => {
    const timer = window.setTimeout(() => resolve(null), PYWEBVIEW_API_TIMEOUT_MS);
    window.addEventListener(
      'pywebviewready',
      () => {
        window.clearTimeout(timer);
        resolve(window.pywebview?.api ?? null);
      },
      { once: true }
    );
  });
}

function canUseMockFallback(): boolean {
  const localHosts = new Set(['localhost', '127.0.0.1', '::1']);
  const isLocalDev = window.location.protocol.startsWith('http') && localHosts.has(window.location.hostname);
  const hasWebViewHost = typeof window.chrome?.webview !== 'undefined';
  return isLocalDev && !hasWebViewHost;
}

function normalizePywebviewApi(api: unknown): ValleyWireApi | null {
  if (isValleyWireApi(api)) {
    return api;
  }
  return null;
}

function isValleyWireApi(api: unknown): api is ValleyWireApi {
  return (
    hasFunction(api, 'load_app') &&
    hasFunction(api, 'scan_game') &&
    hasFunction(api, 'set_view_options') &&
    hasFunction(api, 'choose_game_directory') &&
    hasFunction(api, 'save_profile') &&
    hasFunction(api, 'preview_action') &&
    hasFunction(api, 'apply_plan')
  );
}

function hasFunction(api: unknown, name: string): boolean {
  return Boolean(api && typeof api === 'object' && typeof (api as Record<string, unknown>)[name] === 'function');
}

const samplePackages: AppState['packages'] = [
  pkg('ContentPatcher', 'ContentPatcher', ['Pathoschild.ContentPatcher'], 'Pathoschild.ContentPatcher', ['DLL'], '主干', true),
  pkg('SpaceCore', 'SpaceCore', ['spacechase0.SpaceCore'], 'spacechase0.SpaceCore', ['DLL'], '主干', true),
  pkg(
    'Ridgeside Village',
    'Ridgeside Village',
    ['Rafseazz.RidgesideVillage', 'Rafseazz.RSVCP'],
    'Rafseazz.RidgesideVillage',
    ['混合包'],
    '支线',
    true,
    ['ContentPatcher', 'SpaceCore'],
    []
  ),
  pkg('DisabledMod', '.DisabledMod', ['Example.Disabled'], 'Example.Disabled', ['禁用'], '支线', false, ['ContentPatcher'], []),
  pkg('RiskPack', 'RiskPack', ['Example.RiskPack'], 'Example.RiskPack', ['内容包', '风险'], '风险节点', true, [], [])
];

const sampleState: AppState = {
  game_path: 'C:\\Program Files (x86)\\Steam\\steamapps\\common\\Stardew Valley',
  mods_path: 'C:\\Program Files (x86)\\Steam\\steamapps\\common\\Stardew Valley\\Mods',
  status_filters: ['全部', '启用', '禁用', '风险', 'DLL', '内容包'],
  search: '',
  status_filter: '全部',
  summary: {
    manifest_count: 6,
    top_dir_count: 5,
    parse_error_count: 0,
    missing_required_count: 1,
    missing_optional_count: 0,
    disabled_required_count: 0,
    smapi: { installed: true }
  },
  nodes: [
    node('Pathoschild.ContentPatcher', 'Content Patcher', 'ContentPatcher', true, true, false, []),
    node('spacechase0.SpaceCore', 'SpaceCore', 'SpaceCore', true, true, false, []),
    node('Rafseazz.RidgesideVillage', 'Ridgeside Village', 'Ridgeside Village', true, true, false, [
      dep('Pathoschild.ContentPatcher'),
      dep('spacechase0.SpaceCore')
    ]),
    node('Rafseazz.RSVCP', 'Ridgeside Village Content', 'Ridgeside Village', true, false, true, [
      dep('Pathoschild.ContentPatcher'),
      dep('spacechase0.SpaceCore')
    ]),
    node('Example.Disabled', 'Disabled Example', 'DisabledMod', false, false, false, [dep('Pathoschild.ContentPatcher')]),
    {
      ...node('Example.RiskPack', 'Risk Pack', 'RiskPack', true, false, true, [dep('Missing.Required')]),
      missing_required: ['Missing.Required']
    }
  ],
  top_dirs: [
    top('ContentPatcher', ['Pathoschild.ContentPatcher'], true),
    top('SpaceCore', ['spacechase0.SpaceCore'], true),
    top('Ridgeside Village', ['Rafseazz.RidgesideVillage', 'Rafseazz.RSVCP'], true),
    top('DisabledMod', ['Example.Disabled'], false),
    top('RiskPack', ['Example.RiskPack'], true)
  ],
  packages: samplePackages,
  graph_packages: samplePackages,
  layout: {
    width: 1350,
    height: 620,
    mode: 'package_route',
    rects: [
      rect('__virtual_smapi_route_start__', 96, 261),
      rect('ContentPatcher', 366, 261),
      rect('SpaceCore', 366, 179),
      rect('Ridgeside Village', 636, 261),
      rect('DisabledMod', 906, 261),
      rect('RiskPack', 1176, 179)
    ],
    route: null,
    package_route: {
      edges: [
        pkgEdge('__virtual_smapi_route_start__', 'ContentPatcher', 'main'),
        pkgEdge('__virtual_smapi_route_start__', 'SpaceCore', 'branch'),
        pkgEdge('ContentPatcher', 'Ridgeside Village', 'branch'),
        pkgEdge('SpaceCore', 'Ridgeside Village', 'branch'),
        pkgEdge('ContentPatcher', 'DisabledMod', 'secondary')
      ],
      labels: {
        '__virtual_smapi_route_start__': 'SMAPI',
        'ContentPatcher': 'ContentPatcher',
        'SpaceCore': 'SpaceCore',
        'Ridgeside Village': 'Ridgeside Village',
        'DisabledMod': '.DisabledMod',
        'RiskPack': 'RiskPack'
      },
      roles: {
        'ContentPatcher': 'trunk',
        'SpaceCore': 'trunk',
        'Ridgeside Village': 'branch',
        'DisabledMod': 'branch',
        'RiskPack': 'orphan'
      },
      trunk_keys: ['ContentPatcher', 'SpaceCore'],
      trunk_roots: ['ContentPatcher', 'SpaceCore'],
      branch_keys: ['Ridgeside Village', 'DisabledMod'],
      optional_keys: [],
      orphan_keys: ['RiskPack'],
      risk_keys: ['RiskPack'],
      virtual_keys: ['__virtual_smapi_route_start__'],
      match_keys: ['ContentPatcher', 'SpaceCore', 'Ridgeside Village', 'DisabledMod', 'RiskPack'],
      groups: {
        trunk: ['ContentPatcher', 'SpaceCore'],
        branch: ['Ridgeside Village', 'DisabledMod'],
        optional: [],
        orphan: ['RiskPack'],
        risk: ['RiskPack']
      }
    }
  },
  profiles: [],
  parse_errors: [],
  total_package_count: 5
};

const mockWireApi: ValleyWireApi = {
  async load_app() {
    return { ok: true, message: 'Mock 数据', state: sampleState };
  },
  async scan_game({ game_path }) {
    return { ok: true, message: 'Mock 扫描完成', state: { ...sampleState, game_path } };
  },
  async set_view_options({ search, status_filter }) {
    const query = search.trim().toLowerCase();
    const match_uids = sampleState.nodes
      .filter((item) => {
        const text = `${item.name} ${item.unique_id} ${item.top_dir_key}`.toLowerCase();
        if (query && !text.includes(query)) return false;
        if (status_filter === '启用' && !item.enabled) return false;
        if (status_filter === '禁用' && item.enabled) return false;
        if (status_filter === '风险' && !item.missing_required.length && !item.disabled_required.length) return false;
        if (status_filter === 'DLL' && !item.has_dll) return false;
        if (status_filter === '内容包' && !item.is_content_pack) return false;
        return true;
      })
      .map((item) => item.unique_id);
    const match_keys = [...new Set(match_uids.map((uid) => {
      const node = sampleState.nodes.find((n) => n.unique_id === uid);
      return node?.top_dir_key ?? uid;
    }))];
    const graph_packages = sampleState.graph_packages.map((item) => ({
      ...item,
      matched_uids: item.node_uids.filter((uid) => match_uids.includes(uid))
    }));
    return {
      ok: true,
      state: {
        ...sampleState,
        search,
        status_filter,
        packages: graph_packages.filter((item) => item.matched_uids.length > 0),
        graph_packages,
        layout: sampleState.layout
          ? {
              ...sampleState.layout,
              package_route: sampleState.layout.package_route
                ? { ...sampleState.layout.package_route, match_keys }
                : null
            }
          : null
      }
    };
  },
  async choose_game_directory() {
    return { ok: true, path: sampleState.game_path };
  },
  async save_profile({ name }) {
    return {
      ok: true,
      message: `Mock 配置组已保存 ${name}`,
      state: {
        ...sampleState,
        profiles: [
          {
            name,
            game_path: sampleState.game_path,
            mods_path: sampleState.mods_path,
            enabled_top_dirs: ['ContentPatcher', 'SpaceCore'],
            disabled_top_dirs: ['DisabledMod'],
            created_at: new Date().toISOString(),
            note: ''
          }
        ]
      }
    };
  },
  async preview_action({ kind, target }) {
    return plan(`${previewActionLabel(kind)}：${target}`);
  },
  async apply_plan() {
    return { ok: true, message: 'Mock 计划已应用', state: sampleState };
  }
};

function previewActionLabel(kind: PreviewActionKind) {
  if (kind === 'disable_top') return '关闭模组组';
  if (kind === 'enable_top') return '启用模组组';
  return '应用配置组';
}

function node(
  unique_id: string,
  name: string,
  top_dir_key: string,
  enabled: boolean,
  has_dll: boolean,
  is_content_pack: boolean,
  dependencies: ReturnType<typeof dep>[]
) {
  return {
    unique_id,
    name,
    version: '1.0.0',
    manifest_path: `${top_dir_key}\\manifest.json`,
    top_dir_actual: enabled ? top_dir_key : `.${top_dir_key}`,
    top_dir_key,
    top_path: top_dir_key,
    enabled,
    has_dll,
    is_content_pack,
    content_pack_for: null,
    dependencies,
    dependents: [],
    layer: dependencies.length ? 1 : 0,
    missing_required: [],
    missing_optional: [],
    disabled_required: [],
    disabled_optional: [],
    warnings: []
  };
}

function dep(unique_id: string) {
  return { unique_id, required: true, minimum_version: null, source: 'dependency' };
}

function top(key: string, node_ids: string[], enabled: boolean) {
  return { key, actual_name: enabled ? key : `.${key}`, path: key, enabled, node_ids };
}

function pkg(
  top_key: string,
  label: string,
  node_uids: string[],
  representative_uid: string,
  type_badges: string[],
  route_badge: string,
  enabled: boolean,
  inter_upstream_keys: string[] = [],
  inter_downstream_keys: string[] = []
) {
  return {
    top_key,
    label,
    enabled,
    node_uids,
    matched_uids: node_uids,
    representative_uid,
    type_badges,
    route_badge,
    risk_count: type_badges.includes('风险') ? 1 : 0,
    required_issue_refs: type_badges.includes('风险') ? ['Missing.Required'] : [],
    optional_issue_refs: [],
    layer: 0,
    inter_upstream_keys,
    inter_downstream_keys
  };
}

function rect(uid: string, x: number, y: number) {
  return { uid, x, y, width: 48, height: 48, center_x: x + 24, center_y: y + 24 };
}

function edge(source_uid: string, target_uid: string, kind: string) {
  return { source_uid, target_uid, required: kind !== 'optional', kind };
}

function pkgEdge(source_key: string, target_key: string, kind: string) {
  return { source_key, target_key, required: kind !== 'optional', kind };
}

function plan(title: string) {
  return {
    ok: true,
    plan: {
      id: 'mock-plan',
      title,
      summary_lines: [title, '文件夹改名：', '  Example -> .Example'],
      blocked: false,
      warnings: [],
      affected_top_dirs: ['Example'],
      cascade_top_dirs: [],
      optional_impacted: [],
      operations: [{ source: 'Example', destination: '.Example', top_dir_key: 'Example', action: 'disable' }]
    }
  };
}
