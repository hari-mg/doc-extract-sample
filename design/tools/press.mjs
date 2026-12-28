// node design/tools/press.mjs [quick] -> what a person sees, checked on the drawn page:
// 1. the words on every button stay readable (4.5:1) at rest, under the pointer and pressed; links get no box; the keyboard's ring shows
// 2. the whole document is drawn, fills its place, and opens with the marked value in sight
//    (and the mark goes round the value, in its own ink, in light and dark)
// 3. a strip of a page shows the marked value, the words that say what it is, and no print cut in half (measured on pictures of the strip)
import { chromium } from "playwright-core";
import { fileURLToPath } from "node:url";
const L=process.env.LOOKS?process.env.LOOKS.replace(/\/?$/,"/"):fileURLToPath(new URL("../looks/",import.meta.url)),quick=process.argv[2]=="quick";
const b=await chromium.launch({channel:"chrome"}),bad=new Map(),fix=(k,v)=>bad.set(k,`${bad.get(k)||""} ${v}`);
const each=async(list,many,run)=>{const left=[...list];await Promise.all([...Array(many)].map(async()=>{for(let j;j=left.shift();)await run(j)}))};
const open=async(p,s,wait=300)=>{await p.goto("about:blank");await p.goto(`file://${L}a.html#${s}-still`);await p.evaluate(()=>document.fonts.ready);await p.waitForTimeout(wait)};

// ---- 1. buttons
let n=0;
const read=()=>{const P=c=>{const m=c.match(/[\d.]+/g).map(Number);return m.length<4?[...m,1]:m},over=(a,b)=>a.slice(0,3).map((v,i)=>v*a[3]+b[i]*(1-a[3])),lum=v=>{const[r,g,b]=v.map(x=>(x/=255)<=.03928?x/12.92:((x+.055)/1.055)**2.4);return .2126*r+.7152*g+.0722*b};
window.contrast=e=>{const up=[];let faint=1;for(let x=e;x;x=x.parentElement){const c=getComputedStyle(x);up.push(P(c.backgroundColor));if(!x.matches("kbd"))faint*=c.opacity}let g=[255,255,255];for(const c of up.reverse())g=over(c,g);const f=P(getComputedStyle(e).color);f[3]*=faint;const[x,y]=[lum(over(f,g)),lum(g)].sort((p,q)=>q-p);return(x+.05)/(y+.05)}};
const STATES=(quick?"files-first q1 results-values hard-inv-set":"files files-first q1 q1-edit q3 q5 q5-typed row type long done results-values results-values-settled results-exceptions-settled hard-inv-set hard-inv-half hard-failed hard-used hard-paused report how").split(" ");
await each(STATES.flatMap(s=>["light","dark"].flatMap(t=>(quick?[1440]:[1440,768]).map(w=>[s,t,w]))),4,async([s,t,w])=>{const p=await b.newPage({viewport:{width:w,height:1000}});await p.addInitScript(read);await open(p,`${s}-${t}`);
for(const e of await p.$$('button:not([disabled]):not([tabindex="-1"]),summary,select')){if(!await e.isVisible())continue;const name=(await e.innerText()).trim().split("\n")[0].slice(0,30);
const see=async how=>{const[k,box]=await e.evaluate(e=>{const c=getComputedStyle(e);return[Math.min(...[e,...e.querySelectorAll("span,b,small,kbd")].filter(x=>x.textContent.trim()&&!x.matches(".sr,.dots")).map(contrast)),/underline/.test(c.textDecorationLine)&&c.backgroundColor!="rgba(0, 0, 0, 0)"]});n++;if(k<4.5&&how!="pressed"||k<3)fix(`${name} ${how} ${t}`,`${k.toFixed(2)} at ${s} ${w}`);if(box)fix(`${name} ${how} ${t}`,"a link with a box")};
await p.mouse.move(0,0);await see("at rest");await e.hover({force:true});await see("under the pointer");await p.mouse.down();await see("pressed");await p.mouse.move(0,0);await p.mouse.up();
await p.keyboard.press("Tab");if(!await e.evaluate(e=>{e.focus({preventScroll:true});const c=getComputedStyle(e),r=c.outlineStyle!="none"&&parseFloat(c.outlineWidth)>=2;e.blur();return r}))fix(`${name} ${t}`,"no ring for the keyboard")}
await p.close()});

// ---- pictures: how many dots of print a place holds
const calc=await b.newPage();await calc.evaluate(()=>{window.load=async s=>{const i=await createImageBitmap(await(await fetch("data:image/png;base64,"+s)).blob()),c=new OffscreenCanvas(i.width,i.height).getContext("2d",{willReadFrequently:true});c.drawImage(i,0,0);return c.getImageData(0,0,i.width,i.height)};
/* print is what is clearly darker than the paper, which is the commonest shade of the picture */
window.ink=(m,paper,l,t,r,b,others)=>{let k=0;l=Math.max(0,Math.round(l));r=Math.min(m.width,Math.round(r));for(let y=Math.max(0,Math.round(t));y<Math.min(m.height,Math.round(b));y++){let row=0;for(let x=l;x<r;x++)if(m.data[(y*m.width+x)*4+1]<paper-70&&!others?.some(o=>x>=o[0]&&x<=o[2]&&y>=o[1]&&y<=o[3]))row++;/* a drawn line is not print */if(!others||row<(r-l)*.85)k+=row}return k};
/* dots that take a blue or a red tint from the mark */window.tint=(m,o,l,t,r,b)=>{let blue=0,red=0;for(let y=Math.max(0,Math.floor(t));y<Math.min(m.height,b);y++)for(let x=Math.max(0,Math.floor(l));x<Math.min(m.width,r);x++){const i=(y*m.width+x)*4,d=m.data,q=o.data;if(Math.abs(d[i]-q[i])+Math.abs(d[i+1]-q[i+1])+Math.abs(d[i+2]-q[i+2])<40)continue;if(d[i+2]-d[i]>25)blue++;if(d[i]-d[i+2]>25)red++}return[blue,red]};
window.shade=m=>{const c=new Map;for(let i=1;i<m.data.length;i+=44)c.set(m.data[i],(c.get(m.data[i])||0)+1);return[...c].sort((a,b)=>b[1]-a[1])[0][0]}});

// ---- 2. the whole document
let w=0;
await each((quick?[[1440,790],[390,844]]:[[1920,1080],[1536,730],[1440,790],[1366,650],[1280,720],[1024,768],[768,1024],[390,844],[390,664],[360,640]]).flatMap(z=>["q1","q2","q3","q4","q5","q6","q7","q8","long","row","extra","type"].flatMap(s=>(quick?["light"]:["light","dark"]).map(t=>[z,s,t]))),4,async([[W,H],s,T])=>{const m=W<700,c=await b.newContext({viewport:{width:W,height:H},hasTouch:m,isMobile:m}),p=await c.newPage(),at=`${s} ${W}x${H} ${T}`;await open(p,`${s}-${T}`);await p.click('[data-act="full"]');await p.waitForTimeout(60);w++;
const r=await p.evaluate(()=>({pages:[...document.querySelectorAll(".full")].map(e=>[e.offsetWidth,e.offsetHeight]),marks:[...document.querySelectorAll(".full .hit")].map(e=>{const r=e.getBoundingClientRect();return[r.top,r.bottom,r.width]}),end:Math.min(innerHeight,document.querySelector(".tools").getBoundingClientRect().top)}));
if(!r.pages.length||r.pages.some(([x,y])=>x<Math.min(W*.28,480)||y<x*1.3))fix("the whole document does not fill its place",at);
if(s!="type"){if(!r.marks.length||r.marks.some(k=>k[2]<8))fix("the whole document has no mark",at);else if(r.marks[0][0]<0||r.marks[0][1]>r.end)fix("the whole document opens with its mark out of sight",at)}
const F=p.locator(".full"),pic=(await F.first().screenshot()).toString("base64");
if(s!="type"){const g=await p.evaluate(()=>[...document.querySelectorAll(".full")].map(e=>{const o=e.getBoundingClientRect(),b=x=>{const r=x.getBoundingClientRect();return[r.left-o.left,r.top-o.top,r.right-o.left,r.bottom-o.top]},h=e.querySelector(".hit"),t=e.querySelector(`.pg [data-f="${e.dataset.mark}"]`);return h&&t&&{m:b(h),v:b(t),one:h.matches(".one"),dk:h.matches(".dk")}}));
const on=[];for(let j=0;j<g.length;j++)on.push((await F.nth(j).screenshot()).toString("base64"));await p.addStyleTag({content:".hit{visibility:hidden!important}.hit::after{visibility:hidden!important}"});
for(let j=0;j<g.length;j++){if(!g[j])continue;const{m,v,one,dk}=g[j];if(m[0]>v[0]+.5||m[1]>v[1]+.5||m[2]<v[2]-.5||m[3]<v[3]-.5||m[2]-m[0]>v[2]-v[0]+(dk?60:40)||m[3]-m[1]>v[3]-v[1]+40)fix("the mark is not round its value",at);
const off=(await F.nth(j).screenshot()).toString("base64"),need=dk?((m[2]-m[0])+(m[3]-m[1]))*1.2:30,[bl,rd]=await calc.evaluate(async([a,b,m])=>{const A=await load(a);return tint(A,await load(b),m[0]-9,m[1]-9,m[2]+9,m[3]+9)},[on[j],off,m]);if(process.env.ALL)console.log("mark",at,bl,rd,need|0);if(bl<need||!one&&rd<need)fix("the mark cannot be seen",`${at} (${bl} blue, ${rd} red, ${need|0} wanted)`)}}
const share=await calc.evaluate(async s=>{const m=await load(s);return ink(m,shade(m),0,0,m.width,m.height)/m.width/m.height},pic);if(share<.004)fix("the whole document is empty",`${at} ${share.toFixed(4)}`);await c.close()});

// ---- 3. strips
let st=0,pr=0;
await each((quick?[1440,1024,390]:[1920,1440,1280,1199,1024,900,768,700,430,390,360]).flatMap(W=>["q1","q2","q3","q4","q5","q6","q7","q8","long","vlong","row","row-left","extra"].flatMap(s=>(quick?["light"]:["light","dark"]).map(t=>[W,s,t]))),4,async([W,s,T])=>{const c=await b.newContext({viewport:{width:W,height:900},deviceScaleFactor:2}),p=await c.newPage();await open(p,`${s}-${T}`);const seen=new Set,want=new Set;let best=0;
for(const h of await p.$$(".crop[data-mark]")){
await p.evaluate(()=>document.getElementById("pic")?.remove());const got=await h.evaluate(h=>{const t=h.querySelector(`.pg [data-f="${h.dataset.mark}"]`);if(!t)return null;const o=h.getBoundingClientRect(),g=document.createRange(),box=c=>[c.left-o.left,c.top-o.top,c.right-o.left,c.bottom-o.top].map(v=>v*2),lines=e=>{g.selectNodeContents(e);return[...g.getClientRects()].map(box)};
/* every line of print on the page that reaches into the strip, but for the marked value's own */
const pg=h.querySelector(".pg"),walk=document.createTreeWalker(pg,4),print=[];while(walk.nextNode()){const e=walk.currentNode;if(!e.data.trim()||t.contains(e)||e.parentElement.closest(".smudge"))continue;for(const c of lines(e))if(c[2]>0&&c[0]<o.width*2&&c[3]>0&&c[1]<o.height*2)print.push([e.data.trim().slice(0,30),c])}
const hd=h.querySelector(".hd"),tr=t.closest("tr"),near=[];if(tr&&tr.closest("table").rows[0].querySelector("th")){const row=tr.closest("table").rows[0],at=t.closest("td")?.cellIndex??0,names=hd?hd.querySelector("tr"):null;const same=hd&&[...hd.querySelectorAll("th")].find(x=>x.textContent==row.cells[at].textContent);near.push([row.cells[at],same]);if(tr.cells[0]&&!tr.cells[0].contains(t))near.push([tr.cells[0]])}else{const lab=t.closest("dd")?.previousElementSibling||(t.closest(".ln,.net,tr,.two>div")||t.parentElement).querySelector("i,span,small,td:first-child");if(lab&&lab!=t&&!lab.contains(t)&&!t.contains(lab))near.push([lab])}
const hit=h.querySelector(".hit");return{hit:hit&&box(hit.getBoundingClientRect()),one:hit?.matches(".one"),value:box(t.getBoundingClientRect()),print,edge:[0,h.clientTop*2,o.width*2,(h.clientTop+h.clientHeight)*2],hd:hd&&box(hd.getBoundingClientRect()),near:near.map(([e,same])=>[h.dataset.page+" "+e.textContent.trim().slice(0,30),lines(same||e)[0],!!same])}});if(!got)continue;
const shot=async css=>{await p.evaluate(css=>{let s=document.getElementById("pic");if(!s){s=document.createElement("style");s.id="pic";document.head.append(s)}s.textContent=css},css+".hit,.hit::after{visibility:hidden!important}");return(await h.screenshot()).toString("base64")};
const real=(await h.screenshot()).toString("base64"),as=await shot(""),bare=await shot(".hd>*{visibility:hidden!important}"),free=await shot(".cov,.hd{display:none!important}.crop::before,.crop::after{display:none!important}");
const r=await calc.evaluate(async([real,as,bare,free,g])=>{const R=await load(real),A=await load(as),B=await load(bare),F=await load(free),q=shade(F),[x0,y0,x1,y1]=g.edge,cut=[];
const v=ink(R,q,...g.value)<ink(A,q,...g.value)*.8?0:ink(A,q,...g.value),area=(g.value[2]-g.value[0])*(g.value[3]-g.value[1]);let k=0;
const whole=c=>c[0]>=x0-2&&c[2]<=x1+2&&c[1]>=y0&&c[3]<=y1;
for(const[words,box]of g.print){const[l,t,r,b]=box,others=[g.value,...g.print.filter(p=>p[1]!=box&&!whole(box)&&whole(p[1])).map(p=>p[1])];const in0=[Math.max(l,x0),Math.max(t,y0),Math.min(r,x1),Math.min(b,y1)],was=ink(F,q,...in0,others),is=ink(B,q,...in0,others);k++;if(was<12)continue;/* print that runs off the strip shows nothing; the rest shows whole or not at all */const off=l<x0-2||r>x1+2||t<y0-(b-t)*.12||b>y1+(b-t)*.12;if(off?is>8:is>was*.03+4&&is<was*.97-4)cut.push(`${words} (${is} of ${was}${off?", runs off":""})`)}
return{tint:g.hit?tint(R,A,g.hit[0]-8,g.hit[1]-8,g.hit[2]+16,g.hit[3]+16):[0,0],value:v/area,cut,k,near:g.near.map(([name,c,same])=>[name,c&&c[0]>=x0-2&&c[2]<=x1+2&&c[1]>=y0-3&&c[3]<=y1+6?ink(same?A:B,q,...c)/((c[2]-c[0])*(c[3]-c[1])):0])}},[real,as,bare,free,got]);
pr+=r.k;{const{hit:m,value:v,one,edge:z}=got;/* a row cut in two strips: only one of them holds the value */if(v[2]>z[0]&&v[0]<z[2]){if(!m||m[0]>v[0]+1||m[1]>v[1]+1||m[2]<v[2]-1||m[3]<v[3]-1)fix("the mark is not round its value",`${s} ${W} ${T}`);if(r.tint[0]<120||!one&&r.tint[1]<120)fix("the mark cannot be seen",`${s} ${W} ${T} (${r.tint})`)}}if(s=="q4"||r.value<.6)best=Math.max(best,r.value);if(got.hd&&got.hd[3]>got.value[1]+2)fix("the names of the columns lie over the marked value",`${s} ${W} ${T}`);
for(const c of r.cut)fix("print cut in half",`${s} ${W} ${T}: ${c};`);for(const[name,k]of r.near){want.add(name);if(process.env.ALL)console.log(s,W,name,k);if(k>.02)seen.add(name)}}
if(best<.012)fix("the marked value is not to be seen",`${s} ${W} ${T} (${best.toFixed(3)})`);if(process.env.ALL)console.log(s,W,best.toFixed(3),[...seen]);st+=want.size;for(const k of want)if(!seen.has(k))fix(`the strip hides "${k}"`,`${s} ${W} ${T}`);await c.close()});

for(const[k,v]of bad)console.log("FIX",k,"|",v.trim().slice(0,400));console.log(`${n} looks at a button, ${w} whole documents, ${st} labels beside a marked value, ${pr} lines of print, ${bad.size} to fix`);await b.close();process.exit(bad.size?1:0);
