param([string]$Folder,[string]$Lang='en-US')
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Storage.StorageFile,Windows.Storage,ContentType=WindowsRuntime]
$null=[Windows.Storage.Streams.IRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrResult,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Globalization.Language,Windows.Globalization,ContentType=WindowsRuntime]
$asTask=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetGenericArguments().Count -eq 1 } | Select-Object -First 1
function Read-AsyncResult($operation,[type]$type) {
 $task=$asTask.MakeGenericMethod($type).Invoke($null,@($operation))
 $task.GetAwaiter().GetResult()
}
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($Lang))
if (!$engine){throw "Missing OCR language $Lang"}
foreach ($img in Get-ChildItem -LiteralPath $Folder -Filter '*.png'){
 $dest=$img.FullName+".$Lang.json"
 if (Test-Path -LiteralPath $dest){continue}
 $file=Read-AsyncResult ([Windows.Storage.StorageFile]::GetFileFromPathAsync($img.FullName)) ([Windows.Storage.StorageFile])
 $stream=Read-AsyncResult ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
 try{
  $dec=Read-AsyncResult ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bmp=Read-AsyncResult ($dec.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  try{
   $res=Read-AsyncResult ($engine.RecognizeAsync($bmp)) ([Windows.Media.Ocr.OcrResult])
   $lines=@(foreach($l in $res.Lines){foreach($w in $l.Words){$r=$w.BoundingRect;[pscustomobject]@{x=[int]$r.X;y=[int]$r.Y;w=[int]$r.Width;h=[int]$r.Height;text=$w.Text}}})
   [IO.File]::WriteAllText($dest,(ConvertTo-Json -Compress -InputObject $lines))
  }finally{$bmp.Dispose()}
 }finally{$stream.Dispose()}
}
