import io
import os
import re
import base64
import zipfile
from pathlib import Path
from typing import Optional

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

mcp = FastMCP(
    "apk-studio-mcp",
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=False,
    ),
)

GITHUB_API = "https://api.github.com"


def _headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _get_token(jeton: Optional[str]) -> str:
    t = jeton or os.environ.get("GITHUB_JETON", "") or os.environ.get("GITHUB_TOKEN", "")
    if not t:
        raise ValueError(
            "Jeton GitHub manquant. Passe-le en paramètre ou définis la variable GITHUB_JETON."
        )
    return t


@mcp.tool()
def inspect_zip(zip_path: str) -> dict:
    """Inspecte un fichier ZIP de projet Android (nom, fichiers, détection Kotlin/Java)."""
    p = Path(zip_path)
    if not p.exists():
        return {"error": f"Fichier introuvable : {zip_path}"}

    with zipfile.ZipFile(p, "r") as zf:
        names = zf.namelist()
        has_gradle = any(n.endswith("build.gradle.kts") or n.endswith("build.gradle") for n in names)
        has_kotlin = any(n.endswith(".kt") for n in names)
        has_manifest = any(n.endswith("AndroidManifest.xml") for n in names)
        root_prefix = names[0].split("/")[0] if names and "/" in names[0] else ""
        return {
            "zip_name": p.name,
            "entries": len(names),
            "root_prefix": root_prefix,
            "has_gradle": has_gradle,
            "has_kotlin": has_kotlin,
            "has_manifest": has_manifest,
            "sample_files": names[:30],
        }


@mcp.tool()
def search_in_zip(zip_path: str, query: str, max_results: int = 30) -> dict:
    """Recherche un texte ou symbole dans les fichiers source d'un ZIP."""
    p = Path(zip_path)
    if not p.exists():
        return {"error": f"Fichier introuvable : {zip_path}"}

    text_exts = (".kt", ".java", ".xml", ".kts", ".gradle", ".properties", ".toml", ".json", ".txt", ".md")
    matches = []

    with zipfile.ZipFile(p, "r") as zf:
        for name in zf.namelist():
            if not name.endswith(text_exts):
                continue
            try:
                content = zf.read(name).decode("utf-8", errors="replace")
            except Exception:
                continue
            for idx, line in enumerate(content.splitlines(), start=1):
                if query in line:
                    matches.append({"file": name, "line": idx, "content": line.strip()})
                    if len(matches) >= max_results:
                        return {"query": query, "truncated": True, "matches": matches}

    return {"query": query, "truncated": False, "matches": matches}


@mcp.tool()
def read_file_in_zip(
    zip_path: str,
    target_path_in_zip: str,
    start_line: int = 1,
    end_line: Optional[int] = None,
) -> dict:
    """Lit un fichier précis à l'intérieur du ZIP avec numéros de lignes."""
    p = Path(zip_path)
    if not p.exists():
        return {"error": f"Fichier introuvable : {zip_path}"}

    with zipfile.ZipFile(p, "r") as zf:
        matched_name = next(
            (n for n in zf.namelist() if n == target_path_in_zip or n.endswith(target_path_in_zip)),
            None,
        )
        if not matched_name:
            return {"error": f"Fichier '{target_path_in_zip}' introuvable dans le ZIP."}

        raw = zf.read(matched_name).decode("utf-8", errors="replace")
        lines = raw.splitlines()
        total = len(lines)

        s = max(1, start_line)
        e = min(total, end_line) if end_line else total
        numbered = [f"{i}: {lines[i - 1]}" for i in range(s, e + 1)]

        return {
            "file": matched_name,
            "total_lines": total,
            "range": f"{s}-{e}",
            "content": "\n".join(numbered),
        }


@mcp.tool()
def replace_in_file_in_zip(
    zip_path: str,
    target_path_in_zip: str,
    old_text: str,
    new_text: str,
) -> dict:
    """Remplace un extrait précis (old_text -> new_text) dans un fichier du ZIP sans réécrire le reste."""
    p = Path(zip_path)
    if not p.exists():
        return {"error": f"Fichier introuvable : {zip_path}"}

    tmp_path = p.with_suffix(".tmp.zip")
    status = "not_found"
    matched_name = None

    with zipfile.ZipFile(p, "r") as zin, zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == target_path_in_zip or item.filename.endswith(target_path_in_zip):
                matched_name = item.filename
                content = data.decode("utf-8", errors="replace")
                if old_text in content:
                    updated = content.replace(old_text, new_text, 1)
                    zout.writestr(item, updated.encode("utf-8"))
                    status = "replaced"
                else:
                    zout.writestr(item, data)
                    status = "old_text_not_found"
            else:
                zout.writestr(item, data)

    if status != "replaced":
        tmp_path.unlink(missing_ok=True)
        return {"error": status, "file": matched_name or target_path_in_zip}

    tmp_path.replace(p)
    return {"status": "replaced", "zip_path": str(p), "updated_file": matched_name}


@mcp.tool()
def patch_file_in_zip(zip_path: str, target_path_in_zip: str, new_content: str) -> dict:
    """Remplace tout le contenu d'un fichier précis dans le ZIP."""
    p = Path(zip_path)
    if not p.exists():
        return {"error": f"Fichier introuvable : {zip_path}"}

    tmp_path = p.with_suffix(".tmp.zip")
    replaced = False

    with zipfile.ZipFile(p, "r") as zin, zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename == target_path_in_zip or item.filename.endswith(target_path_in_zip):
                zout.writestr(item, new_content.encode("utf-8"))
                replaced = True
            else:
                zout.writestr(item, zin.read(item.filename))

    if not replaced:
        tmp_path.unlink(missing_ok=True)
        return {"error": f"Fichier '{target_path_in_zip}' introuvable dans le ZIP."}

    tmp_path.replace(p)
    return {"status": "patched", "zip_path": str(p), "updated_file": target_path_in_zip}


@mcp.tool()
async def push_zip_and_build(
    zip_path: str,
    repo: str,
    branch: str = "main",
    workflow_file: str = "build.yml",
    commit_message: str = "build: update project via APK Studio MCP",
    github_jeton: Optional[str] = None,
) -> dict:
    """Extrait le ZIP, pousse les fichiers sur GitHub et lance le workflow de compilation."""
    token = _get_token(github_jeton)
    p = Path(zip_path)
    if not p.exists():
        return {"error": f"Fichier introuvable : {zip_path}"}

    async with httpx.AsyncClient(headers=_headers(token), timeout=60.0) as client:
        ref_res = await client.get(f"{GITHUB_API}/repos/{repo}/git/ref/heads/{branch}")
        if ref_res.status_code != 200:
            return {"error": f"Branche introuvable ({ref_res.status_code}): {ref_res.text}"}
        base_commit_sha = ref_res.json()["object"]["sha"]

        commit_res = await client.get(f"{GITHUB_API}/repos/{repo}/git/commits/{base_commit_sha}")
        base_tree_sha = commit_res.json()["tree"]["sha"]

        tree_items = []
        with zipfile.ZipFile(p, "r") as zf:
            names = [n for n in zf.namelist() if not n.endswith("/")]
            roots = {n.split("/")[0] for n in names if "/" in n}
            strip_prefix = (next(iter(roots)) + "/") if len(roots) == 1 else ""

            for name in names:
                rel_path = name[len(strip_prefix):] if strip_prefix and name.startswith(strip_prefix) else name
                if rel_path.startswith(".github/workflows/"):
                    continue
                content_b64 = base64.b64encode(zf.read(name)).decode("ascii")
                blob_res = await client.post(
                    f"{GITHUB_API}/repos/{repo}/git/blobs",
                    json={"content": content_b64, "encoding": "base64"},
                )
                if blob_res.status_code == 201:
                    tree_items.append({
                        "path": rel_path,
                        "mode": "100644",
                        "type": "blob",
                        "sha": blob_res.json()["sha"],
                    })

        tree_res = await client.post(
            f"{GITHUB_API}/repos/{repo}/git/trees",
            json={"base_tree": base_tree_sha, "tree": tree_items},
        )
        new_tree_sha = tree_res.json()["sha"]

        new_commit_res = await client.post(
            f"{GITHUB_API}/repos/{repo}/git/commits",
            json={"message": commit_message, "tree": new_tree_sha, "parents": [base_commit_sha]},
        )
        new_commit_sha = new_commit_res.json()["sha"]

        await client.patch(
            f"{GITHUB_API}/repos/{repo}/git/refs/heads/{branch}",
            json={"sha": new_commit_sha},
        )

        disp_res = await client.post(
            f"{GITHUB_API}/repos/{repo}/actions/workflows/{workflow_file}/dispatches",
            json={"ref": branch},
        )
        return {
            "status": "pushed_and_triggered" if disp_res.status_code == 204 else "pushed_dispatch_failed",
            "commit_sha": new_commit_sha,
            "files_uploaded": len(tree_items),
            "dispatch_status": disp_res.status_code,
        }


@mcp.tool()
async def get_build_status(repo: str, github_jeton: Optional[str] = None) -> dict:
    """Vérifie le statut du dernier workflow GitHub Actions."""
    token = _get_token(github_jeton)
    async with httpx.AsyncClient(headers=_headers(token), timeout=30.0) as client:
        res = await client.get(f"{GITHUB_API}/repos/{repo}/actions/runs?per_page=1")
        runs = res.json().get("workflow_runs", [])
        if not runs:
            return {"error": "Aucun run trouvé."}
        run = runs[0]
        return {
            "run_id": run["id"],
            "name": run["name"],
            "status": run["status"],
            "conclusion": run["conclusion"],
            "html_url": run["html_url"],
            "head_sha": run["head_sha"],
        }


@mcp.tool()
async def fetch_build_error(repo: str, run_id: int, github_jeton: Optional[str] = None) -> dict:
    """Télécharge les logs d'un run en échec et extrait les erreurs Gradle/Kotlin/Ressources."""
    token = _get_token(github_jeton)
    async with httpx.AsyncClient(headers=_headers(token), follow_redirects=True, timeout=60.0) as client:
        res = await client.get(f"{GITHUB_API}/repos/{repo}/actions/runs/{run_id}/logs")
        if res.status_code != 200:
            return {"error": f"Impossible de récupérer les logs ({res.status_code})"}

        error_lines = []
        pattern = re.compile(
            r"(^e: |FAILURE:|BUILD FAILED|error:|Exception|mergeDebugResources|compileDebugKotlin)",
            re.I,
        )

        with zipfile.ZipFile(io.BytesIO(res.content)) as zf:
            for name in zf.namelist():
                if not name.endswith(".txt"):
                    continue
                text = zf.read(name).decode("utf-8", errors="replace")
                lines = text.splitlines()
                for i, line in enumerate(lines):
                    if pattern.search(line):
                        snippet = "\n".join(lines[max(0, i - 1): min(len(lines), i + 4)])
                        error_lines.append({"file": name, "snippet": snippet})

        return {
            "run_id": run_id,
            "error_count": len(error_lines),
            "errors": error_lines[:20],
        }


@mcp.tool()
async def download_artifact(
    repo: str,
    run_id: int,
    output_dir: str = "./downloads",
    github_jeton: Optional[str] = None,
) -> dict:
    """Télécharge l'APK compilé depuis les artifacts d'un run réussi."""
    token = _get_token(github_jeton)
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    async with httpx.AsyncClient(headers=_headers(token), follow_redirects=True, timeout=120.0) as client:
        res = await client.get(f"{GITHUB_API}/repos/{repo}/actions/runs/{run_id}/artifacts")
        artifacts = res.json().get("artifacts", [])
        if not artifacts:
            return {"error": "Aucun artifact trouvé pour ce run."}

        art = artifacts[0]
        dl = await client.get(art["archive_download_url"])
        zip_out = out / f"{art['name']}.zip"
        zip_out.write_bytes(dl.content)

        extracted_apks = []
        with zipfile.ZipFile(zip_out, "r") as zf:
            zf.extractall(out)
            extracted_apks = [str(out / n) for n in zf.namelist() if n.endswith(".apk")]

        return {
            "artifact_name": art["name"],
            "archive_path": str(zip_out),
            "apk_files": extracted_apks,
        }

@mcp.tool()
async def read_github_file(
    repo: str,
    file_path: str,
    branch: str = "main",
    github_jeton: Optional[str] = None,
) -> dict:
    """Lit directement le contenu d'un fichier dans un dépôt GitHub."""
    token = _get_token(github_jeton)
    async with httpx.AsyncClient(headers=_headers(token), timeout=30.0) as client:
        res = await client.get(
            f"{GITHUB_API}/repos/{repo}/contents/{file_path}",
            params={"ref": branch},
        )
        if res.status_code != 200:
            return {"error": f"Fichier introuvable ({res.status_code}): {res.text}"}
        data = res.json()
        content = base64.b64decode(data["content"]).decode("utf-8", errors="replace")
        return {
            "path": data["path"],
            "sha": data["sha"],
            "content": content,
        }


@mcp.tool()
async def push_files_to_github_and_build(
    repo: str,
    files: dict[str, str],
    branch: str = "main",
    workflow_file: str = "build.yml",
    commit_message: str = "feat: push code via APK Studio MCP",
    trigger_build: bool = True,
    github_jeton: Optional[str] = None,
) -> dict:
    """Envoie directement un ou plusieurs fichiers (chemin -> code texte) sur GitHub en un seul commit et lance optionnellement le workflow de compilation."""
    token = _get_token(github_jeton)
    if not files:
        return {"error": "Aucun fichier fourni."}

    async with httpx.AsyncClient(headers=_headers(token), timeout=60.0) as client:
        # 1. Récupérer le commit et l'arbre actuels de la branche
        ref_res = await client.get(f"{GITHUB_API}/repos/{repo}/git/ref/heads/{branch}")
        if ref_res.status_code != 200:
            return {"error": f"Branche introuvable ({ref_res.status_code}): {ref_res.text}"}
        base_commit_sha = ref_res.json()["object"]["sha"]

        commit_res = await client.get(f"{GITHUB_API}/repos/{repo}/git/commits/{base_commit_sha}")
        base_tree_sha = commit_res.json()["tree"]["sha"]

        # 2. Créer un blob par fichier envoyé par Claude
        tree_items = []
        for rel_path, content in files.items():
            if rel_path.startswith(".github/workflows/"):
                continue  # Protège les workflows existants
            blob_res = await client.post(
                f"{GITHUB_API}/repos/{repo}/git/blobs",
                json={"content": content, "encoding": "utf-8"},
            )
            if blob_res.status_code == 201:
                tree_items.append({
                    "path": rel_path.lstrip("/"),
                    "mode": "100644",
                    "type": "blob",
                    "sha": blob_res.json()["sha"],
                })

        if not tree_items:
            return {"error": "Aucun fichier valide à pousser."}

        # 3. Créer le tree et le commit unique
        tree_res = await client.post(
            f"{GITHUB_API}/repos/{repo}/git/trees",
            json={"base_tree": base_tree_sha, "tree": tree_items},
        )
        new_tree_sha = tree_res.json()["sha"]

        new_commit_res = await client.post(
            f"{GITHUB_API}/repos/{repo}/git/commits",
            json={"message": commit_message, "tree": new_tree_sha, "parents": [base_commit_sha]},
        )
        new_commit_sha = new_commit_res.json()["sha"]

        await client.patch(
            f"{GITHUB_API}/repos/{repo}/git/refs/heads/{branch}",
            json={"sha": new_commit_sha},
        )

        # 4. Déclencher le workflow de compilation si demandé
        dispatch_status = None
        if trigger_build:
            disp_res = await client.post(
                f"{GITHUB_API}/repos/{repo}/actions/workflows/{workflow_file}/dispatches",
                json={"ref": branch},
            )
            dispatch_status = disp_res.status_code

        return {
            "status": "pushed_and_triggered" if dispatch_status == 204 else "pushed",
            "commit_sha": new_commit_sha,
            "files_uploaded": [item["path"] for item in tree_items],
            "dispatch_status": dispatch_status,
        }


@mcp.tool()
async def trigger_workflow(
    repo: str,
    workflow_file: str = "build.yml",
    branch: str = "main",
    github_jeton: Optional[str] = None,
) -> dict:
    """Lance manuellement un workflow GitHub Actions."""
    token = _get_token(github_jeton)
    async with httpx.AsyncClient(headers=_headers(token), timeout=30.0) as client:
        res = await client.post(
            f"{GITHUB_API}/repos/{repo}/actions/workflows/{workflow_file}/dispatches",
            json={"ref": branch},
        )
        return {
            "status": "triggered" if res.status_code == 204 else "failed",
            "http_code": res.status_code,
        }
        
if __name__ == "__main__":
    transport = os.environ.get("MCP_TRANSPORT", "streamable-http")
    if transport == "stdio":
        mcp.run(transport="stdio")
    else:
        port = int(os.environ.get("PORT", 8080))
        mcp.settings.host = "0.0.0.0"
        mcp.settings.port = port
        mcp.run(transport="streamable-http")
