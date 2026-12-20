# droiddeck-monomod-fix

[![License: MITNC-1.0](https://img.shields.io/badge/License-MITNC--1.0-red.svg)](https://github.com/the-shop/mitnc/blob/main/LICENSE)

[中文](#中文) | [English](#english)

Fix for MonoMod/Harmony-based mod loaders in **DroidDeck** (Steam on Android, FEX-Emu x86_64 container): MonoMod misdetects the container as Android and throws `NotImplementedException`, so every Harmony patch fails and mods never load. A tiny `LD_PRELOAD` shim makes the game process see `/data` and `/system/build.prop` as missing, so MonoMod takes the normal Linux path. The shim is enabled **per game, persistently**, through DroidDeck's own per-game environment store — it survives a full App restart and a session restart.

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

已排除（实测无效）：libgcc 预加载、`/tmp` noexec、在 rootfs 里造 `/system` 目录（容器 `/system` 固定映射 Android 真实路径）、`droiddeckctl env set --persistent LD_PRELOAD=...`（会话起不来，`GUEST_EXIT 141`）、改 Steam `localconfig.vdf` 的 LaunchOptions（Steam 退出写回）、手改 guest 的 `/root/.config/droiddeck/game-environment.json`（每次会话启动被 App 重写）、直接改 rootfs 的 `/etc/ld.so.preload`（每次游戏启动被 `droiddeck-fex` 的 `install_preloads()` 重写）、改 `~/.local/share/Steam/compatibilitytools.d/droiddeck-fex/droiddeck-fex-tool`（每次游戏启动被 `/usr/local/bin/steam-compatibility` 的 `build_fex_tool()` 重写）。

### 方案

- **`sts2hide.c` → `libsts2hide.so`**：LD_PRELOAD 影子库（x86_64，17 KB）。hook `stat/lstat/fstatat/statx/access/faccessat/open/open64/__xstat64/__lxstat64/__fxstatat64/__xstat/__lxstat/__fxstatat`，**只对精确路径 `/data`（允许尾斜杠）和 `/system/build.prop` 返回 `ENOENT`**。`STS2HIDE_DEBUG=1` 时向 stderr 打印命中日志。仓库 `prebuilt/libsts2hide.so` 附同款实测预编译产物（17,088 字节，md5 `bedfa41c7a304512617c31b3ca3a353b`，sha256 `ce26afbce3ebd65edada187a8dd17d5345d6a12ec0cad4cbcf65fae488756618`，校验见 `prebuilt/SHA256SUMS.txt`），不想编译直接用。注意：这组 md5/sha 只对应这份参考产物（WSL Ubuntu、GCC 15.2.0）；换编译器/glibc/binutils 重编后的 md5 不同属正常（`.comment` 里的 GCC 版本串、`.note.gnu.build-id`、代码生成与段对齐/CET 标记都会变），不代表功能不同——判断功能等价看「注意」里的核对方法。
- **`set_game_preload.py`（推荐，持久化）**：往 DroidDeck App 自己的 per-game 环境变量存储 `<filesDir>/game-environment.json`（容器内看是 `/data/user/0/com.droiddeck.launcher/files/game-environment.json`）里写 `games["<appid>"]["LD_PRELOAD"]`。App 每次会话启动都会 `GameEnvironmentStore.publish()` 把它合并默认值后发布到 guest 的 `/root/.config/droiddeck/game-environment.json`，`droiddeck-fex` 启动游戏时 `game_environment()` → `apply_config()` 按 `SteamAppId` 把该键注入游戏进程。所以 **App 完全退出重开（冷启动）、会话重启都还在**；不碰任何会被 App 重新 stage 的 `/usr/local/bin/*` 脚本。
- **`patch_droiddeck_fex.py`（临时/调试用，不持久）**：给容器里的 `/usr/local/bin/droiddeck-fex`（DroidDeck 的游戏启动器 python 脚本）打补丁——在 `game_environment()` 的 `apply_config` 一行之后，**按 appid** 给 `env["LD_PRELOAD"]` 追加影子库路径。幂等；首次运行把原文件备份到 `/root/sts2hide-backup/droiddeck-fex.bak`（不覆盖已有备份）。注意：**App 冷启动时 `SessionFiles.stage()` 会按 `/usr/local/.droiddeck-staged` 清单重新 stage `/usr/local/bin/*`，补丁会被还原**——这是“App 完全退出后重开又红了”的原因。只适合当次会话内调试。
- **`probe/`**：.NET 探针工程（net8.0），用来在容器里验证 `Directory.Exists("/data")` 从 `True` 变成 `False`。

### 为什么之前“重开 App 又红了”（踩坑记录）

| 尝试 | 结果 | 原因 |
|---|---|---|
| 给 `/usr/local/bin/droiddeck-fex` 打补丁 | 当次会话有效；**App 完全退出再开就失效** | App 冷启动重新 stage `/usr/local/bin/*`（`SessionFiles.stage()` + `/usr/local/.droiddeck-staged` 清单，按 `size mtime 可执行` 判定） |
| 改 `compatibilitytools.d/droiddeck-fex/droiddeck-fex-tool` | 每次游戏启动被还原 | `/usr/local/bin/steam-compatibility` 的 `build_fex_tool()` 每次用模板重写 |
| 改 rootfs `/etc/ld.so.preload` 或预载库 | 每次游戏启动被还原 | `droiddeck-fex` 的 `install_preloads()` 重写 |
| `droiddeckctl env set --persistent LD_PRELOAD=...` | 会话启动失败 `GUEST_EXIT 141` | 与 native-guest hook 冲突 |
| 手改 guest `/root/.config/droiddeck/game-environment.json` | 被重写 | App 的 `GameEnvironmentStore.publish()` 覆盖 |
| **写 App 私有 `<filesDir>/game-environment.json`** | **App 冷启动后仍生效（实测）** | App 把它当自己的设置源，每次会话启动主动发布 |

实测（2026-12-20）：`droiddeckctl app restart`（`am force-stop` + 重开，`/usr/local/bin/droiddeck-fex` 已被还原为原版 md5 `beb22e0158b561f335e5596d5f0b1eae`）→ `start steam --wait` → `launch 2868840`：FEX 进程 `LD_PRELOAD` 含（映射后的）`/root/sts2hide/libsts2hide.so` 且 `maps` 里有 `libsts2hide.so`；`godot.log` 中 `NotImplementedException`=0、`PlatformTriple`=0，RitsuLib `Applying 784 patches...`，主菜单“已加载 15 个模组”。

注意：`apply_config` 对同名 key 是**整个替换**，所以 `LD_PRELOAD` 的值必须带上会话原有的三项（`libddsession.so`、`libfakeinput.so`、`libddnatv-hook.so`）；`set_game_preload.py` 的 `--base auto`（默认）会自动从当前 guest 进程环境里的 `LD_PRELOAD` 取。路径 `/root/sts2hide/libsts2hide.so` 写进配置即可，guest 启动链会把它映射成 `/data/data/com.droiddeck.launcher/files/linuxfs/root/sts2hide/libsts2hide.so`。

### 用法

前置：DroidDeck 的 `droiddeckctl` 调试命令（`guest` 等）需在 DroidDeck 设置 → Developer（开发者）里打开（`Setting → Developer → developer tools → droiddeckctl`），否则会被拒绝。没有 `droiddeckctl` 时，只要能在容器里执行 shell 命令（会话内终端等）也一样。

1. **编译**（任意 x86_64 Linux / WSL，需要 gcc）：

   ```sh
   sh build.sh
   # 生成 libsts2hide.so；与参考编译一致的 md5 是 bedfa41c7a304512617c31b3ca3a353b
   ```

   没有 gcc / 不想编译：直接用仓库里的 `prebuilt/libsts2hide.so`（在手机上实测过的同款产物，sha256 对照 `prebuilt/SHA256SUMS.txt`），跳过这一步。

2. **放进容器**：把 `libsts2hide.so` 和 `set_game_preload.py` 拷到容器的 `/root/sts2hide/`。

   ```sh
   mkdir -p /root/sts2hide
   cp libsts2hide.so set_game_preload.py /root/sts2hide/
   ```

   从电脑传：`adb push <文件> /storage/emulated/0/Android/data/com.droiddeck.launcher/files/`（容器进程可读这个目录；`/sdcard` 通常读不到），然后在容器里从共享存储拷过去；或直接用 `droiddeckctl` 的会话终端。

3. **写入持久化的 per-game 注入**（在容器里跑，不改任何系统脚本）：

   ```sh
   python3 /root/sts2hide/set_game_preload.py --appid 2868840
   # 可选：--lib 指定库路径（默认 /root/sts2hide/libsts2hide.so，可重复）
   #       --show 查看已存配置；--remove 撤掉该 appid 的库
   ```

   多个 appid：`--appid 2868840 --appid 123456` 或 `--appid 2868840,123456`。

4. **重启 Steam 会话再进游戏**：`droiddeckctl stop --timeout 60` → `droiddeckctl start steam --wait` → 启动游戏。之后 **App 完全退出重开也不用重做**。

5. （备选，只在本会话调试用）`python3 /root/sts2hide/patch_droiddeck_fex.py --appid 2868840` + `python3 -m py_compile /usr/local/bin/droiddeck-fex`；App 冷启动后会失效，需要重新跑。已装持久化方案时不需要它。

### 验证

- 探针：`probe/` 用 `dotnet publish -c Release -r linux-x64 --self-contained` 发布，推到容器后用 `/usr/local/bin/droiddeck-fex run -- /tmp/probe/probe` 运行（FEX 下需要 `DOTNET_EnableWriteXorExecute=0`，若 GC 报 `0x8007000E` 再加 `DOTNET_GCHeapHardLimit=0x20000000`）。
  - 修复前：`Directory.Exists(/data)=True`、`File.Exists(/system/build.prop)=True`
  - `LD_PRELOAD=/root/sts2hide/libsts2hide.so` 后：`Directory.Exists(/data)=False`
- 游戏日志：`NotImplementedException` 0 次、`PlatformTriple` 0 次；RitsuLib 出现 `Applying ... patches`，RandomForeseer 出现 `initialized`；主菜单显示已加载 mod 数（实测 13 → 15 个）。
- 进程核对：`for p in /proc/[0-9]*; do grep -q SlayTheSpire2 $p/cmdline 2>/dev/null && grep -c libsts2hide $p/maps; done` 命中 `libsts2hide.so`。
- 持久化实测：`droiddeckctl app restart`（force-stop 冷启动）→ `start steam --wait` → `launch 2868840 --wait`，日志干净、模组列表正常；`/usr/local/bin/droiddeck-fex` 此时是原版（未被修改）。
- 会话重启（`stop` → `start steam`）同样正常。

### 回退

```sh
# 1) 撤掉持久化注入（只删该 appid 的库，其余设置保留）
python3 /root/sts2hide/set_game_preload.py --appid 2868840 --remove
#    或整份删除（如果没用 App 设置过别的游戏环境变量）：
#    rm -f /data/user/0/com.droiddeck.launcher/files/game-environment.json
# 2) 如打过临时补丁，还原启动器
cp /root/sts2hide-backup/droiddeck-fex.bak /usr/local/bin/droiddeck-fex
# 3) 删除影子库与工具
rm -rf /root/sts2hide
```

改完重启一次会话（`droiddeckctl stop && droiddeckctl start steam --wait`）让 App 重新发布配置。

### 注意

- **App 完全退出重开（冷启动）不会丢 `set_game_preload.py` 写的配置**（存在 App 私有 filesDir）；但 **App 更新 / 清除数据 / 卸载重装** 会丢 App 数据文件，需要重跑 `set_game_preload.py`。**DroidDeck 更新 / 重装 runtime** 可能覆盖 `/usr/local/bin/*` 并清掉 `/root/sts2hide`：重新做「用法」第 1–3 步即可（脚本幂等）。
- 不要改 `compatibilitytools.d/.../droiddeck-fex-tool` 或 rootfs `/etc/ld.so.preload`：每次都会被重写。
- `set_game_preload.py` 的 `--base auto` 依赖运行时的 `LD_PRELOAD`（`droiddeckctl guest` 里就是那三项）；若从别的方式执行发现值不对，用 `--base none` 或 `--base <冒号分隔的原值>` 显式指定。
- 只影响配置了该 appid 的进程；Steam 本体及其他游戏不受影响。
- 副作用：如果某个游戏自己依赖 `/data` 或 `/system/build.prop`，它可能异常——`--remove` 撤掉即可。
- 对真正的 Android（bionic）应用无效，也不需要。
- 如果新版 MonoMod 的 Android 判定加了别的路径探测，在 `sts2hide.c` 的 `hidden_path()` 里加对应精确路径后重编、重推、重跑第 3 步。
- **重编产物 md5 与参考值不同 ≠ 坏了**：参考 md5 `bedfa41c7a304512617c31b3ca3a353b` 只对应 `prebuilt/` 里这份 GCC 15.2.0（Ubuntu）编出的二进制。换环境（编译器版本、glibc 头、binutils、`-O` 级别、strip 与否）重编后 md5 必然不同；功能等价按下面核对：
  1. `nm -D --defined-only libsts2hide.so` 应导出 16 个 hook 符号：`__access __fxstat64 __fxstatat __fxstatat64 __lxstat __lxstat64 __xstat __xstat64 access faccessat fstatat lstat open open64 stat statx`；
  2. `readelf -V libsts2hide.so` 的 GLIBC 版本需求不高于容器 glibc（实测 guest glibc 2.41；参考产物最高 `GLIBC_2.34`）；
  3. 容器内最稳妥用 `probe/`（x86_64，经 FEX 跑）：推到容器后 `/usr/local/bin/droiddeck-fex run -- /tmp/probe/probe`，应输出 `Directory.Exists(/data)=False`（`STS2HIDE_DEBUG=1` 时进程 stderr 还能看到 `[sts2hide] stat(/data) -> ENOENT` 等命中日志）。注意：guest 自带的 `python3`/`bash` 是 aarch64，别用 `LD_PRELOAD=<x86_64 .so> python3 ...` 来测——arm64 进程根本不会加载这个 x86_64 库；
  4. 进游戏后 `godot.log` 里 `NotImplementedException`=0、RitsuLib `Applying ... patches`、主菜单模组数正常。
- 同一游戏之后**新加 mod 不用重做**：`LD_PRELOAD` 是进程级的，进程里所有 Harmony/MonoMod 补丁都受益。
- 不要走「把 mod 重写成 ARM 兼容」：mod 是 IL/.NET 程序集（架构无关），x86_64 由 FEX 转译执行，问题是 OS 判定不是 CPU 架构。

### 附：另一个和本修复无关的坑（mod 初始化期碰游戏本地化）

本仓库的 shim 只修 MonoMod 的平台误判。2026-12-20 在杀戮尖塔2 v0.115.0 上还踩到另一类问题，记在这里方便后来人：

- **症状**：启用 CustomStart（定制开局，工坊 3777919172，v0.6.3）后游戏在启动时直接消失；`godot.log` 停在 `Calling initializer method of type CustomStartCode.ModInitializer` 之后再无输出；`/root/.local/share/SlayTheSpire2/sentry/pending/` 多出 SIGSEGV dump。PC（v0.111.1）同 mod 正常。
- **不是传输，也不是 mod 冲突**：手机与 PC 的 mod 三个文件逐字节一致（md5 同）；手机上 24 个 mod 全开，只要 mod 目录里预置一份合法的 `CustomStartConfig.json` 就能完整加载（补丁装上、主菜单配置按钮出现）。
- **触发点**：`CustomStartConfig.json` 不存在（或 `presets` 为空）时，`ConfigManager.Load()` 走「创建默认配置」分支 → `RecoverActiveSlot()` → `L("CONFIG_PRESET_CURRENT_DEFAULT")` → `new LocString("characters", key).GetRawText()`。此时游戏自己的 `LocManager.Initialize()` 还没跑（它在 `OneTimeInitialization.ExecuteEssential`，晚于 `ExecuteVeryEarly` → `ModManager.Initialize` 里的 mod 初始化），`LocManager.Instance == null`。PC 上这里抛 NRE 被 mod 的 `catch` 兜住；手机上同一行直接 SIGSEGV（RIP 在 .NET JIT 匿名代码页，栈帧返回地址全在 .NET 匿名区；.NET 9.0.7；`LocString`/`LocTable` 0.111.1 与 0.115.0 逐行一致，`LocManager` 只多了阿拉伯语相关）。另外 DroidDeck 给游戏注入了 PC 上没有的 `DOTNET_EnableWriteXorExecute=0`、`DOTNET_GCRegionRange=800000000`。
- **绕过**：把一份合法配置放到 `CustomStart.dll` 同目录的 `CustomStartConfig.json`（无论本地 mod 还是创意工坊目录，`GetConfigPath()` 都是「程序集同目录」）——`extras/customstart/CustomStartConfig.json` 是 PC 生成的种子（一个空 preset），实测能正常加载。该文件会带来一条非致命的 `ERROR ... looks like a mod manifest but is missing the 'id' field`（PC 同样有，可忽略）。

### 已测试环境

- DroidDeck 0.8.0085，runtime `ubuntu-r1-rc7`（Ubuntu 26.04.1 LTS variant，glibc）
- 设备：RedMagic 10 Pro（NX789J），Android 16，arm64
- 游戏：Slay the Spire 2 v0.115.0（appid 2868840，.NET 9.0.7 自包含）
- mod：RitsuLib 0.6.24、RandomForeseer 0.20.1 等 15 个

### 许可

本仓库代码使用 MITNC-1.0 许可（MIT + No Claude，见 `LICENSE`）。补丁在运行时修改 DroidDeck（GPL-3.0）的启动器脚本或 App 自己的环境设置文件；本仓库不包含、不重分发 DroidDeck 的任何代码。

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

Ruled out (tested): libgcc preload, `/tmp` noexec, faking `/system` inside the rootfs (the container's `/system` is pinned to the Android host path), `droiddeckctl env set --persistent LD_PRELOAD=...` (session fails to start, `GUEST_EXIT 141`), editing Steam's `localconfig.vdf` LaunchOptions (Steam rewrites it on exit), hand-editing the guest `/root/.config/droiddeck/game-environment.json` (the App rewrites it on every session start), editing the rootfs `/etc/ld.so.preload` directly (`droiddeck-fex`'s `install_preloads()` rewrites it on every launch), editing `~/.local/share/Steam/compatibilitytools.d/droiddeck-fex/droiddeck-fex-tool` (`/usr/local/bin/steam-compatibility`'s `build_fex_tool()` rewrites it on every launch).

### Fix

- **`sts2hide.c` → `libsts2hide.so`**: x86_64 `LD_PRELOAD` shim (~17 KB). Hooks `stat/lstat/fstatat/statx/access/faccessat/open/open64/__xstat64/__lxstat64/__fxstatat64/__xstat/__lxstat/__fxstatat` and returns `ENOENT` **only for the exact paths `/data` (trailing slash allowed) and `/system/build.prop`**. Set `STS2HIDE_DEBUG=1` to log hits to stderr. A prebuilt copy verified on device is in `prebuilt/libsts2hide.so` (17,088 bytes, md5 `bedfa41c7a304512617c31b3ca3a353b`, sha256 `ce26afbce3ebd65edada187a8dd17d5345d6a12ec0cad4cbcf65fae488756618`, see `prebuilt/SHA256SUMS.txt`) — use it directly if you don't want to compile. Note: those hashes only describe this reference artifact (WSL Ubuntu, GCC 15.2.0); rebuilding with another compiler/glibc/binutils legitimately yields a different md5 (the GCC version string in `.comment`, `.note.gnu.build-id`, codegen and section alignment/CET notes all change) — that does not mean it behaves differently; see "Notes" for the functional equivalence checks.
- **`set_game_preload.py` (recommended, persistent)**: writes `games["<appid>"]["LD_PRELOAD"]` into DroidDeck's own per-game environment store `<filesDir>/game-environment.json` (inside the guest: `/data/user/0/com.droiddeck.launcher/files/game-environment.json`). On every session start the App's `GameEnvironmentStore.publish()` merges the defaults and publishes it to the guest's `/root/.config/droiddeck/game-environment.json`; when a game launches, `droiddeck-fex`'s `game_environment()` → `apply_config()` injects the key for its `SteamAppId`. So it **survives a full App restart (cold start) and a session restart** — nothing under `/usr/local/bin/*` (which the App re-stages) is touched.
- **`patch_droiddeck_fex.py` (temporary / debugging only, not persistent)**: patches `/usr/local/bin/droiddeck-fex` (DroidDeck's per-game launcher python script) so that, right after the `apply_config` line in `game_environment()`, it appends the shim to `env["LD_PRELOAD"]` **for the given appids only**. Idempotent; the first run backs the original up to `/root/sts2hide-backup/droiddeck-fex.bak` (never overwrites an existing backup). Caveat: **on an App cold start, `SessionFiles.stage()` re-stages `/usr/local/bin/*` according to the `/usr/local/.droiddeck-staged` ledger and reverts the patch** — that is why "restarting the App brings the red error back". Only useful within the current session.
- **`probe/`**: .NET probe project (net8.0) that confirms `Directory.Exists("/data")` flips from `True` to `False` inside the container.

### Why "reopening the App turned red again" (pitfall log)

| Attempt | Result | Why |
|---|---|---|
| Patch `/usr/local/bin/droiddeck-fex` | Works until the App process is fully restarted | On cold start the App re-stages `/usr/local/bin/*` (`SessionFiles.stage()` + `/usr/local/.droiddeck-staged` ledger keyed by `size mtime executable`) |
| Edit `compatibilitytools.d/droiddeck-fex/droiddeck-fex-tool` | Reverted on every game launch | `/usr/local/bin/steam-compatibility`'s `build_fex_tool()` rewrites it from a template |
| Edit rootfs `/etc/ld.so.preload` or preload libs | Reverted on every game launch | `droiddeck-fex`'s `install_preloads()` rewrites them |
| `droiddeckctl env set --persistent LD_PRELOAD=...` | Session fails, `GUEST_EXIT 141` | Conflicts with the native-guest hook |
| Hand-edit guest `/root/.config/droiddeck/game-environment.json` | Overwritten | The App's `GameEnvironmentStore.publish()` overwrites it |
| **Write App-private `<filesDir>/game-environment.json`** | **Still works after an App cold start (verified)** | The App treats it as its own settings source and publishes it on every session start |

Measured (2026-12-20): `droiddeckctl app restart` (`am force-stop` + relaunch; `/usr/local/bin/droiddeck-fex` is back to the stock md5 `beb22e0158b561f335e5596d5f0b1eae`) → `start steam --wait` → `launch 2868840`: the FEX process `LD_PRELOAD` contains the (mapped) `/root/sts2hide/libsts2hide.so` and `/proc/<pid>/maps` lists `libsts2hide.so`; `godot.log` shows `NotImplementedException`=0, `PlatformTriple`=0, RitsuLib `Applying 784 patches...`, and the main menu reports 15 mods loaded.

Note: `apply_config` replaces a key **wholesale**, so the `LD_PRELOAD` value must also carry the session's own three entries (`libddsession.so`, `libfakeinput.so`, `libddnatv-hook.so`); `set_game_preload.py`'s `--base auto` (default) copies them from the current guest process environment. Write `/root/sts2hide/libsts2hide.so` in the config; the guest launch chain maps it to `/data/data/com.droiddeck.launcher/files/linuxfs/root/sts2hide/libsts2hide.so`.

### Usage

Prerequisite: `droiddeckctl` debugging commands (`guest`, ...) must be enabled in DroidDeck `Settings → Developer → developer tools → droiddeckctl`, otherwise they are refused. Without `droiddeckctl`, any shell inside the container works too.

1. **Build** (any x86_64 Linux / WSL with gcc):

   ```sh
   sh build.sh
   # produces libsts2hide.so; the reference build's md5 is bedfa41c7a304512617c31b3ca3a353b
   ```

   No gcc / don't want to compile: use `prebuilt/libsts2hide.so` from this repo (the same artifact built and tested on the device; compare its sha256 with `prebuilt/SHA256SUMS.txt`) and skip this step.

2. **Copy into the container** to `/root/sts2hide/`:

   ```sh
   mkdir -p /root/sts2hide
   cp libsts2hide.so set_game_preload.py /root/sts2hide/
   ```

   From a PC: `adb push <file> /storage/emulated/0/Android/data/com.droiddeck.launcher/files/` (readable by the container process; `/sdcard` usually is not), then copy from shared storage inside the container, or use a `droiddeckctl` session terminal.

3. **Write the persistent per-game injection** (inside the container; no system script is modified):

   ```sh
   python3 /root/sts2hide/set_game_preload.py --appid 2868840
   # optional: --lib to pick the library (default /root/sts2hide/libsts2hide.so, repeatable)
   #           --show to print the stored config; --remove to drop the library for that appid
   ```

   Several appids: `--appid 2868840 --appid 123456` or `--appid 2868840,123456`.

4. **Restart the Steam session and launch the game**: `droiddeckctl stop --timeout 60` → `droiddeckctl start steam --wait` → launch. From then on it keeps working across a **full App restart** without redoing anything.

5. (Alternative, current-session debugging only) `python3 /root/sts2hide/patch_droiddeck_fex.py --appid 2868840` + `python3 -m py_compile /usr/local/bin/droiddeck-fex`; it is reverted by an App cold start and must be re-applied. Not needed once the persistent method is in place.

### Verify

- Probe: publish `probe/` with `dotnet publish -c Release -r linux-x64 --self-contained`, copy it into the container, run it with `/usr/local/bin/droiddeck-fex run -- /tmp/probe/probe` (under FEX it needs `DOTNET_EnableWriteXorExecute=0`, plus `DOTNET_GCHeapHardLimit=0x20000000` if GC fails with `0x8007000E`).
  - Before: `Directory.Exists(/data)=True`, `File.Exists(/system/build.prop)=True`
  - With `LD_PRELOAD=/root/sts2hide/libsts2hide.so`: `Directory.Exists(/data)=False`
- Game log: zero `NotImplementedException`, zero `PlatformTriple`; RitsuLib logs `Applying ... patches`, RandomForeseer logs `initialized`; the main menu lists the loaded mods (13 → 15 in our tests).
- Process check: `for p in /proc/[0-9]*; do grep -q SlayTheSpire2 $p/cmdline 2>/dev/null && grep -c libsts2hide $p/maps; done` finds `libsts2hide.so`.
- Persistence verified: `droiddeckctl app restart` (force-stop cold start) → `start steam --wait` → `launch 2868840 --wait`: log clean, mod list normal; `/usr/local/bin/droiddeck-fex` is the stock file (unmodified).
- A session restart (`stop` → `start steam`) works as well.

### Uninstall

```sh
# 1) Drop the persistent injection (removes only the library for that appid, other settings kept)
python3 /root/sts2hide/set_game_preload.py --appid 2868840 --remove
#    or delete the whole file (if no other game env settings were made in the App UI):
#    rm -f /data/user/0/com.droiddeck.launcher/files/game-environment.json
# 2) If the temporary patch was applied, restore the launcher
cp /root/sts2hide-backup/droiddeck-fex.bak /usr/local/bin/droiddeck-fex
# 3) Remove the shim and tools
rm -rf /root/sts2hide
```

Restart the session once afterwards (`droiddeckctl stop && droiddeckctl start steam --wait`) so the App republishes the config.

### Notes

- **A full App restart (cold start) does not lose the config written by `set_game_preload.py`** (it lives in the App's private filesDir); however **an App update / clear data / reinstall** wipes App data files — rerun `set_game_preload.py`. **A DroidDeck update / runtime reinstall** may overwrite `/usr/local/bin/*` and wipe `/root/sts2hide`: redo steps 1–3 (the scripts are idempotent).
- Do not bother editing `compatibilitytools.d/.../droiddeck-fex-tool` or the rootfs `/etc/ld.so.preload`: both are rewritten every launch.
- `set_game_preload.py`'s `--base auto` relies on the runtime `LD_PRELOAD` (the three entries when run via `droiddeckctl guest`); if the value looks wrong when run another way, pass `--base none` or `--base <colon list>` explicitly.
- Only the configured appids are affected; Steam itself and other games are untouched.
- Side effect: a game that genuinely relies on `/data` or `/system/build.prop` may misbehave — undo with `--remove`.
- Not needed / not effective for real Android (bionic) apps.
- If a newer MonoMod adds more path probes to its Android check, add those exact paths to `hidden_path()` in `sts2hide.c`, rebuild, re-copy, rerun step 3.
- **A rebuilt .so with a different md5 is not broken**: the reference md5 `bedfa41c7a304512617c31b3ca3a353b` only describes the GCC 15.2.0 (Ubuntu) binary in `prebuilt/`. Another toolchain (compiler version, glibc headers, binutils, `-O` level, stripped or not) inevitably changes the hash. Check functional equivalence instead:
  1. `nm -D --defined-only libsts2hide.so` should export the 16 hook symbols: `__access __fxstat64 __fxstatat __fxstatat64 __lxstat __lxstat64 __xstat __xstat64 access faccessat fstatat lstat open open64 stat statx`;
  2. `readelf -V libsts2hide.so` must not require a newer GLIBC than the guest (guest glibc measured 2.41; the reference build needs at most `GLIBC_2.34`);
  3. inside the container, the reliable check is `probe/` (x86_64, run through FEX): copy it in and run `/usr/local/bin/droiddeck-fex run -- /tmp/probe/probe`, which should print `Directory.Exists(/data)=False` (with `STS2HIDE_DEBUG=1` the process stderr also shows `[sts2hide] stat(/data) -> ENOENT` hits). Note: the guest's own `python3`/`bash` are aarch64 — do not test with `LD_PRELOAD=<x86_64 .so> python3 ...`; an arm64 process never loads this x86_64 library;
  4. launch the game: `godot.log` shows zero `NotImplementedException`, RitsuLib `Applying ... patches`, and the mod count on the main menu is normal.
- **New mods for the same game need no rework**: `LD_PRELOAD` is process-wide, so every Harmony/MonoMod patch in the game process benefits.
- Don't try "rewriting the mod for ARM": mods are IL/.NET assemblies (architecture-independent) and x86_64 runs through FEX; the bug is OS detection, not the CPU architecture.

### Appendix: a different DroidDeck pitfall (not fixed by this shim)

The shim here only fixes the MonoMod platform misdetection. On 2026-12-20 we hit a second, unrelated failure on Slay the Spire 2 v0.115.0 and record it for whoever comes next:

- **Symptom**: enabling Custom Start (workshop 3777919172, v0.6.3) makes the game vanish during startup; `godot.log` ends right after `Calling initializer method of type CustomStartCode.ModInitializer`; a SIGSEGV dump appears under `/root/.local/share/SlayTheSpire2/sentry/pending/`. The same mod works on PC (v0.111.1).
- **Not a transfer problem, not a mod conflict**: the three mod files on the phone are byte-identical to the PC workshop copies; with all 24 mods enabled, the phone loads fine once a valid `CustomStartConfig.json` is already present (patches installed, main-menu config button present).
- **Trigger**: when `CustomStartConfig.json` is missing (or `presets` is empty), `ConfigManager.Load()` takes the "create default config" branch → `RecoverActiveSlot()` → `L("CONFIG_PRESET_CURRENT_DEFAULT")` → `new LocString("characters", key).GetRawText()`. At that moment the game's own `LocManager.Initialize()` has not run yet (it lives in `OneTimeInitialization.ExecuteEssential`, after the mod initialization inside `ExecuteVeryEarly` → `ModManager.Initialize`), so `LocManager.Instance == null`. On PC this raises an NRE that the mod's `catch` swallows; on the phone the same line becomes a native SIGSEGV (RIP in a .NET JIT anonymous page, stack return addresses all in .NET anonymous regions; .NET 9.0.7; `LocString`/`LocTable` identical between 0.111.1 and 0.115.0, `LocManager` only gained Arabic-language bits). DroidDeck also injects `DOTNET_EnableWriteXorExecute=0` and `DOTNET_GCRegionRange=800000000`, which the PC does not have.
- **Workaround**: put a valid config at `CustomStartConfig.json` next to `CustomStart.dll` (both local mods and workshop content — `GetConfigPath()` is assembly-relative). `extras/customstart/CustomStartConfig.json` is the PC-generated seed (one empty preset); it loads normally (verified). The file also triggers one non-fatal `ERROR ... looks like a mod manifest but is missing the 'id' field` (same on PC, ignore).

### Tested on

- DroidDeck 0.8.0085, runtime `ubuntu-r1-rc7` (Ubuntu 26.04.1 LTS variant, glibc)
- Device: RedMagic 10 Pro (NX789J), Android 16, arm64
- Game: Slay the Spire 2 v0.115.0 (appid 2868840, .NET 9.0.7 self-contained)
- Mods: RitsuLib 0.6.24, RandomForeseer 0.20.1 and others (15 in total)

### License

MITNC-1.0 (MIT + No Claude, see `LICENSE`). The patch modifies DroidDeck's (GPL-3.0) launcher script or the App's own environment settings file at runtime; this repository contains and redistributes no DroidDeck code.