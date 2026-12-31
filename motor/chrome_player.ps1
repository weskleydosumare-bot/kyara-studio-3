$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$video = $env:KYARA_CHROME_VIDEO
if ($video -cnotmatch '\A[A-Za-z0-9_-]{11}\z') { exit 1 }
$watch = 'https://www.youtube.com/watch?v=' + $video
$watchPattern = '\Ahttps://(?:www\.)?youtube\.com/watch\?(?:[^&#]+&)*v=' + [regex]::Escape($video) + '(?:[&#]|\z)'
$session = [Diagnostics.Process]::GetCurrentProcess().SessionId
$chrome = Get-Process chrome -ErrorAction SilentlyContinue |
    Where-Object { $_.SessionId -eq $session -and $_.Path } | Select-Object -First 1
if (-not $chrome -or $session -eq 0) { exit 1 }
$chromePath = $chrome.Path

Add-Type -AssemblyName System.Drawing, UIAutomationClient, UIAutomationTypes
Add-Type -ReferencedAssemblies System.Drawing -TypeDefinition @"
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

public static class KyaraChrome {
    [StructLayout(LayoutKind.Sequential)] private struct Rect { public int Left, Top, Right, Bottom; }
    [StructLayout(LayoutKind.Sequential)] private struct Point { public int X, Y; }
    private delegate bool Callback(IntPtr hwnd, IntPtr data);
    [DllImport("user32.dll")] private static extern bool EnumWindows(Callback callback, IntPtr data);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr hwnd);
    [DllImport("user32.dll")] private static extern bool GetClientRect(IntPtr hwnd, out Rect area);
    [DllImport("user32.dll")] private static extern bool ClientToScreen(IntPtr hwnd, ref Point point);
    [DllImport("user32.dll")] private static extern bool PrintWindow(IntPtr hwnd, IntPtr dc, uint flags);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] private static extern int GetClassName(IntPtr hwnd, StringBuilder name, int size);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int pid);
    [DllImport("user32.dll")] private static extern bool PostMessage(IntPtr hwnd, uint msg, IntPtr a, IntPtr b);
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();

    public static IntPtr[] Windows() {
        var windows = new List<IntPtr>();
        EnumWindows((hwnd, unused) => {
            if (!IsWindowVisible(hwnd) || IsIconic(hwnd)) return true;
            var name = new StringBuilder(32);
            GetClassName(hwnd, name, name.Capacity);
            if (name.ToString() == "Chrome_WidgetWin_1") windows.Add(hwnd);
            return true;
        }, IntPtr.Zero);
        return windows.ToArray();
    }

    public static int ProcessId(IntPtr hwnd) {
        int pid;
        GetWindowThreadProcessId(hwnd, out pid);
        return pid;
    }

    public static void Close(IntPtr hwnd) {
        PostMessage(hwnd, 0x10, IntPtr.Zero, IntPtr.Zero);
    }

    public static byte[] Frame(IntPtr hwnd, int left, int top, int width, int height) {
        Rect client;
        var origin = new Point();
        if (!GetClientRect(hwnd, out client) || !ClientToScreen(hwnd, ref origin)
            || client.Right <= 0 || client.Bottom <= 0 || client.Right > 4096 || client.Bottom > 3072)
            return null;
        var crop = new Rectangle(left - origin.X, top - origin.Y, width, height);
        if (width < 320 || height < 180 || (double)width / height < 1.3 || (double)width / height > 2.5
            || !new Rectangle(0, 0, client.Right, client.Bottom).Contains(crop))
            return null;
        using (var bitmap = new Bitmap(client.Right, client.Bottom, PixelFormat.Format24bppRgb))
        using (var graphics = Graphics.FromImage(bitmap)) {
            var dc = graphics.GetHdc();
            bool ok;
            // PW_CLIENTONLY | PW_RENDERFULLCONTENT, para o conteúdo composto do Chrome.
            try { ok = PrintWindow(hwnd, dc, 3); }
            finally { graphics.ReleaseHdc(dc); }
            if (!ok) return null;
            using (var frame = bitmap.Clone(crop, PixelFormat.Format24bppRgb))
            using (var stream = new MemoryStream()) {
                frame.Save(stream, ImageFormat.Png);
                return stream.ToArray();
            }
        }
    }
}
"@
[void][KyaraChrome]::SetProcessDPIAware()

$scope = [System.Windows.Automation.TreeScope]::Descendants
$type = [System.Windows.Automation.AutomationElement]::ControlTypeProperty
$documentFilter = [System.Windows.Automation.PropertyCondition]::new($type,[System.Windows.Automation.ControlType]::Document)
$groupFilter = [System.Windows.Automation.PropertyCondition]::new($type,[System.Windows.Automation.ControlType]::Group)
$buttonFilter = [System.Windows.Automation.PropertyCondition]::new($type,[System.Windows.Automation.ControlType]::Button)
$addressProperty = [System.Windows.Automation.ValuePattern]::ValueProperty

function Get-WatchDocument([IntPtr]$handle) {
    $root = [System.Windows.Automation.AutomationElement]::FromHandle($handle)
    $document = $root.FindFirst($scope,$documentFilter)
    if ($document) {
        $address = $document.GetCurrentPropertyValue($addressProperty,$true)
        if ($address -is [string] -and $address -cmatch $watchPattern) { return $document }
    }
}

function Invoke-PlayerButton($button) {
    $pattern = $null
    if ($button.TryGetCurrentPattern([System.Windows.Automation.InvokePattern]::Pattern,[ref]$pattern)) {
        $pattern.Invoke()
    }
}

$window = [IntPtr]::Zero
$windowPid = 0
$inputPipe = [Console]::OpenStandardInput()
$stop = $inputPipe.ReadAsync([byte[]]::new(1),0,1)
$outputPipe = [Console]::OpenStandardOutput()
$writer = [IO.BinaryWriter]::new($outputPipe)
$timer = [Diagnostics.Stopwatch]::StartNew()
$before = [KyaraChrome]::Windows()
try {
    Start-Process -FilePath $chromePath -ArgumentList @("--app=$watch&autoplay=0&mute=1",'--window-size=1150,750','--mute-audio') | Out-Null
    $lastFrame = 0
    while (-not $stop.IsCompleted) {
        try {
            if ($window -eq [IntPtr]::Zero) {
                foreach ($candidate in [KyaraChrome]::Windows()) {
                    if ($candidate -in $before) { continue }
                    $pidFound = [KyaraChrome]::ProcessId($candidate)
                    $process = Get-Process -Id $pidFound -ErrorAction SilentlyContinue
                    if ($process.Path -ne $chromePath -or $process.SessionId -ne $session) { continue }
                    if (Get-WatchDocument $candidate) {
                        $window = $candidate
                        $windowPid = $pidFound
                        break
                    }
                }
            }
            if ($window -ne [IntPtr]::Zero -and [KyaraChrome]::ProcessId($window) -eq $windowPid) {
                $document = Get-WatchDocument $window
                if ($document) {
                    foreach ($group in $document.FindAll($scope,$groupFilter)) {
                        if ($group.Current.Name -notmatch '^(Player de v[ií]deo do YouTube|YouTube Video Player)$') { continue }
                        $live = $false
                        $playing = $false
                        $muted = $false
                        $play = $null
                        $mute = $null
                        foreach ($button in $group.FindAll($scope,$buttonFilter)) {
                            switch -Regex ($button.Current.Name) {
                                '^(Ao vivo|Live)$' { $live = $true }
                                '^(Pausa|Pausar|Pause)(\s|\z)' { $playing = $true }
                                '^(Reproduzir|Play)(\s|\z)' { $play = $button }
                                '^((Re)?ativar (o )?(som|[aá]udio)|Com [aá]udio|Unmute)(\s|\z)' { $muted = $true }
                                '^(Desativar (o )?(som|[aá]udio)|Sem (som|[aá]udio)|Silenciar|Mute)(\s|\z)' { $mute = $button }
                            }
                        }
                        if ($mute) { Invoke-PlayerButton $mute }
                        if ($live -and $muted -and $play) { Invoke-PlayerButton $play }
                        if ($live -and $playing -and $muted) {
                            $region = $group.Current.BoundingRectangle
                            $bytes = [KyaraChrome]::Frame($window,$region.X,$region.Y,$region.Width,$region.Height)
                            if ($bytes) {
                                $writer.Write([int]$bytes.Length)
                                $writer.Write([byte[]]$bytes)
                                $writer.Flush()
                                $lastFrame = $timer.ElapsedMilliseconds
                            }
                        }
                        break
                    }
                }
            }
        } catch [System.Windows.Automation.ElementNotAvailableException] {
            # O Chrome troca os elementos ao carregar o player.
        }
        if ($timer.ElapsedMilliseconds - $lastFrame -gt 25000) { break }
        Start-Sleep -Milliseconds 650
    }
} finally {
    if ($window -ne [IntPtr]::Zero -and [KyaraChrome]::ProcessId($window) -eq $windowPid) {
        try {
            if (Get-WatchDocument $window) { [KyaraChrome]::Close($window) }
        } catch [System.Windows.Automation.ElementNotAvailableException] {}
    }
    $writer.Dispose()
}
