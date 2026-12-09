using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.IO;
using System;

namespace AkademiTrack.Services
{
    public class MacOSAuthService : ISecureAuthService
    {
        public async Task<bool> AuthenticateAsync(string reason)
        {
            if (!RuntimeInformation.IsOSPlatform(OSPlatform.OSX))
                return false;

            // Built from Native/macOS/AkademiAuth.m
            var helperPath = Path.Combine(AppContext.BaseDirectory, "Helpers", "AkademiAuth");

            if (!File.Exists(helperPath))
                return false;

            using var process = new Process
            {
                StartInfo = new ProcessStartInfo
                {
                    FileName = helperPath,
                    UseShellExecute = false,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    CreateNoWindow = true
                }
            };
            if (!string.IsNullOrWhiteSpace(reason))
                process.StartInfo.ArgumentList.Add(reason);

            process.Start();
            await process.WaitForExitAsync();

            return process.ExitCode == 0;
        }
    }
}
