const {chromium}=require('playwright-core')
;(async()=>{let b=await chromium.launch({channel:'chrome',headless:true});for(const [width,height] of [[1280,800],[390,844]]){let p=await b.newPage({viewport:{width,height},deviceScaleFactor:0.6});await p.goto('https://forkdive.zers.dev');await p.evaluate(()=>document.fonts.ready);await p.screenshot({path:width+'.png',fullPage:true});}await b.close()})()


