// node design/tools/index.mjs -> pictures of the review page itself
import { chromium } from "playwright-core";
import { fileURLToPath } from "node:url";const R=fileURLToPath(new URL("../../",import.meta.url));
const b=await chromium.launch({channel:"chrome",args:["--allow-file-access-from-files"]});
await Promise.all([[1440,790],[1024,768],[390,844]].map(async([w,h])=>{const p=await b.newPage({viewport:{width:w,height:h}});const e=[];p.on("pageerror",x=>e.push(x.message));await p.goto(`file://${R}design/looks/index.html`);await p.waitForTimeout(1800);console.log(w,await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),e.join());await p.screenshot({path:`${R}review-shots/index-${w}.png`,fullPage:true})}));await b.close();
