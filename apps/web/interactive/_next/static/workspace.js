import { button, el, table, visual } from "./view.js"

const $ = (id) => document.getElementById(id)
const uuid = () => crypto.randomUUID()
const done = new Set(["answered","clarify","unsupported","withdrawn","failed","rejected","unknown","cancelled"])
const progress = {
  queued: "Waiting for the worker…", preparing:"Checking access and retrieving schema…",
  probing:"Verifying the private model connection…", generating:"Planning your analysis…",
  executing:"Checking the plan and executing read-only SQL…",
}
const errors = {
  model_offline:"The inference service is offline. Your draft has not been sent.",
  denied:"This account cannot use interactive analytics.", access_changed:"Access or the catalogue changed. Sign in again.",
  invalid_input:"Check the request. Use plain text without SQL, connection details or secrets.",
  busy:"One analysis is in progress. Check its status before submitting another question.",
  session_ending:"Your session is ending. Reopen the workspace to renew access.",
  stale_history:"This conversation changed. Open it again to reconcile the latest result.",
  store_unavailable:"The database could not be verified. Check the latest conversation before taking another action.",
  already_pinned:"This result is already saved on that dashboard.",
  stale_dashboard:"This card has changed. Reopen the dashboard before editing.",
  result_unavailable:"This result is no longer available.",board_full:"Your private dashboard limit has been reached.",
  unauthenticated:"Your private session expired or was not accepted. Reopen with the Mac launcher.",
  unresolved_conversation:"This conversation is read-only. Start a new conversation for another question. Do not repeat the interrupted request.",
  uncertain:"The response was interrupted. Open the conversation to check its status. Do not resubmit.",
}
let credential = "", epoch = 0, status, thread, parent, version=0, selection, pending, screen="chat"
let busy=false, refreshing=false, op=0, lastTick=0, uncertain=false
let boards = new Set(), choices = new Map(), pendingEdit
function notice(message="") {
  const node=$(credential && !$("workspace").hidden ? "notice":"login-error")
  node.textContent=message
  node.hidden=!message
}
function fail(err) {
  if (!err?.obsolete) notice(errors[err?.code] || "This operation could not be completed safely. Check the connection and current access.")
}
function run(action) {
  return (...args) => Promise.resolve().then(()=>action(...args)).catch(fail)
}
function leave(message="") {
  epoch++
  op++
  credential=""
  status=thread=selection=parent=pending=pendingEdit=null
  busy=false
  uncertain=false
  boards.clear()
  choices.clear()
  $("workspace").hidden=true
  $("signin").hidden=false
  $("connection").hidden=true
  $("expiry").textContent=""
  $("service-time").hidden=true
  delete $("workspace").dataset.renew
  delete $("workspace").dataset.signed
  $("pin").close()
  $("chart").onchange=null
  $("plotted").textContent=""
  closeReport()
  for (const id of ["log","objects","cards","threads","names","chart","notice","model","database","mode","title"]) $(id).replaceChildren()
  for (const id of ["ask","login","search","save"]) $(id).reset()
  $("key").value=""
  $("focus").replaceChildren(new Option("Automatic selection","0"))
  $("domain").replaceChildren(new Option("All domains",""))
  $("catalogue-kind").value="table"
  notice(message)
}
async function request(path, data, method=data?"POST":"GET") {
  const id = epoch
  const headers = {"Authorization":"Bearer "+credential,"Accept":"application/json"}
  if (data) Object.assign(headers,{"Content-Type":"application/json","Idempotency-Key":uuid()})
  let response, value
  try {
    response=await fetch("/v1/"+path,{method,headers,body:data?JSON.stringify(data):undefined,
      credentials:"omit",cache:"no-store",redirect:"error",signal:AbortSignal.timeout(9500)})
    if (epoch!==id) throw {obsolete:true}
    value=await response.json()
  } catch {
    if (epoch!==id) throw {obsolete:true}
    if (path==="interactive/feedback")throw {code:"uncertain"}
    if (data && !["interactive/status","interactive/history","interactive/cards","interactive/browse"].includes(path)) {
      uncertain=true
      updateControls()
    }
    throw {code:"uncertain"}
  }
  if(epoch!==id) throw {obsolete:true}
  if(!response.ok){
    const code = value.code || (response.status===401?"unauthenticated":"denied")
    if ([401,403].includes(response.status)) {leave(errors[code]||errors.denied); throw {obsolete:true}}
    throw {code}
  }
  return value
}
const api = (action, data={}) => request("interactive/"+action,data)

function updateControls() {
  if(!status) return
  const active=!!pending
  const lookup=catalogueLookup($("question").value.trim())
  $("send").disabled=busy || active || uncertain || (!status.ready&&!lookup) || !$("question").value.trim()
  $("send").textContent=lookup?"Explore":"Ask ↑"
  $("question").disabled=active || busy || uncertain
  $("focus").disabled=active || busy
  $("new").disabled=busy || active
  $("cancel").hidden=!active
  $("cancel").disabled=!!pending?.cancelling
  $("progress").textContent=uncertain ? errors.unresolved_conversation : active ?
    (pending.cancelling ? "Cancellation requested. Checking the outcome…" : progress[pending.phase] || "Waiting…") :
    lookup ? "Open authorized catalogue results · No model request" :
    !status.ready ? "Model unavailable. You can browse data and inspect previous results." :
    "Enter to ask · Shift + Enter for a new line · Synthetic data only"
}
async function checkStatus() {
  const next=await api("status")
  if(status && status.revision!==next.revision){
    leave("The catalogue changed. Reopen the workspace to load current permissions.")
    return
  }
  status=next
  lastTick=Date.now()
  const live=status.mode==="live"
  const expired=next.service_state==="expired"
  $("mode").textContent=live?(status.ready?(next.service_start?"LIVE AI CONNECTED":"LIVE AI"):expired?"SESSION EXPIRED":"LIVE AI · OFFLINE"):"SIMULATION · QA"
  const reasons={
    expired:"The six-hour service has ended. Saved conversations remain available.",
    withdrawn:"The operator withdrew live access. You can review saved results.",
    interrupted:"The private connection stopped responding. Check history before taking further action.",
    unsettled:"A generation has no confirmed outcome. Do not repeat it. Contact the operator.",
    access_changed:"The authorized catalogue changed. Reopen the workspace.",
    identity_expired:"The private model credential expired. The operator needs to verify access.",
    rotating:"Refreshing the secure GPU connection. Your draft is saved in this window.",
    finishing:"The service is closing. No new model requests can be accepted."
  }
  $("reason").textContent=reasons[next.service_state]||"There is no active model connection. You can still explore data and review history."
  $("connection").hidden=status.ready||!live
  $("workspace").dataset.renew=next.service_state==="connected"&&next.ready&&next.service_until>next.expires?"yes":"no"
  $("workspace").dataset.signed=String(next.expires)
  $("mode").classList.toggle("on",live && next.ready)
  $("model").textContent=next.model ? next.model+" · Windows GPU" : live?"No active GPU session":"Isolated contract test"
  $("database").textContent=next.database+" · PostgreSQL connected"
  formatExpiry()
  updateControls()
}
function navigate(target) {
  screen=target
  $("rail").classList.remove("open")
  for(const name of ["chat","catalogue","boards"]) $(name).hidden=target!==name
  for(const btn of document.querySelectorAll("nav button")) btn.classList.toggle("active",btn.dataset.screen===target)
  $("title").textContent=target==="catalogue"?"Catalogue":target==="boards"?"Dashboards":
    thread?.title || (parent?"Branched analysis":"New conversation")
  updateControls()
}
function empty(){
  const box=el("div",undefined,"empty")
  box.append(el("div",parent?"Branch from a verified result":"Conversational analytics","eyebrow"),
    el("h1",parent?"Where would you like to take this analysis?":"What would you like to explore?"),
    el("p",parent?"Start a separate conversation with the selected filters and analytical state.":
      "Ask in your own words. Explore an authorized source, choose a measure or compare periods."))
  const domains=el("div",undefined,"suggestions")
  for(const name of status.domains) domains.append(button(name,run(async()=>{
    $("domain").value=name
    $("catalogue-kind").value="table"
    $("query").value=""
    navigate("catalogue")
    await explore()
  })))
  box.append(domains)
  $("log").replaceChildren(box)
}
function reset(from=null) {
  if(pending || busy) return
  op++
  thread=null
  parent=from
  uncertain=false
  pendingEdit=null
  version=0
  $("focus").value="0"
  $("question").value=""
  notice()
  navigate("chat")
  empty()
  $("question").focus()
  for(const b of $("threads").children) b.classList.remove("active")
}
async function threads(cursor=""){
  const data=await request("threads?limit=20"+(cursor?"&cursor="+encodeURIComponent(cursor):""))
  const container=$("threads")
  if(!cursor)container.replaceChildren()
  else container.querySelector(".older")?.remove()
  for(const row of data.items){
    const b=button(row.title,run(async()=>{
      if(busy || pending) return
      const serial=++op
      thread=row
      busy=true
      parent=pendingEdit=null
      $("question").value=""
      $("focus").value="0"
      uncertain=true
      $("log").replaceChildren(el("p","Loading the selected conversation…","subtle"))
      navigate("chat")
      notice()
      try {
        await history()
        if(serial===op)for(const node of container.children)node.classList.toggle("active",node===b)
      } finally {
        if(thread===row){
          busy=false
          updateControls()
        }
      }
    }))
    b.title=row.title
    b.classList.toggle("active",row.thread_id===thread?.thread_id)
    container.append(b)
  }
  if(data.next_cursor)container.append(button("Older conversations",run(()=>threads(data.next_cursor)),"older"))
}
function formatExpiry() {
  const end = new Date(status.expires*1000)
  const clock = (d) => d.toLocaleTimeString([],{hour:"2-digit",minute:"2-digit",second:"2-digit"})
  $("expiry").textContent = "Sign-in until "+clock(end)+(status.model_until?" · Ask until "+clock(new Date(status.model_until*1000)):"")
  const service=$("service-time")
  service.hidden=!status.service_until
  if(!service.hidden) {
    const left=Math.max(0,status.service_until-Math.floor(Date.now()/1000))
    const countdown=[Math.floor(left/3600),Math.floor(left/60)%60,left%60].map(n=>String(n).padStart(2,"0")).join(":")
    const through=clock(new Date(status.service_until*1000))
    service.textContent=["connected","rotating","finishing"].includes(status.service_state)&&left?
      countdown+" left · Ends "+through:status.service_state==="expired"?"Ended "+through:"Service stopped"
  }
}
function saveDialog(item,kind,edit,measure){
  selection={item,edit,measure}
  $("names").replaceChildren(...Array.from(boards,v=>new Option(v,v)))
  $("board").value=edit?.board || Array.from(boards)[0] || ""
  $("pin-title").textContent=edit?"Edit private card":"Save to dashboard"
  const result=item.result
  const allowed=measure?["table",...result.series[measure]]:result.charts
  $("chart").replaceChildren(...allowed.map(c=>new Option(c,c)))
  $("chart").value=kind
  const label=$("plotted")
  const index=result.dimensions+measure
  $("chart").onchange=()=>{
    label.hidden=!result.series || $("chart").value==="table"
    label.textContent=label.hidden?"":"Plotted measure · "+result.columns[index]+
      (result.units[index]?" ("+result.units[index]+")":"")
  }
  $("chart").onchange()
  $("pin").showModal()
}
const issueLabels={
  wrong_answer:"Incorrect answer",wrong_metric:"Wrong metric",missing_filter:"Missing filter",
  wrong_grouping:"Wrong grouping",wrong_date:"Wrong date",wrong_chart:"Wrong chart",
  wrong_definition:"Wrong business definition",interpretation:"Misunderstood request"
}
let reportTarget
for(const [value,text] of Object.entries(issueLabels)) {
  const label=el("label"), box=el("input")
  box.type="checkbox"
  box.name="issue"
  box.value=value
  label.append(box,text)
  $("issues").append(label)
}
function reportView(item,holder){
  const review=item.feedback
  if(!review) {
    if(item.locked)return
    holder.append(button("Report an issue",()=>{
      if(pending||busy||!credential)return
      reportTarget={item,holder}
      $("feedback-form").reset()
      $("report-error").textContent=""
      $("report").showModal()
    },"report-link"))
    return
  }
  const names=review.categories.map(k=>issueLabels[k]).join(", ")
  holder.append(el("p","Reported · "+names,"meta"))
  if(review.state==="corrected") {
    const note=el("div",undefined,"correction")
    note.append(el("strong","Reviewed correction · v"+review.revision),el("p",review.explanation),
      el("p","The original answer is preserved above.","small"))
    holder.append(note)
  }
  if(review.state==="withdrawn")holder.append(el("p","The review team withdrew the correction.","small"))
}
function closeReport(){
  reportTarget=null
  $("report").close()
  $("feedback-form").reset()
  $("report-error").textContent=""
}
$("close-report").onclick=closeReport
$("report").oncancel=event=>{
  event.preventDefault()
  if(!$("send-report").disabled)closeReport()
}
$("feedback-form").onsubmit=event=>{
  event.preventDefault()
  if(!reportTarget||$("send-report").disabled)return
  const categories=new FormData(event.currentTarget).getAll("issue").sort()
  if(!categories.length){
    $("report-error").textContent="Select at least one issue."
    return
  }
  const {item,holder}=reportTarget
  const feedback=uuid()
  $("send-report").disabled=$("close-report").disabled=true
  $("report-error").textContent="Saving…"
  run(async()=>{
    try{
      const data=await api("feedback",{command:item.command,feedback,categories,comment:$("expectation").value.trim()})
      if(data?.command!==item.command||data?.feedback!==feedback||
          JSON.stringify(data.categories)!==JSON.stringify(categories))throw {code:"uncertain"}
      item.feedback={categories,state:"recorded"}
      holder.replaceChildren()
      reportView(item,holder)
      closeReport()
    } catch(err) {
      if(err.obsolete)return
      if(err.code==="invalid_input"){
        $("report-error").textContent="Use plain text without markup, personal details, credentials or SQL."
        return
      }
      closeReport()
      holder.replaceChildren(el("p","Report status unconfirmed. Check this conversation before taking further action.","small"))
      notice("Reopen the conversation to check the saved report. Do not send it again.")
    } finally{
      $("send-report").disabled=$("close-report").disabled=false
    }
  })()
}
function response(item,edit) {
  const card=el("article",undefined,"response")
  card.dataset.phase=item.phase
  card.dataset.position=item.position??""
  if(!["answered","generating","probing","preparing","executing","queued"].includes(item.phase)) card.classList.add("held")
  const head=el("div",undefined,"head")
  const label=item.phase==="withdrawn"?"Access changed":item.mode==="live"?"LIVE AI":"SIMULATION · QA"
  head.append(el("span",label,"tag"))
  if(item.input && item.output) {
    const usage=el("span",item.input+" in · "+item.output+" out · "+item.latency+" ms","meta")
    usage.dataset.testid="usage"
    head.append(usage)
  }
  card.append(head)
  const message=item.phase==="withdrawn"?"This result is no longer authorized for the current catalogue.":
      item.phase==="rejected" ? "The AI could not produce a valid analysis. No analytical query ran. Your previous result is unchanged. You can ask another question." :
      item.message || progress[item.phase] || "No confirmed result."
  const body=el("p",message)
  body.dataset.testid="answer"
  card.append(body)
  if(item.hold_code && ["clarify","unsupported"].includes(item.phase)){
    const source=item.hold_code.startsWith("model_")?"AI planner":"Analysis checks"
    const note=el("div",source+" · Support code "+item.hold_code,"meta")
    note.dataset.testid="hold-code"
    card.append(note)
  }
  // A rejected proposal has no analytical response to review. Keep its card inert.
  if(!edit && item.command && ["answered","clarify","unsupported"].includes(item.phase)){
    const holder=el("div",undefined,"report")
    reportView(item,holder)
    card.append(holder)
  }
  // A settled rejection is terminal for this turn only. It cannot supply a result.
  if(item.phase==="rejected" || item.phase==="unknown")return card
  const result=item.result
  if(!result) return card
  let kind=edit?.chart || result.chart, measure=edit?.measure??0
  card.append(visual(result,kind,(choice,offset)=>{kind=choice;measure=offset},measure))
  if(result.plan){
    const meta=el("div",result.rows.length+" rows · "+result.elapsed+" ms SQL · "+result.plan.source,"meta")
    card.append(meta)
    if(item.locked) {
      card.append(el("p","Read-only · This conversation has an unresolved request.","meta"))
      return card
    }
    const actions=el("div",undefined,"actions")
    actions.append(button(edit?"Change filters or grouping":"Branch from here",()=>{
      if(busy||pending)return
      reset(item.command)
      if(edit)pendingEdit=edit
    }))
    if(status.edit_dashboard && result.charts.length)actions.append(button(edit?"Edit card":pendingEdit?"Update card":"Save to dashboard",
      ()=>saveDialog(item,kind,edit||pendingEdit,measure)))
    card.append(actions)
  }
  return card
}
// Undo is an explicit branch, never an edit of the original conversation.
// Only consecutive verified analyses on the latest page are eligible.
function priorAnalysis(page){
  if(page.locked || page.items.at(-1)?.position!==page.version)return null
  let current=null
  for(let n=page.items.length-1;n>=0;n--){
    const item=page.items[n]
    if(item.phase!=="answered"||!item.command)return null
    if(!item.result?.plan||item.result.inspection)continue
    if(current)return {current,previous:item.command}
    current=item.command
  }
  return null
}
async function undoChange(pair,from,expected){
  if(pending||busy||uncertain||pendingEdit||thread?.thread_id!==from||version!==expected)return
  const serial=op, session=epoch
  busy=true
  updateControls()
  try{
    const page=await api("history",{thread:from,before:0})
    if(serial!==op||thread?.thread_id!==from||!credential||screen!=="chat")return
    const fresh=priorAnalysis(page)
    if(page.version!==expected||fresh?.current!==pair.current||fresh?.previous!==pair.previous){
      await history()
      notice("The conversation changed. Review its latest results before undoing a change.")
      return
    }
    const item=page.items.find(row=>row.command===fresh.previous)
    const draft=$("question").value
    busy=false
    reset(item.command)
    $("question").value=draft
    $("log").prepend(el("p","Restored in a new branch · "+item.question,"meta"))
    notice("Your next question will use the previous analysis. The original conversation is unchanged.")
  }finally{
    if(session===epoch){
      busy=false
      updateControls()
    }
  }
}
async function history(before=0) {
  if(!thread) return
  const serial=op, key=thread.thread_id
  const data=await api("history",{thread:key,before})
  if(op!==serial||thread?.thread_id!==key)return
  const log=$("log")
  const list=document.createDocumentFragment()
  if(data.before)list.append(button("Show older messages",run(()=>history(data.before)),"older"))
  const undo=before||pendingEdit ? null : priorAnalysis(data)
  for(const item of data.items){
    if(item.question)list.append(el("div",item.question,"ask"))
    const card=response({...item,locked:!!data.locked})
    if(undo && item.command===undo.current){
      const actions=card.querySelector(".actions")
      if(actions)actions.append(button("Undo last change",run(()=>undoChange(undo,key,data.version))))
    }
    list.append(card)
  }
  if(before){
    const height=log.scrollHeight
    log.querySelector(".older")?.remove()
    log.prepend(list)
    log.scrollTop+=log.scrollHeight-height
  }else{
    version=data.version
    const latest=data.items.at(-1)
    pending=latest && !done.has(latest.phase) ? latest : null
    uncertain=!!data.locked||latest?.phase==="unknown"
    log.replaceChildren(list)
    if(!latest)empty()
    log.scrollTop=log.scrollHeight
    updateControls()
  }
}
// Routing only. All rows still come from the authorized, paged catalogue.
function catalogueLookup(question){
  const tokens=question.normalize("NFKC").toLowerCase().match(/[\p{L}\p{M}\p{N}_]+(?:\.[\p{L}\p{M}\p{N}_]+)?/gu)||[]
  const has=set=>tokens.some(t=>set.includes(t))
  if(!tokens.length||tokens.length>32 || /[<>=%]/.test(question) ||
    has(["by","per","excluding","exclude","only","except","versus","against","trend","rank","top","bottom","compare","prior","previous","last","chart","more","less","without","बिना","से","तुलना","pichhle","bina"]))return null
  const metrics=["metric","metrics","measure","measures","kpi","kpis","मेट्रिक","मेट्रिक्स","सूचक"]
  const sources=["table","tables","view","views","schema","schemas","dataset","datasets","database","तालिका","तालिकाएँ","टेबल"]
  const describe=["meaning","mean","defined","define","definition","definitions","परिभाषा","अर्थ","matlab","paribhasha"]
  const listing=["list","catalog","catalogue","available","published","defined","registered","supported","which","सभी","कौन","उपलब्ध","सूची","kaun","kya"]
  const cue=has(describe.filter(t=>t!=="mean")) || (has(["mean"])&&has(["does"])&&tokens.at(-1)==="mean")
  const catalogue=has(metrics), source=has(sources)
  const overview=(source||catalogue)&&has(["what","show"])&&has(["hold","contains","contain","there","exist","calculate","compute","have"])
  if(!cue && !((catalogue||source)&&(has(listing)||overview)))return null
  if(!cue && has(["count","sum","total","average","mean","minimum","maximum","median","highest","lowest","first","returned","decline","grew","when","how","योग","कुल"]))return null
  const skip=new Set([...metrics,...sources,...describe,...listing,"a","an","the","for","of","in","to","my","this","all","are","is","be","can","i","we","you","do","does","data","what","show","tell","me","please","business","certified","authorized","approved","there","and","has","have","exist","hold","calculate","compute","include","including","contain","contains","information","है","हैं","क्या","की","का","के","में","दिखाओ","hai","hain","ki","ka","ke","dikhao"])
  const terms=tokens.filter(t=>!skip.has(t))
  if(cue && !terms.length && !catalogue || !cue && terms.length && has(["calculate","compute"]))return null
  const query=terms.join(" ")
  if(query.length>100)return null
  return {category:catalogue||cue&&!source?"metric":"table",query}
}

async function submit() {
  const question=$("question").value.trim().replace(/[\r\n]+/g," ")
  if(!question || busy || pending || uncertain || !status)return
  const lookup=catalogueLookup(question)
  if(lookup){
    notice()
    $("catalogue-kind").value=lookup.category
    $("query").value=lookup.query
    $("domain").value=""
    navigate("catalogue")
    await explore()
    return
  }
  if(!status.ready)return
  busy=true
  updateControls()
  notice()
  try{
    if(!thread){
      thread=await request("threads",{title:question.slice(0,110)})
      navigate("chat")
      await threads()
    }
    const command=uuid()
    await api("ask",{thread:thread.thread_id,command,question,version,focus:Number($("focus").value),parent})
    parent=null
    pending={command,phase:"queued"}
    $("question").value=""
    await history()
  }finally{
    busy=false
    updateControls()
  }
}
async function objects(query,domain,after=""){
  const page=await api("browse",{query,domain,after,table:0,category:"table"})
  for(const row of page.items) {
    if(!choices.has(row.id) && choices.size<60) {
      choices.set(row.id,row.name)
      $("focus").add(new Option(row.name,String(row.id)))
    }
  }
  return page
}
function calculation(metric) {
  const fields=metric.inputs.join(", ")+(metric.additional_inputs?" (+"+metric.additional_inputs+" more)":"")
  return [metric.aggregation+" · "+metric.grain,metric.unit,
    fields && "Inputs — "+fields,
    metric.currency && "Currency field — "+metric.currency,
    metric.date && "Date — "+metric.date,metric.calendar,metric.timezone].filter(Boolean).join(" · ")
}
function guidePanel(row,body) {
  body.dataset.request=uuid()
  const form=el("form",undefined,"actions")
  const search=el("input"),submit=el("button","Find notes")
  search.type="search"
  search.maxLength=100
  search.setAttribute("aria-label","Search reviewed notes")
  search.placeholder="Filter by topic"
  submit.type="submit"
  const results=el("div",undefined,"notes")
  results.setAttribute("aria-live","polite")
  let request=0
  const read=async (query,after="")=>{
    const id=++request
    const page=await api("browse",{query,domain:"",table:row.id,category:"guidance",after})
    if(id!==request || !results.isConnected)return
    if(!after)results.replaceChildren()
    results.querySelector(".more")?.remove()
    if(!page.items.length)results.append(el("p",query?"No matching notes for this source.":
      "There are no current reviewed notes for this source. See Metrics for certified definitions.","subtle"))
    for(const note of page.items) {
      const section=el("section")
      section.append(el("strong",note.title+" · v"+note.version),
        el("p",note.kind+" · "+note.applies,"subtle"),el("p",note.detail))
      const add=(label,value)=>{
        if(value)section.append(el("p",label+" — "+value,"small"))
      }
      add("Sources",[...note.tables,...note.metrics].join(", "))
      add("Exceptions",note.exceptions)
      add("Fiscal policy",note.fiscal_calendar)
      add("Data as of",note.fresh_at?new Date(note.fresh_at).toLocaleString():"No freshness record")
      add("Owner",note.owner+" · "+note.source)
      add("Review expires",new Date(note.expires_at).toLocaleString())
      results.append(section)
    }
    if(page.after)results.append(button("More notes",run(()=>read(query,page.after)),"more"))
  }
  form.append(search,submit)
  form.addEventListener("submit",event=>{
    event.preventDefault()
    run(()=>read(search.value.trim()))()
  })
  body.replaceChildren(form,results)
  return read("")
}
async function detail(row,body,category,after=""){
  const ticket=body.dataset.request=uuid()
  const page=await api("browse",{query:"",domain:"",table:row.id,category,after})
  if(!body.isConnected||body.dataset.request!==ticket)return
  if(!after) body.replaceChildren()
  body.querySelector(".more")?.remove()
  if(category==="column"){
    body.append(table(["Column","Type","Use","Description"],page.items.map((c)=>[
      c.name,c.type+(c.nullable?" · nullable":""),[...c.roles,...c.aggregates].join(", "),
      [c.description,c.unit].filter(Boolean).join(" · ")])))
    if(!after && page.indexes.length) body.append(el("p",page.indexes.map((i)=>(i.primary?"Primary key":i.unique?"Unique":"Index")+" ("+i.fields.join(", ")+")").join(" · "),"small"))
    if(!after && page.relationships.length) {
      body.append(el("h3","Approved relationships"))
      for(const [left,col,right,key,kind,origin] of page.relationships)
        body.append(el("p",left+"."+col+" → "+right+"."+key+" · "+kind.replace("_"," to ")+" · "+origin,"small"))
    }
  }else{
    if(!page.items.length)body.append(el("p","No certified metrics for this object. Check the permitted column operations.","small"))
    else body.append(table(["Metric","Definition","Calculation and inputs"],page.items.map((m)=>[
      m.name+" · v"+m.version,m.definition,calculation(m)])))
  }
  if(page.after)body.append(button(category==="metric"?"More metrics":"More fields",run(()=>detail(row,body,category,page.after)),"more"))
}
async function explore(after="") {
  const id=++op
  if(!after)$("objects").replaceChildren()
  const query=$("query").value.trim(),domain=$("domain").value
  const metrics=$("catalogue-kind").value==="metric"
  const data=metrics ? await api("browse",{query,domain,after,table:0,category:"metric"}) :
    await objects(query,domain,after)
  if(id!==op || screen!=="catalogue")return
  const div=$("objects")
  if(!after)div.replaceChildren()
  div.querySelector(":scope > .more")?.remove()
  if(!data.items.length)div.append(el("p",metrics?"No certified metric matched. Try another name or domain.":"No authorized objects matched. Try a different identifier or domain."))
  for(const row of data.items){
    const box=el("section",undefined,"object")
    const head=el("div",undefined,"head")
    if(metrics){
      head.append(el("h3",row.name),el("span",row.domain+" · Certified v"+row.version,"tag"))
      box.append(head,el("p",row.definition||"Definition unavailable"),
        el("p",row.source+" · "+calculation(row),"subtle"))
    }else{
      head.append(el("h3",row.name),el("span",[row.domain,...row.topics,row.kind].join(" · "),"tag"))
      box.append(head,el("p",row.description||"No published description","subtle"))
    }
    const actions=el("div",undefined,"actions")
    const details=el("div")
    actions.append(button("Structure",run(()=>detail(row,details,"column"))),
      button("Metrics",run(()=>detail(row,details,"metric"))),
      button("Reviewed notes",run(()=>guidePanel(row,details))),
      button("Use in conversation",()=>{
        if(busy||pending)return
        if(!choices.has(row.id)) {
          if(choices.size>=60){
            const retired=Number($("focus").options[1].value)
            choices.delete(retired)
            $("focus").remove(1)
          }
          const source=metrics?row.source:row.name
          choices.set(row.id,source)
          $("focus").add(new Option(source,String(row.id)))
        }
        $("focus").value=String(row.id)
        navigate("chat")
        $("question").focus()
      },"primary"))
    box.append(actions,details)
    div.append(box)
  }
  if(data.after)div.append(button(metrics?"More metrics":"More objects",run(()=>explore(data.after)),"more"))
}
async function dashboards(){
  const div=$("cards")
  div.replaceChildren()
  const groups=new Map()
  let offset=0
  while(offset<20) {
    const data=await api("cards",{offset})
    if(screen!=="boards") return
    for(const item of data.items) {
      boards.add(item.board)
      if(!groups.has(item.board))groups.set(item.board,[])
      groups.get(item.board).push(item)
      offset++
    }
    if(!data.more || !data.items.length)break
  }
  for(const [board,items] of groups){
    div.append(el("h2",board))
    for(const item of items) {
      const card=response({...item,phase:"answered"},item)
      card.prepend(el("h3",item.question))
      div.append(card)
    }
  }
  if(!groups.size)div.append(el("p","No private cards yet. Save a result from your conversation."))
}
$("login").onsubmit=runLogin
function runLogin(event){
  event.preventDefault()
  if(credential){
    const fresh=$("key").value.trim()
    $("key").value=""
    if(!fresh || !status?.service_until || !status.ready || $("workspace").dataset.renew!=="yes")return
    const before=status, prev=credential
    run(async()=>{
      // The local launcher supplied a fresh short credential through its private pipe.
      // Validate the same pinned service before switching. Never replay an operation.
      const reply=await fetch("/v1/interactive/status",{
        method:"POST",credentials:"omit",cache:"no-store",redirect:"error",signal:AbortSignal.timeout(6000),
        headers:{Authorization:"Bearer "+fresh,"Content-Type":"application/json","Idempotency-Key":uuid()},body:"{}"
      })
      if(!reply.ok)throw {code:"unauthenticated"}
      const verified=await reply.json()
      if(credential!==prev)return
      if(!verified.ready || verified.mode!==before.mode || verified.revision!==before.revision ||
          verified.service_start!==before.service_start || verified.service_until!==before.service_until ||
          verified.expires<=before.expires || verified.expires>before.service_until)throw {code:"session_ending"}
      credential=fresh
      status=verified
      $("workspace").dataset.signed=String(status.expires)
      formatExpiry()
    })()
    return
  }
  credential=$("key").value.trim()
  $("key").value=""
  if(!credential)return
  run(async()=>{
    try {
      await checkStatus()
      if(!credential) return
      for(const name of status.domains)$("domain").add(new Option(name,name))
      await threads()
      await objects("","")
      $("signin").hidden=true
      $("workspace").hidden=false
      reset()
      formatExpiry()
    }catch(err){
      if(!err.obsolete)leave(errors[err.code]||"Sign-in is unavailable. Check the database connection.")
    }
  })()
}
$("recheck").onclick=run(checkStatus)
$("logout").onclick=()=>leave()
$("new").onclick=()=>reset()
$("menu").onclick=()=>$("rail").classList.toggle("open")
$("question").oninput=updateControls
$("question").onkeydown=(e)=>{
  if(!e.isComposing && e.key==="Enter" && !e.shiftKey){
    e.preventDefault()
    run(submit)()
  }
}
$("ask").onsubmit=(event)=>{event.preventDefault();run(submit)()}
$("cancel").onclick=run(async()=>{
  if(!pending || pending.cancelling)return
  $("cancel").disabled=true
  await api("cancel",{command:pending.command})
  await history()
})
$("catalogue-kind").onchange=run(()=>explore())
$("domain").onchange=run(()=>explore())
$("query").oninput=()=>{op++;$("objects").replaceChildren()}
$("search").onsubmit=(event)=>{event.preventDefault();run(()=>explore())()}
$("dismiss").onclick=()=>$("pin").close()
$("pin").onclose=()=>{
  selection=null
  $("chart").onchange=null
  $("plotted").textContent=""
}
$("save").onsubmit=(event)=>{
  event.preventDefault()
  if(!selection)return
  const {item,edit,measure}=selection
  selection=null
  $("pin").close()
  const board=$("board").value.trim()
  if(!board)return
  run(async()=>{
    const payload={board,command:item.command,card:edit?.card||uuid(),chart:$("chart").value}
    if(measure && payload.chart!=="table")payload.measure=measure
    if(edit)payload.revision=edit.revision
    await api(edit?"revise":"pin",payload)
    pendingEdit=null
    notice()
    navigate("boards")
    await dashboards()
  })()
}
for(const b of document.querySelectorAll("nav button"))b.onclick=run(async()=>{
  if(busy || pending) return
  notice()
  const page=b.dataset.screen
  navigate(page)
  if(page==="catalogue")await explore()
  if(page==="boards")await dashboards()
})
$("inspect").onclick=()=>document.querySelector('[data-screen="catalogue"]').click()
document.addEventListener("keydown",(e)=>{if(e.key==="Escape")$("rail").classList.remove("open")})
document.querySelector("main").addEventListener("click",(e)=>{
  if(!e.target.closest("#menu"))$("rail").classList.remove("open")
})
window.addEventListener("pagehide",()=>leave())
setInterval(async()=>{
  if(!credential||!status||refreshing||$("workspace").hidden)return
  if(Date.now()>=status.expires*1000)return leave("SESSION EXPIRED · Reopen with Live Kestrel to review your conversations.")
  if(status.service_until)formatExpiry()
  refreshing=true
  try{
    if(Date.now()-lastTick>=5500){await checkStatus();if(status)formatExpiry()}
    if(pending&&!busy)await history()
  }catch(err){
    if(!err.obsolete && credential)leave("Verification interrupted. Reopen to check your conversation. Do not repeat an unresolved request.")
  }finally{refreshing=false}
},550)
