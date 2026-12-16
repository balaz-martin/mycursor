# Sestaví instalační balíček z addon_root. Předtím spusťte build_x64.bat a build_x86.bat.
import os
import re
import zipfile

base = os.path.dirname(os.path.abspath(__file__))
root = os.path.join(base, "addon_root")
with open(os.path.join(root, "manifest.ini"), encoding="utf-8") as f:
	version = re.search(r'^version\s*=\s*"?([^"\s]+)', f.read(), re.M).group(1)
target = os.path.join(base, f"Mycursor{version}.nvda-addon")
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
	for folder, dirs, files in os.walk(root):
		dirs[:] = [d for d in dirs if d != "__pycache__"]
		for name in files:
			path = os.path.join(folder, name)
			z.write(path, os.path.relpath(path, root).replace(os.sep, "/"))
print(target)
