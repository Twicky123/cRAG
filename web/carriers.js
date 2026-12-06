(() => {
  'use strict';
  const canvas = document.getElementById('carriers');
  const ctx = canvas.getContext('2d');
  const toggle = document.getElementById('motion-toggle');
  if (!ctx) return;

  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  const teams = [
    { kinds: ['red', 'rock', 'yellow'], fruit: 'pear', lane: .49, direction: -1, position: .34, stride: 77 },
    { kinds: ['white', 'purple', 'blue', 'ice'], fruit: 'plum', lane: .955, direction: 1, position: .57, stride: 70 },
  ];
  const spriteSize = 64;
  let paused = reducedMotion.matches;
  let intersecting = false;
  let frame = 0;
  let previousTime = null;
  let walkingTime = 0;
  let width = 0;
  let height = 0;

  function ellipse(x, y, rx, ry, fill) {
    ctx.fillStyle = fill;
    ctx.beginPath();
    ctx.ellipse(x, y, rx, ry, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  function line(x1, y1, x2, y2, color, weight) {
    ctx.strokeStyle = color;
    ctx.lineWidth = weight;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
  }

  const palette = {
    red: ['#ff7970', '#e43d39', '#9c202b'],
    rock: ['#9ba8b0', '#64727b', '#37434d'],
    yellow: ['#fff392', '#f5c530', '#b97c16'],
    white: ['#ffffff', '#dfe9df', '#92b5b0'],
    purple: ['#cb91f2', '#9851c5', '#592e85'],
    blue: ['#74d0ff', '#328de0', '#22519b'],
    ice: ['#b4fbff', '#65d7e9', '#3198bd'],
  };

  function polygon(points, fill) {
    ctx.fillStyle = fill;
    ctx.beginPath();
    points.forEach(([x, y], i) => i ? ctx.lineTo(x, y) : ctx.moveTo(x, y));
    ctx.closePath();
    ctx.fill();
  }

  function leaf(phase, kind) {
    const sway = Math.sin(phase * .45) * 2;
    const stem = kind === 'white' ? '#9eb991' : '#75ae58';
    ctx.strokeStyle = stem;
    ctx.lineWidth = 1.9;
    ctx.beginPath();
    ctx.moveTo(0, kind === 'rock' ? 30 : 25);
    ctx.bezierCurveTo(1, 14, 4 + sway, 10, 3 + sway, 6);
    ctx.stroke();
    ctx.fillStyle = '#96ce60';
    ctx.beginPath();
    ctx.moveTo(3 + sway, 7);
    ctx.bezierCurveTo(-8 + sway, 10, -13 + sway, 3, -15 + sway, 0);
    ctx.bezierCurveTo(-5 + sway, 0, 3 + sway, 1, 3 + sway, 7);
    ctx.fill();
    line(-11 + sway, 2, 3 + sway, 7, '#c5e68c', .7);
  }

  function carrier(x, floor, kind, phase) {
    ctx.save();
    ctx.translate(x, floor - spriteSize);
    const step = Math.sin(phase);
    const colors = palette[kind];
    const stout = kind === 'purple' || kind === 'rock';
    const bodyWidth = stout ? 13 : kind === 'white' ? 5 : 6.5;
    const skin = ctx.createLinearGradient(-14, 25, 15, 57);
    colors.forEach((color, i) => skin.addColorStop(i / 2, color));
    ellipse(0, 63, stout ? 17 : 12, 1, '#08101c88');
    // Feet remain inside 0..64, including the head leaf at the top.
    for (const side of [-1, 1]) {
      const shift = step * side;
      const footX = side * 5 + 5 * shift;
      const footY = 62 - Math.max(0, shift) * 4;
      line(side * 5, 52, footX, footY, colors[1], kind === 'purple' ? 3.4 : 2.4);
      ellipse(footX + 1, footY, 3.2, 1.4, colors[1]);
    }
    leaf(phase, kind);
    line(-bodyWidth, 45, -16, 11, colors[2], 2.5);
    line(bodyWidth - 1, 45, 16, 11, colors[1], 2.6);
    ellipse(-16, 11, 2, 2, colors[1]);
    ellipse(16, 11, 2, 2, colors[0]);

    if (kind === 'rock') {
      polygon([[-12, 30], [2, 25], [15, 34], [17, 46], [7, 57], [-11, 55], [-18, 43]], colors[1]);
      polygon([[-12, 30], [2, 25], [3, 40], [-18, 43]], colors[0]);
      polygon([[3, 40], [15, 34], [17, 46], [7, 57], [-2, 52]], colors[2]);
      polygon([[-18, 43], [3, 40], [-2, 52], [-11, 55]], '#596873');
    } else if (kind === 'ice') {
      ellipse(0, 48, 7, 8, skin);
      polygon([[-13, 28], [-3, 23], [10, 26], [15, 38], [8, 44], [-11, 43], [-16, 35]], colors[1]);
      polygon([[-13, 28], [-3, 23], [2, 34], [-16, 35]], colors[0]);
      polygon([[2, 34], [10, 26], [15, 38], [8, 44]], '#40aecf');
      polygon([[-16, 35], [2, 34], [8, 44], [-11, 43]], '#84e5ee');
      line(-8, 29, -3, 26, '#e4ffff', 1);
    } else {
      ellipse(0, kind === 'purple' ? 46 : 47, bodyWidth, kind === 'purple' ? 12 : 10, skin);
      if (kind === 'yellow') {
        polygon([[-10, 31], [-24, 25], [-18, 38], [-10, 39]], '#e8b32c');
        polygon([[9, 31], [24, 25], [18, 38], [9, 39]], '#ffdc54');
        line(15, 32, 20, 28, '#fff2a4', 1);
      }
      if (kind === 'purple') {
        for (const [start, end] of [[[-11, 28], [-17, 24]], [[-6, 25], [-9, 19]], [[9, 26], [13, 21]]]) {
          line(...start, ...end, colors[1], 2.4);
        }
      }
      const headWidth = kind === 'purple' ? 15 : kind === 'white' ? 10 : 12;
      ellipse(0, 32, headWidth, kind === 'white' ? 10 : 11, skin);
      if (kind === 'red') polygon([[8, 32], [21, 34], [8, 37]], '#f45d48');
      if (kind === 'blue') {
        polygon([[-1, 38], [8, 38], [3, 35]], '#cce9e7');
        line(0, 38, 7, 38, '#31528b', .7);
      }
      ellipse(-6, 26, 2.8, 1.2, '#ffffff46');
    }
    const eyeY = kind === 'rock' ? 35 : 31;
    for (const eyeX of [-6, 7]) {
      if (kind === 'white') {
        ellipse(eyeX, eyeY, 4, 4.7, '#f04461');
        ellipse(eyeX + 1.1, eyeY - 1, 1.3, 1.6, '#ffbbca');
      } else {
        ellipse(eyeX, eyeY, 3.8, 4.2, '#f8f9eb');
        ellipse(eyeX + 1.2, eyeY + .2, 1.9, 2.5, '#192c37');
        ellipse(eyeX + 1.7, eyeY - .8, .6, .8, '#ffffff');
      }
    }
    ctx.restore();
  }

  function fruit(kind, y, phase) {
    ctx.save();
    ctx.translate(0, y + Math.sin(phase * .5) * 1.2);
    const pear = kind === 'pear';
    const skin = ctx.createRadialGradient(-7, -10, 2, 3, 2, 25);
    skin.addColorStop(0, pear ? '#fff49c' : '#ffc8bb');
    skin.addColorStop(.54, pear ? '#f5b651' : '#e58b9c');
    skin.addColorStop(1, pear ? '#ae5b24' : '#823c70');
    ctx.fillStyle = skin;
    ctx.beginPath();
    if (pear) {
      ctx.moveTo(-6, -17);
      ctx.bezierCurveTo(8, -20, 8, -12, 12, -5);
      ctx.bezierCurveTo(29, 13, 16, 22, 0, 22);
      ctx.bezierCurveTo(-17, 21, -27, 11, -13, -4);
      ctx.quadraticCurveTo(-9, -12, -6, -17);
    } else {
      ctx.moveTo(0, -18);
      ctx.bezierCurveTo(23, -28, 29, 1, 13, 17);
      ctx.bezierCurveTo(-2, 31, -20, 14, -23, 0);
      ctx.bezierCurveTo(-26, -15, -13, -24, 0, -18);
    }
    ctx.fill();
    line(0, -17, 3, -26, '#b6a475', 2.3);
    ctx.fillStyle = pear ? '#8cb663' : '#80bdab';
    ctx.beginPath();
    ctx.moveTo(2, -23);
    ctx.quadraticCurveTo(8, -33, 20, -28);
    ctx.quadraticCurveTo(9, -20, 2, -23);
    ctx.fill();
    ellipse(-9, -6, 3.1, 2.3, '#fff1c67c');
    ctx.restore();
  }

  function paint(delta) {
    if (!width || !height) return;
    ctx.clearRect(0, 0, width, height);
    const scale = height / (4 * spriteSize);
    const wall = 9;
    line(wall, 14, wall, height - 14, '#b8a07737', 1);
    line(width - wall, 14, width - wall, height - 14, '#b8a07737', 1);
    for (const team of teams) {
      const floor = height * team.lane;
      const half = (24 + (team.kinds.length - 1) * 18) * scale;
      const travel = width - 2 * (wall + half);
      line(wall, floor + 2, width - wall, floor + 2, '#7893b543', 1);
      for (let x = wall + 12; x < width - wall; x += 21) {
        ellipse(x, floor + 5, 1.3, .65, '#b6a88441');
      }
      if (travel > 0 && delta) {
        team.position += team.direction * team.stride * delta / travel;
        if (team.position <= 0 || team.position >= 1) {
          team.position = Math.min(1, Math.max(0, team.position));
          team.direction *= -1;
        }
      }
      const center = travel > 0 ? wall + half + team.position * travel : width / 2;
      const phase = walkingTime * 13;
      ctx.save();
      ctx.translate(center, floor);
      ctx.scale(team.direction * scale, scale);
      const spread = (team.kinds.length - 1) * 18;
      ellipse(0, 0, spread + 23, 3, '#09132270');
      line(-spread - 16, -53, spread + 16, -53, '#ba9369', 4.5);
      line(-spread - 14, -54, spread + 14, -54, '#ead1a0', 1.3);
      fruit(team.fruit, -76, phase);
      for (const [i, kind] of team.kinds.entries()) {
        carrier(36 * i - spread, 0, kind, phase + i * 1.17);
      }
      ctx.restore();
    }
  }

  function isMoving() {
    return !paused && intersecting && !document.hidden && width > 0 && height > 0;
  }

  function tick(now) {
    frame = 0;
    if (!isMoving()) return;
    const delta = previousTime === null ? 0 : Math.min((now - previousTime) / 1000, .05);
    previousTime = now;
    walkingTime += delta;
    paint(delta);
    frame = requestAnimationFrame(tick);
  }

  function sync() {
    if (isMoving()) {
      if (!frame) frame = requestAnimationFrame(tick);
    } else if (frame) {
      cancelAnimationFrame(frame);
      frame = 0;
      previousTime = null;
    }
    toggle.dataset.paused = String(paused);
    const label = paused ? '播放動畫' : '暫停動畫';
    toggle.setAttribute('aria-label', label);
    toggle.title = label;
  }

  function resize() {
    const box = canvas.getBoundingClientRect();
    width = box.width;
    height = box.height;
    if (width && height) {
      const density = Math.min(devicePixelRatio || 1, 2);
      canvas.width = Math.round(width * density);
      canvas.height = Math.round(height * density);
      ctx.setTransform(density, 0, 0, density, 0, 0);
      paint(0);
    }
    sync();
  }

  toggle.hidden = false;
  toggle.addEventListener('click', () => { paused = !paused; sync(); });
  reducedMotion.addEventListener('change', (event) => { paused = event.matches; sync(); });
  document.addEventListener('visibilitychange', sync);
  new ResizeObserver(resize).observe(canvas);
  new IntersectionObserver(([entry]) => { intersecting = entry.isIntersecting; sync(); }).observe(canvas);
  resize();
})();
