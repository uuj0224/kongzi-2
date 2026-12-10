/* Original visual interpretations of excerpts in data/passages.json. */
export interface ComicPassage {
  id: string
  book: string
  chapter: string
  section: number
  text: string
  note?: string
  source_url?: string
  kind?: string
}

export interface ComicQuote {
  id: string
  quote: string
  source: string
  topic: string
  panels: { caption: string }[]
  passageText?: string
}

function panels(...captions: [string, string, string]) {
  return captions.map(caption => ({ caption }))
}

export const comicQuotes: ComicQuote[] = [
  {
    id: 'ly-01-001', topic: '会友', source: '《论语·学而篇》第1章',
    quote: '有朋自远方来，不亦乐乎？',
    panels: panels('山路尽头，远客终于望见了老友的屋檐。', '柴门一开，主人迎下石阶，与故人相揖。', '一壶热茶，两只粗瓷碗。一路的风尘，都说给故人听。'),
  },
  {
    id: 'ly-07-022', topic: '从师', source: '《论语·述而篇》第22章',
    quote: '三人行，必有我师焉。',
    panels: panels('三人结伴到了溪边，最急的行人却先停住了脚。', '一位同伴放下行囊，用竹杖试出落脚的浅石。', '行人学着探杖前行，又回身指给后来的人。'),
  },
  {
    id: 'ly-15-010', topic: '治艺', source: '《论语·卫灵公篇》第10章',
    quote: '工欲善其事，必先利其器。',
    panels: panels('木匠推了几次刨，木板上只多了几道涩痕。', '他停下手，蘸水细磨刨刃，直到刃口现出一道亮线。', '再推一程，薄薄的木花从刨口卷起。'),
  },
  {
    id: 'ly-15-024', topic: '体恕', source: '《论语·卫灵公篇》第24章',
    quote: '己所不欲，勿施于人。',
    panels: panels('将出村时，弟子想把两只沉甸甸的筐都交给同行人。', '他自己先挑了挑；扁担一弯，肩头便觉吃力。', '他留下一筐，又递过一筐。两人并肩走上山道。'),
  },
  {
    id: 'ly-09-028', topic: '守志', source: '《论语·子罕篇》第28章',
    quote: '岁寒，然后知松柏之后凋也。',
    panels: panels('入山时，坡上的树都还披着叶，青松藏在杂树间。', '一场风雪过后，行人再望山坡，阔叶已落尽。', '压雪的枝梢上，松针依然青翠。行人终于认出了老松。'),
  },
]

function sourceLabel(passage: ComicPassage) {
  return `《${passage.book}·${passage.chapter}》第${passage.section}段`
}

function quoteFromText(text: string) {
  const normalized = text.trim()
  const quoted = normalized.match(/[“「]([^”」]{2,90})[”」]/)
  if (quoted?.[1]) return quoted[1].trim()
  const first = normalized.split(/[。！？；]/)[0]?.trim()
  return (first || normalized).slice(0, 90)
}

function sceneCaptions(text: string, quote: string) {
  const sentences = text.split(/[。！？；]/).map(item => item.trim()).filter(Boolean)
  const parts = sentences.length ? sentences : [quote]
  return [0, 1, 2].map((index) => {
    const part = parts[index] || parts[parts.length - 1]
    return { caption: `原文场景${index + 1} · ${part}${/[。！？；]$/.test(part) ? '' : '。'}` }
  })
}

export function createComicQuote(passage: ComicPassage): ComicQuote {
  const curated = comicQuotes.find(item => item.id === passage.id)
  if (curated) return { ...curated, source: sourceLabel(passage), passageText: passage.text }
  const text = passage.text.trim()
  const quote = quoteFromText(text)
  const topic = /省|忠|信|习/.test(text) ? '自省'
    : /朋|友|宾|客/.test(text) ? '会友'
      : /师|学|行|教/.test(text) ? '问学'
      : /工|器|事|艺/.test(text) ? '治艺'
        : /己|人|欲|恕/.test(text) ? '体恕'
          : /岁|寒|松|柏/.test(text) ? '守志' : '原文场景'
  return { id: passage.id, topic, source: sourceLabel(passage), quote, panels: sceneCaptions(text, quote), passageText: text }
}

const ink = '#323a32', bark = '#755641', stone = '#919286', straw = '#c7955c'
const sage = '#637f70', pineInk = '#425f53', cinnabar = '#ae5c45', ochre = '#ba925a'
type Brush = CanvasRenderingContext2D
type Random = () => number

function randomSource(seed: number): Random {
  let state = seed >>> 0
  return () => {
    state = (Math.imul(state, 1664525) + 1013904223) >>> 0
    return state / 0x100000000
  }
}

function shape(ctx: Brush, d: string, fill?: string, edge = ink, width = 2) {
  const path = new Path2D(d)
  if (fill) {
    ctx.fillStyle = fill
    ctx.fill(path)
  }
  if (edge) {
    ctx.strokeStyle = edge
    ctx.lineWidth = width
    ctx.stroke(path)
  }
}

function oval(ctx: Brush, x: number, y: number, rx: number, ry: number, color: string, rotation = 0) {
  ctx.fillStyle = color
  ctx.beginPath()
  ctx.ellipse(x, y, rx, ry, rotation, 0, Math.PI * 2)
  ctx.fill()
}

function place(ctx: Brush, x: number, y: number, sx: number, sy: number, draw: () => void) {
  ctx.save()
  ctx.translate(x, y)
  ctx.scale(sx, sy)
  draw()
  ctx.restore()
}

// Layered broken contours give distant ridges a softer edge than the figures.
function mountain(ctx: Brush, r: Random, y: number, height: number, fill: string) {
  const points = Array.from({ length: 15 }, (_, i) => [i * 50 - 32, y - r() * height])
  let contour = `M${points[0][0]} ${points[0][1]}`
  for (let i = 1; i < points.length; i++) {
    const [x, top] = points[i]
    const previous = points[i - 1][1]
    contour += ` Q${x-35} ${previous + (top-previous)*.2} ${x-23} ${(top+previous)*.5} T${x-8} ${top+3} Q${x-3} ${top-2} ${x} ${top}`
  }
  shape(ctx, contour + ' L700 480 H-32 Z', fill, '')
  for (let i = 1; i < points.length - 1; i++) {
    const [x, top] = points[i]
    shape(ctx, `M${x} ${top + 2} q-4 12 -13 17 l-8 17 m5 -8 l-18 19`, undefined, '#6d82732c', 1.3)
  }
}

function landscape(ctx: Brush, r: Random, winter: boolean, dusk: boolean) {
  const gradient = ctx.createLinearGradient(0, 0, 0, 480)
  gradient.addColorStop(0, winter ? '#d7ded7' : dusk ? '#e7c69f' : '#dfdfcb')
  gradient.addColorStop(.7, winter ? '#f2eee0' : '#f5e7cc')
  ctx.fillStyle = gradient
  ctx.fillRect(-30, -20, 700, 530)
  const sunX = 100 + r() * 435
  oval(ctx, sunX, 50 + r() * 58, 24, 24, dusk ? '#c77c58' : '#c6a078')
  mountain(ctx, r, 217, 112, winter ? '#b5c4bc' : '#b1bdae')
  mountain(ctx, r, 260, 76, winter ? '#9caea6' : '#97a998')
  for (let i = 0; i < 19; i++) {
    const x = r() * 642, y = 103 + r() * 137
    shape(ctx, `M${x} ${y} q25 -3 62 -2`, undefined, '#f9eed542', 1 + r() * 4)
  }
  shape(ctx, 'M-50 303 Q75 259 189 290 T414 273 Q530 235 695 265 V510 H-50Z', winter ? '#d2d6ca' : '#acb396', '')
  shape(ctx, 'M-50 354 Q127 320 257 344 Q432 370 700 307 V540 H-50Z', winter ? '#e6e5d7' : '#c1b799', '')
}

function trail(ctx: Brush) {
  shape(ctx, 'M710 277 Q523 274 489 316 Q466 341 380 353 Q236 372 174 420 L66 510 H493 Q417 473 432 433 Q456 397 527 369 Q566 352 545 324 Q520 299 710 282Z', '#ded0ad', '')
  shape(ctx, 'M67 509 Q170 402 237 392 M400 362 Q478 347 484 338 M428 457 q-8 -31 20 -49', undefined, '#988e74', 1.6)
}

function tufts(ctx: Brush, r: Random, winter = false) {
  for (let i = 0; i < 64; i++) {
    const x = r() * 660 - 10, y = 360 + r() * 140
    const s = (y - 300) / 170
    place(ctx, x, y, s, s, () => shape(ctx, 'M-8 -3 Q-4 -6 0 0 Q-1 -9 -6 -14 M0 0 Q2 -6 5 -7 M8 1 l6 -1', undefined, winter ? '#898e7b' : '#777a5f', 1.1))
  }
}

// Natural ink leaves are groups of tapered strokes over a branching trunk.
function tree(ctx: Brush, x: number, y: number, size: number, evergreen: boolean, bare: boolean, r: Random) {
  place(ctx, x, y, size, size, () => {
    shape(ctx, 'M-16 4 Q-4 -36 -12 -63 Q-20 -95 -4 -132 Q1 -145 -1 -179 Q9 -151 1 -125 Q-9 -98 -1 -82 Q18 -111 38 -121 Q11 -98 2 -66 Q-3 -37 9 1 L22 6 Q9 8 -2 6 L-23 10Z', bark, ink, 2.2)
    shape(ctx, 'M-7 -69 Q-24 -96 -61 -108 M-9 -91 Q15 -129 49 -145 M-2 -128 Q-25 -146 -49 -147 M2 -153 Q13 -167 26 -174', undefined, ink, 4)
    shape(ctx, 'M-7 -74 Q-27 -100 -60 -106 M-1 -94 Q17 -125 46 -142 M-1 -129 Q-20 -143 -45 -145', undefined, '#886953', 2)
    shape(ctx, 'M-9 -5 Q0 -38 -6 -56 M-5 -80 Q-14 -102 -4 -120', undefined, '#c7a47c', 1.4)
    for (const [cx, cy, span] of [[-56,-110,35],[49,-145,39],[-44,-147,27],[26,-177,31],[-1,-183,23],[36,-122,26]]) {
      for (let k = 0; k < (bare ? 7 : 28); k++) {
        const dx = (r() - .5) * span * 2, dy = (r() - .5) * (evergreen ? 10 : 25)
        if (bare) {
          shape(ctx, `M${cx} ${cy} q${dx*.6} -3 ${dx} ${dy-13} m${-dx*.35} 6 l${dx*.24} -12`, undefined, '#665b4b', 1)
        } else if (evergreen) {
          place(ctx, cx + dx, cy + dy, .7 + r() * .65, .8 + r() * .6, () => {
            shape(ctx, 'M-9 2 Q-4 -1 0 -8 L0 -2 L5 -11 L3 -3 L12 -7 L7 -1 L16 -3 Q5 4 -9 2Z', k % 3 ? pineInk : '#607a65', '')
          })
        } else {
          oval(ctx, cx + dx, cy + dy, 6 + r() * 6, 2 + r() * 4, k % 3 ? '#a28751' : '#bd9c59', -r() * .75)
        }
      }
    }
  })
}

function house(ctx: Brush, x: number, y: number, scale: number) {
  place(ctx, x, y, scale, scale, () => {
    shape(ctx, 'M-113 0 L-113 -94 L85 -106 L125 -89 V-1 L82 13Z', '#d0b995')
    shape(ctx, 'M85 -105 L128 -90 V2 L85 12Z', '#9e886b')
    shape(ctx, 'M-27 -1 V-78 L19 -80 V3Z', '#4f4a3d')
    shape(ctx, 'M-85 -37 V-72 L-46 -74 V-38Z M36 -40 V-79 L65 -82 V-43Z', '#899182', bark, 3)
    shape(ctx, 'M-71 -72 v34 m12 -35 v34 M49 -80 v39 M-83 -55 l36 -1 M37 -60 l26 -2', undefined, bark, 2)
    shape(ctx, 'M-146 -93 Q-107 -103 -67 -139 L57 -148 Q71 -126 103 -111 L151 -89 Q113 -88 79 -102 L-114 -86Z', '#626a59', ink, 3)
    shape(ctx, 'M-149 -95 Q-136 -90 -109 -96 L79 -111 Q118 -93 150 -89 M-71 -141 Q-16 -139 58 -151', undefined, ink, 3.7)
    for (let i = 0; i < 15; i++) {
      const start = -61 + i * 8
      shape(ctx, `M${start} ${-135-i*.48} q-9 18 -26 36`, undefined, '#9c9d7f', 1.3)
    }
    shape(ctx, 'M-32 0 l51 4 11 5 -69 -4Z M-40 7 l70 4 10 6 -88 -5Z', '#a4a08b')
  })
}

type Pose = 'walk' | 'staff' | 'point' | 'bow' | 'sit' | 'work' | 'carry' | 'look'
// Positions are anchored at the feet; positive facing points toward the right.
function person(ctx: Brush, x: number, y: number, size: number, facing: number, robe: string, pose: Pose, elder = false) {
  const seated = pose === 'sit', bent = pose === 'bow' || pose === 'work'
  const headX = bent ? 14 : pose === 'carry' ? 5 : 0
  const headY = seated ? -53 : bent ? -69 : -84
  place(ctx, x, y, size * facing, size, () => {
    oval(ctx, 1, 2, seated ? 29 : 23, 3.5, '#45453634')
    if (!seated) {
      shape(ctx, pose === 'walk' || pose === 'staff' ? 'M-11 -17 L-23 -3 L-31 -1 Q-30 3 -19 2 L-1 -9 M9 -13 L16 -3 Q28 -4 26 1 L11 2 L1 -8' : 'M-8 -16 L-13 -3 L-18 0 Q-15 3 -4 1 L-1 -10 M5 -12 L9 -1 L23 0 Q24 -4 13 -5 L15 -16', '#49493d')
    }
    const cloak = seated
      ? 'M-2 -43 Q-14 -44 -18 -33 L-25 -9 Q-33 0 -24 3 Q-3 1 9 3 L31 0 Q34 -5 17 -11 L9 -37Z'
      : bent
        ? 'M9 -59 Q-2 -62 -10 -48 L-23 -15 L-26 -6 Q-15 -1 -3 -5 L11 -4 L24 -12 Q12 -37 17 -52Z'
        : 'M0 -72 Q-10 -73 -14 -59 Q-16 -38 -25 -11 Q-16 -9 -9 -4 L2 -9 L12 -6 L25 -12 Q14 -31 12 -52 L11 -64Z'
    shape(ctx, cloak, robe, ink, 2)
    const shoulder = headY + 15
    shape(ctx, `M${headX-4} ${shoulder-3} l9 10 4 -9 -6 -6Z`, '#ded2b1', ink, 1.2)
    shape(ctx, seated ? 'M-15 -12 Q-3 -15 9 -10 M-4 -33 L-9 -17' : 'M-14 -35 Q-2 -30 13 -34 M-4 -30 Q-6 -19 -11 -12 M5 -29 l9 17', undefined, '#424c3e', 1.4)
    if (!seated) shape(ctx, 'M-13 -37 Q-1 -32 13 -36 L13 -31 Q-1 -28 -14 -33Z', '#59523d', ink, 1)
    let sleeve: string
    let hand: [number, number]
    if (pose === 'point' || pose === 'staff') {
      sleeve = 'M0 -64 Q6 -68 12 -58 L23 -54 L37 -58 L40 -49 L21 -42 Q12 -43 3 -50'; hand = [40,-55]
    } else if (pose === 'work' || pose === 'bow') {
      sleeve = 'M9 -53 Q15 -58 18 -46 L25 -40 L39 -41 L43 -32 L23 -29 Q12 -32 6 -43'; hand = [42,-37]
    } else if (seated) {
      sleeve = 'M0 -36 Q5 -42 10 -34 L16 -25 L26 -26 L29 -19 L14 -16 Q6 -19 0 -28'; hand = [29,-23]
    } else if (pose === 'carry') {
      sleeve = 'M-4 -63 Q3 -69 10 -58 L14 -55 L17 -72 L23 -70 L22 -48 L11 -44 Q-1 -47 -4 -55'; hand = [20,-74]
    } else {
      sleeve = 'M0 -64 Q6 -67 10 -59 L15 -48 L24 -44 L21 -36 L9 -37 Q-1 -45 -5 -55'; hand = [22,-42]
    }
    shape(ctx, sleeve, robe, ink, 1.8)
    oval(ctx, hand[0], hand[1], 4.2, 2.6, '#cda784', -.2)
    if (pose === 'staff') {
      shape(ctx, 'M40 -77 L41 -77 L44 3', undefined, bark, 2.7)
      shape(ctx, 'M40 -67 l2 1 M40 -51 l2 1 M42 -23 l2 0', undefined, ink, 1)
    }
    place(ctx, headX, headY, 1, 1, () => {
      shape(ctx, 'M-8 -5 Q-8 -15 2 -13 Q11 -12 10 -3 L13 1 L10 2 Q10 8 5 10 L5 15 L-3 11 L-4 6 Q-10 3 -8 -5Z', '#d8b694', ink, 1.5)
      shape(ctx, 'M-8 4 Q-12 -2 -10 -9 Q-8 -17 1 -16 Q8 -16 10 -11 L7 -8 Q2 -8 -1 -9 Q-1 -4 -5 -1 L-4 4Z', '#393d34', ink, 1)
      oval(ctx, -6, -17, elder ? 5 : 4.4, 4.7, '#3c4036')
      shape(ctx, 'M-10 -16 l9 -2 M5 -4 l3 0', undefined, '#6f5c45', 1.2)
      if (elder) shape(ctx, 'M3 6 L7 7 L11 5 Q12 15 5 23 Q6 17 2 11Z', '#716d5a', ink, 1)
    })
  })
}

function bowl(ctx: Brush, x: number, y: number, s: number) {
  place(ctx, x, y, s, s, () => {
    shape(ctx, 'M-11 -6 Q0 -9 11 -6 Q8 2 3 3 H-3 Q-9 1 -11 -6Z', '#b8c2ad', ink, 1.5)
    shape(ctx, 'M-9 -5 Q0 -3 9 -5', undefined, '#7d674e', 1)
  })
}

function basket(ctx: Brush, x: number, y: number, size: number) {
  place(ctx, x,y,size,size, () => {
    shape(ctx, 'M-17 -19 Q-13 -27 -5 -22 Q2 -31 7 -24 Q17 -27 17 -18Z', '#858665')
    shape(ctx, 'M-20 -18 Q0 -14 20 -19 L15 -1 Q2 5 -14 0Z', straw)
    for (let i = -14; i < 17; i += 5) shape(ctx, `M${i} -16 l2 14`, undefined, '#796041', 1)
    shape(ctx, 'M-18 -12 Q0 -7 18 -12 M-16 -6 Q0 -1 16 -7', undefined, bark, 1.4)
  })
}

function carryingPole(ctx: Brush, x: number, y: number, scale: number) {
  place(ctx, x,y,scale,scale,() => {
    shape(ctx, 'M-55 -63 Q-4 -79 54 -65', undefined, bark, 3)
    for (const side of [-1,1]) {
      const end = side * 53
      shape(ctx, `M${end-12} -23 L${end} -64 L${end+13} -23`, undefined, ink, 1.3)
      basket(ctx, end, -7, .85)
    }
  })
}

function creek(ctx: Brush, r: Random) {
  shape(ctx, 'M-40 362 Q85 316 201 335 T413 323 Q515 284 704 282 L700 411 Q562 361 447 396 Q291 454 94 425 L-40 459Z', '#9cb5a7', '#738c7e', 1.5)
  for (let i = 0; i < 35; i++) {
    const x = r()*660, y = 343 + (1-x/660)*34 + r()*16
    shape(ctx, `M${x} ${y} q11 -3 27 -2`, undefined, '#dbe0c9', 1.5)
  }
  for (const [x,y,s] of [[132,407,1.2],[223,382,.9],[319,367,1],[413,346,.8],[489,329,.7]]) {
    place(ctx,x,y,s,s,() => {
      shape(ctx, 'M-28 0 Q-24 -11 -8 -12 Q5 -21 20 -10 L30 -3 Q14 5 -12 4Z', stone, '#5f6b5b', 1.5)
      shape(ctx, 'M-26 4 Q-5 10 28 2', undefined, '#ece9cf', 2)
    })
  }
}

function woodBench(ctx: Brush, x: number, y: number, scale: number) {
  place(ctx, x,y,scale,scale,() => {
    shape(ctx, 'M-87 -45 L69 -50 L88 -40 L-72 -32Z M-72 -32 L88 -40 V-30 L-72 -21Z', '#ae8557')
    shape(ctx, 'M-62 -24 L-57 -25 L-65 4 L-73 4Z M65 -31 L71 -32 L78 -4 L70 -3Z', bark)
    shape(ctx, 'M-78 -42 Q-27 -39 46 -46 M-47 -36 l66 -5', undefined, '#765f43', 1)
  })
}

type Story = (ctx: Brush, panel: number, alternate: boolean, r: Random) => void

const reunion: Story = (ctx, panel, alt, r) => {
  if (panel === 0) {
    house(ctx, 494, 280, .49)
    trail(ctx)
    tree(ctx, 570, 315, .63, true, false, r)
    tree(ctx, 14, 403, 1.4, false, false, r)
    person(ctx, 195, 413, 1.29, 1, cinnabar, alt ? 'walk' : 'staff')
    place(ctx, 173, 331, 1, 1, () => shape(ctx, 'M-11 -5 Q-12 -21 -5 -20 Q7 -20 12 -5 L15 13 Q1 20 -17 12Z', straw))
  } else if (panel === 1) {
    house(ctx, 480, 347, 1.2)
    person(ctx, 234, 390, 1.32, 1, cinnabar, 'bow')
    person(ctx, 389, 376, 1.28, -1, sage, alt ? 'point' : 'bow', true)
    tree(ctx, 47, 389, 1.27, true, false, r)
  } else {
    house(ctx, 498, 302, .72)
    tree(ctx, 70, 365, 1.52, true, false, r)
    person(ctx, 207, 385, 1.7, 1, cinnabar, 'sit')
    person(ctx, 421, 384, 1.7, -1, sage, 'sit', true)
    woodBench(ctx, 317, 408, .74)
    bowl(ctx, 276, 372, 1); bowl(ctx, 355, 372, 1)
    shape(ctx, 'M302 358 Q302 344 316 344 Q330 344 331 361 Q323 370 305 365Z M305 351 l-12 -5 7 13 7 0 M329 351 q17 -7 9 6 l-7 2', '#90765a')
    shape(ctx, 'M308 344 Q316 338 324 344 M316 337 Q310 329 317 321', undefined, '#6c7466', 1.5)
  }
}

const crossing: Story = (ctx, panel, alt, r) => {
  tree(ctx, 552, 292, .82, true, false, r)
  creek(ctx, r)
  if (panel === 0) {
    person(ctx, 92, 427, .99, 1, ochre, 'walk')
    person(ctx, 165, 415, 1.13, 1, sage, 'staff', true)
    person(ctx, 239, 410, 1.17, 1, cinnabar, 'look')
  } else if (panel === 1) {
    person(ctx, 183, 416, 1.08, 1, cinnabar, 'look')
    person(ctx, 322, 363, 1.37, 1, sage, 'staff', true)
    basket(ctx, 374, 399, .75)
    person(ctx, 75, 428, .82, 1, ochre, 'look')
  } else {
    person(ctx, 487, 325, .86, -1, sage, 'look', true)
    person(ctx, 325, 362, 1.23, -1, cinnabar, 'staff')
    person(ctx, 160, 405, 1, 1, ochre, alt ? 'point' : 'walk')
  }
}

const carpenter: Story = (ctx, panel, alt, r) => {
  house(ctx, 104, 297, .67)
  tree(ctx, 580, 310, .85, false, false, r)
  if (panel === 1) {
    // A close-up of two hands, one blade and the wet sharpening stone.
    shape(ctx, 'M-30 191 L700 113 V490 H-30Z', '#ba9669', bark, 3)
    for (let i = 0; i < 30; i++) {
      const x = r() * 650, y = 193 + r() * 289
      shape(ctx, `M${x} ${y} q32 1 69 -5 t43 -2`, undefined, '#97754d', 1)
    }
    ctx.save()
    ctx.translate(320,275)
    ctx.scale(1.38,1.38)
    ctx.translate(-320,-275)
    shape(ctx, 'M218 323 L390 301 L433 322 L264 352Z M264 352 L433 322 L432 343 L261 375 L216 345 L218 323Z', '#819183')
    shape(ctx, 'M250 330 l113 -18 M275 341 l113 -19', undefined, '#d1d6bc', 2)
    shape(ctx, 'M30 130 Q139 180 199 227 L253 274 L274 287 L264 318 L219 305 Q115 279 37 243Z', cinnabar)
    shape(ctx, 'M242 272 q9 17 -7 34 M69 197 q80 24 146 78', undefined, '#884e3c', 2)
    shape(ctx, 'M262 285 q15 -7 20 4 l19 15 -8 12 -26 -6 -7 -8Z', '#d0a683')
    shape(ctx, 'M297 298 L347 287 L374 311 L320 327Z', '#4e5b52')
    shape(ctx, 'M320 327 L374 311 L371 316 L322 333Z', '#ece7c9')
    shape(ctx, 'M620 110 Q507 163 428 224 L364 266 L376 296 L419 287 Q506 266 620 229Z', cinnabar)
    shape(ctx, 'M387 251 q1 19 12 39 M458 243 q53 -37 104 -49', undefined, '#884e3c', 2)
    shape(ctx, 'M368 270 q-12 0 -20 8 l-18 17 7 8 30 -10 12 -7Z', '#d2aa88')
    bowl(ctx, 473, 326, 1.5)
    ctx.restore()
  } else {
    person(ctx, 294, 389, 1.55, 1, cinnabar, 'work', alt)
    woodBench(ctx, 385, 391, 1.22)
    shape(ctx, 'M327 326 L365 321 L380 329 L339 336Z M339 336 L380 329 L378 336 L341 342Z', '#795b3f')
    shape(ctx, 'M348 326 l-4 -17 8 -2 8 16Z', '#46534a')
    if (panel === 0) {
      shape(ctx, 'M380 333 l20 -6 -6 4 13 -4 M395 338 l24 -5', undefined, '#76563c', 2)
    } else {
      shape(ctx, 'M371 328 C383 327 399 310 390 302 C380 296 375 311 387 315 C407 324 414 305 403 296 M402 334 Q422 319 429 328 Q436 336 425 339 C416 340 419 331 426 331', undefined, '#a77544', 4)
      for (let i=0;i<7;i++) {
        const x=345+r()*142, y=373+r()*27
        shape(ctx, `M${x} ${y} q7 -8 14 -4 q8 7 -2 8 q-7 -2 0 -5`, undefined, '#a77b47', 2)
      }
    }
  }
}

const burdens: Story = (ctx, panel, alt, r) => {
  trail(ctx)
  house(ctx, 513, 286, .57)
  tree(ctx, 62, 350, 1.04, false, false, r)
  if (panel === 0) {
    person(ctx, 208, 386, 1.24, 1, cinnabar, 'point')
    person(ctx, 403, 393, 1.16, -1, sage, 'look')
    basket(ctx, 283, 398, 1.5); basket(ctx, 353, 400, 1.5)
    shape(ctx, 'M254 405 Q347 394 397 403', undefined, bark, 4)
  } else if (panel === 1) {
    person(ctx, 336, 392, 1.43, 1, cinnabar, 'carry')
    carryingPole(ctx, 336, 392, 1.43)
    person(ctx, 146, 394, 1.07, 1, sage, alt ? 'point' : 'look')
  } else {
    person(ctx, 237, 405, 1.16, 1, cinnabar, 'walk')
    person(ctx, 357, 389, 1.09, 1, sage, 'walk')
    for (const [hx,hy] of [[263,357],[381,343]]) {
      shape(ctx,`M${hx-10} ${hy+19} Q${hx} ${hy-19} ${hx+12} ${hy+19}`,undefined,bark,2)
      basket(ctx,hx,hy+37,1.02)
    }
  }
}

const reflection: Story = (ctx, panel, alt, r) => {
  house(ctx, 488, 286, .58)
  tree(ctx, 71, 348, 1.04, false, false, r)
  woodBench(ctx, 340, 407, .82)
  if (panel === 0) {
    person(ctx, 276, 397, 1.22, 1, cinnabar, 'sit')
    bowl(ctx, 327, 370, 1)
    shape(ctx, 'M304 359 Q320 350 336 359 M315 350 l-2 -13 M325 350 l5 -13', undefined, '#6b745e', 1.5)
  } else if (panel === 1) {
    person(ctx, 307, 398, 1.34, alt ? -1 : 1, sage, 'bow')
    shape(ctx, 'M363 337 L417 327 L427 337 L372 347Z', '#d7c6a4', ink, 1.2)
    shape(ctx, 'M376 340 l36 -7 M380 345 l29 -6', undefined, '#8d765a', 1)
  } else {
    person(ctx, 291, 407, 1.2, 1, cinnabar, 'walk')
    person(ctx, 420, 399, 1.02, -1, sage, 'look', true)
    shape(ctx, 'M350 349 q24 -13 47 0', undefined, '#697863', 2)
  }
}

const selfExamination: Story = (ctx, panel, alt, r) => {
  house(ctx, 500, 286, .56)
  tree(ctx, 67, 350, 1.02, false, false, r)
  if (panel === 0) {
    woodBench(ctx, 360, 408, .84)
    person(ctx, 250, 402, 1.28, 1, cinnabar, 'bow')
    person(ctx, 427, 399, 1.12, -1, sage, 'look', true)
    shape(ctx, 'M303 349 L370 337 L382 347 L314 359Z', '#d7c6a4', ink, 1.2)
    shape(ctx, 'M316 351 l47 -9 M320 356 l39 -8', undefined, '#8d765a', 1)
  } else if (panel === 1) {
    person(ctx, 217, 404, 1.26, 1, cinnabar, alt ? 'point' : 'bow')
    person(ctx, 425, 402, 1.22, -1, sage, 'bow')
    shape(ctx, 'M287 361 Q322 344 359 361', undefined, '#697863', 2)
    bowl(ctx, 322, 374, .92)
  } else {
    woodBench(ctx, 396, 411, .88)
    person(ctx, 236, 399, 1.28, 1, sage, 'staff', true)
    person(ctx, 445, 404, 1.12, -1, cinnabar, 'sit')
    shape(ctx, 'M326 345 L390 334 L400 344 L336 355Z', '#d7c6a4', ink, 1.2)
    shape(ctx, 'M340 347 l42 -8 M343 352 l38 -7', undefined, '#8d765a', 1)
  }
}

const winterPine: Story = (ctx, panel, alt, r) => {
  if (panel === 2) {
    tree(ctx, 375, 449, 1.99, true, false, r)
    tree(ctx, 89, 342, .58, false, true, r)
    person(ctx, 166, 411, 1.14, 1, cinnabar, 'point')
    shape(ctx, 'M259 229 q26 -10 48 -3 M422 96 q21 -6 38 -3 M273 152 q19 -5 37 -1', undefined, '#f6f3df', 4)
  } else {
    tree(ctx, 399, 340, 1.13, true, false, r)
    tree(ctx, 507, 325, .9, false, panel === 1, r)
    tree(ctx, 256, 351, .98, false, panel === 1, r)
    tree(ctx, 113, 345, .84, false, panel === 1, r)
    person(ctx, panel === 0 ? 103 : 182, 419, 1.08, 1, cinnabar, alt || panel === 1 ? 'staff' : 'walk')
  }
  if (panel > 0) {
    for (let i=0;i<(panel===1?230:58);i++) {
      const x=r()*660, y=r()*480, length=r()*2+1
      shape(ctx,`M${x} ${y} l${-length} ${length*1.7}`,undefined,'#fffae5b3',.7+r()*1.5)
    }
  }
}

const stories: Record<string, Story> = {
  'ly-01-001': reunion, 'ly-07-022': crossing, 'ly-15-010': carpenter,
  'ly-15-024': burdens, 'ly-09-028': winterPine,
}

export function renderComicPanels(passageId: string, variant: number, passageText = ''): string[] {
  const story = stories[passageId] || (/三省|为人谋|不忠|不信|不习/.test(passageText) ? selfExamination
    : /省|忠|信|习/.test(passageText) ? reflection
    : /朋|友|宾|客/.test(passageText) ? reunion
      : /师|学|行|教/.test(passageText) ? crossing
      : /工|器|事|艺/.test(passageText) ? carpenter
        : /己|人|欲|恕/.test(passageText) ? burdens
          : /岁|寒|松|柏/.test(passageText) ? winterPine : reflection)
  const version = Math.floor(variant) >>> 0
  const alternate = !!(version % 2)
  const quoteSeed = Number(passageId.replace(/\D/g, ''))
  return [0,1,2].map(panel => {
    const canvas = document.createElement('canvas')
    canvas.width = 640
    canvas.height = 480
    const ctx = canvas.getContext('2d')
    if (!ctx) throw new Error('当前浏览器无法绘制画面。')
    const r = randomSource(quoteSeed + Math.imul(version + 1, 7919) + panel * 919)
    ctx.lineCap = 'round'
    ctx.lineJoin = 'round'
    // Each edition uses one consistent direction of travel and light across its strip.
    const winter = story === winterPine && panel > 0
    ctx.save()
    if (alternate) { ctx.translate(640,0); ctx.scale(-1,1) }
    const zoom = 1 + (version % 3) * .055
    ctx.translate(320,270)
    ctx.scale(zoom,zoom)
    ctx.translate(-320,-270)
    landscape(ctx,r,winter,!winter && version % 3 === 1)
    tufts(ctx,r,winter)
    story(ctx,panel,alternate,r)
    ctx.restore()
    for (let i=0;i<3000;i++) {
      ctx.fillStyle = i % 2 ? '#5f4d3020' : '#fff9de36'
      ctx.fillRect(r()*640,r()*480, .8+r()*1.7, .65)
    }
    return canvas.toDataURL('image/png')
  })
}
