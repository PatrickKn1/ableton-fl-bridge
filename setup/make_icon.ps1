# SPDX-License-Identifier: GPL-3.0-or-later
# Draws the icon, an arch bridge made of piano roll notes, into the assets folder. Run it again after changing a shape here.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$out = Join-Path (Split-Path $PSScriptRoot) 'assets'; New-Item -ItemType Directory -Force $out | Out-Null
$slate, $cable, $green, $orange = '#26333A', '#6F8C88', '#A9D9B4', '#F5A543' | ForEach-Object { [Drawing.ColorTranslator]::FromHtml($_) }

function Round($g, $color, $x, $y, $w, $h, $r) {
    $p = New-Object Drawing.Drawing2D.GraphicsPath; $d = 2 * $r
    $p.AddArc($x, $y, $d, $d, 180, 90); $p.AddArc($x + $w - $d, $y, $d, $d, 270, 90)
    $p.AddArc($x + $w - $d, $y + $h - $d, $d, $d, 0, 90); $p.AddArc($x, $y + $h - $d, $d, $d, 90, 90); $p.CloseFigure()
    $b = New-Object Drawing.SolidBrush $color; $g.FillPath($b, $p); $b.Dispose(); $p.Dispose()
}

# everything is placed on a 256 grid; what has to stay readable at 16 pixels decides the shapes
function Draw($size) {
    $big = New-Object Drawing.Bitmap 1024, 1024; $g = [Drawing.Graphics]::FromImage($big); $g.SmoothingMode = 'AntiAlias'; $g.ScaleTransform(4, 4)
    Round $g $slate 4 4 248 248 50
    $small = $size -le 32
    # the arch: notes that climb and come down again. Small sizes get sturdier ones and no cables.
    $h = if ($small) { 34 } else { 28 }
    if (-not $small) { foreach ($c in @(66, 110), @(125, 70), @(184, 110)) { Round $g $cable $c[0] $c[1] 6 (172 - $c[1]) 1 } }
    foreach ($n in @(12, 122), @(56, 82), @(103, 52), @(150, 82), @(194, 122)) { Round $g $green $n[0] $n[1] 50 $h 8 }
    # the road from edge to edge, on two piers that reach the bottom
    foreach ($x in 46, 188) { Round $g $orange $x 170 22 78 2 }
    $b = New-Object Drawing.SolidBrush $orange; $g.FillRectangle($b, 4, 170, 248, $(if ($small) { 30 } else { 24 })); $b.Dispose()
    $g.Dispose()
    $b = New-Object Drawing.Bitmap $size, $size; $g = [Drawing.Graphics]::FromImage($b)
    $g.InterpolationMode = 'HighQualityBicubic'; $g.PixelOffsetMode = 'HighQuality'; $g.CompositingQuality = 'HighQuality'
    $g.DrawImage($big, (New-Object Drawing.Rectangle 0, 0, $size, $size)); $g.Dispose(); $big.Dispose(); $b
}

# the classic format that every Windows program can read: pixels from the bottom row up, then an empty mask
function Classic($b) {
    $n = $b.Width; $m = New-Object IO.MemoryStream; $w = New-Object IO.BinaryWriter $m
    $w.Write([int]40); $w.Write([int]$n); $w.Write([int](2 * $n)); $w.Write([int16]1); $w.Write([int16]32); foreach ($i in 1..6) { $w.Write([int]0) }
    $d = $b.LockBits((New-Object Drawing.Rectangle 0, 0, $n, $n), 'ReadOnly', 'Format32bppArgb'); $row = New-Object byte[] (4 * $n)
    for ($y = $n - 1; $y -ge 0; $y--) { [Runtime.InteropServices.Marshal]::Copy([IntPtr]($d.Scan0.ToInt64() + $y * $d.Stride), $row, 0, $row.Length); $w.Write($row) }
    $b.UnlockBits($d); $w.Write((New-Object byte[] ([int][Math]::Ceiling($n / 32) * 4 * $n))); $w.Flush(); , $m.ToArray()
}
function Png($b) { $m = New-Object IO.MemoryStream; $b.Save($m, [Drawing.Imaging.ImageFormat]::Png); , $m.ToArray() }

$parts = foreach ($size in 16, 20, 24, 32, 40, 48, 64, 128, 256) {
    $b = Draw $size; $bytes = if ($size -lt 256) { Classic $b } else { Png $b }; $b.Dispose()
    @{ Size = $size; Bytes = $bytes }
}
$f = New-Object IO.BinaryWriter ([IO.File]::Create("$out\bridge.ico"))
$f.Write([uint16]0); $f.Write([uint16]1); $f.Write([uint16]$parts.Count); $at = 6 + 16 * $parts.Count
foreach ($p in $parts) {
    $f.Write([byte]($p.Size % 256)); $f.Write([byte]($p.Size % 256)); $f.Write([uint16]0); $f.Write([uint16]1); $f.Write([uint16]32)
    $f.Write([uint32]$p.Bytes.Length); $f.Write([uint32]$at); $at += $p.Bytes.Length
}
foreach ($p in $parts) { $f.Write([byte[]]$p.Bytes) }
$f.Close()
[IO.File]::WriteAllBytes("$out\icon.png", [byte[]]($parts | Where-Object { $_.Size -eq 256 }).Bytes)

# the small picture at the top of the installer's pages: on white, because .bmp knows no transparency
$b = New-Object Drawing.Bitmap 138, 138; $g = [Drawing.Graphics]::FromImage($b); $g.Clear([Drawing.Color]::White)
$i = Draw 138; $g.DrawImage($i, 0, 0, 138, 138); $g.Dispose(); $b.Save("$out\installer.bmp", [Drawing.Imaging.ImageFormat]::Bmp); $b.Dispose(); $i.Dispose()
"icon with $($parts.Count) sizes in $out"
