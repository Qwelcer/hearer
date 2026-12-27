using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json;
using Hearer.Models;

namespace Hearer.Services;

sealed class Backend
{
    private Process? process;
    private readonly SemaphoreSlim gate = new(1);
    private readonly JsonSerializerOptions options = new(JsonSerializerDefaults.Web);
    private string? diagnostic;

    private Process Start()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null && !File.Exists(Path.Combine(dir.FullName, "wpf_bridge.py")))
            dir = dir.Parent;
        var root = dir?.FullName ?? throw new FileNotFoundException("Не найден wpf_bridge.py");
        var runtime = Path.Combine(root, "runtime-cpu", "python.exe");
        var installed = File.Exists(runtime);
        var data = Environment.GetEnvironmentVariable("HEARER_DATA_DIR") ?? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Hearer");
        var useCuda = Environment.GetEnvironmentVariable("HEARER_USE_CUDA") == "1";
        var packagedPython = useCuda ? Path.Combine(data, @"cuda060\Scripts\python.exe") : runtime;
        var python = installed ? packagedPython : new[] { @".venv-intel\Scripts\python.exe", @".venv\Scripts\python.exe" }
            .Select(p => Path.Combine(root, p)).FirstOrDefault(File.Exists)
            ?? throw new FileNotFoundException("Не найдено окружение Python для Hearer");
        var info = new ProcessStartInfo(python) {
            WorkingDirectory = root, UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
            StandardInputEncoding = new UTF8Encoding(false), StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8, ArgumentList = { "-X", "utf8", "-u", "wpf_bridge.py" }
        };
        if (installed) {
            info.Environment["HEARER_DATA_DIR"] = data;
            info.Environment.Remove("PYTHONHOME");
            info.Environment.Remove("PYTHONPATH");
            info.Environment["PYTHONNOUSERSITE"] = "1";
            info.Environment["PYTHONDONTWRITEBYTECODE"] = "1";
            info.Environment["PATH"] = Path.GetDirectoryName(runtime) + ";" + info.Environment["PATH"];
        }
        if (Environment.GetCommandLineArgs().Contains("--system-only"))
            info.ArgumentList.Add("--system-only");
        var p = Process.Start(info)!;
        p.ErrorDataReceived += (_, e) => { if (e.Data != null) diagnostic = e.Data; };
        p.BeginErrorReadLine();
        return p;
    }

    public async Task<Snapshot> Send(string cmd, string? arg)
    {
        await gate.WaitAsync().ConfigureAwait(false);
        try {
            var p = process ??= Start();
            if (p.HasExited) throw new IOException(diagnostic ?? "Python завершил работу");
            await p.StandardInput.WriteLineAsync(JsonSerializer.Serialize(new[] { cmd, arg })).ConfigureAwait(false);
            var line = await p.StandardOutput.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(30)).ConfigureAwait(false);
            return JsonSerializer.Deserialize<Snapshot>(line ?? throw new IOException(diagnostic ?? "Нет ответа Python"), options)!;
        }
        catch (TimeoutException) {
            if (process is { HasExited:false }) process.Kill(true);
            throw new IOException("Python не отвечает");
        }
        finally { gate.Release(); }
    }

    public async Task CloseAsync()
    {
        await gate.WaitAsync();
        try {
            if (process is not { HasExited:false }) return;
            process.StandardInput.Close();
            try { await process.WaitForExitAsync().WaitAsync(TimeSpan.FromMinutes(3)); }
            catch (TimeoutException) { process.Kill(true); await process.WaitForExitAsync(); }
        }
        finally { process?.Dispose(); gate.Release(); }
    }
}
