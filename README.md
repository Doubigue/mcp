# APK Studio MCP Server

Serveur **Model Context Protocol (MCP)** prêt à être déployé en **HTTPS** (Render, Railway, Fly.io, Google Cloud Run) pour connecter **APK Studio** à **Gemini** (ou utilisé en local).

## Fichiers inclus
- `apk_studio_mcp.py` : Serveur MCP complet (inspection, recherche, lecture, patch ciblé dans le ZIP, push GitHub, suivi du build, extraction d'erreurs Gradle/Kotlin et téléchargement de l'APK).
- `requirements.txt` : Dépendances Python (`mcp[cli]`, `httpx`, `uvicorn`).
- `Dockerfile` : Image prête pour déploiement Cloud Run / Render.
- `test_mcp_local.py` : Script de test hors ligne sur une copie de `APK-Studio-Android-v19.zip`.

## Déploiement HTTPS (Render / Cloud Run)
1. Pousse ces fichiers dans un dépôt GitHub privé (ex: `compteprivedl-coder/apk-studio-mcp`).
2. Crée un Web Service sur Render ou un service Cloud Run connecté à ce dépôt.
3. Ajoute la variable d'environnement :
   - `GITHUB_JETON` = ton jeton d'accès personnel GitHub (droits `repo` et `workflow`).
4. Utilise l'URL générée (`https://<ton-service>/mcp`) comme serveur MCP distant dans Gemini.

## Mode local (stdio)
```bash
export MCP_TRANSPORT=stdio
export GITHUB_JETON="ghp_TON_JETON_GITHUB"
python3 apk_studio_mcp.py
```
