'use strict'

// Run "node tests/check_release.cjs" after npm run release with the demo cards.
// Execute the packaged JS and template bindings. No native drawing or BLE in Node.
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { test } = require('node:test')
const vm = require('node:vm')

const build = join(__dirname, '..', 'MyCardsWalletV2', 'build')
const manifest = JSON.parse(readFileSync(join(build, 'manifest.json'), 'utf8'))
const width = manifest.config.designWidth
const height = { 212: 520, 336: 480 }[width]

// The toolkit emits one default factory per bundle. Pages also have an entry
// factory. Evaluate template conditions, loops and bindings on each render.
const aiot = {
  __ce__(tag, { __opts__: opts }, children) {
    const node = { tag }
    for (const [name, value] of Object.entries(opts)) {
      node[name] = typeof value === 'function' ? value() : value
    }
    return [node, ...children.flat(Infinity)]
  },
  __ci__({ __opts__ }, body) {
    return __opts__.shown() ? body() : []
  },
  __cf__({ __opts__ }, body) {
    const items = __opts__.exp()
    return (items.__list__ ?? items).map((item, i) => body(i, item))
  },
}

function watch() {
  const files = new Map()
  const writes = []
  let route, page, timer = 0, exited = false
  const brightness = {
    getValue: ({ success }) => success({ value: 72 }),
    setValue: ({ value }) => writes.push(value),
    setKeepScreenOn() {},
  }
  const navigate = request => { route = request }
  const modules = {
    'system.router': { push: navigate, replace: navigate, back: () => navigate({ uri: 'back' }) },
    'system.vibrator': { vibrate() {} },
    'system.brightness': brightness,
    'system.file': {
      readText({ uri, success, fail }) {
        if (files.has(uri)) success({ text: files.get(uri) })
        else fail({}, 300)
      },
      writeText({ uri, text, success, complete }) {
        files.set(uri, text)
        success?.()
        complete?.()
      },
    },
  }
  const context = vm.createContext({
    aiot,
    setTimeout: () => ++timer, setInterval: () => ++timer,
    clearTimeout() {}, clearInterval() {},
    $app_require$(name) {
      const api = modules[name.replace(/^@app-module\//, '')]
      assert.ok(api, 'Unexpected API ' + name)
      return api
    },
  })
  function load(path) {
    const filename = join(build, path + '.js')
    const source = readFileSync(filename, 'utf8').replace(/^export default\s+/, '')
    const factory = vm.runInContext('(' + source + ')', context, { filename })
    const mod = {}
    factory(context, context, context, mod, {})
    mod.entry?.(mod)
    return mod.default
  }
  const app = load('app')
  app.onCreate()
  function open(name, params = {}) {
    page?.onHide?.()
    page?.onDestroy?.()
    const path = 'pages/' + name
    const def = load(path + '/' + manifest.router.pages[path].component)
    page = Object.assign(def, def.data, { $app: { $def: app, exit() { exited = true } } })
    // Vela passes internal route parameters as strings.
    for (const key of Object.keys(params)) page[key] = String(params[key])
    page.onInit()
    page.onShow?.()
    assert.ok(page.template().length > 0, 'Empty ' + name)
    return page
  }
  function follow(name) {
    assert.equal(route?.uri, '/pages/' + name)
    const params = route.params
    route = undefined
    return open(name, params)
  }
  return { app, open, follow, brightness, writes, exited: () => exited }
}

function swipe(page, dx, dy) {
  const { events } = page.template()[0]
  const start = { clientX: width / 2, clientY: height / 2 }
  events.touchstart({ touches: [start] })
  events.touchend({ changedTouches: [{ clientX: start.clientX + dx, clientY: start.clientY + dy }] })
}

function element(page, cls) {
  const node = page.template().find(n => n.classList?.includes(cls))
  assert.ok(node, 'Missing .' + cls)
  return node
}

test('built package and demo cards match the requested device', () => {
  const profile = process.argv[2] || (width === 336 ? 'band10pro' : 'band')
  assert.ok(['band', 'band10pro'].includes(profile))
  const pro = profile === 'band10pro'
  assert.equal(width, pro ? 336 : 212)
  assert.equal(manifest.package, 'com.custom.mycardswallet' + (pro ? '.pro' : ''))
  assert.equal(manifest.name, pro ? 'QR Pro' : 'QR')
  assert.equal(watch().app.starterCards.length, pro ? 7 : 4)
})

test('viewer renders every demo card, wraps both ways and exits on swipe right', () => {
  const w = watch()
  const viewer = w.open('detail')
  const cards = w.app.starterCards
  assert.ok(cards.some(c => c.format === 'QR'))
  assert.ok(cards.some(c => c.format === 'EAN13' && c.value === '4607025392415'))
  for (const card of cards) {
    assert.equal(viewer.curCardId, card.id)
    const nodes = viewer.template()
    if (card.format === 'QR') {
      const qr = nodes.find(n => n.tag === 'qrcode')
      assert.equal(qr.value, card.value)
      assert.ok(parseInt(qr.style.width) > 0 && parseInt(qr.style.width) <= width)
    } else {
      const bars = nodes.filter(n => n.classList?.includes('bc-bar'))
      assert.ok(bars.length > 0, 'Empty ' + card.format)
      assert.ok(viewer.curBcH <= height)
      assert.equal(bars.length, viewer.curBars.length)
      for (const { style } of bars) {
        const top = parseInt(style.top), h = parseInt(style.height)
        assert.ok(top >= 0 && h > 0 && top + h <= viewer.curBcH)
      }
    }
    swipe(viewer, 0, -100)
  }
  assert.equal(viewer.currentIndex, 0)
  swipe(viewer, 0, 100)
  assert.equal(viewer.currentIndex, cards.length - 1)
  element(viewer, 'peek-bot').events.click()
  assert.equal(viewer.currentIndex, 0)
  swipe(viewer, 80, 0)
  assert.ok(w.exited())
  assert.ok(w.writes.includes(255))
  assert.equal(w.writes.at(-1), 72)
})

test('menu, language, keyboard, save, edit and QR backup', () => {
  const w = watch()
  let viewer = w.open('detail')
  swipe(viewer, -80, 0)
  const menu = w.follow('cardmenu')
  assert.equal(menu.cardId, viewer.curCardId)
  menu.openAllSettings()
  const settings = w.follow('manage')
  const ruBuild = element(settings, 'ver-txt').value.includes('en-ru')
  const first = ruBuild && width === 336 ? 'ru' : 'en'
  assert.equal(w.app.userState.lang, first)
  const initialHeader = element(settings, 'hdr-txt').value
  settings.toggleLang()
  w.app.refreshCards()
  assert.equal(w.app.userState.lang, first === 'ru' ? 'en' : ruBuild ? 'ru' : 'zh')
  assert.notEqual(element(settings, 'hdr-txt').value, initialHeader)
  if (first === 'ru' || !ruBuild) settings.toggleLang()
  settings.addCard()
  let editor = w.follow('editor')
  editor.editName()
  let keyboard = w.follow('keyboard')
  keyboard.onMainTap(0, 0)
  keyboard.pickT9Idx(0)
  assert.equal(keyboard.text, ruBuild ? 'А' : 'A')
  keyboard.onBackPress()
  editor = w.follow('editor')
  assert.equal(editor.cardTitle, keyboard.text)
  editor.nextFormat()
  editor.nextFormat()
  assert.equal(editor.getCurFmt(), 'CODE128')
  editor.editValue()
  keyboard = w.follow('keyboard')
  for (const col of [0, 1, 2]) keyboard.onMainTap(0, col)
  keyboard.onBackPress()
  editor = w.follow('editor')
  assert.equal(editor.cardValue, '123')
  editor.save()
  viewer = w.follow('detail')
  assert.equal(viewer.curRightText, '123')
  swipe(viewer, -80, 0)
  w.follow('cardmenu').editCard()
  editor = w.follow('editor')
  editor.editValue()
  keyboard = w.follow('keyboard')
  keyboard.onMainTap(1, 0)
  keyboard.onBackPress()
  w.follow('editor').save()
  viewer = w.follow('detail')
  const saved = w.app.userState.userCards
  assert.equal(saved.length, 1)
  assert.equal(saved[0].value, '1234')
  w.open('manage').openBackup()
  const backup = w.follow('backup')
  assert.match(backup.template().find(n => n.tag === 'qrcode').value, /1234/)
  backup.toggleScope()
  assert.ok(backup.chunks.join('\n').includes('4607025392415'))
})

test('editor rejects an invalid EAN check digit and an oversized CODE39', () => {
  const w = watch()
  w.open('detail')
  const editor = w.open('editor')
  editor.cardTitle = 'Test'
  for (const [format, value] of [['EAN13', '4607025392418'], ['CODE39', 'A'.repeat(40)]]) {
    editor.fmtIdx = editor.fmtModes.indexOf(format)
    editor.cardValue = value
    editor.errMsg = ''
    editor.save()
    assert.ok(editor.errMsg, 'Missing error for ' + format)
    assert.equal(editor.busy, false)
    w.app.refreshCards()
    assert.equal(w.app.userState.userCards.length, 0)
  }
})

test('failed brightness read leaves display unchanged', () => {
  const w = watch()
  let reads = 0
  w.brightness.getValue = opts => { reads++; opts.fail?.({}, 300) }
  w.open('detail').onHide()
  assert.ok(reads > 0)
  assert.deepEqual(w.writes, [])
})

test('late brightness read after hiding viewer leaves display unchanged', () => {
  const w = watch()
  const pending = []
  w.brightness.getValue = opts => pending.push(opts)
  w.open('detail').onHide()
  assert.ok(pending.length > 0)
  for (const opts of pending) opts.success({ value: 72 })
  assert.deepEqual(w.writes, [])
})

test('invalid starter card displays an error and does not prevent navigation', () => {
  const w = watch()
  const p = w.open('detail')
  w.app.allCards = [
    { id: 'bad', title: 'Bad', format: 'EAN13', value: '4607025392418' },
    { id: 'ok', title: 'Good', format: 'INT2OF5', value: '0123456789012345678901234567' },
  ]
  p.renderCurrentCard()
  assert.ok(element(p, 'bc-error').value)
  swipe(p, 0, -100)
  assert.equal(p.barError, '')
  assert.ok(p.curBars.length > 0 && p.curBcH <= height)
})

test('compiled layout fits the selected display', () => {
  assert.ok(height)
  if (width === 336) assert.equal(manifest.minAPILevel, 2)
  const w = watch()
  function styles(name) {
    const rules = w.open(name).style
    const css = Object.fromEntries(rules.map(([selectors, props]) => [selectors[0][1], props]))
    assert.equal((css.page ?? css.root).width, width + 'px')
    return (selector, property) => parseInt(css[selector][property], 10)
  }
  const viewer = styles('detail')
  assert.ok(viewer('bc-box-wrap', 'height') <= height)
  const leftEdge = (width - viewer('bc-bar', 'width')) / 2
  assert.ok(viewer('bc-side-left', 'left') + viewer('bc-side-left', 'height') <= leftEdge)
  assert.ok(viewer('bc-side-right', 'left') >= width - leftEdge)
  assert.ok(viewer('bc-side-right', 'top') <= height)
  assert.ok(viewer('bc-side-right', 'top') >= viewer('bc-side-right', 'width'))
  styles('cardmenu')
  styles('manage')
  const kb = styles('keyboard')
  assert.equal(2 * kb('disp-hit', 'width'), kb('display', 'width'))
  assert.equal(kb('disp-stack', 'width') + kb('bs-btn', 'width'), kb('display-row', 'width'))
  assert.ok(kb('kb-btn', 'width') * 3 <= kb('kb-row', 'width'))
  assert.ok(kb('top-zone', 'height') + 4 * (kb('kb-row', 'height') + kb('kb-row', 'marginBottom')) <= height)
  const edit = styles('editor')
  assert.ok(edit('top-hdr', 'height') + 4 * (edit('row', 'height') + edit('row', 'marginBottom')) +
    edit('btn-save-dock', 'height') <= height)
  const backup = styles('backup')
  assert.ok(backup('qr', 'width') <= backup('qr-box', 'width'))
  assert.ok(backup('qr-box', 'width') <= width)
})
