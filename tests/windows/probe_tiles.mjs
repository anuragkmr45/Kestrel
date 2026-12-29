// Optional Windows-only QA probe. Fresh browser profile and private pipe, no HTTP listener.
import assert from 'node:assert/strict'
import {execFileSync, spawn} from 'node:child_process'
import {createHash} from 'node:crypto'
import {once} from 'node:events'
import {existsSync, mkdtempDisposableSync, realpathSync, writeFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {dirname, join, resolve, sep} from 'node:path'

const chrome = join(process.env.ProgramFiles, 'Google', 'Chrome', 'Application', 'chrome.exe')
assert.equal(process.platform, 'win32')
assert.ok(existsSync(chrome))
const evidence = realpathSync(join(process.env.LOCALAPPDATA, 'Kestrel', 'development', 'evidence'))
const checkout = realpathSync('.').toLowerCase()
assert.ok(evidence.toLowerCase() !== checkout && !evidence.toLowerCase().startsWith(checkout + sep))
const root = realpathSync(tmpdir())
const profile = mkdtempDisposableSync(join(root, 'kestrel-preview-'))
assert.equal(dirname(realpathSync(profile.path)), root)
assert.equal(realpathSync(profile.path), resolve(profile.path))
const browser = spawn(chrome, ['--headless', '--remote-debugging-pipe', '--disable-background-networking', '--hide-scrollbars',
    '--no-first-run', '--no-default-browser-check', '--user-data-dir=' + profile.path, 'about:blank'],
    {stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'], windowsHide: true})
const exit = once(browser, 'exit')
const pending = new Map()
let count = 0
let buffer = ''
let sessionId
browser.stdio[4].setEncoding('utf8').on('data', chunk => {
    buffer += chunk
    assert.ok(buffer.length < 8000000)
    let end
    while ((end = buffer.indexOf('\0')) !== -1) {
        const msg = JSON.parse(buffer.slice(0, end))
        buffer = buffer.slice(end + 1)
        pending.get(msg.id)?.(msg)
    }
})
function command(method, params = {}) {
    return new Promise((accept, reject) => {
        const id = ++count
        const timer = setTimeout(() => {
            pending.delete(id)
            reject(new Error('Timed out in ' + method))
        }, 6000)
        pending.set(id, response => {
            pending.delete(id)
            clearTimeout(timer)
            if (response.error) reject(new Error('Browser refused ' + method))
            else accept(response.result)
        })
        browser.stdio[3].write(JSON.stringify({id, sessionId, method, params}) + '\0')
    })
}

async function inspect(mode) {
    const query = function(mode) {
        if (mode !== 'original') document.getElementById(mode).click()
        const visible = selector => [...document.querySelectorAll(selector)].filter(n => n.getClientRects().length)
        return {
            products: visible('tbody th').map(n => n.textContent).join(''),
            labels: visible('svg .product').map(n => n.textContent).join(''),
            table: visible('tbody td').map(n => Number(n.textContent)),
            totals: visible('tfoot td').map(n => Number(n.textContent)),
            values: visible('svg .amount').map(n => Number(n.textContent)),
            bars: visible('svg rect').map(n => Number(n.getAttribute(mode === 'original' ? 'height' : 'width'))),
            panels: visible('section figure, section article').length,
            overflow: document.documentElement.scrollWidth > innerWidth,
            actions: document.querySelectorAll('a,script,form,iframe,object,[src]').length
        }
    }
    const result = await command('Runtime.evaluate', {
        expression: '(' + query.toString() + ')(' + JSON.stringify(mode) + ')', returnByValue: true
    })
    assert.ok(!result.exceptionDetails)
    const expected = mode === 'prior' ? [50,60,40,20,10] : [90,50,80,60,70,40,60,20,50,10]
    assert.deepEqual(result.result.value, {
        products:'ABCDE', labels:'ABCDE', table:expected, totals:mode === 'prior' ? [180] : [350,180],
        values:expected, bars:expected.map(n => n * (mode === 'original' ? 2 : 5)),
        panels:2, overflow:false, actions:0
    })
}

async function draw(edited, width) {
    const html = execFileSync('python', ['-B', '-c',
        'from deploy.windows import tile_preview as t;import sys;sys.stdout.buffer.write(t.render(edited=' +
        (edited ? 'True' : 'False') + '))'], {windowsHide:true, maxBuffer:32768})
    const {frameTree} = await command('Page.getFrameTree')
    await command('Emulation.setDeviceMetricsOverride', {width, height:1100, deviceScaleFactor:1, mobile:false})
    await command('Page.setDocumentContent', {frameId:frameTree.frame.id, html:html.toString('utf8')})
    for (const mode of edited ? ['both','prior','both'] : ['original']) {
        await inspect(mode)
        if (edited && process.argv.includes('--capture')) {
            const {data} = await command('Page.captureScreenshot', {format:'png', captureBeyondViewport:true})
            const bytes = Buffer.from(data,'base64')
            const key = createHash('sha256').update(bytes).digest('hex').slice(0,16)
            const path = join(evidence, 'k30-' + mode + '-' + width + '-' + key + '.png')
            if (!existsSync(path)) writeFileSync(path, bytes, {flag:'wx'})
        }
    }
}

try {
    const {targetId} = await command('Target.createTarget', {url:'about:blank'})
    sessionId = (await command('Target.attachToTarget', {targetId, flatten:true})).sessionId
    await command('Page.enable')
    await command('Network.enable')
    await command('Network.emulateNetworkConditions', {offline:true, latency:0, downloadThroughput:0, uploadThroughput:0})
    for (const width of [1210, 390]) {
        await draw(false, width)
        await draw(true, width)
        await draw(false, width)
    }
    console.log('PASS two widths, original, horizontal, prior year, both years and original refresh')
} finally {
    sessionId = undefined
    if (browser.exitCode === null) {
        try { await command('Browser.close') }
        catch { if (browser.exitCode === null) browser.kill() }
    }
    const deadline = setTimeout(() => { if (browser.exitCode === null) browser.kill() }, 5000)
    await exit
    clearTimeout(deadline)
    assert.equal(dirname(realpathSync(profile.path)), root)
    assert.equal(realpathSync(profile.path), resolve(profile.path))
    profile.remove()
}
