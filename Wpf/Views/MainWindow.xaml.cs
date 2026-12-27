using System.Windows;
using Hearer.ViewModels;

namespace Hearer.Views;

public partial class MainWindow : Window
{
    private readonly MainViewModel model = new();
    private bool closing, done;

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
