# droiddeck-monomod-fix

[中文](#中文) | [English](#english)

Fix for MonoMod/Harmony-based mod loaders in **DroidDeck** (Steam on Android, FEX-Emu x86_64 container): MonoMod misdetects the container as Android and throws `NotImplementedException`, so every Harmony patch fails and mods never load. A tiny `LD_PRELOAD` shim makes the game process see `/data` and `/system/build.prop` as missing, so MonoMod takes the normal Linux path.

---

## 中文

### 症状

在 DroidDeck 容器里跑带 Harmony / MonoMod 的原生 Linux .NET 游戏时：

- 游戏本体能进，但所有 mod 不加载（mod 加载器自检正常，随后初始化失败）；
- 日志（例如杀戮尖塔2 的 `godot.log`）里反复出现：

```
System.NotImplementedException: The method or operation is not implemented.
   at MonoMod.Core.Platforms.PlatformTriple.CreateCurrentSystem()
   at MonoMod.Core.Platforms.PlatformTriple.CreateCurrent()
   ...
   at MonoMod.Core.Platforms.PlatformTriple.get_Current()
```

首个验证场景：Slay the Spire 2（appid `2868840`，v0.115.0）+ RitsuLib + RandomForeseer。

### 根因

1. DroidDeck 的容器是 glibc Linux（Ubuntu rootfs + 路径重定向，不是 bionic Android）。.NET 认为自己是 Linux x86_64：`IsOSPlatform(Linux)=True`、`IsOSPlatform(Android)=False`、`ProcessArchitecture=X64`。
2. 但容器根目录能看到 Android 真实的 `/data`（目录）和 `/system/build.prop`（文件）。
3. MonoMod 的 `PlatformDetection` 用路径启发式判断 Android：

```csharp
else if (os == OSKind.Linux &&
    Directory.Exists("/data") && File.Exists("/system/build.prop")
)
{
    os = OSKind.Android;
}
```

4. `PlatformTriple.CreateCurrentSystem()` 对 `OSKind.Android` 直接抛异常：

```csharp
OSKind.Android => throw new NotImplementedException(),
```

5. 结果：任何 Harmony/MonoMod 补丁第一次访问 `PlatformTriple.Current` 就炸，依赖它的 mod 加载器（RitsuLib 等）初始化失败。MonoMod.Core 被打包进 `0Harmony.dll`，没有独立 DLL 可替换。

已排除（实测无效）：libgcc 预加载、`/tmp` noexec、在 rootfs 里造 `/system` 目录（容器 `/system` 固定映射 Android 真实路径）、改 Steam `localconfig.vdf` 的 LaunchOptions 或 `game-environment.json` 的 `LD_PRELOAD`（Steam/DroidDeck 会重写）、`droiddeckctl env set --persistent LD_PRELOAD=...`（会让会话启动失败）。

### 方案

- **`sts2hide.c` → `libsts2hide.so`**：LD_PRELOAD 影子库（x86_64，17 KB）。hook `stat/lstat/fstatat/statx/access/faccessat/open/open64/__xstat64/__lxstat64/__fxstatat64/__xstat/__lxstat/__fxstatat`，**只对精确路径 `/data`（允许尾斜杠）和 `/system/build.prop` 返回 `ENOENT`**。`STS2HIDE_DEBUG=1` 时向 stderr 打印命中日志。
- **`patch_droiddeck_fex.py`**：给容器里的 `/usr/local/bin/droiddeck-fex`（DroidDeck 的游戏启动器 python 脚本）打补丁——在 `game_environment()` 的 `apply_config` 一行之后，**按 appid** 给 `env["LD_PRELOAD"]` 追加影子库路径。幂等；首次运行把原文件备份到 `/root/sts2hide-backup/droiddeck-fex.bak`（不覆盖已有备份）。
- **`probe/`**：.NET 探针工程（net8.0），用来在容器里验证 `Directory.Exists("/data")` 从 `True` 变成 `False`。

### 用法

前置：DroidDeck 的 `droiddeckctl` 调试命令（`guest` 等）需在 DroidDeck 设置 → Developer（开发者）里打开（`Setting → Developer → developer tools → droiddeckctl`），否则会被拒绝。没有 `droiddeckctl` 时，只要能在容器里执行 shell 命令（会话内终端等）也一样。

1. **编译**（任意 x86_64 Linux / WSL，需要 gcc）：

   ```sh
   sh build.sh
   # 生成 libsts2hide.so；与参考编译一致的 md5 是 bedfa41c7a304512617c31b3ca3a353b
   ```

2. **放进容器**：把 `libsts2hide.so` 和 `patch_droiddeck_fex.py` 拷到容器的 `/root/sts2hide/`。

   ```sh
   mkdir -p /root/sts2hide
   cp libsts2hide.so patch_droiddeck_fex.py /root/sts2hide/
   ```

   从电脑传：`adb push <文件> /storage/emulated/0/Android/data/com.droiddeck.launcher/files/`（容器进程可读这个目录；`/sdcard` 通常读不到），然后在容器里从共享存储拷过去；或直接用 `droiddeckctl` 的会话终端。

3. **打补丁**（不改 appid 参数时默认 `2868840`）：

   ```sh
   python3 /root/sts2hide/patch_droiddeck_fex.py --appid 2868840
   python3 -m py_compile /usr/local/bin/droiddeck-fex
   ```

   多个 appid：`--appid 2868840 --appid 123456` 或 `--appid 2868840,123456`。其他选项：`--lib`（影子库路径）、`--file`（目标脚本）、`--backup`（备份路径）。

4. **重启 Steam 会话再进游戏**：`droiddeckctl stop` → `droiddeckctl start steam --wait` → 启动游戏。直接重开游戏进程通常也行，但重启整个会话能验证补丁跨会话生效。

### 验证

- 探针：`probe/` 用 `dotnet publish -c Release -r linux-x64 --self-contained` 发布，推到容器后用 `/usr/local/bin/droiddeck-fex run -- /tmp/probe/probe` 运行（FEX 下需要 `DOTNET_EnableWriteXorExecute=0`，若 GC 报 `0x8007000E` 再加 `DOTNET_GCHeapHardLimit=0x20000000`）。
  - 修复前：`Directory.Exists(/data)=True`、`File.Exists(/system/build.prop)=True`
  - `LD_PRELOAD=/root/sts2hide/libsts2hide.so` 后：`Directory.Exists(/data)=False`
- 游戏日志：`NotImplementedException` 0 次、`PlatformTriple` 0 次；RitsuLib 出现 `Applying ... patches`，RandomForeseer 出现 `initialized`；主菜单显示已加载 mod 数（实测 13 个）。
- 实测跨会话生效：`stop` → `start steam` 后重新 `launch 2868840`，10–12 秒聚焦，日志干净。

### 回退

```sh
cp /root/sts2hide-backup/droiddeck-fex.bak /usr/local/bin/droiddeck-fex
rm -rf /root/sts2hide
```

### 注意

- **DroidDeck 更新 / 重装运行时会覆盖 `/usr/local/bin/droiddeck-fex`**，补丁会丢（`/root/sts2hide` 也可能随 rootfs 重装丢失）：重新做「用法」第 1–3 步即可，脚本会识别已打/未打。
- 只影响被打补丁的 appid 进程；Steam 本体及其他游戏不受影响。
- 副作用：如果某个游戏自己依赖 `/data` 或 `/system/build.prop`，它可能异常——删掉该 appid 的条件或整段回退即可。
- 对真正的 Android（bionic）应用无效，也不需要。
- 如果新版 MonoMod 的 Android 判定加了别的路径探测，在 `sts2hide.c` 的 `hidden_path()` 里加对应精确路径后重编。
- 同一游戏之后**新加 mod 不用重做**：`LD_PRELOAD` 是进程级的，进程里所有 Harmony/MonoMod 补丁都受益。
- 不要走「把 mod 重写成 ARM 兼容」：mod 是 IL/.NET 程序集（架构无关），x86_64 由 FEX 转译执行，问题是 OS 判定不是 CPU 架构。

### 已测试环境

- DroidDeck 0.8.0085，runtime `ubuntu-r1-rc7`（Ubuntu 26.04.1 LTS variant，glibc）
- 设备：RedMagic 10 Pro（NX789J），Android 16，arm64
- 游戏：Slay the Spire 2 v0.115.0（appid 2868840，.NET 9.0.7 自包含）
- mod：RitsuLib 0.6.24、RandomForeseer 0.20.1

### 许可

本仓库代码使用 MIT 许可（见 `LICENSE`）。补丁在运行时修改 DroidDeck（GPL-3.0）的启动器脚本；本仓库不包含、不重分发 DroidDeck 的任何代码。

---

## English

### Symptom

Native Linux .NET games with Harmony / MonoMod mod loaders inside a DroidDeck container:

- The game itself starts, but no mod loads (the mod loader probes fine, then its initialization fails);
- The log (e.g. Slay the Spire 2's `godot.log`) repeats:

```
System.NotImplementedException: The method or operation is not implemented.
   at MonoMod.Core.Platforms.PlatformTriple.CreateCurrentSystem()
   at MonoMod.Core.Platforms.PlatformTriple.CreateCurrent()
   ...
   at MonoMod.Core.Platforms.PlatformTriple.get_Current()
```

First verified case: Slay the Spire 2 (appid `2868840`, v0.115.0) + RitsuLib + RandomForeseer.

### Root cause

1. A DroidDeck container is glibc Linux (Ubuntu rootfs with path redirection, not bionic Android). .NET reports Linux x86_64: `IsOSPlatform(Linux)=True`, `IsOSPlatform(Android)=False`, `ProcessArchitecture=X64`.
2. But the container root exposes the Android host's real `/data` (directory) and `/system/build.prop` (file).
3. MonoMod's `PlatformDetection` uses a path heuristic to detect Android:

```csharp
else if (os == OSKind.Linux &&
    Directory.Exists("/data") && File.Exists("/system/build.prop")
)
{
    os = OSKind.Android;
}
```

4. `PlatformTriple.CreateCurrentSystem()` throws for `OSKind.Android`:

```csharp
OSKind.Android => throw new NotImplementedException(),
```

5. Result: the first Harmony/MonoMod patch that touches `PlatformTriple.Current` explodes, and mod loaders built on it (RitsuLib etc.) fail to initialize. MonoMod.Core is merged into `0Harmony.dll`; there is no standalone DLL to swap.

Ruled out (tested): libgcc preload, `/tmp` noexec, faking `/system` inside the rootfs (the container's `/system` is pinned to the Android host path), editing the Steam `localconfig.vdf` LaunchOptions or `LD_PRELOAD` in `game-environment.json` (Steam / DroidDeck overwrite them), `droiddeckctl env set --persistent LD_PRELOAD=...` (makes the session fail to start).

### Fix

- **`sts2hide.c` → `libsts2hide.so`**: x86_64 `LD_PRELOAD` shim (~17 KB). Hooks `stat/lstat/fstatat/statx/access/faccessat/open/open64/__xstat64/__lxstat64/__fxstatat64/__xstat/__lxstat/__fxstatat` and returns `ENOENT` **only for the exact paths `/data` (trailing slash allowed) and `/system/build.prop`**. Set `STS2HIDE_DEBUG=1` to log hits to stderr.
- **`patch_droiddeck_fex.py`**: patches `/usr/local/bin/droiddeck-fex` (DroidDeck's per-game launcher python script) so that, right after the `apply_config` line in `game_environment()`, it appends the shim to `env["LD_PRELOAD"]` **for the given appids only**. Idempotent; the first run backs the original up to `/root/sts2hide-backup/droiddeck-fex.bak` (never overwrites an existing backup).
- **`probe/`**: .NET probe project (net8.0) that confirms `Directory.Exists("/data")` flips from `True` to `False` inside the container.

### Usage

Prerequisite: `droiddeckctl` debugging commands (`guest`, ...) must be enabled in DroidDeck `Settings → Developer → developer tools → droiddeckctl`, otherwise they are refused. Without `droiddeckctl`, any shell inside the container works too.

1. **Build** (any x86_64 Linux / WSL with gcc):

   ```sh
   sh build.sh
   # produces libsts2hide.so; the reference build's md5 is bedfa41c7a304512617c31b3ca3a353b
   ```

2. **Copy into the container** to `/root/sts2hide/`:

   ```sh
   mkdir -p /root/sts2hide
   cp libsts2hide.so patch_droiddeck_fex.py /root/sts2hide/
   ```

   From a PC: `adb push <file> /storage/emulated/0/Android/data/com.droiddeck.launcher/files/` (readable by the container process; `/sdcard` usually is not), then copy from shared storage inside the container, or use a `droiddeckctl` session terminal.

3. **Patch** (defaults to appid `2868840`):

   ```sh
   python3 /root/sts2hide/patch_droiddeck_fex.py --appid 2868840
   python3 -m py_compile /usr/local/bin/droiddeck-fex
   ```

   Several appids: `--appid 2868840 --appid 123456` or `--appid 2868840,123456`. Other options: `--lib`, `--file`, `--backup`.

4. **Restart the Steam session and launch the game**: `droiddeckctl stop` → `droiddeckctl start steam --wait` → launch. Relaunching the game process alone normally works too, but a session restart proves the patch survives across sessions.

### Verify

- Probe: publish `probe/` with `dotnet publish -c Release -r linux-x64 --self-contained`, copy it into the container, run it with `/usr/local/bin/droiddeck-fex run -- /tmp/probe/probe` (under FEX it needs `DOTNET_EnableWriteXorExecute=0`, plus `DOTNET_GCHeapHardLimit=0x20000000` if GC fails with `0x8007000E`).
  - Before: `Directory.Exists(/data)=True`, `File.Exists(/system/build.prop)=True`
  - With `LD_PRELOAD=/root/sts2hide/libsts2hide.so`: `Directory.Exists(/data)=False`
- Game log: zero `NotImplementedException`, zero `PlatformTriple`; RitsuLib logs `Applying ... patches`, RandomForeseer logs `initialized`; the main menu lists the loaded mods (13 in our test).
- Verified across a session restart: after `stop` → `start steam`, `launch 2868840` focuses in 10–12 s and the log is clean.

### Uninstall

```sh
cp /root/sts2hide-backup/droiddeck-fex.bak /usr/local/bin/droiddeck-fex
rm -rf /root/sts2hide
```

### Notes

- **DroidDeck updates / runtime reinstalls overwrite `/usr/local/bin/droiddeck-fex`**, wiping the patch (and may wipe `/root/sts2hide`): just redo steps 1–3.
- Only the patched appids are affected; Steam itself and other games are untouched.
- Side effect: a game that genuinely relies on `/data` or `/system/build.prop` may misbehave — drop its appid from the condition or revert.
- Not needed / not effective for real Android (bionic) apps.
- If a newer MonoMod adds more path probes to its Android check, add those exact paths to `hidden_path()` in `sts2hide.c` and rebuild.
- **New mods for the same game need no rework**: `LD_PRELOAD` is process-wide, so every Harmony/MonoMod patch in the game process benefits.
- Don't try "rewriting the mod for ARM": mods are IL/.NET assemblies (architecture-independent) and x86_64 runs through FEX; the bug is OS detection, not the CPU architecture.

### Tested on

- DroidDeck 0.8.0085, runtime `ubuntu-r1-rc7` (Ubuntu 26.04.1 LTS variant, glibc)
- Device: RedMagic 10 Pro (NX789J), Android 16, arm64
- Game: Slay the Spire 2 v0.115.0 (appid 2868840, .NET 9.0.7 self-contained)
- Mods: RitsuLib 0.6.24, RandomForeseer 0.20.1

### License

MIT (see `LICENSE`). The patch modifies DroidDeck's (GPL-3.0) launcher script at runtime; this repository contains and redistributes no DroidDeck code.