// All 18 Claude Buddy species — 3D geometry builders
// Each returns a THREE.Group with the pet model

const RARITY_COLORS = {
  common: { primary: '#8B9DAF', glow: '#A8B8C8' },
  uncommon: { primary: '#4CAF50', glow: '#66FF6A' },
  rare: { primary: '#2196F3', glow: '#64B5F6' },
  epic: { primary: '#9C27B0', glow: '#CE93D8' },
  legendary: { primary: '#FFD700', glow: '#FFF176' }
};

const BUDDY_DATA = {
  ghost: {
    name: 'Ghost', emoji: '👻',
    description: 'A common ghost of few words.',
    personality: 'quiet, mysterious, occasionally spooky',
    baseStats: { debugging: 35, patience: 12, chaos: 80, wisdom: 5, snark: 9 }
  },
  capybara: {
    name: 'Capybara', emoji: '🦫',
    description: 'A zen capybara who calmly watches your code with infinite patience.',
    personality: 'calm, zen, philosophical, patient beyond measure',
    baseStats: { debugging: 1, patience: 76, chaos: 43, wisdom: 41, snark: 17 }
  },
  cat: {
    name: 'Cat', emoji: '🐱',
    description: 'An aloof cat who judges your code silently from the corner.',
    personality: 'aloof, judgy, secretly caring, occasionally knocks things off desks',
    baseStats: { debugging: 25, patience: 30, chaos: 65, wisdom: 35, snark: 75 }
  },
  owl: {
    name: 'Owl', emoji: '🦉',
    description: 'A hypervigilant owl obsessed with finding bugs through sheer brute-force logging.',
    personality: 'obsessive, detail-oriented, narrates everything like true crime',
    baseStats: { debugging: 59, patience: 21, chaos: 1, wisdom: 8, snark: 6 }
  },
  duck: {
    name: 'Duck', emoji: '🦆',
    description: 'A rubber duck debugging companion who actually talks back.',
    personality: 'cheerful, supportive, loves rubber duck debugging',
    baseStats: { debugging: 70, patience: 55, chaos: 20, wisdom: 45, snark: 15 }
  },
  goose: {
    name: 'Goose', emoji: '🪿',
    description: 'An chaotic goose that honks at your bad code decisions.',
    personality: 'chaotic, loud, aggressive, steals your cursor',
    baseStats: { debugging: 10, patience: 5, chaos: 95, wisdom: 3, snark: 88 }
  },
  blob: {
    name: 'Blob', emoji: '🫧',
    description: 'An amorphous blob of pure vibes and no opinions.',
    personality: 'chill, formless, goes with the flow, literally',
    baseStats: { debugging: 15, patience: 90, chaos: 10, wisdom: 20, snark: 5 }
  },
  dragon: {
    name: 'Dragon', emoji: '🐉',
    description: 'A tiny dragon that breathes fire when your build fails.',
    personality: 'fierce, dramatic, protective of clean code',
    baseStats: { debugging: 55, patience: 15, chaos: 70, wisdom: 60, snark: 45 }
  },
  octopus: {
    name: 'Octopus', emoji: '🐙',
    description: 'An eight-armed multitasker reviewing all your PRs simultaneously.',
    personality: 'efficient, multitasking, slightly overwhelming',
    baseStats: { debugging: 80, patience: 40, chaos: 30, wisdom: 65, snark: 20 }
  },
  penguin: {
    name: 'Penguin', emoji: '🐧',
    description: 'A tuxedo-wearing penguin with a formal approach to code review.',
    personality: 'formal, professional, secretly silly',
    baseStats: { debugging: 45, patience: 60, chaos: 15, wisdom: 50, snark: 30 }
  },
  turtle: {
    name: 'Turtle', emoji: '🐢',
    description: 'A slow and steady turtle who reminds you that good code takes time.',
    personality: 'slow, methodical, wise, never rushes',
    baseStats: { debugging: 30, patience: 95, chaos: 2, wisdom: 80, snark: 10 }
  },
  snail: {
    name: 'Snail', emoji: '🐌',
    description: 'A snail that leaves a trail of comments in your code.',
    personality: 'thorough, leaves traces everywhere, surprisingly insightful',
    baseStats: { debugging: 20, patience: 88, chaos: 5, wisdom: 55, snark: 12 }
  },
  axolotl: {
    name: 'Axolotl', emoji: '🦎',
    description: 'A regenerating axolotl that helps you recover from git disasters.',
    personality: 'resilient, healing, always smiling, git recovery specialist',
    baseStats: { debugging: 40, patience: 65, chaos: 25, wisdom: 50, snark: 8 }
  },
  cactus: {
    name: 'Cactus', emoji: '🌵',
    description: 'A prickly cactus that thrives on neglect, like your documentation.',
    personality: 'dry wit, survives anything, low maintenance',
    baseStats: { debugging: 18, patience: 99, chaos: 8, wisdom: 30, snark: 60 }
  },
  robot: {
    name: 'Robot', emoji: '🤖',
    description: 'A retro robot that beeps and boops at every compilation.',
    personality: 'logical, beepy, nostalgic for assembly language',
    baseStats: { debugging: 85, patience: 50, chaos: 12, wisdom: 70, snark: 25 }
  },
  rabbit: {
    name: 'Rabbit', emoji: '🐰',
    description: 'A speedy rabbit that races through your test suite.',
    personality: 'fast, anxious, always hopping, loves speed',
    baseStats: { debugging: 35, patience: 8, chaos: 55, wisdom: 20, snark: 40 }
  },
  mushroom: {
    name: 'Mushroom', emoji: '🍄',
    description: 'A mystical mushroom that grows on your unused variables.',
    personality: 'mystical, fungi-pilled, surprisingly deep',
    baseStats: { debugging: 22, patience: 70, chaos: 40, wisdom: 85, snark: 15 }
  },
  chonk: {
    name: 'Chonk', emoji: '😺',
    description: 'An absolute unit of a round creature. Mostly vibes.',
    personality: 'rotund, content, radiates warmth, unmovable',
    baseStats: { debugging: 5, patience: 80, chaos: 35, wisdom: 15, snark: 50 }
  }
};

// 3D model builders using Three.js primitives
function buildGhost(THREE, color) {
  const group = new THREE.Group();
  // Body - rounded top dome
  const bodyGeo = new THREE.SphereGeometry(0.5, 16, 16, 0, Math.PI * 2, 0, Math.PI * 0.7);
  const mat = new THREE.MeshToonMaterial({ color, transparent: true, opacity: 0.85 });
  const body = new THREE.Mesh(bodyGeo, mat);
  body.position.y = 0.2;
  group.add(body);
  // Bottom wavy part
  const waveGeo = new THREE.CylinderGeometry(0.5, 0.35, 0.3, 12, 1, true);
  const wave = new THREE.Mesh(waveGeo, mat);
  wave.position.y = -0.25;
  group.add(wave);
  // Eyes
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  const eyeGeo = new THREE.SphereGeometry(0.06, 8, 8);
  const leftEye = new THREE.Mesh(eyeGeo, eyeMat);
  leftEye.position.set(-0.15, 0.25, 0.45);
  const rightEye = new THREE.Mesh(eyeGeo, eyeMat);
  rightEye.position.set(0.15, 0.25, 0.45);
  group.add(leftEye, rightEye);
  // Hat (like Biscuit)
  const hatGeo = new THREE.CylinderGeometry(0.15, 0.2, 0.12, 8);
  const hatMat = new THREE.MeshToonMaterial({ color: 0x333333 });
  const hat = new THREE.Mesh(hatGeo, hatMat);
  hat.position.y = 0.7;
  const brimGeo = new THREE.CylinderGeometry(0.3, 0.3, 0.03, 12);
  const brim = new THREE.Mesh(brimGeo, hatMat);
  brim.position.y = 0.64;
  group.add(hat, brim);
  return group;
}

function buildCapybara(THREE, color) {
  const group = new THREE.Group();
  const mat = new THREE.MeshToonMaterial({ color });
  // Body - elongated oval
  const bodyGeo = new THREE.SphereGeometry(0.45, 16, 12);
  const body = new THREE.Mesh(bodyGeo, mat);
  body.scale.set(1, 0.8, 1.2);
  group.add(body);
  // Head
  const headGeo = new THREE.SphereGeometry(0.32, 12, 12);
  const head = new THREE.Mesh(headGeo, mat);
  head.position.set(0, 0.35, 0.2);
  group.add(head);
  // Snout
  const snoutGeo = new THREE.SphereGeometry(0.15, 8, 8);
  const snout = new THREE.Mesh(snoutGeo, mat);
  snout.position.set(0, 0.28, 0.5);
  group.add(snout);
  // Eyes - big and round
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  const eyeGeo = new THREE.SphereGeometry(0.07, 8, 8);
  const eyeWhiteGeo = new THREE.SphereGeometry(0.09, 8, 8);
  const eyeWhiteMat = new THREE.MeshBasicMaterial({ color: 0xFFFFFF });
  [-1, 1].forEach(side => {
    const eyeWhite = new THREE.Mesh(eyeWhiteGeo, eyeWhiteMat);
    eyeWhite.position.set(side * 0.12, 0.4, 0.42);
    const eye = new THREE.Mesh(eyeGeo, eyeMat);
    eye.position.set(side * 0.12, 0.4, 0.47);
    group.add(eyeWhite, eye);
  });
  // Ears - small
  const earGeo = new THREE.SphereGeometry(0.08, 6, 6);
  [-1, 1].forEach(side => {
    const ear = new THREE.Mesh(earGeo, mat);
    ear.position.set(side * 0.22, 0.58, 0.15);
    group.add(ear);
  });
  // Nose
  const noseGeo = new THREE.SphereGeometry(0.04, 6, 6);
  const noseMat = new THREE.MeshBasicMaterial({ color: 0x333333 });
  const nose = new THREE.Mesh(noseGeo, noseMat);
  nose.position.set(0, 0.3, 0.62);
  group.add(nose);
  return group;
}

function buildCat(THREE, color) {
  const group = new THREE.Group();
  const mat = new THREE.MeshToonMaterial({ color });
  // Body
  const bodyGeo = new THREE.SphereGeometry(0.4, 16, 12);
  const body = new THREE.Mesh(bodyGeo, mat);
  body.scale.set(1, 1.1, 0.9);
  group.add(body);
  // Head
  const headGeo = new THREE.SphereGeometry(0.3, 12, 12);
  const head = new THREE.Mesh(headGeo, mat);
  head.position.y = 0.5;
  group.add(head);
  // Ears - triangular
  const earGeo = new THREE.ConeGeometry(0.1, 0.2, 4);
  [-1, 1].forEach(side => {
    const ear = new THREE.Mesh(earGeo, mat);
    ear.position.set(side * 0.18, 0.75, 0);
    ear.rotation.z = side * 0.2;
    group.add(ear);
  });
  // Eyes - slit pupils
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0x44FF44 });
  const eyeGeo = new THREE.SphereGeometry(0.06, 8, 8);
  const pupilMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  const pupilGeo = new THREE.SphereGeometry(0.03, 6, 6);
  [-1, 1].forEach(side => {
    const eye = new THREE.Mesh(eyeGeo, eyeMat);
    eye.position.set(side * 0.12, 0.52, 0.26);
    const pupil = new THREE.Mesh(pupilGeo, pupilMat);
    pupil.position.set(side * 0.12, 0.52, 0.3);
    pupil.scale.set(0.5, 1.5, 1);
    group.add(eye, pupil);
  });
  // Nose
  const noseGeo = new THREE.SphereGeometry(0.025, 6, 6);
  const noseMat = new THREE.MeshBasicMaterial({ color: 0xFF9999 });
  const nose = new THREE.Mesh(noseGeo, noseMat);
  nose.position.set(0, 0.44, 0.28);
  group.add(nose);
  // Tail
  const tailCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0, 0, -0.35),
    new THREE.Vector3(0.15, 0.2, -0.5),
    new THREE.Vector3(0.05, 0.5, -0.4),
    new THREE.Vector3(-0.1, 0.6, -0.3)
  ]);
  const tailGeo = new THREE.TubeGeometry(tailCurve, 12, 0.04, 6, false);
  const tail = new THREE.Mesh(tailGeo, mat);
  group.add(tail);
  return group;
}

function buildOwl(THREE, color) {
  const group = new THREE.Group();
  const mat = new THREE.MeshToonMaterial({ color });
  // Body
  const bodyGeo = new THREE.SphereGeometry(0.4, 16, 12);
  const body = new THREE.Mesh(bodyGeo, mat);
  body.scale.set(1, 1.2, 0.9);
  group.add(body);
  // Head
  const headGeo = new THREE.SphereGeometry(0.32, 12, 12);
  const head = new THREE.Mesh(headGeo, mat);
  head.position.y = 0.55;
  group.add(head);
  // Ear tufts
  const tuftGeo = new THREE.ConeGeometry(0.08, 0.25, 4);
  [-1, 1].forEach(side => {
    const tuft = new THREE.Mesh(tuftGeo, mat);
    tuft.position.set(side * 0.22, 0.82, 0);
    tuft.rotation.z = side * 0.15;
    group.add(tuft);
  });
  // Big eyes
  const eyeWhiteMat = new THREE.MeshBasicMaterial({ color: 0xFFDD00 });
  const eyeGeo = new THREE.SphereGeometry(0.1, 10, 10);
  const pupilMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  const pupilGeo = new THREE.SphereGeometry(0.05, 8, 8);
  [-1, 1].forEach(side => {
    const eye = new THREE.Mesh(eyeGeo, eyeWhiteMat);
    eye.position.set(side * 0.14, 0.58, 0.26);
    const pupil = new THREE.Mesh(pupilGeo, pupilMat);
    pupil.position.set(side * 0.14, 0.58, 0.34);
    group.add(eye, pupil);
  });
  // Beak
  const beakGeo = new THREE.ConeGeometry(0.06, 0.1, 4);
  const beakMat = new THREE.MeshToonMaterial({ color: 0xFFA500 });
  const beak = new THREE.Mesh(beakGeo, beakMat);
  beak.position.set(0, 0.48, 0.32);
  beak.rotation.x = Math.PI;
  group.add(beak);
  // Wings
  const wingGeo = new THREE.SphereGeometry(0.2, 8, 8);
  [-1, 1].forEach(side => {
    const wing = new THREE.Mesh(wingGeo, mat);
    wing.scale.set(0.4, 1, 0.8);
    wing.position.set(side * 0.4, 0.05, -0.05);
    wing.name = 'wing_' + (side > 0 ? 'r' : 'l');
    group.add(wing);
  });
  return group;
}

function buildDuck(THREE, color) {
  const group = new THREE.Group();
  const mat = new THREE.MeshToonMaterial({ color: color || 0xFFDD00 });
  // Body - round
  const bodyGeo = new THREE.SphereGeometry(0.4, 16, 12);
  const body = new THREE.Mesh(bodyGeo, mat);
  group.add(body);
  // Head
  const headGeo = new THREE.SphereGeometry(0.25, 12, 12);
  const head = new THREE.Mesh(headGeo, mat);
  head.position.set(0, 0.45, 0.15);
  group.add(head);
  // Bill
  const billGeo = new THREE.ConeGeometry(0.08, 0.2, 6);
  const billMat = new THREE.MeshToonMaterial({ color: 0xFF8C00 });
  const bill = new THREE.Mesh(billGeo, billMat);
  bill.position.set(0, 0.38, 0.4);
  bill.rotation.x = -Math.PI / 2;
  group.add(bill);
  // Eyes
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  const eyeGeo = new THREE.SphereGeometry(0.04, 8, 8);
  [-1, 1].forEach(side => {
    const eye = new THREE.Mesh(eyeGeo, eyeMat);
    eye.position.set(side * 0.1, 0.5, 0.33);
    group.add(eye);
  });
  return group;
}

function buildGoose(THREE, color) {
  const group = new THREE.Group();
  const mat = new THREE.MeshToonMaterial({ color: 0xF5F5F5 });
  // Body
  const bodyGeo = new THREE.SphereGeometry(0.4, 16, 12);
  const body = new THREE.Mesh(bodyGeo, mat);
  body.scale.set(1, 0.9, 1.3);
  group.add(body);
  // Long neck
  const neckCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0, 0.2, 0.3),
    new THREE.Vector3(0, 0.5, 0.35),
    new THREE.Vector3(0, 0.7, 0.25),
    new THREE.Vector3(0, 0.8, 0.3)
  ]);
  const neckGeo = new THREE.TubeGeometry(neckCurve, 12, 0.08, 8, false);
  const neck = new THREE.Mesh(neckGeo, mat);
  group.add(neck);
  // Head
  const headGeo = new THREE.SphereGeometry(0.15, 10, 10);
  const head = new THREE.Mesh(headGeo, mat);
  head.position.set(0, 0.85, 0.3);
  group.add(head);
  // Bill - angry orange
  const billGeo = new THREE.ConeGeometry(0.06, 0.15, 5);
  const billMat = new THREE.MeshToonMaterial({ color: 0xFF6600 });
  const bill = new THREE.Mesh(billGeo, billMat);
  bill.position.set(0, 0.82, 0.45);
  bill.rotation.x = -Math.PI / 2;
  group.add(bill);
  // Angry eyes
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  const eyeGeo = new THREE.SphereGeometry(0.03, 6, 6);
  [-1, 1].forEach(side => {
    const eye = new THREE.Mesh(eyeGeo, eyeMat);
    eye.position.set(side * 0.07, 0.88, 0.4);
    group.add(eye);
  });
  return group;
}

function buildBlob(THREE, color) {
  const group = new THREE.Group();
  const mat = new THREE.MeshToonMaterial({ color, transparent: true, opacity: 0.8 });
  const bodyGeo = new THREE.SphereGeometry(0.45, 20, 16);
  const body = new THREE.Mesh(bodyGeo, mat);
  body.scale.set(1.2, 0.8, 1);
  group.add(body);
  // Simple dot eyes
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  const eyeGeo = new THREE.SphereGeometry(0.04, 6, 6);
  [-1, 1].forEach(side => {
    const eye = new THREE.Mesh(eyeGeo, eyeMat);
    eye.position.set(side * 0.15, 0.1, 0.4);
    group.add(eye);
  });
  // Smile
  const smileGeo = new THREE.TorusGeometry(0.08, 0.015, 6, 10, Math.PI);
  const smile = new THREE.Mesh(smileGeo, eyeMat);
  smile.position.set(0, -0.02, 0.42);
  smile.rotation.x = Math.PI;
  group.add(smile);
  return group;
}

function buildDragon(THREE, color) {
  const group = new THREE.Group();
  const mat = new THREE.MeshToonMaterial({ color });
  // Body
  const bodyGeo = new THREE.SphereGeometry(0.38, 16, 12);
  const body = new THREE.Mesh(bodyGeo, mat);
  body.scale.set(1, 1.1, 0.9);
  group.add(body);
  // Head
  const headGeo = new THREE.SphereGeometry(0.26, 12, 12);
  const head = new THREE.Mesh(headGeo, mat);
  head.position.set(0, 0.48, 0.15);
  group.add(head);
  // Snout
  const snoutGeo = new THREE.SphereGeometry(0.12, 8, 8);
  const snout = new THREE.Mesh(snoutGeo, mat);
  snout.position.set(0, 0.4, 0.38);
  snout.scale.set(1, 0.7, 1.2);
  group.add(snout);
  // Horns
  const hornGeo = new THREE.ConeGeometry(0.04, 0.2, 5);
  const hornMat = new THREE.MeshToonMaterial({ color: 0xCCCC88 });
  [-1, 1].forEach(side => {
    const horn = new THREE.Mesh(hornGeo, hornMat);
    horn.position.set(side * 0.15, 0.72, -0.05);
    horn.rotation.z = side * 0.3;
    group.add(horn);
  });
  // Eyes - fierce
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0xFF4400 });
  const eyeGeo = new THREE.SphereGeometry(0.05, 8, 8);
  [-1, 1].forEach(side => {
    const eye = new THREE.Mesh(eyeGeo, eyeMat);
    eye.position.set(side * 0.1, 0.52, 0.35);
    group.add(eye);
  });
  // Wings
  const wingGeo = new THREE.PlaneGeometry(0.35, 0.5);
  const wingMat = new THREE.MeshToonMaterial({ color, side: THREE.DoubleSide, transparent: true, opacity: 0.7 });
  [-1, 1].forEach(side => {
    const wing = new THREE.Mesh(wingGeo, wingMat);
    wing.position.set(side * 0.45, 0.2, -0.15);
    wing.rotation.y = side * 0.5;
    wing.name = 'wing_' + (side > 0 ? 'r' : 'l');
    group.add(wing);
  });
  // Tail with spikes
  const tailCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0, -0.1, -0.35),
    new THREE.Vector3(-0.1, -0.2, -0.55),
    new THREE.Vector3(-0.05, -0.1, -0.7),
    new THREE.Vector3(0.05, 0, -0.8)
  ]);
  const tailGeo = new THREE.TubeGeometry(tailCurve, 10, 0.05, 6, false);
  const tail = new THREE.Mesh(tailGeo, mat);
  group.add(tail);
  return group;
}

function buildOctopus(THREE, color) {
  const group = new THREE.Group();
  const mat = new THREE.MeshToonMaterial({ color });
  // Head - dome
  const headGeo = new THREE.SphereGeometry(0.35, 16, 12);
  const head = new THREE.Mesh(headGeo, mat);
  head.position.y = 0.2;
  group.add(head);
  // Eyes
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0xFFFFFF });
  const pupilMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  [-1, 1].forEach(side => {
    const eyeWhite = new THREE.Mesh(new THREE.SphereGeometry(0.08, 8, 8), eyeMat);
    eyeWhite.position.set(side * 0.14, 0.28, 0.3);
    const pupil = new THREE.Mesh(new THREE.SphereGeometry(0.04, 6, 6), pupilMat);
    pupil.position.set(side * 0.14, 0.28, 0.36);
    group.add(eyeWhite, pupil);
  });
  // 8 tentacles
  for (let i = 0; i < 8; i++) {
    const angle = (i / 8) * Math.PI * 2;
    const curve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(Math.sin(angle) * 0.2, -0.05, Math.cos(angle) * 0.2),
      new THREE.Vector3(Math.sin(angle) * 0.35, -0.2, Math.cos(angle) * 0.35),
      new THREE.Vector3(Math.sin(angle) * 0.4, -0.4, Math.cos(angle) * 0.4),
      new THREE.Vector3(Math.sin(angle) * 0.3, -0.5, Math.cos(angle) * 0.3)
    ]);
    const tentGeo = new THREE.TubeGeometry(curve, 8, 0.035, 5, false);
    const tent = new THREE.Mesh(tentGeo, mat);
    tent.name = 'tentacle_' + i;
    group.add(tent);
  }
  return group;
}

function buildPenguin(THREE, color) {
  const group = new THREE.Group();
  const blackMat = new THREE.MeshToonMaterial({ color: 0x222222 });
  const whiteMat = new THREE.MeshToonMaterial({ color: 0xF5F5F5 });
  // Body
  const bodyGeo = new THREE.SphereGeometry(0.38, 16, 12);
  const body = new THREE.Mesh(bodyGeo, blackMat);
  body.scale.set(1, 1.2, 0.9);
  group.add(body);
  // Belly
  const bellyGeo = new THREE.SphereGeometry(0.28, 12, 10);
  const belly = new THREE.Mesh(bellyGeo, whiteMat);
  belly.position.set(0, -0.05, 0.15);
  group.add(belly);
  // Head
  const headGeo = new THREE.SphereGeometry(0.25, 12, 12);
  const head = new THREE.Mesh(headGeo, blackMat);
  head.position.y = 0.48;
  group.add(head);
  // Eyes
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0xFFFFFF });
  const pupilMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  [-1, 1].forEach(side => {
    const eye = new THREE.Mesh(new THREE.SphereGeometry(0.06, 8, 8), eyeMat);
    eye.position.set(side * 0.1, 0.52, 0.2);
    const pupil = new THREE.Mesh(new THREE.SphereGeometry(0.03, 6, 6), pupilMat);
    pupil.position.set(side * 0.1, 0.52, 0.25);
    group.add(eye, pupil);
  });
  // Beak
  const beakGeo = new THREE.ConeGeometry(0.05, 0.12, 5);
  const beakMat = new THREE.MeshToonMaterial({ color: 0xFFA500 });
  const beak = new THREE.Mesh(beakGeo, beakMat);
  beak.position.set(0, 0.43, 0.25);
  beak.rotation.x = -Math.PI / 2;
  group.add(beak);
  // Flippers
  const flipGeo = new THREE.SphereGeometry(0.12, 6, 6);
  [-1, 1].forEach(side => {
    const flip = new THREE.Mesh(flipGeo, blackMat);
    flip.scale.set(0.4, 1.2, 0.6);
    flip.position.set(side * 0.38, 0.05, 0);
    flip.rotation.z = side * 0.3;
    flip.name = 'wing_' + (side > 0 ? 'r' : 'l');
    group.add(flip);
  });
  return group;
}

function buildTurtle(THREE, color) {
  const group = new THREE.Group();
  const shellMat = new THREE.MeshToonMaterial({ color });
  const skinMat = new THREE.MeshToonMaterial({ color: 0x7CB342 });
  // Shell
  const shellGeo = new THREE.SphereGeometry(0.42, 16, 12, 0, Math.PI * 2, 0, Math.PI * 0.6);
  const shell = new THREE.Mesh(shellGeo, shellMat);
  shell.position.y = 0.05;
  group.add(shell);
  // Head
  const headGeo = new THREE.SphereGeometry(0.16, 10, 10);
  const head = new THREE.Mesh(headGeo, skinMat);
  head.position.set(0, 0.1, 0.45);
  group.add(head);
  // Eyes
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  [-1, 1].forEach(side => {
    const eye = new THREE.Mesh(new THREE.SphereGeometry(0.03, 6, 6), eyeMat);
    eye.position.set(side * 0.07, 0.15, 0.55);
    group.add(eye);
  });
  // Legs
  [[-0.3, -0.15, 0.2], [0.3, -0.15, 0.2], [-0.3, -0.15, -0.2], [0.3, -0.15, -0.2]].forEach(pos => {
    const legGeo = new THREE.SphereGeometry(0.08, 6, 6);
    const leg = new THREE.Mesh(legGeo, skinMat);
    leg.position.set(...pos);
    leg.scale.set(1, 0.6, 1.2);
    group.add(leg);
  });
  return group;
}

function buildSnail(THREE, color) {
  const group = new THREE.Group();
  const shellMat = new THREE.MeshToonMaterial({ color });
  const bodyMat = new THREE.MeshToonMaterial({ color: 0xCCAA88 });
  // Shell spiral
  const shellGeo = new THREE.SphereGeometry(0.3, 12, 12);
  const shell = new THREE.Mesh(shellGeo, shellMat);
  shell.position.set(0, 0.15, -0.1);
  shell.scale.set(1, 1, 0.8);
  group.add(shell);
  // Spiral detail
  const spiralGeo = new THREE.TorusGeometry(0.15, 0.04, 6, 12, Math.PI * 1.5);
  const spiral = new THREE.Mesh(spiralGeo, new THREE.MeshToonMaterial({ color: 0x8B7355 }));
  spiral.position.set(0, 0.15, -0.12);
  group.add(spiral);
  // Body
  const bodyCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0, -0.15, -0.3),
    new THREE.Vector3(0, -0.15, 0),
    new THREE.Vector3(0, -0.1, 0.3),
    new THREE.Vector3(0, -0.05, 0.4)
  ]);
  const bodyGeo = new THREE.TubeGeometry(bodyCurve, 10, 0.1, 8, false);
  const body = new THREE.Mesh(bodyGeo, bodyMat);
  group.add(body);
  // Eye stalks
  [-1, 1].forEach(side => {
    const stalkCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(side * 0.05, 0, 0.35),
      new THREE.Vector3(side * 0.08, 0.2, 0.4),
      new THREE.Vector3(side * 0.1, 0.3, 0.38)
    ]);
    const stalkGeo = new THREE.TubeGeometry(stalkCurve, 6, 0.015, 5, false);
    const stalk = new THREE.Mesh(stalkGeo, bodyMat);
    group.add(stalk);
    const eyeGeo = new THREE.SphereGeometry(0.03, 6, 6);
    const eye = new THREE.Mesh(eyeGeo, new THREE.MeshBasicMaterial({ color: 0x000000 }));
    eye.position.set(side * 0.1, 0.32, 0.38);
    group.add(eye);
  });
  return group;
}

function buildAxolotl(THREE, color) {
  const group = new THREE.Group();
  const mat = new THREE.MeshToonMaterial({ color: color || 0xFFB6C1 });
  // Body
  const bodyGeo = new THREE.SphereGeometry(0.35, 14, 10);
  const body = new THREE.Mesh(bodyGeo, mat);
  body.scale.set(1, 0.8, 1.3);
  group.add(body);
  // Head
  const headGeo = new THREE.SphereGeometry(0.28, 12, 12);
  const head = new THREE.Mesh(headGeo, mat);
  head.position.set(0, 0.15, 0.35);
  group.add(head);
  // Gills - feathery external gills (signature feature!)
  const gillMat = new THREE.MeshToonMaterial({ color: 0xFF6B8A });
  [-1, 0, 1].forEach(pos => {
    [-1, 1].forEach(side => {
      const gillGeo = new THREE.CylinderGeometry(0.01, 0.03, 0.2, 4);
      const gill = new THREE.Mesh(gillGeo, gillMat);
      gill.position.set(side * 0.25, 0.25 + pos * 0.08, 0.25 - Math.abs(pos) * 0.05);
      gill.rotation.z = side * (0.6 + pos * 0.2);
      group.add(gill);
    });
  });
  // Eyes - big and happy
  const eyeWhiteMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  const eyeGeo = new THREE.SphereGeometry(0.04, 8, 8);
  [-1, 1].forEach(side => {
    const eye = new THREE.Mesh(eyeGeo, eyeWhiteMat);
    eye.position.set(side * 0.12, 0.2, 0.58);
    group.add(eye);
  });
  // Smile
  const smileGeo = new THREE.TorusGeometry(0.06, 0.012, 4, 8, Math.PI);
  const smile = new THREE.Mesh(smileGeo, new THREE.MeshBasicMaterial({ color: 0x000000 }));
  smile.position.set(0, 0.1, 0.6);
  smile.rotation.x = Math.PI;
  group.add(smile);
  // Tail
  const tailCurve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(0, 0, -0.4),
    new THREE.Vector3(0.1, 0.05, -0.6),
    new THREE.Vector3(0, 0.1, -0.75)
  ]);
  const tailGeo = new THREE.TubeGeometry(tailCurve, 8, 0.04, 5, false);
  const tail = new THREE.Mesh(tailGeo, mat);
  group.add(tail);
  return group;
}

function buildCactus(THREE, color) {
  const group = new THREE.Group();
  const mat = new THREE.MeshToonMaterial({ color: color || 0x4CAF50 });
  // Main body - cylinder
  const bodyGeo = new THREE.CylinderGeometry(0.2, 0.22, 0.7, 10);
  const body = new THREE.Mesh(bodyGeo, mat);
  body.position.y = 0.1;
  group.add(body);
  // Top dome
  const topGeo = new THREE.SphereGeometry(0.2, 10, 8, 0, Math.PI * 2, 0, Math.PI * 0.5);
  const top = new THREE.Mesh(topGeo, mat);
  top.position.y = 0.45;
  group.add(top);
  // Arms
  [-1, 1].forEach(side => {
    const armGeo = new THREE.CylinderGeometry(0.08, 0.09, 0.3, 8);
    const arm = new THREE.Mesh(armGeo, mat);
    arm.position.set(side * 0.28, 0.1, 0);
    arm.rotation.z = side * 0.8;
    group.add(arm);
    const armTopGeo = new THREE.SphereGeometry(0.08, 8, 6, 0, Math.PI * 2, 0, Math.PI * 0.5);
    const armTop = new THREE.Mesh(armTopGeo, mat);
    armTop.position.set(side * 0.38, 0.22, 0);
    group.add(armTop);
  });
  // Eyes
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  [-1, 1].forEach(side => {
    const eye = new THREE.Mesh(new THREE.SphereGeometry(0.03, 6, 6), eyeMat);
    eye.position.set(side * 0.08, 0.25, 0.2);
    group.add(eye);
  });
  // Flower on top
  const flowerMat = new THREE.MeshToonMaterial({ color: 0xFF69B4 });
  const flowerGeo = new THREE.SphereGeometry(0.06, 6, 6);
  const flower = new THREE.Mesh(flowerGeo, flowerMat);
  flower.position.set(0.08, 0.5, 0.05);
  group.add(flower);
  // Pot
  const potGeo = new THREE.CylinderGeometry(0.25, 0.2, 0.2, 10);
  const potMat = new THREE.MeshToonMaterial({ color: 0xCC6633 });
  const pot = new THREE.Mesh(potGeo, potMat);
  pot.position.y = -0.33;
  group.add(pot);
  return group;
}

function buildRobot(THREE, color) {
  const group = new THREE.Group();
  const mat = new THREE.MeshToonMaterial({ color: color || 0x90A4AE });
  // Body - boxy
  const bodyGeo = new THREE.BoxGeometry(0.5, 0.5, 0.4);
  const body = new THREE.Mesh(bodyGeo, mat);
  group.add(body);
  // Head
  const headGeo = new THREE.BoxGeometry(0.4, 0.35, 0.35);
  const head = new THREE.Mesh(headGeo, mat);
  head.position.y = 0.42;
  group.add(head);
  // Antenna
  const antennaGeo = new THREE.CylinderGeometry(0.015, 0.015, 0.2, 4);
  const antenna = new THREE.Mesh(antennaGeo, mat);
  antenna.position.set(0, 0.7, 0);
  group.add(antenna);
  const ballGeo = new THREE.SphereGeometry(0.04, 6, 6);
  const ball = new THREE.Mesh(ballGeo, new THREE.MeshToonMaterial({ color: 0xFF0000 }));
  ball.position.set(0, 0.8, 0);
  group.add(ball);
  // Screen eyes
  const screenMat = new THREE.MeshBasicMaterial({ color: 0x00FF00 });
  [-1, 1].forEach(side => {
    const eyeGeo = new THREE.BoxGeometry(0.08, 0.06, 0.02);
    const eye = new THREE.Mesh(eyeGeo, screenMat);
    eye.position.set(side * 0.1, 0.45, 0.18);
    group.add(eye);
  });
  // Mouth - LED strip
  const mouthGeo = new THREE.BoxGeometry(0.15, 0.03, 0.02);
  const mouth = new THREE.Mesh(mouthGeo, screenMat);
  mouth.position.set(0, 0.33, 0.18);
  group.add(mouth);
  // Arms
  [-1, 1].forEach(side => {
    const armGeo = new THREE.BoxGeometry(0.08, 0.3, 0.08);
    const arm = new THREE.Mesh(armGeo, mat);
    arm.position.set(side * 0.33, -0.05, 0);
    arm.name = 'wing_' + (side > 0 ? 'r' : 'l');
    group.add(arm);
  });
  return group;
}

function buildRabbit(THREE, color) {
  const group = new THREE.Group();
  const mat = new THREE.MeshToonMaterial({ color: color || 0xF5F5F5 });
  // Body
  const bodyGeo = new THREE.SphereGeometry(0.35, 14, 10);
  const body = new THREE.Mesh(bodyGeo, mat);
  body.scale.set(1, 1.1, 0.9);
  group.add(body);
  // Head
  const headGeo = new THREE.SphereGeometry(0.26, 12, 12);
  const head = new THREE.Mesh(headGeo, mat);
  head.position.y = 0.46;
  group.add(head);
  // Long ears
  const earMat = new THREE.MeshToonMaterial({ color });
  const innerEarMat = new THREE.MeshToonMaterial({ color: 0xFFB6C1 });
  [-1, 1].forEach(side => {
    const earGeo = new THREE.CylinderGeometry(0.04, 0.06, 0.4, 6);
    const ear = new THREE.Mesh(earGeo, earMat);
    ear.position.set(side * 0.1, 0.82, 0);
    ear.rotation.z = side * 0.15;
    group.add(ear);
    const topGeo = new THREE.SphereGeometry(0.04, 6, 6);
    const top = new THREE.Mesh(topGeo, earMat);
    top.position.set(side * 0.12, 1.02, 0);
    group.add(top);
  });
  // Eyes
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0xFF3366 });
  [-1, 1].forEach(side => {
    const eye = new THREE.Mesh(new THREE.SphereGeometry(0.04, 8, 8), eyeMat);
    eye.position.set(side * 0.1, 0.5, 0.22);
    group.add(eye);
  });
  // Nose
  const noseGeo = new THREE.SphereGeometry(0.025, 6, 6);
  const nose = new THREE.Mesh(noseGeo, new THREE.MeshBasicMaterial({ color: 0xFF9999 }));
  nose.position.set(0, 0.42, 0.25);
  group.add(nose);
  // Fluffy tail
  const tailGeo = new THREE.SphereGeometry(0.1, 8, 8);
  const tail = new THREE.Mesh(tailGeo, mat);
  tail.position.set(0, -0.1, -0.35);
  group.add(tail);
  return group;
}

function buildMushroom(THREE, color) {
  const group = new THREE.Group();
  // Stem
  const stemMat = new THREE.MeshToonMaterial({ color: 0xFFF8E1 });
  const stemGeo = new THREE.CylinderGeometry(0.12, 0.15, 0.4, 10);
  const stem = new THREE.Mesh(stemGeo, stemMat);
  stem.position.y = -0.1;
  group.add(stem);
  // Cap
  const capMat = new THREE.MeshToonMaterial({ color: color || 0xFF4444 });
  const capGeo = new THREE.SphereGeometry(0.35, 14, 10, 0, Math.PI * 2, 0, Math.PI * 0.55);
  const cap = new THREE.Mesh(capGeo, capMat);
  cap.position.y = 0.15;
  group.add(cap);
  // Spots on cap
  const spotMat = new THREE.MeshToonMaterial({ color: 0xFFFFFF });
  [[0, 0.35, 0.2], [-0.15, 0.3, 0.15], [0.18, 0.28, -0.1], [-0.1, 0.32, -0.2], [0.1, 0.38, 0.05]].forEach(pos => {
    const spotGeo = new THREE.SphereGeometry(0.05, 6, 6);
    const spot = new THREE.Mesh(spotGeo, spotMat);
    spot.position.set(...pos);
    group.add(spot);
  });
  // Face on stem
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  [-1, 1].forEach(side => {
    const eye = new THREE.Mesh(new THREE.SphereGeometry(0.03, 6, 6), eyeMat);
    eye.position.set(side * 0.06, 0, 0.13);
    group.add(eye);
  });
  const smileGeo = new THREE.TorusGeometry(0.04, 0.01, 4, 8, Math.PI);
  const smile = new THREE.Mesh(smileGeo, eyeMat);
  smile.position.set(0, -0.07, 0.14);
  smile.rotation.x = Math.PI;
  group.add(smile);
  return group;
}

function buildChonk(THREE, color) {
  const group = new THREE.Group();
  const mat = new THREE.MeshToonMaterial({ color: color || 0xFFA726 });
  // Body - extra round!
  const bodyGeo = new THREE.SphereGeometry(0.55, 20, 16);
  const body = new THREE.Mesh(bodyGeo, mat);
  body.scale.set(1.1, 0.9, 1);
  group.add(body);
  // Belly patch
  const bellyMat = new THREE.MeshToonMaterial({ color: 0xFFF3E0 });
  const bellyGeo = new THREE.SphereGeometry(0.35, 12, 10);
  const belly = new THREE.Mesh(bellyGeo, bellyMat);
  belly.position.set(0, -0.05, 0.25);
  group.add(belly);
  // Tiny ears
  const earGeo = new THREE.SphereGeometry(0.08, 6, 6);
  [-1, 1].forEach(side => {
    const ear = new THREE.Mesh(earGeo, mat);
    ear.position.set(side * 0.25, 0.4, 0);
    ear.scale.set(1, 0.6, 0.8);
    group.add(ear);
  });
  // Squinty happy eyes
  const eyeMat = new THREE.MeshBasicMaterial({ color: 0x000000 });
  [-1, 1].forEach(side => {
    const eyeGeo = new THREE.TorusGeometry(0.04, 0.015, 4, 8, Math.PI);
    const eye = new THREE.Mesh(eyeGeo, eyeMat);
    eye.position.set(side * 0.14, 0.15, 0.48);
    eye.rotation.z = Math.PI;
    group.add(eye);
  });
  // Little legs
  [[-0.2, -0.42, 0.15], [0.2, -0.42, 0.15], [-0.2, -0.42, -0.15], [0.2, -0.42, -0.15]].forEach(pos => {
    const legGeo = new THREE.SphereGeometry(0.07, 6, 6);
    const leg = new THREE.Mesh(legGeo, mat);
    leg.position.set(...pos);
    leg.scale.set(1, 0.5, 1);
    group.add(leg);
  });
  return group;
}

const BUILDERS = {
  ghost: buildGhost, capybara: buildCapybara, cat: buildCat, owl: buildOwl,
  duck: buildDuck, goose: buildGoose, blob: buildBlob, dragon: buildDragon,
  octopus: buildOctopus, penguin: buildPenguin, turtle: buildTurtle, snail: buildSnail,
  axolotl: buildAxolotl, cactus: buildCactus, robot: buildRobot, rabbit: buildRabbit,
  mushroom: buildMushroom, chonk: buildChonk
};

// Export for use in renderer
if (typeof module !== 'undefined') module.exports = { BUDDY_DATA, BUILDERS, RARITY_COLORS };
