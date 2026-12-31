# nemotron-mcp

![Claude envoie une tâche à nemotron-mcp, qui envoie les fichiers à Nemotron 3.5 Super VL et ne renvoie qu'une réponse courte](docs/assets/banner.fr.svg)

[![CI](https://github.com/mriviere-company/nemotron-mcp/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/mriviere-company/nemotron-mcp/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/mriviere-company/nemotron-mcp)](https://github.com/mriviere-company/nemotron-mcp/releases/latest)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776ab)](pyproject.toml)
[![MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![M8ven Score](https://m8ven.ai/badge/mcp/mriviere-company-nemotron-mcp-mh66qe?v=df08782bce04c59527140a3a8fe04b53)](https://m8ven.ai/mcp/mriviere-company-nemotron-mcp-mh66qe?s=readme)
[![Nemotron MCP (unofficial) MCP server](https://mcprush.com/badge/nemotron-mcp-unofficial/score.svg)](https://mcprush.com/to/nemotron-mcp-unofficial?ref=badge)

[Démarrage rapide](#démarrage-rapide) · [Claude Desktop](#claude-desktop-sans-terminal) · [L'outil](#loutil) · [Sécurité](#sécurité) · [Confidentialité et conditions](#confidentialité-et-conditions) · [Configuration](#configuration) · [English](README.md)

Un serveur [MCP](https://modelcontextprotocol.io) qui permet à Claude Code de confier les grosses lectures et les éditions répétitives à un autre modèle, pour qu'elles restent hors du contexte de Claude. Par défaut, il utilise **Nemotron 3.5 Super VL** de NVIDIA (120 milliards de paramètres, dont 12 milliards actifs, contexte d'un million de tokens) via l'API de NVIDIA. Toute API compatible OpenAI fonctionne aussi.

Claude relit tout son contexte à chaque requête. Un dossier de 100 000 tokens que Claude lit une fois continue de coûter à chaque tour suivant. Avec ce serveur, Claude pose une question sur le dossier. Le serveur lit les fichiers sur votre machine, les envoie à l'autre modèle, et ne renvoie à Claude que la réponse. Pour le code, le serveur écrit le résultat sur le disque lui-même, et Claude reçoit un accusé d'une ligne.

> **Tout ce que vous déléguez est envoyé au fournisseur du modèle.** Avec l'API par défaut, c'est l'API d'essai de NVIDIA : ses conditions la limitent aux tests, hors production, et permettent à NVIDIA d'utiliser ce que vous envoyez pour améliorer ses modèles. Ne déléguez pas de code que vous ne pouvez pas partager avec NVIDIA. Pour du travail confidentiel, utilisez une API payante ou votre propre déploiement. Détails dans [Confidentialité et conditions](#confidentialité-et-conditions).

## Ce que cela a donné à son auteur

Un utilisateur, une semaine (du 11 au 17 déc. 2026), 78 appels :

| | |
|---|---|
| Tokens gardés hors du contexte de Claude | 3,2 millions, net des consignes écrites par Claude et des réponses lues, les appels échoués n'économisant rien (estimés à ≈ 4 caractères par token) |
| Une lecture typique | 128 000 tokens lus par Nemotron, environ 2 000 retournés à Claude |
| Contexte moyen par requête Claude | 223 k → 160 k tokens (−28 %) |
| Temps par appel | 38 s médiane, 151 s au 90e centile |
| Appels échoués ou refusés | 6 sur 78 |

C'est trop court pour en tirer des conclusions. L'auteur a aussi fait deux fois plus de requêtes cette semaine, donc le −28 % est une corrélation, pas une preuve. Et ce n'est pas rapide : déléguez les grosses lectures, pas les questions rapides.

## Démarrage rapide

**Dans Claude Code, le plugin est le plus simple.** Avec [uv](https://docs.astral.sh/uv/) et Python 3.11+ installés, tapez :

```
/plugin install nemotron-mcp --marketplace mriviere-company/nemotron-mcp
```

Claude Code demande votre clé NVIDIA ([build.nvidia.com](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b) : connectez-vous, « Get API Key ») et la garde dans son coffre d'identifiants. Lisez d'abord [Confidentialité et conditions](#confidentialité-et-conditions). Essayez ensuite : *« Utilise Nemotron pour résumer le dossier src en dix lignes. »* Détails dans [plugin/README.md](plugin/README.md) (en anglais).

**Dans Claude Desktop,** installez [l'extension](#claude-desktop-sans-terminal). N'installez pas à la fois le plugin et l'outil en ligne de commande : Claude verrait deux fois le même outil.

### Outil en ligne de commande

Il ajoute les statistiques d'usage, tous les réglages et le hook de lecture facultatif.


Il vous faut Python 3.10+ et [uv](https://docs.astral.sh/uv/). Node.js est optionnel : il sert à vérifier la syntaxe JS/TS après les écritures.

1. **Installez.**
   ```sh
   uv tool install git+https://github.com/mriviere-company/nemotron-mcp
   ```
2. **Ajoutez votre clé.** Lisez [Confidentialité et conditions](#confidentialité-et-conditions) d'abord, puis lancez :
   ```sh
   nemotron-mcp setup
   ```
   La commande affiche la page NVIDIA où créer une clé ([build.nvidia.com](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b) : connectez-vous, « Get API Key »), demande la clé sans l'afficher, la vérifie par une requête d'un token et l'enregistre dans `~/.config/nemotron-mcp/env`, lisible par vous seul. Elle propose ensuite d'enregistrer le serveur dans Claude Code (`claude mcp add --scope user nemotron -- nemotron-mcp`). `nemotron-mcp check` affiche les réglages à tout moment.
3. **Dites à Claude quand déléguer.** Copiez [examples/CLAUDE.md](examples/CLAUDE.md) dans votre `~/.claude/CLAUDE.md` et adaptez-le. Sans consignes, Claude pense rarement à utiliser l'outil.
4. **Optionnel : le hook de lecture.** [examples/claude-settings-hook.json](examples/claude-settings-hook.json) ajoute un hook à `~/.claude/settings.json`. Il refuse les lectures complètes de fichiers de plus de 400 lignes, donc Claude les délègue ou lit une plage ciblée à la place.

**Sans `setup` :** écrivez `NVIDIA_API_KEY=nvapi-...` dans `~/.config/nemotron-mcp/env` (mode 600), ou définissez `NVIDIA_API_KEY` dans l'environnement du serveur. Dans un script, `nemotron-mcp setup` lit la clé sur l'entrée standard, la vérifie et l'enregistre sans poser de question.

## Claude Desktop (sans terminal)

Sous Windows et macOS, le serveur s'installe aussi comme extension de Claude Desktop.

1. Téléchargez `nemotron-mcp-<version>.mcpb` depuis la [dernière release](https://github.com/mriviere-company/nemotron-mcp/releases/latest).
2. Double-cliquez dessus, ou glissez-le dans Claude Desktop (ou Réglages › Extensions › Paramètres avancés › Installer une extension). C'est une extension, pas un plugin : l'import de plugin la refuse. Si votre navigateur l'a enregistrée en `.zip`, renommez-la en `.mcpb`.
3. Collez votre clé NVIDIA quand elle est demandée ([build.nvidia.com](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b) : connectez-vous, « Get API Key »). Lisez d'abord [Confidentialité et conditions](#confidentialité-et-conditions).
4. Facultatif : listez les dossiers qui ne doivent jamais partir, séparés par `;` sous Windows et `:` sous macOS. Les chemins copiés avec « Copier en tant que chemin d'accès », guillemets compris et plusieurs à la fois, fonctionnent. Donnez les dossiers WSL sous la forme `\\wsl.localhost\<distro>\home\<vous>\…` : un chemin Linux comme `/home/vous/…` ne fait rien dans l'extension Windows.

À savoir :
- **Claude a besoin de chemins complets.** Dans une discussion, Claude ne connaît que les chemins que vous tapez, ou ceux qu'une autre extension comme Filesystem lui donne. Les fichiers joints à une discussion ne sont pas sur le disque pour le serveur.
- **Le premier lancement est lent :** Claude Desktop télécharge Python et les dépendances une fois.
- **Claude Desktop demande avant chaque appel de l'outil.** Les écritures vont dans votre dossier personnel, le dossier temporaire et, sous Windows, les dossiers personnels de vos distributions WSL ; les [règles de sécurité](#sécurité) s'appliquent comme partout.
- **Votre clé s'affiche en clair** dans le panneau de réglages de l'extension (un bug de Claude Desktop) ; elle est rangée dans le coffre d'identifiants du système.
- **Mises à jour :** installez le nouveau fichier `.mcpb` ; une extension partagée ainsi ne se met pas à jour seule.
- macOS est construit comme Windows mais n'a pas encore été essayé dans Claude Desktop.

## L'outil

`delegate_to_nemotron(task, file_paths, reasoning_effort, output_path, edit_path, quote)`

| Paramètre | |
|---|---|
| `task` | Ce qu'il faut faire et ce qu'il faut retourner. Demandez des réponses courtes : un résumé, des localisations `chemin:début-fin`, ou du code. |
| `file_paths` | Fichiers, dossiers (récursif) ou globs (`/projet/src/**/*.py`). Les dossiers et globs ignorent les dossiers cachés, `node_modules`, `vendor`, `dist`, `build`, les lockfiles, les binaires et les fichiers de plus de 400 Ko. Les lignes sont numérotées, pour que le modèle puisse citer des emplacements. |
| `reasoning_effort` | `none` pour lecture simple, `medium` pour analyse, `high` pour code. |
| `output_path` | Écrit la réponse (un fichier entier) sur le disque. Renvoie un accusé d'une ligne. |
| `edit_path` | Modifie un fichier existant par blocs `SEARCH/REPLACE` ancrés sur son texte, appliqués par le serveur, tout ou rien. Meilleur que `output_path` pour les gros fichiers. |
| `quote` | Ajoute, sous une réponse, le vrai texte de chaque `chemin:début-fin` cité, copié depuis les fichiers et non depuis le modèle. Claude n'a pas à les relire. Les plages qui feraient dépasser la taille limite de la réponse sont seulement nommées. |

Ce que le serveur vérifie pour vous :

- **Citations.** Chaque `chemin:ligne` dans une réponse est vérifié contre les fichiers envoyés. Chemins inventés, fichiers qui existent mais n'ont pas été envoyés, lignes au-delà de la fin d'un fichier, fonctions attribuées au mauvais fichier et scripts `npm`/`pnpm`/`yarn`/`bun` absents de `package.json` sont listés sous la réponse.
- **Écritures.** Une réponse tronquée ou vide n'est jamais écrite. Une réponse de fichier entier qui réduirait un fichier de plus de 40 % va dans `<fichier>.nemotron` à la place. Les blocs d'édition s'appliquent tout ou rien, et ils s'appliquent encore si le modèle a retapé des guillemets courbes ou décalé l'indentation. Un fichier existant qui n'est pas en UTF-8 valide est refusé avant l'appel au modèle : le réécrire lui ferait perdre des caractères. Dans une réponse, un tel fichier est quand même envoyé, et la réponse le nomme.
- **Après écriture.** La syntaxe est vérifiée : JS/TS par `node --check`, Python, JSON. Les commentaires supprimés sont signalés, et un en-tête de commentaire retiré d'un fichier entier est rétabli.

## Sécurité

**Ce qui ne quitte jamais votre machine.** Ces fichiers sont refusés même quand Claude les nomme explicitement :
- fichiers `.env*` et `*.env` (sauf `.env.example`, `.sample`, `.template` et `.dist`) ;
- clés et certificats (`*.pem`, `*.key`, `*.p12`, `*.ppk`, `id_*`), état et variables Terraform ;
- fichiers d'identifiants (`.netrc`, `.npmrc`, `.pypirc`, `.git-credentials`, `.my.cnf`, `.vault-token`, `credentials.*`, `secrets.*`, `wp-config.php`), fichiers de données dont le nom contient le mot `secret` ou `credentials` (`prod-secrets.yaml`, `client_secret_123.json`) et clés de comptes de service Google ;
- profils et historiques shell (`.bashrc`, `.zshrc`, `.bash_history`…) ;
- `~/.ssh`, `~/.gnupg`, `~/.aws`, `~/.azure`, `~/.kube`, `~/.docker`, `~/.config/gh`, `~/.config/gcloud`, profils navigateur (aussi sous `AppData` et `~/Library`), `~/.claude.json` et identifiants de Claude ;
- les dossiers de Claude Desktop (`%APPDATA%\Claude`, `~/Library/Application Support/Claude`, `~/.config/Claude`) : `claude_desktop_config.json` contient les clés des autres serveurs MCP ;
- les traces de Claude Code (`~/.claude/projects`, `history.jsonl`, `file-history`, `paste-cache`, `shell-snapshots`…) : elles gardent tout ce que Claude a lu, y compris les fichiers ci-dessus ;
- le propre fichier de clé de ce serveur, où que `NEMOTRON_MCP_KEY_FILE` le place ;
- tout fichier qui contient une clé privée ou un jeton de format connu (AWS, GitHub, GitLab, Slack, Stripe, Google, NVIDIA, Anthropic, OpenAI, npm), quel que soit son nom. La réponse dit quel fichier et quelle ligne.

Un mot de passe écrit en clair dans un fichier ordinaire n'est **pas** reconnu.

**WSL.** Sous Windows, un fichier atteint par `\\wsl.localhost\<distro>\…` ou `\\wsl$\…` suit les mêmes règles, par rapport à son dossier personnel WSL (`~/.ssh`, `~/.claude`, dossiers cachés…). Dans l'autre sens, depuis WSL, `/mnt/c/Users/<nom>` suit les règles d'un dossier personnel Windows (`AppData`, dossiers de Claude Desktop…).

Ajoutez vos propres dossiers avec `NEMOTRON_MCP_BLOCKED_PATHS`. Rien ne peut être débloqué par configuration. La liste complète est dans [src/nemotron_mcp/policy.py](src/nemotron_mcp/policy.py).

**Où il écrit.** Uniquement dans les racines d'écriture (votre dossier personnel et le dossier temporaire par défaut ; `NEMOTRON_MCP_WRITE_ROOTS` pour les restreindre). Jamais dans un fichier bloqué ni un dossier `.git`. Jamais dans un fichier ou dossier caché à la racine de votre dossier personnel (`~/.bashrc`, `~/.claude/…`), ni dans `AppData` ou `~/Library` (programmes au démarrage, agents de connexion), sauf si vous nommez ce dossier comme racine d'écriture. Sous Windows, avec les racines par défaut, le dossier personnel d'une distribution WSL est aussi une racine d'écriture. Les parcours de dossiers évitent les mêmes dossiers.

**Les écritures échappent aux demandes d'autorisation de Claude Code.** Le serveur écrit les fichiers lui-même : les demandes d'autorisation de Claude Code pour ses outils Write et Edit ne s'appliquent pas. Claude Code demande avant chaque appel de l'outil MCP, sauf si vous l'autorisez. Si vous l'autorisez, définissez `NEMOTRON_MCP_WRITE_ROOTS` sur votre dossier de projets, et relisez les changements avec `git diff`.

**Le journal ne garde aucun contenu.** Chaque appel ajoute une ligne à `~/.local/state/nemotron-mcp/calls.jsonl`, lisible seulement par vous. Une ligne contient les tailles, compteurs de tokens, durée et erreurs. Le texte de la tâche et le contenu des fichiers ne sont jamais journalisés.

## Confidentialité et conditions

L'auteur ne collecte rien : voir la [politique de confidentialité](PRIVACY.md) (en anglais).

Chaque fichier que vous déléguez est envoyé au fournisseur du modèle. Avec l'API par défaut, c'est l'**API d'essai** de NVIDIA. Ses conditions d'utilisation (liées depuis la [page du modèle](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b), lues en décembre 2026) disent, entre autres :

- §1.2 et §1.4 : l'essai est pour des « limited trial purposes only » (« finalités d'essai limitées uniquement »), « internal testing and evaluation purposes, not in production » (« finalités de test et d'évaluation internes, pas en production ») ;
- §3.3 (iv) : NVIDIA collecte « User Content and Generated Content to improve NVIDIA products and services, including AI models » (« contenu utilisateur et contenu généré pour améliorer les produits et services NVIDIA, y compris les modèles d'IA »).

L'auteur n'a rien payé au-delà de la création de la clé, mais lisez les conditions actuelles vous-même. **Ne déléguez pas de code que vous ne pouvez pas partager avec NVIDIA.** Pour du travail confidentiel ou en production, pointez le serveur vers une API payante ou vers votre propre déploiement du modèle (`NEMOTRON_MCP_BASE_URL`, `NEMOTRON_MCP_MODEL`). Les poids du modèle sont publiés sous leur propre licence (OpenMDW-1.1).

## Configuration

Tous les réglages sont des variables d'environnement. Passez-les avec `claude mcp add -e NOM=valeur …` ou définissez-les dans votre shell.

| Variable | Défaut | |
|---|---|---|
| `NVIDIA_API_KEY` ou `NEMOTRON_MCP_API_KEY` | aucune | La clé API. Si non définie, lue depuis le fichier de clé. Le plugin transmet la sienne par `CLAUDE_PLUGIN_OPTION_NVIDIA_API_KEY`. |
| `NEMOTRON_MCP_KEY_FILE` | `~/.config/nemotron-mcp/env` | Un fichier avec `NVIDIA_API_KEY=…`. Relu à chaque appel. |
| `NEMOTRON_MCP_BASE_URL` | `https://integrate.api.nvidia.com/v1` | Toute API compatible OpenAI. |
| `NEMOTRON_MCP_MODEL` | `nvidia/nemotron-3.5-super-vl-120b-a12b` | Le nom du modèle chez ce fournisseur. |
| `NEMOTRON_MCP_WRITE_ROOTS` | dossier personnel et dossier temporaire | Où les écritures sont autorisées (séparés par `:`). |
| `NEMOTRON_MCP_BLOCKED_PATHS` | aucun | Dossiers ou fichiers supplémentaires, jamais envoyés (séparés par `:`). Le plugin ajoute les siens par `CLAUDE_PLUGIN_OPTION_BLOCKED_PATHS`. |
| `NEMOTRON_MCP_MAX_INPUT_CHARS` | `2500000` | Caractères de fichiers envoyés par appel (≈ 700 k tokens). Baissez-le pour des modèles plus petits. |
| `NEMOTRON_MCP_MAX_RETURN_CHARS` | `12000` | Les réponses plus longues vont dans un fichier de `~/.cache/nemotron-mcp`. Ses fichiers `answer-*.md` de plus de 30 jours sont supprimés quand un nouveau est enregistré. |
| `NEMOTRON_MCP_TIMEOUT` | `900` | Secondes avant qu'un appel n'abandonne, nouvel essai compris. |
| `NEMOTRON_MCP_LOG` | `~/.local/state/nemotron-mcp/calls.jsonl` | `off` pour désactiver. |
| `NEMOTRON_MCP_READ_LINE_LIMIT` | `400` | Seuil du hook de lecture. |

`reasoning_effort` est une extension de NVIDIA. Si un autre fournisseur la refuse, le serveur redemande sans.

## Mesurez vous-même

```sh
nemotron-mcp stats          # par semaine et par mode : tokens gardés hors du contexte de Claude, échecs, temps
nemotron-mcp stats --json
```

Un appel échoué ou refusé compte comme un coût, jamais comme une économie.

## Limites

- **C'est lent.** 38 s par appel à la médiane chez l'auteur, parfois plusieurs minutes. Cela convient aux grosses lectures, pas aux recherches rapides.
- **L'API d'essai peut tomber en panne.** Du 19 au 21 décembre 2026, elle a refusé tous les appels de l'auteur. Le serveur le dit alors, et Claude fait le travail lui-même.
- **L'autre modèle fait des erreurs.** La vérification des citations en attrape certaines, pas toutes. Claude reste responsable de vérifier, et de décider : architecture, débogage, sécurité, revue.
- **Estimations.** Le chiffre « tokens gardés hors » compte les caractères et divise par 4. C'est un maximum : il suppose que Claude aurait lu chaque fichier en entier.
- **Utilisé au quotidien sous Linux seulement.** Les tests tournent aussi sous macOS et Windows en CI.

## Désinstallation

```sh
claude mcp remove nemotron
uv tool uninstall nemotron-mcp
rm -r ~/.config/nemotron-mcp ~/.local/state/nemotron-mcp ~/.cache/nemotron-mcp
```

Supprimez le hook de `~/.claude/settings.json` et la section délégation de votre `CLAUDE.md` si vous les aviez ajoutés.

## FAQ

**Pourquoi pas un sous-agent Claude ?** Un sous-agent tourne aussi sur Claude et compte dans votre usage Claude. Ici, la lecture est faite par le modèle d'un autre fournisseur.

**Ça marche hors de Claude Code ?** Le serveur marche avec n'importe quel client MCP. Le hook de lecture et l'exemple `CLAUDE.md` sont spécifiques à Claude Code.

**C'est affilié à NVIDIA ou Anthropic ?** Non. NVIDIA et Nemotron sont des marques de NVIDIA Corporation ; Claude est une marque d'Anthropic. C'est un projet indépendant.

## Contribuer

Les signalements de bugs et les pull requests sont les bienvenus : voir [CONTRIBUTING.md](CONTRIBUTING.md). Pour signaler un problème de sécurité, voir [SECURITY.md](SECURITY.md).

## Licence

[MIT](LICENSE) © 2026 Matthieu Rivière
