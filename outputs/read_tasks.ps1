# Windows built-in OCR. Input consists only of cropped HUD pixels from the parent.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new('zh-Hans-CN'))
if (-not $engine) { throw 'Chinese OCR unavailable.' }
$method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.IsGenericMethod -and $_.GetGenericArguments().Count -eq 1
} | Select-Object -First 1
$asTask = $method.MakeGenericMethod([Windows.Media.Ocr.OcrResult])
$inputBytes = [System.IO.BinaryReader]::new([Console]::OpenStandardInput())
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::WriteLine('READY')
while ($true) {
    try { $w = $inputBytes.ReadInt32(); $h = $inputBytes.ReadInt32() }
    catch [System.IO.EndOfStreamException] { break }
    if ($w -lt 1 -or $h -lt 1 -or $w -gt 3000 -or $h -gt 3000) { break }
    $pixels = $inputBytes.ReadBytes($w*$h)
    if ($pixels.Length -ne $w*$h) { break }
    $buffer = [System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]::AsBuffer($pixels)
    $bitmap = [Windows.Graphics.Imaging.SoftwareBitmap]::CreateCopyFromBuffer($buffer,[Windows.Graphics.Imaging.BitmapPixelFormat]::Gray8,$w,$h)
    try {
        $task = $asTask.Invoke($null,@($engine.RecognizeAsync($bitmap)))
        $result = $task.GetAwaiter().GetResult()
        $lines = @(foreach ($line in $result.Lines) {
            $first = $line.Words | Select-Object -First 1
            if ($first) {
                [PSCustomObject]@{y=[int](@($first.BoundingRect.Y)[0]); text=$line.Text}
            }
        })
        [Console]::WriteLine((ConvertTo-Json -InputObject $lines -Depth 3 -Compress))
    }
    finally { $bitmap.Dispose() }
}
