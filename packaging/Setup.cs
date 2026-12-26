using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Windows.Forms;

[assembly: AssemblyTitle("Aether Setup")]
[assembly: AssemblyVersion("1.0.0.0")]

internal static class Setup
{
    [STAThread]
    static int Main(string[] args)
    {
        bool verify = args.Length == 2 && args[0] == "--verify";
        if (args.Length != 0 && !verify) return 2;
        Application.EnableVisualStyles();
        string folder = Path.Combine(Path.GetTempPath(), "Aether-" + Guid.NewGuid().ToString("N"));
        string msi = Path.Combine(folder, "Aether.msi");
        try
        {
            if (!verify && MessageBox.Show(
                "Install Aether for your Windows account?\n\n" +
                "Setup will add desktop and Start menu shortcuts. Close Aether before continuing.\n\n" +
                "Microsoft Edge WebView2 Runtime is required.",
                "Aether Setup", MessageBoxButtons.OKCancel, MessageBoxIcon.Information)
                != DialogResult.OK) return 1602;
            Directory.CreateDirectory(folder);
            using (var payload = Assembly.GetExecutingAssembly().GetManifestResourceStream("Aether.msi"))
            using (var output = new FileStream(msi, FileMode.CreateNew, FileAccess.Write))
                payload.CopyTo(output);
            if (verify)
            {
                using (var hash = SHA256.Create())
                using (var original = File.OpenRead(args[1]))
                using (var copy = File.OpenRead(msi))
                    return hash.ComputeHash(original).SequenceEqual(hash.ComputeHash(copy)) ? 0 : 1;
            }
            var start = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "msiexec.exe"),
                "/i \"" + msi + "\" /qb /norestart") { UseShellExecute = false };
            using (var installer = Process.Start(start))
            {
                installer.WaitForExit();
                int code = installer.ExitCode;
                if (code == 1602) return code;
                if (code == 0 || code == 3010)
                    MessageBox.Show(code == 0 ? "Open Aether from your desktop or Start menu."
                        : "Restart Windows to finish installing Aether.", "Aether installed");
                else
                    MessageBox.Show("Windows Installer returned error " + code +
                        ". If Aether is already installed, uninstall it in Installed apps before retrying.",
                        "Aether Setup");
                return code;
            }
        }
        catch (Exception error)
        {
            if (!verify) MessageBox.Show(error.Message, "Aether Setup");
            return 1;
        }
        finally
        {
            try { File.Delete(msi); Directory.Delete(folder); }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
        }
    }
}
