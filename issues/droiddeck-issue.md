# DroidDeck issue draft / 议题草稿

- Repo: https://github.com/Droid-Deck/DroidDeck
- Title (EN): Native Linux .NET games with MonoMod/Harmony mods: container is misdetected as Android → `NotImplementedException` in `PlatformTriple.CreateCurrentSystem()` (Slay the Spire 2 + RitsuLib); root cause and workaround inside
- Title (中文): 原生 Linux .NET 游戏的 MonoMod/Harmony mod 无法加载：容器被误判为 Android，`PlatformTriple.CreateCurrentSystem()` 抛 `NotImplementedException`（杀戮尖塔2 + RitsuLib），附根因与可行 workaround

---

## English (post as a GitHub issue)

### Environment

- DroidDeck 0.8.0085, runtime `ubuntu-r1-rc7`
- RedMagic 10 Pro (NX789J), Android 16, arm64
- Game: Slay the Spire 2 (appid 2868840, v0.115.0, .NET 9.0.7 self-contained), mods: RitsuLib 0.6.24, RandomForeseer 0.20.1

### Symptom

The game starts and reaches the main menu, but mods never load. `godot.log`:

```
System.NotImplementedException: The method or operation is not implemented.
   at MonoMod.Core.Platforms.PlatformTriple.CreateCurrentSystem()
   at MonoMod.Core.Platforms.PlatformTriple.CreateCurrent()
   ...
   at MonoMod.Core.Platforms.PlatformTriple.get_Current()
```

followed by a `TypeInitializationException` in RitsuLib's `PatchInliningGuard` and `Aborting RitsuLib initialization after ...`.

### Root cause

- Inside the container, .NET correctly reports Linux x86_64: `IsOSPlatform(Linux)=True`, `IsOSPlatform(Android)=False`, `ProcessArchitecture=X64` (checked with a small self-contained .NET probe under `/usr/local/bin/droiddeck-fex run`).
- But the container root exposes the Android host's `/data` (directory) and `/system/build.prop` (file).
- MonoMod's `PlatformDetection` turns `OSKind.Linux` into `OSKind.Android` when both exist:

```csharp
else if (os == OSKind.Linux &&
    Directory.Exists("/data") && File.Exists("/system/build.prop")
)
{
    os = OSKind.Android;
}
```

- `PlatformTriple.CreateCurrentSystem()` then throws, because Android is not implemented:

```csharp
OSKind.Android => throw new NotImplementedException(),
```

So the first Harmony/MonoMod patch fails. MonoMod.Core is merged into the game's `0Harmony.dll`; there is no standalone DLL to swap.

### Workaround that works (verified across session restart)

An `LD_PRELOAD` shim that returns `ENOENT` for exactly `/data` and `/system/build.prop`, injected per appid in `/usr/local/bin/droiddeck-fex` (`game_environment()`, right after `apply_config`):

https://github.com/Ykls53/droiddeck-monomod-fix

After `droiddeckctl stop` → `start steam` → `launch 2868840`: zero `NotImplementedException`, zero `PlatformTriple` in the log, RitsuLib `Applying 784 patches...`, `RandomForeseer initialized.`, main menu shows 13 mods loaded.

### Things that do NOT work (tested)

- `droiddeckctl env set --persistent LD_PRELOAD=...` → session fails to start (`GUEST_EXIT 141`).
- `LD_PRELOAD` via Steam LaunchOptions in `localconfig.vdf`, or `games["2868840"].LD_PRELOAD` in `/root/.config/droiddeck/game-environment.json` → overwritten by Steam / DroidDeck on restart.
- Creating a fake `/system` inside the rootfs → no effect, the container's `/system` is pinned to the Android host path.

### Suggestion

It would be great if DroidDeck handled this centrally for .NET/MonoMod games — e.g. a per-game option, or automatically when `0Harmony.dll` / `MonoMod` is detected in the game data, hiding those two paths from the game process. This likely affects any native Linux .NET game with a Harmony-based mod loader, not only Slay the Spire 2. Happy to send a PR if you point me at where it fits.

---

## 中文（同内容，可单独贴或作对照）

### 环境

- DroidDeck 0.8.0085，runtime `ubuntu-r1-rc7`
- RedMagic 10 Pro（NX789J），Android 16，arm64
- 游戏：Slay the Spire 2（appid 2868840，v0.115.0，.NET 9.0.7 自包含），mod：RitsuLib 0.6.24、RandomForeseer 0.20.1

### 现象

游戏能进主菜单，但 mod 不加载。`godot.log`：

```
System.NotImplementedException: The method or operation is not implemented.
   at MonoMod.Core.Platforms.PlatformTriple.CreateCurrentSystem()
   at MonoMod.Core.Platforms.PlatformTriple.CreateCurrent()
   ...
   at MonoMod.Core.Platforms.PlatformTriple.get_Current()
```

随后 RitsuLib 的 `PatchInliningGuard` 报 `TypeInitializationException`，`Aborting RitsuLib initialization`。

### 根因

- 容器里 .NET 正确认自己是 Linux x86_64：`IsOSPlatform(Linux)=True`、`IsOSPlatform(Android)=False`、`ProcessArchitecture=X64`（用自包含 .NET 探针经 `/usr/local/bin/droiddeck-fex run` 验证）。
- 但容器根目录暴露了 Android 宿主的 `/data`（目录）和 `/system/build.prop`（文件）。
- MonoMod 的 `PlatformDetection` 遇到这两条路径就把 `OSKind.Linux` 改成 `OSKind.Android`（代码同上）。
- `PlatformTriple.CreateCurrentSystem()` 对 Android 直接 `throw new NotImplementedException()`，于是第一个 Harmony 补丁就失败。MonoMod.Core 被合并进游戏的 `0Harmony.dll`，没有独立 DLL 可换。

### 已验证的 workaround

一个 `LD_PRELOAD` 影子库，只对精确路径 `/data` 和 `/system/build.prop` 返回 `ENOENT`；在 `/usr/local/bin/droiddeck-fex` 的 `game_environment()` 里（`apply_config` 之后）按 appid 注入：

https://github.com/Ykls53/droiddeck-monomod-fix

`droiddeckctl stop` → `start steam` → `launch 2868840` 后：日志 0 次 `NotImplementedException`、0 次 `PlatformTriple`，RitsuLib `Applying 784 patches...`，`RandomForeseer initialized.`，主菜单显示 13 个 mod 已加载。

### 实测无效的做法

- `droiddeckctl env set --persistent LD_PRELOAD=...` → 会话启动失败（`GUEST_EXIT 141`）。
- 改 Steam `localconfig.vdf` 的 LaunchOptions，或 `/root/.config/droiddeck/game-environment.json` 里的 `games["2868840"].LD_PRELOAD` → Steam / DroidDeck 重启时重写。
- 在 rootfs 里造 `/system` → 无效，容器 `/system` 固定映射 Android 真实路径。

### 建议

希望 DroidDeck 能统一处理这类 .NET/MonoMod 游戏（每游戏开关，或检测到 `0Harmony.dll` / `MonoMod` 时自动隐藏这两条路径）。受影响的可能不止杀戮尖塔2，而是所有带 Harmony 系 mod 加载器的原生 Linux .NET 游戏。告诉我合适的落点我可以提 PR。