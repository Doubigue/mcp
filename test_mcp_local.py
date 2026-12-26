import shutil
from pathlib import Path
from apk_studio_mcp import (
    inspect_zip,
    search_in_zip,
    read_file_in_zip,
    replace_in_file_in_zip,
)

ORIGINAL_ZIP = "APK-Studio-Android-v19.zip"
TEST_ZIP = "APK-Studio-TEST-copy.zip"

if not Path(ORIGINAL_ZIP).exists():
    print(f"[ERREUR] Place '{ORIGINAL_ZIP}' dans le même dossier que ce script.")
    raise SystemExit(1)

shutil.copy2(ORIGINAL_ZIP, TEST_ZIP)
print(f"[OK] Copie créée : {TEST_ZIP}\n")

print("=== 1. inspect_zip ===")
info = inspect_zip(TEST_ZIP)
print(f"Entrées : {info['entries']} | Gradle : {info['has_gradle']} | Kotlin : {info['has_kotlin']}\n")

print("=== 2. search_in_zip ===")
search_res = search_in_zip(TEST_ZIP, "detectedTypeId", max_results=5)
print(f"Résultats trouvés : {len(search_res['matches'])}")
for m in search_res["matches"]:
    print(f"  - {m['file']}:{m['line']} -> {m['content']}")
print()

print("=== 3. read_file_in_zip ===")
read_res = read_file_in_zip(TEST_ZIP, "app/src/main/res/values/strings.xml", start_line=1, end_line=20)
print(f"Fichier : {read_res.get('file')}")
print(read_res.get("content", read_res.get("error")), "\n")

print("=== 4. replace_in_file_in_zip ===")
patch_res = replace_in_file_in_zip(
    zip_path=TEST_ZIP,
    target_path_in_zip="app/src/main/res/values/strings.xml",
    old_text="APK Studio",
    new_text="APK Studio TEST",
)
print("Résultat du patch :", patch_res)

print("\n=== 5. Vérification après patch ===")
verify = read_file_in_zip(TEST_ZIP, "app/src/main/res/values/strings.xml")
print(verify.get("content", verify.get("error")))
