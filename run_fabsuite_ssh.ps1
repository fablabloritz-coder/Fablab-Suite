param(
    [string]$RepoOwner = "fablabloritz-coder",
    [string]$RepoName = "Fablab-Suite",
    [string]$Branch = "main",
    [switch]$Update,
    [switch]$RefreshOnly,
    [string]$RawBase = ""
)

$ErrorActionPreference = "Stop"
# La barre de progression de Invoke-WebRequest ralentit fortement le
# telechargement dans une vraie console Windows : on la masque.
$ProgressPreference = "SilentlyContinue"

function Show-ErreurLanceur {
    param([string]$Message)
    Write-Host "[ERREUR] $Message" -ForegroundColor Red
    # Dans la fenetre du raccourci Bureau, garder le message lisible : sans
    # pause, la fenetre se ferme des que le script s'arrete. Les tests et les
    # appels automatises (sortie redirigee) ne sont jamais bloques.
    if (-not [Console]::IsOutputRedirected) {
        try {
            Read-Host "Appuie sur Entree pour fermer" | Out-Null
        }
        catch {
        }
    }
}

function Write-Info {
    param([string]$Message)
    Write-Host "[INFO] $Message" -ForegroundColor Cyan
}

# Meme nom que le verrou cree par fabsuite_ssh_gui.py (GUI_INSTANCE_MUTEX_NAME).
$guiMutexName = "Local\FabLabSuiteGui"

function Test-GuiDejaOuvert {
    try {
        $mutex = $null
        if ([System.Threading.Mutex]::TryOpenExisting($guiMutexName, [ref]$mutex)) {
            if ($null -ne $mutex) { $mutex.Dispose() }
            return $true
        }
    }
    catch {
    }
    return $false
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

# Version de l'interface lue dans un `web/index.html` : "interface v2.50".
# Deux nombres separes, jamais une comparaison de texte : 2.100 > 2.99.
function Convert-InterfaceVersion {
    param([string]$Text)

    if ([string]::IsNullOrWhiteSpace($Text)) {
        return $null
    }
    $trouve = [regex]::Match($Text, 'interface\s+v(\d+)\.(\d+)')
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

function Get-InterfaceVersion {
    param([string]$Path)

    if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path -Path $Path -PathType Leaf)) {
        return $null
    }
    try {
        $texte = Get-Content -Raw -Path $Path
        return Convert-InterfaceVersion $texte
    }
    catch {
        return $null
    }
}

function Get-FileSha256 {
    param([string]$Path)

    if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path -Path $Path -PathType Leaf)) {
        return ""
    }
    try {
        return (Get-FileHash -Algorithm SHA256 -Path $Path).Hash.ToLowerInvariant()
    }
    catch {
        return ""
    }
}

# Empreinte du cache : noms et empreintes de chaque fichier attendu. Elle
# change des qu'un fichier du GUI change, meme sans changer de numero.
function Get-CacheFingerprint {
    param([string]$Root, [string[]]$Files)

    $lignes = @()
    foreach ($rel in $Files) {
        $chemin = Join-Path $Root $rel
        if (-not (Test-Path -Path $chemin -PathType Leaf)) {
            return ""
        }
        $lignes += ($rel + "=" + (Get-FileSha256 $chemin))
    }
    $texte = ($lignes -join "`n")
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        $octets = [System.Text.Encoding]::UTF8.GetBytes($texte)
        return ([System.BitConverter]::ToString($sha.ComputeHash($octets)) -replace "-", "").ToLowerInvariant()
    }
    finally {
        $sha.Dispose()
    }
}

# Canal d'un dossier de travail local : branche git lue dans `.git/HEAD`.
function Get-WorkspaceChannel {
    param([string]$Path)

    if ([string]::IsNullOrWhiteSpace($Path)) {
        return ""
    }
    $git = Join-Path $Path ".git"
    $head = ""
    try {
        if (Test-Path -Path $git -PathType Leaf) {
            $contenu = Get-Content -Raw -Path $git
            if ($contenu -match "gitdir:\s*(.+)") {
                $gitdir = $Matches[1].Trim()
                if (-not [System.IO.Path]::IsPathRooted($gitdir)) {
                    $gitdir = Join-Path $Path $gitdir
                }
                $fichierHead = Join-Path $gitdir "HEAD"
                if (Test-Path -Path $fichierHead -PathType Leaf) {
                    $head = Get-Content -Raw -Path $fichierHead
                }
            }
        }
        elseif (Test-Path -Path $git -PathType Container) {
            $fichierHead = Join-Path $git "HEAD"
            if (Test-Path -Path $fichierHead -PathType Leaf) {
                $head = Get-Content -Raw -Path $fichierHead
            }
        }
    }
    catch {
        return ""
    }
    if ($head -match "refs/heads/beta") { return "beta" }
    if ($head -match "refs/heads/main") { return "stable" }
    return ""
}

# Version et empreinte de l'interface sur le canal distant (lecture seule).
function Get-RemoteInterface {
    param([string]$Base)

    $tmp = [System.IO.Path]::GetTempFileName()
    try {
        $url = "$Base/web/index.html"
        Invoke-WebRequest -Uri $url -OutFile $tmp -UseBasicParsing -TimeoutSec 20
        $hash = Get-FileSha256 $tmp
        $version = $null
        try {
            $version = Convert-InterfaceVersion (Get-Content -Raw -Path $tmp)
        }
        catch {
            $version = $null
        }
        return @{
            Ok      = $true
            Version = if ($null -ne $version) { $version.Text } else { "" }
            Sha256  = $hash
            Error   = ""
        }
    }
    catch {
        return @{
            Ok      = $false
            Version = ""
            Sha256  = ""
            Error   = $_.Exception.Message
        }
    }
    finally {
        Remove-Item -Force -Path $tmp -ErrorAction SilentlyContinue
    }
}

# Lecture de l'etat du cache : manifeste, canal, version et empreinte.
function Get-CacheState {
    param([string]$Root, [string]$Manifest, [string[]]$Files)

    $etat = @{
        Manifest    = $null
        Schema      = 0
        RawBase     = ""
        Channel     = ""
        Version     = ""
        InterfaceSha = ""
        Fingerprint = ""
        FileCount   = -1
        HasStamp    = $false
        ActualFingerprint = ""
    }
    if (Test-Path -Path $Manifest -PathType Leaf) {
        try {
            $etat.Manifest = Get-Content -Raw -Path $Manifest | ConvertFrom-Json
        }
        catch {
            $etat.Manifest = $null
        }
    }
    $m = $etat.Manifest
    if ($null -ne $m) {
        $noms = $m.PSObject.Properties.Name
        if ($noms -contains "schema_version") { $etat.Schema = [int]$m.schema_version }
        if ($noms -contains "raw_base") { $etat.RawBase = [string]$m.raw_base }
        if ($noms -contains "file_count") { $etat.FileCount = [int]$m.file_count }
        if ($noms -contains "channel") { $etat.Channel = [string]$m.channel }
        if ($noms -contains "version") { $etat.Version = [string]$m.version }
        if ($noms -contains "interface_sha256") { $etat.InterfaceSha = [string]$m.interface_sha256 }
        if ($noms -contains "fingerprint") { $etat.Fingerprint = [string]$m.fingerprint }
    }
    if (-not $etat.Channel -and $etat.RawBase) {
        $base = $etat.RawBase.TrimEnd("/")
        if ($base -match "/beta$") { $etat.Channel = "beta" }
        elseif ($base -match "/main$") { $etat.Channel = "stable" }
    }
    $etat.HasStamp = [bool]$etat.Version -and [bool]$etat.InterfaceSha -and [bool]$etat.Fingerprint
    if (@(Get-MissingCacheFiles -Files $Files).Count -eq 0) {
        $etat.ActualFingerprint = Get-CacheFingerprint -Root $Root -Files $Files
    }
    return $etat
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

trap {
    Show-ErreurLanceur $_.Exception.Message
    exit 1
}

# Un deuxieme lancement ne doit ni ouvrir une autre fenetre ni laisser une
# console en trop : le GUI deja ouvert continue, cette console se ferme.
if (-not $RefreshOnly -and (Test-GuiDejaOuvert)) {
    Write-Info "Le centre de controle FabLab Suite est deja ouvert. Cette fenetre se ferme."
    exit 0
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
if ([string]::IsNullOrWhiteSpace($RawBase)) {
    $rawBase = "https://raw.githubusercontent.com/$RepoOwner/$RepoName/$Branch"
}
else {
    $rawBase = $RawBase.TrimEnd("/")
}
$launchChannel = if ($Branch -eq "beta") { "beta" } else { "stable" }
# Libelle "beta" accentue construit par code : le script reste ASCII pur,
# lisible par Windows PowerShell 5.1 sans BOM.
$channelLabel = if ($launchChannel -eq "beta") { "b" + [char]0xEA + "ta" } else { "stable" }
# Doit rester egal a fabsuite_modes.CACHE_SCHEMA_LANCEUR (teste).
$cacheSchemaVersion = 68

$requiredFiles = @(
    "fabsuite_ssh_gui.py",
    "fabsuite_health.py",
    "fabsuite_repairs.py",
    "fabsuite_adresses.py",
    "fabsuite_modes.py",
    "fabsuite_fiche.py",
    "fabsuite_outils.py",
    "fabsuite_offsite.py",
    "fabsuite_beta.py",
    "fabsuite_beta.sh",
    "fabsuite_bascule.py",
    "fabsuite-ubuntu.sh",
    "suite_backup.py",
    "suite_entretien.py",
    "fabsuite_demarrage.py",
    "suite_admin.py",
    "fabsuite_keycloak.py",
    "keycloak/docker-compose.keycloak.yml",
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

$expectedCount = $requiredFiles.Count + $optionalFiles.Count
$allFiles = $requiredFiles + $optionalFiles
$missingCache = @(Get-MissingCacheFiles -Files $allFiles)
$cacheState = Get-CacheState -Root $cacheRoot -Manifest $manifestPath -Files $allFiles
$manifest = $cacheState.Manifest

$needRefresh = $false
$refreshReason = ""
if (-not (Test-Path $guiPath)) {
    $needRefresh = $true
    $refreshReason = "GUI absent"
}
# Un fichier efface ou bloque par l'antivirus doit etre retente meme si
# le manifeste est a jour : le GUI importe ces modules au demarrage.
if ($missingCache.Count -gt 0) {
    $needRefresh = $true
    if (-not $refreshReason) { $refreshReason = "fichiers manquants" }
}
if (-not (Test-Path $manifestPath)) {
    $needRefresh = $true
    if (-not $refreshReason) { $refreshReason = "manifeste absent" }
}
elseif ($null -eq $manifest) {
    $needRefresh = $true
    if (-not $refreshReason) { $refreshReason = "manifeste illisible" }
}
else {
    if (($cacheState.RawBase -ne $rawBase) -or ($manifest.file_count -ne $expectedCount) -or ($cacheState.Schema -ne $cacheSchemaVersion)) {
        $needRefresh = $true
        if (-not $refreshReason) { $refreshReason = "canal, schema ou liste de fichiers differents" }
    }
    if ($cacheState.Channel -and ($cacheState.Channel -ne $launchChannel)) {
        $needRefresh = $true
        if (-not $refreshReason) { $refreshReason = "cache du canal $($cacheState.Channel) au lieu de $launchChannel" }
    }
    if ($cacheState.HasStamp -and $cacheState.ActualFingerprint -and ($cacheState.Fingerprint -ne $cacheState.ActualFingerprint)) {
        $needRefresh = $true
        if (-not $refreshReason) { $refreshReason = "empreinte du cache differente" }
    }
}

# A chaque lancement, on verifie une seule fois la version et l'empreinte de
# l'interface sur le bon canal. Aucun chemin ne demarre sans cette
# verification. Meme numero sur deux canaux : l'empreinte ou le canal
# different force le rafraichissement. Le raccourci Bureau garde -Update pour
# le workspace local, mais le cache ne se fie plus a -Update ni au manifeste.
$versionIndex = Get-InterfaceVersion (Join-Path $cacheRoot "web\index.html")
$versionCache = if ($null -ne $versionIndex) { $versionIndex.Text } else { $cacheState.Version }
$versionAffichee = if ($versionCache) { $versionCache } else { "inconnue" }

$remote = Get-RemoteInterface -Base $rawBase
if ($remote.Ok) {
    $versionDiff = [bool]$remote.Version -and ($remote.Version -ne $cacheState.Version)
    $shaDiff = [bool]$remote.Sha256 -and ($remote.Sha256 -ne $cacheState.InterfaceSha)
    if ($versionDiff -or $shaDiff) {
        $needRefresh = $true
        if (-not $refreshReason) { $refreshReason = "version ou empreinte distante differente" }
    }
}
else {
    # Repli honnete : GitHub injoignable, on demarre sur le cache local
    # seulement s'il est complet et du bon canal, et on dit clairement quelle
    # version est utilisee sans connaitre la derniere.
    $cacheLancable = ($missingCache.Count -eq 0) -and (Test-Path $guiPath) -and ($cacheState.Channel -eq $launchChannel)
    if ($cacheLancable) {
        $needRefresh = $false
        $refreshReason = ""
        Write-WarnMsg "Verification distante impossible ($($remote.Error)). Derniere version non reconnue : lancement sur le cache local (canal $channelLabel, interface v$versionAffichee)."
    }
    else {
        if ($cacheState.Channel -and ($cacheState.Channel -ne $launchChannel)) {
            $raisonCache = "cache du canal $($cacheState.Channel) au lieu de $launchChannel"
        }
        elseif ($missingCache.Count -gt 0) {
            $raisonCache = "fichiers manquants"
        }
        else {
            $raisonCache = "cache absent ou incomplet"
        }
        throw "Verification distante impossible ($($remote.Error)). Aucun cache local utilisable pour le canal $channelLabel ($raisonCache)."
    }
}

if ($needRefresh) {
    Write-Info "Mise a jour du cache GUI depuis GitHub ($rawBase)..."
    if ($refreshReason) {
        Write-Info "Raison: $refreshReason"
    }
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

    $indexPath = Join-Path $cacheRoot "web\index.html"
    $versionObj = Get-InterfaceVersion $indexPath
    $manifestObj = @{
        schema_version  = $cacheSchemaVersion
        raw_base        = $rawBase
        channel         = $launchChannel
        version         = if ($null -ne $versionObj) { $versionObj.Text } else { "" }
        interface_sha256 = Get-FileSha256 $indexPath
        fingerprint     = Get-CacheFingerprint -Root $cacheRoot -Files $allFiles
        file_count = ($requiredFiles.Count + $optionalFiles.Count)
        updated_at      = (Get-Date).ToString("o")
    }
    $manifestObj | ConvertTo-Json | Set-Content -Path $manifestPath -Encoding UTF8
    Write-Info "Cache pret: $cacheRoot"
}
else {
    if ($remote.Ok) {
        Write-Info "Cache deja pret: $cacheRoot (canal $channelLabel, interface v$versionAffichee, verifie sur GitHub)"
    }
    else {
        Write-Info "Cache local utilise: $cacheRoot (canal $channelLabel, interface v$versionAffichee)"
    }
}

if ($RefreshOnly) {
    $versionFinale = Get-InterfaceVersion (Join-Path $cacheRoot "web\index.html")
    $texteVersion = if ($null -ne $versionFinale) { $versionFinale.Text } else { "inconnue" }
    Write-Info "Cache du lanceur a jour (canal $channelLabel, interface v$texteVersion)."
    exit 0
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
    Show-ErreurLanceur $_.Exception.Message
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
# Le canal passe avant le numero : une version stable ne masque jamais une
# version beta, meme quand les deux portent le meme numero.
$cacheVersion = Get-InterfaceVersion $cacheWebPath
$localVersion = Get-InterfaceVersion $localWebPath
$localComplete = (Test-Path $localGuiPath -PathType Leaf) -and (Test-Path $localHelperPath -PathType Leaf) -and (Test-Path $localWebPath -PathType Leaf)
$cacheChannel = $cacheState.Channel
$localChannel = Get-WorkspaceChannel $scriptRoot
if (-not $localChannel) {
    $localChannel = $launchChannel
}

$guiToRun = $guiPath
$guiSource = "cache"
$guiVersion = if ($null -ne $cacheVersion) { $cacheVersion.Text } else { "" }
$localIgnored = ""

if ($localComplete) {
    $localAutreCanal = [bool]$localChannel -and ($localChannel -ne $launchChannel)
    $cacheAutreCanal = [bool]$cacheChannel -and ($cacheChannel -ne $launchChannel)
    if ($localAutreCanal -and -not $cacheAutreCanal) {
        $localIgnored = if ($null -ne $localVersion) { "$($localVersion.Text) ($localChannel)" } else { "sans version lisible ($localChannel)" }
        Write-WarnMsg "Copie locale du canal $localChannel ignoree pour le canal $launchChannel : cache utilise."
    }
    elseif ($cacheAutreCanal -and -not $localAutreCanal) {
        $guiToRun = $localGuiPath
        $guiSource = "local"
        $guiVersion = if ($null -ne $localVersion) { $localVersion.Text } else { "" }
        Write-Info "Cache du canal $cacheChannel ignore : copie locale du canal $launchChannel utilisee."
    }
    elseif ($null -eq $cacheVersion) {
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
            Write-Info "GUI locale detectee: $guiToRun (interface v$($localVersion.Text), plus recente que le cache v$($cacheVersion.Text), canal $channelLabel)"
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
        Write-Info "GUI en cache utilisee: $guiToRun (interface v$guiVersion, canal $channelLabel)"
    }
    else {
        Write-Info "GUI en cache utilisee: $guiToRun (version illisible)"
    }
}

# La fenetre affiche la source, la version et le canal reels, meme sans
# connexion : le numero seul ne distingue pas stable et beta.
$env:FABSUITE_LAUNCH_CHANNEL = $launchChannel
$env:FABSUITE_LAUNCH_CHANNEL_LABEL = $channelLabel
$env:FABSUITE_LAUNCH_SOURCE = $guiSource
$env:FABSUITE_LAUNCH_VERSION = $guiVersion
$env:FABSUITE_LAUNCH_LOCAL_IGNORED = $localIgnored

Write-Info "Lancement de fabsuite_ssh_gui.py"
$pythonArgs = @()
if ($pythonCmd -eq "py") {
    $pythonArgs = @("-3")
}
& $pythonCmd @pythonArgs $guiToRun

# Fermeture automatique du terminal quand le GUI se ferme, plante ou est tue.
# Aucune pause ici : la console ne doit jamais rester ouverte apres le GUI.
$guiCode = $LASTEXITCODE
if ($guiCode -ne 0) {
    Write-Host "[ERREUR] Le GUI s'est arrete avec le code $guiCode. Lis le message ci-dessus puis relance le raccourci." -ForegroundColor Red
}
exit $guiCode
