// Render authorized values as text only. Charts never compute a replacement for a database result.
export function el(tag, label, cls) {
  const node = document.createElement(tag)
  if (label !== undefined) node.textContent = label
  if (cls) node.className = cls
  return node
}
export function button(label, action, cls = "") {
  const b = el("button", label, cls)
  b.type = "button"
  b.addEventListener("click", action)
  return b
}
export function table(columns, rows, types = [], units = []) {
  const div = el("div", undefined, "viz")
  const grid = el("table")
  const header = grid.createTHead().insertRow()
  const numeric = (i) => ["integer", "number"].includes(types[i])
  columns.forEach((value, i) => {
    const th = el("th", value + (units[i] ? " (" + units[i] + ")" : ""), numeric(i) ? "num" : "")
    th.scope = "col"
    header.append(th)
  })
  const body = grid.createTBody()
  for (const row of rows) {
    const tr = body.insertRow()
    row.forEach((value, i) => {
      const td = tr.insertCell()
      td.textContent = value ?? "Missing"
      td.className = value === null ? "null" : numeric(i) ? "num" : ""
    })
  }
  div.append(grid)
  return div
}
const colors = ["#137568", "#ce782f", "#516bbb", "#994d71", "#257fa1", "#98602b", "#80802e", "#705399"]
function svg(tag, props, label) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag)
  for (const [key, value] of Object.entries(props)) node.setAttribute(key, value)
  if (label !== undefined) node.textContent = label
  return node
}
function plot(result, kind, index) {
  const { rows, columns, dimensions, units } = result
  const name = columns[index] + (units[index] ? " (" + units[index] + ")" : "")
  const wrap = el("div", undefined, "viz")
  const paired = kind === "bar" && result.plan.comparison !== "none" &&
    (index-dimensions)%3 === 0 && columns[index+1] && units[index] === units[index+1]
  let series = paired ? [name, columns[index+1]] : [name]
  let data = rows.map((row) => ({
    label: row.slice(0, dimensions).map((v) => v ?? "Missing").join(" / "),
    values: series.map((_,i) => row[index+i] === null ? null : Number(row[index+i])),
    exact: series.map((_,i) => row[index+i]),
  }))
  if (kind === "stacked") {
    series = Array.from(new Set(rows.map((r) => r[1])))
    const groups = new Map()
    for (const r of rows) {
      if (!groups.has(r[0])) groups.set(r[0], {
        label: r[0] ?? "Missing", values: Array(series.length).fill(null), exact: Array(series.length).fill(null),
      })
      const item = groups.get(r[0])
      const i = series.indexOf(r[1])
      item.values[i] = r[index] === null ? null : Number(r[index])
      item.exact[i] = r[index]
    }
    data = Array.from(groups.values())
  } else if (kind === "histogram") {
    data = data.filter((r) => r.label !== "Missing").sort((a, b) => Number(a.label) - Number(b.label))
  }
  if(kind === "stacked" || paired) {
    const key = el("div", undefined, "label")
    series.forEach((value, i) => {
      const label = el("span", "● " + (value ?? "Missing"))
      label.style.color = colors[i]
      key.append(label)
    })
    wrap.append(key)
  }
  const line = kind === "line"
  const step = paired ? 50 : 32
  const size = line ? 282 : Math.max(94, data.length * step + 35)
  const graphic = svg("svg", { viewBox: "0 0 720 " + size, class: "plot", role: "img", "aria-label": kind + " chart of " + name })
  const text = (x, y, value, anchor = "start") => svg("text", {x, y, fill:"#274847", "font-size":13, "text-anchor":anchor},value)
  const rule = (x1, y1, x2, y2) => svg("line", {x1,y1,x2,y2,stroke:"#bbcfc8"})
  const fmt = new Intl.NumberFormat("en", { maximumSignificantDigits: 4, notation: "compact" }).format
  const total = (r, sign) => r.values.reduce((a,b) => b !== null && Math.sign(b) === sign ? a+b : a, 0)
  const bound = (sign) => paired ? data.flatMap(r=>r.values.filter(v=>v!==null)) : data.map(r=>total(r,sign))
  const low = Math.min(0,...bound(-1))
  const high = Math.max(0,...bound(1))
  const delta = high-low || 1
  if (line) {
    const x = (i) => 70 + 600*i/Math.max(1,data.length-1)
    const y = (v) => 238 - (v-low)*210/delta
    let path = "", reset = true
    for (let i=0;i<=4;i++){
      const v = low + i*delta/4
      graphic.append(rule(61,y(v),686,y(v)),text(54,y(v)+4,fmt(v),"end"))
    }
    data.forEach((r,i) => {
      if (i % Math.ceil(data.length / 5) === 0) graphic.append(text(x(i),263,r.label.slice(0,12),"middle"))
      const v = r.values[0]
      if (v === null) { reset = true; return }
      path += (reset ? "M" : "L") + x(i) + " " + y(v)
      reset = false
      const dot = svg("circle",{cx:x(i),cy:y(v),r:4,fill:colors[0]})
      dot.append(svg("title",{},r.label+" · "+r.exact[0]))
      graphic.append(dot)
    })
    graphic.append(svg("path",{d:path,stroke:colors[0],"stroke-width":2,fill:"none"}))
  } else {
    const x = (v) => 188+(v-low)*407/delta
    graphic.append(rule(x(0),8,x(0),size-22))
    data.forEach((r,i) => {
      const y = (paired ? 31 : 24) + i*step
      graphic.append(text(175,y+5,r.label.length>22 ? r.label.slice(0,20)+"…" : r.label,"end"))
      let pos = 0, neg = 0
      r.values.forEach((v,j) => {
        const yCenter = paired ? y + j*19 - 9.5 : y
        if (paired) graphic.append(text(608,yCenter+5,v===null?"Missing":fmt(v)))
        if (v === null) return
        const from = paired ? 0 : v>=0 ? pos : neg
        if (v>=0) pos+=v
        else neg+=v
        const bar = svg("rect",{x:x(Math.min(from,from+v)),y:yCenter-(paired?8:9),width:Math.abs(x(v)-x(0)),height:paired?16:18,rx:2,fill:colors[j]})
        bar.append(svg("title",{},r.label+" · "+(series[j]??"Missing")+" · "+r.exact[j]))
        graphic.append(bar)
      })
      if (!paired && kind!=="stacked") graphic.append(text(608,y+5,r.exact[0] === null ? "Missing" : fmt(r.values[0])))
    })
  }
  wrap.append(el("p",name,"small"),graphic)
  return wrap
}
function inspection(result) {
  const info = el("details")
  info.open = ["sql","explain"].includes(result.inspection)
  info.append(el("summary",result.sql ? "Calculation, sources & SQL" : "Calculation & sources"))
  const p = result.plan
  const list = el("dl")
  const entries = [
    ["Measures",p.measures.join(", ")], ["Tables",p.tables.join(", ")], ["Grouped by",p.group.join(", ")],
    ["Period",p.dates], ["Filters",p.filters.map((f) => {
      const op=({eq:"=",ne:"≠",lt:"<",le:"≤",gt:">",ge:"≥",is_null:"is missing",not_null:"is present"})[f.op]||f.op
      return [f.column,op,f.value,f.op==="ne"?"(missing values also excluded)":null].filter(x=>x!=null).join(" ")
    }).join(", ")],
    ["Ranking",p.rank==="none" ? "" : p.rank+" "+p.limit],
    ["Comparison",p.comparison], ["Calculation",p.calculation], ["Definitions",p.definitions.join("\n")],
    ["Catalogue",p.snapshot.slice(0,12)],
  ]
  for (const [k,v] of entries) if (v && v!=="none") list.append(el("dt",k),el("dd",v))
  info.append(list)
  if (result.sql) {
    const sql = el("pre",result.sql+"\n\n"+JSON.stringify(result.parameters,null,2))
    sql.dataset.testid="statement"
    info.append(sql)
  }
  return info
}
export function visual(result, initial, change, measure=0) {
  const box = el("div",undefined,"panel-body")
  const controls = el("div",undefined,"switch")
  const body = el("div")
  let index = result.dimensions + measure, chart = initial
  const update = (kind) => {
    chart = kind
    const offset=index-result.dimensions
    change(chart,offset)
    for (const btn of controls.querySelectorAll("button")) {
      btn.setAttribute("aria-pressed",String(btn.textContent===kind))
      btn.disabled=btn.textContent!=="table" && !options[offset].includes(btn.textContent)
    }
    if (kind==="table") body.replaceChildren(table(result.columns,result.rows,result.types,result.units))
    else if (kind==="kpi") {
      const kpi = el("div",(result.rows[0][0]??"No value")+" "+result.units[0],"kpi")
      kpi.append(el("small",result.columns[0]))
      body.replaceChildren(kpi)
    } else body.replaceChildren(plot(result,kind,index))
  }
  // The server validates each series, including all-null columns and mixed currencies.
  const options=result.series ?? [result.charts]
  const types=[...new Set(options.flat())]
  for (const kind of types) controls.append(button(kind,()=>update(kind)))
  if (result.dimensions && result.columns.length-result.dimensions>1) {
    const picker = el("select")
    picker.setAttribute("aria-label","Plotted measure")
    result.columns.forEach((name,i)=>{
      const hasPlot=options[i-result.dimensions]?.some(c=>c!=="table")
      if(i===result.dimensions || hasPlot) picker.add(new Option(name,String(i)))
    })
    if(picker.options.length>1){
      picker.value=String(index)
      picker.onchange=()=>{
        index=Number(picker.value)
        const enabled=options[index-result.dimensions]
        update(enabled.includes(chart)?chart:"table")
      }
      controls.append(picker)
    }
  }
  if (controls.children.length>1) box.append(controls)
  box.append(body)
  update(initial)
  if (result.plan) box.append(inspection(result))
  return box
}
