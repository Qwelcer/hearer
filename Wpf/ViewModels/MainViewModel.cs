using System.ComponentModel;
using System.Windows;
using System.Windows.Input;
using Hearer.Models;
using Hearer.Services;
using Microsoft.Win32;

namespace Hearer.ViewModels;

sealed class Command(Action<object?> action) : ICommand
{
    public event EventHandler? CanExecuteChanged { add {} remove {} }
    public bool CanExecute(object? value) => true;
    public void Execute(object? value) => action(value);
}

sealed class MainViewModel : INotifyPropertyChanged
{
    public event PropertyChangedEventHandler? PropertyChanged;
    private void Notify(string? key = null) => PropertyChanged?.Invoke(this, new(key));
    private readonly Backend backend = new();
    private Snapshot? state;
    private Meeting[] all = [];
    private string search = "";
    private string? error;
    private bool closing, pending;
    public ICommand Action { get; }
    public MainViewModel() => Action = new Command(Execute);
    public string Theme { get; private set; } = "system";
    public string? Folder { get; private set; }
    private bool? light;
    public int Count => all.Length;
    public Meeting[] Visible { get; private set; } = [];
    public Meeting? Selected { get; private set; }
    public string Search {
        get => search;
        set { search = value; Filter(); Notify(nameof(Visible)); }
    }
    private void Filter()
    {
        Visible = all.Where(m => m.Title.Contains(search, StringComparison.OrdinalIgnoreCase)
        || m.Timeline.Any(s => s.Text.Contains(search, StringComparison.OrdinalIgnoreCase))).ToArray();
        for (int i = 0; i < Visible.Length; i++)
            Visible[i].Heading = i == 0 || Visible[i-1].Date != Visible[i].Date ? Visibility.Visible : Visibility.Collapsed;
    }

    public bool Recording => state?.Recording == true;
    public bool Paused => state?.Paused == true;
    public bool CanRecord => !pending && state is { Stopping:false } && (Recording || !state.Processing);
    public bool CanPause => CanRecord && Recording;
    public bool CanCopy => Selected?.Timeline.Length > 0;
    public bool CanOpen => Selected?.Files.Length > 0;
    public string Files => CanOpen ? string.Join("  ·  ", Selected!.Files) : "Файлы появятся после начала записи";
    public string Words { get; private set; } = "";
    public string CopyLabel { get; private set; } = "Копировать текст";
    public string Timer => TimeSpan.FromSeconds(state?.Duration ?? 0).ToString(@"hh\:mm\:ss");
    public string RecordText => Recording ? "Стоп" : "Начать запись";
    public string PauseText => Paused ? "Продолжить запись" : "Приостановить запись";
    public string Status => closing ? "Завершение работы…" : error != null ? "Ошибка" :
        state == null ? "Подключение…" : state.Stopping ? "Останавливаем запись" :
        Paused ? "Запись приостановлена" : Recording ? "Записывается" :
        state.Processing ? "Транскрибируется" : state.Notice?.Length > 0 ? "Ошибка" : "Готов к записи";
    public string Hint => error ?? (state?.Notice?.Length > 0 ? state.Notice :
        state?.Engine?.Length > 0 ? state.Engine : Recording ? "Загрузка модели…" : "Новая встреча");
    public string EmptyTitle => Selected?.Id == state?.Current && state?.Processing == true ? Status : "Транскрипция";
    public string EmptyHint => Selected == null ? "Начните запись или выберите встречу слева." :
        Selected.State == "processing" ? "Готовые реплики появятся здесь." : "Для этой встречи нет расшифровки.";

    private void Select(Meeting? m)
    {
        Selected = m;
        foreach (var item in all) item.Active = item == m;
        Visible = [.. Visible];
        Words = CanCopy ? m!.Plain.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries).Length + " слов" : "";
    }

    private async void Execute(object? arg)
    {
        if (closing) return;
        if (arg is Meeting m) { Select(m); Notify(); return; }
        if (arg is not string cmd) return;
        if (cmd == "copy") {
            try {
                Clipboard.SetText(Selected!.Plain);
                CopyLabel = "Скопировано";
                Notify(nameof(CopyLabel));
                await Task.Delay(1500);
                CopyLabel = "Копировать текст";
            } catch (Exception ex) { error = ex.Message; }
            Notify();
            return;
        }
        if (pending) return;
        pending = true;
        Notify();
        await Update(cmd, cmd == "open" ? Selected?.Id : null);
        pending = false;
        Notify();
    }

    public async Task<string?> ChangeSetting(string command, string value)
    {
        if (closing || pending) return "Дождитесь завершения текущего действия.";
        pending = true;
        Notify();
        await Update(command, value);
        pending = false;
        Notify();
        return error;
    }

    public void ApplyTheme()
    {
        bool useLight = Theme == "light" || (Theme == "system" &&
            Registry.GetValue(@"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                "AppsUseLightTheme", 1) is not 0);
        if (light == useLight) return;
        Application.Current.Resources.MergedDictionaries[0] = new ResourceDictionary {
            Source = new Uri($"/Hearer;component/Themes/{(useLight ? "Light" : "Dark")}.xaml", UriKind.Relative) };
        light = useLight;
    }

    private async Task Update(string cmd, string? arg = null)
    {
        try {
            var next = await Task.Run(() => backend.Send(cmd, arg));
            if (next.Error != null) { error = next.Error; Notify(); return; }
            if (cmd != "poll") error = null;
            if (next.Theme != null) {
                Theme = next.Theme;
                ApplyTheme();
            }
            if (next.Folder != null) Folder = next.Folder;
            if (next.History != null) {
                var id = next.Current != state?.Current ? next.Current : Selected?.Id;
                all = next.History;
                if (next.Recording && all.FirstOrDefault(x => x.Id == next.Current) is Meeting current)
                    current.Label = next.Paused ? "На паузе" : "Идёт запись";
                Filter();
                Select(all.FirstOrDefault(x => x.Id == id) ?? all.FirstOrDefault());
            }
            if (next.History == null && next.Theme == null && state != null &&
                next == (state with { History = null, Theme = null, Folder = null, Duration = next.Duration })) {
                if (state.Duration != next.Duration) { state = next; Notify(nameof(Timer)); }
                return;
            }
            state = next;
            Notify();
        } catch (Exception ex) {
            error = ex.Message;
            state = null;
            Notify();
        }
    }

    public async Task Run()
    {
        do {
            if (!pending) await Update("poll");
            await Task.Delay(300);
        } while (!closing && state != null);
    }

    public Task CloseAsync()
    {
        closing = true;
        Notify();
        return backend.CloseAsync();
    }
}
