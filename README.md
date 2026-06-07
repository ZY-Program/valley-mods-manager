# Valley Mods Manager

Windows 桌面工具，用于扫描 Stardew Valley 游戏根目录下的 `Mods` 目录、绘制模组依赖路线图，并在确认后通过“文件夹名前加点号”的方式启用/禁用顶层模组组。当前默认界面使用 pywebview 承载 React/Vite 前端。

## 功能

- 递归解析 `manifest.json`，支持注释和尾随逗号。
- 根据 `Dependencies` 和 `ContentPackFor` 绘制从左到右的深色分层卡片依赖图。
- 选中节点后高亮前置依赖和依赖它的组件。
- 支持搜索、状态筛选、图谱缩放和平移。
- 关闭基础模组前先预览必需依赖的级联关闭范围。
- 支持保存和应用配置组。
- 应用变更前保存快照到 `%APPDATA%\ValleyModsManager\state.json`。
- 检测 Vortex hardlink 部署并提示风险。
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

运行测试：

```powershell
python -m unittest discover -s tests
```

## 打包

构建单文件 exe 需要 PyInstaller、pywebview 和 Node/npm：

```powershell
python -m pip install -r requirements-build.txt
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

输出文件位于 `dist\ValleyModsManager.exe`。
