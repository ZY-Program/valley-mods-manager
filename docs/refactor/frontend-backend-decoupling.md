# 前后端解耦重构计划

## 目标

- 降低 `App.tsx`、`web_api.py` 等入口文件的职责密度，让 UI、状态、DTO 组装、领域逻辑各自可测试。
- 保持第一轮重构的用户可见行为不变，优先做结构拆分和纯逻辑迁移。
- 为后续功能迭代建立稳定边界：前端只依赖明确的 DTO 类型，后端 API 层只做 pywebview 适配。

## 约束

- 第一轮重构期间，pywebview 暴露的 API 方法名保持稳定。
- 第一轮重构期间，前后端 wire DTO shape 保持稳定；如必须新增字段，必须兼容旧字段并单独提交。
- 每次提交只覆盖一个清晰边界，避免同时修改前端协议、后端协议和 UI 行为。
- 不做大规模格式化；只格式化本次触达的局部代码。
- 若发现现有 bug，除非阻塞重构，否则单独提交修复并写明行为变化。

## 前端拆分阶段

### 阶段 1：组件拆分，不改数据流

- 保留 `App.tsx` 作为页面编排、API 调用和顶层状态入口。
- 拆出包列表、包详情、依赖图、计划弹窗等视图组件。
- 组件 props 使用现有 `types.ts` 类型或局部轻量类型，不引入全局状态库。
- 验收标准：视觉和交互保持一致，`npm.cmd run typecheck` 通过。

### 阶段 2：派生逻辑和选择状态抽离

- 将包展开数据、图节点关联集合、选择同步规则等纯函数移到独立模块。
- 建立选择状态 hook，统一维护 package selection 与 component selection 的关系。
- 建立 API 状态 hook，封装加载、扫描、筛选、计划生成、计划应用等流程。
- 验收标准：核心纯函数有小测试，点击包、组件、图节点和空白区域的行为不回退。

### 阶段 3：前端 API 适配层

- 在前端建立薄 API client，集中调用 `window.pywebview.api`。
- API client 只做参数传递、错误归一化和类型约束，不改变 DTO shape。
- UI 组件不直接访问 pywebview，全由 hook 或 client 注入数据。

## 后端拆分阶段

### 阶段 1：`WebApi` 变薄

- 保持 pywebview 方法名和返回 DTO 不变。
- 将初始状态、筛选结果、计划预览等 DTO 组装移到 view model 模块。
- 将扫描、筛选、配置组、计划生成和应用的流程编排移到 service 层。
- `WebApi` 只负责接收前端请求、调用 service、返回可序列化结果。

### 阶段 2：领域逻辑边界整理

- `scanner.py` 保持公共扫描入口稳定，内部逐步拆分目录发现、manifest 读取、依赖关系收尾。
- `actions.py` 区分计划生成和文件系统应用，保持当前通过目录前缀启停模组的策略不变。
- `graph_layout.py` 拆分图数据构建和布局计算，优先保留现有输出结构。

### 阶段 3：DTO 与领域模型隔离

- 后端领域对象不直接承担前端展示字段。
- DTO 模块负责把领域对象转换为前端 wire shape。
- 所有 DTO shape 变化必须同步更新 Python 测试、TypeScript 类型和前端调用点。

## 测试与提交纪律

- 每个小提交至少运行：
  - `python -m unittest discover -s tests`
  - `npm.cmd run typecheck`
- 涉及空白、行尾或格式化清理时，额外运行 `git diff --check`。
- 前端拆分优先补覆盖选择同步、包展开、图关联集合的测试。
- 后端拆分优先补覆盖初始状态、筛选结果、计划一次性应用、配置组保存和应用的测试。
- 提交顺序建议：设计文档 -> 当前前端交互提交 -> 前端结构拆分 -> 前端状态抽离 -> 后端 API/service 拆分 -> 后端领域逻辑整理。

## API 兼容规则

第一轮重构必须维持当前 pywebview API 名称和 wire DTO shape 稳定，包括但不限于：

- `get_initial_state`
- `scan_game_path`
- `set_filter`
- `choose_game_directory`
- `save_profile`
- `plan_disable_top`
- `plan_enable_top`
- `plan_apply_profile`
- `apply_plan`

任何 API 名称、参数或 DTO 字段的破坏性变化，都必须延后到单独阶段，并配套迁移说明、前端类型更新和回归测试。
