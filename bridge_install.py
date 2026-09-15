"""Reversible, hash-pinned integration with the installed Claude VS Code extension.

The vendor bundles are never shipped with Claude Pet. Unknown versions/hashes
are refused instead of guessing at private interfaces after an extension update.
"""
import hashlib
import json
import shutil
import sys
from pathlib import Path

ADAPTERS = {
    "2.1.263": {
        "hashes": {
            "extension.js": "0eb46198cbb1ae18578de0f7b28ba8903ac0fd4a5d213eeb7c7973f11d9bffb7",
            "webview/index.js": "a03b67638da956c9b1c403c639e52ba339ccecaacb52cf28d7d8eabd38b31339",
        },
        "host_anchor": "c4$=G,$.subscriptions.push(G),",
        "host_args": "$,G",
        "host_output": "J",
        "page_anchor": "q=new T11(z,U);",
        "page_args": "G,q",
    },
    "2.1.270": {
        "hashes": {
            "extension.js": "3fb0abbb980d4b27c35ea52be075f753a2893817a3375bc03a29a3f59cd158be",
            "webview/index.js": "ec85ff7f907e9791c5222dfdd9dfc3b8c3db758fb2e48ca55f917d8901d0aa1e",
        },
        "host_anchor": "i6$=U,$.subscriptions.push(U),",
        "host_args": "$,U",
        "host_output": "Q",
        "page_anchor": "q=new i51(z,U);",
        "page_args": "G,q",
    },
}
REQUEST_ANCHOR = "async processRequestInner($,J){switch($.request.type){"
MANIFEST = ".claude-pet-bridge.json"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def adapter_for(extension):
    package = json.loads((extension / "package.json").read_text())
    version = package.get("version", "?")
    adapter = ADAPTERS.get(version)
    if package.get("publisher", "").lower() != "anthropic" or adapter is None:
        raise ValueError(f"Claude 插件 {version} 尚未适配，请更新桌宠；未修改插件")
    return version, adapter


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
    version, adapter = adapter_for(extension)
    hashes = adapter["hashes"]
    manifest_path = extension / MANIFEST
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else None
    if manifest and (manifest.get("version") != version or manifest.get("original") != hashes):
        raise ValueError("后台通道版本与插件不匹配；未修改插件")
    originals = {}
    for name, expected in hashes.items():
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
    host_anchor, page_anchor = adapter["host_anchor"], adapter["page_anchor"]
    for text, anchor in [(host, host_anchor), (page, page_anchor), (page, REQUEST_ANCHOR)]:
        if text.count(anchor) != 1:
            raise ValueError("Claude 插件接入点不唯一；未修改插件")
    host = host.replace(host_anchor, host_anchor +
        '(()=>{try{require("./claude-pet-origin.cjs").install(' + adapter["host_args"] +
        ')}catch(e){' + adapter["host_output"] + '.error("Claude Pet bridge: "+e.message)}})(),')
    page_source = (resources / "webview.js").read_text().split("if (typeof module !==")[0]
    page = page.replace(page_anchor, page_anchor + "(" + page_source + ")(" + adapter["page_args"] + ");")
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
        manifest_path.write_text(json.dumps({"version": version, "protocol": 1,
            "original": hashes, "patched": {name:digest(data) for name, data in patched.items()}}, indent=2))
    except Exception:
        for name, original in originals.items():
            (extension / name).write_bytes(original)
        manifest_path.unlink(missing_ok=True)
        raise
    return "后台通道已安装。请在原 VS Code 窗口执行“开发人员: 重新加载窗口”，保留原 Claude 会话标签页。"


def uninstall(extension):
    extension = Path(extension)
    version, adapter = adapter_for(extension)
    hashes = adapter["hashes"]
    manifest_path = extension / MANIFEST
    manifest = json.loads(manifest_path.read_text())
    if manifest.get("version") != version or manifest.get("original") != hashes:
        raise ValueError("后台通道版本与插件不匹配；未覆盖插件")
    for name in hashes:
        if digest((extension / name).read_bytes()) != manifest["patched"][name]:
            raise ValueError("插件文件已变化，未自动覆盖；请重新安装官方 Claude 插件")
        if digest((extension / ".claude-pet-original" / name).read_bytes()) != hashes[name]:
            raise ValueError("原文件备份校验失败，未覆盖插件")
    for name in hashes:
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
