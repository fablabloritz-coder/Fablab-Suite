param(
    [string]$RepoOwner = "fablabloritz-coder",
    [string]$RepoName = "Fablab-Suite",
    [string]$Branch = "main",
    [switch]$Update
)

$ErrorActionPreference = "Stop"

function Write-Info {
    param([string]$Message)
    Write-Host "[INFO] $Message" -ForegroundColor Cyan
}

function Write-WarnMsg {
    param([string]$Message)
    Write-Host "[WARN] $Message" -ForegroundColor Yellow
}

function Invoke-Download {
    param(
        [Parameter(Mandatory = $true)][string]$Url,
        [Parameter(Mandatory = $true)][string]$OutFile
    )

    $dir = Split-Path -Parent $OutFile
    if (-not (Test-Path $dir)) {
        New-Item -ItemType Directory -Force -Path $dir | Out-Null
    }

    $invokeParams = @{
        Uri     = $Url
        OutFile = $OutFile
    }

    if ($PSVersionTable.PSVersion.Major -lt 6) {
        $invokeParams["UseBasicParsing"] = $true
    }

    Invoke-WebRequest @invokeParams
}

function Get-MissingCacheFiles {
    param([string[]]$Files)

    # Verite du disque : un telechargement en echec peut laisser la copie
    # precedente en place, et un fichier peut avoir ete supprime ou bloque.
    $missing = @()
    foreach ($rel in $Files) {
        if (-not (Test-Path -Path (Join-Path $cacheRoot $rel) -PathType Leaf)) {
            $missing += $rel
        }
    }
    return $missing
}

function Resolve-PythonCommand {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        return "py"
    }
    if (Get-Command python -ErrorAction SilentlyContinue) {
        return "python"
    }
    throw "Python introuvable. Installe Python 3 puis relance."
}

# Version de l'interface lue dans un `web/index.html` : « interface v2.50 ».
# Deux nombres separes, jamais une comparaison de texte : 2.100 > 2.99.
function Get-InterfaceVersion {
    param([string]$Path)

    if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path -Path $Path -PathType Leaf)) {
        return $null
    }
    try {
        $texte = Get-Content -Raw -Path $Path
        $trouve = [regex]::Match($texte, 'interface\s+v(\d+)\.(\d+)')
        if (-not $trouve.Success) {
            return $null
        }
        $majeur = [int]$trouve.Groups[1].Value
        $mineur = [int]$trouve.Groups[2].Value
        return [pscustomobject]@{
            Major = $majeur
            Minor = $mineur
            Text  = "${majeur}.${mineur}"
        }
    }
    catch {
        return $null
    }
}

function Compare-InterfaceVersion {
    param($Left, $Right)

    if ($null -eq $Left) { return -1 }
    if ($null -eq $Right) { return 1 }
    if ($Left.Major -ne $Right.Major) {
        if ($Left.Major -gt $Right.Major) { return 1 }
        return -1
    }
    if ($Left.Minor -ne $Right.Minor) {
        if ($Left.Minor -gt $Right.Minor) { return 1 }
        return -1
    }
    return 0
}

function Test-FabSuiteWorkspace {
    param([string]$Path)

    if ([string]::IsNullOrWhiteSpace($Path)) {
        return $false
    }

    if (-not (Test-Path -Path $Path -PathType Container)) {
        return $false
    }

    if (-not (Test-Path -Path (Join-Path $Path "docker-compose.yml") -PathType Leaf)) {
        return $false
    }

    foreach ($d in @("FabHome", "Fabtrack", "PretGo", "FabBoard", "FabInventory")) {
        if (-not (Test-Path -Path (Join-Path $Path $d) -PathType Container)) {
            return $false
        }
    }

    return $true
}

function Ensure-LocalWorkspace {
    param(
        [Parameter(Mandatory = $true)][string]$AppRoot,
        [Parameter(Mandatory = $true)][string]$RepoOwner,
        [Parameter(Mandatory = $true)][string]$RepoName,
        [Parameter(Mandatory = $true)][string]$Branch,
        [Parameter(Mandatory = $false)][bool]$ForceRefresh = $false
    )

    $cwdPath = (Get-Location).Path
    if (Test-FabSuiteWorkspace -Path $cwdPath) {
        Write-Info "Workspace local detecte depuis le dossier courant: $cwdPath"
        return $cwdPath
    }

    $workspaceRoot = Join-Path $AppRoot "workspace"
    $hasGit = $null -ne (Get-Command git -ErrorAction SilentlyContinue)

    if (Test-FabSuiteWorkspace -Path $workspaceRoot) {
        if ($ForceRefresh -and $hasGit -and (Test-Path -Path (Join-Path $workspaceRoot ".git") -PathType Container)) {
            Write-Info "Mise a jour du workspace local: $workspaceRoot"
            & git -C $workspaceRoot fetch origin $Branch --quiet *> $null
            if ($LASTEXITCODE -eq 0) {
                & git -C $workspaceRoot reset --hard --quiet ("origin/" + $Branch) *> $null
            }
            if ($LASTEXITCODE -ne 0) {
                Write-WarnMsg "Impossible de mettre a jour le workspace local (git). Utilisation de la version existante."
            }
        }
        return $workspaceRoot
    }

    if (-not $hasGit) {
        Write-WarnMsg "Git introuvable: mode local indisponible sans workspace monorepo preexistant."
        return ""
    }

    $repoUrl = "https://github.com/$RepoOwner/$RepoName.git"
    Write-Info "Initialisation du workspace local pour le mode local: $workspaceRoot"

    if (Test-Path -Path $workspaceRoot -PathType Container) {
        $children = @(Get-ChildItem -Force -Path $workspaceRoot -ErrorAction SilentlyContinue)
        if ($children.Count -gt 0) {
            Write-WarnMsg "Workspace local existant non reconnu: $workspaceRoot"
            Write-WarnMsg "Conserve ce dossier et configure FABSUITE_LOCAL_WORKSPACE manuellement si besoin."
            return ""
        }
        Remove-Item -Force -Path $workspaceRoot
    }

    $workspaceParent = Split-Path -Parent $workspaceRoot
    if (-not (Test-Path $workspaceParent)) {
        New-Item -ItemType Directory -Force -Path $workspaceParent | Out-Null
    }

    & git clone --branch $Branch --quiet $repoUrl $workspaceRoot *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-WarnMsg "Clone du workspace local echoue. Le mode local sera indisponible."
        return ""
    }

    if (Test-FabSuiteWorkspace -Path $workspaceRoot) {
        return $workspaceRoot
    }

    Write-WarnMsg "Workspace clone mais structure locale non valide pour docker compose racine."
    return ""
}

# Compat TLS pour certains environnements Windows PowerShell 5.1.
try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
} catch {
}

$cacheRoot = Join-Path $env:LOCALAPPDATA "FabSuite\ssh-gui"
$appRoot = Join-Path $env:LOCALAPPDATA "FabSuite"
$manifestPath = Join-Path $cacheRoot "cache-manifest.json"
$guiPath = Join-Path $cacheRoot "fabsuite_ssh_gui.py"
$rawBase = "https://raw.githubusercontent.com/$RepoOwner/$RepoName/$Branch"
$cacheSchemaVersion = 60

$requiredFiles = @(
    "fabsuite_ssh_gui.py",
    "fabsuite_health.py",
    "fabsuite_repairs.py",
    "fabsuite_adresses.py",
    "fabsuite_offsite.py",
    "fabsuite_beta.py",
    "fabsuite_beta.sh",
    "fabsuite-ubuntu.sh",
    "suite_backup.py",
    "suite_entretien.py",
    "suite_admin.py",
    "fabsuite_keycloak.py",
    "fabsuite_tls.py",
    "suite_cleanup.py",
    "fabsuite-ubuntu.env.example",
    "INSTALL_UBUNTU.md",
    "web/index.html",
    "web/css/app.css",
    "web/js/app.js",
    "web/vendor/bootstrap.min.css",
    "web/vendor/bootstrap.bundle.min.js"
)

$optionalFiles = @(
    "deploy_core/__init__.py",
    "deploy_core/models.py",
    "deploy_core/service.py",
    "deploy_core/workflows.py",
    "deploy_core/adapters/__init__.py",
    "deploy_core/adapters/base.py",
    "deploy_core/adapters/local.py",
    "deploy_core/adapters/ssh.py"
)

if (-not (Test-Path $cacheRoot)) {
    New-Item -ItemType Directory -Force -Path $cacheRoot | Out-Null
}

$needRefresh = $false
if ($Update) {
    $needRefresh = $true
}

if (-not (Test-Path $guiPath)) {
    $needRefresh = $true
}

if (-not $needRefresh -and (Test-Path $manifestPath)) {
    try {
        $manifest = Get-Content -Raw -Path $manifestPath | ConvertFrom-Json
        $expectedCount = $requiredFiles.Count + $optionalFiles.Count
        $manifestSchema = 0
        if ($manifest.PSObject.Properties.Name -contains "schema_version") {
            $manifestSchema = [int]$manifest.schema_version
        }
        # Un fichier efface ou bloque par l'antivirus doit etre retente meme si
        # le manifeste est a jour : le GUI importe ces modules au demarrage.
        if (@(Get-MissingCacheFiles -Files ($requiredFiles + $optionalFiles)).Count -gt 0) {
            $needRefresh = $true
        }
        if (($manifest.raw_base -ne $rawBase) -or ($manifest.file_count -ne $expectedCount) -or ($manifestSchema -ne $cacheSchemaVersion)) {
            $needRefresh = $true
        }
    }
    catch {
        $needRefresh = $true
    }
}

if (-not (Test-Path $manifestPath)) {
    $needRefresh = $true
}

if ($needRefresh) {
    Write-Info "Mise a jour du cache GUI depuis GitHub ($rawBase)..."
    foreach ($rel in $requiredFiles) {
        $url = "$rawBase/$rel"
        $out = Join-Path $cacheRoot $rel
        Write-Info "Telechargement: $rel"
        try {
            Invoke-Download -Url $url -OutFile $out
        }
        catch {
            throw "Le GUI necessite $rel, absent du cache : telechargement impossible depuis $url. Verifie la connexion puis relance ce script."
        }
    }

    foreach ($rel in $optionalFiles) {
        $url = "$rawBase/$rel"
        $out = Join-Path $cacheRoot $rel
        try {
            Write-Info "Telechargement: $rel"
            Invoke-Download -Url $url -OutFile $out
        }
        catch {
            Write-WarnMsg "Fichier optionnel indisponible: $rel"
        }
    }

    $manifestObj = @{
        schema_version = $cacheSchemaVersion
        raw_base   = $rawBase
        file_count = ($requiredFiles.Count + $optionalFiles.Count)
        updated_at = (Get-Date).ToString("o")
    }
    $manifestObj | ConvertTo-Json | Set-Content -Path $manifestPath -Encoding UTF8
    Write-Info "Cache pret: $cacheRoot"
}
else {
    Write-Info "Cache deja pret: $cacheRoot"
    Write-WarnMsg "Ajoute -Update pour forcer la recuperation de la derniere version."
}

# Garde-fou : le GUI importe des modules racine du depot (deploy_core,
# fabsuite_health). S'il en manque un dans le cache, Python s'arrete sur un
# `ModuleNotFoundError` avant d'ouvrir la fenetre. On verifie donc, a chaque
# lancement, que les fichiers listes ci-dessus sont bien la, avec un message
# actionnable. `tests/test_launcher_cache_modules.py` verifie qu'aucun import
# racine du GUI n'est oublie dans `$requiredFiles` / `$optionalFiles`.
$guiText = ""
try {
    $guiText = Get-Content -Raw -Path $guiPath
}
catch {
    $guiText = ""
}

$guiNeedsCore = $guiText -match '(?m)^(from|import)\s+deploy_core'
$guardedFiles = $requiredFiles
if ($guiNeedsCore) {
    $guardedFiles += $optionalFiles
}
$missingFiles = @(Get-MissingCacheFiles -Files $guardedFiles)

if ($missingFiles.Count -gt 0) {
    throw "Le GUI necessite $($missingFiles -join ', '), absent(s) du cache ($cacheRoot). Verifie la connexion puis relance ce script avec -Update."
}

$localWorkspace = Ensure-LocalWorkspace -AppRoot $appRoot -RepoOwner $RepoOwner -RepoName $RepoName -Branch $Branch -ForceRefresh:$Update.IsPresent
if (-not [string]::IsNullOrWhiteSpace($localWorkspace)) {
    $env:FABSUITE_LOCAL_WORKSPACE = $localWorkspace
    Write-Info "FABSUITE_LOCAL_WORKSPACE=$localWorkspace"
}
else {
    Write-WarnMsg "Aucun workspace local valide detecte. Le mode local GUI restera indisponible."
}

try {
    $pythonCmd = Resolve-PythonCommand
}
catch {
    Write-Host "[ERREUR] $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}

$scriptRoot = $null
if ($MyInvocation -and $MyInvocation.MyCommand -and $MyInvocation.MyCommand.Path) {
    $scriptRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
}
elseif (-not [string]::IsNullOrWhiteSpace($PSScriptRoot)) {
    $scriptRoot = $PSScriptRoot
}
elseif (-not [string]::IsNullOrWhiteSpace($localWorkspace)) {
    $scriptRoot = $localWorkspace
}
else {
    $scriptRoot = $cacheRoot
}

$localGuiPath = Join-Path $scriptRoot "fabsuite_ssh_gui.py"
$localHelperPath = Join-Path $scriptRoot "fabsuite-ubuntu.sh"
$localWebPath = Join-Path $scriptRoot "web\index.html"
$cacheWebPath = Join-Path $cacheRoot "web\index.html"

# Une copie locale plus ancienne que le cache ne doit jamais gagner : elle
# afficherait une ancienne interface et ferait croire que rien n'est arrive.
$cacheVersion = Get-InterfaceVersion $cacheWebPath
$localVersion = Get-InterfaceVersion $localWebPath
$localComplete = (Test-Path $localGuiPath -PathType Leaf) -and (Test-Path $localHelperPath -PathType Leaf) -and (Test-Path $localWebPath -PathType Leaf)

$guiToRun = $guiPath
$guiSource = "cache"
$guiVersion = if ($null -ne $cacheVersion) { $cacheVersion.Text } else { "" }
$localIgnored = ""

if ($localComplete) {
    if ($null -eq $cacheVersion) {
        # Le cache vient d'etre telecharge : il reste la reference. On nomme
        # quand meme la copie locale ecartee, pour que le journal soit clair.
        if ($null -ne $localVersion) {
            $localIgnored = $localVersion.Text
            Write-WarnMsg "Version du cache illisible : copie locale en $($localVersion.Text) ignoree, interface du cache utilisee."
        }
        else {
            Write-WarnMsg "Versions illisibles (cache et copie locale) : interface du cache utilisee."
        }
    }
    elseif ($null -eq $localVersion) {
        $localIgnored = "sans version lisible"
        Write-WarnMsg "Copie locale sans version lisible ignoree, interface $($cacheVersion.Text) du cache utilisee."
    }
    else {
        $comparaison = Compare-InterfaceVersion $localVersion $cacheVersion
        if ($comparaison -gt 0) {
            $guiToRun = $localGuiPath
            $guiSource = "local"
            $guiVersion = $localVersion.Text
            Write-Info "GUI locale detectee: $guiToRun (interface v$($localVersion.Text), plus recente que le cache v$($cacheVersion.Text))"
        }
        elseif ($comparaison -lt 0) {
            $localIgnored = $localVersion.Text
            Write-WarnMsg "Copie locale en $($localVersion.Text) ignoree, interface $($cacheVersion.Text) du cache utilisee."
        }
        else {
            Write-Info "Copie locale en $($localVersion.Text) identique au cache : cache utilise."
        }
    }
}

if ($guiSource -eq "cache") {
    if ($guiVersion) {
        Write-Info "GUI en cache utilisee: $guiToRun (interface v$guiVersion)"
    }
    else {
        Write-Info "GUI en cache utilisee: $guiToRun (version illisible)"
    }
}

# La fenetre affiche la source et la version reelles, meme sans connexion.
if ($Branch -eq "beta") {
    $env:FABSUITE_LAUNCH_CHANNEL = "beta"
}
else {
    $env:FABSUITE_LAUNCH_CHANNEL = "stable"
}
$env:FABSUITE_LAUNCH_SOURCE = $guiSource
$env:FABSUITE_LAUNCH_VERSION = $guiVersion
$env:FABSUITE_LAUNCH_LOCAL_IGNORED = $localIgnored

Write-Info "Lancement de fabsuite_ssh_gui.py"
$pythonArgs = @()
if ($pythonCmd -eq "py") {
    $pythonArgs = @("-3")
}
& $pythonCmd @pythonArgs $guiToRun

# Fermeture automatique du terminal quand le GUI se ferme
exit $LASTEXITCODE
