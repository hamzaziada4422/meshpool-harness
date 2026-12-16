// Hostile-mock probe: node fault_probe.js PORT 429 402 401 500 cutnostop slow stall. Needs mock_llm.py on 8911 (FAULT:<kind> in the message). Prints what the user sees per fault.
const {chromium}=require("playwright"); const port=process.argv[2]; const kinds=process.argv.slice(3);
const OUT="/mnt/project-files/dead-ends/shots/";
(async()=>{
 const b=await chromium.launch(); const p=await (await b.newContext({viewport:{width:1280,height:860}})).newPage();
 const errs=[]; p.on("pageerror",e=>errs.push(e.message));
 await p.goto(`http://127.0.0.1:${port}/`); await p.waitForTimeout(1500);
 for(let i=0;i<5;i++){const c=await p.$('button:has-text("Continue"), button:has-text("Start using Meshpool")'); if(!c)break; await c.click(); await p.waitForTimeout(500);}
 for(const k of kinds){
  await p.evaluate(()=>newThread()); await p.fill("#input","hello FAULT:"+k); await p.keyboard.press("Enter");
  await p.waitForTimeout(k==="slow"||k==="stall"?35000:9000);
  await p.screenshot({path:OUT+"fault-"+k+".png"});
  const txt=(await p.innerText("#col, main")).replace(/\n+/g," | ");
  const btns=await p.$$eval("button",e=>e.filter(x=>x.offsetParent).map(x=>x.innerText.trim()).filter(t=>/retry|try again|stop|settings|add credit|key|continue|resend/i.test(t)));
  console.log("== "+k+"\n  busy="+await p.evaluate(()=>S.cur&&S.cur.busy)+"\n  text="+txt.slice(-330)+"\n  btns="+JSON.stringify([...new Set(btns)]));
  const st=await p.$('button:has-text("Stop")'); if(st){await st.click().catch(()=>{}); await p.waitForTimeout(1500);}
 }
 console.log("errs",errs); await b.close();
})();
