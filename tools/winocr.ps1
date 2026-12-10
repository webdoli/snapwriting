# Reads Korean text from a photo with the OCR engine that ships with Windows.
# Usage: powershell -File winocr.ps1 <image file> <output text file> [<small copy .jpg> <long edge>]
#   The small copy is the photo turned upright and shrunk, for a proofreader that compares it with the text.
#   If it cannot be made, the text is still written.
# Exit codes: 0 done, 1 cannot open the image, 2 no Korean OCR on this PC
# (Comments are in English because Windows PowerShell misreads Korean in a file without a BOM.)
# (Variable names ignore case in PowerShell: $SmallEdge must not be called $Edge, which is used below.)
param([string]$Image, [string]$Out, [string]$Small = '', [int]$SmallEdge = 1600)
$ErrorActionPreference = 'Stop'
try {
    Add-Type -AssemblyName System.Runtime.WindowsRuntime
    $null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
    $null = [Windows.Storage.StorageFolder, Windows.Storage, ContentType = WindowsRuntime]
    $null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
    $null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
    $null = [Windows.Graphics.Imaging.BitmapEncoder, Windows.Graphics, ContentType = WindowsRuntime]
    $null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]

    # Windows Runtime calls are asynchronous. These helpers wait for one (and return its result).
    $asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
    function Wait-Async($operation, $type) {
        $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
        $null = $task.Wait()
        $task.Result
    }
    $asTaskAction = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncAction' })[0]
    function Wait-Action($action) { $null = $asTaskAction.Invoke($null, @($action)).Wait() }

    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language 'ko'))
    if ($null -eq $engine) { exit 2 }

    $file = Wait-Async ([Windows.Storage.StorageFile]::GetFileFromPathAsync((Resolve-Path -LiteralPath $Image).ProviderPath)) ([Windows.Storage.StorageFile])
    $stream = Wait-Async ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Wait-Async ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])

    # Phones store which way is up in the photo. Respect it, and shrink photos that are too large for the engine.
    $transform = New-Object Windows.Graphics.Imaging.BitmapTransform
    $longest = [Math]::Max($decoder.PixelWidth, $decoder.PixelHeight)
    $limit = [Math]::Min(6000, [Windows.Media.Ocr.OcrEngine]::MaxImageDimension)
    if ($longest -gt $limit) {
        $transform.ScaledWidth = [uint32]($decoder.PixelWidth * $limit / $longest)
        $transform.ScaledHeight = [uint32]($decoder.PixelHeight * $limit / $longest)
    }
    $bitmap = Wait-Async ($decoder.GetSoftwareBitmapAsync(
        [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
        [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied,
        $transform,
        [Windows.Graphics.Imaging.ExifOrientationMode]::RespectExifOrientation,
        [Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)) ([Windows.Graphics.Imaging.SoftwareBitmap])

    $result = Wait-Async ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])

    # Where each line sits on the page, so that paragraphs can be found.
    $rows = @()
    foreach ($line in $result.Lines) {
        $boxes = @($line.Words | ForEach-Object { $_.BoundingRect })
        if ($boxes.Count -eq 0) { continue }
        $rows += [pscustomobject]@{
            Text   = $line.Text
            Left   = ($boxes | ForEach-Object { $_.X } | Measure-Object -Minimum).Minimum
            Top    = ($boxes | ForEach-Object { $_.Y } | Measure-Object -Minimum).Minimum
            Right  = ($boxes | ForEach-Object { $_.X + $_.Width } | Measure-Object -Maximum).Maximum
            Bottom = ($boxes | ForEach-Object { $_.Y + $_.Height } | Measure-Object -Maximum).Maximum
        }
    }
    function Get-Middle($values) {
        $sorted = @($values | Sort-Object)
        if ($sorted.Count -eq 0) { return 0 }
        $sorted[[int][Math]::Floor($sorted.Count / 2)]
    }
    $height = Get-Middle ($rows | ForEach-Object { $_.Bottom - $_.Top })
    $gap = Get-Middle @(for ($i = 1; $i -lt $rows.Count; $i++) { $rows[$i].Top - $rows[$i - 1].Bottom })
    $edge = Get-Middle ($rows | ForEach-Object { $_.Right })

    # A blank line goes before a line that starts a paragraph: after a wide gap, at an indent
    # (further right than the lines before and after it), or after a line that stopped short.
    $lines = New-Object System.Collections.Generic.List[string]
    for ($i = 0; $i -lt $rows.Count; $i++) {
        $row = $rows[$i]
        if ($i -gt 0) {
            $before = $rows[$i - 1]
            $spaced = ($row.Top - $before.Bottom) -gt ($gap + 0.7 * $height)
            $indented = (($row.Left - $before.Left) -gt (0.6 * $height)) -and (($i + 1 -ge $rows.Count) -or (($row.Left - $rows[$i + 1].Left) -gt (0.6 * $height)))
            $short = ($edge - $before.Right) -gt (2 * $height)
            if ($spaced -or $indented -or $short) { $lines.Add('') }
        }
        $lines.Add($row.Text)
    }
    # The small upright copy (JPEG). A failure here only means no copy: the text is still good.
    if ($Small) {
        try {
            $scale = [Math]::Min(1.0, $SmallEdge / $longest)
            $shrink = New-Object Windows.Graphics.Imaging.BitmapTransform
            $shrink.ScaledWidth = [uint32][Math]::Max(1, [Math]::Round($decoder.PixelWidth * $scale))
            $shrink.ScaledHeight = [uint32][Math]::Max(1, [Math]::Round($decoder.PixelHeight * $scale))
            $shrink.InterpolationMode = [Windows.Graphics.Imaging.BitmapInterpolationMode]::Fant
            $copy = Wait-Async ($decoder.GetSoftwareBitmapAsync(
                [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
                [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied,
                $shrink,
                [Windows.Graphics.Imaging.ExifOrientationMode]::RespectExifOrientation,
                [Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)) ([Windows.Graphics.Imaging.SoftwareBitmap])
            $folder = Wait-Async ([Windows.Storage.StorageFolder]::GetFolderFromPathAsync((Split-Path -Parent $Small))) ([Windows.Storage.StorageFolder])
            $target = Wait-Async ($folder.CreateFileAsync((Split-Path -Leaf $Small), [Windows.Storage.CreationCollisionOption]::ReplaceExisting)) ([Windows.Storage.StorageFile])
            $output = Wait-Async ($target.OpenAsync([Windows.Storage.FileAccessMode]::ReadWrite)) ([Windows.Storage.Streams.IRandomAccessStream])
            try {
                $encoder = Wait-Async ([Windows.Graphics.Imaging.BitmapEncoder]::CreateAsync([Windows.Graphics.Imaging.BitmapEncoder]::JpegEncoderId, $output)) ([Windows.Graphics.Imaging.BitmapEncoder])
                $encoder.SetSoftwareBitmap($copy)
                Wait-Action ($encoder.FlushAsync())
            } finally { $output.Dispose() }
        } catch {
            [Console]::Error.WriteLine("small copy: " + $_.Exception.Message)
            Remove-Item -LiteralPath $Small -ErrorAction SilentlyContinue
        }
    }

    [IO.File]::WriteAllText($Out, ($lines -join "`n"), (New-Object Text.UTF8Encoding $false))
    $stream.Dispose()  # let go of the photo so that it can be deleted
    exit 0
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
