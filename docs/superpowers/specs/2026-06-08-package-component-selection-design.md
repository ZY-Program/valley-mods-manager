# 模组包与组件选中交互设计

## 背景

当前左侧列表通过 `packages` 视图模型渲染，每一行对应一个顶层模组文件夹。一个顶层文件夹下面可能包含多个 `manifest.json`，而每个 `manifest.json` 都会被扫描成一个具体组件节点。

现在的问题是：依赖图和右侧详情面板都是按组件节点工作，也就是使用 `selectedUid` 表示当前选中的组件。但左侧列表展示的是文件夹/包。当用户点击左侧某个文件夹行时，前端会自动选中该包的 `representative_uid`，也就是包内的一个代表组件。这样会让用户误以为右侧详情是在解释整个文件夹，实际上右侧只是在解释其中一个组件。

## 目标

保留左侧“一行一个顶层文件夹”的列表结构，但把“选中文件夹”和“选中具体组件”拆开。

点击左侧文件夹行时，只展开该文件夹并显示包级详情，不高亮中部依赖图里的任何具体节点。只有当用户额外点击文件夹内部的某个组件，或者点击中部依赖图的某个节点时，才进入组件级选中状态。

## 选择状态模型

前端新增并维护两个选择状态：

- `selectedPackageKey: string | null`
- `selectedUid: string | null`

它们的含义如下：

- `selectedPackageKey` 和 `selectedUid` 都为空：没有选中任何内容，显示概览状态。
- `selectedPackageKey` 有值，`selectedUid` 为空：只选中了某个文件夹/包。
- `selectedPackageKey` 有值，`selectedUid` 有值：选中了某个文件夹内的具体组件。
- 用户从中部依赖图点击组件节点时：先得到组件的 `unique_id`，再通过该组件的 `top_dir_key` 反推出所属文件夹，并设置 `selectedPackageKey`。

## 左侧列表行为

左侧继续渲染 `PackageRow`，也就是每个顶层文件夹一行。

点击文件夹行时：

- 设置 `selectedPackageKey = item.top_key`。
- 清空 `selectedUid`。
- 自动展开该文件夹行。
- 不高亮中部依赖图里的任何节点。
- 右侧显示包级详情。

展开后的文件夹行显示该文件夹内的所有组件，来源是 `item.node_uids`。

点击展开区里的某个组件时：

- 保持 `selectedPackageKey` 为当前文件夹。
- 设置 `selectedUid = 该组件的 unique_id`。
- 中部依赖图高亮该组件节点及其相关依赖路径。
- 右侧切换为组件级详情。

左侧样式需要区分两种状态：

- 当前文件夹被选中。
- 当前文件夹内的某个组件被选中。

## 中部依赖图行为

中部依赖图只有在 `selectedUid` 有值时，才高亮具体节点和依赖路径。

点击中部依赖图节点时：

- 设置 `selectedUid = 被点击节点的 UID`。
- 从节点数据里读取 `top_dir_key`。
- 设置 `selectedPackageKey = 该节点的 top_dir_key`。
- 左侧自动展开对应文件夹。
- 左侧展开区内对应组件显示为选中状态。
- 右侧显示组件级详情。

点击依赖图空白区域时：

- 清空 `selectedUid`。
- 如果当前仍有 `selectedPackageKey`，则回到包级选中状态。
- 右侧显示包级详情，不再显示组件详情。

## 右侧详情面板行为

右侧详情面板分成三种状态：

- 概览：没有选中文件夹，也没有选中组件。
- 包级详情：选中了文件夹，但没有选中具体组件。
- 组件级详情：选中了具体组件。

包级详情显示：

- 顶层文件夹名称。
- 启用/禁用状态。
- 包内组件数量。
- 包类型标签，例如 `DLL`、`内容包`、`混合包`。
- 路线标签，例如 `主干`、`支线`、`可选`、`独立`、`风险节点`。
- 整体上游依赖，来源于 `package.upstream_uids`。
- 整体下游依赖，来源于 `package.downstream_uids`。
- 必需依赖问题和可选依赖问题。
- 对该文件夹执行的“预览关闭”和“预览启用”按钮。

组件级详情保留当前已有内容：

- 组件名称。
- UniqueID。
- 版本。
- 顶层目录。
- 类型。
- 路线。
- 当前组件自己的依赖。
- 依赖当前组件的其他组件。
- 风险信息。
- 对该组件所属文件夹执行的“预览关闭”和“预览启用”按钮。

## 状态同步规则

当扫描结果变化时，例如搜索筛选、重新扫描、应用启用/禁用计划之后，需要校正当前选择状态。

同步规则如下：

- 如果 `selectedUid` 仍然存在于 `state.nodes`，保留该组件选中，并从这个组件刷新 `selectedPackageKey`。
- 如果 `selectedUid` 不存在了，但 `selectedPackageKey` 仍然存在于 `state.packages`，清空 `selectedUid`，保留文件夹选中，回到包级详情。
- 如果 `selectedPackageKey` 也不存在了，清空 `selectedPackageKey` 和 `selectedUid`。

搜索筛选可能会让某些文件夹从左侧列表消失，因为它们没有任何匹配组件。对于仍然显示的文件夹，展开区可以继续展示 `package.node_uids` 里的所有组件。给匹配组件增加额外样式是可选增强，不属于本次初始改造范围。

## 数据需求

后端现有视图模型已经提供本次改造需要的数据，初始实现不需要改后端数据结构。

需要使用的数据包括：

- `packages[].top_key`
- `packages[].label`
- `packages[].enabled`
- `packages[].node_uids`
- `packages[].type_badges`
- `packages[].route_badge`
- `packages[].upstream_uids`
- `packages[].downstream_uids`
- `packages[].required_issue_refs`
- `packages[].optional_issue_refs`
- `nodes[].top_dir_key`

## 验证方式

如果项目里已有前端测试框架，可以补充或更新相关交互测试。如果没有前端测试框架，就通过 Vite mock API 和真实扫描结果手动验证。

需要验证：

- 点击包含多个组件的文件夹时，只展开文件夹并显示包级详情，中部依赖图不高亮节点。
- 点击文件夹展开区里的组件时，中部依赖图只高亮该组件和相关依赖路径。
- 点击中部依赖图节点时，左侧自动展开对应文件夹，并选中展开区里的对应组件。
- 点击中部依赖图空白区域时，清空组件高亮，但如果已有文件夹选中，则保留包级详情。
- 搜索筛选后，选择状态按同步规则保留、降级或清空。

实现后运行现有验证命令：

- `python -m unittest discover -s tests`
- `npm.cmd run typecheck`
