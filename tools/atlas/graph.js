/* graph.js —— /3d/、/2d/ 多彩知识图谱。源文件 tools/atlas/graph.js，构建时带哈希发布到 /graph/。
   Canvas 2D 手写投影，没有任何依赖。坐标在 build_graph.py 里算好，这里只负责画、转、找、点。
   画法：每帧按「学科颜色 × 深度」分桶，每桶一条路径一次填充；连线按深度分三桶各描一次。 */
(function () {
  'use strict';
  var D = window.OKA_GRAPH;
  var root = document.documentElement;
  var IS3D = root.getAttribute('data-mode') !== '2d';
  var EMBED = /(?:^|[?&])embed=1(?:&|$)/.test(location.search.slice(1));
  if (EMBED) root.classList.add('is-embed');
  function $(s, el) { return (el || document).querySelector(s); }
  function $$(s, el) { return Array.prototype.slice.call((el || document).querySelectorAll(s)); }
  var stage = $('#g-stage'), cv = $('#g-canvas'), ctx = cv.getContext('2d');
  var axisEl = $('#g-axis'), tip = $('#g-tip'), loading = $('#g-loading');
  if (!D) { loading.textContent = '数据没有载入，请刷新重试。'; return; }

  // ---------- 数据 ----------
  var N = D.id.length, S = D.S, NS = S.length;
  var ID = D.id.map(function (s) { return 'ca_' + s; });
  var T = D.t, SUB = Int16Array.from(D.s), OUT = D.o;
  var GF = new Int8Array(N), GT = new Int8Array(N), STM = new Uint8Array(N);
  var byId = new Map();
  for (var i = 0; i < N; i++) {
    byId.set(ID[i], i);
    GF[i] = Math.floor(D.g[i] / 100); GT[i] = D.g[i] % 100;
    STM[i] = (GF[i] <= 6 ? 1 : 0) | (GF[i] <= 9 && GT[i] >= 7 ? 2 : 0) | (GT[i] >= 10 ? 4 : 0);
  }
  var P = new Float32Array(N * 3), src = IS3D ? D.p3 : D.p2;
  for (i = 0; i < N; i++) {
    if (IS3D) { P[i * 3] = src[i * 3]; P[i * 3 + 1] = src[i * 3 + 1]; P[i * 3 + 2] = src[i * 3 + 2]; }
    else { P[i * 3] = src[i * 2]; P[i * 3 + 1] = src[i * 2 + 1]; }
  }
  var NE = D.e.length / 3, EA = new Int32Array(NE), EB = new Int32Array(NE), EH = new Uint8Array(NE);
  var PRE = [], POST = [], REL = [];
  for (i = 0; i < N; i++) { PRE.push([]); POST.push([]); REL.push([]); }
  for (i = 0; i < NE; i++) {
    EA[i] = D.e[i * 3]; EB[i] = D.e[i * 3 + 1]; EH[i] = D.e[i * 3 + 2];
    PRE[EB[i]].push(i); POST[EA[i]].push(i);
  }
  var NR = D.r.length / 2, RA = new Int32Array(NR), RB = new Int32Array(NR);
  for (i = 0; i < NR; i++) { RA[i] = D.r[i * 2]; RB[i] = D.r[i * 2 + 1]; REL[RA[i]].push(RB[i]); REL[RB[i]].push(RA[i]); }
  var R0 = new Float32Array(N);
  for (i = 0; i < N; i++) R0[i] = 1.25 + Math.sqrt(OUT[i]) * 0.6;
  // 学段分界的参考圆环：半径取这一层附近的点离中轴的 96 分位，跟着图的真实轮廓走
  var RINGS = [[0.5, 0.10], [6.5, 0.16], [9.5, 0.16], [12.5, 0.10]].map(function (r) {
    var y = (r[0] - 6.5) * 150, ds = [];
    for (var k = 0; k < N; k++) if (Math.abs(P[k * 3 + 1] - y) < 90) ds.push(Math.hypot(P[k * 3], P[k * 3 + 2]));
    ds.sort(function (a, b) { return a - b; });
    return [r[0], r[1], (ds.length ? ds[Math.floor(ds.length * 0.96)] : 600) * 1.06];
  });
  var subjCount = new Array(NS).fill(0);
  for (i = 0; i < N; i++) subjCount[SUB[i]]++;

  var CN = ['', '一', '二', '三', '四', '五', '六', '七', '八', '九'];
  var GNAME = function (g) { return g >= 10 ? ['高一', '高二', '高三'][g - 10] : CN[g] + '年级'; };
  var COURSE = ['', '必修', '选择性必修', '选修'];
  function gradeText(k) {
    var f = GF[k], t = GT[k] || f, s;
    if (!f) return '年级未定';
    if (f === t) s = GNAME(f);
    else if (f === 10 && t === 12) s = '高中';
    else if (f >= 10) s = GNAME(f) + '–' + GNAME(t);
    else if (t >= 10) s = f + ' 年级–' + GNAME(t);
    else s = f + '–' + t + ' 年级';
    if (D.c[k]) s += ' · ' + COURSE[D.c[k]];
    return s;
  }
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function color(k) { return S[SUB[k]][2]; }
  function rgb(hex) { var n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; }

  // ---------- 设备与状态 ----------
  var coarse = window.matchMedia && matchMedia('(pointer: coarse)').matches;
  var reduced = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  var lowPerf = coarse || (navigator.hardwareConcurrency || 8) <= 4 || (navigator.deviceMemory || 8) <= 4;
  var DPR = 1, SW = 0, SH = 0, AX = 0, BASE = 1;
  var CAM = 3200, YAW0 = -0.42, PITCH0 = 0.17;
  var cam = { yaw: YAW0, pitch: IS3D ? PITCH0 : 0, zoom: 1, px: 0, py: 0 };
  var subjOn = new Array(NS).fill(true), stageOn = [true, true, true];
  var showRel = false, focus = -1, bandFocus = 0, sel = -1, hover = -1, backStack = [];
  var vis = new Uint8Array(N), visE = new Int32Array(NE), nVisE = 0;
  var SX = new Float32Array(N), SY = new Float32Array(N), SZ = new Float32Array(N), SK = new Float32Array(N), RAD = new Float32Array(N);
  var lit = new Uint8Array(N);   // 1 选中 2 要先会的 3 接着学的 4 同主题
  var interacting = false, autoRot = IS3D && !reduced && !lowPerf, tween = null, dirty = true, lastT = 0;
  var onScreen = true, slowFrames = 0;

  function isMobile() { return innerWidth <= 760; }
  function axisW() { return EMBED ? (isMobile() ? 50 : 64) : (isMobile() ? 54 : 76); }

  // ---------- 尺寸 ----------
  function resize() {
    var r = stage.getBoundingClientRect();
    SW = Math.max(1, r.width); SH = Math.max(1, r.height);
    DPR = Math.min(window.devicePixelRatio || 1, lowPerf ? 1.5 : 2);
    cv.width = Math.round(SW * DPR); cv.height = Math.round(SH * DPR);
    AX = axisW();
    var aw = SW - AX - RZ() - 16, ah = SH - 40;
    if (IS3D) BASE = Math.min(ah / 2050, aw / (SH > SW * 1.2 ? 1560 : 1780));
    else BASE = Math.min(ah / 1880, aw / 3460);
    BASE = Math.max(0.02, BASE);
    dirty = true;
  }
  function centerX() { return AX + (SW - AX - RZ()) / 2; }
  function RZ() { return isMobile() ? 0 : 56; }   // 右下角缩放按钮占的宽度
  function insetBottom() {
    var d = $('#g-drawer');
    return (isMobile() && !d.hidden) ? d.getBoundingClientRect().height : 0;
  }

  // ---------- 投影 ----------
  function projectAll(c) {
    var f = BASE * c.zoom, cx = centerX() + c.px, cy = SH / 2 + c.py;
    if (IS3D) {
      var sy = Math.sin(c.yaw), cyw = Math.cos(c.yaw), sp = Math.sin(c.pitch), cp = Math.cos(c.pitch);
      for (var k = 0; k < N; k++) {
        var x = P[k * 3], y = -P[k * 3 + 1], z = P[k * 3 + 2];
        var X = x * cyw - z * sy, Z0 = x * sy + z * cyw;
        var Y = y * cp - Z0 * sp, Z = y * sp + Z0 * cp;
        var s = CAM / Math.max(200, CAM + Z);
        SX[k] = cx + X * f * s; SY[k] = cy + Y * f * s; SZ[k] = Z; SK[k] = s;
      }
    } else {
      for (var j = 0; j < N; j++) { SX[j] = cx + P[j * 3] * f; SY[j] = cy - P[j * 3 + 1] * f; SZ[j] = 0; SK[j] = 1; }
    }
  }
  /** 单个世界坐标点 → 屏幕坐标（相对画布左上） */
  function proj(x, y, z, c) {
    var f = BASE * c.zoom, cx = centerX() + c.px, cy = SH / 2 + c.py;
    if (!IS3D) return [cx + x * f, cy - y * f, 0];
    y = -y;
    var sy = Math.sin(c.yaw), cyw = Math.cos(c.yaw), sp = Math.sin(c.pitch), cp = Math.cos(c.pitch);
    var X = x * cyw - z * sy, Z0 = x * sy + z * cyw, Y = y * cp - Z0 * sp, Z = y * sp + Z0 * cp;
    var s = CAM / Math.max(200, CAM + Z);
    return [cx + X * f * s, cy + Y * f * s, Z];
  }
  function wy(g) { return (g - 6.5) * 150; }

  // ---------- 可见性与高亮 ----------
  function refilter() {
    var n = 0;
    for (var k = 0; k < N; k++) {
      var m = STM[k], st = (m & 1 && stageOn[0]) || (m & 2 && stageOn[1]) || (m & 4 && stageOn[2]);
      vis[k] = subjOn[SUB[k]] && st ? 1 : 0;
      if (vis[k]) n++;
    }
    nVisE = 0;
    for (var e = 0; e < NE; e++) if (vis[EA[e]] && vis[EB[e]]) visE[nVisE++] = e;
    $('#g-count').textContent = '图上显示 ' + n.toLocaleString() + ' / ' + N.toLocaleString() + ' 个能力点';
    dirty = true;
  }
  function relight() {
    lit.fill(0);
    if (sel < 0) return;
    PRE[sel].forEach(function (e) { lit[EA[e]] = 2; });
    POST[sel].forEach(function (e) { lit[EB[e]] = 3; });
    REL[sel].forEach(function (j) { if (!lit[j]) lit[j] = 4; });
    lit[sel] = 1;
  }

  // ---------- 画 ----------
  var EDGE_RGB = '140,170,235';
  var buckets = [];
  for (i = 0; i < NS * 8; i++) buckets.push([]);
  function nodeScale() { return Math.min(3.2, Math.pow(cam.zoom, 0.6)) * Math.max(0.75, Math.min(1.3, Math.sqrt(SW * SH) / 880)); }

  function draw() {
    var t0 = performance.now();
    ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    ctx.clearRect(0, 0, SW, SH);
    projectAll(cam);
    guides();
    var hi = sel >= 0, fo = focus;
    var zmin = -1100, zspan = 2200;
    var thin = lowPerf && interacting;
    // 连线：普通 / 必须先会 × 三档深度
    var eb = [[], [], [], [], [], []], ed = [];
    for (var q = 0; q < nVisE; q++) {
      var e = visE[q], a = EA[e], b = EB[e];
      if (hi && (a === sel || b === sel)) continue;
      if (thin && !EH[e]) continue;
      if (lowPerf && !EH[e] && (e & 1)) continue;   // 低性能设备：普通连线只画一半
      if ((fo >= 0 && SUB[a] !== fo && SUB[b] !== fo) || (bandFocus && !(STM[a] & bandFocus) && !(STM[b] & bandFocus))) { ed.push(e); continue; }
      var tz = IS3D ? ((SZ[a] + SZ[b]) / 2 - zmin) / zspan : 0;
      var bi = tz < 0.36 ? 0 : tz < 0.64 ? 1 : 2;
      eb[bi + (EH[e] ? 3 : 0)].push(e);
    }
    var dimK = hi ? 0.22 : 1;
    var AL = [0.24, 0.16, 0.09, 0.5, 0.34, 0.2];
    ctx.lineWidth = 0.75;
    for (var bk = 0; bk < 6; bk++) {
      var L = eb[bk]; if (!L.length) continue;
      ctx.strokeStyle = 'rgba(' + EDGE_RGB + ',' + (AL[bk] * dimK).toFixed(3) + ')';
      ctx.lineWidth = bk >= 3 ? 1 : 0.75;
      ctx.beginPath();
      for (var u = 0; u < L.length; u++) { ctx.moveTo(SX[EA[L[u]]], SY[EA[L[u]]]); ctx.lineTo(SX[EB[L[u]]], SY[EB[L[u]]]); }
      ctx.stroke();
    }
    if (ed.length) {
      ctx.strokeStyle = 'rgba(' + EDGE_RGB + ',0.025)'; ctx.lineWidth = 0.75; ctx.beginPath();
      for (u = 0; u < ed.length; u++) { ctx.moveTo(SX[EA[ed[u]]], SY[EA[ed[u]]]); ctx.lineTo(SX[EB[ed[u]]], SY[EB[ed[u]]]); }
      ctx.stroke();
    }
    // 同主题相关：虚线
    if (showRel && !thin) {
      ctx.save(); ctx.setLineDash([3, 4]); ctx.lineWidth = 1;
      ctx.strokeStyle = 'rgba(255,224,138,' + (hi ? 0.12 : 0.42) + ')'; ctx.beginPath();
      for (u = 0; u < NR; u++) {
        var ra = RA[u], rb = RB[u];
        if (!vis[ra] || !vis[rb] || (hi && (ra === sel || rb === sel))) continue;
        ctx.moveTo(SX[ra], SY[ra]); ctx.lineTo(SX[rb], SY[rb]);
      }
      ctx.stroke(); ctx.restore();
    }
    // 点：学科 × 深度 × 是否压暗，分桶批绘
    var ns = nodeScale();
    for (var z = 0; z < buckets.length; z++) buckets[z].length = 0;
    for (var k = 0; k < N; k++) {
      if (!vis[k]) { RAD[k] = 0; continue; }
      var dim = (hi && !lit[k]) || (!(hi && lit[k]) && ((fo >= 0 && SUB[k] !== fo) || (bandFocus && !(STM[k] & bandFocus)))) ? 1 : 0;
      var db = IS3D ? Math.max(0, Math.min(3, ((SZ[k] - zmin) / zspan * 4) | 0)) : 0;
      RAD[k] = Math.max(0.9, R0[k] * ns * SK[k]);
      buckets[(dim * 4 + (3 - db)) * NS + SUB[k]].push(k);
    }
    var bgc = '#0b1230';
    for (var dimP = 1; dimP >= 0; dimP--) {
      if (dimP === 0) litEdges();
      for (var d4 = 0; d4 < 4; d4++) {
        for (var s = 0; s < NS; s++) {
          var B = buckets[(dimP * 4 + d4) * NS + s]; if (!B.length) continue;
          var al = dimP ? (hi ? 0.2 : 0.13) : (1 - (3 - d4) * 0.13);
          ctx.globalAlpha = al; ctx.fillStyle = S[s][2];
          ctx.beginPath();
          var big = false;
          for (u = 0; u < B.length; u++) {
            var n = B[u], r = RAD[n], x = SX[n], y = SY[n];
            if (r < 1.6) { ctx.rect(x - r, y - r, r * 2, r * 2); }
            else { ctx.moveTo(x + r, y); ctx.arc(x, y, r, 0, 6.2832); if (r > 2.6) big = true; }
          }
          if (big && !dimP && !thin) { ctx.strokeStyle = bgc; ctx.lineWidth = 1; ctx.stroke(); }
          ctx.fill();
        }
      }
    }
    ctx.globalAlpha = 1;
    // 选中、悬停
    if (sel >= 0 && vis[sel]) ring(sel, '#ffffff', 2, 6);
    if (hover >= 0 && hover !== sel && vis[hover]) ring(hover, 'rgba(255,255,255,.85)', 1.5, 4);
    axis();
    var dt = performance.now() - t0;
    if (!lowPerf) { slowFrames = dt > 34 ? slowFrames + 1 : Math.max(0, slowFrames - 1); if (slowFrames > 8) { lowPerf = true; autoRot = false; resize(); } }
  }
  function litEdges() {
    if (sel < 0) return;
    ctx.lineWidth = 1.6;
    ctx.strokeStyle = 'rgba(255,200,87,.85)'; ctx.beginPath();
    PRE[sel].forEach(function (e) { if (vis[EA[e]]) { ctx.moveTo(SX[EA[e]], SY[EA[e]]); ctx.lineTo(SX[sel], SY[sel]); } });
    ctx.stroke();
    ctx.strokeStyle = 'rgba(95,211,255,.8)'; ctx.beginPath();
    POST[sel].forEach(function (e) { if (vis[EB[e]]) { ctx.moveTo(SX[sel], SY[sel]); ctx.lineTo(SX[EB[e]], SY[EB[e]]); } });
    ctx.stroke();
    if (REL[sel].length) {
      ctx.save(); ctx.setLineDash([3, 4]); ctx.lineWidth = 1.4; ctx.strokeStyle = 'rgba(255,224,138,.8)'; ctx.beginPath();
      REL[sel].forEach(function (j) { if (vis[j]) { ctx.moveTo(SX[sel], SY[sel]); ctx.lineTo(SX[j], SY[j]); } });
      ctx.stroke(); ctx.restore();
    }
  }
  function ring(k, col, w, pad) {
    var r = Math.max(RAD[k], 2.5);
    ctx.fillStyle = color(k); ctx.beginPath(); ctx.arc(SX[k], SY[k], Math.max(r, 3.5), 0, 6.2832); ctx.fill();
    ctx.strokeStyle = col; ctx.lineWidth = w; ctx.beginPath(); ctx.arc(SX[k], SY[k], r + pad, 0, 6.2832); ctx.stroke();
  }
  // 参考线：3D 画学段分界的圆环和中轴；2D 画年级横线和学科名
  function guides() {
    ctx.lineWidth = 1;
    if (IS3D) {
      for (var q = 0; q < RINGS.length; q++) {
        var y = wy(RINGS[q][0]), rr = RINGS[q][2]; ctx.strokeStyle = 'rgba(160,185,240,' + RINGS[q][1] + ')'; ctx.beginPath();
        for (var a = 0; a <= 64; a++) {
          var th = a / 64 * 6.2832, p = proj(Math.cos(th) * rr, y, Math.sin(th) * rr, cam);
          if (a) ctx.lineTo(p[0], p[1]); else ctx.moveTo(p[0], p[1]);
        }
        ctx.stroke();
      }
      var p0 = proj(0, wy(0.5), 0, cam), p1 = proj(0, wy(12.5), 0, cam);
      ctx.strokeStyle = 'rgba(160,185,240,.12)'; ctx.beginPath(); ctx.moveTo(p0[0], p0[1]); ctx.lineTo(p1[0], p1[1]); ctx.stroke();
    } else {
      var x0 = proj(-1720, 0, 0, cam)[0], x1 = proj(1720, 0, 0, cam)[0];
      for (var g = 0; g <= 12; g++) {
        var yy = proj(0, wy(g + 0.5), 0, cam)[1], strong = g === 0 || g === 6 || g === 9 || g === 12;
        ctx.strokeStyle = 'rgba(160,185,240,' + (strong ? 0.18 : 0.06) + ')';
        ctx.beginPath(); ctx.moveTo(x0, yy); ctx.lineTo(x1, yy); ctx.stroke();
      }
      var yb = proj(0, wy(0.5), 0, cam)[1] + 14;
      ctx.font = '11.5px "Mona Sans", -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif';
      ctx.textAlign = 'center'; ctx.textBaseline = 'top';
      for (var s = 0; s < NS; s++) {
        if (!subjOn[s]) continue;
        var c0 = proj(D.col[s][0], 0, 0, cam)[0], c1 = proj(D.col[s][1], 0, 0, cam)[0], tw = ctx.measureText(S[s][1]).width;
        if (c1 - c0 < tw + 4 || yb > SH - 4) continue;
        ctx.fillStyle = S[s][2]; ctx.globalAlpha = focus >= 0 && focus !== s ? 0.3 : 0.9;
        ctx.fillText(S[s][1], (c0 + c1) / 2, yb);
      }
      ctx.globalAlpha = 1;
    }
  }
  // 年级轴：1–12 年级都标，挤的时候隔一个标
  var axisBuilt = false, axisEls = [], stageEls = [];
  function axis() {
    if (!axisBuilt) {
      var h = '';
      for (var g = 1; g <= 12; g++) h += '<div class="gl">' + (g <= 9 ? g + ' 年级' : ['高一', '高二', '高三'][g - 10]) + '</div>';
      h += '<div class="gs">小学</div><div class="gs">初中</div><div class="gs">高中</div>';
      axisEl.innerHTML = h; axisEls = $$('.gl', axisEl); stageEls = $$('.gs', axisEl); axisBuilt = true;
    }
    var ys = [];
    for (var k = 1; k <= 12; k++) ys.push(proj(0, wy(k), 0, cam)[1]);
    var gap = Math.abs(ys[0] - ys[1]), every = gap < 8 ? 3 : gap < 12 ? 2 : 1;
    for (k = 0; k < 12; k++) {
      var y = ys[k], show = y > 8 && y < SH - 8 && k % every === 0;
      axisEls[k].style.top = y.toFixed(1) + 'px';
      axisEls[k].style.display = show ? '' : 'none';
    }
    var bands = [[0.5, 6.5], [6.5, 9.5], [9.5, 12.5]];
    for (k = 0; k < 3; k++) {
      var a = proj(0, wy(bands[k][1]), 0, cam)[1] + 2, b = proj(0, wy(bands[k][0]), 0, cam)[1] - 2;
      var top = Math.max(4, a), bot = Math.min(SH - 4, b);
      stageEls[k].style.top = top + 'px'; stageEls[k].style.height = Math.max(0, bot - top) + 'px';
      stageEls[k].style.display = bot - top > 30 ? '' : 'none';
    }
  }

  // ---------- 动画循环 ----------
  function frame(now) {
    requestAnimationFrame(frame);
    var dt = Math.min(64, now - (lastT || now)); lastT = now;
    if (tween) {
      var p = Math.min(1, (now - tween.t0) / tween.ms), e = p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;
      for (var key in tween.to) cam[key] = tween.from[key] + (tween.to[key] - tween.from[key]) * e;
      if (p >= 1) tween = null;
      dirty = true;
    } else if (autoRot && onScreen && !interacting && sel < 0 && !document.hidden) {
      cam.yaw += dt * 0.00005; dirty = true;
    }
    if (dirty && onScreen) { dirty = false; draw(); }
  }
  function stopAuto() { autoRot = false; }
  function tweenTo(to, ms) {
    if (reduced) { for (var k in to) cam[k] = to[k]; tween = null; dirty = true; return; }
    var from = {}, t2 = {};
    for (var key in to) { from[key] = cam[key]; t2[key] = to[key]; }
    if ('yaw' in t2) { var d = ((t2.yaw - from.yaw) % 6.2832 + 9.4248) % 6.2832 - 3.1416; t2.yaw = from.yaw + d; }
    tween = { from: from, to: t2, t0: performance.now(), ms: ms || 650 };
  }
  /** 计算一个相机，让一组点填满可用区域 */
  function fitCam(list, opt) {
    opt = opt || {};
    var c = { yaw: opt.yaw != null ? opt.yaw : cam.yaw, pitch: opt.pitch != null ? opt.pitch : cam.pitch, zoom: 1, px: 0, py: 0 };
    if (!list.length) return c;
    var x0 = 1e9, x1 = -1e9, y0 = 1e9, y1 = -1e9;
    for (var q = 0; q < list.length; q++) {
      var k = list[q], p = proj(P[k * 3], P[k * 3 + 1], P[k * 3 + 2], c);
      if (p[0] < x0) x0 = p[0]; if (p[0] > x1) x1 = p[0]; if (p[1] < y0) y0 = p[1]; if (p[1] > y1) y1 = p[1];
    }
    var aw = SW - AX - RZ() - 24, ah = SH - insetBottom() - 40, fill = opt.fill || 0.9;
    var z = Math.min(aw * (opt.fillW || fill) / Math.max(20, x1 - x0), ah * fill / Math.max(20, y1 - y0));
    z = Math.max(0.4, Math.min(opt.max || 8, z));
    var bx = (x0 + x1) / 2 - centerX(), by = (y0 + y1) / 2 - SH / 2;
    c.zoom = z; c.px = -bx * z; c.py = -by * z - insetBottom() / 2;
    return c;
  }
  function centerOn(k, zoom) {
    var c = { yaw: cam.yaw, pitch: cam.pitch, zoom: zoom || cam.zoom, px: 0, py: 0 };
    var p = proj(P[k * 3], P[k * 3 + 1], P[k * 3 + 2], c);
    c.px = centerX() - p[0]; c.py = (SH - insetBottom()) / 2 - p[1];
    tweenTo(c, 700);
  }
  function view(name) {
    stopAuto();
    if (name === 'all') {
      setFocus(-1); bandFocus = 0;
      tweenTo({ yaw: IS3D ? YAW0 : 0, pitch: IS3D ? PITCH0 : 0, zoom: 1, px: 0, py: -insetBottom() / 2 }, 750);
      return;
    }
    var list = [];
    for (var k = 0; k < N; k++) {
      if (!vis[k]) continue;
      if (name === 'primary' ? GT[k] <= 6 : name === 'middle' ? GF[k] >= 7 && GT[k] <= 9 : GF[k] >= 10) list.push(k);
    }
    bandFocus = { primary: 1, middle: 2, high: 4 }[name]; dirty = true;
    tweenTo(fitCam(list, { pitch: IS3D ? 0.3 : 0, fill: 0.9, fillW: 1.25 }), 750);
  }
  function setFocus(s) {
    focus = s;
    $('#g-focus').value = s >= 0 ? String(s) : '';
    dirty = true;
  }
  function focusSubject(s) {
    stopAuto();
    if (s < 0) { setFocus(-1); return; }
    if (!subjOn[s]) { subjOn[s] = true; syncSubjects(); refilter(); }
    setFocus(s); bandFocus = 0;
    var list = [], yaw = cam.yaw;
    for (var k = 0; k < N; k++) if (SUB[k] === s && vis[k]) list.push(k);
    if (IS3D) { var m = (D.sect[s][0] + D.sect[s][1]) / 2; yaw = -Math.PI / 2 - m; }
    tweenTo(fitCam(list, { yaw: yaw, pitch: IS3D ? 0.18 : 0, fill: 0.86 }), 800);
  }

  // ---------- 拾取 ----------
  function pick(mx, my, touch) {
    var best = -1, bd = 1e9;
    for (var k = 0; k < N; k++) {
      if (!vis[k] || !RAD[k]) continue;
      var dx = SX[k] - mx, dy = SY[k] - my, d2 = dx * dx + dy * dy, r = Math.max(RAD[k] + 3, touch ? 16 : 7);
      if (d2 > r * r) continue;
      var score = d2 + (IS3D ? SZ[k] * 0.002 : 0) - (lit[k] ? 30 : 0);
      if (score < bd) { bd = score; best = k; }
    }
    return best;
  }
  function showTip(k, mx, my) {
    if (k < 0) { tip.classList.remove('is-on'); return; }
    tip.innerHTML = esc(T[k]) + '<small><i style="--c:' + color(k) + '"></i>' + esc(S[SUB[k]][1]) + ' · ' + esc(gradeText(k)) + (EMBED ? ' · 点一下打开档案页' : '') + '</small>';
    var w = tip.offsetWidth, h = tip.offsetHeight;
    var x = mx + 14, y = my + 14;
    if (x + w > SW - 8) x = mx - w - 14;
    if (y + h > SH - 8) y = my - h - 14;
    tip.style.left = Math.max(8, x) + 'px'; tip.style.top = Math.max(8, y) + 'px';
    tip.classList.add('is-on');
  }

  // ---------- 选中与详情 ----------
  function select(k, opt) {
    opt = opt || {};
    if (k < 0) { clearSel(); return; }
    stopAuto();
    if (EMBED) { window.open('/atlas/' + ID[k] + '/', '_top'); return; }
    if (!vis[k]) {
      subjOn[SUB[k]] = true;
      var m = STM[k]; if (!((m & 1 && stageOn[0]) || (m & 2 && stageOn[1]) || (m & 4 && stageOn[2]))) stageOn[m & 4 ? 2 : m & 2 ? 1 : 0] = true;
      syncSubjects(); syncStages(); refilter();
    }
    if (opt.push && sel >= 0 && sel !== k) backStack.push(sel);
    if (!opt.push && !opt.back) backStack = [];
    sel = k; relight(); detail(k); dirty = true;
    try { window.history.replaceState(null, '', '#' + ID[k]); } catch (e) { /* 无所谓 */ }
    $$('[data-mode-link]').forEach(function (a) { a.setAttribute('href', '/' + a.getAttribute('data-mode-link') + '/' + location.search.replace(/embed=1&?/, '') + '#' + ID[k]); });
    // 等抽屉占好位置再挪镜头
    requestAnimationFrame(function () {
      resize(); projectAll(cam);
      var z = opt.zoom ? Math.max(cam.zoom, opt.zoom) : cam.zoom;
      var off = SX[k] < AX + 20 || SX[k] > SW - 20 || SY[k] < 20 || SY[k] > SH - insetBottom() - 20;
      if (opt.fly || off || z !== cam.zoom) centerOn(k, z);
    });
  }
  function clearSel() {
    sel = -1; backStack = []; relight();
    var d = $('#g-drawer'); d.hidden = true; d.classList.remove('is-tall');
    try { window.history.replaceState(null, '', location.pathname + location.search); } catch (e) { /* 无所谓 */ }
    $$('[data-mode-link]').forEach(function (a) { a.setAttribute('href', '/' + a.getAttribute('data-mode-link') + '/'); });
    requestAnimationFrame(resize);
  }
  function item(j, extra) {
    return '<li><button type="button" data-go="' + j + '"><i style="--c:' + color(j) + '"></i><span>' + esc(T[j]) +
      '<span class="m">' + esc(S[SUB[j]][1]) + ' · ' + esc(gradeText(j)) + (extra || '') + '</span></span></button></li>';
  }
  function listSec(title, cls, kcol, items, empty) {
    var LIM = 12, h = '<section class="g-d-sec"><h3><i class="' + cls + '" style="--k:' + kcol + '"></i>' + title + ' <b>' + items.length + '</b></h3>';
    if (!items.length) return h + '<p class="g-d-empty">' + empty + '</p></section>';
    h += '<ul class="g-d-list">' + items.slice(0, LIM).join('') + '</ul>';
    if (items.length > LIM) h += '<button type="button" class="g-link g-d-more" data-more>再显示 ' + (items.length - LIM) + ' 个</button><ul class="g-d-list" hidden>' + items.slice(LIM).join('') + '</ul>';
    return h + '</section>';
  }
  function detail(k) {
    var slug = S[SUB[k]][0], doc = D.docs[D.qd[k]] || '', pg = D.qp[k];
    var pre = PRE[k].slice().sort(function (a, b) { return EH[b] - EH[a]; }).map(function (e) { return item(EA[e], EH[e] ? ' · <em>必须先会</em>' : ' · 最好先会'); });
    var post = POST[k].map(function (e) { return item(EB[e], EH[e] ? ' · <em>必须先会</em>' : ''); });
    var rel = REL[k].map(function (j) { return item(j); });
    var h = '<div class="g-d-meta"><span class="oka-tag oka-tag--lg oka-subj" data-subject="' + esc(slug) + '">' + esc(S[SUB[k]][1]) + '</span>' +
      '<span class="oka-tag oka-tag--lg">' + esc(gradeText(k)) + '</span>' + (D.kinds[D.k[k]] ? '<span class="oka-tag oka-tag--lg">' + esc(D.kinds[D.k[k]]) + '</span>' : '') + '</div>' +
      '<h2 class="g-d-title">' + esc(T[k]) + '</h2>';
    if (D.q[k]) h += '<blockquote class="oka-quote g-d-quote">' + esc(D.q[k]) + (doc ? '<cite>课标原文 · ' + esc(doc) + (pg ? ' · 第 ' + esc(pg) + (typeof pg === 'number' ? ' 页' : '') : '') + '</cite>' : '') + '</blockquote>';
    h += '<a class="oka-btn oka-btn--primary oka-btn--block g-d-open" href="/atlas/' + ID[k] + '/">打开档案页 <span aria-hidden="true">→</span></a>';
    h += listSec('学它之前要先会的', 'k-pre', 'var(--g-pre)', pre, '没有记录要先会的能力点，可以直接学。');
    h += listSec('学会以后可以接着学', 'k-post', 'var(--g-post)', post, '还没有记录以它为前置的能力点。');
    if (rel.length) h += listSec('同主题相关', 'k-rel', 'var(--g-rel)', rel, '');
    h += '<p class="g-d-note">前置关系和课标对应是 AI 共创版，发现不对可以在档案页反馈。</p>';
    var body = $('#g-detail'); body.innerHTML = h; body.scrollTop = 0;
    $('#g-back').hidden = !backStack.length;
    $('#g-drawer').hidden = false;
  }

  // ---------- 搜索 ----------
  var bigram = new Map();
  (function () {
    for (var k = 0; k < N; k++) {
      var s = T[k], seen = new Set();
      for (var c = 0; c < s.length - 1; c++) { var b = s.substr(c, 2); if (!seen.has(b)) { seen.add(b); bigram.set(b, (bigram.get(b) || 0) + 1); } }
    }
  })();
  var PUNCT = /[\s，。、；：！？“”‘’（）《》「」【】,.;:!?()\[\]"'·—\-]/;
  var LOW = T.map(function (s) { return s.toLowerCase(); });
  function strip(s) { return s.replace(/^(能够|能|会)/, ''); }
  function search(q) {
    q = q.trim().toLowerCase().replace(/\s+/g, ' ');
    if (!q) return [];
    var idm = q.match(/^(ca_)?([a-z0-9]{8})$/i);
    if (idm && byId.has('ca_' + idm[2])) return [{ k: byId.get('ca_' + idm[2]), tier: -1, pos: 0 }];
    var terms = q.split(' '), res = [];
    var qq = q.replace(/ /g, '');
    for (var k = 0; k < N; k++) {
      var s = LOW[k], tier = 9, pos = s.indexOf(qq);
      if (s === qq) tier = 0;
      else if (strip(s) === qq) tier = 0.5;
      else if (pos === 0 || strip(s).indexOf(qq) === 0) tier = 1;
      else if (pos > 0) {
        var prev = s.charAt(pos - 1);
        // 「百分数的意义」里也有「分数的意义」：前一个字和词头连成常见词，就排到后面
        tier = PUNCT.test(prev) || (bigram.get(prev + qq.charAt(0)) || 0) < 3 ? 2 : 3;
      } else if (terms.length > 1 && terms.every(function (w) { return s.indexOf(w) >= 0; })) { tier = 4; pos = 0; }
      if (tier < 9) res.push({ k: k, tier: tier, pos: pos });
    }
    if (!res.length && qq.length >= 2) {   // 一个连着的都没有：退一步，字都对上就算，放在最后
      var have = new Set(res.map(function (r) { return r.k; }));
      for (k = 0; k < N && res.length < 40; k++) {
        if (have.has(k)) continue;
        var str = LOW[k], at = -1, okk = true;
        for (var c = 0; c < qq.length; c++) { at = str.indexOf(qq.charAt(c), at + 1); if (at < 0) { okk = false; break; } }
        if (okk) res.push({ k: k, tier: 5, pos: 99 });
      }
    }
    res.sort(function (a, b) { return a.tier - b.tier || a.pos - b.pos || T[a.k].length - T[b.k].length; });
    return res.slice(0, 12);
  }
  var qi = $('#g-q'), box = $('#g-search'), list = $('#g-results'), results = [], active = 0;
  function mark(s, q) {
    var qq = q.trim().replace(/\s+/g, ''), i = qq ? s.toLowerCase().indexOf(qq.toLowerCase()) : -1;
    if (i < 0) return esc(s);
    return esc(s.slice(0, i)) + '<mark>' + esc(s.slice(i, i + qq.length)) + '</mark>' + esc(s.slice(i + qq.length));
  }
  function renderResults() {
    var q = qi.value;
    results = search(q); active = 0;
    if (!q.trim()) { box.classList.remove('is-open'); qi.setAttribute('aria-expanded', 'false'); return; }
    list.innerHTML = results.length ? results.map(function (r, n) {
      var k = r.k;
      return '<li class="oka-search__item" role="option" id="g-r' + n + '" data-k="' + k + '" aria-selected="' + (n === 0) + '">' + mark(T[k], q) +
        '<span class="oka-search__meta"><span><i class="g-res-dot" style="--c:' + color(k) + '"></i> ' + esc(S[SUB[k]][1]) + '</span><span>' + esc(gradeText(k)) + '</span></span></li>';
    }).join('') : '<li class="oka-search__status">没找到。换个说法试试，比如少写几个字。</li>';
    box.classList.add('is-open'); qi.setAttribute('aria-expanded', 'true');
    qi.setAttribute('aria-activedescendant', results.length ? 'g-r0' : '');
  }
  function setActive(n) {
    if (!results.length) return;
    active = (n + results.length) % results.length;
    $$('.oka-search__item', list).forEach(function (li, j) { li.setAttribute('aria-selected', String(j === active)); if (j === active) li.scrollIntoView({ block: 'nearest' }); });
    qi.setAttribute('aria-activedescendant', 'g-r' + active);
  }
  function choose(k) {
    box.classList.remove('is-open'); qi.setAttribute('aria-expanded', 'false');
    qi.value = T[k]; qi.blur();
    closePanelIfOverlay();
    select(k, { fly: true, zoom: 2 });
  }
  qi.addEventListener('input', renderResults);
  qi.addEventListener('focus', function () { if (qi.value.trim()) renderResults(); });
  qi.addEventListener('keydown', function (e) {
    if (e.key === 'ArrowDown') { e.preventDefault(); setActive(active + 1); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setActive(active - 1); }
    else if (e.key === 'Enter') { e.preventDefault(); if (results.length) choose(results[active].k); }
    else if (e.key === 'Escape') { box.classList.remove('is-open'); qi.blur(); }
  });
  list.addEventListener('mousedown', function (e) { e.preventDefault(); });
  list.addEventListener('click', function (e) { var li = e.target.closest('[data-k]'); if (li) choose(+li.getAttribute('data-k')); });
  document.addEventListener('click', function (e) { if (!box.contains(e.target)) box.classList.remove('is-open'); });
  document.addEventListener('keydown', function (e) {
    var tag = (e.target.tagName || '').toLowerCase();
    if (e.key === '/' && tag !== 'input' && tag !== 'select' && tag !== 'textarea' && !EMBED) { e.preventDefault(); qi.focus(); }
    else if (e.key === 'Escape' && tag !== 'input') { if (root.classList.contains('panel-open') && innerWidth < 1100) setPanel(false); else if (sel >= 0) clearSel(); }
  });

  // ---------- 面板 ----------
  var fbtn = $('#g-filter-btn');
  function setPanel(open) {
    root.classList.toggle('panel-open', open);
    fbtn.setAttribute('aria-expanded', String(open));
    requestAnimationFrame(resize);
  }
  function closePanelIfOverlay() { if (innerWidth < 1100 && root.classList.contains('panel-open')) setPanel(false); }
  fbtn.addEventListener('click', function () { setPanel(!root.classList.contains('panel-open')); });
  $$('[data-close-panel]').forEach(function (b) { b.addEventListener('click', function () { setPanel(false); }); });

  var ul = $('#g-subjects'), sel2 = $('#g-focus');
  ul.innerHTML = S.map(function (s, n) {
    return '<li><button type="button" class="g-subj" data-s="' + n + '" aria-pressed="true" title="点一下开关；双击只看这个学科"><i style="--c:' + s[2] + '"></i><span>' + esc(s[1]) + '</span><b>' + subjCount[n] + '</b></button></li>';
  }).join('');
  sel2.innerHTML += S.map(function (s, n) { return '<option value="' + n + '">' + esc(s[1]) + '</option>'; }).join('');
  function syncSubjects() { $$('.g-subj', ul).forEach(function (b) { b.setAttribute('aria-pressed', String(subjOn[+b.getAttribute('data-s')])); }); }
  function syncStages() { $$('[data-stage]').forEach(function (b) { b.setAttribute('aria-pressed', String(stageOn[+b.getAttribute('data-stage')])); }); }
  var clickTimer = null;
  ul.addEventListener('click', function (e) {
    var b = e.target.closest('.g-subj'); if (!b) return;
    var s = +b.getAttribute('data-s');
    if (e.detail === 2) {   // 双击：只看这个学科
      clearTimeout(clickTimer); subjOn.fill(false); subjOn[s] = true; syncSubjects(); refilter(); afterFilter(); return;
    }
    clearTimeout(clickTimer);
    clickTimer = setTimeout(function () { subjOn[s] = !subjOn[s]; syncSubjects(); refilter(); afterFilter(); }, e.detail === 1 ? 220 : 0);
  });
  $('[data-subj-all]').addEventListener('click', function () { subjOn.fill(true); syncSubjects(); refilter(); afterFilter(); });
  $('[data-subj-none]').addEventListener('click', function () { subjOn.fill(false); syncSubjects(); refilter(); afterFilter(); });
  $$('[data-stage]').forEach(function (b) {
    b.addEventListener('click', function () { var s = +b.getAttribute('data-stage'); stageOn[s] = !stageOn[s]; syncStages(); refilter(); afterFilter(); });
  });
  function afterFilter() { if (sel >= 0 && !vis[sel]) clearSel(); if (focus >= 0 && !subjOn[focus]) setFocus(-1); }
  $('#g-related').addEventListener('change', function (e) { showRel = e.target.checked; dirty = true; });
  $$('[data-view]').forEach(function (b) {
    b.addEventListener('click', function () {
      $$('.g-views [data-view]').forEach(function (x) { x.classList.toggle('is-on', x === b); });
      view(b.getAttribute('data-view')); closePanelIfOverlay();
    });
  });
  sel2.addEventListener('change', function () { $$('.g-views [data-view]').forEach(function (x) { x.classList.remove('is-on'); }); focusSubject(sel2.value === '' ? -1 : +sel2.value); });
  $$('[data-zoom]').forEach(function (b) {
    b.addEventListener('click', function () { stopAuto(); var k = +b.getAttribute('data-zoom'); zoomAt(centerX(), SH / 2, k, true); });
  });

  // 详情抽屉
  $('#g-close').addEventListener('click', clearSel);
  $('#g-back').addEventListener('click', function () { if (backStack.length) select(backStack.pop(), { back: true }); });
  $('.g-drawer__grip').addEventListener('click', function () { $('#g-drawer').classList.toggle('is-tall'); });
  $('#g-detail').addEventListener('click', function (e) {
    var b = e.target.closest('[data-go]');
    if (b) { select(+b.getAttribute('data-go'), { push: true, fly: true }); return; }
    var m = e.target.closest('[data-more]');
    if (m) { m.nextElementSibling.hidden = false; m.remove(); }
  });

  // ---------- 鼠标、触摸 ----------
  var pts = new Map(), drag = null, pinch = null, wheelT = 0;
  function local(e) { var r = cv.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
  function zoomAt(mx, my, k, anim) {
    var z1 = Math.max(0.4, Math.min(14, cam.zoom * k)); k = z1 / cam.zoom;
    var cx = centerX(), cy = SH / 2;
    var to = { zoom: z1, px: (mx - cx) - (mx - cx - cam.px) * k, py: (my - cy) - (my - cy - cam.py) * k };
    if (anim) tweenTo(to, 300); else { cam.zoom = to.zoom; cam.px = to.px; cam.py = to.py; dirty = true; }
  }
  cv.addEventListener('pointerdown', function (e) {
    try { cv.setPointerCapture(e.pointerId); } catch (err) { /* 合成事件没有真实指针 */ }
    var p = local(e); pts.set(e.pointerId, p); tween = null; stopAuto();
    if (pts.size === 1) {
      drag = { x: p[0], y: p[1], c: Object.assign({}, cam), moved: false, touch: e.pointerType !== 'mouse',
               rot: IS3D && !e.shiftKey && e.button === 0 };
    } else if (pts.size === 2) {
      var a = Array.from(pts.values());
      pinch = { d: Math.hypot(a[0][0] - a[1][0], a[0][1] - a[1][1]) || 1, m: [(a[0][0] + a[1][0]) / 2, (a[0][1] + a[1][1]) / 2], c: Object.assign({}, cam) };
      if (drag) drag.moved = true;
    }
  });
  cv.addEventListener('pointermove', function (e) {
    var p = local(e);
    if (!pts.has(e.pointerId)) {
      if (e.pointerType === 'mouse' && !interacting) {
        var k = pick(p[0], p[1], false);
        if (k !== hover) { hover = k; dirty = true; }
        cv.classList.toggle('is-hover', k >= 0); showTip(k, p[0], p[1]);
      }
      return;
    }
    pts.set(e.pointerId, p);
    if (pinch && pts.size >= 2) {
      var a = Array.from(pts.values()), d = Math.hypot(a[0][0] - a[1][0], a[0][1] - a[1][1]) || 1;
      var m = [(a[0][0] + a[1][0]) / 2, (a[0][1] + a[1][1]) / 2];
      var z1 = Math.max(0.4, Math.min(14, pinch.c.zoom * d / pinch.d)), k2 = z1 / pinch.c.zoom, cx = centerX(), cy = SH / 2;
      cam.zoom = z1;
      cam.px = (pinch.m[0] - cx) - (pinch.m[0] - cx - pinch.c.px) * k2 + (m[0] - pinch.m[0]);
      cam.py = (pinch.m[1] - cy) - (pinch.m[1] - cy - pinch.c.py) * k2 + (m[1] - pinch.m[1]);
      interacting = true; dirty = true; return;
    }
    if (!drag) return;
    var dx = p[0] - drag.x, dy = p[1] - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) > (drag.touch ? 8 : 4)) { drag.moved = true; cv.classList.add('is-drag'); showTip(-1); }
    if (!drag.moved) return;
    interacting = true;
    if (drag.rot) { cam.yaw = drag.c.yaw + dx * 0.006; cam.pitch = Math.max(-0.25, Math.min(1.15, drag.c.pitch + dy * 0.004)); }
    else { cam.px = drag.c.px + dx; cam.py = drag.c.py + dy; }
    dirty = true;
  });
  function up(e) {
    if (!pts.has(e.pointerId)) return;
    var p = local(e); pts.delete(e.pointerId);
    if (pinch && pts.size < 2) {
      pinch = null;
      if (pts.size === 1) { var r = Array.from(pts.values())[0]; drag = { x: r[0], y: r[1], c: Object.assign({}, cam), moved: true, touch: true, rot: IS3D }; }
    }
    if (pts.size === 0) {
      if (drag && !drag.moved && e.type === 'pointerup') {
        var k = pick(p[0], p[1], drag.touch);
        if (k >= 0) { closePanelIfOverlay(); select(k); } else if (sel >= 0) clearSel();
      }
      drag = null; interacting = false; cv.classList.remove('is-drag'); dirty = true;
    }
  }
  cv.addEventListener('pointerup', up);
  cv.addEventListener('pointercancel', up);
  cv.addEventListener('pointerleave', function (e) { if (e.pointerType === 'mouse' && !pts.size) { hover = -1; showTip(-1); dirty = true; } });
  cv.addEventListener('contextmenu', function (e) { e.preventDefault(); });
  cv.addEventListener('wheel', function (e) {
    e.preventDefault(); stopAuto(); tween = null;
    var p = local(e), dy = e.deltaMode === 1 ? e.deltaY * 18 : e.deltaY;
    zoomAt(p[0], p[1], Math.exp(-dy * 0.0016), false);
    interacting = true; clearTimeout(wheelT); wheelT = setTimeout(function () { interacting = false; dirty = true; }, 160);
  }, { passive: false });

  // ---------- 启动 ----------
  if (!EMBED && innerWidth >= 1100) setPanel(true); else setPanel(false);
  if ('ResizeObserver' in window) new ResizeObserver(function () { resize(); }).observe(stage);
  else window.addEventListener('resize', resize);
  if ('IntersectionObserver' in window) new IntersectionObserver(function (es) { onScreen = es[0].isIntersecting; if (onScreen) dirty = true; }).observe(cv);
  resize(); refilter();
  loading.remove();
  var h0 = decodeURIComponent(location.hash.slice(1));
  if (h0 && byId.has(h0) && !EMBED) { setTimeout(function () { select(byId.get(h0), { fly: true, zoom: 2 }); }, 30); }
  window.addEventListener('hashchange', function () {
    var h = decodeURIComponent(location.hash.slice(1));
    if (h && byId.has(h) && byId.get(h) !== sel) select(byId.get(h), { fly: true, zoom: 2 });
  });
  requestAnimationFrame(frame);
  window.__okaGraph = { search: search, select: select, view: view, focusSubject: focusSubject, cam: cam, N: N, ID: ID, T: T, get lowPerf() { return lowPerf; } };
})();
