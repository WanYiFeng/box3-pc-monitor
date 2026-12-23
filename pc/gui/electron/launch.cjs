// `npm run desktop` 入口：在普通 Node 下清理 ELECTRON_RUN_AS_NODE 后再启动 Electron 主进程。
// （某些宿主环境会预设 ELECTRON_RUN_AS_NODE=1，直接运行 electron 会退化成普通 Node。）
const { spawn } = require('child_process')
const path = require('path')
const electronPath = require('electron')

const env = { ...process.env }
delete env.ELECTRON_RUN_AS_NODE

const child = spawn(electronPath, [path.join(__dirname, '..'), ...process.argv.slice(2)], {
  env,
  stdio: 'inherit'
})
child.on('exit', (code) => process.exit(code == null ? 0 : code))
