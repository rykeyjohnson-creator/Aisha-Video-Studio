"""A fresh clone has to work.

The app draws its pages, its emoji, its icon and its music from files inside the repository, and
Smart Attention and the facecam finder need the face model. Git ignores pictures and videos by
default here (so a person's own clips never get committed), so the app's own assets are named as
exceptions. This checks that every asset the code mentions is present, and that Git is willing to
carry it: a file that exists only on this phone is a file a fresh clone will not have.
"""
import os
import re
import subprocess
import sys

sys.path.insert(0, ".")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = []


def check(name, got, want=True):
    ok = want(got) if callable(want) else got == want
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   got {got!r}"))
    ok or fails.append(name)


def files_with(suffix):
    out = []
    for base, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "data", "__pycache__", "node_modules")]
        out += [os.path.join(base, n) for n in names if n.endswith(suffix)]
    return out


# every asset the pages and code point at: /brand/<name>
ASSET = re.compile(r"/brand/([A-Za-z0-9._-]+\.(?:png|jpg|jpeg|svg|ico|mp4|m4a|webm|gif))\b")
refs = set()
for path in files_with(".html") + files_with(".js") + files_with(".py") + files_with(".css"):
    if os.path.relpath(path, ROOT).startswith(("tests", "data")):
        continue
    with open(path, encoding="utf-8", errors="replace") as f:
        refs.update(ASSET.findall(f.read()))
missing = sorted(r for r in refs if not os.path.isfile(os.path.join(ROOT, "web", "brand", r)))
check("every brand file the pages and code mention is there", missing, [])


def tracked(path):
    """Is this file in Git (so a clone gets it)? Outside a Git checkout there is nothing to ask."""
    if not os.path.isdir(os.path.join(ROOT, ".git")):
        return True
    p = subprocess.run(["git", "-C", ROOT, "ls-files", "--error-unmatch", path], capture_output=True, text=True)
    return p.returncode == 0


untracked = sorted(r for r in refs if not tracked(os.path.join("web", "brand", r)))
check("every brand file the pages and code mention is in Git", untracked, [])

# the emoji a heading can end with, and the face finder Smart Attention uses
emoji = [n for n in os.listdir(os.path.join(ROOT, "studio", "emoji")) if n.endswith(".png")]
check("the heading emoji are all here", len(emoji) >= 20)
check("the heading emoji are in Git", all(tracked(os.path.join("studio", "emoji", n)) for n in emoji))

model = os.path.join("studio", "models", "face_detection_yunet_2023mar.onnx")
check("the face model is here", os.path.isfile(os.path.join(ROOT, model)))
check("the face model is in Git", tracked(model))

fonts = [n for n in os.listdir(os.path.join(ROOT, "studio", "fonts")) if n.endswith(".ttf")]
check("the caption fonts are here", len(fonts) >= 10)
check("the caption fonts are in Git", all(tracked(os.path.join("studio", "fonts", n)) for n in fonts))

# the music the Edit studio offers
music = [n for n in os.listdir(os.path.join(ROOT, "web", "brand")) if n.endswith(".m4a")]
check("the studio music is in Git", all(tracked(os.path.join("web", "brand", n)) for n in music))
check("the notice that keeps PeakCut's MIT attribution is here", os.path.isfile(os.path.join(ROOT, "NOTICE.md")))

print("\n" + (f"{len(fails)} failed" if fails else "All packaging checks passed."))
sys.exit(1 if fails else 0)
