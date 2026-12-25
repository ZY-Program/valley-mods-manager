# Valley Mods Manager

Windows 桌面工具，用于扫描 Stardew Valley 游戏根目录下的 `Mods` 目录、绘制模组依赖路线图，并在确认后通过“文件夹名前加点号”的方式启用/禁用顶层模组组。当前默认界面使用 pywebview 承载 React/Vite 前端。

![Valley Mods Manager dependency graph](https://raw.githubusercontent.com/ZY-Program/valley-mods-manager/master/docs/images/valley-mods-manager.png)

## 功能

- 递归解析 `manifest.json`，支持注释和尾随逗号。
- 根据 `Dependencies` 和 `ContentPackFor` 绘制从左到右的深色分层卡片依赖图。
- 选中节点后高亮前置依赖和依赖它的组件。
- 支持搜索、状态筛选、图谱缩放和平移。
- 关闭基础模组前先预览必需依赖的级联关闭范围。
- 支持保存和应用模组方案。
- 应用变更前保存快照到 `%APPDATA%\ValleyModsManager\state.json`。
- 从游戏根目录检测 SMAPI 痕迹，并在路线图中作为普通组件节点显示。

## 开发运行

```powershell
python main.py
```

前端开发模式：

```powershell
cd web
npm install
npm run dev
python ..\main.py --web-dev-url http://127.0.0.1:5173
```

只读扫描摘要：

```powershell
python main.py --summary --game-path "C:\Program Files (x86)\Steam\steamapps\common\Stardew Valley"
```

全部后端测试可在项目根目录运行，仅依赖 Python 标准库。

```powershell
python check.py
```

打包脚本先执行同一检查，失败即停止。修改依赖风险规则时，查看[判定位置、固定样例和反例复验步骤](docs/refactor/dependency-risk.md)。

## 打包

构建单文件 exe 需要 PyInstaller、pywebview 和 Node/npm：

```powershell
python -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

输出文件位于 `dist\ValleyModsManager.exe`。
