// node design/tools/message.mjs [quick] -> where the message after an answer lies, measured while a person works through both queues.
// On a phone it is at the top, over the header only, and no line of print shows half out from under it: never over the next value's heading, its page, or anything to press in it, however far the person had scrolled.
// "See the whole document" opened while it shows keeps the marked value clear of it. A phone on its side counts too (under 500 px tall). On any other window it stays at the bottom.
import { chromium } from "playwright-core";
import { fileURLToPath } from "node:url";
const L=process.env.LOOKS?process.env.LOOKS.replace(/\/?$/,"/"):fileURLToPath(new URL("../looks/",import.meta.url)),quick=process.argv[2]=="quick";
const SIZES=quick?[[360,640],[390,844],[720,395],[1440,790]]:[[320,568],[360,640],[360,740],[390,664],[390,844],[699,900],[700,900],[720,395],[932,430],[1440,790]],SCROLL=quick?[0,30,90,9999]:[0,30,45,60,94,96,9999];
const bad=new Map,fix=(k,v)=>bad.set(k,[...(bad.get(k)||[]),v]);let n=0;
const b=await chromium.launch({channel:"chrome"}),jobs=SIZES.flatMap(z=>SCROLL.flatMap(y=>["q1","long"].map(s=>[...z,y,s])));
await Promise.all([...Array(4)].map(async()=>{for(let j;j=jobs.shift();){const[w,h,y,s]=j,phone=w<700||h<500,p=await b.newPage({viewport:{width:w,height:h}});p.on("pageerror",e=>fix("page error",e.message));
await p.goto(`file://${L}a.html#${s}-${y%2?"dark":"light"}-still`);await p.evaluate(()=>document.fonts.ready);await p.waitForTimeout(200);
for(let step=0;step<30;step++){const at=`${s} step ${step}, ${w}x${h}, scrolled ${y}`;
const r=await p.evaluate(async y=>{scrollTo(0,y);const one=["accept","none","cant","ours"].map(a=>document.querySelector(`.acts [data-act="${a}"]`)).find(Boolean)||document.querySelector("main [data-type]:not(.aside)");if(!one)return null;
const before=Object.keys(S.done).length;S.msg="";one.click();await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));const t=document.querySelector(".toast");if(!t)return{none:Object.keys(S.done).length>before};
const a=t.getBoundingClientRect(),over=e=>{const c=e.getBoundingClientRect();return c.width&&c.height&&c.left<a.right&&c.right>a.left&&c.top<a.bottom&&c.bottom>a.top};
const cut=[...document.querySelectorAll("header .smp,header b,header span,header summary,header .th,main p,main h1,main h2")].filter(e=>{if(e.closest(".pg"))return;const g=document.createRange();g.selectNodeContents(e);return[...g.getClientRects()].some(c=>c.width&&c.top<a.bottom+2&&c.bottom>a.top&&(c.bottom-3>a.bottom+2||c.left<a.right&&c.right>a.left&&(c.left<a.left-2||c.right>a.right+2)))}).map(e=>e.textContent.trim().slice(0,24));
return{cut,top:a.top,bottom:a.bottom,left:a.left,right:a.right,over:[...document.querySelectorAll("main h1,main button,main input,main select,main summary,main .crop,main .hit,main .op")].filter(over).map(e=>(e.innerText||e.className||e.id).trim().split("\n")[0].slice(0,24))}},y);
if(!r)break;if(r.none){fix("no message after an answer",at);continue}if(!("top"in r))continue;n++;
if(r.top<0||r.bottom>h||r.left<0||r.right>w)fix("message off the window",at);
if(phone){if(r.top>h/2)fix("message at the bottom of a phone",at);if(r.over.length)fix(`message over ${r.over[0]}`,at);if(r.cut.length)fix(`message cuts a line in half: ${r.cut[0]}`,at)}else if(r.top<h/2)fix("message at the top of a wide window",at);
const f=phone&&await p.evaluate(async()=>{const o=document.querySelector('main [data-act="full"]');if(!o||S.full)return;const was=scrollY;o.click();await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));const t=document.querySelector(".toast")?.getBoundingClientRect(),m=document.querySelector(".full .hit")?.getBoundingClientRect(),out=t&&m&&{t:t.bottom,m:m.top};document.querySelector('[data-act="full"]').click();scrollTo(0,was);return out});
if(f&&f.m<f.t+4)fix("message over the mark on the whole document",at)}await p.close()}}));
await b.close();for(const[k,v]of bad)console.log("FIX",k,"|",v.length,"places, first:",v[0]);console.log(`${n} messages measured, ${bad.size} to fix`);process.exitCode=bad.size?1:0;
