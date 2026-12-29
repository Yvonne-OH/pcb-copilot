// Public knowledge excerpts must match the packaged source files.
const assert = require("node:assert/strict")
const fs = require("node:fs")
global.window = {}
require("../web/data.js")
const {gallery, skillFiles} = window.PCB_COPILOT_DATA
assert.equal(gallery.length, 8)
assert.equal(skillFiles.length, 6)
for (const file of skillFiles) {
  assert.equal(fs.readFileSync(file.path, "utf8"), file.content, file.path)
}
for (const item of gallery) {
  assert.match(item.src, /^\.\.\/assets\/lab2350\/[\w-]+\.png$/)
  assert.ok(fs.statSync("web/" + item.src).isFile(), item.src)
}
