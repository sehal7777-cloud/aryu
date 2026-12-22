'use strict';
/* Local OpenCV-based quadrilateral detection and perspective correction. */
window.AyraVision=(()=>{
 let loading=null;
 function ready(){
  if(loading)return loading;
  loading=new Promise((resolve,reject)=>{
   let settled=false;const timeout=setTimeout(()=>finish(new Error('Ränderkennung konnte nicht geladen werden.')),30000);
   function finish(err){if(settled)return;settled=true;clearTimeout(timeout);err?reject(err):resolve(true)}
   function loaded(){try{const module=window.cv;if(!module)return finish(new Error('Ränderkennung fehlt.'));if(module.Mat)return finish();if(typeof module.then==='function'){module.then(value=>{window.cv=value;finish()},err=>finish(err));return}module.onRuntimeInitialized=()=>finish();}catch(err){finish(err)}}
   if(window.cv){loaded();return}
   const script=document.createElement('script');script.src='/static/opencv.js';script.onload=loaded;script.onerror=()=>finish(new Error('Ränderkennung konnte nicht geladen werden.'));document.head.append(script);
  });return loading;
 }
 function order(points){
  const center={x:points.reduce((s,p)=>s+p.x,0)/4,y:points.reduce((s,p)=>s+p.y,0)/4};
  const sorted=points.slice().sort((a,b)=>Math.atan2(a.y-center.y,a.x-center.x)-Math.atan2(b.y-center.y,b.x-center.x));
  let start=0;for(let i=1;i<4;i++)if(sorted[i].x+sorted[i].y<sorted[start].x+sorted[start].y)start=i;
  return sorted.slice(start).concat(sorted.slice(0,start));
 }
 function valid(points){
  if(!points||points.length!==4)return false;
  let sign=0,area=0;
  for(let i=0;i<4;i++){
   const a=points[i],b=points[(i+1)%4],c=points[(i+2)%4];
   if(![a.x,a.y].every(Number.isFinite)||a.x<0||a.y<0||a.x>1||a.y>1)return false;
   const cross=(b.x-a.x)*(c.y-b.y)-(b.y-a.y)*(c.x-b.x);
   if(Math.abs(cross)<.001)return false;const cur=Math.sign(cross);if(sign&&cur!==sign)return false;sign=cur;area+=a.x*b.y-b.x*a.y;
  }
  return Math.abs(area)/2>=.025;
 }
 function detect(canvas){
  const cv=window.cv;if(!cv||!cv.Mat)throw new Error('Ränderkennung nicht bereit.');
  let src,gray,blur,edges,kernel,closeKernel,enhanced,enhancedStrong,enhancedMax,clahe,claheStrong,claheMax;let best=null,bestScore=0;
  try{
   src=cv.imread(canvas);gray=new cv.Mat();blur=new cv.Mat();edges=new cv.Mat();kernel=cv.Mat.ones(3,3,cv.CV_8U);
   cv.cvtColor(src,gray,cv.COLOR_RGBA2GRAY);cv.GaussianBlur(gray,blur,new cv.Size(5,5),0,0,cv.BORDER_DEFAULT);
   const frameArea=canvas.width*canvas.height;
   // Test different strengths and edge joins; the largest valid quadrilateral
   // is a candidate, not a guarantee that it is the document.
   const modes=[[45,140,0,5,0],[15,50,0,5,0],[20,60,1,9,7],[25,75,1,5,3],[15,50,1,9,3],[25,75,1,9,7],[20,60,2,9,3],[25,75,3,9,3],[10,40,1,9,3]];
   for(const [low,high,enhance,size,closing] of modes){
    if(enhance){
     if(!clahe){clahe=new cv.CLAHE(2.0,new cv.Size(8,8));enhanced=new cv.Mat();clahe.apply(gray,enhanced);closeKernel=cv.Mat.ones(7,7,cv.CV_8U)}
     if(enhance===2&&!claheStrong){claheStrong=new cv.CLAHE(4.0,new cv.Size(8,8));enhancedStrong=new cv.Mat();claheStrong.apply(gray,enhancedStrong)}
     if(enhance===3&&!claheMax){claheMax=new cv.CLAHE(8.0,new cv.Size(8,8));enhancedMax=new cv.Mat();claheMax.apply(gray,enhancedMax)}
     cv.GaussianBlur(enhance===3?enhancedMax:enhance===2?enhancedStrong:enhanced,blur,new cv.Size(size,size),0,0,cv.BORDER_DEFAULT)
    }
    let contours=new cv.MatVector(),hierarchy=new cv.Mat();
    try{
     cv.Canny(blur,edges,low,high);if(closing)cv.morphologyEx(edges,edges,cv.MORPH_CLOSE,closing===7?closeKernel:kernel);cv.dilate(edges,edges,kernel);cv.findContours(edges,contours,hierarchy,cv.RETR_LIST,cv.CHAIN_APPROX_SIMPLE);
     for(let i=0;i<contours.size();i++){
      let contour=contours.get(i),approx=new cv.Mat();
      try{
       const perimeter=cv.arcLength(contour,true);if(perimeter<90)continue;
       cv.approxPolyDP(contour,approx,.025*perimeter,true);if(approx.rows!==4||!cv.isContourConvex(approx))continue;
       const area=Math.abs(cv.contourArea(approx)),ratio=area/frameArea;if(ratio<.055||ratio>.96)continue;
       const points=[];for(let j=0;j<4;j++)points.push({x:approx.data32S[j*2]/canvas.width,y:approx.data32S[j*2+1]/canvas.height});
       const ordered=order(points);if(!valid(ordered))continue;
       // A contour touching the image edge may be a cut-off receipt or the frame itself.
       if(ordered.some(p=>p.x<.005||p.y<.005||p.x>.995||p.y>.995))continue;
       const rect=cv.boundingRect(approx),rectangularity=area/(rect.width*rect.height),score=ratio*(.6+.4*rectangularity);
       if(score>bestScore){bestScore=score;best=ordered}
      }finally{contour.delete();approx.delete()}
     }
    }finally{contours.delete();hierarchy.delete()}
   }
   return best;
  }finally{for(const m of [src,gray,blur,edges,kernel,closeKernel,enhanced,enhancedStrong,enhancedMax,clahe,claheStrong,claheMax])if(m)m.delete()}
 }
 function warp(img,points){
  if(!valid(points))throw new Error('Die Ecken bilden keinen gültigen Beleg. Bitte korrigiere den Rahmen.');
  const cv=window.cv;if(!cv||!cv.Mat)throw new Error('Ränderkennung nicht verfügbar.');
  const originalW=img.naturalWidth,originalH=img.naturalHeight;
  const inputScale=Math.min(1,2600/Math.max(originalW,originalH),Math.sqrt(4000000/(originalW*originalH)));
  const w=Math.max(1,Math.round(originalW*inputScale)),h=Math.max(1,Math.round(originalH*inputScale));
  const input=document.createElement('canvas');input.width=w;input.height=h;input.getContext('2d').drawImage(img,0,0,w,h);
  const p=points.map(v=>({x:v.x*w,y:v.y*h}));
  const dist=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y);
  let width=Math.max(dist(p[0],p[1]),dist(p[3],p[2])),height=Math.max(dist(p[0],p[3]),dist(p[1],p[2]));
  const scale=Math.min(1,2600/Math.max(width,height),Math.sqrt(4000000/(width*height)));width=Math.max(1,Math.round(width*scale));height=Math.max(1,Math.round(height*scale));
  let src,dst,source,dest,matrix;
  try{
   src=cv.imread(input);dst=new cv.Mat();source=cv.matFromArray(4,1,cv.CV_32FC2,p.flatMap(v=>[v.x,v.y]));dest=cv.matFromArray(4,1,cv.CV_32FC2,[0,0,width-1,0,width-1,height-1,0,height-1]);
   matrix=cv.getPerspectiveTransform(source,dest);cv.warpPerspective(src,dst,matrix,new cv.Size(width,height),cv.INTER_LINEAR,cv.BORDER_REPLICATE);
   const out=document.createElement('canvas');cv.imshow(out,dst);return out;
  }finally{for(const m of [src,dst,source,dest,matrix])if(m)m.delete()}
 }
 return {ready,detect,warp,valid};
})();
