import type { AppState, ValleyApi } from './types';

export async function resolveApi(): Promise<ValleyApi> {
  if (window.pywebview?.api) {
    return window.pywebview.api;
  }

  const injected = await new Promise<ValleyApi | null>((resolve) => {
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
  return injected ?? mockApi;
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

const mockApi: ValleyApi = {
  async get_initial_state() {
    return { ok: true, message: 'Mock data', state: sampleState };
  },
  async scan_game_path(gamePath: string) {
    return { ok: true, message: 'Mock scan complete', state: { ...sampleState, game_path: gamePath } };
  },
  async set_filter(search: string, statusFilter: string) {
    const query = search.trim().toLowerCase();
    const match_uids = sampleState.nodes
      .filter((item) => {
        const text = `${item.name} ${item.unique_id} ${item.top_dir_key}`.toLowerCase();
        if (query && !text.includes(query)) return false;
        if (statusFilter === '启用' && !item.enabled) return false;
        if (statusFilter === '禁用' && item.enabled) return false;
        if (statusFilter === '风险' && !item.missing_required.length && !item.disabled_required.length) return false;
        if (statusFilter === 'DLL' && !item.has_dll) return false;
        if (statusFilter === '内容包' && !item.is_content_pack) return false;
        return true;
      })
      .map((item) => item.unique_id);
    return {
      ok: true,
      state: {
        ...sampleState,
        search,
        status_filter: statusFilter,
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
  async save_profile(name: string) {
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
  async plan_disable_top(topKey: string) {
    return plan(`关闭模组组：${topKey}`);
  },
  async plan_enable_top(topKey: string) {
    return plan(`启用模组组：${topKey}`);
  },
  async plan_apply_profile(name: string) {
    return plan(`应用配置组：${name}`);
  },
  async apply_plan() {
    return { ok: true, message: 'Mock plan applied', state: sampleState };
  }
};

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
