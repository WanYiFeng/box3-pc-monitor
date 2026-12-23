// Electron 外壳：启动本地 Python 后端（Vue 3 前端由后端托管），再以原生窗口加载。
// 运行：cd pc/gui && npm run desktop        （或 pc/start_hub_gui.bat）
const { app, BrowserWindow, shell, dialog } = require('electron')
const { spawn } = require('child_process')
const path = require('path')
const http = require('http')
const net = require('net')

let pyProc = null
let win = null
let quitting = false

function pickPort(start = 8765) {
  return new Promise((resolve, reject) => {
    const tryPort = (p) => {
      if (p > start + 40) return reject(new Error('no free port'))
      const srv = net.createServer()
      srv.once('error', () => tryPort(p + 1))
      srv.once('listening', () => srv.close(() => resolve(p)))
      srv.listen(p, '127.0.0.1')
    }
    tryPort(start)
  })
}

function waitForServer(port, timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs
  return new Promise((resolve, reject) => {
    const tick = () => {
      if (quitting) return reject(new Error('cancelled'))
      const req = http.get({ host: '127.0.0.1', port, path: '/api/state', timeout: 1000 }, (res) => {
        res.resume()
        if (res.statusCode === 200) return resolve()
        retry()
      })
      req.on('error', retry)
      req.on('timeout', () => { req.destroy(); retry() })
    }
    const retry = () => {
      if (Date.now() > deadline) return reject(new Error('timeout'))
      setTimeout(tick, 300)
    }
    tick()
  })
}

function pythonCandidates() {
  if (process.env.BOX3_PYTHON) return [process.env.BOX3_PYTHON]
  return process.platform === 'win32' ? ['python', 'py'] : ['python3', 'python']
}

function startBackend(port) {
  const backend = path.join(__dirname, '..', '..', 'box3_hub_gui.py')
  const args0 = ['--no-browser', '--port', String(port)]
  return new Promise((resolve, reject) => {
    const cands = pythonCandidates()
    let idx = 0
    const attempt = () => {
      if (idx >= cands.length) return reject(new Error('未找到可用的 Python（请安装 Python 3 并加入 PATH，或设置环境变量 BOX3_PYTHON）'))
      const py = cands[idx++]
      const args = (process.platform === 'win32' && py === 'py') ? ['-3', backend, ...args0] : [backend, ...args0]
      const env = { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' }
      delete env.ELECTRON_RUN_AS_NODE
      const proc = spawn(py, args, {
        cwd: path.join(__dirname, '..', '..', '..'),
        env,
        stdio: ['ignore', 'pipe', 'pipe'],
        windowsHide: true
      })
      let started = false
      proc.once('error', () => { if (!started) attempt() })
      proc.once('spawn', () => { started = true; pyProc = proc; resolve(proc) })
      proc.stdout.on('data', (d) => process.stdout.write(d))
      proc.stderr.on('data', (d) => process.stderr.write(d))
      proc.on('exit', () => {
        if (pyProc === proc) pyProc = null
        // 用户在界面点“退出”导致后端停止时，一并关闭窗口
        if (!quitting && win && !win.isDestroyed()) {
          setTimeout(() => { if (!pyProc && win && !win.isDestroyed()) win.close() }, 300)
        }
      })
    }
    attempt()
  })
}

function stopBackend() {
  if (pyProc && !pyProc.killed) {
    try { pyProc.kill() } catch (e) { /* ignore */ }
    pyProc = null
  }
}

async function boot() {
  const port = await pickPort(8765)
  try {
    await startBackend(port)
    await waitForServer(port)
  } catch (e) {
    dialog.showErrorBox(
      'BOX3 控制台启动失败',
      '无法启动本地后台服务：\n' + (e && e.message ? e.message : e) +
      '\n\n请确认已安装 Python 3 与依赖（在项目目录执行 python -m pip install -r pc/requirements.txt），' +
      '也可以直接运行 python pc/box3_hub_gui.py 使用浏览器窗口模式。'
    )
    quitting = true
    app.quit()
    return
  }

  win = new BrowserWindow({
    width: 1400,
    height: 920,
    minWidth: 1080,
    minHeight: 720,
    backgroundColor: '#070b16',
    title: 'BOX3 桌面助手 · 控制台',
    autoHideMenuBar: true,
    show: false,
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  })
  win.setMenuBarVisibility(false)
  win.once('ready-to-show', () => win.show())
  win.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url)
    return { action: 'deny' }
  })
  win.loadURL('http://127.0.0.1:' + port + '/')
  win.on('closed', () => { win = null })
}

const gotLock = app.requestSingleInstanceLock()
if (!gotLock) {
  app.quit()
} else {
  app.on('second-instance', () => {
    if (win) {
      if (win.isMinimized()) win.restore()
      win.focus()
    }
  })
  app.whenReady().then(boot)
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) boot()
  })
  app.on('window-all-closed', () => {
    quitting = true
    stopBackend()
    app.quit()
  })
  app.on('before-quit', () => {
    quitting = true
    stopBackend()
  })
}
