using System;
using System.Linq;
using System.Threading.Tasks;
#if WINDOWS10_0_17763_0_OR_GREATER
using Avalonia;
using Avalonia.Controls.ApplicationLifetimes;
using Avalonia.Threading;
using Windows.Security.Credentials.UI;
#endif

namespace AkademiTrack.Services
{
    /// <summary>
    /// Windows Hello (PIN, fingerprint or face) check before revealing the stored password.
    /// Calls UserConsentVerifier in-process; this replaced the prebuilt WinHelloAuth.exe
    /// helper, which had no source in the repo and needed the VC++ runtime.
    /// Only available in Windows builds (net10.0-windows TFM); elsewhere returns false.
    /// </summary>
    public class WindowsHelloAuthService : ISecureAuthService
    {
        public async Task<bool> AuthenticateAsync(string reason)
        {
#if WINDOWS10_0_17763_0_OR_GREATER
            try
            {
                var message = string.IsNullOrWhiteSpace(reason) ? "Bekreft identitet" : reason;

                var availability = await UserConsentVerifier.CheckAvailabilityAsync();
                if (availability != UserConsentVerifierAvailability.Available)
                {
                    System.Diagnostics.Debug.WriteLine($"[WindowsHello] Not available: {availability}");
                    return false;
                }

                // Parent the prompt to our window so it appears in front of the app.
                var hwnd = await Dispatcher.UIThread.InvokeAsync(GetActiveWindowHandle);
                var result = hwnd != IntPtr.Zero
                    ? await UserConsentVerifierInterop.RequestVerificationForWindowAsync(hwnd, message)
                    : await UserConsentVerifier.RequestVerificationAsync(message);

                return result == UserConsentVerificationResult.Verified;
            }
            catch (Exception ex)
            {
                System.Diagnostics.Debug.WriteLine($"[WindowsHello] Error: {ex.Message}");
                return false;
            }
#else
            await Task.CompletedTask;
            return false;
#endif
        }

#if WINDOWS10_0_17763_0_OR_GREATER
        private static IntPtr GetActiveWindowHandle()
        {
            if (Application.Current?.ApplicationLifetime is not IClassicDesktopStyleApplicationLifetime desktop)
                return IntPtr.Zero;

            var window = desktop.Windows.FirstOrDefault(w => w.IsActive) ?? desktop.MainWindow;
            return window?.TryGetPlatformHandle()?.Handle ?? IntPtr.Zero;
        }
#endif
    }
}
