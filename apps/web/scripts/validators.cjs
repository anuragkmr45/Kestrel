// Precompile at build time. No remote schema lookup or code generation in the browser.
const fs = require("node:fs")
const Ajv = require("ajv/dist/2020")
const formats = require("ajv-formats")
const standalone = require("ajv/dist/standalone").default
const schemas = require("../lib/api/generated/schemas.json")

const ajv = new Ajv({
  strict: false, allErrors: false, ownProperties: true, inlineRefs: false, code: { source: true },
})
formats(ajv, ["date", "date-time"])
ajv.addFormat("uuid", /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i)
const id = "urn:kestrel:wire"
ajv.addSchema({ $id: id, components: { schemas } })
const refs = Object.fromEntries(Object.keys(schemas).map(key => [key, id + "#/components/schemas/" + key]))
const output = standalone(ajv, refs)
fs.writeFileSync("lib/api/generated/validation.cjs", output)
console.log("Compiled", Object.keys(schemas).length, "local validators")
