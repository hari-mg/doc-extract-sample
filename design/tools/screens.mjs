// node design/tools/screens.mjs -> pictures of the review page for the remaining screens, and every state opened once in it
import { chromium } from "playwright-core";
import { fileURLToPath } from "node:url";import { cpSync,rmSync,mkdtempSync } from "node:fs";import { tmpdir } from "node:os";
const D=fileURLToPath(new URL("../",import.meta.url)),T=mkdtempSync(tmpdir()+"/screens-");cpSync(D+"screens",T,{recursive:true});cpSync(D+"looks",T+"/look",{recursive:true});
const b=await chromium.launch({channel:"chrome",args:["--allow-file-access-from-files"]});let bad=0,n=0;
await Promise.all([[1440,790],[1024,768],[390,844]].map(async([w,h])=>{const p=await b.newPage({viewport:{width:w,height:h}}),e=[];p.on("pageerror",x=>e.push(x.message));await p.goto(`file://${T}/index.html`);await p.waitForTimeout(1500);
await p.evaluate(async()=>{await Promise.all([...document.images].map(i=>{i.loading="eager";return i.decode().catch(()=>0)}))});const wide=await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),img=await p.evaluate(()=>[...document.images].every(i=>i.naturalWidth));await p.screenshot({path:`${D}../review-shots/screens-${w}.png`,fullPage:true});
if(w==1440)for(let s=0;s<await p.locator("#scr button").count();s++){await p.locator("#scr button").nth(s).click();for(let t=0;t<await p.locator("#st button").count();t++){await p.locator("#st button").nth(t).click();await p.waitForTimeout(350);const f=p.frames()[1],h1=await f.evaluate(()=>document.querySelector("h1,h2")?.textContent||"");n++;if(!h1){bad++;console.log("empty",s,t)}}}
console.log(w,wide?"TOO WIDE":"fits",img?"pictures load":"PICTURE MISSING",e.join()||"no errors")}));console.log(`${n} states opened, ${bad} empty`);await b.close();rmSync(T,{recursive:true});
