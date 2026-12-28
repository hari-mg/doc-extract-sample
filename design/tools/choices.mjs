// node design/tools/choices.mjs -> the pictures of the two settled choices on design/screens/index.html
import { chromium } from "playwright-core";
import { fileURLToPath } from "node:url";const R=fileURLToPath(new URL("../",import.meta.url));
const b=await chromium.launch({channel:"chrome",args:["--allow-file-access-from-files"]});
const shot=async(state,name,clip)=>{const p=await b.newPage({viewport:{width:1440,height:900},deviceScaleFactor:1.5});await p.goto(`file://${R}looks/a.html#${state}-light-still`);await p.waitForTimeout(1200);const box=await p.evaluate(clip);await p.screenshot({path:`${R}screens/img/${name}.png`,clip:box,fullPage:true});await p.close()};
const read=()=>{const a=document.querySelector(".lines").getBoundingClientRect(),z=document.querySelector(".acts").getBoundingClientRect();return{x:16,y:a.top+scrollY-12,width:860,height:z.bottom-a.top+28}};
const sheet=()=>{const h=[...document.querySelectorAll("[role=tabpanel] h2")][3],t=h.nextElementSibling.getBoundingClientRect(),g=[...h.nextElementSibling.querySelectorAll("th")];return{x:g[1].getBoundingClientRect().left-16,y:t.top+scrollY-8,width:g[4].getBoundingClientRect().left-g[1].getBoundingClientRect().left,height:124}};
await Promise.all([
shot("long","accept-part",read),
shot("results-values","cell-empty",sheet)]);await b.close();
