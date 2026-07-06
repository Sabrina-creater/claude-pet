# 推广文案包(直接复制粘贴用)

> 通用素材:仓库 `docs/` 里的 pet-walk.gif(动图)、social-preview.png(卡片图)、
> panel.png / slots.png / matting-demo.png(功能截图)。发帖尽量带动图。

---

## ① V2EX · 分享创造节点

**标题**:把我家狗做成了桌面宠物:本地 AI 抠图 + 盯着 Claude Code 干活,开源了

**正文**:

给自己写的小玩具,开源出来:Claude Pet,一只住在 macOS 桌面最顶层的宠物。

两个好玩的点:

1. 拍段视频,你家宠物本尊上桌面。用系统 Vision 框架(就是相册"提取主体"那个)本地逐帧抠图,
   转成带透明通道的动画——不联网、不排队、不要钱。六个活动槽(待机/走路/吃饭/睡觉/玩耍/开心)
   逐槽上传,它就会按状态切动画,还会自己在屏幕上遛弯。
2. 它盯着你的 Claude Code 干活:会话在跑时头顶转齿轮,干完活撒花,等你回复/批准时蹦跶+系统通知,
   点它一下能看所有会话、直接续聊。

技术栈 PySide6 + QML + three.js(QtWebEngine)。中间跟"透明窗口白影"这个 QtWebEngine 老毛病
搏斗了九个版本(macOS 15 的窗口属性互斥、锁屏表面回收、双屏切换迁移……),最后靠软件合成+
双缓冲无缝重建+呈现层看门狗按住了,CHANGELOG 里全是尸检报告,感兴趣可以看。

GitHub(带 DMG 下载):https://github.com/Sabrina-creater/claude-pet

---

## ② Reddit · r/ClaudeAI

**Title**: I made a desktop pet that watches your Claude Code sessions — gear spins while it works, confetti when it's done, hops when it needs you

**Body**:

Open-source macOS toy: a pet that lives above all your windows.

- Spinning gear over its head = Claude is working. Confetti = task done. Hopping + notification = Claude is waiting for your reply/approval
- Click it to see all sessions and continue any chat inline
- The fun part: photograph/film YOUR own pet and it becomes the desktop pet — fully offline AI matting via Apple's Vision framework (no cloud, no cost), six activity slots (idle/walk/eat/sleep/play/happy)
- It wanders around your screen on its own

GitHub + DMG: https://github.com/Sabrina-creater/claude-pet
(Not affiliated with Anthropic; it just reads your local `~/.claude` transcripts.)

## ③ Reddit · r/macapps

**Title**: Turn your real pet into a desktop pet — offline AI matting (Vision framework), it walks around your screen. Free & open-source

**Body**: 同上删掉 Claude 段落,突出 photo→pet 流程 + 离线隐私(zero network requests)。

---

## ④ X/Twitter(三连发)

**Tweet 1(带 pet-walk.gif)**:
Filmed my dog for 10 seconds. Now she lives on my desktop — walking, eating, sleeping.
Fully offline AI matting (Apple Vision), zero cloud. Open-source: github.com/Sabrina-creater/claude-pet

**Tweet 2(带 panel.png,回复 1)**:
She also supervises my @AnthropicAI Claude Code sessions: gear spins while it works,
confetti when done, she hops when Claude needs my approval. Click her → continue any session.

**Tweet 3(带 matting-demo.png,回复 2)**:
Photo in → transparent pet out. Six activity slots, each takes one photo/video.
Everything runs on-device via the Vision framework. macOS 14+, PySide6 + three.js.

---

## ⑤ 小红书(宠物角度,配抠图对比 + 遛弯视频)

**标题**:我把我家狗做成了电脑桌宠 你们家的也可以

**正文**:
程序员铲屎官的执念:让毛孩子陪我上班💻
拍了段它走路的视频 → 自动抠图(苹果本机 AI,不用充值不用排队)→ 它就在我屏幕上遛弯了!!
还给它拍了吃饭/睡觉/玩球的视频,喂它的时候播吃饭,累了真的会躺下睡😭
关键全程离线,照片不上传任何地方
免费开源,搜 claude-pet(需要 Mac)
#桌面宠物 #程序员 #mac #宠物 #开源

---

## ⑥ Show HN(英文 README 完善后再发)

**Title**: Show HN: Film your pet for 10s, it becomes your desktop pet (offline matting, macOS)

**First comment(作者自评,HN 惯例)**:
I wanted my dog on my desktop while I code. Apple's Vision framework does subject-lifting
on-device, so: film each action (walk/eat/sleep/play) → per-frame matting → transparent
animated WebP → a three.js plane in a transparent always-on-top window. It also watches
my Claude Code sessions and celebrates when a task finishes.
The hard part was macOS transparent-window compositing ("white ghost" artifacts across
lock/unlock, display unplug, app deactivation) — the CHANGELOG documents nine rounds of
forensics. Happy to answer questions.

---

## awesome-claude-code 收录(PR 条目)

**Tooling / Ecosystem 区添加**:
`[Claude Pet](https://github.com/Sabrina-creater/claude-pet)` — macOS desktop pet that
watches your Claude Code sessions (spinning gear while working, confetti on completion,
hops when awaiting your input) and lets you continue conversations from a floating panel.
Turn your own pet's photos into its avatar via offline AI matting.

---

## 发布节奏

1. **D0**:V2EX + awesome-claude-code PR(成本最低,先试水)
2. **D1-3**:快速回 issue/评论,修首批反馈(Gatekeeper、机型兼容)——回帖本身就是二次曝光
3. **D3-7**:带视频上 r/ClaudeAI、X 三连发;小红书同步(受众不同不冲突)
4. **憋大招**:英文 README 已备好(README.en.md),攒 50+ star 后上 Show HN / Product Hunt
   (PH 需提前准备:tagline、3-5 张图、首日拉票)
