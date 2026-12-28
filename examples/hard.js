// The four pages under Try a hard page: the same layouts from an earlier month and an earlier loan, so that they give
// no spot check answer of the example file away (SPEC section 7). examples/hard.json holds what each prints.
{
const SW=(html,list)=>{for(const[a,b]of list){if(!html.includes(a))throw Error("not on the page: "+a);html=html.replace(a,()=>b)}return html.replaceAll('"smudge"','""').replaceAll('"worn"','""')};
const IT=[["Strong white flour, 16 kg","12","14.20","170.40"],["Rye flour, 16 kg","4","16.75","67.00"],["Sea salt, 10 kg","2","8.90","17.80"],["Paper sacks, 100","3","11.60","34.80"]];
const HI=[["Strong white flour, 16 kg","10","14.20","142.00"],["Rye flour, 16 kg","8","16.75","134.00"],["Sea salt, 10 kg","3","8.90","26.70"],["Paper sacks, 100","2","11.60","23.20"]];
const HS=[["2 Sep 2026","Card takings","1,390.40","6,870.55"],["4 Sep 2026","Larkhythe Mill Supplies","-248.60","6,621.95"],["10 Sep 2026","Card takings","1,512.25","8,134.20"],["14 Sep 2026","Loan payment","-410.00","7,724.20"],["17 Sep 2026","Card takings","2,376.00","10,100.20"],["22 Sep 2026","Rent","-1,350.00","8,750.20"],["25 Sep 2026","Electricity","-198.30","8,551.90"],["30 Sep 2026","Wages","-2,337.60","6,214.30"]];
const swap=(key,list)=>({name:DOCS[key].name,file:"",html:SW(DOCS[key].html,list)});
DOCS["h-inv"]=swap("inv",[["LM-20417","LM-20391"],["14 Oct 2026","14 Sep 2026"],["13 Nov 2026","14 Oct 2026"],...IT.map((o,i)=>[o.map(c=>"<td>"+c).join(""),HI[i].map(c=>"<td>"+c).join("")]),["290.00","325.90"],["<dd>29.00","<dd>32.59"],["319.00","358.49"]]);
DOCS["h-pay"]=swap("pay",[["30 Oct 2026","30 Sep 2026"],["1 Oct 2026 to 31 Oct 2026","1 Sep 2026 to 30 Sep 2026"],["Salary, October","Salary, September"]]);
DOCS["h-st"]={name:"Bank statement",file:"",html:SW(DOCS.st.html.replace(/(Balance<\/tr>)[\s\S]*?(<\/table>)/,(_,a,b)=>a+HS.map(r=>"<tr>"+r.map(c=>"<td>"+c).join("")+"</tr>").join("")+b),[["1 Oct 2026 to 31 Oct 2026","1 Sep 2026 to 30 Sep 2026"],["<b>6,214.30","<b>5,480.15"],["6,363.50","6,214.30"]])};
DOCS["h-form"]=swap("form",[["9 Nov 2026","4 Mar 2024"],["24,000","12,000"],[">36<",">24<"],["<span>☐ Stock","<span>☒ Stock"],["☒ Equipment","☐ Equipment"],["186,500","158,500"],["<b>410","<b>260"],["38,400","31,200"]]);
}
