"""Reversible, hash-pinned integration with the installed Claude VS Code extension.

The vendor bundles are never shipped with Claude Pet. Unknown versions/hashes
are refused instead of guessing at private interfaces after an extension update.
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

VERSION = "2.1.263"
HASHES = {
    "extension.js": "0eb46198cbb1ae18578de0f7b28ba8903ac0fd4a5d213eeb7c7973f11d9bffb7",
    "webview/index.js": "a03b67638da956c9b1c403c639e52ba339ccecaacb52cf28d7d8eabd38b31339",
}
HOST_ANCHOR = "c4$=G,$.subscriptions.push(G),"
PAGE_ANCHOR = "q=new T11(z,U);"
REQUEST_ANCHOR = "async processRequestInner($,J){switch($.request.type){"
MANIFEST = ".claude-pet-bridge.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def candidates():
    root = Path.home() / ".vscode" / "extensions"
    # Obsolete installs may remain on disk; use VS Code's installed registry.
    try:
        rows = json.loads((root / "extensions.json").read_text())
        return [root / row["relativeLocation"] for row in rows
                if row.get("identifier", {}).get("id", "").lower() == "anthropic.claude-code"]
    except (OSError, ValueError, KeyError):
        return sorted(root.glob("anthropic.claude-code-*"), reverse=True)[:1]


def install(extension, resources=None):
    extension = Path(extension)
    resources = Path(resources or getattr(sys, "_MEIPASS", Path(__file__).parent)) / "bridge"
    package = json.loads((extension / "package.json").read_text())
    if package.get("publisher", "").lower() != "anthropic" or package.get("version") != VERSION:
        raise ValueError(f"Claude 插件 {package.get('version', '?')} 尚未适配；未修改插件")
    manifest_path = extension / MANIFEST
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else None
    originals = {}
    for name, expected in HASHES.items():
        current = (extension / name).read_bytes()
        if manifest:
            if digest(current) != manifest["patched"][name]:
                raise ValueError("Claude 插件已变化，请先恢复或重新安装官方插件；未覆盖现有文件")
            original = (extension / ".claude-pet-original" / name).read_bytes()
        else:
            original = current
        if digest(original) != expected:
            raise ValueError("Claude 插件文件校验不匹配；未修改插件")
        originals[name] = original
    host = originals["extension.js"].decode()
    page = originals["webview/index.js"].decode()
    for text, anchor in [(host, HOST_ANCHOR), (page, PAGE_ANCHOR), (page, REQUEST_ANCHOR)]:
        if text.count(anchor) != 1:
            raise ValueError("Claude 插件接入点不唯一；未修改插件")
    host = host.replace(HOST_ANCHOR, HOST_ANCHOR +
        '(()=>{try{require("./claude-pet-origin.cjs").install($,G)}catch(e){J.error("Claude Pet bridge: "+e.message)}})(),')
    page_source = (resources / "webview.js").read_text().split("if (typeof module !==")[0]
    page = page.replace(PAGE_ANCHOR, PAGE_ANCHOR + "(" + page_source + ")(G,q);")
    page = page.replace(REQUEST_ANCHOR, REQUEST_ANCHOR +
        'case"pet_origin_probe":case"pet_origin_send":{let R=this.petOriginHandler?await this.petOriginHandler($.request):{status:"retry",message:"页面桥接尚未就绪"};this.send({type:"response",requestId:$.requestId,response:R})}break;')
    patched = {"extension.js": host.encode(), "webview/index.js": page.encode()}
    backup = extension / ".claude-pet-original"
    if not manifest:
        for name, original in originals.items():
            target = backup / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(original)
    try:
        shutil.copyfile(resources / "host.cjs", extension / "claude-pet-origin.cjs")
        for name, content in patched.items():
            target = extension / name
            tmp = target.with_suffix(target.suffix + ".pet-tmp")
            tmp.write_bytes(content)
            tmp.replace(target)
        manifest_path.write_text(json.dumps({"version": VERSION, "protocol": 1,
            "original": HASHES, "patched": {name:digest(data) for name, data in patched.items()}}, indent=2))
    except Exception:
        for name, original in originals.items():
            (extension / name).write_bytes(original)
        manifest_path.unlink(missing_ok=True)
        raise
    return "后台通道已安装。请在原 VS Code 窗口执行“开发人员: 重新加载窗口”，保留原 Claude 会话标签页。"


def uninstall(extension):
    extension = Path(extension)
    manifest_path = extension / MANIFEST
    manifest = json.loads(manifest_path.read_text())
    for name in HASHES:
        if digest((extension / name).read_bytes()) != manifest["patched"][name]:
            raise ValueError("插件文件已变化，未自动覆盖；请重新安装官方 Claude 插件")
        if digest((extension / ".claude-pet-original" / name).read_bytes()) != HASHES[name]:
            raise ValueError("原文件备份校验失败，未覆盖插件")
    for name in HASHES:
        shutil.copyfile(extension / ".claude-pet-original" / name, extension / name)
    manifest_path.unlink()
    (extension / "claude-pet-origin.cjs").unlink(missing_ok=True)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extension", type=Path)
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()
    paths = [args.extension] if args.extension else candidates()
    if not paths:
        parser.error("未找到本地 Claude VS Code 插件")
    for candidate in paths:
        print(uninstall(candidate) if args.uninstall else install(candidate))
