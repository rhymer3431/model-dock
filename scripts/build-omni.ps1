$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot
$src = Join-Path $root 'runtime/omni'
$commit = 'a650381a67905fd6ad08b323ed026b042a07b623'
if (!(Test-Path "$src/.git")) {
    git init -q $src
    git -C $src fetch --depth 1 https://github.com/ServeurpersoCom/omnivoice.cpp $commit
    git -C $src checkout -q --detach FETCH_HEAD
}
if ((git -C $src rev-parse HEAD) -ne $commit) { throw 'Unexpected OmniVoice revision' }
git -C $src submodule update --init --depth 1
if ($LASTEXITCODE) { throw 'ggml checkout failed' }
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$vs = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$vs) { throw 'Install Visual Studio Build Tools with Desktop development with C++ and CMake.' }
$cuda = $env:CUDA_PATH
if (!$cuda) { $cuda = "$env:USERPROFILE\miniforge3\envs\sf3d\Library" }
if (!(Test-Path "$cuda/bin/nvcc.exe")) { throw 'Set CUDA_PATH to a CUDA 12.8+ toolkit.' }
$cmakeDir = "$vs\Common7\IDE\CommonExtensions\Microsoft\CMake"
$toolenv = & cmd.exe /d /c "call ""$vs\VC\Auxiliary\Build\vcvars64.bat"" >nul && set"
foreach ($line in $toolenv) {
    if ($line -match '^([^=]+)=(.*)$') { [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process') }
}
$env:CUDA_PATH = $cuda
$env:CUDACXX = "$cuda\bin\nvcc.exe"
$env:Path = "$cmakeDir\CMake\bin;$cmakeDir\Ninja;$cuda\bin;$env:Path"
$build = Join-Path $root 'runtime/omni-build'
cmake -S $src -B $build -G Ninja -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=120-real -DOMNIVOICE_SHARED=ON -DGGML_NATIVE=OFF "-DCUDAToolkit_ROOT=$cuda"
if ($LASTEXITCODE) { throw 'OmniVoice configure failed' }
cmake --build $build --target omnivoice --parallel 6
if ($LASTEXITCODE) { throw 'OmniVoice build failed' }
$cuda | Set-Content -Encoding UTF8 "$root/runtime/cuda-path.txt"

