// Claude Pet 3D 渲染层
// 18 个程序化宠物(buddies.js)+ 程序化动画(转头/呼吸/眨眼/部件)+ 互动状态机 + emoji 粒子
// 与 Python 通过 QWebChannel 通信;独立打开页面加 ?demo=1 可看演示
import * as THREE from 'three';
import { RoomEnvironment } from './RoomEnvironment.js';
import { GLTFLoader } from './GLTFLoader.js';

/* global BUDDY_DATA, BUILDERS, QWebChannel, qt */

// 页面身份:QML 每个 WebEngineView 实例带唯一 vid,firstFrame 回报时附上,
// Python/QML 据此只接受"当前正在等的那个新表面"的首帧 —— 否则崩溃自动 reload 的旧页面
// 或还在显示后备猫的半成品页面发的 firstFrame 会让双缓冲提前切换,把白模帧端上台面
const VID = new URLSearchParams(location.search).get('vid') || '';

// ──────────────────────── 每个物种的外观参数 ────────────────────────
// color: 主色;h: 画面里的目标身高(世界单位);float: 漂浮型;ground: 影子贴地偏移
const SPECIES_CFG = {
  // cat: 仅作内部 fallback(程序化小猫),不在菜单显示
  cat:      { color: 0xF09A4A, h: 0.92 },
  // 官方高级真模型;sleepPoseT = 待机动画里"闭眼蜷缩"那一帧
  realcat:  { color: 0xF09A4A, h: 0.95, glb: 'assets/cat.glb', sleepPoseT: 5.0 },
  realfox:  { color: 0xD68A4C, h: 0.78, glb: 'assets/Fox.glb', idleClip: 'Survey' },
  realbird: { color: 0x3FA7D6, h: 0.55, glb: 'assets/Parrot.glb', float: true },
  // 个人模型:我的狗(Tripo,无骨骼)→ 全程序化动画
  realdog:  { color: 0xC9A063, h: 0.85, glb: 'assets/dog.glb' },
};

const FOOD_EMOJI = { fish: '🐟', apple: '🍎', cake: '🍰', coffee: '☕' };

// ──────────────────────── 渲染器 / 场景 ────────────────────────
const canvas = document.getElementById('stage');
// 锁屏/解锁会丢失并恢复 WebGL 上下文,QtWebEngine 恢复后常残留旧表面(白影)。
// 丢失瞬间先把 canvas 藏起来:上下文恢复到 reload 完成之间,丢了纹理的模型会渲成
// 纯白"白模帧",正是白影残留的素材,藏住就没有白帧可残留。
// 丢失时 preventDefault 允许恢复;恢复后整页 reload 换干净表面(隐藏/显示则由 QML 触发)。
canvas.addEventListener('webglcontextlost', e => {
  e.preventDefault();
  canvas.style.visibility = 'hidden';   // reload 后是新 DOM,自动恢复可见
  try { bridgeApp && bridgeApp.logGhost('webglcontextlost vid=' + VID); } catch (err) { /* 桥未就绪 */ }
}, false);
canvas.addEventListener('webglcontextrestored', () => {
  try { bridgeApp && bridgeApp.logGhost('webglcontextrestored vid=' + VID + ' -> reload'); } catch (err) { /* 桥未就绪 */ }
  location.reload();
}, false);
const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true });
renderer.setClearColor(0x000000, 0);
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.0;

const scene = new THREE.Scene();
const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;

// 三点布光:主光带阴影感的方向、补光、轮廓光,外加半球底色
// 注意 MeshToonMaterial 是阶梯光照,光强过头整体会糊成一片白
const keyLight = new THREE.DirectionalLight(0xFFF4E0, 1.15);
keyLight.position.set(1.4, 2.2, 1.6);
const fillLight = new THREE.DirectionalLight(0xBFD6FF, 0.45);
fillLight.position.set(-1.8, 0.8, 1.2);
const rimLight = new THREE.DirectionalLight(0xFFFFFF, 0.8);
rimLight.position.set(-0.6, 1.6, -2.0);
const hemi = new THREE.HemisphereLight(0xCBD8FF, 0x6B5240, 0.4);
scene.add(keyLight, fillLight, rimLight, hemi);

// 相机:FOV 38 透视感强一些;轻微持续漂移制造视差
const camera = new THREE.PerspectiveCamera(38, 1, 0.01, 50);
const CAM_BASE = new THREE.Vector3(0, 0.62, 2.25);
camera.position.copy(CAM_BASE);
camera.lookAt(0, 0.46, 0);

function resize() {
  const w = canvas.clientWidth || window.innerWidth;
  const h = canvas.clientHeight || window.innerHeight;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}
window.addEventListener('resize', resize);

// ──────────────────────── 软接触阴影(贴脚 sprite) ────────────────────────
function makeShadowTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 128;
  const g = c.getContext('2d');
  const grad = g.createRadialGradient(64, 64, 6, 64, 64, 62);
  grad.addColorStop(0, 'rgba(0,0,0,0.55)');
  grad.addColorStop(0.55, 'rgba(0,0,0,0.28)');
  grad.addColorStop(1, 'rgba(0,0,0,0)');
  g.fillStyle = grad;
  g.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(c);
}
const shadowSprite = new THREE.Sprite(new THREE.SpriteMaterial({
  map: makeShadowTexture(), transparent: true, opacity: 0.55, depthWrite: false,
}));
shadowSprite.position.set(0, 0.01, 0.1);
shadowSprite.scale.set(0.9, 0.28, 1);
scene.add(shadowSprite);

// ──────────────────────── emoji sprite 工具 ────────────────────────
const emojiTexCache = {};
function emojiTexture(ch) {
  if (emojiTexCache[ch]) return emojiTexCache[ch];
  const c = document.createElement('canvas');
  c.width = c.height = 128;
  const g = c.getContext('2d');
  g.font = '100px "Apple Color Emoji", "Segoe UI Emoji", sans-serif';
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.fillText(ch, 64, 70);
  const t = new THREE.CanvasTexture(c);
  emojiTexCache[ch] = t;
  return t;
}
function emojiSprite(ch, size) {
  const s = new THREE.Sprite(new THREE.SpriteMaterial({
    map: emojiTexture(ch), transparent: true, depthWrite: false,
  }));
  s.scale.set(size, size, 1);
  return s;
}

// 粒子池
const particles = [];
function spawnParticle(ch, pos, vel, opts = {}) {
  const s = emojiSprite(ch, opts.size || 0.16);
  s.position.copy(pos);
  scene.add(s);
  particles.push({
    sprite: s, vel: vel.clone(),
    age: 0, life: opts.life || 1.4,
    gravity: opts.gravity ?? 0,
    spin: opts.spin || 0,
  });
}
function updateParticles(dt) {
  for (let i = particles.length - 1; i >= 0; i--) {
    const p = particles[i];
    p.age += dt;
    if (p.age >= p.life) {
      scene.remove(p.sprite);
      p.sprite.material.dispose();
      particles.splice(i, 1);
      continue;
    }
    p.vel.y -= p.gravity * dt;
    p.sprite.position.addScaledVector(p.vel, dt);
    p.sprite.material.rotation += p.spin * dt;
    p.sprite.material.opacity = 1 - Math.pow(p.age / p.life, 2);
  }
}

// ──────────────────────── 宠物加载与部件扫描 ────────────────────────
const petRoot = new THREE.Group();   // 水平转身(看鼠标)
const body = new THREE.Group();      // 俯仰/晃动/squash 都作用在这层
petRoot.add(body);
scene.add(petRoot);

let model = null;
let mixer = null;            // GLB 骨骼动画
let idleAction = null;       // GLB 的待机循环(睡觉定格用)
let loadSeq = 0;             // 切换竞态保护
let parts = { wings: [], tentacles: [], eyes: [] };
let curSpecies = '';
let mouthPos = new THREE.Vector3(0, 0.42, 0.4);
let animSet = null;          // 动画宠物(2D 活动槽)运行时:{players, canvas, ctx, tex, mesh, cur, dir}

function disposeModel(obj) {
  obj.traverse(n => {
    if (n.geometry) n.geometry.dispose();
    if (n.material) {
      (Array.isArray(n.material) ? n.material : [n.material]).forEach(m => {
        ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'aoMap',
         'emissiveMap', 'alphaMap'].forEach(k => { if (m[k]) m[k].dispose(); });
        m.dispose();
      });
    }
  });
}

// ──────────────────────── 动画宠物(2D 活动槽) ────────────────────────
// 用户按活动槽上传 GIF/视频/图片,自动抠掉纯色背景,按宠物状态切槽播放。
// 渲染:帧画进 canvas → CanvasTexture 贴在竖立平面上,挂进 body 组,
// 呼吸/跳跃/透明影子/粒子等既有机制全部复用。

const VIDEO_EXTS = ['mp4', 'webm', 'mov'];
const MAX_MEDIA_DIM = 512;          // 多帧/视频控制缓存大小
const MAX_STATIC_MEDIA_DIM = 1024;  // 单张照片保留 Retina 显示细节
const SLOT_CHAIN = {                // 槽位缺省回退链(最终回退 idle)
  idle:  ['idle'],
  walk:  ['walk', 'idle'],
  eat:   ['eat', 'happy', 'idle'],
  sleep: ['sleep', 'idle'],
  play:  ['play', 'happy', 'idle'],
  happy: ['happy', 'play', 'idle'],
};

// 边框取样找"背景色":边框已有透明 → 素材自带 alpha,不抠。
// GIF 调色板抖动会把纯色背景拆成几种相近色,所以三步走:
//   ① 众数桶当种子 → ② 收拢种子附近(色距<120)的内点,内点不够多说明背景花,不抠
//   ③ 内点均值当背景色,并按内点离散度自适应抠图容差(纯色收紧,抖动放宽)
function detectBg(img) {
  const d = img.data, w = img.width, h = img.height;
  const pts = [];
  const grab = (x, y) => { const i = (y * w + x) * 4; pts.push([d[i], d[i + 1], d[i + 2], d[i + 3]]); };
  const N = 28;
  for (let k = 0; k < N; k++) {
    const x = Math.round(k / (N - 1) * (w - 1)), y = Math.round(k / (N - 1) * (h - 1));
    grab(x, 0); grab(x, h - 1); grab(0, y); grab(w - 1, y);
  }
  const solid = pts.filter(p => p[3] > 200);
  if (solid.length < pts.length * 0.92) return null;
  const buckets = {};
  for (const p of solid) {
    const key = (p[0] >> 5) + ',' + (p[1] >> 5) + ',' + (p[2] >> 5);
    (buckets[key] = buckets[key] || []).push(p);
  }
  let seedPts = null;
  for (const k in buckets) if (!seedPts || buckets[k].length > seedPts.length) seedPts = buckets[k];
  if (!seedPts) return null;
  const mean = arr => {
    const n = arr.length;
    return { r: arr.reduce((s, p) => s + p[0], 0) / n,
             g: arr.reduce((s, p) => s + p[1], 0) / n,
             b: arr.reduce((s, p) => s + p[2], 0) / n };
  };
  const dist = (p, c) => Math.sqrt((p[0] - c.r) ** 2 + (p[1] - c.g) ** 2 + (p[2] - c.b) ** 2);
  const seed = mean(seedPts);
  const inliers = solid.filter(p => dist(p, seed) < 120);
  if (inliers.length < solid.length * 0.7) return null;   // 边框五颜六色,不是纯色背景
  const bg = mean(inliers);
  const ds = inliers.map(p => dist(p, bg)).sort((a, b) => a - b);
  const spread = ds[Math.floor(ds.length * 0.9)] || 0;    // 内点离散度(90 分位)
  const t0 = Math.min(110, Math.max(45, spread * 1.15 + 10));   // 全透阈值
  return { r: bg.r, g: bg.g, b: bg.b, t0, t1: t0 + 50 };
}

// 色距软阈值抠图:<t0 全透,t0~t1 渐变,边缘不生硬(阈值由 detectBg 自适应给出)
function keyInPlace(ctx, w, h, bg) {
  const img = ctx.getImageData(0, 0, w, h), d = img.data;
  const t0 = bg.t0 || 45, t1 = bg.t1 || t0 + 50;
  for (let i = 0; i < d.length; i += 4) {
    const dr = d[i] - bg.r, dg = d[i + 1] - bg.g, db = d[i + 2] - bg.b;
    const dist = Math.sqrt(dr * dr + dg * dg + db * db);
    if (dist < t1) {
      const a = dist < t0 ? 0 : (dist - t0) / (t1 - t0) * 255;
      if (a < d[i + 3]) d[i + 3] = a;
    }
  }
  ctx.putImageData(img, 0, 0);
}

// GIF/APNG/WebP/静图:ImageDecoder 逐帧解码,首帧探测背景色后全帧抠好缓存
async function loadSlotMedia(url) {
  // URL 上的 ?v=mtime 只用来让 Python→JS 的槽位表在"同名覆盖素材"时也有变化(触发热重载),
  // file:// 实际加载前要剥掉
  const fileUrl = url.split('?')[0];
  const ext = (fileUrl.split('.').pop() || '').toLowerCase();
  if (VIDEO_EXTS.includes(ext)) return loadVideoSlot(fileUrl);
  const buf = await (await fetch(fileUrl)).arrayBuffer();
  const mime = { gif: 'image/gif', png: 'image/png', apng: 'image/png',
                 webp: 'image/webp', jpg: 'image/jpeg', jpeg: 'image/jpeg' }[ext] || 'image/png';
  let raw = [];                     // [{bmp, dur(ms)}]
  if (typeof ImageDecoder !== 'undefined') {
    let dec = null;
    try {
      dec = new ImageDecoder({ data: buf, type: mime });
      await dec.tracks.ready;
      const n = Math.min(dec.tracks.selectedTrack.frameCount || 1, 150);
      for (let i = 0; i < n; i++) {
        const { image } = await dec.decode({ frameIndex: i });
        raw.push({ bmp: image, dur: Math.max(20, (image.duration || 100000) / 1000) });
      }
    } catch (e) {                   // 半截失败:已解出的 VideoFrame 持有原生内存,得手动关
      raw.forEach(f => f.bmp.close && f.bmp.close());
      raw = [];
    } finally {
      if (dec) try { dec.close(); } catch (e) { /* 忽略 */ }
    }
  }
  if (!raw.length) {                // 没有 ImageDecoder / 解码失败:退化成静态首帧
    const bmp = await createImageBitmap(new Blob([buf]));
    raw = [{ bmp, dur: 1000 }];
  }
  const sw = raw[0].bmp.displayWidth || raw[0].bmp.width;
  const sh = raw[0].bmp.displayHeight || raw[0].bmp.height;
  const maxDim = raw.length === 1 ? MAX_STATIC_MEDIA_DIM : MAX_MEDIA_DIM;
  const k = Math.min(1, maxDim / Math.max(sw, sh, 1));
  const w = Math.max(2, Math.round(sw * k)), h = Math.max(2, Math.round(sh * k));
  const work = document.createElement('canvas');
  work.width = w; work.height = h;
  const wg = work.getContext('2d', { willReadFrequently: true });
  wg.drawImage(raw[0].bmp, 0, 0, w, h);
  const bg = detectBg(wg.getImageData(0, 0, w, h));
  console.log(`[anim] ${ext} ${w}x${h} ${raw.length}帧 背景=` +
    (bg ? `rgb(${bg.r | 0},${bg.g | 0},${bg.b | 0})→抠透明(容差${bg.t0 | 0})` : '自带透明/花背景,不抠'));
  const frames = raw.map(f => {
    wg.clearRect(0, 0, w, h);
    wg.drawImage(f.bmp, 0, 0, w, h);
    if (bg) keyInPlace(wg, w, h, bg);
    const c = document.createElement('canvas');
    c.width = w; c.height = h;
    c.getContext('2d').drawImage(work, 0, 0);
    if (f.bmp.close) f.bmp.close();
    return { img: c, dur: f.dur };
  });
  return { kind: 'frames', frames, w, h, t: 0, idx: 0 };
}

// 视频槽:<video> 循环播放,每帧画进离屏 canvas 实时抠背景(色用首帧探测的)
function loadVideoSlot(url) {
  return new Promise((resolve, reject) => {
    const v = document.createElement('video');
    v.muted = true; v.loop = true; v.playsInline = true; v.preload = 'auto';
    v.addEventListener('error', () => reject(new Error('视频解码失败(换 GIF/WebM 试试)')), { once: true });
    v.addEventListener('loadeddata', () => {
      const k = Math.min(1, MAX_MEDIA_DIM / Math.max(v.videoWidth, v.videoHeight, 1));
      const w = Math.max(2, Math.round(v.videoWidth * k));
      const h = Math.max(2, Math.round(v.videoHeight * k));
      const c = document.createElement('canvas');
      c.width = w; c.height = h;
      const g = c.getContext('2d', { willReadFrequently: true });
      g.drawImage(v, 0, 0, w, h);
      let bg = null;
      try { bg = detectBg(g.getImageData(0, 0, w, h)); } catch (e) { /* 忽略 */ }
      console.log(`[anim] video ${w}x${h} 背景=` +
        (bg ? `rgb(${bg.r | 0},${bg.g | 0},${bg.b | 0})→逐帧抠` : '不抠'));
      resolve({ kind: 'video', el: v, canvas: c, ctx: g, w, h, bg });
    }, { once: true });
    v.src = url;
  });
}

async function loadAnimSet(cfg) {
  const players = {};
  await Promise.all(Object.entries(cfg.slots || {}).map(async ([slot, url]) => {
    try { players[slot] = await loadSlotMedia(url); }
    catch (e) {
      console.warn('[anim] 槽位加载失败:', slot, e.message || e);
      // 经桥冒泡告诉用户(典型:H.264 mp4 没解码器),否则只有看控制台才知道
      try { if (bridgeApp && bridgeApp.animSlotFailed) bridgeApp.animSlotFailed(slot, e.message || '解码失败'); }
      catch (e2) { /* 桥未就绪 */ }
    }
  }));
  const first = players.idle || players[Object.keys(players)[0]];
  return { players, aspect: first ? first.w / first.h : 1 };
}

function disposeAnimSet() {
  if (!animSet) return;
  for (const k in animSet.players) {
    const p = animSet.players[k];
    if (p.kind === 'video') { p.el.pause(); p.el.removeAttribute('src'); p.el.load(); }
  }
  if (animSet.tex) animSet.tex.dispose();
  animSet = null;
}

function buildAnimPlane(set, cfg) {
  disposeAnimSet();
  if (mixer) { mixer.stopAllAction(); mixer = null; idleAction = null; }
  const a = set.aspect || 1;
  // 画布跟随已解码素材的尺寸,混用照片和动画时也保留照片清晰度。
  const maxDim = Math.max(MAX_MEDIA_DIM, ...Object.values(set.players).map(p => Math.max(p.w, p.h)));
  const c = document.createElement('canvas');
  c.width = a >= 1 ? maxDim : Math.max(64, Math.round(maxDim * a));
  c.height = a >= 1 ? Math.max(64, Math.round(maxDim / a)) : maxDim;
  const ctx = c.getContext('2d');
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  let ph = cfg.h || 0.95, pw = ph * a;
  if (pw > 1.05) { ph *= 1.05 / pw; pw = 1.05; }   // 横幅素材整体缩一点,别超出画布
  const mat = new THREE.MeshBasicMaterial({ map: tex, transparent: true, side: THREE.DoubleSide });
  mat.toneMapped = false;           // 2D 素材保持原色,别被 ACES 调色
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(pw, ph), mat);
  mesh.position.y = ph / 2;         // 脚贴地
  const wrap = new THREE.Group();
  wrap.add(mesh);
  wrap.userData.isAnim = true;
  wrap.userData.finalSize = new THREE.Vector3(pw, ph, 0.1);
  animSet = { players: set.players, canvas: c, ctx, tex, mesh, cur: null, dir: 1, phDrawn: false };
  return wrap;
}

// 一个槽都没传:画上传引导占位,宠物位置直接告诉用户下一步做什么
function drawPlaceholder(g, w, h) {
  g.clearRect(0, 0, w, h);
  g.fillStyle = 'rgba(24,28,38,0.88)';
  g.beginPath();
  g.roundRect(w * 0.06, h * 0.16, w * 0.88, h * 0.68, 26);
  g.fill();
  g.textAlign = 'center';
  g.textBaseline = 'middle';
  g.font = Math.round(h * 0.2) + 'px sans-serif';
  g.fillText('🎬', w / 2, h * 0.38);
  g.fillStyle = '#ECEEF2';
  g.font = 'bold ' + Math.round(h * 0.062) + 'px sans-serif';
  g.fillText('右键我 → 我的模型 → 🎬', w / 2, h * 0.58);
  g.fillText('上传「待机」等动作动画', w / 2, h * 0.68);
}

// 宠物状态 → 想播的槽
function desiredSlot() {
  const tr = st.transient;
  if (tr) {
    if (tr.type === 'eat') return 'eat';
    if (tr.type === 'play') return 'play';
    if (tr.type === 'stroke' || tr.type === 'celebrate' || tr.type === 'levelup') return 'happy';
  }
  if (st.asleep) return 'sleep';
  if (st.walk.on) return 'walk';
  if (st.mode === 'happy' || st.mode === 'attention') return 'happy';
  return 'idle';
}

function updateAnim(dt) {
  if (!animSet) return;
  const chain = SLOT_CHAIN[desiredSlot()] || ['idle'];
  let slot = null;
  for (const s of chain) if (animSet.players[s]) { slot = s; break; }
  if (!slot) slot = Object.keys(animSet.players)[0] || null;   // 连 idle 都没传:有啥播啥
  if (!slot) {          // 一个槽都没传:画上传引导占位(此时不可能有在播的视频)
    if (!animSet.phDrawn) {
      animSet.phDrawn = true;
      drawPlaceholder(animSet.ctx, animSet.canvas.width, animSet.canvas.height);
      animSet.tex.needsUpdate = true;
    }
    return;
  }
  const p = animSet.players[slot];
  if (animSet.cur !== slot) {       // 切槽:暂停旧视频,新槽从头播
    const old = animSet.players[animSet.cur];
    if (old && old.kind === 'video') old.el.pause();
    if (p.kind === 'video') { try { p.el.currentTime = 0; p.el.play(); } catch (e) { /* 忽略 */ } }
    else { p.t = 0; p.idx = 0; }
    animSet.cur = slot;
  }
  let src = null;
  if (p.kind === 'frames') {
    if (p.frames.length > 1) {
      p.t += dt * 1000 * (st.asleep ? 0.5 : 1);   // 睡觉动画放慢
      let guard = 0;
      while (p.t >= p.frames[p.idx].dur && guard++ < 400) {
        p.t -= p.frames[p.idx].dur;
        p.idx = (p.idx + 1) % p.frames.length;
      }
    }
    src = p.frames[p.idx].img;
  } else if (p.el.readyState >= 2) {
    p.ctx.drawImage(p.el, 0, 0, p.w, p.h);
    if (p.bg) keyInPlace(p.ctx, p.w, p.h, p.bg);
    src = p.canvas;
  }
  if (!src) return;
  const g = animSet.ctx, cw = animSet.canvas.width, ch = animSet.canvas.height;
  g.clearRect(0, 0, cw, ch);
  const k = Math.min(cw / p.w, ch / p.h);
  const dw = p.w * k, dh = p.h * k;
  g.drawImage(src, (cw - dw) / 2, ch - dh, dw, dh);   // 底对齐,不同槽素材脚都贴地
  animSet.tex.needsUpdate = true;
  if (st.walk.on) animSet.dir = st.walk.dir || 1;     // 走路方向翻转,停下保持最后朝向
  animSet.mesh.scale.x = animSet.dir < 0 ? -1 : 1;
}

function buildProcedural(species, cfg) {
  const m = BUILDERS[species](THREE, cfg.color);
  // 归一化:身高缩放到 cfg.h,脚底贴 y=0,水平居中
  const box = new THREE.Box3().setFromObject(m);
  const size = box.getSize(new THREE.Vector3());
  const scale = Math.min(cfg.h / Math.max(size.y, 0.01), 0.92 / Math.max(size.x, 0.01));
  m.scale.setScalar(scale);
  const box2 = new THREE.Box3().setFromObject(m);
  const center = box2.getCenter(new THREE.Vector3());
  m.position.x -= center.x;
  m.position.z -= center.z;
  m.position.y -= box2.min.y + (cfg.float ? -0.07 : 0);
  m.userData.partScale = scale;
  return m;
}

// 模型的真实包围盒:绑定姿态的 bbox 不可信(猫尾伸直 z 跨 70 单位),
// 按当前动画姿态采样顶点;getVertexPosition 同时覆盖蒙皮和 morph(鹦鹉无骨骼)
function skinnedBox(root) {
  const box = new THREE.Box3();
  const v = new THREE.Vector3();
  root.updateMatrixWorld(true);
  root.traverse(n => {
    if (!n.isMesh || !n.geometry.attributes.position) return;
    const count = n.geometry.attributes.position.count;
    const stride = Math.max(1, Math.floor(count / 800));
    for (let i = 0; i < count; i += stride) {
      n.getVertexPosition(i, v);
      v.applyMatrix4(n.matrixWorld);
      box.expandByPoint(v);
    }
  });
  if (box.isEmpty()) box.setFromObject(root);
  return box;
}

function buildGlbModel(gltf, cfg) {
  const wrap = new THREE.Group();
  const root = gltf.scene;
  wrap.add(root);

  // 待机动画整段循环——不切片,切片接缝会闪;多段时按 cfg.idleClip 名字挑
  if (mixer) mixer.stopAllAction();   // GLB→GLB 切换:先停旧 mixer,否则旧 AnimationMixer 泄漏
  mixer = new THREE.AnimationMixer(root);
  idleAction = null;
  if (gltf.animations.length) {
    const clip = (cfg.idleClip &&
                  gltf.animations.find(a => a.name === cfg.idleClip)) ||
                 gltf.animations[0];
    idleAction = mixer.clipAction(clip);
    idleAction.play();
    mixer.update(0.05);   // 推进到真实姿态再量包围盒
  }

  root.traverse(n => {
    if (!n.isMesh) return;
    // 毛发壳是半透明外扩层:在透明窗口叠到浅色背景上会糊出一圈白影。
    // 身体网格自带完整贴图(花色/眼睛/胡须都在),直接隐藏毛壳 → 浅色背景零光晕。
    if (/fur/i.test(n.name)) { n.visible = false; return; }
    (Array.isArray(n.material) ? n.material : [n.material]).forEach(mt => {
      mt.envMapIntensity = 1.25;          // PBR 材质吃环境反射,弥补压暗的灯
    });
  });

  // 防"公转"的关键:模型根节点自带 ~30 单位枢轴偏移(Sketchfab_model t.z=-30.7),
  // 直接在外层转就是绕大圆。量蒙皮后的实际包围盒,把内容中心平移回 wrapper 原点
  const box = skinnedBox(root);
  const size = box.getSize(new THREE.Vector3());
  const center = box.getCenter(new THREE.Vector3());
  root.position.x -= center.x;
  root.position.y -= box.min.y;
  root.position.z -= center.z;
  const s = Math.min(cfg.h / Math.max(size.y, 1e-6), 0.92 / Math.max(size.x, 1e-6));
  wrap.scale.setScalar(s);
  wrap.rotation.y = cfg.yaw || 0;   // 基础朝向:把模型自带朝向转正对相机(用户可调,见 rotateModel)
  wrap.userData.isGlb = true;
  wrap.userData.finalSize = size.clone().multiplyScalar(s);
  return wrap;
}

function finalizeModel(newModel, cfg, speciesKey) {
  newModel.userData.speciesKey = speciesKey || 'cat';  // 首帧回报要认"真宠物"
  framesRendered = 0;    // 换模型后重新数帧:渲满 2 帧新模型才算首帧就绪
  // 切走动画宠物时释放它的视频/贴图(切到新动画宠物时 buildAnimPlane 已自清)
  if (!newModel.userData.isAnim) disposeAnimSet();
  // 防残影:清掉 body 里所有旧模型(切换竞态/上传时序可能留下不止一个)
  while (body.children.length) {
    const c = body.children[0];
    body.remove(c);
    disposeModel(c);
  }
  if (!newModel.userData.isGlb && mixer) { mixer.stopAllAction(); mixer = null; idleAction = null; }
  model = newModel;
  body.add(model);

  // 部件扫描:命名的翅膀/触手 + 推断的"眼睛"(小尺寸 MeshBasicMaterial);GLB 跳过
  parts = { wings: [], tentacles: [], eyes: [] };
  if (!newModel.userData.isGlb) {
    const scale = newModel.userData.partScale || 1;
    model.traverse(n => {
      if (!n.isMesh) return;
      if (/^wing_/.test(n.name)) { parts.wings.push({ m: n, z0: n.rotation.z }); return; }
      if (/^tentacle_/.test(n.name)) { parts.tentacles.push({ m: n, x0: n.rotation.x }); return; }
      if (n.material && n.material.isMeshBasicMaterial &&
          (n.geometry.type === 'SphereGeometry' || n.geometry.type === 'BoxGeometry')) {
        n.geometry.computeBoundingSphere();
        const r = (n.geometry.boundingSphere ? n.geometry.boundingSphere.radius : 1) * scale;
        if (r < 0.13) parts.eyes.push({ m: n, sy: n.scale.y });
      }
    });
  }

  // 嘴(喂食落点)与影子尺寸
  let s3;
  if (newModel.userData.isAnim) {
    s3 = newModel.userData.finalSize;
    mouthPos.set(0, s3.y * 0.55, 0.12);   // 平面宠物:嘴按半身高估,食物飘在面前
  } else if (newModel.userData.isGlb) {
    s3 = newModel.userData.finalSize;
    mouthPos.set(0, s3.y * 0.62, s3.z * 0.38);
  } else {
    const b3 = new THREE.Box3().setFromObject(model);
    s3 = b3.getSize(new THREE.Vector3());
    mouthPos.set(0, b3.min.y + s3.y * 0.55, s3.z * 0.55);
  }
  shadowSprite.userData.bx = Math.max(0.55, s3.x * 1.25);
  shadowSprite.userData.by = Math.max(0.18, s3.x * 0.4);

  maybeCaptureThumb();   // 用户模型没缩略图就拍一张
}

function loadSpecies(species) {
  if (!SPECIES_CFG[species]) species = 'cat';
  if (species === curSpecies) return;
  curSpecies = species;
  const cfg = SPECIES_CFG[species];
  const seq = ++loadSeq;
  if (cfg.type === 'anim') {
    loadAnimSet(cfg)
      .then(set => { if (seq === loadSeq) finalizeModel(buildAnimPlane(set, cfg), cfg, species); })
      .catch(err => {
        console.error('[anim] 动画宠物加载失败,退回程序化小猫:', err);
        if (seq === loadSeq) finalizeModel(buildProcedural('cat', SPECIES_CFG.cat), SPECIES_CFG.cat, 'cat');
      });
    return;
  }
  if (cfg.glb) {
    new GLTFLoader().loadAsync(cfg.glb)
      .then(gltf => { if (seq === loadSeq) finalizeModel(buildGlbModel(gltf, cfg), cfg, species); })
      .catch(err => {
        console.error('GLB 加载失败,退回程序化小猫:', err);
        if (seq === loadSeq) finalizeModel(buildProcedural('cat', SPECIES_CFG.cat), SPECIES_CFG.cat, 'cat');
      });
  } else {
    if (mixer) { mixer.stopAllAction(); mixer = null; }
    finalizeModel(buildProcedural(species, cfg), cfg, species);
  }
}

// ──────────────────────── 动画状态 ────────────────────────
const st = {
  mode: 'idle',          // idle/working/attention/sleep/hungry/sad/tired/happy
  asleep: false,
  look: { x: 0, y: 0 },      // 目标(归一化光标)
  lookCur: { x: 0, y: 0 },   // 平滑后
  lastCursorAt: 0,           // 光标最近一次动
  wanderAt: 2,               // 下一次随机看别处
  blinkAt: 2.5,              // 下一次眨眼
  blinkT: -1,                // 眨眼进行中的计时
  hopAt: 4,                  // happy 模式偶尔跳一下
  flapT: -1,                 // 翅膀扑扇剩余时间
  zzzAt: 0,
  nodAt: 1.5,                // working 点头
  nodT: -1,
  transient: null,           // {type, t, dur, data, sprite}
  thought: null,             // working 时的 💭
  walk: { on: false, dir: 1 },  // 桌面遛弯(Python 在移动窗口,这里只管表演)
};

function setMode(m, asleep) {
  st.mode = m;
  st.asleep = !!asleep;
  if (st.thought && m !== 'working') {
    scene.remove(st.thought); st.thought = null;
  }
}

function startTransient(type, data = {}) {
  endTransient();
  const durs = {
    eat: 2.8, stroke: 1.5, play: 3.0, celebrate: 2.4,
    shake: 0.8, wake: 0.9, levelup: 1.8, yawn: 1.2,
  };
  const tr = { type, t: 0, dur: durs[type] || 1.5, data, sprite: null, fired: {} };
  if (type === 'eat') {
    tr.sprite = emojiSprite(FOOD_EMOJI[data.food] || '🍖', 0.3);
    tr.sprite.position.set(0.05, 1.15, 0.75);
    scene.add(tr.sprite);
  } else if (type === 'play') {
    tr.sprite = emojiSprite('🧶', 0.3);
    tr.sprite.position.set(-0.85, 0.95, 0.35);
    tr.vel = new THREE.Vector3(0.62, 0.25, 0);
    scene.add(tr.sprite);
  }
  if (type === 'celebrate' || type === 'levelup') st.flapT = 1.6;
  st.transient = tr;
}
function endTransient() {
  const tr = st.transient;
  if (!tr) return;
  if (tr.sprite) { scene.remove(tr.sprite); tr.sprite.material.dispose(); }
  st.transient = null;
}
function fireOnce(tr, key, fn) {
  if (!tr.fired[key]) { tr.fired[key] = true; fn(); }
}

// 各 transient 的姿态时间线;返回 {pitch, roll, yaw, hop, squash}
function updateTransient(dt) {
  const tr = st.transient;
  const out = { pitch: 0, roll: 0, yaw: 0, hop: 0, squash: 0 };
  if (!tr) return out;
  tr.t += dt;
  const p = Math.min(tr.t / tr.dur, 1);

  if (tr.type === 'eat') {
    // 食物飞到嘴边 → 三口吃掉 → 满足
    if (p < 0.22) {
      const k = p / 0.22;
      tr.sprite.position.lerpVectors(
        new THREE.Vector3(0.05, 1.15, 0.75), mouthPos, 1 - (1 - k) * (1 - k));
    } else {
      tr.sprite.position.copy(mouthPos);
      out.pitch = 0.16;                       // 低头凑近
      const chomp = Math.sin((p - 0.22) / 0.78 * Math.PI * 3);
      out.squash = -0.06 * Math.max(0, chomp);
      [0.42, 0.62, 0.82].forEach((cp, i) => {
        if (p >= cp) fireOnce(tr, 'bite' + i, () => {
          tr.sprite.scale.multiplyScalar(0.62);
          spawnParticle('✨', mouthPos.clone().add(new THREE.Vector3(0.1, 0.05, 0.1)),
            new THREE.Vector3((Math.random() - 0.5) * 0.5, 0.4, 0.2), { size: 0.1, life: 0.7 });
        });
      });
      if (p >= 0.92) fireOnce(tr, 'done', () => {
        tr.sprite.visible = false;
        spawnParticle('😋', mouthPos.clone().add(new THREE.Vector3(0, 0.25, 0.1)),
          new THREE.Vector3(0, 0.35, 0), { size: 0.2, life: 1.1 });
        spawnParticle('❤️', mouthPos.clone().add(new THREE.Vector3(0.18, 0.3, 0)),
          new THREE.Vector3(0.1, 0.45, 0), { size: 0.13, life: 1.3 });
      });
    }
  } else if (tr.type === 'stroke') {
    // 被摸:左右蹭 + 冒爱心
    out.roll = Math.sin(p * Math.PI * 3) * 0.13 * (1 - p);
    out.squash = -0.04 * Math.sin(p * Math.PI);
    [0.08, 0.34, 0.6].forEach((cp, i) => {
      if (p >= cp) fireOnce(tr, 'h' + i, () =>
        spawnParticle('❤️', new THREE.Vector3((Math.random() - 0.5) * 0.4, 0.85, 0.3),
          new THREE.Vector3((Math.random() - 0.5) * 0.2, 0.5, 0), { size: 0.15, life: 1.4 }));
    });
  } else if (tr.type === 'play') {
    // 毛线球弹跳,宠物追着跳
    if (tr.sprite.visible) {
      tr.vel.y -= 2.6 * dt;
      tr.sprite.position.addScaledVector(tr.vel, dt);
      if (tr.sprite.position.y < 0.16 && tr.vel.y < 0) {
        tr.vel.y *= -0.62;
        tr.vel.x *= 0.85;
        spawnParticle('✨', tr.sprite.position.clone(),
          new THREE.Vector3(0, 0.3, 0), { size: 0.09, life: 0.5 });
      }
      if (p > 0.85) tr.sprite.material.opacity = (1 - p) / 0.15;
      out.yaw = THREE.MathUtils.clamp(tr.sprite.position.x * 0.8, -0.6, 0.6);
    }
    const hop = Math.abs(Math.sin(p * Math.PI * 3));
    out.hop = hop * 0.14;
    if (p >= 0.97) fireOnce(tr, 'end', () =>
      spawnParticle('😆', new THREE.Vector3(0, 1.0, 0.2),
        new THREE.Vector3(0, 0.3, 0), { size: 0.18, life: 1 }));
  } else if (tr.type === 'celebrate') {
    // 干完活/庆祝:两连跳 + 转圈 + 彩带
    const hop = Math.abs(Math.sin(p * Math.PI * 2));
    out.hop = hop * 0.24;
    out.yaw = p < 0.5 ? p * 2 * Math.PI * 2 : 0;  // 第一跳转一圈
    fireOnce(tr, 'confetti', () => {
      for (let i = 0; i < 9; i++) {
        spawnParticle(['🎉', '✨', '⭐'][i % 3],
          new THREE.Vector3((Math.random() - 0.5) * 0.5, 0.9 + Math.random() * 0.3, 0.2),
          new THREE.Vector3((Math.random() - 0.5) * 1.1, 0.7 + Math.random() * 0.5, 0),
          { size: 0.13, life: 1.6, gravity: 1.2, spin: (Math.random() - 0.5) * 4 });
      }
    });
  } else if (tr.type === 'levelup') {
    out.hop = Math.abs(Math.sin(p * Math.PI)) * 0.2;
    fireOnce(tr, 'stars', () => {
      for (let i = 0; i < 8; i++) {
        const a = i / 8 * Math.PI * 2;
        spawnParticle('⭐', new THREE.Vector3(0, 0.5, 0.2),
          new THREE.Vector3(Math.cos(a) * 0.7, 0.5 + Math.sin(a) * 0.35, 0),
          { size: 0.14, life: 1.5, gravity: 0.6 });
      }
      spawnParticle('🆙', new THREE.Vector3(0, 1.1, 0.2),
        new THREE.Vector3(0, 0.3, 0), { size: 0.22, life: 1.6 });
    });
  } else if (tr.type === 'shake') {
    out.yaw = Math.sin(p * Math.PI * 4) * 0.3 * (1 - p);
    fireOnce(tr, 'puff', () =>
      spawnParticle('💢', new THREE.Vector3(0.3, 0.95, 0.2),
        new THREE.Vector3(0.1, 0.3, 0), { size: 0.16, life: 1 }));
  } else if (tr.type === 'wake' || tr.type === 'yawn') {
    out.squash = Math.sin(p * Math.PI) * 0.14;  // 伸懒腰拉长
  }

  if (p >= 1) endTransient();
  return out;
}

// ──────────────────────── 主循环 ────────────────────────
const clock = new THREE.Clock();
let tGlobal = 0;

function tick() {
  requestAnimationFrame(tick);
  const dt = Math.min(clock.getDelta(), 0.1);
  tGlobal += dt;
  if (!model) {  // GLB 还在加载:藏影子,只渲染粒子
    shadowSprite.material.opacity = 0;
    updateParticles(dt);
    renderer.render(scene, camera);
    return;
  }

  const cfg = SPECIES_CFG[curSpecies] || {};
  const lowEnergyMode = st.mode === 'hungry' || st.mode === 'sad' || st.mode === 'tired';
  const paceK = st.asleep ? 0.35 : lowEnergyMode ? 0.7 : 1;

  // GLB 骨骼动画(睡觉/低落时放慢);睡觉时定格在"闭眼"那一帧
  if (mixer) {
    const sleepT = cfg.sleepPoseT;
    if (st.asleep && idleAction && sleepT !== undefined) {
      if (!st.glbSleepSnap) {
        st.glbSleepSnap = true;
        idleAction.paused = true;
        idleAction.time = sleepT;
      }
    } else if (st.glbSleepSnap) {
      st.glbSleepSnap = false;
      if (idleAction) idleAction.paused = false;
    }
    mixer.update(dt * (st.asleep ? 0.3 : paceK));
  }

  // —— 视线:光标安静太久就自己随便看看
  if (!st.asleep) {
    if (tGlobal - st.lastCursorAt > 5 && tGlobal > st.wanderAt) {
      st.look.x = (Math.random() - 0.5) * 1.4;
      st.look.y = (Math.random() - 0.5) * 0.5;
      st.wanderAt = tGlobal + 2.5 + Math.random() * 5;
    }
  } else { st.look.x = 0; st.look.y = 0.3; }
  const lookEase = 1 - Math.exp(-dt * 5.5);
  st.lookCur.x += (st.look.x - st.lookCur.x) * lookEase;
  st.lookCur.y += (st.look.y - st.lookCur.y) * lookEase;

  // —— transient 时间线
  const tr = updateTransient(dt);

  // —— 模式基础姿态
  let basePitch = 0, hopExtra = 0;
  if (st.asleep) basePitch = 0.1;
  else if (st.mode === 'working') {
    basePitch = 0.07;
    if (tGlobal > st.nodAt) { st.nodT = 0; st.nodAt = tGlobal + 2.2 + Math.random() * 2.5; }
    if (st.nodT >= 0) {
      st.nodT += dt;
      basePitch += Math.sin(Math.min(st.nodT / 0.5, 1) * Math.PI) * 0.07;
      if (st.nodT > 0.5) st.nodT = -1;
    }
  } else if (lowEnergyMode) basePitch = 0.12;
  else if (st.mode === 'attention' && !st.transient) {
    const ph = tGlobal % 3.2;
    if (ph < 0.55) hopExtra = Math.abs(Math.sin(ph / 0.55 * Math.PI * 2)) * 0.07;
  } else if (st.mode === 'happy' && !st.transient && tGlobal > st.hopAt) {
    st.hopAt = tGlobal + 3.5 + Math.random() * 4;
    st.flapT = 0.9;
  }

  // —— 遛弯:动画宠物靠"走路"槽 + 翻转表演,3D/程序化宠物给点转向和颠簸的行走感
  let walkYaw = 0, walkBob = 0;
  if (st.walk.on && !st.asleep) {
    if (model.userData.isAnim) walkBob = Math.abs(Math.sin(tGlobal * 7)) * 0.02;
    else { walkYaw = st.walk.dir * 0.45; walkBob = Math.abs(Math.sin(tGlobal * 8)) * 0.04; }
  }

  // —— 呼吸 + squash;有内嵌动画的 GLB 自带呼吸,程序化只补一点点,
  // 无动画的 GLB(如自定义狗)走全程序化呼吸(同 buddy)
  const glbK = (model.userData.isGlb && idleAction) ? 0.4 : 1;
  const breathRate = st.asleep ? 1.6 : 3.1 * paceK;
  const breathAmp = (st.asleep ? 0.045 : 0.025) * glbK;
  const breath = Math.sin(tGlobal * breathRate) * breathAmp;
  const squash = tr.squash + (st.asleep ? -0.12 : 0);
  body.scale.set(1 - breath * 0.6 - squash * 0.5, 1 + breath + squash, 1 - breath * 0.6 - squash * 0.5);

  // —— 姿态合成(平面宠物大角度转身会露馅,视线只给一点点晃动)
  petRoot.rotation.y = st.lookCur.x * (model.userData.isAnim ? 0.1 : 0.55) + tr.yaw + walkYaw;
  body.rotation.x = basePitch + st.lookCur.y * 0.22 + tr.pitch;
  body.rotation.z = tr.roll;

  // —— 漂浮 / 跳跃
  const floatY = cfg.float ? Math.sin(tGlobal * 1.3) * 0.035 + 0.05 : 0;
  const hop = tr.hop + hopExtra + walkBob;
  body.position.y = floatY + hop;
  shadowSprite.material.opacity = 0.55 - (floatY + hop) * 0.9;
  const shSc = 1 - (floatY + hop) * 0.5;
  shadowSprite.scale.set((shadowSprite.userData.bx || 0.9) * shSc,
                         (shadowSprite.userData.by || 0.28) * shSc, 1);

  // —— 眨眼(睡着时常闭)
  if (st.asleep) {
    parts.eyes.forEach(e => { e.m.scale.y = e.sy * 0.12; });
  } else {
    if (tGlobal > st.blinkAt) { st.blinkT = 0; st.blinkAt = tGlobal + 2.2 + Math.random() * 3.4; }
    if (st.blinkT >= 0) {
      st.blinkT += dt;
      const k = st.blinkT < 0.11 ? 0.12 : 1;
      parts.eyes.forEach(e => { e.m.scale.y = e.sy * k; });
      if (st.blinkT > 0.22) st.blinkT = -1;
    }
  }

  // —— 翅膀 / 触手
  if (st.flapT > 0) {
    st.flapT -= dt;
    const f = Math.sin(tGlobal * 26) * 0.5;
    parts.wings.forEach((w, i) => { w.m.rotation.z = w.z0 + (i === 0 ? -f : f); });
  } else {
    parts.wings.forEach(w => { w.m.rotation.z += (w.z0 - w.m.rotation.z) * dt * 8; });
  }
  parts.tentacles.forEach((tn, i) => {
    tn.m.rotation.x = tn.x0 + Math.sin(tGlobal * 1.8 * paceK + i * 0.9) * 0.1;
  });

  // —— 睡觉 zzz / 工作 💭
  if (st.asleep && tGlobal > st.zzzAt) {
    st.zzzAt = tGlobal + 2.3;
    spawnParticle('💤', new THREE.Vector3(0.32, 0.75, 0.15),
      new THREE.Vector3(0.12, 0.28, 0), { size: 0.16, life: 2.2 });
  }
  if (st.mode === 'working' && !st.asleep) {
    if (!st.thought) {
      st.thought = emojiSprite('⚙️', 0.17);
      scene.add(st.thought);
    }
    // 放头部左上(右上被角标占了);y 别超过 ~1.05,画布顶边在世界 y≈1.2 会裁掉
    st.thought.position.set(-0.40, 1.0 + Math.sin(tGlobal * 2.2) * 0.03, 0.1);
    st.thought.material.rotation += dt * 1.6;   // 慢转的齿轮 = 正在干活
  }

  // —— 相机慢漂移(持续视差,即使鼠标不动也有 3D 暗示)
  camera.position.x = CAM_BASE.x + Math.sin(tGlobal * 0.16) * 0.1;
  camera.position.y = CAM_BASE.y + Math.sin(tGlobal * 0.11) * 0.04;
  camera.lookAt(0, 0.46, 0);

  // —— 动画宠物:按状态挑活动槽,推帧 + 抠背景 + 翻转
  if (model.userData.isAnim) updateAnim(dt);

  updateParticles(dt);
  renderer.render(scene, camera);

  // —— 首帧回报:真宠物(Python 要的那个物种)上场后渲满 2 帧,才告诉 Python
  // "新表面可以接管了"。后备猫/半成品页面不算数 —— 否则双缓冲会提前切到
  // 还没加载完的表面,恰逢锁屏/解锁时被系统拍进窗口快照,就是白影的定妆照
  if (!firstFrameSent && bridgeApp && model && wantSpecies
      && model.userData.speciesKey === wantSpecies && ++framesRendered >= 2) {
    firstFrameSent = true;
    try { bridgeApp.webFirstFrame(VID); } catch (e) { /* 桥未就绪 */ }
  }
}

// ──────────────────────── 缩略图渲染 ────────────────────────
let bridgeApp = null;        // QWebChannel 暴露的 petApp
let firstFrameSent = false;  // 双缓冲切换:首帧只报一次
let framesRendered = 0;
let wantSpecies = null;      // Python 桥下发的目标物种;真宠物渲出来之前不报 firstFrame
const userThumbs = {};       // key -> 是否已有缩略图
const userIconMode = {};     // key -> 'auto'(截图) | 'emoji'(用户选了 emoji)

// 把当前模型渲染成 128px PNG,回传 Python 落地
function captureThumbnail(key) {
  if (!bridgeApp || !model || curSpecies !== key) return;
  const S = 128;
  const rt = new THREE.WebGLRenderTarget(S, S,
    { minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter });
  const fs = model.userData.finalSize || new THREE.Vector3(0.8, 0.9, 0.8);
  const cy = ((model.userData.isGlb || model.userData.isAnim) ? fs.y : 0.5) * 0.52;
  const dist = Math.max(fs.x, fs.y) * 1.9 + 0.45;
  const cam = new THREE.PerspectiveCamera(40, 1, 0.01, 50);
  cam.position.set(0, cy + 0.06, dist);
  cam.lookAt(0, cy, 0);
  // 取景时藏影子、摆正 3/4 侧(平面宠物正对拍,斜了会变薄)
  const shVis = shadowSprite.visible, ry = petRoot.rotation.y, bx = body.rotation.x;
  shadowSprite.visible = false;
  petRoot.rotation.y = model.userData.isAnim ? 0 : -0.35;
  body.rotation.x = 0;
  renderer.setRenderTarget(rt); renderer.clear(); renderer.render(scene, cam);
  renderer.setRenderTarget(null);
  shadowSprite.visible = shVis; petRoot.rotation.y = ry; body.rotation.x = bx;
  const buf = new Uint8Array(S * S * 4);
  renderer.readRenderTargetPixels(rt, 0, 0, S, S, buf);
  rt.dispose();
  const cv = document.createElement('canvas'); cv.width = cv.height = S;
  const ctx = cv.getContext('2d');
  const img = ctx.createImageData(S, S);
  for (let y = 0; y < S; y++) {              // WebGL 自下而上,翻转 Y
    const s = (S - 1 - y) * S * 4;
    img.data.set(buf.subarray(s, s + S * 4), y * S * 4);
  }
  ctx.putImageData(img, 0, 0);
  try { bridgeApp.saveThumbnail(key, cv.toDataURL('image/png')); userThumbs[key] = true; }
  catch (e) { /* 桥未就绪 */ }
}

// 模型加载完后,用户模型/动画宠物/我的狗若还没缩略图、且没选 emoji 当图标,就自动拍一张
function maybeCaptureThumb() {
  const k = curSpecies;
  if ((k.startsWith('user_') || k.startsWith('anim_') || k === 'realdog')
      && !userThumbs[k] && userIconMode[k] !== 'emoji') {
    setTimeout(() => captureThumbnail(k), 700);
  }
}

// ──────────────────────── 与 Python 的桥 ────────────────────────
let pendingSpecies = null;   // 用户形象还没注册时先记下,注册后再加载

// 用户上传的模型:运行时注册成 SPECIES_CFG[key]={glb: url} 或 {type:'anim', slots:{...}}
function registerUserModels(json) {
  let arr;
  try { arr = JSON.parse(json); } catch (e) { return; }
  for (const m of arr) {
    if (!m.key) continue;
    if (m.type === 'anim') {
      const prev = SPECIES_CFG[m.key];
      const slotsJson = JSON.stringify(m.slots || {});
      SPECIES_CFG[m.key] = { type: 'anim', h: 0.95, slots: m.slots || {}, slotsJson };
      userThumbs[m.key] = !!m.thumb;
      userIconMode[m.key] = m.iconMode || 'auto';
      if (m.key === curSpecies && (!prev || prev.slotsJson !== slotsJson)) {
        console.log('[anim] 槽位变化,热重载', m.key);
        curSpecies = '';               // 破掉去重,强制重载当前形象
        loadSpecies(m.key);
      }
      continue;
    }
    if (!m.url) continue;
    if (SPECIES_CFG[m.key]) SPECIES_CFG[m.key].glb = m.url;
    else SPECIES_CFG[m.key] = { color: 0xC9A063, h: 0.85, glb: m.url };
    SPECIES_CFG[m.key].yaw = m.yaw || 0;   // 用户存的朝向
    userThumbs[m.key] = !!m.thumb;   // 已有缩略图就别重拍
    userIconMode[m.key] = m.iconMode || 'auto';
  }
  if (pendingSpecies && SPECIES_CFG[pendingSpecies]) {
    const s = pendingSpecies; pendingSpecies = null; loadSpecies(s);
  }
}

function applyState(json) {
  let s;
  try { s = JSON.parse(json); } catch (e) { return; }
  if (s.species) {
    wantSpecies = s.species;           // firstFrame 只在这个物种真渲出来后才报
    if (SPECIES_CFG[s.species]) loadSpecies(s.species);
    else pendingSpecies = s.species;   // 等 registerUserModels 注册后再加载
  }
  setMode(s.mode || 'idle', s.asleep);
}

function handleEvent(json) {
  let e;
  try { e = JSON.parse(json); } catch (err) { return; }
  const map = {
    eat: () => startTransient('eat', { food: e.food }),
    stroke: () => startTransient('stroke'),
    play: () => startTransient('play'),
    celebrate: () => startTransient('celebrate'),
    levelup: () => startTransient('levelup'),
    refuse: () => startTransient('shake'),
    wake: () => startTransient('wake'),
    sleep: () => startTransient('yawn'),
    workDone: () => startTransient('celebrate'),
  };
  if (map[e.type]) map[e.type]();
}

function connectBridge() {
  if (typeof qt === 'undefined' || !qt.webChannelTransport || typeof QWebChannel === 'undefined') {
    return false;
  }
  new QWebChannel(qt.webChannelTransport, channel => {
    const app = channel.objects.petApp;
    if (!app) return;
    bridgeApp = app;
    if (app.userModelsJson) registerUserModels(app.userModelsJson);   // 先注册用户模型
    app.userModelsChanged.connect(() => registerUserModels(app.userModelsJson));
    if (app.thumbnailRequested) app.thumbnailRequested.connect(k => captureThumbnail(k));
    if (app.modelYawChanged) app.modelYawChanged.connect((key, yaw) => {
      if (SPECIES_CFG[key]) SPECIES_CFG[key].yaw = yaw;
      if (key === curSpecies && model) { model.rotation.y = yaw; captureThumbnail(key); }
    });
    applyState(app.petJson || '{}');
    app.petJsonChanged.connect(() => applyState(app.petJson));
    app.petEvent.connect(handleEvent);
    app.cursorMoved.connect((x, y) => {
      st.look.x = x; st.look.y = y;
      st.lastCursorAt = tGlobal;
    });
    if (app.walkChanged) app.walkChanged.connect((on, dir) => {
      st.walk.on = !!on;
      st.walk.dir = dir || 1;
      console.log('[anim] walk', on ? ('→' + (dir > 0 ? '右' : '左')) : 'stop');
    });
    if (app.pingJS) app.pingJS.connect(() => {   // 心跳应答:页面还活着
      try { app.pongJS(); } catch (e) { /* 忽略 */ }
    });
    if (app.webReady) app.webReady();
  });
  return true;
}

// ──────────────────────── 启动 ────────────────────────
resize();
loadSpecies(new URLSearchParams(location.search).get('species') || 'cat');
tick();
if (!connectBridge()) {
  // 没有桥(独立浏览器调试):鼠标直接驱动视线
  window.addEventListener('mousemove', ev => {
    st.look.x = (ev.clientX / window.innerWidth) * 2 - 1;
    st.look.y = (ev.clientY / window.innerHeight) * 2 - 1;
    st.lastCursorAt = tGlobal;
  });
}

// 演示模式:?demo=1 自动走一遍互动(也方便截图验证)
if (new URLSearchParams(location.search).get('demo')) {
  const seq = [
    [1000, () => startTransient('eat', { food: 'fish' })],
    [4200, () => startTransient('stroke')],
    [6200, () => startTransient('play')],
    [9800, () => startTransient('celebrate')],
    [12600, () => { setMode('idle', true); }],
    [16000, () => { setMode('idle', false); startTransient('wake'); }],
  ];
  seq.forEach(([ms, fn]) => setTimeout(fn, ms));
}

// 调试入口
window.PET = {
  do: (type, data) => startTransient(type, data || {}),
  mode: (m, asleep) => setMode(m, asleep),
  species: s => loadSpecies(s),
  walk: (on, dir) => { st.walk.on = !!on; st.walk.dir = dir || 1; },
  reg: registerUserModels,          // 独立浏览器调试:手动注册动画宠物
  state: st,
};
