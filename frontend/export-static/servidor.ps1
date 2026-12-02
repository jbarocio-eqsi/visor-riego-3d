param(
    [switch]$NoBrowser
)

# Servidor de archivos estáticos solo para localhost (sin administrador).
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath($PSScriptRoot).TrimEnd([IO.Path]::DirectorySeparatorChar) + [IO.Path]::DirectorySeparatorChar

$listener = $null
$port = 0
for ($candidatePort = 8765; $candidatePort -le 8865; $candidatePort++) {
    $candidate = New-Object System.Net.HttpListener
    $candidate.Prefixes.Add("http://localhost:$candidatePort/")
    try {
        $candidate.Start()
        $listener = $candidate
        $port = $candidatePort
        break
    } catch {
        $candidate.Close()
    }
}
if ($null -eq $listener) {
    Write-Host 'No se encontró un puerto libre entre 8765 y 8865. Cierre otros programas e intente de nuevo.'
    exit 1
}

$mime = @{
    '.html' = 'text/html; charset=utf-8'; '.htm' = 'text/html; charset=utf-8'
    '.js' = 'text/javascript; charset=utf-8'; '.mjs' = 'text/javascript; charset=utf-8'
    '.css' = 'text/css; charset=utf-8'
    '.json' = 'application/json; charset=utf-8'; '.geojson' = 'application/geo+json; charset=utf-8'
    '.xml' = 'application/xml'; '.txt' = 'text/plain; charset=utf-8'
    '.png' = 'image/png'; '.jpg' = 'image/jpeg'; '.jpeg' = 'image/jpeg'; '.webp' = 'image/webp'
    '.gif' = 'image/gif'; '.svg' = 'image/svg+xml'; '.ico' = 'image/x-icon'; '.ktx2' = 'image/ktx2'
    '.wasm' = 'application/wasm'
    '.glb' = 'model/gltf-binary'; '.gltf' = 'model/gltf+json'
    '.woff' = 'font/woff'; '.woff2' = 'font/woff2'; '.ttf' = 'font/ttf'
}

$entry = 'index.html'
if (-not (Test-Path -LiteralPath (Join-Path $root 'index.html') -PathType Leaf) -and (Test-Path -LiteralPath (Join-Path $root 'export.html') -PathType Leaf)) {
    $entry = 'export.html'
}

Write-Host "Visor disponible en http://localhost:$port/$entry"
Write-Host 'Mantenga esta ventana abierta mientras use el visor. Ciérrela o pulse Ctrl+C para detenerlo.'
if (-not $NoBrowser) {
    try { Start-Process "http://localhost:$port/$entry" } catch { Write-Host "Abra manualmente http://localhost:$port/$entry en su navegador." }
}

try {
    while ($listener.IsListening) {
        $task = $listener.GetContextAsync()
        # Espera en intervalos cortos para que Ctrl+C pueda interrumpir.
        while (-not $task.AsyncWaitHandle.WaitOne(250)) { }
        $context = $task.GetAwaiter().GetResult()
        $response = $context.Response
        try {
            $rawPath = $context.Request.Url.AbsolutePath
            $path = [Uri]::UnescapeDataString($rawPath).Replace('/', '\')
            if ($path.Split('\') -contains '..' -or $path.Contains(':') -or $path.Contains([string][char]0)) {
                $response.StatusCode = 403
                continue
            }
            $relative = $path.TrimStart('\')
            if (-not $relative) { $relative = $entry }
            $file = [IO.Path]::GetFullPath([IO.Path]::Combine($root, $relative))
            if (-not $file.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) {
                $response.StatusCode = 403
                continue
            }
            if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
                $response.StatusCode = 404
                continue
            }
            $extension = [IO.Path]::GetExtension($file).ToLowerInvariant()
            if ($mime.ContainsKey($extension)) { $response.ContentType = $mime[$extension] } else { $response.ContentType = 'application/octet-stream' }
            $bytes = [IO.File]::ReadAllBytes($file)
            $response.ContentLength64 = $bytes.Length
            if ($context.Request.HttpMethod -ne 'HEAD') {
                $response.OutputStream.Write($bytes, 0, $bytes.Length)
            }
        } catch {
            try { $response.StatusCode = 500 } catch { }
        } finally {
            try { $response.Close() } catch { }
        }
    }
} finally {
    $listener.Close()
    Write-Host 'Servidor detenido.'
}
