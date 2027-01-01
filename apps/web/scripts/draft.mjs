// K28 synthetic disposable tiles. No service credentials, saved browser state or remote resources.
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { readFileSync } from "node:fs";

const data = JSON.parse(readFileSync(0, "utf8"));
assert.deepEqual(Object.keys(data), ["bar", "table"]);
assert.deepEqual(data.bar, data.table);
assert.equal(data.bar.length, 5);
for (const [product, left, right] of data.bar) {
  assert.match(product, /^[A-F]$/);
  for (const amount of [left, right]) assert.match(amount, /^\d{1,3}\.\d{2}$/);
}
const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const width of [1210, 390]) {
    const context = await browser.newContext({ viewport: { width, height: 960 }, offline: true });
    const page = await context.newPage();
    await page.setContent(`<!doctype html><html lang="en"><meta charset="utf-8">
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
      <style>
      *{box-sizing:border-box} body{margin:0;background:#f2f5f6;color:#152e40;font:15px Arial,sans-serif}
      main{max-width:1130px;margin:auto;padding:5vw 4vw}small{color:#156659;letter-spacing:2px;font-weight:bold}
      h1{font-size:clamp(26px,4vw,40px);margin:18px 0 8px;letter-spacing:-1px}p{line-height:1.5;color:#49616f}
      nav{display:flex;gap:6px;margin:24px 0}button{cursor:pointer;border:1px solid #cedae0;background:white;border-radius:7px;padding:10px 17px;color:#204659}
      button[aria-pressed=true]{background:#153c51;color:white}
      article{display:grid;grid-template-columns:1.3fr 1fr;gap:18px}
      section{min-width:0;background:white;border:1px solid #dbe4e9;border-radius:14px;padding:22px}
      h2{font-size:17px;margin:0 0 18px}figure{margin:0}
      #bars{display:flex;justify-content:space-around;align-items:end;height:207px;background:repeating-linear-gradient(to top,#e7edf0 0 1px,transparent 1px 48px)}
      .pair{display:flex;align-items:end;gap:3px}.bar{width:clamp(19px,2.5vw,34px);position:relative;border-radius:4px 4px 0 0}
      .bar span{position:absolute;bottom:100%;width:100%;font-size:12px;line-height:20px;text-align:center}
      .y1{background:#14766a}.y2{background:#7192c2}
      #products{display:flex;justify-content:space-around;padding:10px 0 18px;font-weight:bold}
      i{display:inline-block;width:11px;height:11px;border-radius:3px;margin:0 6px 0 12px}
      table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
      th,td{font-size:14px;text-align:right;border-bottom:1px solid #e5ebed;padding:11px 2px}
      tr>*:first-child{text-align:left}tfoot{background:#edf7f4;font-weight:bold}
      @media(max-width:780px){article{grid-template-columns:1fr}section{padding:16px}main{padding:22px 16px}p{font-size:14px}nav{margin:14px 0}}
      </style><main><small>KESTREL · PRIVATE PREVIEW</small><h1>India net revenue</h1>
      <p>Top five products in 2025 · Same products in 2024 · INR</p>
      <nav aria-label="Years"></nav><article><section><h2>Revenue by product</h2>
      <figure><div id="bars"></div><div id="products"></div><figcaption></figcaption></figure></section>
      <section><h2>Revenue details · INR</h2><table></table></section></article>
      <p>Synthetic sales · net_revenue@5 · Temporary draft</p></main></html>`);
    await page.evaluate(({bar,table}) => {
      const el = (tag, parent, text="", cls="") => {
        const node=document.createElement(tag);
        node.textContent=text; node.className=cls; parent.append(node); return node;
      };
      const labels=["Both years","2025","2024"];
      const years=["","2025","2024"];
      function draw(index) {
        const selected=index ? [index] : [1,2];
        document.querySelectorAll("button").forEach((b,i)=>b.setAttribute("aria-pressed",String(i===index)));
        const [bars,products,legend,grid]=["#bars","#products","figcaption","table"].map(s=>document.querySelector(s));
        for(const node of [bars,products,legend,grid]) node.replaceChildren();
        const max=Math.max(1,...bar.flatMap(row=>row.slice(1).map(Number)));
        for(const row of bar) {
          const group=el("div",bars,"","pair");
          el("span",products,row[0]);
          for(const i of selected) {
            const block=el("div",group,"","bar y"+i);
            block.style.height=(Number(row[i])/max*172)+"px";
            block.setAttribute("aria-label",row[0]+" "+years[i]+" INR "+row[i]);
            el("span",block,String(Number(row[i])));
          }
        }
        const header=el("tr",el("thead",grid));
        el("th",header,"Product");
        for(const i of selected) {
          el("i",legend,"","y"+i); el("span",legend,years[i]);
          el("th",header,years[i]);
        }
        const body=el("tbody",grid);
        for(const row of table) {
          const tr=el("tr",body);
          for(const i of [0,...selected]) el("td",tr,row[i]);
        }
        const footer=el("tr",el("tfoot",grid));
        el("td",footer,"Total");
        for(const i of selected) {
          const cents=table.reduce((sum,row)=>sum+Number(row[i].replace(".","")),0);
          el("td",footer,(cents/100).toFixed(2));
        }
      }
      labels.forEach((label,i)=>el("button",document.querySelector("nav"),label).onclick=()=>draw(i));
      draw(0);
    },data);
    for(const choice of [2,1,0]){
      await page.locator("button").nth(choice).click();
      const cols=choice?[choice]:[1,2];
      assert.deepEqual(await page.locator("tbody td").allTextContents(),data.table.flatMap(r=>[0,...cols].map(i=>r[i])));
      assert.deepEqual(await page.locator("tfoot td").allTextContents(),["Total",...cols.map(i=>i===1?"350.00":"180.00")]);
      assert.deepEqual(await page.locator(".bar span").allTextContents(),data.bar.flatMap(r=>cols.map(i=>String(Number(r[i])))));
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    }
    if(process.argv.includes("--capture")) await page.screenshot({path:".local/monitoring/k28-"+width+".png",fullPage:true});
    await context.close();
  }
} finally { await browser.close(); }
