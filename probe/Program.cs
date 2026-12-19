using System;
using System.IO;
using System.Runtime.InteropServices;

class Probe
{
    static void Show(string name, Func<object?> f)
    {
        try { Console.WriteLine($"{name}={f()}"); }
        catch (Exception e) { Console.WriteLine($"{name}=ERR {e.GetType().Name}: {e.Message}"); }
    }

    static void Main()
    {
        Console.WriteLine("=== RuntimeInformation ===");
        Show("OSDescription", () => RuntimeInformation.OSDescription);
        Show("OSArchitecture", () => RuntimeInformation.OSArchitecture);
        Show("ProcessArchitecture", () => RuntimeInformation.ProcessArchitecture);
        Show("FrameworkDescription", () => RuntimeInformation.FrameworkDescription);
        Show("IsOSPlatform(Linux)", () => RuntimeInformation.IsOSPlatform(OSPlatform.Linux));
        Show("IsOSPlatform(Android)", () => RuntimeInformation.IsOSPlatform(OSPlatform.Create("ANDROID")));
        Show("Environment.OSVersion", () => Environment.OSVersion);
        Show("Environment.Version", () => Environment.Version);

        Console.WriteLine("=== MonoMod PlatformDetection-equivalent checks ===");
        Show("Directory.Exists(/data)", () => Directory.Exists("/data"));
        Show("File.Exists(/system/build.prop)", () => File.Exists("/system/build.prop"));
        Show("Directory.Exists(/system)", () => Directory.Exists("/system"));

        Console.WriteLine("=== FileSystemInfo ===");
        Show("new DirectoryInfo(/data).Exists", () => new DirectoryInfo("/data").Exists);
        Show("new FileInfo(/system/build.prop).Exists", () => new FileInfo("/system/build.prop").Exists);
        Show("File.GetAttributes(/system/build.prop)", () => File.GetAttributes("/system/build.prop"));

        Console.WriteLine("=== Root listing ===");
        Show("Directory.GetDirectories(/)", () => string.Join(", ", Directory.GetDirectories("/")));
        Show("Directory.GetFiles(/)", () => string.Join(", ", Directory.GetFiles("/")));
        Show("CWD", () => Environment.CurrentDirectory);

        Console.WriteLine("=== Env ===");
        Show("ANDROID_ROOT", () => Environment.GetEnvironmentVariable("ANDROID_ROOT"));
        Show("ANDROID_DATA", () => Environment.GetEnvironmentVariable("ANDROID_DATA"));
        Show("DOTNET_ROOT", () => Environment.GetEnvironmentVariable("DOTNET_ROOT"));
        Show("HOME", () => Environment.GetEnvironmentVariable("HOME"));
        Show("LD_PRELOAD", () => Environment.GetEnvironmentVariable("LD_PRELOAD"));
    }
}