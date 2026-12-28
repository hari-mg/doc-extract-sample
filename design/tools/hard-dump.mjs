// Used by hard.py: prints every "Try a hard page" outcome, the example file's readings and the second file's table as JSON.
import { chromium } from "playwright-core";
import { fileURLToPath } from "node:url";const b=await chromium.launch({channel:"chrome"}),p=await b.newPage();
await p.goto("file://"+fileURLToPath(new URL("../looks/a.html",import.meta.url))+"#files-still");
console.log(JSON.stringify(await p.evaluate(()=>{const hard=[];for(const doc in HP){const P=HP[doc];for(const blur of[0,1,2,3])for(const tilt of[0,6,-7,10])for(const smudge of["",...SMUDGE[doc]])for(const mode of["done","half"])for(const[chg,tos]of[["",[""]],...(P.change||[]).map(c=>[c,["2,937.60",P.v[c][1],"300.10",P.v[c][1].replace("3","8"),"5"]])])for(const to of tos){const g=reading({doc,blur,tilt,smudge,chg,to,mode});hard.push({doc,blur,tilt,smudge,chg,to,mode,one:g.one,two:g.two,bad:[...g.bad],poor:g.poor,blank:g.blank,why:g.fails.map(x=>[x.k,x.why])})}}
const drawn={};for(const k in HP){const d=new DOMParser().parseFromString(DOCS["h-"+k].html.replaceAll("<br>"," "),"text/html");drawn[k]=Object.fromEntries([...d.querySelectorAll("[data-f]")].map(e=>[e.dataset.f,e.textContent.trim()]))}
const v=(c,w)=>typeof c=="string"?c:(q=>w&&q.b?q.b:q.a||null)(BAKERY[c.q]);
const fix=[...new DOMParser().parseFromString(DOCS.fix.html,"text/html").querySelectorAll("tr")].slice(1).map(t=>[...(t.cells.length==4?t.cells:t.querySelector("[data-f]").children)].map(x=>x.textContent));
load(1);follow("Not on the page");const dropped=Q.slice(3).map(q=>[q.label,q.a]);follow("");Q[1].extra=1;follow("Row kept");const kept=Q.slice(3).map(q=>[q.label,q.a]);
return{hard,file:[0,1].map(w=>({docs:RES.map(r=>r[3].map(c=>v(c,w))),st:TX.map(r=>r.map(c=>v(c,w))),inv:IT})),fix,drawn,dropped,kept}})));await b.close();
