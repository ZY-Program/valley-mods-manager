# 依赖风险 · 后续开发约定（Spec v1.1）

## 改规则时从哪里开始

桌面 Python 端以 [ModNode.has_dependency_risk](../../valley_mods_manager/models.py) 为唯一判定。它实时返回 `bool`，不缓存、不进 DTO 或存档。必需依赖缺失或已禁用才算风险。仅有可选依赖问题不算风险。

[扫描器](../../valley_mods_manager/scanner.py) 的 `_finalize_dependencies` 填充四类问题。来源已禁用时，缺失的必需依赖仍记录，指向已禁用目标的引用不记为禁用问题。[筛选及两层图](../../valley_mods_manager/graph_layout.py) 和[包摘要](../../valley_mods_manager/package_summary.py) 读取同一属性。风险是附加分组，无边且无风险才归独立。[视图模型](../../valley_mods_manager/view_model.py) 保留原始分类及统计。

### AC-1 · 侧栏、图与详情一致（I-1）

[固定样例](../../tests/test_dependency_risk.py) 在临时 `Game/Mods` 放入同包的健康 DLL Alpha、缺 X/Y 的 Zeta 和必需依赖 D 已禁用的 Gamma。`WebApi.load_app()` 后用 `set_view_options` 选风险，包内 3 个组件、2 个风险组件、3 项必需问题，代表为 Gamma。再搜 Gamma 只命中它，仍展示整包。改搜 Alpha 得零命中，清空并选全部可恢复。

侧栏 `packages` 随命中变化，`graph_packages`、图矩形和所有 `nodes` 始终完整。包图用 `match_keys` 标出命中，组件图另经 `build_route_graph_layout` 检查。加载只更新临时存储的最近路径，筛选不写盘、不改方案、快照或游戏树。

### AC-2 · 用同一次规则修改检查遗漏（I-2）

改前基准为 `e601295` 加本批前的 16 处工作区文件改动。在改前、改后两份隔离副本中，分别试改为“缺可选也算风险”。按固定样例的 `_manifest` 和临时 `StateStore` 做独立对照，不修改正式预期。

同一无边包放健康 DLL A、只缺可选依赖的普通组件 Z。先核对原规则，再核对试改后只命中 Z，仍保留 A，代表 A → Z，风险数 0 → 1，新增“风险”类型徽标，路线徽标从“独立”变为“风险节点”。Z 和包从独立组移入风险组，A 仍独立。组件总数、引用和原始问题统计不变，另包仅依赖已禁用的可选目标仍无风险。

改前分别改下列六处，每次只漏一处并核对对应后果。改后仅改模型属性，用同一输入核对全部结果。试改、临时样例及预期都留在副本中。

| 改前位置 | 只漏这一处的预期后果 |
| --- | --- |
| `graph_layout.py` 的 `matching_nodes` | 风险筛选漏掉 Z |
| `build_route_graph_layout` | 组件风险组缺 Z |
| `_is_route_orphan` | Z 仍归独立 |
| `build_package_route_graph_layout` | 包风险组缺该包 |
| `_is_pkg_route_orphan` | 包仍归独立 |
| `package_summary.py` 的 `_is_risk_node` | 代表仍为 A，风险数为 0，缺少风险类型徽标和“风险节点”路线徽标 |

## AC-3 · 本地检查与反例（I-1、I-2）

在仓库根目录运行 [python check.py](../../check.py)，只需 Python 标准库。一次发现并运行 `tests` 下的全量 `unittest`，含[原有回归](../../tests/test_core.py)及[两组关键用例](../../tests/test_dependency_risk.py)。开发时手动运行，[打包脚本](../../build.ps1) 在探测 npm、安装依赖和构建前自动执行。退出 0 才继续，任何失败均阻止本次脚本打包。

| 编号 | 风险与触发阶段 | 目录与命令 | 通过判据 | 用例与反例（仅限副本） | 自动阻断与未覆盖项 |
| --- | --- | --- | --- | --- | --- |
| G1 | 修改筛选或展示，核对 AC-1 | 根目录 `python check.py` | 固定输出及存储和目录检查一致 | `DependencyRiskTests`，让属性只返回 `bool(self.missing_required)`，应漏掉 Gamma | 打包前阻断，不检查 UI 渲染 |
| G2 | 修改风险调用方，防止绕过 AC-2 的单一判定 | 根目录 `python check.py` | 替换属性让 R 变安全、H 变风险，两层图、筛选、计数、代表和徽标随之翻转 | `RiskPolicyTests`，在 `matching_nodes` 用 `(node.missing_required or node.disabled_required)` 替代属性，常规结果相同，替换属性时应失败 | 打包前阻断，未执行路径仍需评审 |
| G3 | 修改测试或打包入口，防止漏跑 | 根目录 `python check.py` | 两组各运行至少一条，全量无失败、错误、跳过或预期失败 | `CheckResult`，分别将一个类改名、给一个类加 `@unittest.skip("probe")`、给所有测试文件名加 `off_` 前缀 | 打包前阻断，直接调用 PyInstaller 会绕过检查 |

### 在隔离副本复验

在项目根目录用 PowerShell 创建一次性副本。每个反例先在新副本运行正常检查，仅改副本中的一处，再运行相同命令并查看 `$LASTEXITCODE`。

```powershell
$copy = Join-Path $PWD (".worktrees/risk-" + [guid]::NewGuid())
New-Item -ItemType Directory -Path "$copy/tests", "$copy/valley_mods_manager" | Out-Null
Copy-Item main.py, check.py, build.ps1 -Destination $copy
Copy-Item tests/*.py -Destination "$copy/tests"
Copy-Item valley_mods_manager/*.py -Destination "$copy/valley_mods_manager"
Push-Location -LiteralPath $copy
python -B check.py
```

只在隔离副本中保留反例。确认 `python -B check.py` 命中对应断言或 G3 提示并返回非零后，在同一副本根目录用 PowerShell 7 运行以下命令。

```powershell
pwsh -NoProfile -File .\build.ps1
$LASTEXITCODE
```

打包脚本应显示相同的测试失败或 G3 提示，在探测 npm 前停止，并返回非零。若因执行策略或环境错误未运行检查，不能据此判定阻断有效。撤销副本里的反例，再跑 `python -B check.py` 应恢复为 0。用 `Pop-Location` 返回，勿将副本写回。

前端在已装依赖的 `web` 目录另跑 `npm run typecheck` 和 `npm test`。本机浏览器演示用的 [api.ts](../../web/src/api.ts) 单独实现模拟筛选，桌面检查未覆盖，演示需跟随规则变化时请另行核对。本批不涉及数据迁移，检查不验证真实游戏、成品运行或远端合并与发布。

撤销本批时只回退三个生产模块、打包脚本及 README 测试段的本批修改，移除本批新增的检查入口、风险测试和本说明。保留原有工作区改动，无需转换存档。
