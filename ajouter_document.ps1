# =====================================================================
# Ajouter, mettre à jour ou retirer un document du corpus du RAG (TP7)
#
# À lancer depuis la racine du dépôt, par exemple sentiment-app
#
# Exemples :
#   Ajouter un document, puis tester une question dessus :
#     .\ajouter_document.ps1 -Fichier "C:\chemin\TP5_enonce.md" -Question "Que faut-il rendre au TP5 ?"
#   Mettre à jour un document déjà présent (l'index est reconstruit entièrement) :
#     .\ajouter_document.ps1 -Fichier "C:\chemin\TP5_enonce.md" -Remplacer
#   Retirer un document (l'index est reconstruit entièrement) :
#     .\ajouter_document.ps1 -Retirer "TP5_enonce.md"
#   Ajouter -Versionner à l'une de ces commandes pour faire le commit Git à la fin.
#
# Première utilisation d'un script téléchargé : Unblock-File .\ajouter_document.ps1
# =====================================================================

param(
    [string]$Fichier,       # document à ajouter ou à mettre à jour (.md)
    [string]$Retirer,       # nom du document à retirer de data\corpus
    [string]$Question,      # question de test sur le document (facultatif)
    [switch]$Remplacer,     # le document existe déjà : le remplacer et reconstruire l'index
    [switch]$Versionner     # git add et git commit du corpus à la fin
)

function Titre([string]$Texte) {
    Write-Host ""
    Write-Host "=== $Texte ===" -ForegroundColor Cyan
}
function Alerte([string]$Texte) { Write-Host "ATTENTION : $Texte" -ForegroundColor Yellow }
function Erreur([string]$Texte) { Write-Host "ERREUR : $Texte" -ForegroundColor Red }
function Attendre([string]$Texte) { Read-Host $Texte | Out-Null }
function Utilisation {
    Write-Host "Utilisation :"
    Write-Host "  .\ajouter_document.ps1 -Fichier C:\chemin\TP5_enonce.md [-Question ""..."" ] [-Versionner]"
    Write-Host "  .\ajouter_document.ps1 -Fichier C:\chemin\TP5_enonce.md -Remplacer [-Versionner]"
    Write-Host "  .\ajouter_document.ps1 -Retirer TP5_enonce.md [-Versionner]"
}

# ---------------------------------------------------------------------
# 0. Contrôles de départ
# ---------------------------------------------------------------------
$racine = (Get-Location).Path
$corpus = Join-Path $racine (Join-Path 'data' 'corpus')

if (-not (Test-Path (Join-Path $racine (Join-Path 'rag' 'ingest.py'))) -or -not (Test-Path $corpus)) {
    Erreur "lancer ce script depuis la racine du dépôt sentiment-app (dossiers rag et data\corpus introuvables)."
    exit 1
}
if (-not $Fichier -and -not $Retirer) { Utilisation; exit 1 }
if ($Fichier -and $Retirer) { Erreur "choisir -Fichier ou -Retirer, pas les deux."; exit 1 }

if (-not $env:VIRTUAL_ENV) {
    $activation = Join-Path $racine (Join-Path '.venv' (Join-Path 'Scripts' 'Activate.ps1'))
    if (Test-Path $activation) {
        . $activation
        Write-Host "Environnement virtuel activé."
    } else {
        Erreur "environnement virtuel introuvable : activez .venv avant de lancer ce script."
        exit 1
    }
}

# ---------------------------------------------------------------------
# 1 et 2. Ajouter ou mettre à jour un document, puis réindexer
# ---------------------------------------------------------------------
if ($Fichier) {
    Titre "1. Vérifier le document"
    if (-not (Test-Path $Fichier)) { Erreur "fichier introuvable : $Fichier"; exit 1 }
    $source = (Resolve-Path $Fichier).Path
    $nom = Split-Path $source -Leaf

    if ([IO.Path]::GetExtension($nom).ToLower() -ne '.md') {
        Erreur "le corpus n'accepte que des fichiers Markdown (.md). Convertissez d'abord le document."
        exit 1
    }

    $texte = [IO.File]::ReadAllText($source, [Text.Encoding]::UTF8)
    $titres = ([regex]::Matches($texte, '(?m)^#{1,3} ')).Count
    if ($titres -eq 0) {
        Alerte "aucun titre (#, ##, ###) : le document sera découpé sans sections, les citations seront moins précises."
    } else {
        Write-Host "titres trouvés : $titres"
    }
    if ($nom -notmatch 'TP\d+') {
        Alerte "pas de numéro de TP dans le nom : la métadonnée tp vaudra AUTRE, et le filtre par TP ne le trouvera pas."
    }
    if ($texte.Contains('<!--')) {
        Alerte "le document contient des commentaires HTML. Ils seront retirés à l'ingestion ; vérifiez qu'ils ne cachent pas d'instructions (injection, T8)."
    }
    if ($texte.Contains([string][char]0xFFFD)) {
        Alerte "caractères illisibles : le fichier n'est peut-être pas enregistré en UTF-8."
    }

    $destination = Join-Path $corpus $nom
    if ((Test-Path $destination) -and -not $Remplacer) {
        Erreur "$nom existe déjà dans data\corpus. Relancez avec -Remplacer pour le mettre à jour."
        exit 1
    }

    Titre "2. Copier dans data\corpus et réindexer"
    Copy-Item $source $destination -Force
    Write-Host "copié : $destination"
    if ($Remplacer) {
        Write-Host "Mise à jour : l'index est reconstruit entièrement (--vider)."
        python -m rag.ingest --vider
    } else {
        python -m rag.ingest
    }
}

# ---------------------------------------------------------------------
# 1 et 2 (variante). Retirer un document, puis reconstruire l'index
# ---------------------------------------------------------------------
if ($Retirer) {
    Titre "1. Retirer le document"
    $nom = Split-Path $Retirer -Leaf
    $cible = Join-Path $corpus $nom
    if (-not (Test-Path $cible)) {
        Erreur "introuvable dans data\corpus : $nom. Documents présents :"
        Get-ChildItem $corpus | ForEach-Object { Write-Host "  $($_.Name)" }
        exit 1
    }
    Remove-Item $cible
    Write-Host "retiré : $cible"

    Titre "2. Reconstruire l'index (--vider)"
    python -m rag.ingest --vider
}

# ---------------------------------------------------------------------
# 3. Redémarrer l'API, qui ne lit l'index qu'au démarrage
# ---------------------------------------------------------------------
Titre "3. Redémarrer l'API"
Write-Host "Dans le terminal de l'API : Ctrl+C, puis  uvicorn api.main:app --port 8000"
Attendre "Quand 'Application startup complete' s'affiche dans ce terminal, appuyez sur Entrée ici"

$outils = Join-Path $racine 'outils_tp7.ps1'
if (Test-Path $outils) {
    . $outils
    Get-RagStats
} else {
    Alerte "outils_tp7.ps1 introuvable : Get-RagStats et Ask-Rag ne seront pas utilisés."
}

# ---------------------------------------------------------------------
# 4. Tester une question sur le document (si -Question est donnée)
# ---------------------------------------------------------------------
if ($Question) {
    Titre "4. Tester la question"
    python (Join-Path $racine (Join-Path 'scripts' 't5_recherche.py')) $Question
    if (Get-Command Ask-Rag -ErrorAction SilentlyContinue) { Ask-Rag $Question }
}

# ---------------------------------------------------------------------
# 5. Revérifier le seuil : RAG_SEUIL doit rester sous score_top_min_in
# ---------------------------------------------------------------------
Titre "5. Revérifier le seuil"
$inv = [Globalization.CultureInfo]::InvariantCulture
$sortie = python -m rag.eval --recherche 2>$null
$sortie | Select-String '^(rappel@k|score_top_min_in|score_top_max_out)' | ForEach-Object { Write-Host $_.Line }

$fichierEnv = Join-Path $racine '.env'
$m = $sortie | Select-String 'score_top_min_in\s+([\d.]+)' | Select-Object -First 1
$s = Select-String -Path $fichierEnv -Pattern '^RAG_SEUIL=([\d.]+)' | Select-Object -First 1
$seuilModifie = $false

if ($m -and $s) {
    $minIn = [double]::Parse($m.Matches[0].Groups[1].Value, $inv)
    $seuil = [double]::Parse($s.Matches[0].Groups[1].Value, $inv)
    if ($seuil -lt $minIn) {
        Write-Host "RAG_SEUIL ($($seuil.ToString('0.00', $inv))) est sous score_top_min_in ($($minIn.ToString('0.00', $inv))) : aucune vraie question n'est refusée. Rien à changer." -ForegroundColor Green
    } else {
        $nouveau = [math]::Round($minIn - 0.02, 2)
        $texteNouveau = $nouveau.ToString('0.00', $inv)
        Alerte "RAG_SEUIL ($($seuil.ToString('0.00', $inv))) n'est pas sous score_top_min_in ($($minIn.ToString('0.00', $inv))) : de vraies questions seraient refusées sans appel au modèle."
        $reponse = Read-Host "Passer RAG_SEUIL à $texteNouveau dans .env ? (o/n)"
        if ($reponse -eq 'o') {
            $contenu = [IO.File]::ReadAllText($fichierEnv)
            $contenu = [regex]::Replace($contenu, '(?m)^RAG_SEUIL=[^\r\n]*', "RAG_SEUIL=$texteNouveau")
            [IO.File]::WriteAllText($fichierEnv, $contenu, [Text.UTF8Encoding]::new($false))
            Write-Host "RAG_SEUIL=$texteNouveau écrit dans .env." -ForegroundColor Green
            $seuilModifie = $true
        }
    }
} else {
    Alerte "impossible de lire score_top_min_in ou RAG_SEUIL : comparez-les à la main."
}

# ---------------------------------------------------------------------
# 6. Versionner le corpus (si -Versionner)
# ---------------------------------------------------------------------
if ($Versionner) {
    Titre "6. Versionner"
    if ($Fichier) {
        git add (Join-Path $corpus $nom)
        git commit -m "Corpus : ajout ou mise a jour de $nom"
    } else {
        git add -A (Join-Path 'data' 'corpus')
        git commit -m "Corpus : retrait de $nom"
    }
    Write-Host "Pensez à git push. L'index (data\chroma) et .env ne se versionnent pas."
}

Titre "Terminé"
if ($seuilModifie) {
    Alerte "le seuil a changé : redémarrez encore l'API (Ctrl+C, puis uvicorn api.main:app --port 8000)."
}
if ($Retirer) {
    Write-Host "Le document est retiré du corpus et l'index est reconstruit."
} else {
    Write-Host "Le document est dans le corpus et l'index est à jour."
}
