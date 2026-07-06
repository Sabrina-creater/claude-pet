# 第三方资源与致谢 / Third-party Notices

本项目代码以 MIT 许可发布(见 LICENSE)。以下第三方资源各有其许可:

## 随仓库分发

| 资源 | 来源 | 许可 |
|---|---|---|
| `web/js/three.module.js`、`GLTFLoader.js`、`RoomEnvironment.js`、`BufferGeometryUtils.js` | [three.js](https://threejs.org) | MIT |
| `web/js/qwebchannel.js` | Qt (QtWebChannel 模块) | LGPL-3.0 / GPL-2.0(原样分发,未修改) |
| `web/assets/Fox.glb` | [Khronos glTF 样例](https://github.com/KhronosGroup/glTF-Sample-Models) | 模型 CC0 (PixelMannen);绑定/动画 CC-BY 4.0 (@tomkranis) |
| `web/assets/Parrot.glb` | [three.js 官方样例](https://threejs.org/examples/) | CC-BY (mirada, 出自 rome "3 Dreams of Black") |
| `web/js/buddies.js` | 作者前作 claude-buddy-desktop 的程序化宠物 | 同本项目 MIT |

## 不随仓库分发(需自备,见 `web/assets/README.md`)

| 资源 | 说明 |
|---|---|
| `web/assets/cat.glb` | "高级猫"模型来自 Sketchfab,原始许可未确认再分发权,故不入库;缺失时自动退回程序化小猫 |
| `web/assets/dog.glb` | 作者用 Tripo 生成的私人宠物模型,不入库;对应"我的狗"形象缺失时同样自动回退 |

## 系统能力

- 本地 AI 抠图使用 macOS 内置 Vision 框架(VNGenerateForegroundInstanceMaskRequest),视频解码使用 AVFoundation —— 均为系统自带,全程离线,不产生任何 API/token 费用
- 运行时依赖 PySide6(Qt for Python,LGPL-3.0)与 Pillow(MIT-CMU)

## 商标声明

Claude 是 Anthropic PBC 的商标。本项目是社区作品,**与 Anthropic 无关联、未获其背书**;
"看会话/续聊"功能仅调用用户本机已安装并登录的 Claude Code CLI。
