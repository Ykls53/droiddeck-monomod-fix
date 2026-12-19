# MonoMod issue draft / 议题草稿

- Repo: https://github.com/MonoMod/MonoMod
- Title (EN): PlatformDetection misdetects glibc Linux containers as Android when `/data` and `/system/build.prop` are visible → `PlatformTriple.CreateCurrentSystem()` throws NotImplementedException
- Title (中文): glibc Linux 容器可见 `/data` 与 `/system/build.prop` 时 PlatformDetection 误判为 Android，`PlatformTriple.CreateCurrentSystem()` 抛 NotImplementedException

---

## English (post as a GitHub issue)

### What happens

Linux x86_64 (glibc) environment — a DroidDeck container (Ubuntu rootfs inside an Android phone, x86_64 games translated by FEX-Emu):

- `RuntimeInformation.IsOSPlatform(OSPlatform.Linux) == True`
- `RuntimeInformation.IsOSPlatform(OSPlatform.Create("ANDROID")) == False`
- `RuntimeInformation.ProcessArchitecture == X64`

But the container root exposes the Android host's `/data` (directory) and `/system/build.prop` (file).

`PlatformDetection` (src/MonoMod.Utils/PlatformDetection.cs) then does:

```csharp
else if (os == OSKind.Linux &&
    Directory.Exists("/data") && File.Exists("/system/build.prop")
)
{
    os = OSKind.Android;
}
```

and `PlatformTriple.CreateCurrentSystem()` (src/MonoMod.Core/Platforms/PlatformTriple.cs) throws:

```csharp
OSKind.Android => throw new NotImplementedException(),
```

Result: the first Harmony/MonoMod patch that touches `PlatformTriple.Current` throws `NotImplementedException` — Harmony patching is completely broken in this environment.

Reproduced with Slay the Spire 2 (Godot .NET; MonoMod.Core is merged into the game's `0Harmony.dll`) and RitsuLib: `NotImplementedException at MonoMod.Core.Platforms.PlatformTriple.CreateCurrentSystem()` → `TypeInitializationException` → mod loader aborts. The same `PlatformTriple.CreateCurrentSystem()` stack also shows up in MelonLoader-on-Android (JNI) logs from 2024 (https://pastebin.com/MrM56heZ).

### Note on PR #331

PR #331 ("Add Android support") adds an AndroidSystem for real Android/bionic. It does not cover this case: the runtime here is glibc Linux, and the right answer is `OSKind.Linux`, not `OSKind.Android`.

### Suggestion

- Prefer a runtime signal over the path heuristic, e.g. `RuntimeInformation.IsOSPlatform(OSPlatform.Create("ANDROID"))`, or require an Android-specific marker in addition to the paths (bionic libc / `/system/bin/linker64`), or check `ANDROID_ROOT` / `ANDROID_DATA` environment variables.
- And/or provide an escape hatch, e.g. an environment variable to force the OS kind.

### Current workaround

An `LD_PRELOAD` shim that returns `ENOENT` for exactly `/data` and `/system/build.prop`, so MonoMod keeps `OSKind.Linux` and uses the Linux platform:

https://github.com/Ykls53/droiddeck-monomod-fix

---

## 中文（同内容，可单独贴或作对照）

### 现象

Linux x86_64（glibc）环境——DroidDeck 容器（Android 手机里的 Ubuntu rootfs，x86_64 游戏由 FEX-Emu 转译）：

- `RuntimeInformation.IsOSPlatform(OSPlatform.Linux) == True`
- `RuntimeInformation.IsOSPlatform(OSPlatform.Create("ANDROID")) == False`
- `RuntimeInformation.ProcessArchitecture == X64`

但容器根目录暴露了 Android 宿主的 `/data`（目录）和 `/system/build.prop`（文件）。

`PlatformDetection`（src/MonoMod.Utils/PlatformDetection.cs）因此把 OS 判成 Android（代码同上），而 `PlatformTriple.CreateCurrentSystem()`（src/MonoMod.Core/Platforms/PlatformTriple.cs）对 `OSKind.Android` 直接 `throw new NotImplementedException()`。

结果：第一个访问 `PlatformTriple.Current` 的 Harmony/MonoMod 补丁就抛 `NotImplementedException`，Harmony 补丁在这个环境里完全不可用。

复现：Slay the Spire 2（Godot .NET，MonoMod.Core 合并在游戏的 `0Harmony.dll` 里）+ RitsuLib：`NotImplementedException at MonoMod.Core.Platforms.PlatformTriple.CreateCurrentSystem()` → `TypeInitializationException` → mod 加载器中止。同样的 `PlatformTriple.CreateCurrentSystem()` 堆栈也出现在 2024 年 MelonLoader-Android（JNI）的日志里（https://pastebin.com/MrM56heZ）。

### 关于 PR #331

PR #331（Add Android support）给的是真正的 Android/bionic 用的 AndroidSystem，不覆盖本场景：这里是 glibc Linux，正确的判定应是 `OSKind.Linux` 而不是 `OSKind.Android`。

### 建议

- 用运行时信号替代路径启发式，例如 `RuntimeInformation.IsOSPlatform(OSPlatform.Create("ANDROID"))`；或在路径条件之外再加一个 Android 专属标记（bionic libc / `/system/bin/linker64`）；或看 `ANDROID_ROOT` / `ANDROID_DATA` 环境变量。
- 和/或提供逃生口，例如一个环境变量强制指定 OS kind。

### 目前的自助 workaround

一个只让 `/data` 与 `/system/build.prop` 返回 `ENOENT` 的 `LD_PRELOAD` 影子库，让 MonoMod 保持 `OSKind.Linux` 走 Linux 平台：

https://github.com/Ykls53/droiddeck-monomod-fix