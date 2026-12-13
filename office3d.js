/* =====================================================================
   office3d.js — 진짜 입체 3D 디오라마 AI 사무실 (Three.js)
   ---------------------------------------------------------------------
   · 미니어처 디오라마 룸: 화이트 벽 + 짙은 그레이 카펫 + 어두운 단면 베이스
   · 왼쪽 통유리 창(멀티 프레임 + 바깥 도시 빌딩), 오른쪽 원목 책장 + 벽걸이 TV
   · 중앙 둥근 원목 회의 테이블 + 검은 5발 회전 의자, 코너 화분
   · 3D AI 마스코트(피클·하트눈·뾰족·베레모·세모·별·매듭·링 스틱 …)
     머리 위 말풍선 · 숨쉬기 · 눈 깜빡임 · 고개 까딱임
   · 드래그 회전 · 핀치/버튼 줌 · 마스코트 탭 → 역할 카드
   사용법: OfficeDiorama.create({canvas, wrap, heroCanvas, chars, theme, onPickChar})
   ===================================================================== */
(function (global) {
  'use strict';

  var TAU = Math.PI * 2;
  var PX = 0.01;                 // 1 plan unit = 1cm
  var CXP = 300, CYP = 235;      // plan center → world (0,0)
  function WX(p) { return (p - CXP) * PX; }
  function WZ(p) { return (p - CYP) * PX; }

  var ROOM = { x0: -3.0, x1: 3.0, z0: -2.35, z1: 2.35, h: 2.6, wt: 0.14 };
  var TABLE = { rx: 1.32, rz: 0.72, top: 0.73, thick: 0.075 };
  var SEAT_Y = 0.455;            // 의자 앉는 높이

  var clamp = function (v, a, b) { return v < a ? a : (v > b ? b : v); };
  var lerp = function (a, b, t) { return a + (b - a) * t; };

  function saturate(hex, k) {
    var r = (hex >> 16 & 255) / 255, g = (hex >> 8 & 255) / 255, b = (hex & 255) / 255;
    var mx = Math.max(r, g, b), mn = Math.min(r, g, b);
    var l = (mx + mn) / 2, d = mx - mn;
    var hue = 0, sat = 0;
    if (d > 0) {
      sat = d / (1 - Math.abs(2 * l - 1));
      if (mx === r) hue = ((g - b) / d) % 6;
      else if (mx === g) hue = (b - r) / d + 2;
      else hue = (r - g) / d + 4;
      hue *= 60;
    }
    sat = Math.min(1, sat * k);
    l = Math.min(0.92, Math.max(0.12, l));
    var c = (1 - Math.abs(2 * l - 1)) * sat;
    var x = c * (1 - Math.abs((hue / 60) % 2 - 1));
    var m = l - c / 2, rr = 0, gg = 0, bb = 0;
    if (hue < 60) { rr = c; gg = x; }
    else if (hue < 120) { rr = x; gg = c; }
    else if (hue < 180) { gg = c; bb = x; }
    else if (hue < 240) { gg = x; bb = c; }
    else if (hue < 300) { rr = x; bb = c; }
    else { rr = c; bb = x; }
    return (Math.round((rr + m) * 255) << 16) | (Math.round((gg + m) * 255) << 8) | Math.round((bb + m) * 255);
  }
  function shade(hex, k) {
    var r = (hex >> 16 & 255) * k, g = (hex >> 8 & 255) * k, b = (hex & 255) * k;
    return (clamp(r | 0, 0, 255) << 16) | (clamp(g | 0, 0, 255) << 8) | clamp(b | 0, 0, 255);
  }

  /* ---------------- 캔버스 텍스처 ---------------- */
  function canvasTex(w, h, draw, opts) {
    var c = document.createElement('canvas');
    c.width = w; c.height = h;
    var x = c.getContext('2d');
    draw(x, w, h);
    var t = new THREE.CanvasTexture(c);
    t.anisotropy = 4;
    if (!opts || opts.srgb !== false) t.encoding = THREE.sRGBEncoding;
    t._cv = c; t._ctx = x;
    return t;
  }
  function noiseTex(base, spread, seed) {
    return canvasTex(128, 128, function (x, w, h) {
      var s = seed || 7;
      x.fillStyle = base; x.fillRect(0, 0, w, h);
      for (var i = 0; i < 5200; i++) {
        s = (s * 16807) % 2147483647;
        var px = (s / 2147483647) * w;
        s = (s * 16807) % 2147483647;
        var py = (s / 2147483647) * h;
        s = (s * 16807) % 2147483647;
        var a = (s / 2147483647) * spread;
        x.fillStyle = 'rgba(' + (a > spread * 0.5 ? '255,255,255,' : '0,0,0,') + a.toFixed(3) + ')';
        x.fillRect(px, py, 1.6, 1.6);
      }
    });
  }
  function woodTex(seed) {
    return canvasTex(256, 256, function (x, w, h) {
      var s = seed || 3;
      var g = x.createLinearGradient(0, 0, w, h);
      g.addColorStop(0, '#d8ac7c'); g.addColorStop(.45, '#c99a67');
      g.addColorStop(.75, '#d3a674'); g.addColorStop(1, '#bf8f5c');
      x.fillStyle = g; x.fillRect(0, 0, w, h);
      for (var i = 0; i < 70; i++) {
        s = (s * 16807) % 2147483647;
        var y = (s / 2147483647) * h;
        s = (s * 16807) % 2147483647;
        var a = 0.03 + (s / 2147483647) * 0.09;
        x.strokeStyle = 'rgba(' + (i % 3 ? '120,80,45,' : '255,235,205,') + a.toFixed(3) + ')';
        x.lineWidth = 0.6 + (i % 4) * 0.5;
        x.beginPath();
        x.moveTo(0, y);
        x.bezierCurveTo(w * .3, y + 6, w * .6, y - 8, w, y + 3);
        x.stroke();
      }
    });
  }
  function bldgTex(seed, night) {
    return canvasTex(96, 192, function (x, w, h) {
      var s = seed || 11;
      x.fillStyle = night ? '#161a22' : '#e8edf4';
      x.fillRect(0, 0, w, h);
      for (var ry = 0; ry < 16; ry++) {
        for (var rx = 0; rx < 6; rx++) {
          s = (s * 16807) % 2147483647;
          var on = (s / 2147483647) > (night ? 0.45 : 0.72);
          x.fillStyle = night
            ? (on ? 'rgba(255,225,170,.85)' : 'rgba(30,36,46,.9)')
            : (on ? 'rgba(255,255,255,.92)' : 'rgba(176,188,203,.85)');
          x.fillRect(6 + rx * 15, 8 + ry * 11.5, 9.5, 7);
        }
      }
    });
  }
  function radialShadowTex() {
    return canvasTex(256, 256, function (x, w, h) {
      var g = x.createRadialGradient(w / 2, h / 2, 10, w / 2, h / 2, w / 2);
      g.addColorStop(0, 'rgba(30,22,14,.42)');
      g.addColorStop(.55, 'rgba(30,22,14,.18)');
      g.addColorStop(1, 'rgba(30,22,14,0)');
      x.fillStyle = g; x.fillRect(0, 0, w, h);
    });
  }

  /* ---------------- 재질 (테마 전환 지원) ---------------- */
  function SceneKit() {
    this.themeMats = [];
  }
  SceneKit.prototype.M = function (day, night, o) {
    o = o || {};
    var m = new THREE.MeshStandardMaterial({
      color: day,
      roughness: o.roughness != null ? o.roughness : 0.88,
      metalness: o.metalness != null ? o.metalness : 0.0,
      map: o.map || null,
      transparent: !!o.transparent,
      opacity: o.opacity != null ? o.opacity : 1,
      side: o.side || THREE.FrontSide,
      emissive: o.emissive != null ? o.emissive : 0x000000,
      emissiveIntensity: o.emissiveIntensity != null ? o.emissiveIntensity : 1,
      depthWrite: o.depthWrite != null ? o.depthWrite : true,
      flatShading: !!o.flat
    });
    this.themeMats.push({ m: m, day: day, night: night, de: o.de, ne: o.ne, di: o.di, ni: o.ni });
    return m;
  };
  SceneKit.prototype.theme = function (name) {
    var night = name === 'night';
    this.themeMats.forEach(function (e) {
      e.m.color.setHex(night ? e.night : e.day);
      if (e.de != null || e.ne != null) e.m.emissive.setHex(night ? (e.ne != null ? e.ne : e.de) : (e.de != null ? e.de : e.ne));
      if (e.di != null || e.ni != null) e.m.emissiveIntensity = night ? (e.ni != null ? e.ni : e.di) : (e.di != null ? e.di : e.ni);
    });
  };

  /* ---------------- 공용 도형 ---------------- */
  function box(w, h, d, mat, x, y, z) {
    var m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
    m.position.set(x || 0, y || 0, z || 0);
    m.castShadow = true; m.receiveShadow = true;
    return m;
  }
  function cyl(rt, rb, h, mat, seg) {
    var m = new THREE.Mesh(new THREE.CylinderGeometry(rt, rb, h, seg || 20), mat);
    m.castShadow = true; m.receiveShadow = true;
    return m;
  }
  function ball(r, mat, seg) {
    var m = new THREE.Mesh(new THREE.SphereGeometry(r, seg || 18, (seg || 18) - 4), mat);
    m.castShadow = true; m.receiveShadow = true;
    return m;
  }

  /* ---------------- 방(셸): 베이스·카펫·벽·창·도시 ---------------- */
  function buildShell(sc, night) {
    var g = new THREE.Group();
    var K = sc.kit;

    /* 단면 베이스 (어두운 미니어처 받침) */
    var baseMat = K.M(0x24262c, 0x15161a, { roughness: .82, metalness: .06 });
    var baseSideMat = K.M(0x2c2f36, 0x1b1c21, { roughness: .8, metalness: .05 });
    g.add(box(6.24, 0.36, 4.9, baseSideMat, 0, -0.32, 0));
    g.add(box(6.1, 0.05, 4.76, baseMat, 0, -0.12, 0));

    /* 카펫 바닥 */
    var carpet = noiseTex('#5c6166', 0.2, 19);
    carpet.wrapS = carpet.wrapT = THREE.RepeatWrapping;
    carpet.repeat.set(9, 9);
    var floorMat = K.M(0xffffff, 0x8c9298, { map: carpet, roughness: .97 });
    g.add(box(6.0, 0.1, 4.7, floorMat, 0, -0.05, 0));

    /* 벽 (화이트) */
    var wallMat = K.M(0xf7f6f3, 0x4a4c55, { roughness: .95 });
    var wallInMat = K.M(0xfbfaf8, 0x55575f, { roughness: .96 });

    /* 왼쪽 벽 (x = -3) : 창문 개구부를 남기고 4조각 */
    var wx0 = ROOM.x0 - ROOM.wt / 2;
    var winY0 = 0.52, winY1 = 2.16, winZ0 = -1.5, winZ1 = 1.42;
    g.add(box(ROOM.wt, winY0, 4.7, wallMat, wx0, winY0 / 2, 0));                       // 아래
    g.add(box(ROOM.wt, ROOM.h - winY1, 4.7, wallMat, wx0, (ROOM.h + winY1) / 2, 0));    // 위
    g.add(box(ROOM.wt, winY1 - winY0, (winZ0 + 2.35), wallMat, wx0, (winY0 + winY1) / 2, (winZ0 - 2.35) / 2)); // 뒤
    g.add(box(ROOM.wt, winY1 - winY0, (2.35 - winZ1), wallMat, wx0, (winY0 + winY1) / 2, (winZ1 + 2.35) / 2)); // 앞

    /* 뒤 벽 (z = -2.35) */
    var wz0 = ROOM.z0 - ROOM.wt / 2;
    g.add(box(6.0 + ROOM.wt, ROOM.h, ROOM.wt, wallMat, -ROOM.wt / 2, ROOM.h / 2, wz0));

    /* 벽 상단 마감(두께 보이는 밝은 선) */
    var capMat = K.M(0xffffff, 0x62646d, { roughness: .8 });
    g.add(box(ROOM.wt + 0.02, 0.035, 4.7, capMat, wx0, ROOM.h + 0.015, 0));
    g.add(box(6.0 + ROOM.wt + 0.02, 0.035, ROOM.wt + 0.02, capMat, -ROOM.wt / 2, ROOM.h + 0.015, wz0));

    /* 창틀 + 유리 (멀티 프레임) */
    var frameMat = K.M(0x4c525c, 0x30343c, { roughness: .55, metalness: .35 });
    var glassMat = K.M(0xdceaf6, 0x22303f, {
      roughness: .08, metalness: .1, transparent: true, opacity: 0.26, depthWrite: false
    });
    var fz = winZ1 - winZ0, fH = winY1 - winY0, fcz = (winZ0 + winZ1) / 2;
    var frame = new THREE.Group();
    frame.position.set(ROOM.x0 + 0.02, (winY0 + winY1) / 2, fcz);
    // 테두리
    frame.add(box(0.1, 0.07, fz + 0.12, frameMat, 0, fH / 2 + 0.02, 0));
    frame.add(box(0.1, 0.07, fz + 0.12, frameMat, 0, -fH / 2 - 0.02, 0));
    frame.add(box(0.1, fH + 0.12, 0.07, frameMat, 0, 0, fz / 2 + 0.03));
    frame.add(box(0.1, fH + 0.12, 0.07, frameMat, 0, 0, -fz / 2 - 0.03));
    // 중간 세로대 2 + 가로대 1
    [-fz / 6, fz / 6].forEach(function (zz) {
      frame.add(box(0.09, fH, 0.055, frameMat, 0, 0, zz));
    });
    frame.add(box(0.09, 0.055, fz, frameMat, 0, fH * 0.16, 0));
    // 유리
    var glass = new THREE.Mesh(new THREE.PlaneGeometry(fz, fH), glassMat);
    glass.rotation.y = Math.PI / 2;
    glass.position.set(0.0, 0, 0);
    frame.add(glass);
    var sheenMat = new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.16, depthWrite: false });
    sheenMat.toneMapped = false;
    for (var si = 0; si < 3; si++) {
      var sheen = new THREE.Mesh(new THREE.PlaneGeometry(0.3, fH * 0.9), sheenMat);
      sheen.rotation.y = Math.PI / 2;
      sheen.rotation.z = 0.32;
      sheen.position.set(0.02, 0, -fz / 2 + 0.6 + si * 0.95);
      frame.add(sheen);
    }
    // 창턱
    frame.add(box(0.22, 0.05, fz + 0.16, K.M(0xf2f0ec, 0x55575f), 0.09, -fH / 2 - 0.06, 0));
    g.add(frame);

    /* 창밖 도시 (빌딩 실루엣) */
    var city = new THREE.Group();
    var bspec = [
      [-4.6, -1.9, 1.7, 5.2, 12], [-5.6, -0.4, 2.0, 3.4, 23], [-4.4, 0.9, 1.5, 4.6, 31],
      [-6.6, 1.9, 2.4, 6.4, 47], [-5.0, 2.9, 1.6, 3.0, 53], [-7.4, -1.2, 2.2, 7.6, 61],
      [-4.2, -3.2, 1.4, 3.8, 71], [-6.2, 3.6, 1.8, 4.2, 83]
    ];
    var cityMats = [];
    bspec.forEach(function (b, i) {
      var tex = bldgTex(b[4], night);
      var mat = new THREE.MeshBasicMaterial({ map: tex });
      mat._seed = b[4]; mat._night = night;
      cityMats.push(mat);
      var m = new THREE.Mesh(new THREE.BoxGeometry(b[2], b[3], b[2] * 1.15), mat);
      m.position.set(b[0] - 2.0, b[3] / 2 - 0.4, b[1]);
      city.add(m);
    });
    /* 하늘 판 */
    var skyMat = new THREE.MeshBasicMaterial({ color: night ? 0x0e1524 : 0xf0f5fb });
    var sky = new THREE.Mesh(new THREE.PlaneGeometry(26, 18), skyMat);
    sky.rotation.y = Math.PI / 2;
    sky.position.set(-9.2, 5.2, 0);
    city.add(sky);
    g.add(city);
    g._city = { mats: cityMats, sky: skyMat };

    return g;
  }

  /* ---------------- 화분 ---------------- */
  function buildPlant(sc, scale) {
    var K = sc.kit;
    var g = new THREE.Group();
    var potMat = K.M(0xf8f6f2, 0x5b5e66, { roughness: .55 });
    var soilMat = K.M(0x3a2c22, 0x241a13, { roughness: 1 });
    var pot = cyl(0.215, 0.165, 0.34, potMat, 26);
    pot.position.y = 0.17; g.add(pot);
    var rim = cyl(0.225, 0.225, 0.035, potMat, 26);
    rim.position.y = 0.335; g.add(rim);
    var soil = cyl(0.195, 0.195, 0.02, soilMat, 20);
    soil.position.y = 0.345; g.add(soil);

    var leafMat = K.M(0x3f8b57, 0x245a34, { roughness: .72, flat: true });
    var leafMat2 = K.M(0x2f6d45, 0x1b4527, { roughness: .75, flat: true });
    var trunkMat = K.M(0x6b5a3e, 0x3b3324, { roughness: .9 });
    var n = 14;
    for (var i = 0; i < n; i++) {
      var a = (i / n) * TAU + (i % 2) * 0.35;
      var ring = i % 3;
      var hgt = 0.3 + ring * 0.16;
      var rr = 0.1 + ring * 0.05;
      var stem = cyl(0.013, 0.018, hgt, trunkMat, 6);
      stem.position.set(Math.cos(a) * rr * 0.55, 0.33 + hgt / 2, Math.sin(a) * rr * 0.55);
      stem.rotation.z = Math.cos(a) * 0.3;
      stem.rotation.x = -Math.sin(a) * 0.3;
      g.add(stem);
      var leaf = new THREE.Mesh(new THREE.SphereGeometry(0.105, 12, 10), (i % 3 === 0) ? leafMat2 : leafMat);
      leaf.scale.set(0.95, 1.5, 0.42);
      leaf.position.set(Math.cos(a) * rr, 0.34 + hgt * 0.95, Math.sin(a) * rr);
      leaf.rotation.y = -a;
      leaf.rotation.z = Math.cos(a) * 0.5;
      leaf.rotation.x = -Math.sin(a) * 0.5;
      leaf.castShadow = true;
      g.add(leaf);
    }
    if (scale && scale !== 1) g.scale.setScalar(scale);
    return g;
  }

  /* ---------------- 회의 의자 (검정 5발 회전) ---------------- */
  function buildChair(sc) {
    var K = sc.kit;
    var g = new THREE.Group();
    var leather = K.M(0x24262c, 0x1b1d22, { roughness: .58, metalness: .06 });
    var metal = K.M(0xc9ccd2, 0x8b8f98, { roughness: .3, metalness: .85 });
    var dark = K.M(0x3a3d44, 0x26282e, { roughness: .5, metalness: .4 });

    var seat = box(0.46, 0.075, 0.44, leather, 0, SEAT_Y, 0);
    g.add(seat);
    var back = box(0.44, 0.22, 0.07, leather, 0, SEAT_Y + 0.18, -0.19);
    back.rotation.x = -0.13;
    g.add(back);
    // 등판 살짝 라운드
    var backTop = cyl(0.035, 0.035, 0.42, leather, 10);
    backTop.rotation.z = Math.PI / 2;
    backTop.position.set(0, SEAT_Y + 0.29, -0.215);
    g.add(backTop);

    // 기둥
    var post = cyl(0.032, 0.038, 0.33, metal, 12);
    post.position.y = SEAT_Y - 0.2;
    g.add(post);
    // 5발 베이스 (한 덩어리) + 바퀴
    var starBase = new THREE.Mesh(new THREE.CylinderGeometry(0.3, 0.3, 0.028, 5, 1), dark);
    starBase.position.y = 0.06; starBase.castShadow = true;
    starBase.rotation.y = 0.3;
    g.add(starBase);
    var hub = ball(0.05, dark, 8);
    hub.position.y = 0.055; g.add(hub);
    for (var i = 0; i < 5; i++) {
      var a = (i / 5) * TAU + 0.3;
      var caster = ball(0.034, dark, 8);
      caster.position.set(Math.cos(a) * 0.29, 0.03, Math.sin(a) * 0.29);
      g.add(caster);
    }
    return g;
  }

  /* ---------------- 테이블 위 소품 ---------------- */
  function buildTableProps(sc) {
    var K = sc.kit;
    var g = new THREE.Group();
    var paperMat = K.M(0xfdfbf6, 0xb9bcc4, { roughness: .95 });
    var inkMat = K.M(0x2b2f38, 0x191c22);
    var cupMat = K.M(0xf4f1ea, 0x8f939c, { roughness: .45 });
    var coffeeMat = K.M(0x4a2d1c, 0x2a1a10, { roughness: .35 });

    // 종이 서류 4장 (테이블 가장자리 근처)
    var papers = [[-0.78, 0.18, -0.24], [-0.2, 0.2, 0.85], [0.46, 0.16, -0.62], [0.82, 0.22, 0.22]];
    papers.forEach(function (p) {
      var s = box(0.34, 0.008, 0.25, paperMat, p[0], TABLE.top + 0.01, p[1]);
      s.rotation.y = p[2];
      g.add(s);
      for (var i = 0; i < 3; i++) {
        var line = box(0.22 - i * 0.03, 0.002, 0.012, inkMat, p[0] - 0.02, TABLE.top + 0.016, p[1] - 0.06 + i * 0.05);
        line.rotation.y = p[2];
        line.material = K.M(0x9aa0aa, 0x5c6068);
        g.add(line);
      }
    });
    // 노트 + 펜
    var note = box(0.26, 0.02, 0.2, K.M(0xe8dfcd, 0x8a8578, { roughness: .9 }), 0.18, TABLE.top + 0.02, 0.42);
    note.rotation.y = 0.35; g.add(note);
    var pen = cyl(0.008, 0.008, 0.17, K.M(0x2f6fb4, 0x274d7a, { roughness: .4, metalness: .3 }), 8);
    pen.rotation.z = Math.PI / 2; pen.rotation.y = 0.4;
    pen.position.set(0.3, TABLE.top + 0.03, 0.3); g.add(pen);

    // 작은 꽃병 + 마른 꽃
    var vase = cyl(0.055, 0.075, 0.14, K.M(0xf6f2ea, 0x7d818a, { roughness: .35 }), 16);
    vase.position.set(0, TABLE.top + 0.07, -0.02); g.add(vase);
    var branchMat = K.M(0x9c8455, 0x6a5638, { roughness: .9 });
    for (var b = 0; b < 5; b++) {
      var br = cyl(0.004, 0.006, 0.2, branchMat, 5);
      br.position.set((b - 2) * 0.022, TABLE.top + 0.22, (b % 2 ? 0.02 : -0.02));
      br.rotation.z = (b - 2) * 0.09;
      g.add(br);
      var berry = ball(0.018, K.M(0xb98a5e, 0x7c5a3a, { roughness: .8 }), 8);
      berry.position.set((b - 2) * 0.04, TABLE.top + 0.3 - Math.abs(b - 2) * 0.01, (b % 2 ? 0.03 : -0.02));
      g.add(berry);
    }

    // 커피컵 + 받침 3개
    [[-0.42, 0.44], [0.62, -0.14], [-0.08, -0.32]].forEach(function (p) {
      var sau = cyl(0.075, 0.075, 0.008, cupMat, 16);
      sau.position.set(p[0], TABLE.top + 0.012, p[1]); g.add(sau);
      var cup = cyl(0.055, 0.043, 0.075, cupMat, 16);
      cup.position.set(p[0], TABLE.top + 0.05, p[1]); g.add(cup);
      var cof = cyl(0.048, 0.048, 0.006, coffeeMat, 16);
      cof.position.set(p[0], TABLE.top + 0.086, p[1]); g.add(cof);
    });
    return g;
  }

  /* ---------------- 원목 회의 테이블 ---------------- */
  function buildTable(sc) {
    var K = sc.kit;
    var g = new THREE.Group();
    var woodT = woodTex(9);
    var woodMat = K.M(0xffffff, 0xb9bcc6, { map: woodT, roughness: .62, metalness: .02 });
    var woodEdge = K.M(0xb98a5c, 0x7c5c3c, { roughness: .55 });

    var top = new THREE.Mesh(new THREE.CylinderGeometry(1, 1, TABLE.thick, 64), woodMat);
    top.scale.set(TABLE.rx, 1, TABLE.rz);
    top.position.y = TABLE.top;
    top.castShadow = true; top.receiveShadow = true;
    g.add(top);

    var rim = new THREE.Mesh(new THREE.CylinderGeometry(1.005, 1.005, 0.026, 64), woodEdge);
    rim.scale.set(TABLE.rx, 1, TABLE.rz);
    rim.position.y = TABLE.top - TABLE.thick / 2 - 0.005;
    g.add(rim);

    // 다리 4개 (비스듬히)
    var legMat = K.M(0xa87c50, 0x6f5236, { roughness: .6 });
    [[-0.62, -0.3], [0.62, -0.3], [-0.62, 0.3], [0.62, 0.3]].forEach(function (p) {
      var leg = cyl(0.045, 0.055, TABLE.top - 0.06, legMat, 10);
      leg.position.set(p[0], (TABLE.top - 0.06) / 2, p[1]);
      leg.rotation.z = p[0] > 0 ? -0.1 : 0.1;
      leg.rotation.x = p[1] > 0 ? 0.08 : -0.08;
      g.add(leg);
    });
    // 하부 보강
    var brace = box(1.0, 0.06, 0.1, legMat, 0, 0.34, 0);
    g.add(brace);
    var props = buildTableProps(sc);
    props.traverse(function (o) { if (o.isMesh) o.castShadow = false; });
    g.add(props);
    return g;
  }

  /* ---------------- 벽면 원목 책장 + 벽걸이 TV ---------------- */
  function buildShelfWall(sc, tvTex) {
    var K = sc.kit;
    var g = new THREE.Group();
    var wood = K.M(0xffffff, 0xc9b79c, { map: woodTex(23), roughness: .68 });
    var woodDeep = K.M(0xc39a6c, 0x8a6c4a, { roughness: .7 });

    var X0 = -2.02, X1 = 1.86, Y1 = 2.36, D = 0.36;
    var cz = ROOM.z0 + 0.03 + D / 2;
    var W = X1 - X0;

    // 외곽 프레임
    g.add(box(W, 0.06, D, wood, (X0 + X1) / 2, Y1 - 0.03, cz));            // 상판
    g.add(box(W, 0.07, D, wood, (X0 + X1) / 2, 0.035, cz));                // 하판
    g.add(box(0.06, Y1, D, wood, X0 + 0.03, Y1 / 2, cz));                  // 좌
    g.add(box(0.06, Y1, D, wood, X1 - 0.03, Y1 / 2, cz));                  // 우
    g.add(box(W, Y1, 0.045, woodDeep, (X0 + X1) / 2, Y1 / 2, ROOM.z0 + 0.05)); // 뒷판

    // 선반 2단 (오른쪽 칸)
    [0.62, 1.16].forEach(function (y) {
      g.add(box(1.2, 0.04, D - 0.06, woodDeep, 1.2, y, cz));
    });
    g.add(box(0.05, Y1 - 0.1, D - 0.06, woodDeep, 0.58, Y1 / 2, cz));       // 세로 칸막이

    // 책 (오른쪽 선반)
    var bookCols = [0xd06a5c, 0x5f8f7a, 0xd8bb6a, 0x7f92c4, 0xc4879a, 0xe0d6c2];
    [0.66, 1.2].forEach(function (y, si) {
      var x = 0.64;
      for (var i = 0; i < 11; i++) {
        var bw = 0.045 + (i % 3) * 0.014;
        var bh = 0.17 + ((i * 7 + si * 5) % 5) * 0.012;
        if (x + bw > 1.76) break;
        var bk = box(bw, bh, 0.19, K.M(bookCols[(i + si) % bookCols.length], shade(bookCols[(i + si) % bookCols.length], .6), { roughness: .85 }),
          x + bw / 2, y + bh / 2 + 0.02, cz - 0.02);
        bk.rotation.z = (i % 4 === 0) ? 0.12 : 0;
        g.add(bk);
        x += bw + 0.014;
      }
    });

    // 상단 선반 소품 (작은 화분·상자)
    var small = buildPlant(sc, 0.42);
    small.position.set(-1.35, 1.2, cz - 0.02);
    g.add(small);
    g.add(box(0.22, 0.13, 0.18, K.M(0x8d99a8, 0x59636f, { roughness: .8 }), -0.9, 1.26, cz));
    g.add(box(0.16, 0.1, 0.16, K.M(0xd6c7a8, 0x8e836c, { roughness: .9 }), -0.6, 1.24, cz));

    // 벽걸이 TV
    var tvW = 1.86, tvH = 1.08, tvY = 1.6;
    var tvGroup = new THREE.Group();
    tvGroup.position.set(-0.35, tvY, ROOM.z0 + 0.085);
    var frameMat = K.M(0x14161b, 0x0a0b0e, { roughness: .4, metalness: .35 });
    tvGroup.add(box(tvW + 0.06, tvH + 0.06, 0.05, frameMat, 0, 0, 0));
    var scrMat = new THREE.MeshStandardMaterial({
      color: 0xffffff, map: tvTex, emissive: 0xffffff, emissiveMap: tvTex,
      emissiveIntensity: 1.0, roughness: 0.25, metalness: 0.0
    });
    scrMat.toneMapped = false;
    var scr = new THREE.Mesh(new THREE.PlaneGeometry(tvW, tvH), scrMat);
    scr.position.set(0, 0, 0.031);
    tvGroup.add(scr);
    g.add(tvGroup);
    g._tvMat = scrMat;

    return g;
  }

  /* ---------------- 라운지 (작은 소파 + 사이드 테이블) ---------------- */
  function buildLounge(sc) {
    var K = sc.kit;
    var g = new THREE.Group();
    var fab = K.M(0x7c8899, 0x40474f, { roughness: .96 });
    var fab2 = K.M(0x9aa6b4, 0x4c545e, { roughness: .96 });
    var wood = K.M(0xb98a5c, 0x7c5c3c, { roughness: .6 });
    var metal = K.M(0xb9bcc2, 0x8b8f98, { roughness: .35, metalness: .8 });

    var sofa = new THREE.Group();
    sofa.add(box(1.0, 0.28, 0.62, fab, 0, 0.3, 0));       // 좌판
    sofa.add(box(1.0, 0.34, 0.16, fab2, 0, 0.56, -0.24)); // 등
    sofa.add(box(0.16, 0.3, 0.62, fab2, -0.46, 0.46, 0)); // 팔걸이
    sofa.add(box(0.16, 0.3, 0.62, fab2, 0.46, 0.46, 0));
    sofa.add(box(0.92, 0.06, 0.56, K.M(0xd9b48b, 0x8a7358, { roughness: .95 }), 0, 0.44, 0.01));
    sofa.add(box(0.42, 0.1, 0.46, K.M(0x8a94a2, 0x464e57, { roughness: .98 }), -0.24, 0.5, 0.02));
    sofa.add(box(0.42, 0.1, 0.46, K.M(0x8a94a2, 0x464e57, { roughness: .98 }), 0.24, 0.5, 0.02));
    sofa.add(box(0.3, 0.26, 0.1, K.M(0xb7a9c4, 0x5e5568, { roughness: .98 }), -0.3, 0.6, -0.18));
    // 다리
    [[-0.42, -0.24], [0.42, -0.24], [-0.42, 0.24], [0.42, 0.24]].forEach(function (p) {
      var l = cyl(0.022, 0.022, 0.16, metal, 8);
      l.position.set(p[0], 0.08, p[1]); sofa.add(l);
    });
    sofa.position.set(0, 0, 0);
    g.add(sofa);

    // 사이드 테이블 + 컵
    var tbl = new THREE.Group();
    var topM = cyl(0.3, 0.3, 0.05, wood, 28);
    topM.position.y = 0.42; tbl.add(topM);
    var pst = cyl(0.035, 0.035, 0.4, metal, 10);
    pst.position.y = 0.21; tbl.add(pst);
    var ft = cyl(0.16, 0.18, 0.03, metal, 20);
    ft.position.y = 0.015; tbl.add(ft);
    var cup = cyl(0.055, 0.042, 0.08, K.M(0xf6f2ea, 0x8f939c, { roughness: .4 }), 16);
    cup.position.set(0.08, 0.48, 0.05); tbl.add(cup);
    var cup2 = cyl(0.05, 0.04, 0.07, K.M(0xe8c9a0, 0x8a7152, { roughness: .5 }), 16);
    cup2.position.set(-0.09, 0.475, -0.06); tbl.add(cup2);
    tbl.position.set(0.78, 0, 0.06);
    g.add(tbl);

    return g;
  }

  /* ---------------- 마스코트 ---------------- */
  var STYLE = {
    haei:     { shape: 'pickle', color: 0x8fd06a, eyes: 'dot' },
    gene:     { shape: 'bear',   color: 0xdfa95e, eyes: 'dot' },
    threads:  { shape: 'blob',   color: 0x6fb2e6, eyes: 'happy' },
    blog:     { shape: 'blob',   color: 0xefb06a, eyes: 'dot' },
    partners: { shape: 'spike',  color: 0x5b9de0, eyes: 'dot' },
    checkin:  { shape: 'tri',    color: 0x2b2f37, eyes: 'dot' },
    events:   { shape: 'star',   color: 0xef8a45, eyes: 'dot' },
    novel:    { shape: 'heart',  color: 0xf0a3bb, eyes: 'happy' },
    trend:    { shape: 'blob',   color: 0x9db9dc, eyes: 'dot' },
    security: { shape: 'knot',   color: 0x40b98a, eyes: 'dot' },
    clip:     { shape: 'beret',  color: 0x6ba6e8, eyes: 'dot' },
    music:    { shape: 'drop',   color: 0xb49ae0, eyes: 'happy' },
    contest:  { shape: 'xeye',   color: 0x6fc07b, eyes: 'x' },
    project:  { shape: 'cube',   color: 0xd8c58e, eyes: 'dot' },
    hotdeal:  { shape: 'blob',   color: 0xd9a276, eyes: 'dot' },
    talk:     { shape: 'stick',  color: 0x3b414b, eyes: 'dot' }
  };
  var FALLBACK = [
    { shape: 'blob', eyes: 'dot' }, { shape: 'spike', eyes: 'dot' }, { shape: 'heart', eyes: 'happy' },
    { shape: 'cube', eyes: 'dot' }, { shape: 'star', eyes: 'dot' }, { shape: 'beret', eyes: 'dot' }
  ];

  function starShape(outer, inner, points) {
    var s = new THREE.Shape();
    for (var i = 0; i < points * 2; i++) {
      var r = i % 2 ? inner : outer;
      var a = (i / (points * 2)) * TAU - Math.PI / 2;
      var x = Math.cos(a) * r, y = Math.sin(a) * r;
      if (i === 0) s.moveTo(x, y); else s.lineTo(x, y);
    }
    s.closePath();
    return s;
  }

  function buildMascot(sc, id, style, color) {
    var K = sc.kit;
    var g = new THREE.Group();
    var body = K.M(saturate(color, 1.22), shade(saturate(color, 1.05), 0.62), { roughness: .8, metalness: .0 });
    var body2 = K.M(shade(saturate(color, 1.15), 0.96), shade(color, 0.55), { roughness: .82 });
    var white = K.M(0xffffff, 0xd8dbe0, { roughness: .35 });
    var black = K.M(0x1d2027, 0x0e1014, { roughness: .4 });
    var pink = K.M(0xf3a1a0, 0xa86f70, { roughness: .7 });
    var h = 0.5, eyeY = 0.3, eyeZ = 0.2, gap = 0.085, eyeR = 0.052;
    var face = new THREE.Group();

    function add(m) { g.add(m); return m; }

    switch (style.shape) {
      case 'pickle': {
        var b = ball(0.21, body, 20); b.scale.set(1.0, 1.18, 0.92); b.position.y = 0.24; add(b);
        var b1 = ball(0.115, body2, 16); b1.position.set(-0.085, 0.44, 0.01); add(b1);
        var b2 = ball(0.115, body2, 16); b2.position.set(0.085, 0.44, 0.01); add(b2);
        var bridge = box(0.13, 0.12, 0.16, body2, 0, 0.4, 0); add(bridge);
        h = 0.56; eyeY = 0.3; eyeZ = 0.19; gap = 0.075; eyeR = 0.05;
        break;
      }
      case 'bear': {
        var bd = ball(0.22, body, 20); bd.scale.set(1.05, 0.98, 0.95); bd.position.y = 0.25; add(bd);
        var e1 = ball(0.075, body2, 12); e1.position.set(-0.155, 0.44, -0.01); add(e1);
        var e2 = ball(0.075, body2, 12); e2.position.set(0.155, 0.44, -0.01); add(e2);
        var muz = ball(0.085, K.M(shade(color, 1.12), shade(color, 0.7), { roughness: .6 }), 14);
        muz.scale.set(1.05, 0.8, 0.6); muz.position.set(0, 0.24, 0.2); add(muz);
        h = 0.54; eyeY = 0.34; eyeZ = 0.2; gap = 0.075;
        break;
      }
      case 'spike': {
        var sp = ball(0.2, body, 20); sp.scale.set(0.95, 1.1, 0.95); sp.position.y = 0.24; add(sp);
        var cone = new THREE.Mesh(new THREE.ConeGeometry(0.12, 0.26, 14), body2);
        cone.position.y = 0.5; cone.castShadow = true; add(cone);
        var cone2 = new THREE.Mesh(new THREE.ConeGeometry(0.07, 0.16, 12), body2);
        cone2.position.set(0.13, 0.42, -0.02); cone2.rotation.z = -0.5; add(cone2);
        h = 0.62; eyeY = 0.28; eyeZ = 0.19; gap = 0.08;
        break;
      }
      case 'star': {
        var sg = new THREE.ExtrudeGeometry(starShape(0.26, 0.13, 5), { depth: 0.12, bevelEnabled: true, bevelSize: 0.03, bevelThickness: 0.03, bevelSegments: 2 });
        sg.center();
        var st = new THREE.Mesh(sg, body);
        st.position.y = 0.26; st.castShadow = true; add(st);
        h = 0.56; eyeY = 0.29; eyeZ = 0.085; gap = 0.07; eyeR = 0.045;
        break;
      }
      case 'knot': {
        var kn = new THREE.Mesh(new THREE.TorusKnotGeometry(0.15, 0.062, 64, 8), body);
        kn.position.y = 0.24; kn.castShadow = true; kn.scale.set(1, 1, 0.85); add(kn);
        h = 0.44; eyeY = 0.26; eyeZ = 0.16; gap = 0.062; eyeR = 0.044;
        break;
      }
      case 'stick': {
        var bodyS = new THREE.Mesh(new THREE.CapsuleGeometry(0.038, 0.3, 6, 12), body);
        bodyS.position.y = 0.2; add(bodyS);
        var head = ball(0.145, body, 18); head.position.y = 0.47; add(head);
        var armL = new THREE.Mesh(new THREE.CapsuleGeometry(0.024, 0.16, 4, 8), body);
        armL.position.set(-0.11, 0.22, 0); armL.rotation.z = 0.5; add(armL);
        var armR = armL.clone(); armR.position.x = 0.11; armR.rotation.z = -0.5; add(armR);
        var legL = new THREE.Mesh(new THREE.CapsuleGeometry(0.026, 0.16, 4, 8), body);
        legL.position.set(-0.05, -0.02, 0); add(legL);
        var legR = legL.clone(); legR.position.x = 0.05; add(legR);
        h = 0.64; eyeY = 0.47; eyeZ = 0.13; gap = 0.06; eyeR = 0.05;
        break;
      }
      case 'heart': {
        var hs = new THREE.Shape();
        hs.moveTo(0, -0.2);
        hs.bezierCurveTo(0.28, 0.02, 0.24, 0.28, 0.0, 0.2);
        hs.bezierCurveTo(-0.24, 0.28, -0.28, 0.02, 0, -0.2);
        var hg = new THREE.ExtrudeGeometry(hs, { depth: 0.16, bevelEnabled: true, bevelSize: 0.03, bevelThickness: 0.03, bevelSegments: 2 });
        hg.center();
        var hm = new THREE.Mesh(hg, body);
        hm.position.y = 0.27; hm.castShadow = true; add(hm);
        h = 0.56; eyeY = 0.32; eyeZ = 0.1; gap = 0.075; eyeR = 0.048;
        break;
      }
      case 'tri': {
        var tm = new THREE.Mesh(new THREE.ConeGeometry(0.24, 0.52, 4), body);
        tm.position.y = 0.26; tm.rotation.y = Math.PI / 4; tm.castShadow = true; add(tm);
        h = 0.54; eyeY = 0.22; eyeZ = 0.18; gap = 0.075;
        break;
      }
      case 'beret': {
        var bb = ball(0.215, body, 20); bb.scale.set(1, 1.02, 0.95); bb.position.y = 0.24; add(bb);
        var beret = cyl(0.2, 0.235, 0.05, K.M(0x2f3644, 0x1c222c, { roughness: .9 }), 20);
        beret.position.y = 0.45; beret.rotation.z = 0.12; add(beret);
        var knob = ball(0.03, K.M(0x2f3644, 0x1c222c, { roughness: .9 }), 10);
        knob.position.set(0, 0.49, 0); add(knob);
        h = 0.53; eyeY = 0.27; eyeZ = 0.2; gap = 0.08;
        break;
      }
      case 'drop': {
        var dp = ball(0.2, body, 20); dp.scale.set(0.95, 1.08, 0.92); dp.position.y = 0.22; add(dp);
        var tip = new THREE.Mesh(new THREE.ConeGeometry(0.1, 0.2, 14), body2);
        tip.position.y = 0.44; add(tip);
        h = 0.56; eyeY = 0.26; eyeZ = 0.18; gap = 0.075;
        break;
      }
      case 'cube': {
        var cb = box(0.38, 0.4, 0.36, body, 0, 0.21, 0);
        cb.castShadow = true; add(cb);
        var cap = box(0.4, 0.045, 0.38, body2, 0, 0.415, 0); add(cap);
        h = 0.46; eyeY = 0.25; eyeZ = 0.185; gap = 0.078;
        break;
      }
      case 'xeye':
      default: {
        var xb = ball(0.205, body, 20); xb.scale.set(1.02, 1.0, 0.95); xb.position.y = 0.23; add(xb);
        h = 0.5; eyeY = 0.27; eyeZ = 0.19; gap = 0.08;
        break;
      }
    }

    /* 눈 */
    face.position.set(0, eyeY, eyeZ);
    var eyes = new THREE.Group();
    if (style.eyes === 'x') {
      [-1, 1].forEach(function (s) {
        var a1 = box(0.075, 0.016, 0.016, black, s * gap, 0, 0.02);
        a1.rotation.z = 0.7; eyes.add(a1);
        var a2 = box(0.075, 0.016, 0.016, black, s * gap, 0, 0.02);
        a2.rotation.z = -0.7; eyes.add(a2);
      });
    } else if (style.eyes === 'happy') {
      [-1, 1].forEach(function (s) {
        var arc = new THREE.Mesh(new THREE.TorusGeometry(eyeR * 0.9, 0.011, 6, 12, Math.PI), black);
        arc.position.set(s * gap, 0, 0.02);
        arc.rotation.z = Math.PI;
        eyes.add(arc);
      });
    } else {
      [-1, 1].forEach(function (s) {
        var w = ball(eyeR, white, 12); w.scale.set(1, 1.05, 0.7);
        w.position.set(s * gap, 0, 0.02); eyes.add(w);
        var p = ball(eyeR * 0.52, black, 10);
        p.position.set(s * gap + s * 0.005, 0, 0.02 + eyeR * 0.55); eyes.add(p);
      });
    }
    face.add(eyes);

    /* 입 + 볼 */
    var mouth = new THREE.Mesh(new THREE.TorusGeometry(0.032, 0.01, 5, 10, Math.PI), black);
    mouth.position.set(0, eyeY - 0.085, eyeZ + 0.03);
    mouth.rotation.z = Math.PI;
    g.add(mouth);
    [-1, 1].forEach(function (s) {
      var bl = ball(0.032, pink, 10);
      bl.scale.set(1, 0.72, 0.35);
      bl.position.set(s * (gap + 0.055), eyeY - 0.045, eyeZ + 0.005);
      g.add(bl);
    });
    g.add(face);

    g.userData.eyeGroup = eyes;
    g.userData.height = h;
    g.userData.face = face;
    g.scale.setScalar(1.55);
    g.userData.scale = 1.55;
    return g;
  }

  /* ---------------- 말풍선 스프라이트 ---------------- */
  function makeBubble() {
    var tex = canvasTex(320, 160, function (x, w, h) {
      x.clearRect(0, 0, w, h);
    });
    var mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false, depthWrite: false, opacity: 0 });
    mat.toneMapped = false;
    var sp = new THREE.Sprite(mat);
    sp.scale.set(1.42, 0.71, 1);
    sp.renderOrder = 20;
    sp.raycast = function () {};
    return { sprite: sp, tex: tex, text: '' };
  }
  function drawBubble(tex, text, light) {
    var c = tex._cv, x = tex._ctx, w = c.width, h = c.height;
    x.clearRect(0, 0, w, h);
    var pad = 12, bw = w - pad * 2, bh = h - 46;
    x.save();
    x.shadowColor = 'rgba(20,26,34,.30)';
    x.shadowBlur = 14; x.shadowOffsetY = 5;
    x.fillStyle = light ? '#ffffff' : '#171b24';
    var r = 30;
    x.beginPath();
    x.moveTo(pad + r, pad);
    x.arcTo(pad + bw, pad, pad + bw, pad + bh, r);
    x.arcTo(pad + bw, pad + bh, pad, pad + bh, r);
    x.lineTo(pad + bw * 0.62, pad + bh);
    x.lineTo(pad + bw * 0.55, pad + bh + 22);
    x.lineTo(pad + bw * 0.42, pad + bh);
    x.arcTo(pad, pad + bh, pad, pad, r);
    x.arcTo(pad, pad, pad + bw, pad, r);
    x.closePath();
    x.fill();
    x.restore();
    x.lineWidth = 3;
    x.strokeStyle = light ? 'rgba(150,168,190,.55)' : 'rgba(245,197,66,.55)';
    x.stroke();

    var t = (text || '').trim();
    var fs = t.length > 12 ? 27 : 32;
    if (t.length > 26) fs = 23;
    x.font = '800 ' + fs + 'px system-ui, -apple-system, "Apple SD Gothic Neo", "Malgun Gothic", sans-serif';
    x.fillStyle = light ? '#2c3441' : '#f6e7c8';
    x.textAlign = 'center'; x.textBaseline = 'middle';
    var lines = [];
    var cur = '';
    for (var i = 0; i < t.length; i++) {
      var ch = t[i];
      if (x.measureText(cur + ch).width > bw - 46) { lines.push(cur); cur = ch; if (lines.length === 1) break; }
      else cur += ch;
    }
    if (cur) lines.push(cur);
    if (lines.length === 1 && t.length > 26) lines[0] = t.slice(0, 22) + '…';
    var ly = pad + bh / 2 - (lines.length - 1) * (fs * 0.6);
    lines.forEach(function (ln, i) { x.fillText(ln, w / 2, ly + i * fs * 1.2); });
    tex.needsUpdate = true;
  }

  /* ---------------- TV 화면 (움직이는 AI 말풍선 로고) ---------------- */
  function makeTVTex() {
    var tex = canvasTex(512, 304, function (x, w, h) {
      x.fillStyle = '#101a2b'; x.fillRect(0, 0, w, h);
    });
    return tex;
  }
  function drawTV(tex, t) {
    var c = tex._cv, x = tex._ctx, w = c.width, h = c.height;
    var g = x.createLinearGradient(0, 0, w, h);
    g.addColorStop(0, '#132340'); g.addColorStop(.55, '#0d1728'); g.addColorStop(1, '#101f38');
    x.fillStyle = g; x.fillRect(0, 0, w, h);
    // 은은한 격자
    x.strokeStyle = 'rgba(120,180,255,.06)'; x.lineWidth = 1;
    for (var i = 0; i < 12; i++) {
      x.beginPath(); x.moveTo(i * 46, 0); x.lineTo(i * 46, h); x.stroke();
    }
    for (var j = 0; j < 8; j++) {
      x.beginPath(); x.moveTo(0, j * 42); x.lineTo(w, j * 42); x.stroke();
    }
    var pulse = 1 + Math.sin(t * 2.2) * 0.035;
    var cx = w / 2, cy = h / 2 - 6;
    // 글로우
    var rg = x.createRadialGradient(cx, cy, 10, cx, cy, 150);
    rg.addColorStop(0, 'rgba(120,190,255,.42)');
    rg.addColorStop(1, 'rgba(120,190,255,0)');
    x.fillStyle = rg;
    x.beginPath(); x.arc(cx, cy, 150, 0, TAU); x.fill();

    // 말풍선 모양 로고
    x.save();
    x.translate(cx, cy);
    x.scale(pulse, pulse);
    x.fillStyle = '#ffffff';
    x.beginPath();
    var bw = 168, bh = 104, r = 28;
    x.moveTo(-bw / 2 + r, -bh / 2);
    x.arcTo(bw / 2, -bh / 2, bw / 2, bh / 2, r);
    x.arcTo(bw / 2, bh / 2, -bw / 2, bh / 2, r);
    x.lineTo(-18, bh / 2);
    x.lineTo(-30, bh / 2 + 26);
    x.lineTo(-46, bh / 2);
    x.arcTo(-bw / 2, bh / 2, -bw / 2, -bh / 2, r);
    x.arcTo(-bw / 2, -bh / 2, bw / 2, -bh / 2, r);
    x.closePath();
    x.fillStyle = 'rgba(255,255,255,.94)';
    x.fill();
    // 달 + 별
    x.fillStyle = '#2b6fd0';
    x.beginPath(); x.arc(-14, -4, 26, 0, TAU); x.fill();
    x.fillStyle = 'rgba(255,255,255,.94)';
    x.beginPath(); x.arc(-2, -12, 23, 0, TAU); x.fill();
    x.fillStyle = '#e8b53f';
    x.beginPath();
    for (var k = 0; k < 10; k++) {
      var rr = k % 2 ? 6 : 14;
      var aa = (k / 10) * TAU - Math.PI / 2;
      var px = 44 + Math.cos(aa) * rr, py = -6 + Math.sin(aa) * rr;
      if (k === 0) x.moveTo(px, py); else x.lineTo(px, py);
    }
    x.closePath(); x.fill();
    x.restore();

    // 점 3개 (타이핑)
    var dots = 3, active = Math.floor((t * 2) % 4);
    for (var d = 0; d < dots; d++) {
      x.fillStyle = d < active ? 'rgba(160,215,255,.95)' : 'rgba(120,160,210,.35)';
      x.beginPath();
      x.arc(cx - 34 + d * 34, h - 34, 8, 0, TAU);
      x.fill();
    }
    tex.needsUpdate = true;
  }

  /* =====================================================================
     씬 생성
     ===================================================================== */
  function buildScene(opts) {
    var sc = { kit: new SceneKit() };
    var scene = new THREE.Scene();
    sc.scene = scene;
    var night = opts.theme === 'night';
    var K = sc.kit;

    var shell = buildShell(sc, night);
    scene.add(shell);
    var g_city = shell._city;
    scene.add(buildTable(sc));

    /* 의자 + 마스코트 */
    var mascots = [], pickables = [], bubbles = [];
    var chairProto = buildChair(sc);
    var chars = opts.chars || [];
    var light = opts.bubbleLight !== false;

    chars.forEach(function (c, idx) {
      var sx = WX(c.hx != null ? c.hx : 300), sz = WZ(c.hy != null ? c.hy : 235);
      var near = Math.hypot((c.hx || 300) - 300, (c.hy || 235) - 235) < 205;
      if (near) {
        var chair = chairProto.clone();
        chair.position.set(sx, 0, sz);
        chair.scale.setScalar(0.92);
        chair.rotation.y = Math.atan2(-sx, -sz);
        scene.add(chair);
      }
      var st = STYLE[c.id] || FALLBACK[idx % FALLBACK.length];
      var color = c.color ? parseInt(String(c.color).replace('#', ''), 16) : 0x9db9dc;
      if (!STYLE[c.id]) color = color || 0x9db9dc;
      var m = buildMascot(sc, c.id, { shape: st.shape, eyes: st.eyes }, color);
      m.userData.charId = c.id;
      m.position.set(sx, 0, sz);
      scene.add(m);
      mascots.push({ id: c.id, obj: m, char: c, y: 0, yTarget: 0, rot: 0, rotTarget: 0, phase: Math.random() * TAU, blinkAt: 1 + Math.random() * 4 });
      pickables.push(m);

      if (!opts.mini) {
        var b = makeBubble();
        b.sprite.position.set(sx, 1.3, sz);
        scene.add(b.sprite);
        bubbles.push({ id: c.id, bubble: b, char: c, y: 1.3, op: 0, text: '' });
      }
    });
    sc.mascots = mascots;
    sc.bubbles = bubbles;
    sc.pickables = pickables;

    /* 책장 + TV */
    var tvTex = makeTVTex();
    drawTV(tvTex, 0);
    var shelf = buildShelfWall(sc, tvTex);
    scene.add(shelf);
    sc.tvTex = tvTex;
    sc.tvMat = shelf._tvMat;

    /* 라운지 (앞 오른쪽) */
    var lounge = buildLounge(sc);
    lounge.position.set(WX(492), 0, WZ(412));
    lounge.rotation.y = 0.85;
    scene.add(lounge);

    /* 코너 화분 */
    var plants = [
      [WX(48), WZ(415), 1.18],
      [WX(46), WZ(88), 1.0],
      [WX(215), WZ(438)? 0 : 0, 0]
    ];
    var plantSpots = [[48, 412, 1.2], [45, 96, 0.95], [232, 448, 1.05], [568, 412, 1.1], [566, 92, 0.9]];
    plantSpots.forEach(function (p) {
      var pl = buildPlant(sc, p[2]);
      pl.position.set(WX(p[0]), 0, WZ(p[1]));
      pl.rotation.y = Math.random() * TAU;
      scene.add(pl);
    });

    /* 바닥 접촉 그림자 (디오라마 느낌) */
    var shTex = radialShadowTex();
    var shMat = new THREE.MeshBasicMaterial({ map: shTex, transparent: true, depthWrite: false });
    var sh = new THREE.Mesh(new THREE.PlaneGeometry(9.2, 7.6), shMat);
    sh.rotation.x = -Math.PI / 2;
    sh.position.y = -0.53;
    sh.renderOrder = -1;
    scene.add(sh);
    sc.groundShadow = sh;

    /* 조명 */
    var hemi = new THREE.HemisphereLight(0xffffff, 0xd9cdbd, night ? 0.62 : 0.5);
    scene.add(hemi);
    var dir = new THREE.DirectionalLight(0xfff4e2, night ? 1.15 : 0.92);
    dir.position.set(4.6, 7.4, 5.2);
    dir.target.position.set(0, 0.4, 0);
    scene.add(dir.target);
    if (!opts.mini) {
      dir.castShadow = true;
      dir.shadow.mapSize.set(1024, 1024);
      dir.shadow.camera.left = -4.6; dir.shadow.camera.right = 4.6;
      dir.shadow.camera.top = 4.6; dir.shadow.camera.bottom = -4.6;
      dir.shadow.camera.near = 0.5; dir.shadow.camera.far = 22;
      dir.shadow.bias = -0.0009;
      dir.shadow.normalBias = 0.02;
    }
    scene.add(dir);
    var fill = new THREE.DirectionalLight(night ? 0x6d90d8 : 0xdceaf8, night ? 0.42 : 0.18);
    fill.position.set(-5.5, 3.4, -3.2);
    scene.add(fill);
    // 야간: TV 빛 + 따뜻한 조명
    var tvGlow = new THREE.PointLight(0x7fb8ff, night ? 2.0 : 0.0, 6.5, 2);
    tvGlow.position.set(0, 1.6, -1.85);
    scene.add(tvGlow);
    var warm = new THREE.PointLight(0xffcf8f, night ? 2.8 : 0.0, 8.5, 2);
    warm.position.set(0, 2.28, 0.7);
    scene.add(warm);
    sc.lights = { hemi: hemi, dir: dir, fill: fill, tvGlow: tvGlow, warm: warm };

    sc.setTheme = function (name) {
      var n = name === 'night';
      sc.kit.theme(name);
      hemi.intensity = n ? 0.62 : 0.5;
      hemi.color.setHex(n ? 0xb6c8ea : 0xffffff);
      dir.intensity = n ? 1.15 : 0.92;
      fill.intensity = n ? 0.42 : 0.18;
      tvGlow.intensity = n ? 2.0 : 0.0;
      warm.intensity = n ? 2.8 : 0.0;
      if (g_city && g_city.mats) {
        g_city.mats.forEach(function (m) {
          if (m._night !== n) {
            m._night = n;
            m.map = bldgTex(m._seed, n);
            m.needsUpdate = true;
          }
        });
        g_city.sky.color.setHex(n ? 0x0e1524 : 0xf0f5fb);
      }
      if (sc.bubbleNight !== n) {
        sc.bubbleNight = n;
        bubbles.forEach(function (b) { b.forced = true; });
      }
    };
    sc.bubbleNight = night;

    return sc;
  }

  /* =====================================================================
     인스턴스 (렌더러·카메라·제스처·애니메이션)
     ===================================================================== */
  function create(opts) {
    opts = opts || {};
    if (!global.THREE) return null;
    if (THREE.ColorManagement) THREE.ColorManagement.legacyMode = false;
    var canvas = opts.canvas;
    var wrap = opts.wrap || (canvas && canvas.parentNode);
    if (!canvas || !wrap) return null;

    var lowPx = (global.devicePixelRatio || 1) >= 1.75;
    var renderer;
    try {
      renderer = new THREE.WebGLRenderer({ canvas: canvas, antialias: !opts.mini && !lowPx, alpha: true, powerPreference: 'high-performance' });
    } catch (e) { return { failed: true }; }
    if (!renderer || !renderer.getContext()) return { failed: true };

    var dpr = Math.min(opts.mini ? 1.4 : 1.5, global.devicePixelRatio || 1);
    renderer.setPixelRatio(dpr);
    renderer.setClearAlpha(0);
    if (THREE.sRGBEncoding) renderer.outputEncoding = THREE.sRGBEncoding;
    renderer.toneMapping = THREE.NoToneMapping;
    renderer.toneMappingExposure = opts.theme === 'night' ? 0.98 : 1.0;
    renderer.shadowMap.enabled = !opts.mini;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    renderer.shadowMap.autoUpdate = false;
    renderer.shadowMap.needsUpdate = true;

    var sc = buildScene({
      chars: opts.chars || [],
      theme: opts.theme || 'day',
      mini: !!opts.mini
    });
    sc.setTheme(opts.theme || 'day');
    var scene = sc.scene;

    var cam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 60);
    var view = {
      target: new THREE.Vector3(0, 0.85, 0.05),
      yaw: Math.PI * 0.25,
      pitch: 0.62,
      zoom: 1,
      dTarget: new THREE.Vector3(0, 0.85, 0.05),
      dYaw: Math.PI * 0.25,
      dPitch: 0.62,
      dZoom: 1,
      fit: 1
    };
    var HERO = { target: new THREE.Vector3(0, 0.92, 0.05), yaw: Math.PI * 0.25, pitch: 0.56, zoom: 1 };

    function applyCam() {
      var r = 16;
      var cy = Math.sin(view.pitch), ch = Math.cos(view.pitch);
      cam.position.set(
        view.target.x + r * Math.sin(view.yaw) * ch,
        view.target.y + r * cy,
        view.target.z + r * Math.cos(view.yaw) * ch
      );
      cam.up.set(0, 1, 0);
      cam.lookAt(view.target);
      cam.zoom = view.zoom;
      cam.updateProjectionMatrix();
    }

    var W = 1, H = 1;
    function size() {
      var w = opts.mini ? (canvas.clientWidth || 360) : (wrap.clientWidth || canvas.clientWidth || 360);
      var h = opts.mini ? (canvas.clientHeight || 200) : (wrap.clientHeight || canvas.clientHeight || 400);
      if (!w || !h) return false;
      W = w; H = h;
      renderer.setSize(w, h, false);
      cam.left = -w / 2; cam.right = w / 2; cam.top = h / 2; cam.bottom = -h / 2;
      cam.updateProjectionMatrix();
      return true;
    }

    function computeFit(marginX, marginY) {
      /* 방 바닥/벽이 화면에 차지하는 폭·높이를 해석적으로 계산해 맞춤 */
      var th = view.yaw, ph = view.pitch;
      var rw = ROOM.x1 - ROOM.x0, rd = ROOM.z1 - ROOM.z0, rh = ROOM.h + 0.6;
      var hx = rw * Math.abs(Math.sin(th)) + rd * Math.abs(Math.cos(th));
      var vy = (rw * Math.abs(Math.cos(th)) + rd * Math.abs(Math.sin(th))) * Math.sin(ph) + rh * Math.cos(ph);
      var zx = (marginX || 0.94) * W / Math.max(0.001, hx);
      var zy = (marginY || 0.9) * H / Math.max(0.001, vy);
      return Math.min(zx, zy);
    }

    function homeView(instant) {
      view.dTarget.copy(opts.mini ? HERO.target : new THREE.Vector3(0, 0.88, 0.02));
      view.dYaw = opts.mini ? HERO.yaw : Math.PI * 0.25;
      view.dPitch = opts.mini ? HERO.pitch : perFramePitch;
      var portrait = !opts.mini && (H / Math.max(1, W)) > 1.25;
      view.dZoom = view.fit * (opts.mini ? 1.34 : (portrait ? 1.34 : 1.2));
      if (instant) {
        view.target.copy(view.dTarget); view.yaw = view.dYaw; view.pitch = view.dPitch; view.zoom = view.dZoom;
      }
    }

    function resize() {
      if (!size()) return;
      var ratio = H / Math.max(1, W);
      var wantPitch = opts.mini ? HERO.pitch : (ratio > 1.25 ? 0.82 : (ratio > 0.85 ? 0.7 : 0.6));
      if (!view.userTouched) { view.dPitch = wantPitch; perFramePitch = wantPitch; }
      if (!view.inited) applyCam();
      view.fit = computeFit(opts.mini ? 0.97 : 0.96, opts.mini ? 0.93 : 0.9);
      if (!view.inited) { homeView(true); view.pitch = perFramePitch; view.dPitch = perFramePitch; view.inited = true; }
      else { homeView(false); }
      maxZoom = view.fit * 4;
      minZoom = view.fit * 0.72;
    }
    var maxZoom = 10, minZoom = 0.2, perFramePitch = 0.62;

    /* ---------- 마스코트 갱신 ---------- */
    var tmpV = new THREE.Vector3();
    var clockStart = (global.performance && performance.now) ? performance.now() : Date.now();
    function nowSec() { return (((global.performance && performance.now) ? performance.now() : Date.now()) - clockStart) / 1000; }
    var lastT = 0;

    function updateMascots(t, dt) {
      for (var i = 0; i < sc.mascots.length; i++) {
        var M = sc.mascots[i], c = M.char, o = M.obj;
        var px = c.mx != null ? c.mx : (c.hx != null ? c.hx : 300);
        var py = c.my != null ? c.my : (c.hy != null ? c.hy : 235);
        var tx = WX(px), tz = WZ(py);
        var dx = tx - o.position.x, dz = tz - o.position.z;
        var dist = Math.sqrt(dx * dx + dz * dz);
        if (dist > 0.0008) {
          var k = opts.mini ? 1 : Math.min(1, dt * 7.5);
          o.position.x += dx * k; o.position.z += dz * k;
          M.rotTarget = Math.atan2(dx, dz);
          M.walking = dist > 0.06;
        } else {
          M.walking = false;
          if (c.mode === 'work') M.rotTarget = Math.atan2(o.position.x, o.position.z);
        }
        // 앉기/서기
        var seated = (c.mode === 'work') && !M.walking && Math.hypot((c.hx != null ? c.hx : 300) - 300, (c.hy != null ? c.hy : 235) - 235) < 185;
        M.yTarget = seated ? SEAT_Y : 0;
        M.y = lerp(M.y, M.yTarget, Math.min(1, dt * 7));
        var bob = M.walking ? Math.abs(Math.sin(t * 8 + M.phase)) * 0.045 : Math.sin(t * 1.5 + M.phase) * 0.006;
        o.position.y = M.y + bob;

        // 회전 스무딩 (최단 경로)
        var diff = M.rotTarget - M.rot;
        while (diff > Math.PI) diff -= TAU;
        while (diff < -Math.PI) diff += TAU;
        M.rot += diff * Math.min(1, dt * 6);
        o.rotation.y = M.rot;
        o.rotation.z = M.walking ? Math.sin(t * 8 + M.phase) * 0.05 : Math.sin(t * 1.2 + M.phase) * 0.022;

        // 숨쉬기
        var breath = 1 + Math.sin(t * 1.55 + M.phase) * 0.028;
        o.scale.set(1 / Math.sqrt(breath), breath, 1 / Math.sqrt(breath));

        // 눈 깜빡임
        var eg = o.userData.eyeGroup;
        if (eg) {
          if (t > M.blinkAt) {
            M.blinkT = 0.14;
            M.blinkAt = t + 2.2 + Math.random() * 4.2;
          }
          if (M.blinkT > 0) {
            M.blinkT -= dt;
            eg.scale.y = 0.12;
          } else eg.scale.y = 1;
        }
        // 고개 까딱임
        var face = o.userData.face;
        if (face) face.rotation.x = Math.sin(t * 0.9 + M.phase) * 0.08;
      }
    }

    function updateBubbles(t, dt) {
      if (!sc.bubbles.length) return;
      var night = opts.theme === 'night';
      for (var i = 0; i < sc.bubbles.length; i++) {
        var b = sc.bubbles[i], c = b.char;
        var M = null;
        for (var j = 0; j < sc.mascots.length; j++) if (sc.mascots[j].id === b.id) { M = sc.mascots[j]; break; }
        var on = !!c.bbOn && !!c.bbText;
        var txt = (c.bbText || '').slice(0, 40);
        if (on && (b.text !== txt || b.forced || b.night !== night)) {
          drawBubble(b.bubble.tex, txt, !night);
          b.text = txt; b.forced = false; b.night = night;
        }
        b.op = lerp(b.op, on ? 1 : 0, Math.min(1, dt * 6));
        b.bubble.sprite.material.opacity = b.op;
        var baseY = (M && M.y > 0.2) ? 1.42 : 1.02;
        b.y = lerp(b.y, baseY + (M ? M.obj.position.y - M.y : 0), Math.min(1, dt * 6));
        if (M) {
          b.bubble.sprite.position.set(M.obj.position.x, b.y + Math.sin(t * 1.7 + i) * 0.018, M.obj.position.z);
        }
      }
    }

    /* ---------- 선택 링 ---------- */
    var ringMat = new THREE.MeshBasicMaterial({ color: 0xffcf6a, transparent: true, opacity: 0, depthWrite: false });
    var ring = new THREE.Mesh(new THREE.RingGeometry(0.36, 0.44, 40), ringMat);
    ring.rotation.x = -Math.PI / 2;
    ring.renderOrder = 5;
    scene.add(ring);
    var selId = null;

    /* ---------- 렌더 루프 ---------- */
    var active = false, rafId = 0, lastMs = 0, tvAcc = 0, shadowAcc = 0;

    function frame(ms) {
      rafId = requestAnimationFrame(frame);
      if (!active) { lastMs = ms; return; }
      if (global.document && document.visibilityState === 'hidden') { lastMs = ms; return; }
      var dt = lastMs ? Math.min(0.05, (ms - lastMs) / 1000) : 0.016;
      lastMs = ms;
      var t = nowSec();

      // 카메라 스무딩
      var kk = 1 - Math.pow(0.0016, dt);
      view.target.lerp(view.dTarget, kk);
      view.yaw = lerp(view.yaw, view.dYaw, kk);
      view.pitch = lerp(view.pitch, view.dPitch, kk);
      view.zoom = lerp(view.zoom, view.dZoom, kk);
      applyCam();

      updateMascots(t, dt);
      updateBubbles(t, dt);

      // TV 애니메이션
      tvAcc += dt;
      if (tvAcc > 0.08) { tvAcc = 0; drawTV(sc.tvTex, t); }

      // 그림자는 5fps 로만 갱신 (모바일 부하 절감)
      shadowAcc += dt;
      if (shadowAcc > 0.2) { shadowAcc = 0; renderer.shadowMap.needsUpdate = true; }

      // 선택 링
      if (selId) {
        for (var i = 0; i < sc.mascots.length; i++) {
          if (sc.mascots[i].id === selId) {
            var m = sc.mascots[i];
            ring.position.set(m.obj.position.x, 0.012, m.obj.position.z);
            ringMat.opacity = lerp(ringMat.opacity, 0.85, Math.min(1, dt * 8));
            var pulse = 1 + Math.sin(t * 4) * 0.05;
            ring.scale.setScalar(pulse);
            break;
          }
        }
      } else {
        ringMat.opacity = lerp(ringMat.opacity, 0, Math.min(1, dt * 8));
      }

      renderer.render(scene, cam);
    }

    /* ---------- 제스처 (드래그 회전 · 핀치/휠 줌 · 탭 선택) ---------- */
    var ptrs = {}, start = null, pinch = null, moved = false;
    var ray = new THREE.Raycaster();
    var ndc = new THREE.Vector2();

    function pick(clientX, clientY) {
      var r = canvas.getBoundingClientRect();
      ndc.x = ((clientX - r.left) / r.width) * 2 - 1;
      ndc.y = -((clientY - r.top) / r.height) * 2 + 1;
      ray.setFromCamera(ndc, cam);
      var hits = ray.intersectObjects(sc.pickables, true);
      if (!hits.length) return null;
      var o = hits[0].object;
      while (o && !o.userData.charId) o = o.parent;
      return o ? o.userData.charId : null;
    }

    function bindEvents() {
      if (opts.mini || opts.interactive === false) return;
      var el = wrap;

      el.addEventListener('pointerdown', function (e) {
        if (e.target.closest && e.target.closest('.zoomctl,.motionctl,.mapbadge,.mapcard,.maphint')) return;
        try { el.setPointerCapture(e.pointerId); } catch (err) {}
        ptrs[e.pointerId] = { x: e.clientX, y: e.clientY };
        var ids = Object.keys(ptrs);
        if (ids.length === 1) {
          start = { x: e.clientX, y: e.clientY, yaw: view.dYaw, pitch: view.dPitch };
          moved = false;
        } else if (ids.length === 2) {
          var a = ptrs[ids[0]], b = ptrs[ids[1]];
          pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, zoom: view.dZoom };
          start = null;
        }
      });

      el.addEventListener('pointermove', function (e) {
        if (!ptrs[e.pointerId]) return;
        ptrs[e.pointerId] = { x: e.clientX, y: e.clientY };
        var ids = Object.keys(ptrs);
        if (ids.length >= 2 && pinch) {
          var a = ptrs[ids[0]], b = ptrs[ids[1]];
          var d = Math.hypot(a.x - b.x, a.y - b.y) || 1;
          view.dZoom = clamp(pinch.zoom * (d / pinch.d), minZoom, maxZoom);
          moved = true;
        } else if (start) {
          var dx = e.clientX - start.x, dy = e.clientY - start.y;
          if (Math.abs(dx) + Math.abs(dy) > 5) moved = true;
          if (moved) {
            view.userTouched = true;
            view.dYaw = start.yaw - dx * 0.0062;
            view.dPitch = clamp(start.pitch + dy * 0.0042, 0.2, 1.06);
          }
        }
      });

      function up(e) {
        var wasMoved = moved, wasPinch = !!pinch;
        delete ptrs[e.pointerId];
        if (Object.keys(ptrs).length === 0) {
          pinch = null;
          if (!wasMoved && !wasPinch && start) {
            var id = pick(e.clientX, e.clientY);
            if (id && opts.onPickChar) opts.onPickChar(id);
            else if (!id && opts.onPickEmpty) opts.onPickEmpty();
          }
          start = null;
        }
      }
      el.addEventListener('pointerup', up);
      el.addEventListener('pointercancel', up);

      el.addEventListener('wheel', function (e) {
        e.preventDefault();
        view.dZoom = clamp(view.dZoom * (e.deltaY < 0 ? 1.12 : 0.9), minZoom, maxZoom);
      }, { passive: false });
    }

    /* ---------- 공개 API ---------- */
    var api = {
      ok: true,
      resize: resize,
      setTheme: function (name) {
        opts.theme = name;
        sc.setTheme(name);
        renderer.toneMappingExposure = name === 'night' ? 0.98 : 1.0;
      },
      setActive: function (on) {
        active = !!on;
        lastMs = 0;
      },
      zoom: function (f) {
        view.dZoom = clamp(view.dZoom * f, minZoom, maxZoom);
      },
      reset: function () { homeView(false); },
      select: function (id) { selId = id || null; },
      focusZone: function (key) {
        var P = {
          meet:   { t: new THREE.Vector3(0, 0.8, 0.15), yaw: Math.PI * 0.25, pitch: 0.56, z: 1.55 },
          jihwi:  { t: new THREE.Vector3(-0.35, 1.0, -1.05), yaw: Math.PI * 0.22, pitch: 0.5, z: 1.75 },
          lounge: { t: new THREE.Vector3(WX(500), 0.55, WZ(310)), yaw: Math.PI * 0.2, pitch: 0.5, z: 1.75 }
        }[key] || null;
        if (!P) return;
        view.dTarget.copy(P.t);
        view.dYaw = P.yaw; view.dPitch = P.pitch;
        view.dZoom = view.fit * P.z;
      },
      focusPoint: function (px, py, zoomK) {
        view.dTarget.set(WX(px), 0.62, WZ(py));
        view.dZoom = view.fit * (zoomK || 1.7);
      },
      screenPos: function (id) {
        for (var i = 0; i < sc.mascots.length; i++) {
          if (sc.mascots[i].id === id) {
            var v = sc.mascots[i].obj.position.clone().project(cam);
            var r = canvas.getBoundingClientRect();
            return { x: (v.x + 1) / 2 * r.width, y: (1 - v.y) / 2 * r.height };
          }
        }
        return null;
      },
      renderer: renderer
    };

    if (!size()) { /* 첫 레이아웃 전 */ }
    resize();
    bindEvents();
    applyCam();
    rafId = requestAnimationFrame(frame);

    return api;
  }

  global.OfficeDiorama = {
    create: create,
    supported: function () {
      try {
        var c = document.createElement('canvas');
        return !!(global.WebGLRenderingContext && (c.getContext('webgl') || c.getContext('experimental-webgl')));
      } catch (e) { return false; }
    }
  };
})(window);
