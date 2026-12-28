// node design/tools/sheet.mjs out.png cols name1 name2 ... -> one picture of several review-shots
import { chromium } from "playwright-core";
const [o,c,...n]=process.argv.slice(2),d=new URL("../../review-shots/",import.meta.url).pathname;
const b=await chromium.launch({channel:"chrome"}),p=await b.newPage({viewport:{width:1800,height:900}});
await p.goto(`file://${d}`);await p.setContent(`<body style="margin:0;background:#777;display:grid;gap:10px;align-items:start;grid-template-columns:repeat(${c},1fr)">${n.map(x=>`<img style="width:100%" src="file://${d}${x}.png">`).join("")}`);await p.waitForTimeout(500);await p.screenshot({path:d+o,fullPage:true});await b.close();
