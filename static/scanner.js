'use strict';
(() => {
 const $=id=>document.getElementById(id),panels=['startPanel','cameraPanel','previewPanel','batchPanel','resultPanel'];
 // Place the full-screen camera outside translucent cards, which otherwise clip fixed elements.
 document.body.appendChild($('cameraPanel'));
 const V=window.AyraVision;let stream=null,facing='environment',sourceFile=null,imageUrl=null,activeHandle=null,busy=false,visionOk=false,liveTimer=null,detectedLive=null;
 let points=whole(), torchOn=false, torchBusy=false, autoMode=true, capturing=false, edgeHistory=[];
 let pages=[], pdfLoader=null; const MAX_PAGES=8;
 function whole(){return [{x:0,y:0},{x:1,y:0},{x:1,y:1},{x:0,y:1}]}
 const status=msg=>{$('scannerStatus').textContent=msg};
 function show(panel,label){panels.forEach(id=>$(id).hidden=id!==panel);$('phaseLabel').textContent=label}
 function stopCamera(){torchOn=false;torchBusy=false;edgeHistory=[];capturing=false;updateTorchUI(null);if(liveTimer){clearTimeout(liveTimer);liveTimer=null}if(stream){stream.getTracks().forEach(t=>t.stop());stream=null}$('video').srcObject=null;detectedLive=null;$('liveOutline').setAttribute('hidden','')}
 function updateTorchUI(track){
  const button=$('torchBtn');if(!button)return;
  let supported=false;
  try{const cap=track&&typeof track.getCapabilities==='function'?track.getCapabilities():{};supported=cap.torch===true||(Array.isArray(cap.torch)&&cap.torch.includes(true));}catch(e){}
  button.disabled=!supported||torchBusy;button.setAttribute('aria-pressed',String(torchOn));
  button.textContent=!supported?'Licht nicht verfügbar':torchOn?'Licht ausschalten':'Licht einschalten';
  $('torchInfo').textContent=supported?'Bei Spiegelungen das Licht ausschalten oder den Winkel ändern.':'Dieses Handy oder dieser Browser gibt das Kameralicht hier nicht frei. Nutze eine helle Umgebung.';
 }
 async function toggleTorch(){
  const track=stream&&stream.getVideoTracks()[0];if(!track||torchBusy)return;
  const desired=!torchOn;torchBusy=true;updateTorchUI(track);
  try{
   await track.applyConstraints({advanced:[{torch:desired}]});
   if(!stream||stream.getVideoTracks()[0]!==track)return;
   let settings={};try{settings=track.getSettings()}catch(e){}
   if(typeof settings.torch==='boolean'&&settings.torch!==desired)throw new Error('Licht wurde vom Gerät nicht aktiviert.');
   torchOn=desired;
   if(typeof settings.torch!=='boolean')status('Licht angefragt. Bitte prüfe am Handy, ob es eingeschaltet ist.');else status('');
  }catch(e){status('Das Kameralicht konnte nicht geschaltet werden. Bitte nutze eine helle Umgebung.');}
  finally{torchBusy=false;updateTorchUI(stream&&stream.getVideoTracks()[0]);}
 }
 function clearImage(){if(imageUrl){URL.revokeObjectURL(imageUrl);imageUrl=null}sourceFile=null}
 function renderCrop(){
  const values=points.map(p=>`${(p.x*1000).toFixed(1)},${(p.y*1000).toFixed(1)}`),commands=points.map(p=>`${(p.x*1000).toFixed(1)} ${(p.y*1000).toFixed(1)}`);
  $('cropBorder').setAttribute('points',values.join(' '));$('cropBorder').classList.toggle('invalid',!V.valid(points));
  $('cropMask').setAttribute('d',`M0 0H1000V1000H0Z M${commands[0]} L${commands[1]} L${commands[2]} L${commands[3]} Z`);
  ['tl','tr','br','bl'].forEach((name,i)=>{let el=document.querySelector(`[data-handle="${name}"]`);el.setAttribute('cx',points[i].x*1000);el.setAttribute('cy',points[i].y*1000)});
 }
 function adjust(i,x,y){points[i]={x:Math.max(0,Math.min(1,x)),y:Math.max(0,Math.min(1,y))};renderCrop()}
 document.querySelectorAll('#cropOverlay circle').forEach((el,i)=>{
  el.setAttribute('tabindex','0');el.setAttribute('role','button');el.setAttribute('aria-label',['Obere linke Ecke','Obere rechte Ecke','Untere rechte Ecke','Untere linke Ecke'][i]);
  el.addEventListener('pointerdown',e=>{e.preventDefault();activeHandle=i;el.setPointerCapture(e.pointerId)});
  el.addEventListener('pointermove',e=>{if(activeHandle!==i)return;e.preventDefault();const r=$('cropOverlay').getBoundingClientRect();adjust(i,(e.clientX-r.left)/r.width,(e.clientY-r.top)/r.height)});
  el.addEventListener('pointerup',()=>{activeHandle=null});el.addEventListener('pointercancel',()=>{activeHandle=null});
  el.addEventListener('keydown',e=>{if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return;e.preventDefault();adjust(i,points[i].x+(e.key==='ArrowRight'?.01:e.key==='ArrowLeft'?-.01:0),points[i].y+(e.key==='ArrowDown'?.01:e.key==='ArrowUp'?-.01:0))});
 });
 function smallCanvas(source,w,h){let scale=Math.min(1,700/Math.max(w,h));const c=document.createElement('canvas');c.width=Math.max(1,Math.round(w*scale));c.height=Math.max(1,Math.round(h*scale));c.getContext('2d',{willReadFrequently:true}).drawImage(source,0,0,c.width,c.height);return c}
 function areaOf(points){return Math.abs(points.reduce((a,p,i)=>a+p.x*points[(i+1)%4].y-p.y*points[(i+1)%4].x,0))/2}
 function showLiveOutline(found){
  const video=$('video'),frame=$('cameraFrame'),vr=video.getBoundingClientRect(),fr=frame.getBoundingClientRect();
  const scale=Math.min(vr.width/video.videoWidth,vr.height/video.videoHeight),w=video.videoWidth*scale,h=video.videoHeight*scale,ox=vr.left-fr.left+(vr.width-w)/2,oy=vr.top-fr.top+(vr.height-h)/2;
  const pts=found.map(p=>`${1000*(ox+p.x*w)/fr.width},${1000*(oy+p.y*h)/fr.height}`).join(' ');$('livePolygon').setAttribute('points',pts);$('liveOutline').removeAttribute('hidden');$('cameraGuide').hidden=true;$('cameraHint').textContent=autoMode?'Beleg erkannt – bitte stillhalten':'Ränder erkannt – Aufnahme antippen';
 }
 function startLive(){if(liveTimer!==null||!stream||!visionOk)return;liveTimer=setTimeout(liveLoop,0)}
 function rememberEdges(found){
  const now=performance.now();edgeHistory.push({time:now,points:found?found.map(p=>({...p})):null});
  edgeHistory=edgeHistory.filter(item=>now-item.time<7000).slice(-6);
  if(!found)return 0;
  // Four consistent detections in the last six allow a brief missed frame,
  // but never capture on a missing current frame or on a sudden large jump.
  return edgeHistory.filter(item=>item.points&&item.points.every((p,i)=>Math.hypot(p.x-found[i].x,p.y-found[i].y)<.022)).length;
 }
 function liveLoop(){
  liveTimer=null;if(!stream||$('cameraPanel').hidden||!visionOk||capturing)return;
  try{
   let v=$('video');if(v.videoWidth&&v.videoHeight){
    const found=V.detect(smallCanvas(v,v.videoWidth,v.videoHeight));detectedLive=found;
    if(found){
     showLiveOutline(found);
     if(autoMode){
      const cx=found.reduce((n,p)=>n+p.x,0)/4,cy=found.reduce((n,p)=>n+p.y,0)/4;
      if(areaOf(found)<.075){edgeHistory=[];$('cameraHint').textContent='Für ein lesbares Foto näher heran';}
      else if(cx<.20||cx>.75||cy<.20||cy>.75){edgeHistory=[];$('cameraHint').textContent='Beleg vollständig mittig ausrichten';}
      else {const stable=rememberEdges(found);$('cameraHint').textContent=stable<4?'Ränder erkannt – kurz stillhalten …':'Aufnahme wird erstellt …';if(stable>=4){takePhoto();return}}
     }
    }else{rememberEdges(null);$('liveOutline').setAttribute('hidden','');$('cameraGuide').hidden=false;$('cameraHint').textContent='Suche Belegkanten – alle Ecken zeigen'}
   }
  }catch(e){edgeHistory=[];$('liveOutline').setAttribute('hidden','');$('cameraHint').textContent='Ränder manuell nach der Aufnahme prüfen'}
  liveTimer=setTimeout(liveLoop,450);
 }
 function updateAuto(){const button=$('autoBtn');button.setAttribute('aria-pressed',String(autoMode));button.textContent=autoMode?'Automatik an':'Automatik aus';edgeHistory=[];if(stream)$('cameraHint').textContent=detectedLive?(autoMode?'Ränder erkannt – kurz stillhalten …':'Ränder erkannt – Aufnahme antippen'):'Suche Belegkanten – alle Ecken zeigen'}
 async function startCamera(){
  status('');stopCamera();
  if(!navigator.mediaDevices||!navigator.mediaDevices.getUserMedia){status('Die Kamera ist nicht verfügbar. Öffne Ayra über HTTPS oder wähle ein Bild aus.');show(pages.length?'batchPanel':'startPanel',pages.length?'Seiten':'Bereit');return}
  try{status('Kamera wird geöffnet …');stream=await navigator.mediaDevices.getUserMedia({audio:false,video:{facingMode:{ideal:facing},width:{ideal:2560},height:{ideal:1920}}});$('video').srcObject=stream;show('cameraPanel','Kamera');await $('video').play();updateTorchUI(stream.getVideoTracks()[0]);status('');$('cameraHint').textContent=visionOk?'Ränder werden gesucht …':'Ränderkennung wird vorbereitet …';if(visionOk)startLive()}
  catch(e){stopCamera();show(pages.length?'batchPanel':'startPanel',pages.length?'Seiten':'Bereit');status('Kamera konnte nicht geöffnet werden. Bitte Kamera-Berechtigung prüfen oder ein Foto auswählen.')}
 }
 async function detectImage(){
  if(!sourceFile||$('previewWrap').hidden)return;
  $('cropHint').textContent='Ränder werden gesucht …';
  try{await V.ready();visionOk=true;const img=$('previewImage');const found=V.detect(smallCanvas(img,img.naturalWidth,img.naturalHeight));points=found||whole();renderCrop();$('cropHint').textContent=found?'Prüfe den Vorschlag. Wenn er falsch ist, ziehe die vier Ecken an die Belegkanten.':'Keine sicheren Ränder gefunden. Bitte ziehe die vier Ecken manuell an die Belegkanten.'}
  catch(e){visionOk=false;points=whole();renderCrop();$('cropHint').textContent='Ränderkennung nicht verfügbar. Das ganze Bild kann trotzdem übernommen werden.';status('Ränderkennung konnte nicht geladen werden. Für den Zuschnitt bitte Internet und Browser prüfen.')}
 }
 function presentFile(file, liveEdges=null){
  if(!file)return;if(pages.length&&(file.type==='application/pdf'||/\.pdf$/i.test(file.name))){status('Bitte nur Bilder für ein mehrseitiges Dokument hinzufügen. PDFs separat übernehmen.');return}if(file.size>20*1024*1024){status('Die Datei ist größer als 20 MB. Bitte eine kleinere Datei auswählen.');return}
  stopCamera();clearImage();sourceFile=file;status('');const pdf=file.type==='application/pdf'||/\.pdf$/i.test(file.name);
  $('previewWrap').hidden=pdf;$('pdfPreview').hidden=!pdf;$('resetCrop').hidden=pdf;$('detectAgain').hidden=pdf;$('addPageBtn').hidden=pdf;$('batchHint').hidden=pdf;$('useBtn').hidden=pages.length>0;$('useBtn').textContent=pdf?'PDF verwenden & erkennen':'Bild verwenden & erkennen';$('batchHint').textContent=pages.length?'Füge diese Seite hinzu, damit sie zum Dokument gehört.':'Mehrere Seiten eines Belegs? Tippe auf „Seite hinzufügen“.';
  if(pdf){$('pdfName').textContent=file.name||'Ausgewähltes PDF';$('cropHint').textContent='PDFs werden ohne Zuschneiden übernommen.';show('previewPanel','Vorschau');return}
  imageUrl=URL.createObjectURL(file);const img=$('previewImage');img.onload=()=>{points=liveEdges&&V.valid(liveEdges)?liveEdges:whole();renderCrop();show('previewPanel','Vorschau');if(liveEdges&&V.valid(liveEdges)){$('cropHint').textContent='Ränder automatisch erkannt. Bitte prüfe den Rahmen und korrigiere ihn bei Bedarf.'}else detectImage()};img.onerror=()=>{clearImage();show(pages.length?'batchPanel':'startPanel',pages.length?'Seiten':'Bereit');status('Dieses Bildformat kann nicht angezeigt werden. Bitte JPG oder PNG auswählen.')};img.src=imageUrl;
 }
 function takePhoto(){
  if(capturing)return;const v=$('video');if(!v.videoWidth||!v.videoHeight){status('Die Kamera ist noch nicht bereit.');return}
  const liveEdges=detectedLive?detectedLive.map(p=>({...p})):null;capturing=true;if(liveTimer){clearTimeout(liveTimer);liveTimer=null}
  const c=document.createElement('canvas');c.width=v.videoWidth;c.height=v.videoHeight;c.getContext('2d').drawImage(v,0,0);
  c.toBlob(blob=>{if(!blob){capturing=false;status('Das Foto konnte nicht aufgenommen werden.');startLive();return}presentFile(new File([blob],`beleg_${Date.now()}.jpg`,{type:'image/jpeg'}),liveEdges)},'image/jpeg',.94)
 }
 function selectedBlob(){return new Promise((resolve,reject)=>{
  if(sourceFile.type==='application/pdf'||/\.pdf$/i.test(sourceFile.name)){resolve(sourceFile);return}
  if(!V.valid(points)){reject(new Error('Die vier Ecken überkreuzen sich oder der Ausschnitt ist zu klein. Bitte korrigiere den Rahmen.'));return}
  try{
   if(!visionOk){const original=points.every((p,i)=>Math.abs(p.x-whole()[i].x)<.001&&Math.abs(p.y-whole()[i].y)<.001);if(!original){reject(new Error('Zuschnitt nicht verfügbar. Bitte „Ganzes Bild“ wählen oder erneut versuchen.'));return}const img=$('previewImage'),canvas=document.createElement('canvas'),scale=Math.min(1,2600/Math.max(img.naturalWidth,img.naturalHeight));canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height);canvas.toBlob(blob=>blob?resolve(blob):reject(new Error('Bild konnte nicht verarbeitet werden.')),'image/jpeg',.94);return}
   V.warp($('previewImage'),points).toBlob(blob=>blob?resolve(blob):reject(new Error('Bild konnte nicht verarbeitet werden.')),'image/jpeg',.94)
  }catch(e){reject(e)}
 })}
 function displayResult(x){const dl=$('resultFields');dl.replaceChildren();const date=x.date?x.date.split('-').reverse().join('.'):'Nicht erkannt',amount=x.amount!=null?new Intl.NumberFormat('de-DE',{style:'currency',currency:'EUR'}).format(x.amount):'Nicht erkannt';for(const [k,v] of [['Händler',x.name||'Nicht erkannt'],['Datum',date],['Betrag',amount],['Ordner',x.cat||'Nicht erkannt']]){const row=document.createElement('div'),dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=k;dd.textContent=v;row.append(dt,dd);dl.append(row)}const missing=[];if(!x.date)missing.push('Datum');if(x.amount==null)missing.push('Betrag');if(x.needs_category)missing.push('Kategorie');$('resultWarning').hidden=!missing.length;$('resultWarning').textContent=missing.length?'Bitte prüfen bzw. ergänzen: '+missing.join(', ')+'.':'';$('viewDoc').href=x.id?'/doc/'+encodeURIComponent(x.id):'/review';show('resultPanel','Fertig');status('')}
 async function uploadBlob(blob,name){
  const fd=new FormData();fd.append('files',blob,name);const r=await fetch('/upload',{method:'POST',body:fd}),data=await r.json(),x=(data.results||[])[0];
  if(!x)throw new Error('Keine Antwort erhalten.');
  if(x.status==='ok'){displayResult(x);return true}
  if(x.status==='dup'){status('Dieser Beleg ist bereits vorhanden.');return false}
  throw new Error(x.msg||'Der Beleg konnte nicht verarbeitet werden.')
 }
 async function ensureVision(){try{await V.ready();visionOk=true}catch(e){visionOk=false}}
 async function submit(){if(!sourceFile||busy)return;busy=true;$('useBtn').disabled=true;$('addPageBtn').disabled=true;status('Ayra richtet den Beleg aus und liest ihn. Bitte warten …');try{if(!(sourceFile.type==='application/pdf'||/\.pdf$/i.test(sourceFile.name)))await ensureVision();const blob=await selectedBlob();const name=(sourceFile.type==='application/pdf'||/\.pdf$/i.test(sourceFile.name))?sourceFile.name:'beleg_'+Date.now()+'.jpg';if(await uploadBlob(blob,name))clearImage()}catch(e){status('Nicht übernommen: '+(e.message||'Bitte versuche es erneut.'))}finally{busy=false;$('useBtn').disabled=false;$('addPageBtn').disabled=false}}
 function clearPages(){pages.forEach(p=>URL.revokeObjectURL(p.url));pages=[]}
 function renderPages(){
  $('batchCount').textContent=pages.length+' '+(pages.length===1?'Seite':'Seiten');const list=$('batchList');list.replaceChildren();
  pages.forEach((page,index)=>{const row=document.createElement('div');row.className='batch-item';const img=document.createElement('img');img.src=page.url;img.alt='Vorschau Seite '+(index+1);const label=document.createElement('strong');label.textContent='Seite '+(index+1);row.append(img,label);
   for(const [text,title,action,disabled] of [['↑','Seite nach oben',-1,index===0],['↓','Seite nach unten',1,index===pages.length-1],['×','Seite entfernen',0,false]]){const button=document.createElement('button');button.type='button';button.textContent=text;button.title=title;button.setAttribute('aria-label',title+' '+(index+1));button.disabled=disabled;button.addEventListener('click',()=>{if(action===0){const [removed]=pages.splice(index,1);URL.revokeObjectURL(removed.url)}else{const next=index+action;[pages[index],pages[next]]=[pages[next],pages[index]]}if(!pages.length){show('startPanel','Bereit');status('Alle Seiten entfernt.')}else renderPages()});row.append(button)}list.append(row)});
  $('batchCamera').disabled=pages.length>=MAX_PAGES;$('batchFile').disabled=pages.length>=MAX_PAGES;
 }
 async function addPage(){if(!sourceFile||busy)return;if(pages.length>=MAX_PAGES){status('Maximal acht Seiten pro Dokument.');return}busy=true;$('addPageBtn').disabled=true;$('useBtn').disabled=true;status('Seite wird ausgerichtet …');try{await ensureVision();const blob=await selectedBlob();pages.push({blob,url:URL.createObjectURL(blob)});clearImage();renderPages();show('batchPanel','Seiten');status('Seite hinzugefügt. Sie ist noch nicht hochgeladen.')}catch(e){status('Seite nicht hinzugefügt: '+(e.message||'Bitte versuche es erneut.'))}finally{busy=false;$('addPageBtn').disabled=false;$('useBtn').disabled=false}}
 function loadPdf(){if(pdfLoader)return pdfLoader;pdfLoader=new Promise((resolve,reject)=>{if(window.PDFLib){resolve();return}const script=document.createElement('script');script.src='/static/pdf-lib.min.js';script.onload=()=>window.PDFLib?resolve():reject(new Error('PDF-Bibliothek nicht verfügbar.'));script.onerror=()=>reject(new Error('PDF-Erstellung konnte nicht geladen werden.'));document.head.append(script)}).catch(e=>{pdfLoader=null;throw e});return pdfLoader}
 async function makePdf(){await loadPdf();const doc=await PDFLib.PDFDocument.create();for(const page of pages){const img=await doc.embedJpg(await page.blob.arrayBuffer());const landscape=img.width>img.height;const w=landscape?841.89:595.28,h=landscape?595.28:841.89,scale=Math.min((w-36)/img.width,(h-36)/img.height);const out=doc.addPage([w,h]);out.drawImage(img,{x:(w-img.width*scale)/2,y:(h-img.height*scale)/2,width:img.width*scale,height:img.height*scale})}return new Blob([await doc.save()],{type:'application/pdf'})}
 async function finishPages(){if(!pages.length||busy)return;busy=true;$('batchFinish').disabled=true;$('batchCamera').disabled=true;$('batchFile').disabled=true;status('Dokument wird erstellt und gelesen. Bitte warten …');try{const pdf=pages.length>1,blob=pdf?await makePdf():pages[0].blob;if(await uploadBlob(blob,'beleg_'+Date.now()+(pdf?'.pdf':'.jpg')))clearPages()}catch(e){status('Dokument nicht übernommen: '+(e.message||'Bitte versuche es erneut. Deine Seiten sind noch da.'))}finally{busy=false;$('batchFinish').disabled=false;$('batchCamera').disabled=false;$('batchFile').disabled=false;if(pages.length)renderPages()}}
 $('torchBtn').addEventListener('click',toggleTorch);$('autoBtn').addEventListener('click',()=>{autoMode=!autoMode;updateAuto()});$('startBtn').addEventListener('click',startCamera);$('pickBtn').addEventListener('click',()=>{$('fileFallback').accept='image/*,.pdf,application/pdf';$('fileFallback').click()});$('fileFallback').addEventListener('change',e=>{const f=e.target.files[0];if(f)presentFile(f);e.target.value=''});
 $('cancelCamera').addEventListener('click',()=>{stopCamera();show(pages.length?'batchPanel':'startPanel',pages.length?'Seiten':'Bereit');status('')});$('switchBtn').addEventListener('click',()=>{facing=facing==='environment'?'user':'environment';startCamera()});$('captureBtn').addEventListener('click',takePhoto);$('retakeBtn').addEventListener('click',()=>{if(busy)return;clearImage();show(pages.length?'batchPanel':'startPanel',pages.length?'Seiten':'Bereit');status('')});$('resetCrop').addEventListener('click',()=>{points=whole();renderCrop();$('cropHint').textContent='Das ganze Bild ist ausgewählt. Ziehe bei Bedarf die Ecken an die Belegkanten.'});$('detectAgain').addEventListener('click',detectImage);$('useBtn').addEventListener('click',submit);$('addPageBtn').addEventListener('click',addPage);$('batchCamera').addEventListener('click',startCamera);$('batchFile').addEventListener('click',()=>{$('fileFallback').accept='image/*';$('fileFallback').click()});$('batchFinish').addEventListener('click',finishPages);$('againBtn').addEventListener('click',()=>{show('startPanel','Bereit');status('')});window.addEventListener('pagehide',stopCamera);window.addEventListener('beforeunload',e=>{if(pages.length||sourceFile){e.preventDefault();e.returnValue=''}});
 V.ready().then(()=>{visionOk=true;if(stream&&!$('cameraPanel').hidden){$('cameraHint').textContent='Ränder werden gesucht …';startLive()}}).catch(()=>{visionOk=false;if(stream)$('cameraHint').textContent='Ränderkennung nicht verfügbar';});
})();
