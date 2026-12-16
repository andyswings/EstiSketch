$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $ScriptDir

Push-Location $ProjectRoot
try {
    $BuildRoot = Join-Path $env:TEMP "es-win-bld"
    $StageSrc = Join-Path $BuildRoot "src"
    # Keep conda-build output in a sibling path that does not share $StageSrc as a string prefix.
    $env:CONDA_BLD_PATH = Join-Path $BuildRoot "cb"
    $env:CONDA_REPORT_ERRORS = "false"
    $ConstructorDir = Join-Path $BuildRoot "ctor"
    $DistDir = Join-Path $ProjectRoot "dist"

    if (Test-Path $BuildRoot) {
        Remove-Item -Recurse -Force $BuildRoot
    }
    New-Item -ItemType Directory -Force -Path $StageSrc, $env:CONDA_BLD_PATH, $ConstructorDir, $DistDir | Out-Null

    Write-Host "Staging clean source tree into $StageSrc..."
    foreach ($File in @("pyproject.toml", "setup.py", "LICENSE.txt", "README.md", "RELEASE_NOTES.md")) {
        $SrcFile = Join-Path $ProjectRoot $File
        if (Test-Path $SrcFile) {
            Copy-Item -Path $SrcFile -Destination (Join-Path $StageSrc $File)
        }
    }
    foreach ($Dir in @("src", "menu", "packaging", "conda-recipe")) {
        $SrcDir = Join-Path $ProjectRoot $Dir
        if (Test-Path $SrcDir) {
            Copy-Item -Recurse -Path $SrcDir -Destination (Join-Path $StageSrc $Dir)
        }
    }
    $DemoHousesSrc = Join-Path (Join-Path $ProjectRoot "examples") "demo_houses"
    if (-not (Test-Path $DemoHousesSrc)) {
        throw "Missing demo_houses examples directory: $DemoHousesSrc"
    }
    $DemoHouseFiles = Get-ChildItem -Path $DemoHousesSrc -File | Where-Object { $_.Extension -in @(".esk", ".xml") }
    if (-not $DemoHouseFiles) {
        throw "No .esk or .xml example files found in $DemoHousesSrc"
    }
    $DemoHousesStage = Join-Path (Join-Path $StageSrc "examples") "demo_houses"
    New-Item -ItemType Directory -Force -Path $DemoHousesStage | Out-Null
    foreach ($DemoFile in $DemoHouseFiles) {
        Copy-Item -Path $DemoFile.FullName -Destination (Join-Path $DemoHousesStage $DemoFile.Name)
    }
    $RustStage = Join-Path $StageSrc "rust"
    New-Item -ItemType Directory -Force -Path $RustStage | Out-Null
    foreach ($RustFile in @("Cargo.toml", "Cargo.lock")) {
        $SrcRustFile = Join-Path (Join-Path $ProjectRoot "rust") $RustFile
        if (Test-Path $SrcRustFile) {
            Copy-Item -Path $SrcRustFile -Destination (Join-Path $RustStage $RustFile)
        }
    }
    $RustCratesSrc = Join-Path (Join-Path $ProjectRoot "rust") "crates"
    if (Test-Path $RustCratesSrc) {
        Copy-Item -Recurse -Path $RustCratesSrc -Destination (Join-Path $RustStage "crates")
    }
    Get-ChildItem -Path $StageSrc -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Get-ChildItem -Path $StageSrc -Recurse -File -Filter "*.py[cod]" | Remove-Item -Force -ErrorAction SilentlyContinue

    Write-Host "Building EstiSketch conda package into $env:CONDA_BLD_PATH..."
    conda build (Join-Path $StageSrc "conda-recipe") --python 3.12 --no-anaconda-upload --override-channels -c conda-forge
    if ($LASTEXITCODE -ne 0) {
        throw "conda build failed with exit code $LASTEXITCODE"
    }

    $ChannelUri = ([System.Uri]$env:CONDA_BLD_PATH).AbsoluteUri
    Write-Host "Staging Constructor config with local channel $ChannelUri..."
    Copy-Item (Join-Path $ProjectRoot "LICENSE.txt") (Join-Path $ConstructorDir "LICENSE.txt")
    $NsisTemplateName = "estisketch_nsis.tmpl"
    $NsisTemplatePath = Join-Path $ConstructorDir $NsisTemplateName
    python (Join-Path $ProjectRoot "packaging\patch_constructor_upgrade.py") --generate-nsis-template "$NsisTemplatePath"
    if ($LASTEXITCODE -ne 0) {
        throw "patch_constructor_upgrade.py failed with exit code $LASTEXITCODE"
    }
    $ConstructYaml = (Get-Content -Raw (Join-Path $ProjectRoot "construct.yaml")).Replace("../estisketch-conda-bld", $ChannelUri)
    $ConstructYaml = $ConstructYaml.TrimEnd() + "`nnsis_template: $NsisTemplateName`n"
    [System.IO.File]::WriteAllText((Join-Path $ConstructorDir "construct.yaml"), $ConstructYaml, (New-Object System.Text.UTF8Encoding($false)))

    Write-Host "Building Windows installer (.exe) into $DistDir..."
    constructor "$ConstructorDir" --output-dir "$DistDir"
    if ($LASTEXITCODE -ne 0) {
        throw "constructor failed with exit code $LASTEXITCODE"
    }

    Write-Host "Windows installer build complete:"
    Get-ChildItem -Path $DistDir -Filter "*.exe" | ForEach-Object {
        $SizeMb = [math]::Round($_.Length / 1MB, 2)
        Write-Host "  $($_.FullName) ($SizeMb MB)"
    }
}
finally {
    Pop-Location
}
