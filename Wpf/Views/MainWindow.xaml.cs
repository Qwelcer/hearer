using System.Windows;
using Hearer.ViewModels;

namespace Hearer.Views;

public partial class MainWindow : Window
{
    private readonly MainViewModel model = new();
    private bool closing, done;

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
