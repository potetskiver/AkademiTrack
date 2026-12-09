using System;
using Avalonia;

namespace AkademiTrack
{
    internal sealed class Program
    {
        [STAThread]
        public static void Main(string[] args)
        {
            // AKADEMITRACK_LOG_CONSOLE=1: also send Trace/Debug output to stderr.
            if (Environment.GetEnvironmentVariable("AKADEMITRACK_LOG_CONSOLE") == "1")
                System.Diagnostics.Trace.Listeners.Add(new System.Diagnostics.ConsoleTraceListener(useErrorStream: true));

            // Start Avalonia app
            BuildAvaloniaApp().StartWithClassicDesktopLifetime(args);
        }

        public static AppBuilder BuildAvaloniaApp()
            => AppBuilder.Configure<App>()
                .UsePlatformDetect()
                .WithInterFont()
                .LogToTrace();
    }
}