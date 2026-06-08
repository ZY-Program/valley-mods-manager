import type {
  AppState,
  ActionPlanResponse,
  AppStateResponse,
  DirectoryChoiceResponse,
  LegacyValleyApi,
  PreviewActionKind,
  ValleyApi,
  ValleyWireApi
} from './types';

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

  toCompatibilityApi(): ValleyApi {
    return {
      get_initial_state: () => this.loadApp(),
      scan_game_path: (gamePath: string) => this.scanGame(gamePath),
      set_filter: (search: string, statusFilter: string) => this.setViewOptions(search, statusFilter),
      choose_game_directory: () => this.chooseGameDirectory(),
      save_profile: (name: string) => this.saveProfile(name),
      plan_disable_top: (topKey: string) => this.previewDisableTop(topKey),
      plan_enable_top: (topKey: string) => this.previewEnableTop(topKey),
      plan_apply_profile: (name: string) => this.previewApplyProfile(name),
      apply_plan: (planId: string) => this.applyPlan(planId)
    };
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
  return normalizePywebviewApi(injected) ?? mockWireApi;
}

// Compatibility entry point for App.tsx until it is migrated to ValleyClient.
export async function resolveApi(): Promise<ValleyApi> {
  return (await resolveClient()).toCompatibilityApi();
}

function waitForPywebviewApi(): Promise<unknown | null> {
  return new Promise((resolve) => {
    const timer = window.setTimeout(() => resolve(null), 900);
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

function normalizePywebviewApi(api: unknown): ValleyWireApi | null {
  if (isValleyWireApi(api)) {
    return api;
  }
  if (isLegacyValleyApi(api)) {
    return adaptLegacyApi(api);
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

function isLegacyValleyApi(api: unknown): api is LegacyValleyApi {
  return (
    hasFunction(api, 'get_initial_state') &&
    hasFunction(api, 'scan_game_path') &&
    hasFunction(api, 'set_filter') &&
    hasFunction(api, 'choose_game_directory') &&
    hasFunction(api, 'save_profile') &&
    hasFunction(api, 'plan_disable_top') &&
    hasFunction(api, 'plan_enable_top') &&
    hasFunction(api, 'plan_apply_profile') &&
    hasFunction(api, 'apply_plan')
  );
}

function hasFunction(api: unknown, name: string): boolean {
  return Boolean(api && typeof api === 'object' && typeof (api as Record<string, unknown>)[name] === 'function');
}

function adaptLegacyApi(api: LegacyValleyApi): ValleyWireApi {
  return {
    load_app: () => api.get_initial_state(),
    scan_game: ({ game_path }) => api.scan_game_path(game_path),
    set_view_options: ({ search, status_filter }) => api.set_filter(search, status_filter),
    choose_game_directory: () => api.choose_game_directory(),
    save_profile: ({ name }) => api.save_profile(name),
    preview_action: ({ kind, target }) => {
      if (kind === 'disable_top') return api.plan_disable_top(target);
      if (kind === 'enable_top') return api.plan_enable_top(target);
      return api.plan_apply_profile(target);
    },
    apply_plan: ({ plan_id }) => api.apply_plan(plan_id)
  };
}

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
    smapi: { installed: true },
    vortex: null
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
  packages: [
    pkg('ContentPatcher', 'ContentPatcher', ['Pathoschild.ContentPatcher'], 'Pathoschild.ContentPatcher', ['DLL'], '主干', true),
    pkg('SpaceCore', 'SpaceCore', ['spacechase0.SpaceCore'], 'spacechase0.SpaceCore', ['DLL'], '主干', true),
    pkg(
      'Ridgeside Village',
      'Ridgeside Village',
      ['Rafseazz.RidgesideVillage', 'Rafseazz.RSVCP'],
      'Rafseazz.RidgesideVillage',
      ['混合包'],
      '支线',
      true
    ),
    pkg('DisabledMod', '.DisabledMod', ['Example.Disabled'], 'Example.Disabled', ['禁用'], '支线', false),
    pkg('RiskPack', 'RiskPack', ['Example.RiskPack'], 'Example.RiskPack', ['内容包', '风险'], '风险节点', true)
  ],
  layout: {
    width: 1350,
    height: 620,
    mode: 'route',
    rects: [
      rect('__virtual_smapi_route_start__', 96, 261),
      rect('Pathoschild.ContentPatcher', 366, 261),
      rect('spacechase0.SpaceCore', 366, 179),
      rect('Rafseazz.RidgesideVillage', 636, 261),
      rect('Rafseazz.RSVCP', 636, 343),
      rect('Example.Disabled', 906, 261),
      rect('Example.RiskPack', 1176, 179)
    ],
    route: {
      edges: [
        edge('__virtual_smapi_route_start__', 'Pathoschild.ContentPatcher', 'main'),
        edge('__virtual_smapi_route_start__', 'spacechase0.SpaceCore', 'branch'),
        edge('Pathoschild.ContentPatcher', 'Rafseazz.RidgesideVillage', 'branch'),
        edge('spacechase0.SpaceCore', 'Rafseazz.RidgesideVillage', 'branch'),
        edge('Pathoschild.ContentPatcher', 'Rafseazz.RSVCP', 'branch'),
        edge('spacechase0.SpaceCore', 'Rafseazz.RSVCP', 'branch'),
        edge('Pathoschild.ContentPatcher', 'Example.Disabled', 'secondary')
      ],
      labels: {
        __virtual_smapi_route_start__: 'SMAPI',
        'Pathoschild.ContentPatcher': 'ContentPatcher',
        'spacechase0.SpaceCore': 'SpaceCore',
        'Rafseazz.RidgesideVillage': 'RidgesideVillage',
        'Rafseazz.RSVCP': 'RSVCP',
        'Example.Disabled': 'Disabled',
        'Example.RiskPack': 'RiskPack'
      },
      roles: {
        'Pathoschild.ContentPatcher': 'trunk',
        'spacechase0.SpaceCore': 'trunk',
        'Rafseazz.RidgesideVillage': 'branch',
        'Rafseazz.RSVCP': 'branch',
        'Example.Disabled': 'branch',
        'Example.RiskPack': 'risk'
      },
      trunk_uids: ['Pathoschild.ContentPatcher', 'spacechase0.SpaceCore'],
      trunk_roots: ['Pathoschild.ContentPatcher', 'spacechase0.SpaceCore'],
      branch_uids: ['Rafseazz.RidgesideVillage', 'Rafseazz.RSVCP', 'Example.Disabled'],
      optional_uids: [],
      orphan_uids: [],
      risk_uids: ['Example.RiskPack'],
      virtual_uids: ['__virtual_smapi_route_start__'],
      match_uids: [
        'Pathoschild.ContentPatcher',
        'spacechase0.SpaceCore',
        'Rafseazz.RidgesideVillage',
        'Rafseazz.RSVCP',
        'Example.Disabled',
        'Example.RiskPack'
      ],
      groups: {
        trunk: ['Pathoschild.ContentPatcher', 'spacechase0.SpaceCore'],
        branch: ['Rafseazz.RidgesideVillage', 'Rafseazz.RSVCP', 'Example.Disabled'],
        optional: [],
        orphan: [],
        risk: ['Example.RiskPack']
      }
    }
  },
  profiles: [],
  parse_errors: []
};

const mockWireApi: ValleyWireApi = {
  async load_app() {
    return { ok: true, message: 'Mock data', state: sampleState };
  },
  async scan_game({ game_path }) {
    return { ok: true, message: 'Mock scan complete', state: { ...sampleState, game_path } };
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
    return {
      ok: true,
      state: {
        ...sampleState,
        search,
        status_filter,
        packages: sampleState.packages.filter((item) => item.node_uids.some((uid) => match_uids.includes(uid))),
        layout: sampleState.layout
          ? {
              ...sampleState.layout,
              route: sampleState.layout.route ? { ...sampleState.layout.route, match_uids } : null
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
      message: `Mock profile saved: ${name}`,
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
    return { ok: true, message: 'Mock plan applied', state: sampleState };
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
  enabled: boolean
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
    upstream_uids: [],
    downstream_uids: [],
    required_issue_refs: type_badges.includes('风险') ? ['Missing.Required'] : [],
    optional_issue_refs: []
  };
}

function rect(uid: string, x: number, y: number) {
  return { uid, x, y, width: 48, height: 48, center_x: x + 24, center_y: y + 24 };
}

function edge(source_uid: string, target_uid: string, kind: string) {
  return { source_uid, target_uid, required: kind !== 'optional', kind };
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
