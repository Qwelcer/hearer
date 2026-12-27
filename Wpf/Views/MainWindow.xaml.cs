using System.Windows;
using System.Windows.Controls;
using Hearer.ViewModels;
using Microsoft.Win32;

namespace Hearer.Views;

public partial class MainWindow : Window
{
    private readonly MainViewModel model = new();
    private bool closing, done;

    private void OpenSettings(object sender, RoutedEventArgs e)
    {
        var button = (Button)sender;
        SystemTheme.IsChecked = model.Theme == "system";
        LightTheme.IsChecked = model.Theme == "light";
        DarkTheme.IsChecked = model.Theme == "dark";
        FolderPath.Text = model.Folder ?? "Подключение…";
        button.ContextMenu.PlacementTarget = button;
        button.ContextMenu.IsOpen = true;
    }

    private async void ChangeTheme(object sender, RoutedEventArgs e) =>
        await SaveSetting("theme", (string)((MenuItem)sender).Tag);

    private async void ChooseFolder(object sender, RoutedEventArgs e)
    {
        var dialog = new OpenFolderDialog { Title = "Папка для записей и транскрипций" };
        if (System.IO.Directory.Exists(model.Folder)) dialog.InitialDirectory = model.Folder!;
        if (dialog.ShowDialog(this) == true) await SaveSetting("folder", dialog.FolderName);
    }

    private async Task SaveSetting(string command, string value)
    {
        var error = await model.ChangeSetting(command, value);
        if (error != null && !closing)
            MessageBox.Show(this, error, "Настройки", MessageBoxButton.OK, MessageBoxImage.Warning);
    }

    private void SystemPreferenceChanged(object sender, UserPreferenceChangedEventArgs e) =>
        Dispatcher.InvokeAsync(model.ApplyTheme);

    private void MinimizeWindow(object sender, RoutedEventArgs e) => SystemCommands.MinimizeWindow(this);
    private void ExitWindow(object sender, RoutedEventArgs e) => SystemCommands.CloseWindow(this);
    private void ZoomWindow(object sender, RoutedEventArgs e)
    {
        if (WindowState == WindowState.Maximized) SystemCommands.RestoreWindow(this);
        else SystemCommands.MaximizeWindow(this);
    }

    protected override void OnStateChanged(EventArgs e)
    {
        base.OnStateChanged(e);
        bool maximized = WindowState == WindowState.Maximized;
        ZoomButton.Content = maximized ? "\uE923" : "\uE922";
        string label = maximized ? "Восстановить" : "Развернуть";
        ZoomButton.ToolTip = label;
        System.Windows.Automation.AutomationProperties.SetName(ZoomButton, label);
    }

    public MainWindow()
    {
        InitializeComponent();
        DataContext = model;
        SystemEvents.UserPreferenceChanged += SystemPreferenceChanged;
        Closed += (_, _) => SystemEvents.UserPreferenceChanged -= SystemPreferenceChanged;
        Loaded += async (_, _) => await model.Run();
        SizeChanged += (_, _) => {
            Sidebar.Width = ActualWidth < 1040 ? 245 : 298;
            System.Windows.Controls.Grid.SetRow(Controls, ActualWidth < 1120 ? 1 : 0);
            Controls.Margin = ActualWidth < 1120 ? new Thickness(0,12,0,0) : default;
        };
        Closing += async (_, e) => {
            if (done) return;
            e.Cancel = true;
            if (closing) return;
            closing = true;
            IsEnabled = false;
            await Task.Yield();
            try { await model.CloseAsync(); }
            finally { done = true; Close(); }
        };
    }
}
