using System.Globalization;

namespace Hearer.Models;

public record Segment(int Start, string Text)
{
    public string Stamp => Meeting.Format(Start);
}

public record Meeting(string Id, string Title, DateTime Date, string Time, int Duration,
    Segment[] Timeline, string[] Files, string State)
{
    public static string Format(int seconds) => (seconds >= 3600 ? $"{seconds/3600}:" : "") +
        $"{seconds/60%60:00}:{seconds%60:00}";
    public string Day => Date == DateTime.Today ? "Сегодня" : Date == DateTime.Today.AddDays(-1)
        ? "Вчера" : Date.ToString("d MMMM yyyy", CultureInfo.GetCultureInfo("ru-RU"));
    public string Meta => $"{Time}   ·   {Format(Duration)}";
    public bool Active { get; set; }
    public System.Windows.Visibility Heading { get; set; }
    public string Label { get; set; } = State switch {
        "ready" => "Готово", "processing" => "Транскрибируется", _ => "Без расшифровки" };
    public string Color => State switch {
        "ready" => "Green", "processing" => "Blue", _ => "Orange" };
    public string Plain => string.Join(Environment.NewLine, Timeline.Select(x => x.Text));
}

public record Snapshot(bool Recording, bool Processing, bool Stopping, bool Paused,
    int Duration, string? Notice, string? Engine, string? Current, string? Theme,
    Meeting[]? History, string? Error, string? Folder);
